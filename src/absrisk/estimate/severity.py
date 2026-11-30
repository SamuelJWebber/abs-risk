"""Losses in dollars: severity, recovery development, dollar expected loss and spread over loss (TASKS R2-1).

Every other auto result counts loans. Credit is priced in dollars, and expected loss is PD x EAD x LGD; this
module measures the last two from columns the loans table already carries and puts them next to the price.

Severity (`chargeoffs`). One row per loan the trust charged off (`exit_type_trust == 'chargeoff'`) with a positive
`chargeoff_amount`, which is the exposure at default (EAD): the principal written off. Rows with a zero, negative or
missing charge-off amount are dropped and counted (`dropped_counts`); no balance is substituted for them. Gross
severity = 1 - recovered / charged off. Capital One's recoveries come in with the sign fixed by
`run_autos.load_loans`. A buy-back of a loan that had been 90 days late is a default in the PD (`survival.
as_defaults`) but the trust records no write-off or recovery on it, so it is not in the severity sample.

Recovery development (`development`). The loans table holds each charge-off's recoveries summed to its last month in
the file, not their timing, and every deal here ends in the same month (July 2026). So the development is
cross-sectional: loans charged off m months before their last month in the file stand in for what a younger
charge-off will have recovered m months on. With m = months between the charge-off month and the loan's last month
in the file (at every lender but AmeriCredit that is the deal's last month; AmeriCredit drops most charge-offs from
its file within a few months, so its recoveries are observed only that long), the dollar-weighted cumulative
recovery rate R(m) is fitted with a saturating curve

    R(m) = U - (U - R0) * exp(-k m)

by least squares weighted by charged-off dollars per month cell (cells with at least 20 charge-offs). The ultimate
recovery rate is the fitted curve at 24 months after charge-off (`ultimate`; the asymptote U is reported beside it),
R(24) / R(m) the development factor to ultimate for a charge-off m months old (the chain-ladder factor read off the fitted curve),
and R(m+1) / R(m) the age-to-age factor. The assumption is stationarity: every cohort of charge-offs recovers along
the same curve. It fails if early charge-offs differ from late ones (early-payment defaults, a changing used-car
market), and the held-out check (`holdout`) tests it on the deals with enough old charge-offs.

Dollar expected loss (`dollar_cells`). Per lender and 20-point score bucket, at 12 months of loan age: the
Aalen-Johansen default incidence weighted by original amount (the share of originated dollars that default),
times the exposure ratio (charged-off principal over the original amount of the same loans, among the cell's trust
charge-offs), times the loss given default (1 - the lender's ultimate recovery). That is net loss per originated
dollar. The risk-set floor counts loans, not dollars (`survival.MIN_RISK_SET` loans at risk), and the cells, the
late-entry rule and the 10-default rule for the lower end of a ratio are the b1 ones (`lender_gap`), so the dollar
gap compares the same cells as the count gap. Intervals resample loans within each lender, refitting the incidence,
the exposure ratio and the recovery curve on each resample.

Spread over loss (`spread_cells`). Median APR of the cell's loans minus its annualised 12-month net loss:
annualised = net loss x 12 / exposure months, where exposure months are the ages 1..12 at which the cell had at
least the floor of loans at risk (a lender whose loans enter at age 6 contributes about 7). It is not a profit:
there is no funding cost, servicing cost, dealer participation, prepayment or fee income in it. Its loss is a
loan's first year, which for auto loans is below its lifetime annual average, and it is per originated dollar
while the APR is earned on a balance that amortises, so both errors make the spread look wider than it is.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import lender_gap, survival

MAX_M = 24            # months since charge-off covered by the development curve
MIN_CELL = 20         # charge-offs in a months-since-charge-off cell before it enters the curve fit
MATURE_M = 9          # charge-offs at least this old count as matured in the severity regression
MIN_MATURED = 50      # matured charge-offs a lender needs to be in the severity regression
HOLDOUT_FIT_M = 6     # held-out check: fit on cells m <= 6 ...
HOLDOUT_TEST_M = 12   # ... and predict the recovery of charge-offs m >= 12 months old
HOLDOUT_MIN = 200     # matured (m >= 12) charge-offs a deal needs to be in the held-out check
HORIZON = 12
EAD_MIN = 20          # charge-offs in a cell before its own exposure ratio is used (else the lender's)
N_BOOT = 200
AGE_BINS = [-1, 6, 12, 24, 36, 999]
AGE_LABELS = ["0-6", "7-12", "13-24", "25-36", "37+"]


def _month(s: pd.Series) -> pd.Series:
    d = pd.to_datetime(s)
    return (d.dt.year * 12 + d.dt.month).astype("Int64")


# ----------------------------------------------------------------------------- severity sample

def chargeoffs(loans: pd.DataFrame) -> pd.DataFrame:
    """One row per trust charge-off with a positive charge-off amount: deal, lender, ead, recovered, rec_rate,
    severity, m (months since charge-off observed), age_co (loan age at charge-off), and the loan's structure."""
    et = loans["exit_type_trust"] if "exit_type_trust" in loans else loans["exit_type"]
    co = loans[(et.astype(str) == "chargeoff")].copy()
    co = co[pd.to_numeric(co["chargeoff_amount"], errors="coerce") > 0]
    out = pd.DataFrame(index=co.index)
    for c in ("deal", "lender", "score", "ltv", "new_used", "orig_term", "orig_amount", "orig_apr"):
        if c in co:
            out[c] = co[c]
    out["ead"] = co["chargeoff_amount"].astype(float)
    out["recovered"] = pd.to_numeric(co["recovered_amount"], errors="coerce").fillna(0.0).astype(float)
    out["rec_rate"] = out["recovered"] / out["ead"]
    out["severity"] = 1.0 - out["rec_rate"]
    if "exit_period" in co and "last_period" in co:
        ex = _month(co["exit_period"])
        out["m"] = (_month(co["last_period"]) - ex).clip(lower=0).astype(int)
        if "orig_month" in co:
            out["age_co"] = (ex - _month(co["orig_month"])).astype(float)
    else:                                   # synthetic tables
        out["m"] = co["m"].astype(int)
        if "age_co" in co:
            out["age_co"] = co["age_co"].astype(float)
    return out.reset_index(drop=True)


