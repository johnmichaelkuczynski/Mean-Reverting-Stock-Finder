"""Major market indices: the names people type, and the Yahoo code for each."""
import re

# symbol: (Yahoo code, display name, other accepted names). Names that are also
# real stock or fund tickers (DOW, COMP, DAX) are deliberately left out.
INDICES = {
    "SOX": ("^SOX", "PHLX Semiconductor Index",
            "PHLX, PHLX Semiconductor, PHLX SOX, Semiconductor Index, Philadelphia Semiconductor Index"),
    "SPX": ("^GSPC", "S&P 500", "S&P, SP500, GSPC, S&P 500 Index"),
    "DJIA": ("^DJI", "Dow Jones Industrial Average", "DJI, Dow Jones, Dow 30"),
    "IXIC": ("^IXIC", "Nasdaq Composite", "Nasdaq, Nasdaq Composite Index"),
    "NDX": ("^NDX", "Nasdaq-100", "Nasdaq 100 Index"),
    "RUT": ("^RUT", "Russell 2000", "Russell, Russell 2000 Index"),
    "OEX": ("^OEX", "S&P 100", "SP100"),
    "SP400": ("^MID", "S&P MidCap 400", "S&P 400"),
    "NYA": ("^NYA", "NYSE Composite", "NYSE"),
    "VIX": ("^VIX", "CBOE Volatility Index", "Volatility Index"),
    "FTSE": ("^FTSE", "FTSE 100", "FTSE100"),
    "N225": ("^N225", "Nikkei 225", "Nikkei"),
    "GDAXI": ("^GDAXI", "DAX (Germany)", "DAX Index, German DAX"),
    "CAC40": ("^FCHI", "CAC 40", "FCHI"),
    "STOXX50": ("^STOXX50E", "Euro Stoxx 50", "STOXX 50, STOXX50E"),
    "HSI": ("^HSI", "Hang Seng Index", "Hang Seng"),
}


def _key(value):
    return re.sub(r"[\s^&._-]+", "", str(value or "").upper())


_ALIASES = {
    _key(alias): symbol
    for symbol, (code, name, others) in INDICES.items()
    for alias in (symbol, code, name, *others.split(","))
}


def index_symbol(value):
    """Return the app's symbol for a major index, or None."""
    text = str(value or "").strip()
    # Dotted and hyphenated inputs are share classes or exchange codes.
    if re.fullmatch(r"[A-Za-z0-9]+[.-][A-Za-z]{1,3}", text):
        return None
    return _ALIASES.get(_key(text))
