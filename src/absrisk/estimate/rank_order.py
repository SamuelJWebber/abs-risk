"""Does the score rank risk? Held-out discrimination and lender-transfer calibration (TASKS R2-2, methods.md 9).

The protocol in design/methods.md section 9.1 was committed before any test set was scored; this module implements
it. In short:

  window   default = survival.as_defaults; a loan is at risk from pool month POOL_OFFSET for WINDOW months
  model    discrete-time logit on loan-months: age-bin and pool-bin dummies + the model's covariates, continuous
           covariates as linear splines (knots at training quartiles, clipped to training p1-p99, median-imputed with
           a missing flag), fitted as a binomial over (loan, age bin, pool bin) segments
  rank     each model ranks loans by its covariate index (linear predictor without the time terms)
  metric   concordance among loans at risk in the same deal and calendar month (cases = defaults that month);
           Gini = 2C - 1; KS between the index of defaults and of non-default loan-months; loan bootstrap
  splits   out-of-time (older deal -> newer deal) for two-deal lenders; a 70/30 split on a salted SHA-256 of
           (deal, asset_id) for every lender
  transfer model (d) with time terms, fitted on six lenders, applied to the seventh: O/E overall and by score decile

Outputs (run_b8): b8_rank_order.csv (Gini, KS, C per lender x split x model, with intervals and counts),
b8_exeter_vs_captives.csv (score-only Gini differences), b8_model_gains.csv (paired Gini gains between models on
the same test loans), b8_transfer.csv (O/E and cumulative default, observed and
predicted, overall and by decile).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import hazard, survival

WINDOW = 12                       # months of exposure from pool month POOL_OFFSET
POOL_BINS = [2, 5, 8, 10**6]      # pool months 3-5 / 6-8 / 9+ (the window starts at 3)
POOL_LABELS = ["3-5", "6-8", "9+"]
TEST_SHARE = 0.30
SALT = "r2-held-out"
N_BOOT = 200
RIDGE = 1e-6
COMMON_BAND = (560, 680)          # score band for the like-for-like Exeter-captive comparison (methods.md 9.1)
OUT_OF_TIME = {"carmax": ("carmax-2025-1", "carmax-2026-2"), "exeter": ("exeter-2025-1", "exeter-2025-5"),
               "santander": ("sdart-2025-1", "sdart-2026-1")}

STRUCTURE = ["log_amount", "pti", "ltv", "orig_term", "used"]
MODELS = {
    "a_score": ["score"],
    "b_apr": ["orig_apr"],
    "c_score_apr": ["score", "orig_apr"],
    "d_score_structure": ["score"] + STRUCTURE,
    "e_structure_apr": ["score"] + STRUCTURE + ["orig_apr"],
}
MODEL_LABELS = {"a_score": "(a) score", "b_apr": "(b) APR", "c_score_apr": "(c) score + APR",
                "d_score_structure": "(d) score + structure", "e_structure_apr": "(e) score + structure + APR"}
BINARY = {"used"}
TRANSFER_MODEL = "d_score_structure"


# ---------------------------------------------------------------- data

def prepare(loans: pd.DataFrame, pool_offset: int = survival.POOL_OFFSET, window: int = WINDOW) -> pd.DataFrame:
    """One row per loan that is at risk at least one month in the window: entry/exit age in the window, whether it
    defaulted inside it, calendar month of entry, and the covariates the models use."""
    a = survival.ages(loans, pool_offset=pool_offset)
    entry = a["entry_age"].to_numpy().astype(int)
    exit_ = a["exit_age"].to_numpy().astype(int)
    ev = a["event"].to_numpy()
    last = np.minimum(exit_, entry + window - 1)
    keep = exit_ >= entry
    out = pd.DataFrame({
        "deal": loans["deal"].astype(str).to_numpy(), "lender": loans["lender"].astype(str).to_numpy(),
        "asset_id": loans["asset_id"].astype(str).to_numpy() if "asset_id" in loans else np.arange(len(loans)).astype(str),
        "entry": entry, "last": last, "pool0": entry,   # pool month POOL_OFFSET sits at age `entry`
        "default": (ev == "chargeoff") & (exit_ <= entry + window - 1),
    })
    om = loans["orig_month"] if "orig_month" in loans else None
    if om is not None:
        d = pd.to_datetime(om)
        out["orig_mi"] = (d.dt.year * 12 + d.dt.month).to_numpy()
    else:
        out["orig_mi"] = 0
    out["score"] = pd.to_numeric(loans["score"], errors="coerce").to_numpy()
    out["orig_apr"] = pd.to_numeric(loans["orig_apr"], errors="coerce").to_numpy()
    amt = pd.to_numeric(loans["orig_amount"], errors="coerce").to_numpy()
    out["log_amount"] = np.log(np.where(amt > 0, amt, np.nan))
    for c in ("pti", "ltv", "orig_term"):
        out[c] = pd.to_numeric(loans[c], errors="coerce").to_numpy() if c in loans else np.nan
    nu = loans["new_used"].astype(str).to_numpy() if "new_used" in loans else np.array(["2"] * len(loans))
    out["used"] = (nu == "2").astype(float)
    return out[keep].reset_index(drop=True)


def hash_test(deal: pd.Series, asset_id: pd.Series, share: float = TEST_SHARE, salt: str = SALT) -> np.ndarray:
    """True for the test side of the fixed 70/30 split: first 8 hex digits of SHA-256(salt|deal|asset_id) / 16^8."""
    u = [int(hashlib.sha256(f"{salt}|{d}|{a}".encode()).hexdigest()[:8], 16) / 16**8
         for d, a in zip(deal.astype(str), asset_id.astype(str))]
    return np.asarray(u) < share


def segments(df: pd.DataFrame) -> pd.DataFrame:
    """Split each loan's window into (age bin, pool bin) segments: months at risk and whether the default falls in it.
    Returns the loan index (`row`), the two bin labels, `n` months and `k` defaults (0/1)."""
    ages = np.repeat(np.arange(len(df)), (df["last"] - df["entry"] + 1).to_numpy())
    age = np.concatenate([np.arange(e, l + 1) for e, l in zip(df["entry"], df["last"])]) if len(df) else np.array([], int)
    pool = age - df["pool0"].to_numpy()[ages] + survival.POOL_OFFSET
    ev = df["default"].to_numpy()[ages] & (age == df["last"].to_numpy()[ages])
    lm = pd.DataFrame({"row": ages,
                       "age_b": pd.cut(age, hazard.AGE_BINS, labels=hazard.AGE_LABELS).astype(str),
                       "pool_b": pd.cut(pool, POOL_BINS, labels=POOL_LABELS).astype(str),
                       "k": ev.astype(int)})
    return lm.groupby(["row", "age_b", "pool_b"], observed=True).agg(n=("k", "size"), k=("k", "sum")).reset_index()


# ---------------------------------------------------------------- design matrix

@dataclass
class Spline:
    lo: float
    hi: float
    knots: np.ndarray
    median: float

    @classmethod
    def fit(cls, x: np.ndarray) -> "Spline":
        v = x[np.isfinite(x)]
        if len(v) == 0:
            return cls(0.0, 0.0, np.array([]), 0.0)
        lo, hi = np.percentile(v, [1, 99])
        k = np.unique(np.percentile(np.clip(v, lo, hi), [25, 50, 75]))
        k = k[(k > lo) & (k < hi)]
        return cls(float(lo), float(hi), k, float(np.median(v)))

    def basis(self, x: np.ndarray, name: str) -> pd.DataFrame:
        miss = ~np.isfinite(x)
        z = np.clip(np.where(miss, self.median, x), self.lo, self.hi)
        cols = {name: z}
        for i, k in enumerate(self.knots):
            cols[f"{name}_k{i}"] = np.maximum(z - k, 0.0)
        cols[f"{name}_na"] = miss.astype(float)
        return pd.DataFrame(cols)


class Design:
    """Covariate basis fitted on training rows, applied unchanged to test rows."""

    def __init__(self, train: pd.DataFrame, covariates: list[str]):
        self.covariates = covariates
        self.splines = {}
        self.missing = {}
        for c in covariates:
            if c in BINARY:
                continue
            x = train[c].to_numpy(dtype=float)
            sp = Spline.fit(x)
            self.missing[c] = bool((~np.isfinite(x)).any())
            self.splines[c] = sp

    def covariate_matrix(self, df: pd.DataFrame) -> pd.DataFrame:
        parts = []
        for c in self.covariates:
            if c in BINARY:
                parts.append(pd.DataFrame({c: df[c].to_numpy(dtype=float)}))
                continue
            x = df[c].to_numpy(dtype=float)
            b = self.splines[c].basis(x, c)
            if not self.missing[c]:
                b = b.drop(columns=f"{c}_na")
            parts.append(b)
        return pd.concat(parts, axis=1) if parts else pd.DataFrame(index=range(len(df)))


def _time_dummies(seg: pd.DataFrame, levels: dict[str, list[str]]) -> pd.DataFrame:
    cols = {}
    for f, lv in levels.items():
        v = seg[f].to_numpy()
        for l in lv[1:]:                        # first level is the reference
            cols[f"{f}={l}"] = (v == l).astype(float)
    return pd.DataFrame(cols)


def fit_logit(X: np.ndarray, n: np.ndarray, k: np.ndarray, ridge: float = RIDGE, max_iter: int = 50) -> np.ndarray:
    """Binomial logit (k events in n trials) by Newton-Raphson with a tiny ridge on standardised columns.
    Column 0 must be the intercept (not penalised). Returns coefficients on the original scale."""
    mu_x = X[:, 1:].mean(axis=0) if X.shape[1] > 1 else np.array([])
    sd_x = X[:, 1:].std(axis=0) if X.shape[1] > 1 else np.array([])
    sd_x = np.where(sd_x > 0, sd_x, 1.0)
    Z = X.copy()
    Z[:, 1:] = (X[:, 1:] - mu_x) / sd_x
    p0 = k.sum() / n.sum()
    beta = np.zeros(Z.shape[1])
    beta[0] = np.log(p0 / (1 - p0))
    pen = np.full(Z.shape[1], ridge * n.sum())
    pen[0] = 0.0
    for _ in range(max_iter):
        eta = Z @ beta
        p = 1 / (1 + np.exp(-eta))
        g = Z.T @ (k - n * p) - pen * beta
        W = n * p * (1 - p)
        H = (Z * W[:, None]).T @ Z + np.diag(pen)
        step = np.linalg.solve(H, g)
        beta = beta + step
        if np.max(np.abs(step)) < 1e-8:
            break
    out = beta.copy()
    out[1:] = beta[1:] / sd_x
    out[0] = beta[0] - (beta[1:] / sd_x) @ mu_x if len(mu_x) else beta[0]
    return out


@dataclass
class Fitted:
    design: Design
    time_levels: dict
    cov_names: list
    beta_cov: np.ndarray
    beta_time: np.ndarray
    intercept: float

    def index(self, df: pd.DataFrame) -> np.ndarray:
        """Covariate index (linear predictor without the time terms and intercept): the model's ranking."""
        Xc = self.design.covariate_matrix(df)[self.cov_names].to_numpy(dtype=float)
        return Xc @ self.beta_cov

    def hazard(self, df: pd.DataFrame, seg: pd.DataFrame) -> np.ndarray:
        """Predicted monthly default hazard for each segment of `seg` (rows index into `df`)."""
        idx = self.index(df)[seg["row"].to_numpy()]
        T = _time_dummies(seg, self.time_levels).to_numpy(dtype=float)
        eta = self.intercept + idx + (T @ self.beta_time if T.shape[1] else 0.0)
        return 1 / (1 + np.exp(-eta))


