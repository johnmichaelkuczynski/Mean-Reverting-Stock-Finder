"""Pair Signals arithmetic: daily scores, matching occurrences and what B did next."""
import numpy as np
import pandas as pd

from backtesting_engine import DEFAULT_WARMUP_YEARS, walk_forward_fit

HORIZONS = (1, 3, 6, 12)
MIN_CASES = 10


def closes_series(history, today):
    """Completed daily closes only; a bar dated today is not a close yet."""
    series = pd.Series(history["prices"], index=pd.to_datetime(history["dates"]), dtype=float)
    return series[series.index < pd.Timestamp(today)]


def daily_scores(closes):
    """% above (+) or below (-) the Backtesting mean line as fitted on each day."""
    dates, prices, t, slope, intercept = walk_forward_fit(
        {"dates": closes.index, "prices": closes.to_numpy()})
    score = pd.Series(np.expm1(np.log(prices) - intercept - slope * t) * 100, index=closes.index)
    # The same warm-up as the Backtesting page's history of matches.
    return score[dates >= dates[0] + pd.DateOffset(years=DEFAULT_WARMUP_YEARS)].dropna()


def meets(score, direction, level):
    return score >= level if direction == "at or above" else score <= level


def occurrence_starts(mask):
    """First day of each run of consecutive matching (shared trading) days."""
    mask = mask.astype(bool)
    return mask.index[mask & ~mask.shift(1, fill_value=False)]


def forward_outcomes(closes, months):
    """Per day with enough later data: return and worst drop over the next months."""
    values = closes.to_numpy()
    targets = closes.index + pd.DateOffset(months=months)
    ends = closes.index.searchsorted(targets, side="right") - 1
    rows = {}
    for i, (day, target, end) in enumerate(zip(closes.index, targets, ends)):
        if target > closes.index[-1] or end <= i:
            continue
        rows[day] = ((values[end] / values[i] - 1) * 100,
                     min(0.0, (values[i + 1:end + 1].min() / values[i] - 1) * 100))
    return pd.DataFrame.from_dict(rows, orient="index", columns=["return", "drop"])


def summarize(outcomes, days):
    chosen = outcomes.loc[outcomes.index.intersection(days)]
    if chosen.empty:
        return {"count": 0, "average": None, "median": None, "positive": None, "worst": None}
    return {"count": len(chosen), "average": float(chosen["return"].mean()),
            "median": float(chosen["return"].median()),
            "positive": float((chosen["return"] > 0).mean() * 100),
            "worst": float(chosen["drop"].min())}
