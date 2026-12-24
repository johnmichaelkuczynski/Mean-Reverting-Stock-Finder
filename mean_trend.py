"""The Backtesting page's mean trendline, shared by the chart and outlook pages."""
import numpy as np
import pandas as pd

from backtesting_engine import DEFAULT_WARMUP_YEARS, walk_forward_fit
from mean_reversion_weights import CONFIG, weighted_fit


def mean_percentiles(closes):
    """Per day: (% above/below the mean, percentile of that gap), no lookahead.

    The last row is what the Backtesting page shows for the same closes.
    """
    values = np.full((len(closes), 2), np.nan)
    if len(closes) >= 2:
        dates, prices, t, slope, intercept = walk_forward_fit(
            {"dates": closes.index, "prices": closes.to_numpy()})
        y = np.log(prices)
        first = int(dates.searchsorted(dates[0] + pd.DateOffset(years=DEFAULT_WARMUP_YEARS)))
        for i in range(max(first, 1), len(prices)):
            residual = y[:i+1] - intercept[i] - slope[i] * t[:i+1]
            values[i] = (np.expm1(residual[i]) * 100,
                         100 * np.mean(residual <= residual[i] + 1e-12))
    return pd.DataFrame(values, index=closes.index, columns=["gap", "percentile"])


def live_reading(closes, price, day):
    """Today's distance from the Backtesting trendline, ranked among past days'."""
    past = closes[closes.index < pd.Timestamp(day)]
    fit = weighted_fit({"dates": closes.index, "prices": closes.to_numpy()})
    distance = np.log(past.to_numpy()) - (fit["intercept"] + fit["slope"] * fit["t"][:len(past)])
    years = (pd.Timestamp(day) - closes.index[0]).days / CONFIG["calendar_days"]
    today = np.log(price) - (fit["intercept"] + fit["slope"] * years)
    return float(np.expm1(today) * 100), float(100 * np.mean(distance <= today))


def quote_day(quote):
    return pd.Timestamp(quote["observed_at"]).tz_convert("America/New_York").date()


def current_gap(history, quote):
    """% above/below the Backtesting trendline at the quoted price, or None."""
    price = (quote or {}).get("price")
    if not price or not np.isfinite(float(price)) or float(price) <= 0 or not quote.get("observed_at"):
        return None
    closes = pd.Series(history["prices"], index=pd.to_datetime(history["dates"]), dtype=float)
    return live_reading(closes, float(price), quote_day(quote))[0]
