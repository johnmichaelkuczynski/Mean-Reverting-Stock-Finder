from collections import OrderedDict
from datetime import datetime, time
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import streamlit as st

from signal_config import (
    DEFAULT_THRESHOLDS,
    OLD_THRESHOLDS,
    RATING_THRESHOLDS,
    SIGNAL_COLORS,
    SIGNAL_DISPLAY_LABELS,
    rating_bands,
    rating_threshold_description,
)


TIMEFRAMES = OrderedDict([
    ("1 Week", 5),
    ("1 Month", 21),
    ("3 Months", 63),
    ("6 Months", 126),
    ("1 Year", 252),
    ("2 Years", 504),
    ("3 Years", 756),
    ("5 Years", 1260),
    ("10 Years", 2520),
    ("All Time", None),
])

# Long periods intentionally carry more influence than short-term noise.
TIMEFRAME_WEIGHTS = {
    "1 Week": 1.0,
    "1 Month": 1.0,
    "3 Months": 1.25,
    "6 Months": 1.25,
    "1 Year": 1.5,
    "2 Years": 1.5,
    "3 Years": 1.75,
    "5 Years": 1.75,
    "10 Years": 2.0,
    "All Time": 2.0,
}

def display_signal_label(signal):
    return SIGNAL_DISPLAY_LABELS.get(signal, signal)


def completed_close_history(price_data, now=None):
    """Return SOXL closes through the latest completed regular session."""
    if price_data is None or price_data.empty:
        return pd.Series(dtype=float, name="Close")
    column = "Close" if "Close" in price_data.columns else price_data.columns[0]
    closes = pd.to_numeric(price_data[column], errors="coerce").dropna()
    index = pd.to_datetime(closes.index)
    if getattr(index, "tz", None) is not None:
        index = index.tz_localize(None)
    closes.index = index
    closes = closes[
        ~closes.index.duplicated(keep="last")
    ].sort_index()
    closes = closes[(closes > 0) & (closes.index >= pd.Timestamp("2010-01-01"))]

    eastern_now = now or datetime.now(ZoneInfo("America/New_York"))
    if eastern_now.tzinfo is None:
        eastern_now = eastern_now.replace(tzinfo=ZoneInfo("America/New_York"))
    if (
        not closes.empty
        and closes.index[-1].date() >= eastern_now.date()
        and eastern_now.time() < time(16, 0)
    ):
        closes = closes.iloc[:-1]
    return closes.copy()


def price_range_percentile(closes):
    values = pd.Series(closes).dropna()
    if values.empty:
        return np.nan, np.nan, np.nan, np.nan
    current = float(values.iloc[-1])
    low = float(values.min())
    high = float(values.max())
    if not np.isfinite(low) or not np.isfinite(high):
        return np.nan, current, low, high
    if len(values) < 2 or high <= low:
        return np.nan, current, low, high
    percentile = (current - low) / (high - low) * 100.0
    return float(np.clip(percentile, 0.0, 100.0)), current, low, high


def condition_from_percentile(percentile):
    if not np.isfinite(percentile):
        return "Insufficient history"
    if percentile < 20:
        return "Oversold"
    if percentile > 80:
        return "Overbought"
    return "Neutral"


def signal_from_percentile(percentile, thresholds=DEFAULT_THRESHOLDS):
    if not np.isfinite(percentile):
        return "INSUFFICIENT HISTORY"
    strong_buy, buy, sell, strong_sell = thresholds
    if percentile <= strong_buy:
        return "STRONG BUY"
    if percentile <= buy:
        return "BUY"
    if percentile < sell:
        return "DO NOTHING"
    if percentile < strong_sell:
        return "SELL"
    return "STRONG SELL"


def compute_timeframe_readings(price_data, now=None):
    closes = completed_close_history(price_data, now=now)
    rows = []
    for label, sessions in TIMEFRAMES.items():
        if sessions is None:
            period = closes
        elif len(closes) >= sessions:
            period = closes.iloc[-sessions:]
        else:
            period = pd.Series(dtype=float)
        percentile, current, low, high = price_range_percentile(period)
        rows.append({
            "Timeframe": label,
            "Percentile": percentile,
            "Condition": condition_from_percentile(percentile),
            "Signal": signal_from_percentile(percentile).title(),
            "Current close": current,
            "Period low": low,
            "Period high": high,
            "Sessions": len(period),
        })
    return pd.DataFrame(rows), closes


def composite_signal(readings, weights=None, thresholds=DEFAULT_THRESHOLDS):
    valid = readings[pd.to_numeric(
        readings["Percentile"], errors="coerce"
    ).notna()]
    if valid.empty:
        return {"percentile": np.nan, "signal": "INSUFFICIENT HISTORY"}
    weight_map = weights or TIMEFRAME_WEIGHTS
    weights = np.array([
        weight_map[row["Timeframe"]]
        for _, row in valid.iterrows()
    ])
    percentile = float(np.average(valid["Percentile"], weights=weights))
    return {
        "percentile": percentile,
        "signal": signal_from_percentile(percentile, thresholds),
    }