def fit_model(train: pd.DataFrame, covariates: list[str]) -> Fitted:
    seg = segments(train)
    levels = {"age_b": [l for l in hazard.AGE_LABELS if l in set(seg["age_b"])],
              "pool_b": [l for l in POOL_LABELS if l in set(seg["pool_b"])]}
    design = Design(train, covariates)
    C = design.covariate_matrix(train)
    # drop constant covariate columns (e.g. a missing flag that never fires)
    keep = [c for c in C.columns if np.nanstd(C[c].to_numpy(dtype=float)) > 0]
    Xc = C[keep].to_numpy(dtype=float)[seg["row"].to_numpy()]
    T = _time_dummies(seg, levels)
    T = T.loc[:, T.std() > 0] if T.shape[1] else T
    levels = {f: [lv[0]] + [l for l in lv[1:] if f"{f}={l}" in T.columns] for f, lv in levels.items()}
    X = np.column_stack([np.ones(len(seg)), Xc, T.to_numpy(dtype=float)])
    beta = fit_logit(X, seg["n"].to_numpy(dtype=float), seg["k"].to_numpy(dtype=float))
    nc = Xc.shape[1]
    return Fitted(design, levels, keep, beta[1:1 + nc], beta[1 + nc:], float(beta[0]))


# ---------------------------------------------------------------- metrics