def dropped_counts(loans: pd.DataFrame) -> pd.DataFrame:
    """Per deal: trust charge-offs, and how many were dropped for a zero, negative or missing charge-off amount."""
    et = loans["exit_type_trust"] if "exit_type_trust" in loans else loans["exit_type"]
    co = loans[et.astype(str) == "chargeoff"]
    amt = pd.to_numeric(co["chargeoff_amount"], errors="coerce")
    g = pd.DataFrame({"deal": co["deal"], "lender": co["lender"], "zero": amt == 0, "negative": amt < 0,
                      "missing": amt.isna()})
    return (g.groupby(["deal", "lender"]).agg(n_chargeoff=("zero", "size"), dropped_zero=("zero", "sum"),
                                              dropped_negative=("negative", "sum"), dropped_missing=("missing", "sum"))
            .reset_index())


# ----------------------------------------------------------------------------- recovery development

def development_cells(co: pd.DataFrame, by: list[str] = ["lender"], max_m: int = MAX_M,
                      w: np.ndarray | None = None) -> pd.DataFrame:
    """Per group and months since charge-off m (0..max_m; older charge-offs are not used): charge-offs, charged-off
    and recovered dollars, and the dollar-weighted recovery rate. `w` optional loan weights (bootstrap)."""
    d = co[co["m"] <= max_m]
    ww = np.ones(len(co)) if w is None else np.asarray(w, dtype=float)
    ww = ww[(co["m"] <= max_m).to_numpy()]
    t = pd.DataFrame({**{k: d[k].to_numpy() for k in by}, "m": d["m"].to_numpy(), "n": ww,
                      "ead": d["ead"].to_numpy() * ww, "recovered": d["recovered"].to_numpy() * ww})
    g = t.groupby(by + ["m"], observed=True)[["n", "ead", "recovered"]].sum().reset_index()
    g = g[g["n"] > 0]
    g["rate"] = g["recovered"] / g["ead"]
    return g


def curve(m: np.ndarray, U: float, R0: float, k: float) -> np.ndarray:
    return U - (U - R0) * np.exp(-k * np.asarray(m, dtype=float))


