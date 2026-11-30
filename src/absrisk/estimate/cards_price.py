"""Card trusts against price: yield minus loss, payment rate, and how much of a loss gap payment rate carries (R2-1).

The cards pages rank trusts on loss. A trust's yield is built to absorb its loss, and the share of balances paid
off each month (payment rate: transactors against revolvers) drives card loss in a way a FICO mix does not capture.

`yield_table` (a3_yield_and_payment.csv). Per trust over a common window: annualised yield, gross and net charge-off,
yield minus loss ("spread over loss") and monthly payment rate, each a geometric mean of monthly rates:

    monthly r_m = printed annual rate converted back by the trust's own annualisation (`co_annualisation`):
                  x12 -> r / 12; x365_over_days and actual_365 -> r x days / 365, days = days since the previous
                  report (a calendar month at the five month-end trusts, Citi's due period of 28-33 days)
    annualised  = 12 x (geometric mean of (1 + r_m) - 1)

The yield rows are taken to use the same annualisation as the trust's charge-off rows; the certificates print no
formula for yield (design/scout-cards.md). Payment rate is monthly and is averaged the same way without annualising.

Recoveries. Every trust's yield column is a gross yield, but three of them count recoveries inside it: Synchrony
("Finance Charge Collections + Recoveries"), Bank of America ("Total Cash Yield (incl. recoveries)") and American
Express (its pooling agreement treats recoveries as finance charge collections, prospectus Annex I). Chase and Citi
subtract a net loss from a yield without recoveries. For the first three the loss subtracted is the gross
charge-off rate (recoveries are already in the yield); for Chase and Citi it is the net rate. COMET's label does not
say, so it is shown on the net rate and flagged. `spread_naive` (yield minus net for everyone) is kept beside it.
This is not a margin: there is no funding cost (the base rate), servicing fee or interchange split in it.

`payment_rate_regression`. The a1 residual's question with payment rate added: a pooled regression over trust-months
of the net charge-off rate on the score-mix prediction (a1, one row per shape) and payment rate, month fixed effects,
Driscoll-Kraay standard errors, with and without trust fixed effects. There are six trusts, so without trust effects
the payment-rate slope rests on six trust averages; with them it rests on each trust's movement over time, which is
a different question (a trust's payment rate rising in a month) and is not applied to the cross-trust gap.
`gap_share` then splits the mean Synchrony-minus-Amex net loss gap into the parts the fitted prediction and payment
rate account for. Descriptive: payment rate is a behaviour of the same borrowers, not a lever.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

YIELD_INCLUDES_RECOVERIES = {"synchrony": True, "bofa": True, "amex": True, "chase": False, "citi": False,
                             "comet": None}   # None: the certificate label does not say
WINDOW = ("2019-01-01", "2026-10-31")
PAIR = ("synchrony", "amex")      # the gap the conclusions page leads with


def monthly_rate(df: pd.DataFrame, col: str) -> pd.Series:
    """The printed annualised rate in `col` converted back to a rate for the reporting period."""
    d = df.sort_values(["trust", "period_end"]).copy()
    pe = pd.to_datetime(d["period_end"])
    prev = pe.groupby(d["trust"]).shift(1)
    days = (pe - prev).dt.days.astype("float")
    days = days.fillna(pe.dt.days_in_month.astype(float))
    conv = d["co_annualisation"].astype(str)
    unknown = set(conv.unique()) - {"x12", "x365_over_days", "actual_365"}
    if unknown:
        raise ValueError(f"unknown annualisation {sorted(unknown)}")
    r = d[col].astype(float)
    out = np.where(conv == "x12", r / 12.0, r * days / 365.0)
    return pd.Series(out, index=d.index).reindex(df.index)


def _geo_annual(r: pd.Series) -> float:
    r = r.dropna()
    return float(12.0 * (np.exp(np.log1p(r).mean()) - 1.0)) if len(r) else np.nan


def _geo(r: pd.Series) -> float:
    r = r.dropna()
    return float(np.exp(np.log1p(r).mean()) - 1.0) if len(r) else np.nan


def yield_table(monthly: pd.DataFrame, start: str = WINDOW[0], end: str = WINDOW[1]) -> pd.DataFrame:
    """a3_yield_and_payment.csv: one row per trust (see the module docstring)."""
    d = monthly.copy()
    d["period_end"] = pd.to_datetime(d["period_end"])
    d = d[(d["period_end"] >= pd.Timestamp(start)) & (d["period_end"] <= pd.Timestamp(end))]
    for c in ("yield", "net_co_rate", "gross_co_rate"):
        d[c + "_m"] = monthly_rate(d, c)
    rows = []
    for trust, g in d.groupby("trust"):
        inc = YIELD_INCLUDES_RECOVERIES.get(trust)
        y, net, gross = _geo_annual(g["yield_m"]), _geo_annual(g["net_co_rate_m"]), _geo_annual(g["gross_co_rate_m"])
        loss = gross if inc else net
        rows.append({"trust": trust, "months": int(len(g)), "first": g["period_end"].min().date().isoformat(),
                     "last": g["period_end"].max().date().isoformat(),
                     "annualisation": ",".join(sorted(g["co_annualisation"].astype(str).unique())),
                     "yield": y, "net_co": net, "gross_co": gross,
                     "yield_includes_recoveries": "unverified" if inc is None else ("yes" if inc else "no"),
                     "loss_subtracted": "gross" if inc else "net",
                     "spread_over_loss": y - loss, "spread_naive": y - net,
                     "loss_over_yield": loss / y if y else np.nan,
                     "payment_rate": _geo(g["payment_rate"].astype(float)),
                     "payment_rate_median": float(g["payment_rate"].median())})
    return pd.DataFrame(rows)


def payment_rate_regression(monthly: pd.DataFrame, pred: pd.DataFrame, maxlags: int = 6) -> pd.DataFrame:
    """Per a1 shape and specification: coefficients on the score-mix prediction and payment rate, Driscoll-Kraay
    standard errors, and the Synchrony-minus-Amex split (`gap_share`). Rows: shape, spec, term, coef, se, p, n,
    n_trusts, and for spec 'month_fe' the gap columns."""
    import statsmodels.api as sm

    m = monthly[["trust", "period_end", "payment_rate"]].copy()
    m["period_end"] = pd.to_datetime(m["period_end"])
    p = pred[["trust", "period_end", "shape_source", "actual", "predicted"]].copy()
    p["period_end"] = pd.to_datetime(p["period_end"])
    df = p.merge(m, on=["trust", "period_end"], how="inner").dropna(subset=["actual", "predicted", "payment_rate"])
    rows = []
    for shape, g in df.groupby("shape_source"):
        g = g.sort_values(["period_end", "trust"]).reset_index(drop=True)
        # Citi reports on the 26th-28th: put every trust on its calendar month for the month effects
        ym = g["period_end"].dt.strftime("%Y-%m")
        month_d = pd.get_dummies(ym, prefix="m", drop_first=True, dtype=float)
        trust_d = pd.get_dummies(g["trust"], prefix="trust", drop_first=True, dtype=float)
        t_idx = ym.rank(method="dense").astype(int).to_numpy() - 1
        base = g[["predicted", "payment_rate"]].astype(float)
        for spec, X in (("month_fe", pd.concat([base, month_d], axis=1)),
                        ("month_and_trust_fe", pd.concat([base, month_d, trust_d], axis=1))):
            X = sm.add_constant(X, has_constant="add")
            r = sm.OLS(g["actual"].astype(float).to_numpy(), X).fit(cov_type="hac-groupsum",
                                                                    cov_kwds={"time": t_idx, "maxlags": maxlags})
            for term in ("predicted", "payment_rate"):
                rows.append({"shape": shape, "spec": spec, "term": term, "coef": float(r.params[term]),
                             "se": float(r.bse[term]), "p": float(r.pvalues[term]), "n": int(r.nobs),
                             "n_trusts": int(g["trust"].nunique())})
            if spec == "month_fe":
                rows.extend(gap_share(g, r.params, shape))
    return pd.DataFrame(rows)


def gap_share(g: pd.DataFrame, params: pd.Series, shape: str, pair: tuple[str, str] = PAIR) -> list[dict]:
    """The mean `pair[0]` minus `pair[1]` net loss gap over the months both report, and the parts the fitted
    prediction slope and payment-rate slope account for (each part's share of the gap)."""
    a = g[g["trust"] == pair[0]].assign(ym=g["period_end"].dt.strftime("%Y-%m")).set_index("ym")
    b = g[g["trust"] == pair[1]].assign(ym=g["period_end"].dt.strftime("%Y-%m")).set_index("ym")
    common = a.index.intersection(b.index)
    if not len(common):
        return []
    d_act = float((a.loc[common, "actual"] - b.loc[common, "actual"]).mean())
    d_pred = float((a.loc[common, "predicted"] - b.loc[common, "predicted"]).mean())
    d_pr = float((a.loc[common, "payment_rate"] - b.loc[common, "payment_rate"]).mean())
    part_pred, part_pr = float(params["predicted"]) * d_pred, float(params["payment_rate"]) * d_pr
    out = []
    for term, part, delta in (("gap_predicted", part_pred, d_pred), ("gap_payment_rate", part_pr, d_pr),
                              ("gap_unexplained", d_act - part_pred - part_pr, np.nan)):
        out.append({"shape": shape, "spec": "month_fe", "term": term, "coef": part, "gap": d_act,
                    "delta_x": delta, "share": part / d_act if d_act else np.nan, "n": int(len(common)),
                    "n_trusts": 2, "pair": f"{pair[0]}-{pair[1]}"})
    return out