def _signal_card(percentile, signal, gap, basis=""):
    marker = float(np.clip(percentile, 0.0, 100.0))
    color = SIGNAL_COLORS.get(signal, "#64748b")
    display_signal = display_signal_label(signal)
    if percentile <= RATING_THRESHOLDS["buy_max"]:
        reading = "a buy-side reading for a 6–12 month hold"
    elif percentile <= RATING_THRESHOLDS["possible_buy_max"]:
        reading = "suggesting a possible entry for a 6–12 month hold"
    elif percentile < RATING_THRESHOLDS["possible_sell_min"]:
        reading = "with no strong long-term buy or sell reading"
    else:
        reading = "a reason for caution over a 6–12 month hold"
    explanation = (
        f"SOXL is {abs(gap):.1f}% {'BELOW' if gap < 0 else 'ABOVE'} its mean trendline "
        f"({percentile:.1f}th percentile), {reading}."
    )
    if basis:
        explanation += f"<br><small>{basis}</small>"
    bands = rating_bands()
    bar_segments = "".join(
        f'<div title="{band["label"]}" style="width:{band["width"]:g}%;background:{band["color"]};"></div>'
        for band in bands
    )
    return f"""
    <div style="border:1px solid #e2e8f0;border-radius:10px;padding:12px 16px;
                background:#ffffff;margin:4px 0 6px;">
      <div style="font-size:1rem;color:#475569;letter-spacing:.03em;
                  font-weight:800;">6–12 MONTH OUTLOOK</div>
      <div style="font-size:2.5rem;line-height:1.1;font-weight:850;color:{color};margin:2px 0;">
        {display_signal}
      </div>
      <p style="font-size:1.125rem;line-height:1.3;color:#334155;margin:4px 0 6px;">{explanation}</p>
      <div style="position:relative;padding-top:8px;">
        <div style="display:flex;height:16px;border-radius:8px;overflow:hidden;">
          {bar_segments}
        </div>
        <div style="position:absolute;left:calc({marker:.2f}% - 8px);top:0;
                    width:16px;height:28px;border-radius:5px;background:#111827;
                    border:3px solid white;box-shadow:0 1px 5px rgba(0,0,0,.4);">
        </div>
      </div>
    </div>
    """


def _current_reading(closes, quote):
    """Gap and percentile at the live price only; never the last close."""
    from mean_trend import live_reading, quote_day
    price = (quote or {}).get("price")
    if len(closes) and price and np.isfinite(float(price)) and float(price) > 0:
        gap, percentile = live_reading(closes, float(price), quote_day(quote))
        stamp = quote.get("observed_label") or quote["observed_at"]
        return {"gap": gap, "percentile": percentile,
                "basis": f"At ${float(price):,.2f} · {stamp}"}
    return {"gap": np.nan, "percentile": np.nan, "basis": "Live price unavailable"}


def _long_summary(gap, percentile):
    reading = (
        "a buy-side reading for a 6–12 month hold"
        if percentile <= RATING_THRESHOLDS["buy_max"] else
        "a possible entry for a 6–12 month hold"
        if percentile <= RATING_THRESHOLDS["possible_buy_max"] else
        "no strong long-term buy or sell reading"
        if percentile < RATING_THRESHOLDS["possible_sell_min"] else
        "be cautious about a 6–12 month entry"
    )
    return f"{abs(gap):.1f}% {'below' if gap < 0 else 'above'} its mean trendline: {reading}"


def _render_outlook_card(gap, percentile, basis):
    if not np.isfinite(percentile):
        st.warning("6–12 month outlook: live price unavailable.")
        return
    st.markdown(
        _signal_card(percentile, signal_from_percentile(percentile), gap, basis),
        unsafe_allow_html=True,
    )
    with st.expander("How the 6–12 month outlook is calculated"):
        st.write(
            f"Mean-trendline percentile: {percentile:.1f}% · "
            f"{abs(gap):.1f}% {'below' if gap < 0 else 'above'} the mean · "
            f"{basis}"
        )
        st.write("Scale: " + " · ".join(band["label"] for band in rating_bands()))
        st.caption(
            "The mean trendline is the one on the Backtesting page. The percentile is the share of days "
            "at or further below that trendline than today's price. "
            + rating_threshold_description()
        )


