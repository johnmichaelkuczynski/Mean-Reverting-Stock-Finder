from market_indices import INDICES, index_symbol
from stock_chart_api import normalize_stock_symbol


def test_index_names_and_symbols_resolve():
    for typed in ("PHLX", "^SOX", "phlx semiconductor", "SOX"):
        assert normalize_stock_symbol(typed) == "SOX"
    assert normalize_stock_symbol("S&P 500") == "SPX"
    assert normalize_stock_symbol("dow jones") == "DJIA"
    assert normalize_stock_symbol("Nasdaq 100") == "NDX"
    for symbol, (code, name, _) in INDICES.items():
        assert {index_symbol(symbol), index_symbol(code), index_symbol(name)} == {symbol}


def test_stock_tickers_are_not_taken_over():
    for ticker in ("DOW", "COMP", "DAX", "AAPL", "BRK.B", "SOXL", "SOXX", "SPY"):
        assert index_symbol(ticker) is None
