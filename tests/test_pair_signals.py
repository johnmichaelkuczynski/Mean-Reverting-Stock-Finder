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


def test_matches_within_sixty_days_are_one_case():
    days = pd.to_datetime(["2020-01-01", "2020-03-01", "2020-04-30", "2020-06-30", "2020-07-01"])
    mask = pd.Series([True, True, True, True, False], index=days)
    assert list(pairs.occurrence_starts(mask)) == [days[0], days[3]]


def test_forward_returns_drop_and_missing_later_data():
    closes = pd.Series([100.0, 80.0, 120.0, 130.0],
                       index=pd.to_datetime(["2026-01-05", "2026-01-20", "2026-02-05", "2026-02-20"]))
    outcomes = pairs.forward_outcomes(closes, 1)
    assert list(outcomes.index) == list(closes.index[:2])
    assert np.allclose(outcomes.iloc[0], [20.0, -20.0])
    summary = pairs.summarize(outcomes, closes.index)
    assert summary["count"] == 2 and np.isclose(summary["worst"], -20.0)


def test_verdict_loosens_and_applies_buy_sell_rules():
    days = pd.date_range("2000-01-01", periods=12, freq="100D")
    score = pd.Series(-12.0, index=days)

    def run(returns, today=-20.0, count=12):
        outcomes = pd.DataFrame({"return": returns, "drop": 0.0}, index=days[:count])
        return pairs.verdict(score, score, today, today, outcomes)

    result = run([-1.0] * 12)
    assert result["label"] == "SELL" and result["loosened"] and result["levels"] == [-10, -10]
    assert run([5.0] * 12)["label"] == "NO SIGNAL"  # not above the typical median
    assert run([5.0] * 9, count=9)["label"] == "NO SIGNAL"
    mixed = pd.Series(score)
    mixed.iloc[10:] = 0.0
    outcomes = pd.DataFrame({"return": [9.0] * 10 + [1.0] * 30, "drop": 0.0},
                            index=days[:10].append(pd.date_range("2010-01-01", periods=30)))
    both = pd.concat([mixed.iloc[:10], pd.Series(0.0, index=outcomes.index[10:])])
    assert pairs.verdict(both, both, -12.0, -12.0, outcomes)["label"] == "BUY"