def fit_curve(m: np.ndarray, rate: np.ndarray, weight: np.ndarray) -> tuple[float, float, float]:
    """Weighted least-squares fit of `curve` to the cells; returns (U, R0, k). Fails loudly on fewer than 3 cells."""
    from scipy.optimize import curve_fit

    m, rate, weight = (np.asarray(x, dtype=float) for x in (m, rate, weight))
    if len(m) < 3:
        raise ValueError(f"recovery curve needs at least 3 month cells, got {len(m)}")
    sigma = 1.0 / np.sqrt(weight / weight.sum())
    p0 = (float(np.clip(rate[m >= np.median(m)].mean(), 0.01, 1.4)), float(np.clip(rate[np.argmin(m)], 0, 1)), 0.3)
    p, _ = curve_fit(curve, m, rate, p0=p0, sigma=sigma, bounds=([0.0, 0.0, 0.02], [1.5, 1.5, 5.0]), maxfev=20000)
    return float(p[0]), float(p[1]), float(p[2])


def _fit_group(cells: pd.DataFrame, max_m: int = MAX_M, min_cell: int = MIN_CELL) -> tuple[float, float, float]:
    c = cells[(cells["m"] <= max_m) & (cells["n"] >= min_cell)]
    return fit_curve(c["m"].to_numpy(), c["rate"].to_numpy(), c["ead"].to_numpy())


def ultimate(U: float, R0: float, k: float, at: int = MAX_M) -> float:
    """The 'ultimate' recovery rate used for loss given default: the fitted curve at `at` (24) months after charge-off,
    not its asymptote U. Recoveries later than two years are not counted (they are small for auto loans, and the
    asymptote of a slow curve is an extrapolation far past the data: Exeter's U is 0.65 against 0.57 observed at
    15 months)."""
    return float(curve(np.array([at]), U, R0, k)[0])


