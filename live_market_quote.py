"""SOXL quotes from the owner's configured Tiingo API key."""
import streamlit as st


@st.cache_data(ttl=20, show_spinner=False)
def fetch_live_quote():
    # Do not catch failures here: callers must display an error, never substitute
    # another provider, a historical close, or a previously successful quote.
    from tiingo_market_data import fetch_quote
    return fetch_quote("SOXL")


def refresh_page_quote():
    """Fetch the one quote every figure on this page uses; None if unavailable."""
    from tiingo_market_data import TiingoError
    try:
        quote = fetch_live_quote()
    except (TiingoError, OSError):
        quote = None
    st.session_state["_page_quote"] = quote
    return quote


def page_quote():
    if "_page_quote" in st.session_state:
        return st.session_state["_page_quote"]
    return refresh_page_quote()