def _strata(df: pd.DataFrame):
    """Per (deal, calendar month): positions of loans at risk and which of them default that month."""
    m = (df["last"] - df["entry"] + 1).to_numpy()
    row = np.repeat(np.arange(len(df)), m)
    off = np.concatenate([np.arange(x) for x in m]) if len(m) else np.array([], int)
    cal = df["orig_mi"].to_numpy()[row] + df["entry"].to_numpy()[row] + off
    case = df["default"].to_numpy()[row] & (off == m[row] - 1)
    deal_code = pd.factorize(df["deal"])[0][row]
    key = deal_code.astype(np.int64) * 100000 + cal.astype(np.int64)
    return row, case, key


def concordance(score: np.ndarray, row: np.ndarray, case: np.ndarray, key: np.ndarray,
                w: np.ndarray | None = None) -> tuple[float, float, float]:
    """Risk-set concordance C (cases against non-cases at risk in the same stratum, ties one half), KS, and the
    weighted number of case-control pairs. `w` = loan weights (bootstrap multiplicities)."""
    s = score[row]
    wt = np.ones(len(row)) if w is None else w[row]
    order = np.lexsort((s, key))
    s, wt, case_s, key_s = s[order], wt[order], case[order], key[order]
    num = 0.0
    den = 0.0
    bounds = np.flatnonzero(np.diff(key_s)) + 1
    starts = np.concatenate([[0], bounds])
    ends = np.concatenate([bounds, [len(key_s)]])
    for a, b in zip(starts, ends):
        cs = case_s[a:b]
        if not cs.any():
            continue
        ss, ww = s[a:b], wt[a:b]
        ctl_s, ctl_w = ss[~cs], ww[~cs]
        if ctl_w.sum() == 0:
            continue
        cum = np.concatenate([[0.0], np.cumsum(ctl_w)])     # ctl_s is sorted (within-stratum sort)
        cs_s, cs_w = ss[cs], ww[cs]
        lo = np.searchsorted(ctl_s, cs_s, side="left")
        hi = np.searchsorted(ctl_s, cs_s, side="right")
        num += float(np.sum(cs_w * (cum[lo] + 0.5 * (cum[hi] - cum[lo]))))
        den += float(cs_w.sum() * ctl_w.sum())
    c = num / den if den > 0 else np.nan
    ks = _ks(score[row], case, np.ones(len(row)) if w is None else w[row])
    return c, ks, den


