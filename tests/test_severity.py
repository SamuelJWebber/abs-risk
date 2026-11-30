"""Losses in dollars (TASKS R2-1): severity, recovery development, dollar incidence, card yield. Synthetic data only."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from absrisk.estimate import cards_price, lender_gap, severity, survival


def _chargeoffs(n: int, U: float, R0: float, k: float, seed: int = 0, lender: str = "a", noise: float = 0.05):
    """n charge-offs spread evenly over m = 0..24 months since charge-off, recovering along a planted curve."""
    rng = np.random.default_rng(seed)
    m = np.arange(n) % 25
    ead = rng.uniform(5_000, 20_000, n)
    rate = np.clip(severity.curve(m, U, R0, k) + rng.normal(0, noise, n), 0, None)
    return pd.DataFrame({"deal": f"{lender}-1", "lender": lender, "m": m, "ead": ead, "recovered": rate * ead,
                         "rec_rate": rate, "severity": 1 - rate})


def test_development_recovers_a_planted_ultimate_rate():
    co = _chargeoffs(5000, U=0.55, R0=0.15, k=0.25)
    curves, summ = severity.development(co, "lender", n_boot=50)
    row = summ.iloc[0]
    planted = float(severity.curve(np.array([24]), 0.55, 0.15, 0.25)[0])
    assert row["ultimate"] == pytest.approx(planted, abs=0.01)
    assert row["ultimate_lo95"] <= planted <= row["ultimate_hi95"]
    assert row["lgd"] == pytest.approx(1 - row["ultimate"])
    # the naive figure (recovery to date over every charge-off) is below the developed one when recoveries are young
    assert row["recovered_to_date"] < row["ultimate"]
    # development factors to ultimate fall towards one as charge-offs age
    f = curves.sort_values("m")["to_ultimate"].to_numpy()
    assert f[0] > f[-1] and f[-1] == pytest.approx(1.0, abs=1e-9)


def test_holdout_developed_beats_naive_on_stationary_data():
    co = _chargeoffs(8000, U=0.5, R0=0.1, k=0.35, seed=1)
    ho = severity.holdout(co, "deal", min_matured=100)
    assert len(ho) == 1
    r = ho.iloc[0]
    assert abs(r["err_developed"]) < abs(r["err_naive"]) and bool(r["developed_better"])
    assert abs(r["err_developed"]) < 0.03


def test_severity_ignores_non_positive_and_missing_charge_offs():
    loans = pd.DataFrame({
        "deal": "d-1", "lender": "a", "asset_id": list("abcdef"),
        "exit_type": ["chargeoff", "chargeoff", "chargeoff", "chargeoff", "prepay", "chargeoff"],
        "chargeoff_amount": [1000.0, 0.0, -50.0, np.nan, 0.0, 2000.0],
        "recovered_amount": [400.0, 100.0, 0.0, 10.0, 0.0, 500.0],
        "m": [3, 3, 3, 3, 3, 3]})
    co = severity.chargeoffs(loans)
    assert sorted(co["ead"]) == [1000.0, 2000.0]
    assert co["rec_rate"].tolist() == pytest.approx([0.4, 0.25])
    assert co["severity"].tolist() == pytest.approx([0.6, 0.75])
    d = severity.dropped_counts(loans).iloc[0]
    assert (d["n_chargeoff"], d["dropped_zero"], d["dropped_negative"], d["dropped_missing"]) == (5, 1, 1, 1)


def _loans(n: int, seed: int = 0, amount=None) -> pd.DataFrame:
    """Synthetic loans entering one trust at age 2, observed 14 months, with charge-offs and prepayments."""
    rng = np.random.default_rng(seed)
    first = pd.Timestamp("2025-01-31")
    orig = (first.to_period("M") - 2).to_timestamp()
    u = rng.uniform(size=n)
    exit_month = rng.integers(1, 14, n)
    et = np.where(u < 0.08, "chargeoff", np.where(u < 0.4, "prepay", "censored"))
    ex = [(first.to_period("M") + int(k)).to_timestamp(how="end").normalize() if e != "censored" else pd.NaT
          for k, e in zip(exit_month, et)]
    amt = rng.uniform(8_000, 40_000, n) if amount is None else np.full(n, float(amount))
    return pd.DataFrame({"deal": "a-1", "lender": "a", "asset_id": [str(i) for i in range(n)], "score": 700.0,
                         "orig_month": orig, "first_period": first, "last_period": pd.Timestamp("2026-02-28"),
                         "months_observed": 14, "exit_type": et, "exit_period": ex, "zb_date": pd.NaT,
                         "orig_amount": amt, "chargeoff_amount": np.where(et == "chargeoff", amt * 0.8, 0.0),
                         "recovered_amount": np.where(et == "chargeoff", amt * 0.3, 0.0)})


def test_dollar_cif_equals_count_cif_when_every_loan_is_the_same_size():
    loans = _loans(3000, amount=20_000)
    clock = lender_gap.Clock(loans, survival.POOL_OFFSET)
    gid = np.zeros(len(loans), dtype=np.int64)
    _, _, aj_count = lender_gap.group_life_tables(gid, 1, clock, 12)
    _, _, aj_dollar, _ = severity.weighted_life_tables(gid, 1, clock, 12, loans["orig_amount"].to_numpy())
    assert aj_count[0, 12] > 0.02
    np.testing.assert_allclose(aj_dollar, aj_count, rtol=1e-12, atol=1e-15)
    # and with unequal sizes they differ, so the test can fail
    uneq = _loans(3000)
    clock2 = lender_gap.Clock(uneq, survival.POOL_OFFSET)
    _, _, a_c = lender_gap.group_life_tables(gid, 1, clock2, 12)
    _, _, a_d, _ = severity.weighted_life_tables(gid, 1, clock2, 12, uneq["orig_amount"].to_numpy())
    assert abs(a_d[0, 12] - a_c[0, 12]) > 1e-6


def test_dollar_loss_is_incidence_times_exposure_times_lgd():
    loans = _loans(3000, amount=20_000).assign(m=0)
    rec = pd.DataFrame({"lender": ["a"], "ultimate": [0.4]})
    cells, _ = severity.dollar_cells(loans, n_boot=0, recovery=rec, pooled=True)
    r = cells.iloc[0]
    assert r["ead_ratio"] == pytest.approx(0.8)
    assert r["lgd"] == pytest.approx(0.6)
    assert r["dollar_el"] == pytest.approx(r["cif_dollar"] * 0.8 * 0.6)
    assert r["cif_dollar"] == pytest.approx(r["cif_count"])


def test_card_yield_table_reproduces_a_hand_computed_row():
    m = pd.DataFrame({"trust": "chase", "period_end": ["2025-01-31", "2025-02-28", "2025-03-31"],
                      "co_annualisation": "x12", "yield": [0.24, 0.12, 0.36], "net_co_rate": [0.012, 0.024, 0.036],
                      "gross_co_rate": [0.02, 0.03, 0.04], "payment_rate": [0.40, 0.50, 0.45]})
    t = cards_price.yield_table(m, "2025-01-01", "2025-12-31").iloc[0]
    y = 12 * (np.prod([1.02, 1.01, 1.03]) ** (1 / 3) - 1)
    net = 12 * (np.prod([1.001, 1.002, 1.003]) ** (1 / 3) - 1)
    pr = np.prod([1.40, 1.50, 1.45]) ** (1 / 3) - 1
    assert t["yield"] == pytest.approx(y, rel=1e-12)
    assert t["net_co"] == pytest.approx(net, rel=1e-12)
    assert t["loss_subtracted"] == "net"                 # Chase's yield excludes recoveries
    assert t["spread_over_loss"] == pytest.approx(y - net, rel=1e-12)
    assert t["payment_rate"] == pytest.approx(pr, rel=1e-12)


def test_card_yield_counts_recoveries_once_where_the_yield_includes_them():
    m = pd.DataFrame({"trust": "synchrony", "period_end": ["2025-01-31", "2025-02-28"], "co_annualisation": "x12",
                      "yield": [0.30, 0.30], "net_co_rate": [0.04, 0.04], "gross_co_rate": [0.05, 0.05],
                      "payment_rate": [0.24, 0.24]})
    t = cards_price.yield_table(m, "2025-01-01", "2025-12-31").iloc[0]
    assert t["loss_subtracted"] == "gross"
    assert t["spread_over_loss"] == pytest.approx(0.30 - 0.05, rel=1e-9)
    assert t["spread_naive"] == pytest.approx(0.30 - 0.04, rel=1e-9)


def test_days_annualisation_converts_back_by_days_since_previous_report():
    m = pd.DataFrame({"trust": "amex", "period_end": ["2025-01-31", "2025-02-28"], "co_annualisation": "x365_over_days",
                      "yield": [0.365, 0.365]})
    r = cards_price.monthly_rate(m, "yield")
    assert r.tolist() == pytest.approx([0.031, 0.028])
    with pytest.raises(ValueError):
        cards_price.monthly_rate(m.assign(co_annualisation="weird"), "yield")


# ----------------------------------------------------------------------------- committed tables agree with b1

from pathlib import Path  # noqa: E402

AUTOS = Path(__file__).resolve().parents[1] / "data" / "results" / "autos"


def test_b7_count_basis_is_the_published_b1_gap():
    gap = pd.read_csv(AUTOS / "b7_dollar_gap.csv")
    b1 = pd.read_csv(AUTOS / "b1_gap.csv")
    pub = b1[(b1["stat"] == "median") & (b1["variant"] == "all")]["ratio"].iloc[0]
    mine = gap[(gap["basis"] == "count") & (gap["stat"] == "median")]["ratio"].iloc[0]
    assert mine == pytest.approx(pub, rel=1e-9)
    d = gap[(gap["basis"] == "dollar") & (gap["stat"] == "median")].iloc[0]
    assert d["lo95"] <= d["ratio"] <= d["hi95"]


def test_b7_count_incidence_is_b1_incidence():
    cells = pd.read_csv(AUTOS / "b7_dollar_loss.csv", dtype={"score_b": str})
    b1 = pd.read_csv(AUTOS / "b1_at_12.csv", dtype={"score_b": str})
    m = cells.merge(b1, on=["lender", "score_b"]).dropna(subset=["cif_count", "aj_chargeoff"])
    assert len(m) > 40
    np.testing.assert_allclose(m["cif_count"], m["aj_chargeoff"], atol=1e-9)
    ok = cells.dropna(subset=["dollar_el"])
    np.testing.assert_allclose(ok["dollar_el"], ok["cif_dollar"] * ok["ead_ratio"] * ok["lgd"], rtol=1e-8)
