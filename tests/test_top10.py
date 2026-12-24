"""Tests for the Top 10 universe, incremental cache, nightly worker, and page."""
from datetime import date, datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import top10_store
import top10_worker


def test_static_universe_has_about_1000_unique_tickers_and_major_etfs():
    tickers, names = top10_store.load_universe()
    assert 950 <= len(tickers) <= 1150
    assert len(tickers) == len(set(tickers))
    for required in ("SOXL", "TQQQ", "QQQ", "SPY", "SOXX"):
        assert required in tickers
        assert names.get(required)


def test_incremental_history_fetches_full_once_then_delta_only(tmp_path, monkeypatch):
    monkeypatch.setattr(top10_store, "HISTORY_CACHE_DIR", tmp_path)
    calls = []

    def fake_load(sym, start_date="1900-01-01", tiingo_only=True):
        calls.append((sym, start_date))
        if start_date == "1900-01-01":
            return {"symbol": sym, "dates": ["2026-12-10", "2026-12-11"], "prices": [10.0, 11.0], "through": "2026-12-11"}
        return {"symbol": sym, "dates": ["2026-12-14"], "prices": [12.0], "through": "2026-12-14"}

    monkeypatch.setattr(top10_store, "load_stock_history", fake_load)

    first = top10_store.load_incremental_history("TEST", today=date(2026, 12, 11))
    assert calls == [("TEST", "1900-01-01")]
    assert first["dates"] == ["2026-12-10", "2026-12-11"]

    # Next trading day: fetches ONLY starting 2026-12-12
    second = top10_store.load_incremental_history("TEST", today=date(2026, 12, 14))
    assert calls == [("TEST", "1900-01-01"), ("TEST", "2026-12-12")]
    assert second["dates"] == ["2026-12-10", "2026-12-11", "2026-12-14"]
    assert second["prices"] == [10.0, 11.0, 12.0]


def test_nightly_scan_skips_errors_and_saves_only_top_10(monkeypatch):
    fake_tickers = [f"T{i:02d}" for i in range(15)]
    fake_names = {t: f"Company {t}" for t in fake_tickers}
    monkeypatch.setattr(top10_worker, "load_universe", lambda: (fake_tickers, fake_names))
    saved = {}
    monkeypatch.setattr(top10_worker, "save_top10_snapshot", lambda snap: saved.update(snap))

    def fake_eval(sym, name="", today=None):
        idx = int(sym[1:])
        if idx == 3:
            raise RuntimeError("boom")
        if idx == 4:
            return None  # above mean
        return {
            "ticker": sym, "name": name, "pct_below_mean": 30.0 + idx,
            "verdict": "WINNER", "adjusted_1y": idx / 10.0, "adjusted_3y": idx / 5.0,
        }

    monkeypatch.setattr(top10_worker, "evaluate_ticker_for_top10", fake_eval)
    snap = top10_worker.run_top10_scan(max_workers=2, run_date_str="2026-12-14")
    assert snap["run_date"] == "2026-12-14"
    assert len(snap["items"]) == 10
    assert saved["items"][0]["ticker"] == "T14"
    assert saved["items"][0]["rank"] == 1
    assert saved["items"][-1]["rank"] == 10


def test_nightly_schedule_runs_once_after_6pm_et_on_weekdays():
    et = ZoneInfo("America/New_York")
    assert not top10_worker._should_run_nightly(datetime(2026, 12, 14, 17, 59, tzinfo=et), None)
    assert top10_worker._should_run_nightly(datetime(2026, 12, 14, 18, 0, tzinfo=et), "2026-12-11")
    assert not top10_worker._should_run_nightly(datetime(2026, 12, 14, 19, 30, tzinfo=et), "2026-12-14")
    # Weekend: Saturday
    assert not top10_worker._should_run_nightly(datetime(2026, 12, 12, 19, 0, tzinfo=et), None)


def test_top10_page_renders_saved_snapshot_and_enforces_access(monkeypatch):
    from streamlit.testing.v1 import AppTest

    sample_snap = {
        "run_date": "2026-12-14",
        "items": [
            {
                "rank": 1, "ticker": "SOXL", "name": "Direxion Daily Semiconductor Bull 3X Shares",
                "pct_below_mean": 59.6, "verdict": "WINNER", "adjusted_1y": 0.94, "adjusted_3y": 1.822,
            },
        ],
    }
    current = {"gap": -59.6, "percentile": 1.0, "basis": "at $30.00 · today"}
    monkeypatch.setattr("top10_workspace._history", lambda symbol: {"symbol": symbol, "prices": [30.0]})
    monkeypatch.setattr("top10_workspace.live_state.reading", lambda history: current)
    monkeypatch.setattr("top10_workspace._at_threshold", lambda symbol, pct: {"1Y": 0.94, "3Y": 1.822})
    monkeypatch.setattr("top10_workspace.analyze_evidence", lambda history: {})
    monkeypatch.setattr("top10_workspace.live_state.keep_current", lambda symbols: None)
    with patch("top10_workspace.load_top10_snapshot", return_value=sample_snap):
        app = AppTest.from_string("""
from top10_workspace import render_top10_workspace
render_top10_workspace()
""", default_timeout=30).run()
        assert not app.exception, app.exception
        html = "\n".join(m.value for m in app.markdown)
        assert "Updated: 2026-12-14" in html
        assert "+94.0%" in html
        assert "+182.2%" in html
        assert any(b.label == "SOXL" for b in app.button)

    # Non-paid user sees the standard paid unlock gate
    with patch("top10_workspace.has_full_access", return_value=False):
        app_locked = AppTest.from_string("""
from top10_workspace import render_top10_workspace
render_top10_workspace()
""", default_timeout=30).run()
        assert not app_locked.exception, app_locked.exception
        assert any(b.label == "Get full access" for b in app_locked.button)


def test_top10_falls_back_to_bundled_seed_when_db_and_cache_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr(top10_store, "database_url", lambda: None)
    monkeypatch.setattr(top10_store, "LOCAL_SNAPSHOT_PATH", tmp_path / "missing.json")
    snap = top10_store.load_top10_snapshot()
    assert snap is not None
    assert len(snap["items"]) == 10
    assert snap["items"][0]["ticker"] == "SOXL"


def test_top10_corner_strip_renders_all_ten_tickers_and_respects_access():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string("""
from top10_workspace import render_top10_corner_strip
render_top10_corner_strip()
""", default_timeout=30).run()
    assert not app.exception, app.exception
    html = "\n".join(m.value for m in app.markdown)
    assert "top10-corner-strip" in html
    assert "Top 10:" in html
    for sym in ("SOXL", "NFLX", "TQQQ", "TECL", "MEDP"):
        assert sym in html

    with patch("top10_workspace.has_full_access", return_value=False):
        app_locked = AppTest.from_string("""
from top10_workspace import render_top10_corner_strip
render_top10_corner_strip()
""", default_timeout=30).run()
        assert not app_locked.exception, app_locked.exception
        assert not any("top10-corner-strip" in m.value for m in app_locked.markdown)
