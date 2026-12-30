import numpy as np
import pandas as pd

import pair_signals as pairs


def series(n=1500):
    index = pd.bdate_range("2018-01-01", periods=n)
    return pd.Series(np.exp(4 + .0005 * np.arange(n) + .2 * np.sin(np.arange(n) / 20)), index=index)


def test_scores_use_no_later_data():
    full = series()
    cut = pairs.daily_scores(full.iloc[:1000])
    pd.testing.assert_series_equal(pairs.daily_scores(full).loc[cut.index], cut)


def test_consecutive_days_are_one_occurrence():
    mask = pd.Series([True, True, False, True, False, True, True],
                     index=pd.date_range("2026-01-01", periods=7))
    assert list(pairs.occurrence_starts(mask).day) == [1, 4, 6]


def test_forward_returns_drop_and_missing_later_data():
    closes = pd.Series([100.0, 80.0, 120.0, 130.0],
                       index=pd.to_datetime(["2026-01-05", "2026-01-20", "2026-02-05", "2026-02-20"]))
    outcomes = pairs.forward_outcomes(closes, 1)
    assert list(outcomes.index) == list(closes.index[:2])
    assert np.allclose(outcomes.iloc[0], [20.0, -20.0])
    summary = pairs.summarize(outcomes, closes.index)
    assert summary["count"] == 2 and np.isclose(summary["worst"], -20.0)