def _ks(s: np.ndarray, case: np.ndarray, w: np.ndarray) -> float:
    if not case.any() or case.all():
        return np.nan
    order = np.argsort(s, kind="mergesort")
    s, case, w = s[order], case[order], w[order]
    wc = np.where(case, w, 0.0)
    wn = np.where(case, 0.0, w)
    if wc.sum() == 0 or wn.sum() == 0:
        return np.nan
    Fc = np.cumsum(wc) / wc.sum()
    Fn = np.cumsum(wn) / wn.sum()
    last = np.concatenate([s[1:] != s[:-1], [True]])        # evaluate only at the end of each tie run
    return float(np.max(np.abs(Fc[last] - Fn[last])))


def _boot_weights(df: pd.DataFrame, rng: np.random.Generator) -> np.ndarray:
    """Loan multiplicities for one bootstrap draw, resampling within deal."""
    w = np.zeros(len(df))
    for _, ix in df.groupby("deal").indices.items():
        draw = rng.integers(0, len(ix), len(ix))
        w[ix] = np.bincount(draw, minlength=len(ix))
    return w


def discrimination(test: pd.DataFrame, score: np.ndarray, n_boot: int = N_BOOT, seed: int = 0,
                   weights: list[np.ndarray] | None = None) -> dict:
    """C, Gini and KS on the test loans with percentile bootstrap intervals (loans resampled within deal). Pass
    `weights` (one multiplicity vector per draw) to reuse the same draws across models, so model differences are
    paired. The draws are also returned (`gini_draws`) so differences between lenders can be bootstrapped."""
    row, case, key = _strata(test)
    c, ks, pairs = concordance(score, row, case, key)
    if weights is None:
        rng = np.random.default_rng(seed)
        weights = [_boot_weights(test, rng) for _ in range(n_boot)]
    gd, kd = [], []
    for w in weights:
        cb, kb, _ = concordance(score, row, case, key, w)
        gd.append(2 * cb - 1)
        kd.append(kb)
    gd, kd = np.asarray(gd), np.asarray(kd)
    q = lambda v, p: float(np.nanpercentile(v, p)) if len(v) and np.isfinite(v).any() else np.nan
    return {"n_loans": int(len(test)), "n_defaults": int(test["default"].sum()),
            "loan_months": int((test["last"] - test["entry"] + 1).sum()), "pairs": float(pairs),
            "c": c, "gini": 2 * c - 1, "gini_lo95": q(gd, 2.5), "gini_hi95": q(gd, 97.5),
            "ks": ks, "ks_lo95": q(kd, 2.5), "ks_hi95": q(kd, 97.5), "gini_draws": gd}