def render_landing_signal(price_data, saved=None, quote=None, after_chart=None,
                          mean_closes=None):
    if saved is None:
        readings, closes = compute_timeframe_readings(price_data)
        result = composite_signal(readings)
    else:
        readings = pd.DataFrame(saved["readings"])
        closes = price_data["Close"].loc[:saved["close_date"]]
        # Saved percentiles remain valid when the displayed rating bands change.
        result = {
            **saved["composite"],
            "signal": signal_from_percentile(saved["composite"]["percentile"]),
        }
    # The outlook and its track record use the Backtesting page's mean trendline.
    outlook_closes = closes if mean_closes is None else completed_close_history(mean_closes)
    reading = _current_reading(outlook_closes, quote)
    result = {"percentile": reading["percentile"],
              "signal": signal_from_percentile(reading["percentile"])}
    if closes.empty:
        st.warning("The daily SOXL signal is unavailable until price history loads.")
        return st.container()

    st.markdown("### SOXL Daily Signal")
    from short_term_signal_ui import render_short_term_signal, render_full_signal_report
    def latest_reading():
        from live_market_quote import page_quote
        return _current_reading(outlook_closes, page_quote())

    available = bool(np.isfinite(result["percentile"]))
    current_rating = display_signal_label(result["signal"]) if available else ""

    @st.fragment(run_every="30s")
    def summary_line():
        current = latest_reading()
        if not np.isfinite(current["percentile"]):
            st.markdown("**Live price unavailable — no current reading.**")
            return
        st.markdown(f"**{_long_summary(current['gap'], current['percentile'])}.** {current['basis']}")

    @st.fragment(run_every="30s")
    def outlook_card():
        current = latest_reading()
        now = (display_signal_label(signal_from_percentile(current["percentile"]))
               if np.isfinite(current["percentile"]) else "")
        if now != current_rating:
            st.rerun(scope="app")  # the historical outlook beside it must match
        _render_outlook_card(current["gap"], current["percentile"], current["basis"])

    summary_line()

    long_term, short_term = st.columns(2)
    with long_term:
        outlook_card()
    with short_term:
        if saved is None:
            render_short_term_signal(outlook_closes, current_rating=current_rating)
        else:
            render_short_term_signal(outlook_closes, saved=saved, current_rating=current_rating)
    chart_slot = st.container()
    if after_chart is not None:
        after_chart()
    from price_scenario_ui import render_price_scenario
    quote_price = (quote or {}).get("price")
    if quote_price and np.isfinite(float(quote_price)) and float(quote_price) > 0:
        scenario_price = float(quote_price)
        observed = (quote or {}).get("observed_at") or "timestamp unavailable"
        quote_label = (
            f"Latest available SOXL quote: ${scenario_price:,.2f} · Observed: {observed}. "
            "Same saved snapshot as the market summary above."
        )
        render_price_scenario(closes, scenario_price, quote_label)
    else:
        st.warning("Live price unavailable — no price scenario from the current price.")
    render_full_signal_report()
    from signal_scorecard_ui import render_rating_scorecard
    render_rating_scorecard(outlook_closes, current_rating)

    st.markdown("#### Multi-timeframe overbought/oversold")

    @st.fragment(run_every="30s")
    def timeframe_table():
        from live_market_quote import page_quote
        current = page_quote() or {}
        if not current.get("price"):
            st.warning("Live price unavailable — no current overbought/oversold readings.")
            return
        from mean_trend import quote_day
        day = pd.Timestamp(quote_day(current))
        series = outlook_closes[outlook_closes.index < day].copy()
        series.loc[day] = float(current["price"])
        table, _ = compute_timeframe_readings(
            pd.DataFrame({"Close": series}), now=datetime(2200, 1, 1))
        table["Percentile"] = table["Percentile"].map(
            lambda value: f"{value:.1f}%" if np.isfinite(value) else "N/A"
        )
        st.caption(f"At ${float(current['price']):,.2f} · "
                   f"{current.get('observed_label') or current.get('observed_at')}")
        st.dataframe(
            table,
            width="stretch",
            hide_index=True,
            column_order=["Timeframe", "Percentile", "Condition"],
            column_config={
                "Percentile": st.column_config.TextColumn(
                    help="(Current price − period low) ÷ (period high − period low) × 100"
                ),
                "Condition": st.column_config.TextColumn(
                    help="Oversold below 20%; Neutral from 20% through 80%; Overbought above 80%."
                ),
            },
        )

    timeframe_table()
    st.caption(
        "This table shows where the latest live price sits between each period's low and high. "
        "The 6–12 month outlook above uses the mean trendline instead."
    )
    with st.expander("Calculation and signal thresholds"):
        st.markdown(
            f"""
For every timeframe:

`(current close − minimum close) ÷ (maximum close − minimum close) × 100`

**Condition labels:** Oversold below 20%; Neutral from 20% through 80%;
Overbought above 80%.

**Long-term signal (6–12 months), by mean-trendline percentile:** {rating_threshold_description()}

The dashboard uses completed daily closing prices beginning in 2010.
            """
        )
    return chart_slot