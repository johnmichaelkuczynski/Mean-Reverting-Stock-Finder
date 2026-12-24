"""Top 10 page: displays the saved nightly Top 10 list with zero live computation."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from html import escape
import streamlit as st

import live_state

from backtesting_engine import (
    _fmt_signed_pct,
    backtest_oversold_level,
    compute_reversion_adjusted_returns,
)
from mean_reversion_evidence import analyze_evidence
from risk_metrics import compute_risk_metrics, format_kelly, format_sharpe, format_volatility
from stock_chart_api import load_stock_history
from ticker_access import has_full_access, render_ticker_unlock
from top10_store import load_top10_snapshot


@st.cache_data(ttl=300, show_spinner=False)
def _cached_top10_tickers():
    snap = load_top10_snapshot()
    if not snap or not snap.get("items"):
        return []
    return [str(item.get("ticker") or "").strip().upper() for item in snap["items"][:10] if item.get("ticker")]


def render_top10_corner_strip():
    """Discreetly display the Top 10 tickers in the top-right corner on every page for authorized users."""
    if not has_full_access():
        return
    tickers = _cached_top10_tickers()
    if not tickers:
        return
    items_html = " &middot; ".join(
        f'<span style="font-weight:700;color:#0f172a;">{escape(sym)}</span>' for sym in tickers
    )
    st.markdown(
        '<div class="top10-corner-strip" aria-label="Top 10 tickers" '
        'style="text-align:right;font-size:0.78rem;line-height:1.45;color:#64748b;'
        'margin-top:0.2rem;letter-spacing:0.01em;">'
        f'<span style="font-weight:650;color:#475569;margin-right:0.3rem;">Top 10:</span>{items_html}'
        "</div>",
        unsafe_allow_html=True,
    )


def _default_projection_date(last: date) -> date:
    anchor = max(last, date.today())
    year = min(anchor.year + 3, date.max.year)
    try:
        return anchor.replace(year=year)
    except ValueError:
        return anchor.replace(year=year, day=28)


def _open_in_backtesting(symbol: str):
    """Load the clicked ticker into Page 4's session state and navigate to 4 · Backtesting."""
    history = load_stock_history(symbol, start_date="1900-01-01", tiingo_only=True)
    last = date.fromisoformat(history["dates"][-1])
    st.session_state["bt_workspace_primary"] = history
    st.session_state["bt_workspace_top_primary_input"] = history["symbol"]
    st.session_state["bt_workspace_chart_removed"] = False
    st.session_state["bt_workspace_error"] = None
    st.session_state.pop("bt_workspace_locked_ticker", None)
    st.session_state["bt_workspace_projection_date"] = _default_projection_date(last)
    target = st.session_state.get("_nav_page_backtesting")
    if target is not None:
        st.switch_page(target)


@st.cache_data(ttl=3600, show_spinner=False)
def _history(symbol):
    return load_stock_history(symbol, start_date="1900-01-01", tiingo_only=True)


@st.cache_data(ttl=3600, show_spinner=False)
def _at_threshold(symbol, oversold_pct):
    """The backtest-derived columns for buying at least this far below the mean."""
    history = _history(symbol)
    adf_pvalue = analyze_evidence(history).get("adf_pvalue")
    result = backtest_oversold_level(history, oversold_pct)
    if not result.get("episode_count"):
        return {}
    adjusted = compute_reversion_adjusted_returns(result, adf_pvalue)
    return {h["short_label"]: h["adjusted"] for h in adjusted.get("horizons") or []}


def _live_row(item):
    """A saved Top 10 row with its current-state figures taken from the live price."""
    symbol = str(item.get("ticker") or "")
    row = {**item, "pct_text": "Live price unavailable", "basis": "",
           "adjusted_1y": None, "adjusted_3y": None, "sharpe_1y": None, "kelly_fraction": None}
    try:
        current = live_state.reading(_history(symbol))
        if current is None:
            return row
        direction = "below" if current["gap"] < 0 else "above"
        row.update(pct_text=f"{abs(current['gap']):.1f}% {direction}", basis=current["basis"])
        threshold = round(abs(current["gap"]), 1) if current["gap"] < 0 else 0
        if threshold > 0:
            horizons = _at_threshold(symbol, threshold)
            risk = compute_risk_metrics(
                _history(symbol)["prices"], horizons.get("1Y"), verdict=item.get("verdict"),
                adf_pvalue=analyze_evidence(_history(symbol)).get("adf_pvalue"))
            row.update(adjusted_1y=horizons.get("1Y"), adjusted_3y=horizons.get("3Y"),
                       sharpe_1y=risk["sharpe_1y"], kelly_fraction=risk["kelly_fraction"])
    except Exception:
        row["pct_text"] = "Unavailable"
    return row