# ---------------------------------------------------------------- splits and runs

def splits(df: pd.DataFrame) -> list[tuple[str, str, pd.DataFrame, pd.DataFrame]]:
    """(lender, split name, train, test) for every split in the protocol."""
    out = []
    test_flag = hash_test(df["deal"], df["asset_id"])
    for lender, g in df.groupby("lender", sort=True):
        if lender in OUT_OF_TIME:
            old, new = OUT_OF_TIME[lender]
            tr, te = g[g["deal"] == old], g[g["deal"] == new]
            if len(tr) and len(te):
                out.append((lender, "out_of_time", tr.reset_index(drop=True), te.reset_index(drop=True)))
        t = test_flag[g.index.to_numpy()]
        out.append((lender, "hash_70_30", g[~t].reset_index(drop=True), g[t].reset_index(drop=True)))
    return out


def rank_order_table(df: pd.DataFrame, n_boot: int = N_BOOT, models: dict = MODELS) -> tuple[pd.DataFrame, dict]:
    """b8_rank_order: one row per lender x split x model. Also returns the score-only Gini draws keyed by
    (lender, split, band) for the Exeter-captive comparison."""
    rows, draws = [], {}
    for lender, split, tr, te in splits(df):
        rng = np.random.default_rng(_seed(lender, split))
        W = [_boot_weights(te, rng) for _ in range(n_boot)]          # the same draws for every model
        band = te["score"].between(COMMON_BAND[0], COMMON_BAND[1] - 1).to_numpy()
        for m, cov in models.items():
            fit = fit_model(tr, cov)
            s = fit.index(te)
            r = discrimination(te, s, weights=W)
            draws[(lender, split, m, "all")] = (r["gini"], r["gini_draws"])
            if m == "a_score":
                draws[(lender, split, "all")] = (r["gini"], r["gini_draws"])
                rb = discrimination(te[band].reset_index(drop=True), s[band], weights=[w[band] for w in W])
                draws[(lender, split, "band")] = (rb["gini"], rb["gini_draws"])
                rows.append(_row(lender, split, m, tr, te[band], rb, band=f"{COMMON_BAND[0]}-{COMMON_BAND[1] - 1}"))
            rows.append(_row(lender, split, m, tr, te, r))
    return pd.DataFrame(rows), draws


