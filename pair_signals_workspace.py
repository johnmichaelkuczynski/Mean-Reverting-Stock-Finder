"""The Pair Signals page."""
import math
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import live_state
import pair_signals as pairs
from stock_chart_api import load_stock_history, normalize_stock_symbol
from ticker_access import can_analyze_ticker, render_ticker_unlock

_COLORS = ("#2563eb", "#d97706")
_DIRECTIONS = ("at or above", "at or below")


@st.cache_data(ttl=3600, show_spinner=False)
def _history(symbol):
    history = load_stock_history(symbol, start_date="1900-01-01", tiingo_only=True)
    if history.get("symbol") != symbol:
        raise ValueError("The price feed returned a different ticker.")
    return history


@st.cache_data(ttl=3600, show_spinner=False)
def _scores(closes):
    return pairs.daily_scores(closes)


@st.cache_data(ttl=3600, show_spinner=False)
def _outcomes(closes, months):
    return pairs.forward_outcomes(closes, months)


def _security(symbol):
    """Completed closes and daily scores, plus today's live reading when available."""
    history = _history(symbol)
    current = live_state.reading(history)
    today = current["day"] if current else datetime.now(ZoneInfo("America/New_York")).date()
    closes = pairs.closes_series(history, today)
    scores = _scores(closes)
    prices = closes
    if current:
        day = pd.Timestamp(current["day"])
        prices = pd.concat([closes, pd.Series([current["price"]], index=[day])])
        if len(scores):
            scores = pd.concat([scores, pd.Series([current["gap"]], index=[day])])
    return {"symbol": symbol, "closes": closes, "prices": prices, "scores": scores,
            "current": current}


def _score_text(value):
    return f"{abs(value):.1f}% {'above' if value >= 0 else 'below'} mean"


def _condition(column, slot, item):
    """One security's condition, defaulting to today's live reading."""
    symbol, current = item["symbol"], item["current"]
    direction_key, level_key = f"ps_direction_{slot}_{symbol}", f"ps_level_{slot}_{symbol}"
    seeded = f"ps_seeded_{slot}_{symbol}"
    # Streamlit drops widget values when the page is left; keep the user's choice.
    for key in (direction_key, level_key):
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]
    if current and (not st.session_state.get(seeded) or level_key not in st.session_state):
        above = current["gap"] > 0
        st.session_state[direction_key] = _DIRECTIONS[0 if above else 1]
        # Round outward so today's own reading satisfies its default condition.
        rounding = math.floor if above else math.ceil
        st.session_state[level_key] = rounding(current["gap"] * 10) / 10
        st.session_state[seeded] = True
    with column:
        st.markdown(f"**{symbol}**")
        if current:
            st.caption(f"Today: {_score_text(current['gap'])} {current['basis']}")
        else:
            st.warning(f"{symbol}: live price unavailable — no score for today. Enter a number.")
        direction = st.selectbox(f"{symbol} score is", _DIRECTIONS, key=direction_key)
        level = st.number_input(
            f"{symbol} score (% from mean; negative = below)", step=1.0, format="%.1f",
            key=level_key, **({} if level_key in st.session_state else {"value": None}))
    return direction, level


def _figure(a, b, start, end, starts):
    figure = make_subplots(
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.06, row_heights=[0.58, 0.42],
        specs=[[{"secondary_y": True}], [{}]])
    for index, item in enumerate((a, b)):
        name, color = item["symbol"], _COLORS[index]
        prices = item["prices"].loc[start:end]
        figure.add_trace(go.Scatter(x=prices.index, y=prices, name=f"{name} price",
                                    line={"color": color, "width": 1.4},
                                    hovertemplate="$%{y:,.2f}"),
                         row=1, col=1, secondary_y=bool(index))
        scores = item["scores"].loc[start:end]
        figure.add_trace(go.Scatter(x=scores.index, y=scores, name=f"{name} score",
                                    line={"color": color, "width": 1.2},
                                    hovertemplate="%{y:+.1f}%"), row=2, col=1)
        figure.update_yaxes(type="log", title_text=f"{name} price (log)", title_font_color=color,
                            tickfont_color=color, tickformat="$,~g", row=1, col=1, secondary_y=bool(index))
        current = item["current"]
        label = (f"{name} today: {_score_text(current['gap'])} {current['basis']}" if current
                 else f"{name} today: live price unavailable")
        figure.add_annotation(xref="x2 domain", yref="y3 domain", x=0.01, y=0.99 - 0.09 * index,
                              xanchor="left", yanchor="top", showarrow=False, text=label,
                              font={"color": color, "size": 13}, bgcolor="rgba(255,255,255,0.85)")
        if current and start <= pd.Timestamp(current["day"]) <= end:
            figure.add_trace(go.Scatter(
                x=[pd.Timestamp(current["day"])], y=[current["gap"]], mode="markers+text",
                marker={"color": color, "size": 9}, text=[f"{current['gap']:+.1f}%"],
                textposition="middle left", textfont={"color": color}, showlegend=False,
                hoverinfo="skip"), row=2, col=1)
    figure.add_hline(y=0, line_color="#64748b", line_width=1, row=2, col=1)
    for day in starts:  # one line through both graphs
        figure.add_shape(type="line", xref="x", yref="paper", x0=day, x1=day, y0=0, y1=1,
                         line={"color": "rgba(220,38,38,0.55)", "width": 1})
    figure.update_yaxes(title_text="% above / below mean", row=2, col=1)
    shown = a["scores"].loc[start:end].index
    figure.update_xaxes(range=[start, shown.max() + (shown.max() - start) * 0.01])
    figure.update_layout(
        height=760, hovermode="x unified", dragmode="pan", margin={"l": 10, "r": 10, "t": 40, "b": 10},
        legend={"orientation": "h", "y": 1.05},
        uirevision=f"{a['symbol']}-{b['symbol']}-{start:%Y%m%d}-{end:%Y%m%d}")
    return figure


