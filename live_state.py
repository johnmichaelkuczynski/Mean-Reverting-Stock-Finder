"""Current-state figures from the live price. Only hit odds may fall back, labelled."""
import numpy as np
import pandas as pd
import streamlit as st

from crypto_assets import format_asset_price
from mean_trend import live_reading, quote_day
import mean_reversion_readout

UNAVAILABLE = "Live price unavailable"


def price_basis(quote):
    """The price and time a figure used."""
    return (f"at {format_asset_price(quote['price'])} · "
            f"{quote.get('observed_label') or quote['observed_at']}")


def reading(history, quote=None):
    """% from the Backtesting mean line and percentile at the live price, or None."""
    quote = quote or mean_reversion_readout._current_quote(str(history["symbol"]))
    try:
        price = float(quote["price"])
        day = quote_day(quote)
        closes = pd.Series(history["prices"], index=pd.to_datetime(history["dates"]), dtype=float)
        if not np.isfinite(price) or price <= 0:
            return None
        gap, percentile = live_reading(closes, price, day)
    except (TypeError, KeyError, ValueError, IndexError):
        return None
    return {"gap": gap, "percentile": percentile, "price": price,
            "mean": price / (1 + gap / 100), "day": day, "basis": price_basis(quote)}


def live_model(model, current):
    """Start hit probabilities at the live price, else at the last daily close."""
    if not model:
        return model
    if current is None:
        return {**model, "price_note": "Live price unavailable: using the last daily close "
                f"{format_asset_price(model['latest_price'])} from {model['last_date']}."}
    return {**model, "latest_price": current["price"]}


def keep_current(symbols):
    """Rerun the page when a price shown on it has moved."""
    def prices():
        return tuple((mean_reversion_readout._current_quote(str(s)) or {}).get("price") for s in symbols)

    st.session_state["_shown_prices"] = prices()

    @st.fragment(run_every="30s")
    def watch():
        if prices() != st.session_state.get("_shown_prices"):
            st.rerun(scope="app")

    watch()
