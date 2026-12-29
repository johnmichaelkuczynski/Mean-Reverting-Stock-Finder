import hashlib
import hmac
import json
import logging
import os
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import closing
from pathlib import Path

import psycopg2
import streamlit as st
from database_config import database_url

REFRESH_SECONDS = 60
RETRY_SECONDS = (3, 6, 12, 30, 60)
# How long a page run may wait for the database before showing what it has.
FIRST_WAIT_SECONDS = 1.0
KNOWN_WAIT_SECONDS = 0.1

_SAVED_COUNTS = Path(tempfile.gettempdir()) / "soxl-last-visitor-count.json"
_last_verified_counts = None
_restored_from_disk = False
_counts_lock = threading.Lock()
_database_jobs = ThreadPoolExecutor(max_workers=4, thread_name_prefix="visitor-counter")


def _read_saved_counts():
    try:
        total, unique = json.loads(_SAVED_COUNTS.read_text())
        if type(total) is int and type(unique) is int and total >= 0 and unique >= 0:
            return total, unique
    except (OSError, ValueError, TypeError):
        pass
    return None


def _save_counts(counts):
    try:
        temporary = _SAVED_COUNTS.with_suffix(".tmp")
        temporary.write_text(json.dumps(counts))
        os.replace(temporary, _SAVED_COUNTS)
    except OSError:
        logging.warning("Visitor counter could not save the last verified count")


def _remember_counts(counts):
    """Only retain actual database observations, never an invented total."""
    global _last_verified_counts, _restored_from_disk
    with _counts_lock:
        if _last_verified_counts is None:
            _last_verified_counts = _read_saved_counts()
            _restored_from_disk = _last_verified_counts is not None
        # A fresh observation always replaces a restored one. Within this
        # process, an older cached read cannot reduce a newer recorded count.
        if counts is not None and (
            _last_verified_counts is None
            or _restored_from_disk
            or counts[0] >= _last_verified_counts[0]
        ):
            _last_verified_counts = counts
            _restored_from_disk = False
            _save_counts(counts)
        return _last_verified_counts


def normalize_visitor_id(value):
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def anonymous_visitor_id(headers, secret=None):
    """Create a stable one-way browser/network estimate without storing raw data."""
    normalized_headers = {
        str(key).lower(): str(value) for key, value in dict(headers or {}).items()
    }
    forwarded = normalized_headers.get("x-forwarded-for", "")
    network = (
        normalized_headers.get("cf-connecting-ip")
        or (forwarded.split(",")[0].strip() if forwarded else "")
        or normalized_headers.get("x-real-ip")
        or "unknown-network"
    )
    browser = normalized_headers.get("user-agent", "unknown-browser")
    language = normalized_headers.get("accept-language", "")
    raw = f"{network}|{browser}|{language}".encode("utf-8")
    signing_key = (
        secret or os.environ.get("SESSION_SECRET") or "soxlpro-counter-v1"
    ).encode("utf-8")
    digest = hmac.new(signing_key, raw, hashlib.sha256).digest()
    return str(uuid.UUID(bytes=digest[:16], version=4))