def _seed(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def _row(lender, split, m, tr, te, r, band="all") -> dict:
    return {"lender": lender, "split": split, "model": m, "model_label": MODEL_LABELS[m], "score_band": band,
            "train_deals": ",".join(sorted(tr["deal"].unique())), "test_deals": ",".join(sorted(te["deal"].unique())),
            "train_loans": int(len(tr)), "train_defaults": int(tr["default"].sum()),
            **{k: v for k, v in r.items() if k != "gini_draws"}}


def gini_differences(draws: dict, comparisons=(("exeter", "honda"), ("exeter", "toyota"))) -> pd.DataFrame:
    """Score-only Gini: Exeter minus each captive, with a bootstrap interval from independent draws."""
    rows = []
    for band in ("all", "band"):
        for ex_split in ("out_of_time", "hash_70_30"):
            for a, b in comparisons:
                ka, kb = (a, ex_split, band), (b, "hash_70_30", band)
                if ka not in draws or kb not in draws:
                    continue
                (ga, da), (gb, db) = draws[ka], draws[kb]
                n = min(len(da), len(db))
                d = da[:n] - db[:n]
                ok = np.isfinite(d)
                rows.append({"score_band": "all" if band == "all" else f"{COMMON_BAND[0]}-{COMMON_BAND[1] - 1}",
                             "lender": a, "lender_split": ex_split, "against": b, "against_split": "hash_70_30",
                             "gini": ga, "gini_against": gb, "difference": ga - gb,
                             "diff_lo95": float(np.percentile(d[ok], 2.5)) if ok.any() else np.nan,
                             "diff_hi95": float(np.percentile(d[ok], 97.5)) if ok.any() else np.nan})
    return pd.DataFrame(rows)


APR_GAINS = (("c_score_apr", "a_score"), ("e_structure_apr", "d_score_structure"), ("d_score_structure", "a_score"))


def model_gains(draws: dict) -> pd.DataFrame:
    """Paired Gini differences between models on the same test loans (the same bootstrap draws): what APR adds to
    the score, what APR adds to score + structure, and what structure adds to the score."""
    rows = []
    keys = sorted({(k[0], k[1]) for k in draws if len(k) == 4})
    for lender, split in keys:
        for big, small in APR_GAINS:
            a, b = draws.get((lender, split, big, "all")), draws.get((lender, split, small, "all"))
            if a is None or b is None:
                continue
            d = a[1] - b[1]
            ok = np.isfinite(d)
            rows.append({"lender": lender, "split": split, "model": big, "against": small,
                         "gini": a[0], "gini_against": b[0], "gain": a[0] - b[0],
                         "gain_lo95": float(np.percentile(d[ok], 2.5)) if ok.any() else np.nan,
                         "gain_hi95": float(np.percentile(d[ok], 97.5)) if ok.any() else np.nan})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- lender transfer

def transfer_table(df: pd.DataFrame, n_boot: int = N_BOOT, covariates: list[str] | None = None,
                   deciles: int = 10) -> pd.DataFrame:
    """Leave one lender out: fit the pooled model on the others, predict the left-out lender.

    Per lender, an 'all' row and one row per score decile (deciles of the left-out lender's own scores; missing
    scores form their own group): observed and expected defaults, O/E with a loan-bootstrap interval, and the
    cumulative default to the last pool month the lender's data reach, observed and predicted (cause-specific)."""
    covariates = covariates or MODELS[TRANSFER_MODEL]
    rows = []
    for lender in sorted(df["lender"].unique()):
        tr = df[df["lender"] != lender].reset_index(drop=True)
        te = df[df["lender"] == lender].reset_index(drop=True)
        fit = fit_model(tr, covariates)
        lm = _loan_months(te)
        lm["h"] = fit.hazard(te, lm)
        sc = te["score"].to_numpy(dtype=float)
        dec = np.full(len(te), "none", dtype=object)
        ok = np.isfinite(sc)
        if ok.sum() >= deciles:
            q = pd.qcut(pd.Series(sc[ok]).rank(method="first"), deciles, labels=False).to_numpy()
            dec[ok] = [f"d{int(i) + 1:02d}" for i in q]
        groups = [("all", np.ones(len(te), bool))] + [(g, dec == g) for g in sorted(set(dec))]
        rng = np.random.default_rng(_seed("transfer", lender))
        W = np.stack([_boot_weights(te, rng) for _ in range(n_boot)]) if n_boot else np.zeros((0, len(te)))
        for gname, mask in groups:
            sel = mask[lm["row"].to_numpy()]
            sub = lm[sel]
            O, E = float(sub["k"].sum()), float(sub["h"].sum())
            if n_boot:
                o_loan = np.bincount(sub["row"], weights=sub["k"].to_numpy(dtype=float), minlength=len(te))
                e_loan = np.bincount(sub["row"], weights=sub["h"].to_numpy(dtype=float), minlength=len(te))
                Ob, Eb = W @ o_loan, W @ e_loan
                oe = np.where(Eb > 0, Ob / Eb, np.nan)
                lo, hi = np.nanpercentile(oe, [2.5, 97.5])
            else:
                lo = hi = np.nan
            cum_o, cum_e, months = _cumulative(sub)
            sc_g = sc[mask]
            rows.append({"lender": lender, "group": gname, "n_loans": int(mask.sum()),
                         "score_lo": float(np.nanmin(sc_g)) if np.isfinite(sc_g).any() else np.nan,
                         "score_hi": float(np.nanmax(sc_g)) if np.isfinite(sc_g).any() else np.nan,
                         "loan_months": int(len(sub)), "observed": O, "expected": E,
                         "o_e": O / E if E > 0 else np.nan, "o_e_lo95": float(lo), "o_e_hi95": float(hi),
                         "cum_observed": cum_o, "cum_predicted": cum_e, "pool_months": months,
                         "train_lenders": ",".join(sorted(tr["lender"].unique()))})
    return pd.DataFrame(rows)


def _loan_months(df: pd.DataFrame) -> pd.DataFrame:
    """One row per test loan-month in the window with its age bin, pool bin, pool month and default flag."""
    m = (df["last"] - df["entry"] + 1).to_numpy()
    row = np.repeat(np.arange(len(df)), m)
    off = np.concatenate([np.arange(x) for x in m]) if len(m) else np.array([], int)
    age = df["entry"].to_numpy()[row] + off
    pool = off + survival.POOL_OFFSET
    k = (df["default"].to_numpy()[row] & (off == m[row] - 1)).astype(int)
    return pd.DataFrame({"row": row, "pool": pool, "k": k,
                         "age_b": pd.cut(age, hazard.AGE_BINS, labels=hazard.AGE_LABELS).astype(str),
                         "pool_b": pd.cut(pool, POOL_BINS, labels=POOL_LABELS).astype(str)})


def _cumulative(lm: pd.DataFrame, min_risk_set: int = survival.MIN_RISK_SET) -> tuple[float, float, int]:
    """1 - prod(1 - h_t) over pool months with at least `min_risk_set` loan-months, observed and predicted."""
    g = lm.groupby("pool").agg(N=("k", "size"), O=("k", "sum"), H=("h", "mean"))
    g = g[g["N"] >= min_risk_set]
    if g.empty:
        return np.nan, np.nan, 0
    obs = 1 - np.prod(1 - g["O"] / g["N"])
    pred = 1 - np.prod(1 - g["H"])
    return float(obs), float(pred), int(len(g))


def compare_b2(transfer: pd.DataFrame, b2: pd.DataFrame | None) -> pd.DataFrame:
    """Lender O/E beside b2's terms-specification lender odds ratio (against Santander)."""
    t = transfer[transfer["group"] == "all"][["lender", "o_e", "o_e_lo95", "o_e_hi95"]].copy()
    if b2 is None or b2.empty:
        return t
    b = b2[(b2["spec"] == "terms") & (b2["event"] == "chargeoff")][["lender", "odds_ratio", "lo95", "hi95"]]
    b = b.rename(columns={"odds_ratio": "b2_terms_or", "lo95": "b2_lo95", "hi95": "b2_hi95"})
    t = t.merge(b, on="lender", how="left")
    t.loc[t["lender"] == "santander", "b2_terms_or"] = t.loc[t["lender"] == "santander", "b2_terms_or"].fillna(1.0)
    return t


# ---------------------------------------------------------------- stage

def run_b8(loans: pd.DataFrame, out: Path, n_boot: int | None = None) -> dict:
    """Write b8_rank_order.csv, b8_model_gains.csv, b8_exeter_vs_captives.csv, b8_transfer.csv (methods.md 9).
    `n_boot` defaults to the module's N_BOOT, read at call time so a test can lower it."""
    n_boot = N_BOOT if n_boot is None else n_boot
    df = prepare(loans)
    ro, draws = rank_order_table(df, n_boot=n_boot)
    ro.to_csv(out / "b8_rank_order.csv", index=False)
    gd = gini_differences(draws)
    gd.to_csv(out / "b8_exeter_vs_captives.csv", index=False)
    mg = model_gains(draws)
    mg.to_csv(out / "b8_model_gains.csv", index=False)
    tf = transfer_table(df, n_boot=n_boot)
    b2p = out / "b2_lender_intervals.csv"
    cmp = compare_b2(tf, pd.read_csv(b2p) if b2p.exists() else None)
    tf = tf.merge(cmp.drop(columns=["o_e", "o_e_lo95", "o_e_hi95"]), on="lender", how="left")
    tf.loc[tf["group"] != "all", [c for c in ("b2_terms_or", "b2_lo95", "b2_hi95") if c in tf]] = np.nan
    tf.to_csv(out / "b8_transfer.csv", index=False)
    return {"rank_order": ro, "exeter": gd, "gains": mg, "transfer": tf}
