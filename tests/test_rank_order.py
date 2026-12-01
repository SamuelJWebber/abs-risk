"""Held-out discrimination and lender transfer (TASKS R2-2, methods.md 9). Synthetic data only."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from absrisk.estimate import rank_order as ro


def _loans(n: int, b: float, seed: int = 0, lender: str = "a", base: float = -5.0, censor: bool = True) -> pd.DataFrame:
    """Loans whose monthly default hazard is logistic(base + b * x) with x ~ N(0, 1), at risk from age 3 (the
    synthetic clock in survival.ages), censored uniformly between ages 3 and 20 when `censor`."""
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    h = 1 / (1 + np.exp(-(base + b * x)))
    T = 3 + rng.geometric(h) - 1                       # age of default
    C = rng.integers(3, 21, n) if censor else np.full(n, 10**6)
    obs = np.minimum(T, C)
    return pd.DataFrame({
        "deal": f"{lender}-1", "lender": lender, "asset_id": [f"{lender}{i}" for i in range(n)],
        "score": 600 + 50 * x, "noise": rng.normal(size=n),
        "orig_apr": 0.1, "orig_amount": 20_000.0, "pti": 0.08, "ltv": 1.0, "orig_term": 72, "new_used": "2",
        "exit_type": np.where(T <= C, "chargeoff", "censored"), "months_observed": obs.astype(int)})


def _gini(loans: pd.DataFrame, col: str = "score", n_boot: int = 0) -> dict:
    df = ro.prepare(loans)
    fit = ro.fit_model(df, [col])
    return ro.discrimination(df, fit.index(df), n_boot=n_boot)


def test_planted_signal_gives_its_auc():
    # with a rare event, defaulters' x is N(b, 1) and survivors' is N(0, 1), so C = Phi(b / sqrt 2)
    b = 0.8
    r = _gini(_loans(60_000, b, seed=1), n_boot=30)
    assert r["c"] == pytest.approx(norm.cdf(b / np.sqrt(2)), abs=0.02)
    assert r["gini_lo95"] <= r["gini"] <= r["gini_hi95"]
    assert 0 < r["ks"] < 1


def test_censoring_does_not_bias_the_concordance():
    b = 0.8
    a = _gini(_loans(60_000, b, seed=2, censor=True))
    c = _gini(_loans(60_000, b, seed=2, censor=False))
    assert a["c"] == pytest.approx(c["c"], abs=0.02)


def test_uninformative_feature_gives_auc_one_half():
    loans = _loans(60_000, 0.8, seed=3)
    df = ro.prepare(loans)
    df["noise"] = loans.set_index("asset_id").loc[df["asset_id"], "noise"].to_numpy()
    fit = ro.fit_model(df, ["noise"])
    r = ro.discrimination(df, fit.index(df), n_boot=0)
    assert r["c"] == pytest.approx(0.5, abs=0.02)


def test_concordance_by_hand():
    # one stratum: two cases (scores 3 and 1), three controls (2, 1, 0): pairs right 2/3 + (1 tie, 1 right)...
    score = np.array([3.0, 1.0, 2.0, 1.0, 0.0])
    row = np.arange(5)
    case = np.array([True, True, False, False, False])
    key = np.zeros(5, dtype=np.int64)
    c, ks, pairs = ro.concordance(score, row, case, key)
    # case 3 beats all three controls (3); case 1 beats 0, ties 1, loses to 2 (1.5); total 4.5 of 6
    assert pairs == 6 and c == pytest.approx(4.5 / 6)
    # a case is compared only with loans in its own stratum
    key2 = np.array([0, 1, 0, 1, 1], dtype=np.int64)
    c2, _, pairs2 = ro.concordance(score, row, case, key2)
    # stratum 0: case 3 vs control 2 (1 of 1); stratum 1: case 1 vs controls 1, 0 (1.5 of 2)
    assert pairs2 == 3 and c2 == pytest.approx(2.5 / 3)


def test_leave_one_lender_out_oe_is_one_for_identical_lenders():
    loans = pd.concat([_loans(30_000, 0.8, seed=10 + i, lender=l) for i, l in enumerate("abc")], ignore_index=True)
    df = ro.prepare(loans)
    t = ro.transfer_table(df, n_boot=40, covariates=["score"])
    allr = t[t["group"] == "all"]
    assert len(allr) == 3
    for _, r in allr.iterrows():
        assert r["o_e"] == pytest.approx(1.0, abs=0.1)
        assert r["o_e_lo95"] <= 1.0 <= r["o_e_hi95"] or abs(r["o_e"] - 1) < 0.05
    dec = t[(t["lender"] == "a") & (t["group"].str.startswith("d"))]
    assert len(dec) == 10 and dec["n_loans"].sum() == allr.iloc[0]["n_loans"]
    # the score ranks risk, so the top decile's observed cumulative default is above the bottom one's
    assert dec.iloc[-1]["cum_observed"] > dec.iloc[0]["cum_observed"]


def test_transfer_detects_a_worse_lender():
    loans = pd.concat([_loans(30_000, 0.8, seed=20, lender="a"), _loans(30_000, 0.8, seed=21, lender="b"),
                       _loans(30_000, 0.8, seed=22, lender="c", base=-5.0 + np.log(2))], ignore_index=True)
    t = ro.transfer_table(ro.prepare(loans), n_boot=0, covariates=["score"])
    oe = t[t["group"] == "all"].set_index("lender")["o_e"]
    assert oe["c"] == pytest.approx(2.0, rel=0.15)


def test_hash_split_is_fixed_and_near_its_share():
    deal = pd.Series(["x-1"] * 20_000)
    aid = pd.Series([str(i) for i in range(20_000)])
    t1, t2 = ro.hash_test(deal, aid), ro.hash_test(deal, aid)
    assert (t1 == t2).all()
    assert t1.mean() == pytest.approx(ro.TEST_SHARE, abs=0.015)
    # it depends on the deal as well as the asset id
    assert (ro.hash_test(pd.Series(["y-1"] * 20_000), aid) != t1).any()


def test_splits_out_of_time_and_hash():
    loans = pd.concat([_loans(2_000, 0.5, seed=30, lender="carmax").assign(deal="carmax-2025-1"),
                       _loans(1_000, 0.5, seed=31, lender="carmax").assign(deal="carmax-2026-2"),
                       _loans(2_000, 0.5, seed=32, lender="honda").assign(deal="honda-2025-1")], ignore_index=True)
    loans["asset_id"] = [f"id{i}" for i in range(len(loans))]
    sp = ro.splits(ro.prepare(loans))
    names = [(l, s) for l, s, _, _ in sp]
    assert names == [("carmax", "out_of_time"), ("carmax", "hash_70_30"), ("honda", "hash_70_30")]
    _, _, tr, te = sp[0]
    assert set(tr["deal"]) == {"carmax-2025-1"} and set(te["deal"]) == {"carmax-2026-2"}
    _, _, tr, te = sp[1]
    assert not set(tr["asset_id"]) & set(te["asset_id"])
