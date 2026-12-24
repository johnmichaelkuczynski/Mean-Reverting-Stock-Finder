"""The Backtesting page's mean trendline, shared by the chart and outlook pages."""
import numpy as np
import pandas as pd

from backtesting_engine import DEFAULT_WARMUP_YEARS, walk_forward_fit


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