def render_top10_workspace():
    """The saved nightly Top 10 list, with current figures from live prices."""
    if not has_full_access():
        render_ticker_unlock("Top 10")
        return

    st.markdown(
        """
        <style>
        .t10-title { font-size: clamp(2.0rem, 4.8vw, 3.1rem); font-weight: 900; letter-spacing: -0.04em; color: #111; margin: 0.1rem 0 0.2rem; }
        .t10-updated { font-size: 0.95rem; color: #475569; margin-bottom: 0.9rem; font-weight: 600; }
        .t10-hdr { font-size: 0.82rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.04em; color: #334155; padding-bottom: 0.35rem; border-bottom: 2px solid #cbd5e1; }
        .t10-cell { font-size: 0.94rem; color: #111; font-variant-numeric: tabular-nums; padding-top: 0.32rem; }
        .t10-bold { font-weight: 800; color: #166534; }
        </style>
        <div class="t10-title">TOP 10</div>
        """,
        unsafe_allow_html=True,
    )

    snapshot = load_top10_snapshot()
    if not snapshot or not snapshot.get("items"):
        st.caption("Updated: —")
        st.info(
            "No saved Top 10 snapshot is available yet. The nightly job runs after market close (~6 PM ET)."
        )
        return

    run_date = str(snapshot.get("run_date") or "—")
    st.markdown(f'<div class="t10-updated">Updated: {run_date}</div>', unsafe_allow_html=True)

    live_state.keep_current([item.get("ticker") for item in snapshot["items"][:10]])
    with ThreadPoolExecutor(max_workers=5) as pool:
        live_rows = list(pool.map(_live_row, snapshot["items"][:10]))

    col_widths = [0.45, 0.95, 2.0, 1.05, 1.8, 1.05, 1.05, 1.05, 0.95, 1.05]
    headers = [
        "#", "Ticker", "Name", "% vs Mean (live)", "Verdict",
        "Adjusted 1Y", "Adjusted 3Y", "Volatility (ann.)", "Sharpe (1Y)", "Kelly fraction",
    ]
    hdr_cols = st.columns(col_widths)
    for col, title in zip(hdr_cols, headers):
        col.markdown(f'<div class="t10-hdr">{title}</div>', unsafe_allow_html=True)

    for idx, item in enumerate(live_rows, start=1):
        sym = str(item.get("ticker") or "")
        name = str(item.get("name") or sym)
        pct_text = item["pct_text"]
        if item["basis"]:
            pct_text += f'<br><small>{escape(item["basis"])}</small>'
        verdict = str(item.get("verdict") or "—")
        adj_1y = _fmt_signed_pct(item.get("adjusted_1y"))
        adj_3y = _fmt_signed_pct(item.get("adjusted_3y"))
        vol_txt = format_volatility(item.get("volatility_ann"))
        sharpe_txt = format_sharpe(item.get("sharpe_1y"))
        kelly_txt = format_kelly(item.get("kelly_fraction"))

        cols = st.columns(col_widths, vertical_alignment="center")
        cols[0].markdown(f'<div class="t10-cell"><strong>{idx}</strong></div>', unsafe_allow_html=True)
        if cols[1].button(sym, key=f"top10_open_{idx}_{sym}", use_container_width=True):
            _open_in_backtesting(sym)
        cols[2].markdown(f'<div class="t10-cell">{name}</div>', unsafe_allow_html=True)
        cols[3].markdown(f'<div class="t10-cell">{pct_text}</div>', unsafe_allow_html=True)
        cols[4].markdown(f'<div class="t10-cell">{verdict}</div>', unsafe_allow_html=True)
        cols[5].markdown(f'<div class="t10-cell t10-bold">{adj_1y}</div>', unsafe_allow_html=True)
        cols[6].markdown(f'<div class="t10-cell">{adj_3y}</div>', unsafe_allow_html=True)
        cols[7].markdown(f'<div class="t10-cell">{vol_txt}</div>', unsafe_allow_html=True)
        cols[8].markdown(f'<div class="t10-cell">{sharpe_txt}</div>', unsafe_allow_html=True)
        cols[9].markdown(f'<div class="t10-cell">{kelly_txt}</div>', unsafe_allow_html=True)