def development(co: pd.DataFrame, by: str = "lender", n_boot: int = N_BOOT, seed: int = 0,
                max_m: int = MAX_M, min_cell: int = MIN_CELL) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Recovery development per group. Returns (curves, summary).

    curves: group, m, n, ead, recovered, rate (observed), fitted, age_to_age (fitted R(m+1)/R(m)),
            to_ultimate (U / fitted R(m)), used (cell entered the fit).
    summary: group, n_chargeoff, ead, recovered_to_date (all charge-offs, any m: the naive figure),
             ultimate (U) with a bootstrap interval over charge-offs, R0, k, lgd = 1 - U, max_m_used."""
    rng = np.random.default_rng(seed)
    cells = development_cells(co, [by], max_m)
    if cells.empty:
        raise ValueError("no charge-off with a positive charged-off amount: the recovery development has nothing to fit")
    curves, rows = [], []
    for key, g in cells.groupby(by):
        sub = co[co[by] == key]
        try:
            U, R0, k = _fit_group(g, max_m, min_cell)
        except (ValueError, RuntimeError):
            U = R0 = k = np.nan
        boots = []
        if n_boot and np.isfinite(U):
            n = len(sub)
            for _ in range(n_boot):
                w = np.bincount(rng.integers(0, n, n), minlength=n).astype(float)
                cb = development_cells(sub, [by], max_m, w)
                try:
                    boots.append(ultimate(*_fit_group(cb, max_m, min_cell), at=max_m))
                except (ValueError, RuntimeError):
                    continue
        lo, hi = (np.percentile(boots, [2.5, 97.5]) if len(boots) >= 20 else (np.nan, np.nan))
        fitted = curve(g["m"].to_numpy(), U, R0, k) if np.isfinite(U) else np.full(len(g), np.nan)
        nxt = curve(g["m"].to_numpy() + 1, U, R0, k) if np.isfinite(U) else np.full(len(g), np.nan)
        cg = g.assign(fitted=fitted, age_to_age=nxt / fitted,
                      to_ultimate=(ultimate(U, R0, k, max_m) if np.isfinite(U) else np.nan) / fitted,
                      used=g["n"] >= min_cell)
        curves.append(cg)
        ult = ultimate(U, R0, k, max_m) if np.isfinite(U) else np.nan
        rows.append({by: key, "n_chargeoff": int(len(sub)), "ead": float(sub["ead"].sum()),
                     "recovered_to_date": float(sub["recovered"].sum() / sub["ead"].sum()),
                     "ultimate": ult, "asymptote": U, "ultimate_lo95": float(lo), "ultimate_hi95": float(hi), "R0": R0, "k": k,
                     "lgd": 1 - ult, "lgd_lo95": 1 - float(hi), "lgd_hi95": 1 - float(lo),
                     "max_m_used": int(g.loc[g["n"] >= min_cell, "m"].max()) if (g["n"] >= min_cell).any() else -1,
                     "n_boot": len(boots)})
    return pd.concat(curves, ignore_index=True), pd.DataFrame(rows)


def holdout(co: pd.DataFrame, by: str = "deal", fit_m: int = HOLDOUT_FIT_M, test_m: int = HOLDOUT_TEST_M,
            min_matured: int = HOLDOUT_MIN, max_m: int = MAX_M, min_cell: int = MIN_CELL) -> pd.DataFrame:
    """Held-out check of the development (TASKS R2-1). Per group with at least `min_matured` charge-offs at
    m >= test_m: fit the curve on cells m <= fit_m only, predict the dollar-weighted recovery of the m >= test_m
    charge-offs (the curve at each one's m, weighted by its charged-off dollars), and compare with what they did
    recover. The naive prediction is recovery to date of the charge-offs m <= fit_m (what a severity with no
    development would use). Errors are predicted minus observed, in recovery-rate points."""
    rows = []
    for key, g in co.groupby(by):
        test = g[(g["m"] >= test_m) & (g["m"] <= max_m)]
        if len(test) < min_matured:
            continue
        train = g[g["m"] <= fit_m]
        cells = development_cells(train, [by], fit_m)
        try:
            U, R0, k = _fit_group(cells, fit_m, min_cell)
        except (ValueError, RuntimeError) as e:
            rows.append({by: key, "error": str(e)})
            continue
        observed = float(test["recovered"].sum() / test["ead"].sum())
        developed = float((curve(test["m"].to_numpy(), U, R0, k) * test["ead"]).sum() / test["ead"].sum())
        naive = float(train["recovered"].sum() / train["ead"].sum())
        rows.append({by: key, "lender": g["lender"].iloc[0], "n_train": int(len(train)), "n_test": int(len(test)),
                     "test_m_median": float(test["m"].median()), "observed": observed, "developed": developed,
                     "naive": naive, "ultimate_fit": ultimate(U, R0, k), "err_developed": developed - observed,
                     "err_naive": naive - observed,
                     "developed_better": abs(developed - observed) < abs(naive - observed)})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- severity drivers

def severity_regression(co: pd.DataFrame, mature_m: int = MATURE_M, base: str = "santander") -> pd.DataFrame:
    """Matured (m >= mature_m) gross severity on lender alone, then on lender with LTV bucket
    (`lender_gap.STRUCTURE_BINS['ltv']`), new/used, age at charge-off, original term and months since charge-off,
    weighted by charged-off dollars, HC1 standard errors. Recovery rates are clipped to [0, 1] first (a recovery
    above the write-off, fees and interest included, would otherwise give a negative severity; counted in
    `n_clipped`). Rows: spec, term, coef (severity points against `base`), se, lo95, hi95, n, n_clipped."""
    import statsmodels.formula.api as smf

    d = co[co["m"] >= mature_m].copy()
    d["sev"] = 1.0 - d["rec_rate"].clip(0, 1)
    n_clipped = int(((d["rec_rate"] < 0) | (d["rec_rate"] > 1)).sum())
    d["ltv_b"] = pd.cut(pd.to_numeric(d["ltv"], errors="coerce"), lender_gap.STRUCTURE_BINS["ltv"]).astype(str)
    d["term_b"] = pd.cut(pd.to_numeric(d["orig_term"], errors="coerce"), lender_gap.STRUCTURE_BINS["orig_term"]).astype(str)
    d["age_b"] = pd.cut(d["age_co"], AGE_BINS, labels=AGE_LABELS).astype(str)
    d["m_b"] = pd.cut(d["m"], [mature_m - 1, 11, 17, 999], labels=["9-11", "12-17", "18+"]).astype(str)
    d["nu"] = d["new_used"].astype(str)
    nm = d["lender"].value_counts()
    excluded = sorted(nm[nm < MIN_MATURED].index)
    d = d[~d["lender"].isin(excluded)]
    lenders = sorted(d["lender"].unique())
    if base not in lenders:
        base = lenders[0]
    rows = []
    specs = {"lender only": "sev ~ C(lender, Treatment(%r))" % base,
             "at constant structure": ("sev ~ C(lender, Treatment(%r)) + C(ltv_b) + C(nu) + C(age_b) + C(term_b) + C(m_b)"
                                       % base)}
    for name, f in specs.items():
        r = smf.wls(f, data=d, weights=d["ead"]).fit(cov_type="HC1")
        for t in r.params.index:
            if not t.startswith("C(lender"):
                continue
            lender = t.split("[T.")[1].rstrip("]")
            ci = r.conf_int().loc[t]
            rows.append({"spec": name, "lender": lender, "base": base, "coef": float(r.params[t]),
                         "se": float(r.bse[t]), "lo95": float(ci[0]), "hi95": float(ci[1]),
                         "n": int(r.nobs), "n_clipped": n_clipped})
    # raw matured severity per lender, for the table beside the coefficients
    raw = d.groupby("lender").apply(lambda g: pd.Series({
        "severity_matured": float(1 - (g["recovered"].clip(upper=g["ead"]).clip(lower=0)).sum() / g["ead"].sum()),
        "n_matured": int(len(g)), "ltv_median": float(pd.to_numeric(g["ltv"], errors="coerce").median()),
        "used_share": float((g["nu"] == "2").mean()), "age_co_median": float(g["age_co"].median())}),
        include_groups=False).reset_index()
    for name in specs:
        rows.append({"spec": name, "lender": base, "base": base, "coef": 0.0, "se": 0.0, "lo95": 0.0, "hi95": 0.0,
                     "n": int(len(d)), "n_clipped": n_clipped})
    out = pd.DataFrame(rows).merge(raw, on="lender", how="left")
    out["excluded_lenders"] = ",".join(excluded)
    return out.sort_values(["spec", "lender"]).reset_index(drop=True)


# ----------------------------------------------------------------------------- dollar incidence

def weighted_life_tables(gid: np.ndarray, n_groups: int, clock: lender_gap.Clock, horizon: int,
                         w: np.ndarray, count_w: np.ndarray | None = None,
                         min_risk_set: int = survival.MIN_RISK_SET):
    """`lender_gap.group_life_tables` with dollar weights `w` but the risk-set floor on loan counts (`count_w`,
    default one per loan): a month's hazard is zero when fewer than `min_risk_set` loans are at risk, whatever their
    dollars. Returns (n_at_risk, n_events, aj_dollar)."""
    count_w = np.ones(len(gid)) if count_w is None else count_w
    n_ar, n_co, _ = lender_gap.group_life_tables(gid, n_groups, clock, horizon, count_w, min_risk_set)
    ar_d, co_d, _ = lender_gap.group_life_tables(gid, n_groups, clock, horizon, w * count_w, 1)
    # the competing exits in dollars, rebuilt the same way group_life_tables does
    ok = clock.keep & (gid >= 0) & (w * count_w > 0)
    W = horizon + 2
    x = np.clip(clock.exit[ok], 0, horizon + 1)
    g, ww = gid[ok].astype(np.int64), (w * count_w)[ok]
    cp = clock.comp[ok]
    d_cp = np.bincount(g[cp] * W + x[cp], weights=ww[cp], minlength=n_groups * W).reshape(n_groups, W)[:, :horizon + 1]
    totals = np.bincount(gid[gid >= 0], weights=count_w[gid >= 0], minlength=n_groups)[:, None]
    floor = np.where(totals >= max(int(min_risk_set), 1), max(int(min_risk_set), 1), 1.0)
    enough = n_ar >= floor
    with np.errstate(divide="ignore", invalid="ignore"):
        h_co = np.where(enough & (ar_d > 0), co_d / ar_d, 0.0)
        h_all = np.where(enough & (ar_d > 0), (co_d + d_cp) / ar_d, 0.0)
    s = np.cumprod(1 - h_all, axis=1)
    s_prev = np.concatenate([np.ones((n_groups, 1)), s[:, :-1]], axis=1)
    return n_ar, n_co, np.cumsum(s_prev * h_co, axis=1), enough


def _ead_ratio(loans: pd.DataFrame, gid: np.ndarray, n_groups: int, lender_codes: np.ndarray, n_lenders: int,
               w: np.ndarray) -> np.ndarray:
    """Per group: charged-off principal over the original amount of the same trust charge-offs (weights `w`),
    the lender's ratio where the group has fewer than EAD_MIN charge-offs."""
    et = loans["exit_type_trust"] if "exit_type_trust" in loans else loans["exit_type"]
    amt = pd.to_numeric(loans["chargeoff_amount"], errors="coerce").fillna(0).to_numpy()
    co = (et.astype(str) == "chargeoff").to_numpy() & (amt > 0) & (gid >= 0)
    orig = loans["orig_amount"].to_numpy(dtype=float)
    num = np.bincount(gid[co], weights=(amt * w)[co], minlength=n_groups)
    den = np.bincount(gid[co], weights=(orig * w)[co], minlength=n_groups)
    cnt = np.bincount(gid[co], weights=w[co], minlength=n_groups)
    lnum = np.bincount(lender_codes[co], weights=(amt * w)[co], minlength=n_lenders)
    lden = np.bincount(lender_codes[co], weights=(orig * w)[co], minlength=n_lenders)
    with np.errstate(divide="ignore", invalid="ignore"):
        own = num / den
        lend = lnum / lden
    return own, lend, cnt


def dollar_cells(loans: pd.DataFrame, n_boot: int = N_BOOT, seed: int = 0, horizon: int = HORIZON,
                 pool_offset: int = survival.POOL_OFFSET, recovery: pd.DataFrame | None = None,
                 pooled: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    """b7_dollar_loss.csv and b7_dollar_gap.csv (see the module docstring). `loans` on the default definition.
    With `pooled`, one cell per lender over every score (score_b 'all'), same rules, and no gap table."""
    df = survival.as_defaults(loans).reset_index(drop=True)
    df["score_b"] = "all" if pooled else survival.score_bucket(df["score"])
    clock = lender_gap.Clock(df, pool_offset)
    gid, frame = lender_gap._grouping(df, ["lender", "score_b"])
    lcodes, lnames = pd.factorize(df["lender"])
    lender_of_group = pd.Series(range(len(lnames)), index=lnames).reindex(frame["lender"]).to_numpy()
    orig = df["orig_amount"].to_numpy(dtype=float)
    co = chargeoffs(df)
    if recovery is None:
        _, recovery = development(co, "lender", n_boot=0)
    U = recovery.set_index("lender")["ultimate"].reindex(lnames).to_numpy()

    def point(w_count, U_l):
        n_ar, n_co, ajd, enough = weighted_life_tables(gid, len(frame), clock, horizon, orig, w_count)
        _, _, aj_n = lender_gap.group_life_tables(gid, len(frame), clock, horizon, w_count)
        own, lend, cnt = _ead_ratio(df, gid, len(frame), lcodes, len(lnames), w_count)
        ead = np.where(cnt >= EAD_MIN, own, lend[lender_of_group])
        lgd = 1 - U_l[lender_of_group]
        el = ajd[:, horizon] * ead * lgd
        return n_ar, n_co, aj_n[:, horizon], ajd[:, horizon], ead, lgd, el, enough

    ones = np.ones(len(df))
    n_ar, n_co, cif_n, cif_d, ead, lgd, el, enough = point(ones, U)
    cells = frame.copy()
    cells["at_risk"] = n_ar[:, horizon]
    cells[lender_gap.EVENTS] = n_co[:, :horizon + 1].sum(axis=1)
    cells["aj_chargeoff"] = cif_n
    cells["cif_dollar"] = cif_d
    cells["ead_ratio"] = ead
    cells["lgd"] = lgd
    cells["dollar_el"] = el
    cells["exposure_months"] = enough[:, 1:horizon + 1].sum(axis=1)
    # usable cells and the late-entry rule exactly as b1
    life = pd.DataFrame({"lender": np.repeat(frame["lender"].to_numpy(), horizon + 1),
                         "score_b": np.repeat(frame["score_b"].to_numpy(), horizon + 1),
                         "age": np.tile(np.arange(horizon + 1), len(frame)), "at_risk": n_ar.ravel()})
    # the ratio uses b1's own usable-cell rule (lender_gap.gap_table: loans, at-risk and 10-default floors, no first-age
    # filter), so the count median here is the published one; the late-entry rule blanks the cell values below
    usable = lender_gap.usable_cells(cells.assign(score_b="0") if pooled else cells)
    cells["usable"] = cells["gid"].isin(usable["gid"])
    reps = {"cif_dollar": [], "dollar_el": [], "lgd": [], "gap": []}
    if n_boot:
        rng = np.random.default_rng(seed)
        by_lender = [np.flatnonzero(lcodes == i) for i in range(len(lnames))]
        for b in range(n_boot):
            w = np.empty(len(df))
            for ix in by_lender:
                w[ix] = np.bincount(rng.integers(0, len(ix), len(ix)), minlength=len(ix))
            rb = _weighted_recovery(co, _co_weights(df, w))
            Ub = rb.set_index("lender")["ultimate"].reindex(lnames).to_numpy()
            _, _, _, cdb, _, lgdb, elb, _ = point(w, Ub)
            reps["cif_dollar"].append(cdb)
            reps["dollar_el"].append(elb)
            reps["lgd"].append(lgdb)
            if not pooled:
                reps["gap"].append(_gap_median(usable.assign(aj_chargeoff=elb[usable["gid"].to_numpy()]))[0])
    for k in ("cif_dollar", "dollar_el"):
        if reps[k]:
            arr = np.vstack(reps[k])
            cells[k + "_lo95"] = np.nanpercentile(arr, 2.5, axis=0)
            cells[k + "_hi95"] = np.nanpercentile(arr, 97.5, axis=0)
        else:
            cells[k + "_lo95"] = cells[k + "_hi95"] = np.nan
    # blank cells b1 would blank (late first age), keeping the counts
    cells = lender_gap.blank_late_entry_cells(cells, life, cols=("aj_chargeoff", "cif_dollar", "cif_dollar_lo95",
                                                                 "cif_dollar_hi95", "dollar_el", "dollar_el_lo95",
                                                                 "dollar_el_hi95"))
    cells["n_boot"] = len(reps["dollar_el"])
    gap = pd.DataFrame() if pooled else gap_rows(usable, cells, reps["gap"], n_boot=len(reps["gap"]))
    cells = cells.drop(columns=["gid"])
    keep = ["lender", "score_b", "n_loans", "at_risk", lender_gap.EVENTS, "first_age", "usable", "aj_chargeoff",
            "cif_dollar", "cif_dollar_lo95", "cif_dollar_hi95", "ead_ratio", "lgd", "dollar_el", "dollar_el_lo95",
            "dollar_el_hi95", "exposure_months", "n_boot"]
    return cells[keep].rename(columns={lender_gap.EVENTS: "defaults", "aj_chargeoff": "cif_count"}), gap


def _co_weights(df: pd.DataFrame, w: np.ndarray) -> np.ndarray:
    """Bootstrap weights of the loans in `chargeoffs(df)`, in its row order."""
    et = df["exit_type_trust"] if "exit_type_trust" in df else df["exit_type"]
    sel = (et.astype(str) == "chargeoff").to_numpy() & (pd.to_numeric(df["chargeoff_amount"], errors="coerce") > 0).to_numpy()
    return w[sel]


def _weighted_recovery(co: pd.DataFrame, w: np.ndarray) -> pd.DataFrame:
    """Ultimate recovery per lender from bootstrap-weighted charge-offs (no inner bootstrap)."""
    cells = development_cells(co, ["lender"], MAX_M, w)
    rows = []
    for key, g in cells.groupby("lender"):
        try:
            U = ultimate(*_fit_group(g))
        except (ValueError, RuntimeError):
            U = np.nan
        rows.append({"lender": key, "ultimate": U})
    return pd.DataFrame(rows)


def _gap_median(cells: pd.DataFrame) -> tuple[float, pd.DataFrame]:
    br = lender_gap.bucket_ratios(cells)
    ok = br["ratio"].dropna()
    return (float(ok.median()) if len(ok) else np.nan), br


def gap_rows(usable: pd.DataFrame, cells: pd.DataFrame, boot_medians: list[float], n_boot: int) -> pd.DataFrame:
    """The same-bucket lender ratio on the count basis (b1's) and the dollar basis, bucket by bucket and the
    median, with the dollar median's bootstrap interval. The cells, and which may divide (10 defaults), are b1's."""
    u_count = usable.copy()
    u_dollar = usable.copy()
    u_dollar["aj_chargeoff"] = cells.set_index("gid")["dollar_el"].reindex(usable["gid"]).to_numpy()
    rows = []
    for basis, u in (("count", u_count), ("dollar", u_dollar)):
        med, br = _gap_median(u.dropna(subset=["aj_chargeoff"]))
        for r in br.itertuples():
            rows.append({"basis": basis, "stat": "bucket", "lo": int(r.lo), "worst": r.worst, "best": r.best,
                         "worst_rate": r.worst_rate, "best_rate": r.best_rate, "ratio": r.ratio,
                         "n_lenders": int(r.n_lenders)})
        ok = br["ratio"].dropna()
        row = {"basis": basis, "stat": "median", "ratio": med, "n_lenders": int(len(ok)),
               "range_lo": float(ok.min()) if len(ok) else np.nan, "range_hi": float(ok.max()) if len(ok) else np.nan}
        if basis == "dollar" and boot_medians:
            v = np.array(boot_medians, dtype=float)
            v = v[np.isfinite(v)]
            if len(v):
                row["lo95"], row["hi95"] = (float(x) for x in np.percentile(v, [2.5, 97.5]))
        row["n_boot"] = n_boot if basis == "dollar" else 0
        rows.append(row)
        if basis == "dollar":
            # the count ratio over the same buckets, so the two medians compare like with like
            dl = {int(r.lo) for r in br.itertuples() if np.isfinite(r.ratio)}
            cnt = [r["ratio"] for r in rows if r["basis"] == "count" and r["stat"] == "bucket" and r["lo"] in dl
                   and np.isfinite(r["ratio"])]
            rows.append({"basis": "count", "stat": "median_same_buckets", "ratio": float(np.median(cnt)) if cnt else np.nan,
                         "n_lenders": len(cnt), "range_lo": min(cnt, default=np.nan), "range_hi": max(cnt, default=np.nan),
                         "n_boot": 0})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- spread over loss

def spread_cells(loans: pd.DataFrame, dollar: pd.DataFrame, horizon: int = HORIZON) -> pd.DataFrame:
    """b7_spread_over_loss.csv: per lender x bucket, median APR, annualised net loss (dollar_el x 12 / exposure
    months) with its interval, and the spread = median APR - annualised loss. Blank where the dollar cell is."""
    df = loans.copy()
    df["score_b"] = survival.score_bucket(df["score"])
    apr = df.groupby(["lender", "score_b"])["orig_apr"].median().rename("apr_median").reset_index()
    apr_all = df.groupby("lender")["orig_apr"].median().rename("apr_median").reset_index().assign(score_b="all")
    apr = pd.concat([apr_all, apr], ignore_index=True)
    d = dollar.merge(apr, on=["lender", "score_b"], how="left")
    em = d["exposure_months"].where(d["exposure_months"] > 0)
    f = horizon / em
    d["loss_annualised"] = d["dollar_el"] * f
    d["loss_annualised_lo95"] = d["dollar_el_lo95"] * f
    d["loss_annualised_hi95"] = d["dollar_el_hi95"] * f
    d["spread_over_loss"] = d["apr_median"] - d["loss_annualised"]
    d["spread_lo95"] = d["apr_median"] - d["loss_annualised_hi95"]
    d["spread_hi95"] = d["apr_median"] - d["loss_annualised_lo95"]
    return d[["lender", "score_b", "n_loans", "usable", "apr_median", "dollar_el", "exposure_months",
              "loss_annualised", "loss_annualised_lo95", "loss_annualised_hi95", "spread_over_loss", "spread_lo95",
              "spread_hi95"]]


def run_b7(loans: pd.DataFrame, out, n_boot: int = N_BOOT) -> dict:
    """Write every b7 table: b7_severity_dropped, b7_recovery_curves, b7_recovery (per lender), b7_recovery_deal,
    b7_recovery_holdout, b7_severity_drivers, b7_dollar_loss, b7_dollar_gap, b7_spread_over_loss."""
    from pathlib import Path

    out = Path(out)
    co = chargeoffs(loans)
    dropped_counts(loans).to_csv(out / "b7_severity_dropped.csv", index=False)
    curves, rec = development(co, "lender", n_boot=n_boot)
    curves.to_csv(out / "b7_recovery_curves.csv", index=False, float_format="%.10g")
    rec.to_csv(out / "b7_recovery.csv", index=False, float_format="%.10g")
    _, rec_deal = development(co, "deal", n_boot=0)
    rec_deal.to_csv(out / "b7_recovery_deal.csv", index=False, float_format="%.10g")
    ho = holdout(co, "deal")
    ho.to_csv(out / "b7_recovery_holdout.csv", index=False, float_format="%.10g")
    severity_regression(co).to_csv(out / "b7_severity_drivers.csv", index=False, float_format="%.10g")
    cells, gap = dollar_cells(loans, n_boot=n_boot, recovery=rec)
    pooled, _ = dollar_cells(loans, n_boot=n_boot, recovery=rec, pooled=True)
    cells = pd.concat([pooled, cells], ignore_index=True)
    cells.to_csv(out / "b7_dollar_loss.csv", index=False, float_format="%.10g")
    gap.to_csv(out / "b7_dollar_gap.csv", index=False, float_format="%.10g")
    spread_cells(loans, cells).to_csv(out / "b7_spread_over_loss.csv", index=False, float_format="%.10g")
    return {"recovery": rec, "holdout": ho, "gap": gap}