def _percent(value, signed=True):
    if value is None:
        return "—"
    return f"{value:+.1f}%" if signed else f"{value:.1f}%"


def _table(b, days, starts):
    rows = []
    for months in pairs.HORIZONS:
        outcomes = _outcomes(b["closes"], months)
        after, every = pairs.summarize(outcomes, starts), pairs.summarize(outcomes, days)
        rows.append({
            "Period": f"{months} month{'s' if months > 1 else ''}",
            "Occurrences": after["count"],
            "Average return": _percent(after["average"]),
            "Median return": _percent(after["median"]),
            "% positive": _percent(after["positive"], signed=False),
            "Worst drop": _percent(after["worst"]),
            "Reliability": "Too few cases to rely on" if after["count"] < pairs.MIN_CASES else "",
            "All days: count": every["count"],
            "All days: average": _percent(every["average"]),
            "All days: median": _percent(every["median"]),
            "All days: % positive": _percent(every["positive"], signed=False),
            "All days: worst drop": _percent(every["worst"]),
        })
    return pd.DataFrame(rows)


def render_pair_signals_workspace():
    st.title("Pair Signals")
    left, right = st.columns(2)
    entered = (left.text_input("Security A", "SOXL", key="ps_symbol_a"),
               right.text_input("Security B", "QQQ", key="ps_symbol_b"))
    try:
        symbols = [normalize_stock_symbol(value) for value in entered]
    except ValueError as error:
        st.error(str(error))
        return
    if symbols[0] == symbols[1]:
        st.error("Choose two different securities.")
        return
    for symbol in symbols:
        if not can_analyze_ticker(symbol):
            render_ticker_unlock(symbol)
            return
    items = []
    for symbol in symbols:
        try:
            with st.spinner(f"Loading {symbol}…"):
                items.append(_security(symbol))
        except Exception:
            st.error(f"Price history for {symbol} is unavailable.")
            return
    a, b = items
    live_state.keep_current(symbols)

    shared = a["scores"].index.intersection(b["scores"].index)
    if len(shared) < 2:
        st.error("These two securities do not share enough scored history.")
        return
    first, last = shared[0].date(), shared[-1].date()
    start_col, end_col = st.columns(2)
    suffix = f"{symbols[0]}_{symbols[1]}"
    start = start_col.date_input("Start date", first, min_value=first, max_value=last,
                                 key=f"ps_start_{suffix}")
    # A new trading day moves the default end; a chosen earlier end stays.
    end = end_col.date_input("End date (empty = latest)", None, min_value=first, max_value=last,
                             key=f"ps_end_{suffix}")
    start, end = pd.Timestamp(start), pd.Timestamp(end or last)
    days = shared[(shared >= start) & (shared <= end)]
    if not len(days):
        st.error("No shared trading days in that date range.")
        return

    column_a, column_b = st.columns(2)
    direction_a, level_a = _condition(column_a, "a", a)
    direction_b, level_b = _condition(column_b, "b", b)
    if level_a is None or level_b is None:
        starts = days[:0]
        st.info("Enter both numbers to find occurrences.")
    else:
        starts = pairs.occurrence_starts(
            pairs.meets(a["scores"].loc[days], direction_a, level_a)
            & pairs.meets(b["scores"].loc[days], direction_b, level_b))

    st.markdown(f"**{len(starts)} occurrence{'' if len(starts) == 1 else 's'}** "
                f"from {days[0]:%b %d, %Y} to {days[-1]:%b %d, %Y}")
    st.plotly_chart(_figure(a, b, start, end, starts), width="stretch",
                    key=f"ps_chart_{suffix}",
                    config={"scrollZoom": True, "displaylogo": False})

    st.subheader(f"What {b['symbol']} did next")
    st.table(_table(b, days, starts).set_index("Period"))
    st.caption(
        "Score = % above (+) or below (−) the Backtesting page's mean trendline, fitted on each day "
        "using only data up to that day; scoring starts after two years of history. Consecutive "
        "matching days count once, from the first. Returns run from that day's close; periods "
        "without enough later data are left out. Worst drop = lowest close during the period "
        "compared with the starting close, across all cases."
    )
