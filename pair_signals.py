"""Pair Signals arithmetic: daily scores, matching occurrences and what B did next."""
import numpy as np
import pandas as pd

from backtesting_engine import DEFAULT_WARMUP_YEARS, walk_forward_fit

HORIZONS = (1, 3, 6, 12)
MIN_CASES = 10
CASE_GAP_DAYS = 60  # calendar days
LOOSEN_STEP = 5.0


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
    """First day of each case: a match within 60 days of the previous one joins it."""
    matched = mask.index[mask.astype(bool)]
    if not len(matched):
        return matched
    new = np.r_[True, np.diff(matched.values) > np.timedelta64(CASE_GAP_DAYS, "D")]
    return matched[new]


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


def verdict(score_a, score_b, today_a, today_b, outcomes):
    """BUY / SELL / NO SIGNAL on A from past days like today's pair of scores.

    score_a and score_b are past daily scores on the same dates; outcomes are
    A's 12-month results. Thresholds loosen toward 0 until there are enough cases.
    """
    sides = ["at or above" if value > 0 else "at or below" for value in (today_a, today_b)]
    steps = 0
    while True:
        far = [max(0.0, abs(value) - steps * LOOSEN_STEP) for value in (today_a, today_b)]
        levels = [size if side == "at or above" else -size for size, side in zip(far, sides)]
        starts = occurrence_starts(meets(score_a, sides[0], levels[0])
                                   & meets(score_b, sides[1], levels[1]))
        cases = summarize(outcomes, starts)
        if cases["count"] >= MIN_CASES or not any(far):
            break
        steps += 1
    typical = summarize(outcomes, score_a.index)["median"]
    label = "NO SIGNAL"
    if cases["count"] >= MIN_CASES:
        if cases["median"] > typical and cases["positive"] >= 65:
            label = "BUY"
        elif cases["median"] < 0 and cases["positive"] < 50:
            label = "SELL"
    return {"label": label, "cases": cases, "typical": typical, "sides": sides,
            "levels": levels, "loosened": steps > 0}
