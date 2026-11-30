"""Run the Track A estimators and write results under data/results/cards/.

Inputs: data/cards_monthly.csv (A1), data/cards_composition.csv and crosswalks/fico_buckets.csv (A2),
data/loss_shape.csv and data/ccmr_level.csv (A3).
Outputs:
  mix_by_trust.csv        tier shares and prospectus private-label share per trust and as-of date: the FICO table
                          mapped through the committed crosswalk, unscored balances dropped and the rest renormalised
                          (`unscored` says how much)
  a1_predicted.csv        per trust-month and shape: actual (net), predicted (calibrated to each trust's prospectus
                          general-purpose / private-label blend), residual, mix_extrapolated, and actual_gross /
                          residual_gross where the trust prints a gross rate (empty for Citi)
  a1_ranking.csv          mean residual per trust under each shape, and the rank; the ranking-stability check. Ranks are
                          on the net rate, which all six print; mean_residual_gross is the like-for-like level against
                          the CFPB's gross industry rate, for the trusts that print a gross rate
  a1_straddle.csv         the same ranking with every straddling bucket put wholly in its lowest or its highest tier,
                          the sensitivity PLAN section 2 promised for the straddle rule
  a1_basis.csv            per trust: mean gross and mean net charge-off rate over the months that print both, and the
                          gap between them. Every result here is on the net rate, the only one all six trusts print
                          (REVIEW.md abs-B-1), while the CFPB level is gross, so this is how far each residual sits low
  a1_product.csv          for every trust with a nonzero prospectus private-label share (Synchrony), its mean residual
                          (net and gross) and rank under three CFPB calibrations: general purpose (0% PL), its
                          prospectus blend (default), and private label (100% PL) (REVIEW.md R2-2)
  a2_panel.csv            panel regression coefficients (month FE; month + trust FE), Driscoll-Kraay SEs
  a3_stages.csv           per trust-month: entry (30+), progression (90+/30+), conversion (charge-off/90+)
  a3_by_trust.csv         geometric means per trust, ratios to the highest-loss trust, shares of the log gap
  a3_stress.csv           the same in four named calendar periods, with each period's 30+ share
  a3_regimes.csv          the same in months of above- against below-median delinquency (the direction test)
  a3_yield_and_payment.csv  per trust: annualised yield, gross and net charge-off, yield minus loss (recoveries counted
                          once), payment rate, over 2019-01 to 2026-10 (estimate/cards_price.py, REVIEW round 2 R2-1)
  a3_payment_regression.csv  net charge-off on the a1 score-mix prediction and payment rate, month FE with and without
                          trust FE, per shape, and the Synchrony-minus-Amex gap split
  a3_ceiling.csv          per trust: charge-off dollars over the last delinquency bucket a month earlier, the check
                          that conversion is not the fate of late accounts (cards_roll.ceiling; REVIEW.md abs-A-2)
Run: `uv run absrisk analyze cards [--series ccip]`.
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from ..shape import TIERS, default_shapes, load_level, predict_chargeoff
from . import cards as cards_est
from . import cards_price, cards_roll

STRESS_PERIODS = {
    "pre-covid 2019": ("2019-01-01", "2020-02-29"),
    "stimulus 2020-21": ("2020-04-01", "2021-12-31"),
    "normalising 2022-23H1": ("2022-01-01", "2023-06-30"),
    "squeeze 2023H2 on": ("2023-07-01", "2030-12-31"),
}


SCORE_MIN, SCORE_MAX = 300, 850
DEFAULT_CROSSWALK = "crosswalks/fico_buckets.csv"
WEIGHTS = [f"w_{t}" for t in TIERS]


def mix_by_trust(composition: pd.DataFrame, crosswalk: pd.DataFrame) -> pd.DataFrame:
    """Tier shares per (trust, as_of): the prospectus FICO table mapped through the committed crosswalk.

    `crosswalk` is crosswalks/fico_buckets.csv, which `absrisk cards composition` writes from the straddle rule
    (`composition.build_crosswalk`); the analysis reads it rather than re-deriving the mapping, so the file is the
    one place a bucket is assigned to tiers. Unscored buckets carry weight zero there: their balances are dropped,
    the scored ones renormalised, and the dropped share is reported in `unscored`. Receivables shares are used where
    the table gives them, else accounts. A FICO bucket without a crosswalk row raises; a table with no scored
    bucket at all gets an `error` row, because a tier mix cannot be made from nothing.
    """
    xw = crosswalk.copy()
    xw["bucket_label"] = xw["bucket_label"].astype(str)
    xw = xw.drop_duplicates(["trust", "bucket_label"]).set_index(["trust", "bucket_label"])
    rows = []
    fico = composition[composition["table"] == "fico"]
    for (trust, as_of), g in fico.groupby(["trust", "as_of"]):
        share_col = "share_receivables" if g["share_receivables"].notna().any() else "share_accounts"
        g = g.dropna(subset=[share_col])
        keys = list(zip(g["trust"], g["bucket_label"].astype(str)))
        missing = [k for k in keys if k not in xw.index]
        if missing:
            raise ValueError(f"crosswalk has no row for {missing}; rerun `absrisk cards composition`")
        w = xw.loc[keys, WEIGHTS].to_numpy(dtype=float)
        flags = sorted({f for v in xw.loc[keys, "flags"].fillna("") for f in str(v).split(",") if f}) if "flags" in xw else []
        share = g[share_col].to_numpy(dtype=float)
        scored = w.sum(axis=1) > 0
        mass = (share[:, None] * w).sum(axis=0)
        clamped = []
        for lo, hi in zip(g["bucket_lo"], g["bucket_hi"]):
            if pd.notna(lo) and int(lo) < SCORE_MIN:
                clamped.append(f"{int(lo)}->{SCORE_MIN}")
            if pd.notna(hi) and int(hi) > SCORE_MAX:
                clamped.append(f"{int(hi)}->{SCORE_MAX}")
        notes = sorted({str(n).split("; bucket: ")[0] for n in g["sample_note"].dropna()}) if "sample_note" in g else []
        pl_share = 0.0
        if "private_label_share" in g and g["private_label_share"].notna().any():
            vals = g["private_label_share"].dropna().astype(float).unique()
            if len(vals) > 1 and (vals.max() - vals.min()) > 1e-9:
                raise ValueError(f"{trust} {as_of}: inconsistent private_label_share values {vals.tolist()}")
            pl_share = float(vals[0])
        base = {"trust": trust, "as_of": as_of, "basis": share_col, "clamped_edges": ";".join(clamped),
                "score_type": ",".join(sorted(g["score_type"].dropna().astype(str).unique())),
                "unscored": float(share[~scored].sum()), "private_label_share": pl_share,
                "mapping_flags": ",".join(flags), "sample_note": ";".join(notes)}
        if mass.sum() <= 0:
            rows.append({**base, "error": "no scored bucket: every balance is unscored"})
            continue
        rows.append({**base, **{t: float(v) for t, v in zip(TIERS, mass / mass.sum())}})
    return pd.DataFrame(rows)


def predicted(monthly: pd.DataFrame, mix: pd.DataFrame, shapes: pd.DataFrame, level: pd.DataFrame, series: str,
              rate_col: str = cards_roll.RATE) -> pd.DataFrame:
    m = monthly.dropna(subset=[rate_col]).copy()
    m["period_end"] = pd.to_datetime(m["period_end"])
    years = sorted(level.loc[level["series"] == series, "year"].unique())
    out = []
    shape_names = [s for s in shapes["shape_source"].unique() if shapes.loc[shapes["shape_source"] == s, "relative_loss"].notna().all()]
    for trust, g in m.groupby("trust"):
        mx = mix[(mix["trust"] == trust) & mix.get("error", pd.Series(dtype=object)).isna()] if "error" in mix else mix[mix["trust"] == trust]
        if mx.empty:
            continue
        mx = mx.assign(as_of=pd.to_datetime(mx["as_of"])).sort_values("as_of")
        g = g.sort_values("period_end")
        merged = pd.merge_asof(g, mx, left_on="period_end", right_on="as_of", direction="backward", by="trust")
        extrap = merged["as_of"].isna()
        for t in TIERS:
            merged.loc[extrap, t] = float(mx.iloc[0][t])
        if "private_label_share" in mx:
            merged.loc[extrap, "private_label_share"] = float(mx.iloc[0]["private_label_share"])
        for _, r in merged.iterrows():
            year = int(r["period_end"].year)
            year_used = min(max(year, years[0]), years[-1])   # clamp to the CFPB level years
            mixd = {t: float(r[t]) for t in TIERS}
            pl_share = float(r["private_label_share"]) if "private_label_share" in r and pd.notna(r["private_label_share"]) else 0.0
            for s in shape_names:
                pred = predict_chargeoff(mixd, year_used, s, series, private_label_share=pl_share, shapes=shapes, level=level)
                gross = float(r["gross_co_rate"]) if "gross_co_rate" in r and pd.notna(r["gross_co_rate"]) else np.nan
                out.append({"trust": trust, "period_end": r["period_end"].date(), "shape_source": s, "series": series,
                            "private_label_share": pl_share,
                            "actual": float(r[rate_col]), "predicted": float(pred), "residual": float(r[rate_col]) - float(pred),
                            "actual_gross": gross, "residual_gross": gross - float(pred),
                            "mix_as_of": None if pd.isna(r["as_of"]) else r["as_of"].date(), "mix_extrapolated": bool(extrap.loc[r.name]),
                            "level_year": year_used, "level_year_clamped": year_used != year})
    return pd.DataFrame(out)


def _undated(summary: str) -> str:
    """statsmodels stamps each summary with the wall-clock date and time; blank them so a rebuild of unchanged inputs
    writes an unchanged file."""
    import re

    summary = re.sub(r"(Date:\s+)\w{3}, \d{2} \w{3} \d{4}", lambda m: m.group(1) + "-".ljust(16), summary)
    return re.sub(r"(Time:\s+)\d{2}:\d{2}:\d{2}", lambda m: m.group(1) + "-".rjust(8), summary)


STRADDLE_RULES = ("uniform", "lower", "upper")


def crosswalk_under(crosswalk: pd.DataFrame, rule: str) -> pd.DataFrame:
    """The crosswalk under another straddle rule. 'uniform' is the committed rule (a bucket spread over its tiers in
    proportion to the scores each holds); 'lower' puts every straddling bucket wholly in the lowest tier it touches,
    'upper' in the highest. The two bound any rule that keeps a bucket's balances inside the bucket's own edges."""
    if rule == "uniform":
        return crosswalk
    if rule not in STRADDLE_RULES:
        raise ValueError(f"unknown straddle rule {rule!r}")
    xw = crosswalk.copy()
    w = xw[WEIGHTS].to_numpy(dtype=float, copy=True)
    for i in range(len(w)):
        nz = np.flatnonzero(w[i] > 0)
        if len(nz) > 1:
            j = nz[0] if rule == "lower" else nz[-1]
            w[i] = 0.0
            w[i, j] = 1.0
    xw[WEIGHTS] = w
    return xw


def straddle_sensitivity(monthly: pd.DataFrame, composition: pd.DataFrame, crosswalk: pd.DataFrame,
                         shapes: pd.DataFrame, level: pd.DataFrame, series: str, rate_col: str) -> pd.DataFrame:
    """Mean residual and rank per trust and shape under each straddle rule."""
    out = []
    for rule in STRADDLE_RULES:
        mix = mix_by_trust(composition, crosswalk_under(crosswalk, rule))
        pred = predicted(monthly, mix, shapes, level, series, rate_col)
        if pred.empty:
            continue
        r = ranking(pred)
        r.insert(0, "straddle_rule", rule)
        out.append(r[["straddle_rule", "shape_source", "trust", "mean_residual", "rank"]])
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def ranking(pred: pd.DataFrame) -> pd.DataFrame:
    r = pred.groupby(["shape_source", "trust"]).agg(mean_residual=("residual", "mean"), mean_actual=("actual", "mean"),
                                                  mean_predicted=("predicted", "mean"), n_months=("residual", "size")).reset_index()
    if "residual_gross" in pred:
        # a trust-month without a gross rate would bias the mean, so a trust needs one in every month it has
        g = pred.groupby(["shape_source", "trust"])["residual_gross"].agg(lambda x: x.mean() if x.notna().all() else np.nan)
        r = r.merge(g.rename("mean_residual_gross").reset_index(), on=["shape_source", "trust"], how="left")
    r["rank"] = r.groupby("shape_source")["mean_residual"].rank(ascending=False, method="min").astype(int)
    return r.sort_values(["shape_source", "rank"])


def monthly_mix(mix: pd.DataFrame, monthly: pd.DataFrame) -> pd.DataFrame:
    """Tier shares per trust-month: step function of the prospectus as-of dates (backward fill), no interpolation."""
    m = monthly[["trust", "period_end"]].drop_duplicates().copy()
    m["period_end"] = pd.to_datetime(m["period_end"])
    out = []
    for trust, g in m.groupby("trust"):
        mx = mix[mix["trust"] == trust]
        if mx.empty or ("error" in mx and mx["error"].notna().all()):
            continue
        mx = mx.assign(as_of=pd.to_datetime(mx["as_of"])).sort_values("as_of")
        merged = pd.merge_asof(g.sort_values("period_end"), mx, left_on="period_end", right_on="as_of", direction="backward", by="trust")
        for t in TIERS:
            merged[t] = merged[t].fillna(float(mx.iloc[0][t]))
        out.append(merged[["trust", "period_end"] + list(TIERS)])
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["trust", "period_end", *TIERS])


A1_OUTPUTS = ("a1_ranking.csv", "a1_straddle.csv", "a1_basis.csv", "a1_product.csv")
PRICE_OUTPUTS = ("a3_yield_and_payment.csv", "a3_payment_regression.csv")
A3_OUTPUTS = ("a3_stages.csv", "a3_by_trust.csv", "a3_stress.csv", "a3_regimes.csv", "a3_ceiling.csv")


def product_sensitivity(monthly: pd.DataFrame, mix: pd.DataFrame, shapes: pd.DataFrame, level: pd.DataFrame,
                        series: str, rate_col: str = cards_roll.RATE,
                        base_pred: pd.DataFrame | None = None) -> pd.DataFrame:
    """For each trust with a nonzero prospectus private-label share, mean residual (net and gross) and rank across
    all trusts under three CFPB calibrations: general purpose (0% PL), prospectus blend (default), and private label
    (100% PL) (REVIEW.md R2-2)."""
    cols = ["trust", "calibration", "private_label_share", "shape_source", "mean_actual", "mean_predicted",
            "mean_residual", "mean_residual_gross", "rank"]
    if mix.empty or "private_label_share" not in mix:
        return pd.DataFrame(columns=cols)
    mixed = sorted(mix.loc[mix["private_label_share"].fillna(0.0).astype(float) > 0, "trust"].unique())
    if not mixed:
        return pd.DataFrame(columns=cols)
    if base_pred is None:
        base_pred = predicted(monthly, mix, shapes, level, series, rate_col)
    if base_pred.empty:
        return pd.DataFrame(columns=cols)
    out = []
    for trust in mixed:
        t_mix = mix[mix["trust"] == trust]
        pl_default = float(t_mix["private_label_share"].iloc[-1])
        other_pred = base_pred[base_pred["trust"] != trust]
        t_monthly = monthly[monthly["trust"] == trust]
        for cal, w in (("general_purpose", 0.0), ("prospectus_blend", pl_default), ("private_label", 1.0)):
            if cal == "prospectus_blend":
                pred_all = base_pred
            else:
                alt_mix = t_mix.assign(private_label_share=w)
                alt_pred = predicted(t_monthly, alt_mix, shapes, level, series, rate_col)
                pred_all = pd.concat([other_pred, alt_pred], ignore_index=True)
            r = ranking(pred_all)
            r = r[r["trust"] == trust].copy()
            r["calibration"] = cal
            r["private_label_share"] = w
            out.append(r[cols])
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=cols)


def rate_basis(monthly: pd.DataFrame) -> pd.DataFrame:
    """Per trust: months, months printing both rates, and over those months the mean gross rate, the mean net rate,
    their ratio and their difference in points. A trust that prints no gross rate (Citi) has the gross columns empty."""
    rows = []
    for trust, g in monthly.groupby("trust"):
        both = g.dropna(subset=["gross_co_rate", "net_co_rate"])
        gross = float(both["gross_co_rate"].mean()) if len(both) else np.nan
        net = float(both["net_co_rate"].mean()) if len(both) else np.nan
        rows.append({"trust": trust, "months": len(g), "months_net": int(g["net_co_rate"].notna().sum()),
                     "months_gross": int(g["gross_co_rate"].notna().sum()), "months_both": len(both),
                     "mean_gross": gross, "mean_net": net,
                     "net_over_gross": net / gross if len(both) and gross > 0 else np.nan,
                     "gross_minus_net": gross - net if len(both) else np.nan,
                     "mean_net_all_months": float(g["net_co_rate"].mean()) if g["net_co_rate"].notna().any() else np.nan})
    return pd.DataFrame(rows)
A2_OUTPUTS = ("a2_panel.csv", "a2_panel_summary.txt")


def _clear(out: Path, names) -> None:
    """Remove a step's outputs before it runs, so a step that fails leaves no table from an earlier run for the pages
    to publish as if it were current (REVIEW.md R2-9)."""
    for n in names:
        (out / n).unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    """Returns 1 when the stage or panel step failed: its outputs are then a one-line 'not computed' note, never last
    run's tables, and the refresh workflow stops before committing anything."""
    import argparse

    ap = argparse.ArgumentParser(prog="absrisk analyze cards")
    ap.add_argument("--monthly", default="data/cards_monthly.csv")
    ap.add_argument("--composition", default="data/cards_composition.csv")
    ap.add_argument("--crosswalk", default=DEFAULT_CROSSWALK, help="bucket-to-tier weights (absrisk cards composition)")
    ap.add_argument("--out", default="data/results/cards")
    ap.add_argument("--series", default="ccip", choices=["ccip", "ccp"])
    ap.add_argument("--rate", default=cards_roll.RATE,
                    help="charge-off rate column; net is the only one every trust prints (REVIEW.md abs-B-1)")
    a = ap.parse_args(argv)
    warnings.filterwarnings("ignore")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    monthly = pd.read_csv(a.monthly)
    composition = pd.read_csv(a.composition)
    crosswalk = pd.read_csv(a.crosswalk)
    shapes, level = default_shapes(), load_level()
    failed: list[str] = []
    mix = mix_by_trust(composition, crosswalk)
    mix.to_csv(out / "mix_by_trust.csv", index=False)
    pred = predicted(monthly, mix, shapes, level, a.series, a.rate)
    pred.to_csv(out / "a1_predicted.csv", index=False)
    _clear(out, A1_OUTPUTS)
    if not pred.empty:
        ranking(pred).to_csv(out / "a1_ranking.csv", index=False)
        rate_basis(monthly).round(10).to_csv(out / "a1_basis.csv", index=False, float_format="%.12g")
        straddle_sensitivity(monthly, composition, crosswalk, shapes, level, a.series, a.rate).to_csv(
            out / "a1_straddle.csv", index=False)
        product_sensitivity(monthly, mix, shapes, level, a.series, a.rate, base_pred=pred).to_csv(
            out / "a1_product.csv", index=False)
    # Price and payment rate: what each trust earns over its loss, and how much of a loss gap payment rate carries
    _clear(out, PRICE_OUTPUTS)
    try:
        cards_price.yield_table(monthly).round(10).to_csv(out / "a3_yield_and_payment.csv", index=False,
                                                          float_format="%.12g")
        if not pred.empty:
            cards_price.payment_rate_regression(monthly, pred).to_csv(out / "a3_payment_regression.csv", index=False,
                                                                      float_format="%.6g")
    except Exception as e:  # noqa: BLE001
        _clear(out, PRICE_OUTPUTS)
        (out / "a3_yield_and_payment.csv").write_text(f"not computed: {e}\n")
        failed.append(f"price: {e}")
    # A3: the loss rate factors exactly into entry x progression x conversion; where a trust's advantage sits
    # separates "its accounts rarely get into trouble" from "its accounts survive trouble".
    _clear(out, A3_OUTPUTS)
    try:
        st = cards_roll.stages(monthly, a.rate)
        st.to_csv(out / "a3_stages.csv", index=False)
        bt = cards_roll.by_trust(st)
        # Geometric means go through log and exp, whose last bit differs between the Windows and Linux maths
        # libraries, and a share of a gap near zero (log of a ratio near one) loses relative precision; ten decimal
        # places keep a rebuild on the runner from rewriting numbers (seen on runs 42724889951 and 42726294384). Plain
        # arithmetic tables (a1_*, a3_stages) are identical across platforms and keep full precision.
        bt.round(10).to_csv(out / "a3_by_trust.csv", index=False, float_format="%.12g")
        cards_roll.stress_test(st, STRESS_PERIODS).round(10).to_csv(out / "a3_stress.csv", index=False, float_format="%.12g")
        cards_roll.regimes(st).round(10).to_csv(out / "a3_regimes.csv", index=False, float_format="%.12g")
        cards_roll.ceiling(monthly).round(10).to_csv(out / "a3_ceiling.csv", index=False, float_format="%.12g")
    except Exception as e:  # noqa: BLE001
        _clear(out, A3_OUTPUTS)
        (out / "a3_stages.csv").write_text(f"not computed: {e}\n")
        failed.append(f"stages: {e}")

    mm = monthly_mix(mix, monthly)
    _clear(out, A2_OUTPUTS)
    try:
        fits, tidy = cards_est.panel_regression(monthly.assign(period_end=pd.to_datetime(monthly["period_end"])), mm, rate_col=a.rate)
        # six significant digits: the saturated fit is exact only up to the solver, and its p-values near 1e-50 move in
        # the tenth digit between platforms
        tidy.to_csv(out / "a2_panel.csv", index=False, float_format="%.6g")
        status = tidy.drop_duplicates("spec").set_index("spec")["status"].to_dict() if not tidy.empty else {}
        (out / "a2_panel_summary.txt").write_text(_undated("\n\n".join(
            f"== {k} ==\n" + (f"not identified: {tidy.loc[tidy['spec'] == k, 'note'].iloc[0]}. The solver still returns "
                              f"numbers for a rank-deficient design, and they differ by platform; none is printed."
                              if status.get(k) == "not identified" else str(v.summary()))
            for k, v in fits.items())))
    except Exception as e:  # noqa: BLE001
        _clear(out, A2_OUTPUTS)
        (out / "a2_panel.csv").write_text(f"not estimated: {e}\n")
        failed.append(f"panel: {e}")
    print(f"wrote {out}: {len(pred)} trust-month-shape rows, {mix['trust'].nunique() if not mix.empty else 0} trusts with a mix", file=sys.stderr)
    for f in failed:
        print(f"FAILED {f}", file=sys.stderr)
    return 1 if failed else 0