_VISITOR_SCHEMA = """
CREATE TABLE IF NOT EXISTS site_visitors (
    visitor_id UUID PRIMARY KEY,
    first_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    visit_count BIGINT NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS site_visit_sessions (
    session_id UUID PRIMARY KEY,
    visitor_id UUID NOT NULL REFERENCES site_visitors(visitor_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS site_visit_stats (
    counter_key TEXT PRIMARY KEY,
    total_visits BIGINT NOT NULL DEFAULT 0,
    unique_visitors BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


def _connect():
    dsn = database_url()
    if not dsn:
        raise RuntimeError("Database connection is unavailable")
    if dsn.startswith(("postgres://", "postgresql://")) and "sslmode=" not in dsn:
        dsn += ("&" if "?" in dsn else "?") + "sslmode=require"
    return psycopg2.connect(dsn, connect_timeout=8)


def _bound_queries(cursor):
    # The external pool rejects timeout GUCs in connection startup options.
    # Transaction-local settings work with pooling and cannot leak to others.
    cursor.execute("SET LOCAL statement_timeout = 5000")
    cursor.execute("SET LOCAL lock_timeout = 3000")


def _ensure_visitor_tables():
    with closing(_connect()) as connection, connection:
        with connection.cursor() as cursor:
            _bound_queries(cursor)
            cursor.execute(_VISITOR_SCHEMA)


@st.cache_data(ttl=30, show_spinner=False)
def get_visit_counts():
    try:
        with closing(_connect()) as connection, connection:
            with connection.cursor() as cursor:
                _bound_queries(cursor)
                cursor.execute(
                    """
                    SELECT total_visits, unique_visitors
                    FROM site_visit_stats
                    WHERE counter_key = 'public'
                    """
                )
                row = cursor.fetchone()
    except psycopg2.errors.UndefinedTable:
        _ensure_visitor_tables()
        return (0, 0)
    return (int(row[0]), int(row[1])) if row else (0, 0)


def record_visit(visitor_id, session_id):
    visitor_id = normalize_visitor_id(visitor_id)
    session_id = normalize_visitor_id(session_id)
    if visitor_id is None or session_id is None:
        raise ValueError("Invalid anonymous visit identifier")
    for attempt in range(2):
        try:
            with closing(_connect()) as connection, connection:
                with connection.cursor() as cursor:
                    _bound_queries(cursor)
                    cursor.execute(
                        """
                        INSERT INTO site_visitors (visitor_id)
                        VALUES (%s)
                        ON CONFLICT (visitor_id) DO NOTHING
                        RETURNING visitor_id
                        """,
                        (visitor_id,),
                    )
                    is_unique_visitor = cursor.fetchone() is not None
                    if not is_unique_visitor:
                        cursor.execute(
                            """
                            UPDATE site_visitors
                            SET last_seen = NOW(), visit_count = visit_count + 1
                            WHERE visitor_id = %s
                            """,
                            (visitor_id,),
                        )
                    cursor.execute(
                        """
                        INSERT INTO site_visit_sessions (session_id, visitor_id)
                        VALUES (%s, %s)
                        ON CONFLICT (session_id) DO NOTHING
                        RETURNING session_id
                        """,
                        (session_id, visitor_id),
                    )
                    is_new_visit = cursor.fetchone() is not None
                    cursor.execute(
                        """
                        INSERT INTO site_visit_stats
                            (counter_key, total_visits, unique_visitors, updated_at)
                        VALUES ('public', %s, %s, NOW())
                        ON CONFLICT (counter_key) DO UPDATE
                        SET total_visits = site_visit_stats.total_visits
                                + EXCLUDED.total_visits,
                            unique_visitors = site_visit_stats.unique_visitors
                                + EXCLUDED.unique_visitors,
                            updated_at = NOW()
                        RETURNING total_visits, unique_visitors
                        """,
                        (1 if is_new_visit else 0, 1 if is_unique_visitor else 0),
                    )
                    row = cursor.fetchone()
            return int(row[0]), int(row[1])
        except psycopg2.errors.UndefinedTable:
            if attempt == 0:
                _ensure_visitor_tables()
                continue
            raise


def _sync_counts(visitor_id, session_id, needs_record):
    """Database work for one attempt; runs off the page thread, no UI calls."""
    if needs_record:
        try:
            counts = record_visit(visitor_id, session_id)
            _remember_counts(counts)
            return True, True
        except Exception as exc:
            _log_failure("record", exc)
    # A recording failure does not mean the existing total is unreadable.
    # The visit stays uncounted so the next attempt retries it.
    try:
        _remember_counts(get_visit_counts())
    except Exception as exc:
        _log_failure("fallback read" if needs_record else "read", exc)
        return False, False
    return not needs_record, False


def _log_failure(action, exc):
    # Log the failure category, never a DSN, address, token, or raw message.
    reason = type(exc).__name__
    if not database_url():
        reason += "; NEON_DATABASE_URL and DATABASE_URL are both missing"
    logging.warning("Visitor counter %s failed (%s)", action, reason)


# The short tick only checks for due work. The database is contacted once a
# minute when healthy, and sooner after a failed or unfinished attempt.
@st.fragment(run_every="3s")
def render_visitor_counter():
    try:
        headers = st.context.headers
    except Exception:
        headers = {}
    visitor_id = anonymous_visitor_id(headers)
    if "_public_visit_session_id" not in st.session_state:
        st.session_state._public_visit_session_id = str(uuid.uuid4())
    session_id = st.session_state._public_visit_session_id
    counts = _remember_counts(None)

    job = st.session_state.get("_visitor_job")
    if job is None and time.monotonic() >= st.session_state.get("_visitor_next_attempt", 0):
        needs_record = st.session_state.get("_visitor_counted_session") != session_id
        job = _database_jobs.submit(_sync_counts, visitor_id, session_id, needs_record)
        st.session_state._visitor_job = job
        wait([job], timeout=FIRST_WAIT_SECONDS if counts is None else KNOWN_WAIT_SECONDS)

    if job is not None and job.done():
        del st.session_state["_visitor_job"]
        succeeded, recorded = job.result()
        if recorded:
            st.session_state._visitor_counted_session = session_id
        if succeeded:
            st.session_state._visitor_failures = 0
            delay = REFRESH_SECONDS
        else:
            failures = st.session_state.get("_visitor_failures", 0)
            st.session_state._visitor_failures = failures + 1
            delay = RETRY_SECONDS[min(failures, len(RETRY_SECONDS) - 1)]
        st.session_state._visitor_next_attempt = time.monotonic() + delay
        counts = _remember_counts(None)

    value = f"{int(counts[1]):,}" if counts is not None else "unavailable"
    st.markdown(
        """
        <style>
        /* Keep the native wrapper out of the page flow as well as its contents. */
        [data-testid="stLayoutWrapper"]:has(> .st-key-public_visitor_corner),
        .st-key-public_visitor_corner {
            position: fixed;
            top: 4rem;
            right: 1rem;
            width: max-content !important;
            max-width: calc(100vw - 2rem);
            z-index: 1000;
        }
        .public-visitor-counter {
            padding: .3rem .55rem;
            border: 1px solid #dbe3ec;
            border-radius: 6px;
            background: #f8fafc;
            color: #64748b;
            font-size: .78rem;
            line-height: 1.3;
            white-space: nowrap;
            font-variant-numeric: tabular-nums;
        }
        .public-visitor-counter strong { color: #475569; font-weight: 600; }
        </style>
        """
        '<div class="public-visitor-counter" role="status" '
        'title="Estimated unique visitors, using anonymous browser/network identifiers. '
        'No names or contact details are stored.">'
        f'Visitors <strong>{value}</strong></div>',
        unsafe_allow_html=True,
    )