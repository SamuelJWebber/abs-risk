"""The "Losses in dollars" sections on the autos, cards and conclusions pages (TASKS R2-1).

Reads only result tables: data/results/autos/b7_*.csv (estimate/severity.py) and
data/results/cards/a3_yield_and_payment.csv, a3_payment_regression.csv (estimate/cards_price.py). Every number on the
page is read from them, so a rebuild with new data rewrites the sentences."""

from __future__ import annotations

from html import escape
from pathlib import Path

import numpy as np
import pandas as pd

from ..estimate import severity
from .svg import line_chart, table


def _opt(p: Path) -> pd.DataFrame | None:
    return pd.read_csv(p, dtype={"score_b": str}) if p.exists() else None


def _pct(x, d: int = 0) -> str:
    return "n/a" if x is None or not np.isfinite(x) else f"{x:.{d}%}"


def _ivp(r, a: str, lo: str, hi: str, d: int = 0) -> str:
    return f"{_pct(r[a], d)} ({_pct(r[lo], d)} to {_pct(r[hi], d)})"


def autos_section(results: Path, number: int = 7) -> list[str]:
    rec, curves = _opt(results / "b7_recovery.csv"), _opt(results / "b7_recovery_curves.csv")
    ho, drv = _opt(results / "b7_recovery_holdout.csv"), _opt(results / "b7_severity_drivers.csv")
    cells, gap = _opt(results / "b7_dollar_loss.csv"), _opt(results / "b7_dollar_gap.csv")
    spread, dropped = _opt(results / "b7_spread_over_loss.csv"), _opt(results / "b7_severity_dropped.csv")
    if any(x is None for x in (rec, curves, ho, drv, cells, gap, spread)):
        return []
    h = [f"<h2>{number}. Losses in dollars</h2>"]
    n_drop = int(dropped[["dropped_zero", "dropped_negative", "dropped_missing"]].sum().sum()) if dropped is not None else 0
    h.append("<p>Every rate above counts loans. A lender or an investor loses dollars: expected loss is the chance of "
             "default, times the balance outstanding when it happens (exposure at default), times the share of that "
             "balance not recovered (loss given default). This section measures the last two from the charged-off "
             "principal and the recoveries each trust reports per loan, and puts the result against the loan's APR. "
             f"The severity sample is every loan the trust charged off with a positive charged-off amount "
             f"({int(rec['n_chargeoff'].sum()):,} loans; {n_drop} with a zero, negative or missing amount are dropped). "
             "A buy-back of a loan 90 days late counts as a default in the incidence but carries no recorded loss, so it "
             "takes its cell's loss per default.</p>")

    # --- recovery development
    h.append("<h3>Recoveries take time: the development curve</h3>")
    h.append("<p>A charge-off keeps recovering for months as the car is sold and the deficiency collected, so recovery to "
             "date understates what a young charge-off will recover. Every deal here ends in July 2026 and the files hold "
             "only cumulative recoveries, so the development is <b>cross-sectional</b>: loans charged off <i>m</i> months "
             "before their last month in the file show what a younger charge-off will have recovered <i>m</i> months on. A "
             "saturating curve is fitted to each lender's dollar-weighted recovery by <i>m</i> (cells of at least "
             f"{severity.MIN_CELL} charge-offs), and the <b>ultimate</b> recovery is the fitted curve at "
             f"{severity.MAX_M} months; recoveries after two years are not counted. The assumption is that every cohort "
             "of charge-offs recovers along the same curve.</p>")
    series = []
    for lender, g in curves[curves["used"].astype(bool)].groupby("lender"):
        g = g.sort_values("m")
        series.append({"name": lender, "x": g["m"].tolist(), "y": g["rate"].tolist()})
    h.append("<div class='grid2'><div>")
    h.append(line_chart(series, y_label="recovered / charged off", x_label="months since charge-off",
                        title="Recovery to date by months since charge-off (observed cells)"))
    h.append("</div><div>")
    r = rec.sort_values("ultimate", ascending=False)
    h.append(table(r, cols=["lender", "n_chargeoff", "recovered_to_date", "ultimate", "ultimate_lo95", "ultimate_hi95",
                            "max_m_used"],
                   fmt={"n_chargeoff": "{:,.0f}", "recovered_to_date": "{:.0%}", "ultimate": "{:.0%}",
                        "ultimate_lo95": "{:.0%}", "ultimate_hi95": "{:.0%}", "max_m_used": "{:.0f}"}))
    h.append("</div></div>")
    thin = r[r["max_m_used"] < 12]["lender"].tolist()
    if thin:
        h.append(f"<p class='muted'>{escape(', '.join(thin))}: no month cell past {int(r[r['lender'].isin(thin)]['max_m_used'].max())} "
                 "months holds enough charge-offs, so the ultimate is an extrapolation and its interval is wide.</p>")

    # --- held-out check
    if not ho.empty and "observed" in ho:
        better = ho[ho["developed_better"].astype(bool)]
        worse = ho[~ho["developed_better"].astype(bool)]
        h.append("<h3>Held-out check</h3>")
        h.append(f"<p>Fitted only on charge-offs at most {severity.HOLDOUT_FIT_M} months old, does the curve predict what "
                 f"charge-offs {severity.HOLDOUT_TEST_M} or more months old have recovered? On the "
                 f"{len(ho)} deals with at least {severity.HOLDOUT_MIN} such charge-offs, the developed estimate is closer "
                 f"than the naive one (recovery to date of the young charge-offs) for "
                 f"{escape(', '.join(better['deal']) or 'none')}"
                 + (f", and further off for {escape(', '.join(worse['deal']))}" if not worse.empty else "") + ".</p>")
        h.append(table(ho, cols=["deal", "n_train", "n_test", "observed", "developed", "naive", "err_developed", "err_naive"],
                       fmt={"n_train": "{:,.0f}", "n_test": "{:,.0f}", "observed": "{:.1%}", "developed": "{:.1%}",
                            "naive": "{:.1%}", "err_developed": "{:+.1%}", "err_naive": "{:+.1%}"}))
        notes = []
        for _, x in ho.iterrows():
            if x["lender"] == "americredit" and not bool(x["developed_better"]):
                notes.append("AmeriCredit drops most charge-offs from its file within a few months, so its old "
                             "charge-offs still in the file are a selected group that recovered less; on that deal both "
                             "estimates miss and the developed one by more. Read its curve as weakly identified")
            if x["err_developed"] < -0.05:
                notes.append(f"at {x['deal']} the young cells have not yet shown the late recoveries, so even the developed "
                             f"estimate is {abs(x['err_developed']):.0%} low: the full-data ultimate, which uses the old "
                             "cells, is the one carried forward")
        if notes:
            h.append("<p class='muted'>" + escape(". ".join(n[0].upper() + n[1:] for n in notes)) + ".</p>")

    # --- severity drivers
    lo = drv[drv["spec"] == "lender only"].set_index("lender")
    adj = drv[drv["spec"] == "at constant structure"].set_index("lender")
    if not lo.empty and not adj.empty:
        base = str(adj["base"].iloc[0])
        w = pd.DataFrame({"lender": adj.index, "severity_matured": lo["severity_matured"].reindex(adj.index).to_numpy(),
                          "n_matured": lo["n_matured"].reindex(adj.index).to_numpy(),
                          "ltv_median": adj["ltv_median"].to_numpy(), "used_share": adj["used_share"].to_numpy(),
                          "vs_base_raw": lo["coef"].reindex(adj.index).to_numpy(), "vs_base_held": adj["coef"].to_numpy(),
                          "lo95": adj["lo95"].to_numpy(), "hi95": adj["hi95"].to_numpy()})
        h.append("<h3>What drives severity</h3>")
        caps = [c for c in ("honda", "toyota") if c in adj.index]
        cap_txt = "; ".join(f"{c} {lo.loc[c, 'coef'] * 100:+.0f} points raw, {adj.loc[c, 'coef'] * 100:+.0f} "
                            f"({adj.loc[c, 'lo95'] * 100:+.0f} to {adj.loc[c, 'hi95'] * 100:+.0f}) held fixed" for c in caps)
        h.append(f"<p>Gross severity (one minus recovered over charged off) of charge-offs at least {severity.MATURE_M} "
                 "months old, regressed on lender alone and then with the loan-to-value bucket, new or used, the loan's age "
                 "at charge-off, its original term and months since charge-off held fixed (weighted by charged-off "
                 f"dollars; HC1 intervals; against {escape(base)}). The captives lose less per default: {escape(cap_txt)}. "
                 "Their pools are mostly new cars, but the advantage does not shrink when new or used, loan-to-value and age "
                 "are held fixed, so it is not those recorded features of the collateral. What remains (brand resale "
                 "values, remarketing, or something the filing does not record) this design cannot separate. "
                 "Descriptive.</p>")
        excl = str(drv["excluded_lenders"].dropna().iloc[0]) if "excluded_lenders" in drv and drv["excluded_lenders"].notna().any() else ""
        h.append(table(w, fmt={"severity_matured": "{:.0%}", "n_matured": "{:,.0f}", "ltv_median": "{:.2f}",
                               "used_share": "{:.0%}", "vs_base_raw": "{:+.3f}", "vs_base_held": "{:+.3f}",
                               "lo95": "{:+.3f}", "hi95": "{:+.3f}"}))
        if excl:
            h.append(f"<p class='muted'>Not in the regression (fewer than {severity.MIN_MATURED} matured charge-offs): "
                     f"{escape(excl)}.</p>")

    # --- dollar expected loss and the lender gap
    c_med = gap[(gap["basis"] == "count") & (gap["stat"] == "median")].iloc[0]
    c_same = gap[(gap["basis"] == "count") & (gap["stat"] == "median_same_buckets")]
    d_med = gap[(gap["basis"] == "dollar") & (gap["stat"] == "median")].iloc[0]
    d_b = gap[(gap["basis"] == "dollar") & (gap["stat"] == "bucket")]
    h.append("<h3>The same-score lender gap in dollars</h3>")
    h.append("<p>Net loss per originated dollar at 12 months of loan age = the default incidence weighted by original "
             "amount (the same Aalen-Johansen estimator, risk-set floor counted in loans) &times; the exposure ratio "
             "(charged-off principal over the original amount of the cell's charge-offs) &times; the lender's loss given "
             "default (one minus its ultimate recovery). The cells and the rules for which may be compared and which may "
             "divide are the count gap's. Cells first observed past six months of age are blanked, as above, so the "
             "captives drop out of the dollar comparison at 12 months.</p>")
    if not c_same.empty and np.isfinite(d_med["ratio"]):
        cs = c_same.iloc[0]
        bks = ", ".join(str(int(x)) for x in d_b.dropna(subset=["ratio"])["lo"])
        pair = d_b.dropna(subset=["ratio"])
        pair_txt = ", ".join(sorted({f"{a} over {b}" for a, b in zip(pair["worst"], pair["best"])}))
        sm = cells[(cells["score_b"] != "all")]
        lgd = cells[cells["score_b"] == "all"].set_index("lender")["lgd"]
        cl = cells[cells["score_b"] != "all"].set_index(["lender", "score_b"])
        mix = {l: float(np.nanmedian([cl.loc[(l, str(int(b))), "cif_dollar"] / cl.loc[(l, str(int(b))), "cif_count"]
                                      for b in pair["lo"] if (l, str(int(b))) in cl.index]))
               for l in ("carmax", "santander") if l in set(cells["lender"])}
        h.append(f"<p><b>Counted in loans</b>, the median same-bucket ratio is {c_med['ratio']:.1f} times over "
                 f"{int(c_med['n_lenders'])} buckets (interval in the headline above). The dollar basis can be compared in "
                 f"{len(pair)} of them ({escape(bks)}), each {escape(pair_txt)}. On those buckets the count ratio is "
                 f"{cs['ratio']:.1f} and the <b>dollar ratio {d_med['ratio']:.1f} times (95% interval {d_med['lo95']:.1f} to "
                 f"{d_med['hi95']:.1f})</b>. The point estimate is lower, and the dollar basis does not widen the gap. Two "
                 f"things pull it in: CarMax's loss given default ({_pct(lgd.get('carmax'))}) is above Santander's "
                 f"({_pct(lgd.get('santander'))}), so the lender that defaults least also recovers least per default; and "
                 "the loans that default at CarMax are larger than its average loan (dollar incidence "
                 f"{mix.get('carmax', np.nan):.2f} times count incidence, against {mix.get('santander', np.nan):.2f} at "
                 "Santander). The interval is wide "
                 "because CarMax has "
                 f"{int(rec.set_index('lender').loc['carmax', 'n_chargeoff']) if 'carmax' in set(rec['lender']) else 0} "
                 "charge-offs to fit a recovery curve on.</p>")
    show = cells[(cells["usable"].astype(bool)) & cells["dollar_el"].notna() & (cells["score_b"] != "all")].copy()
    show = show[show["score_b"].astype(int).between(620, 740)]
    show["score_b"] = show["score_b"].astype(int)
    h.append(table(show.sort_values(["score_b", "lender"]),
                   cols=["score_b", "lender", "n_loans", "defaults", "cif_count", "cif_dollar", "ead_ratio", "lgd",
                         "dollar_el", "dollar_el_lo95", "dollar_el_hi95"],
                   fmt={"n_loans": "{:,.0f}", "defaults": "{:,.0f}", "cif_count": "{:.2%}", "cif_dollar": "{:.2%}",
                        "ead_ratio": "{:.2f}", "lgd": "{:.0%}", "dollar_el": "{:.2%}", "dollar_el_lo95": "{:.2%}",
                        "dollar_el_hi95": "{:.2%}"}, max_rows=80))

    # --- spread over loss
    sp_all = spread[(spread["score_b"] == "all")].dropna(subset=["spread_over_loss"]).sort_values("spread_over_loss")
    h.append("<h3>Spread over loss</h3>")
    h.append("<p>Spread over loss = median APR of the cell's loans &minus; annualised net loss, where annualised = the "
             "12-month net loss per originated dollar &times; 12 / the months of age (1 to 12) at which the cell had "
             f"at least {severity.survival.MIN_RISK_SET} loans at risk. <b>It is not a profit.</b> There is no funding "
             "cost, servicing cost, dealer participation, prepayment or fee income in it. Its loss is a loan's first "
             "year, which for auto loans is below the lifetime annual average, and it is per originated dollar while the "
             "APR is earned on an amortising balance; both make the spread look wider than it is.</p>")
    if not sp_all.empty:
        txt = ", ".join(f"{r.lender} {r.spread_over_loss:.1%} (APR {r.apr_median:.1%}, loss {r.loss_annualised:.1%})"
                        for r in sp_all.sort_values("spread_over_loss", ascending=False).itertuples())
        h.append(f"<p>Pooled over every score, per lender: {escape(txt)}. Lenders whose loans enter their trusts too old "
                 "for a 12-month figure are not listed. The subprime lenders price far above their first-year loss; "
                 "whether that covers lifetime loss and a funding cost is outside what these tables measure.</p>")
    sb = spread[(spread["score_b"] != "all") & spread["usable"].astype(bool) & spread["spread_over_loss"].notna()].copy()
    sb["score_b"] = sb["score_b"].astype(int)
    sb = sb[sb["score_b"].between(620, 720)]
    if not sb.empty:
        p = sb.pivot_table(index="score_b", columns="lender", values="spread_over_loss").reset_index()
        h.append("<p>By score bucket where the lenders overlap (spread over loss; per-cell intervals in "
                 "b7_spread_over_loss.csv):</p>")
        h.append(table(p, fmt={c: "{:.1%}" for c in p.columns if c != "score_b"}))
    h.append("<p class='muted'>Tables: b7_recovery.csv, b7_recovery_curves.csv, b7_recovery_holdout.csv, "
             "b7_severity_drivers.csv, b7_dollar_loss.csv, b7_dollar_gap.csv, b7_spread_over_loss.csv; method in "
             "design/methods.md section 8.</p>")
    return h


def cards_section(results: Path, number: int = 7) -> list[str]:
    y, reg = _opt(results / "a3_yield_and_payment.csv"), _opt(results / "a3_payment_regression.csv")
    if y is None or "spread_over_loss" not in y:
        return []
    h = [f"<h2>{number}. Loss against price, and payment rate</h2>"]
    span = f"{y['first'].min()[:7]} to {y['last'].max()[:7]}"
    h.append("<p>A trust's yield is built to absorb its loss, so ranking on loss alone leaves out the other half of the "
             f"trade-off. Per trust, {escape(span)}: annualised yield, charge-off and yield minus loss, each a geometric "
             "mean of monthly rates (each converted back by the trust's own annualisation), and the monthly payment rate, "
             "the share of balances paid each month, which separates transactors from revolvers. Synchrony, Bank of "
             "America and American Express count recoveries inside their yield, so their loss here is the gross rate "
             "(recoveries counted once); Chase and Citi subtract a net loss from a yield without recoveries; COMET's "
             "label does not say and it is shown on the net rate. Yield minus loss is not a margin: no funding cost, "
             "servicing fee or interchange split is in it.</p>")
    t = y.sort_values("spread_over_loss", ascending=False)
    h.append(table(t, cols=["trust", "months", "yield", "net_co", "gross_co", "loss_subtracted", "spread_over_loss",
                            "loss_over_yield", "payment_rate"],
                   fmt={"months": "{:.0f}", "yield": "{:.1%}", "net_co": "{:.2%}", "gross_co": "{:.2%}",
                        "spread_over_loss": "{:.1%}", "loss_over_yield": "{:.0%}", "payment_rate": "{:.0%}"}))
    if reg is not None and not reg.empty:
        g = reg[(reg["spec"] == "month_fe") & (reg["term"] == "gap_payment_rate")]
        gp = reg[(reg["spec"] == "month_fe") & (reg["term"] == "gap_predicted")]
        fe = reg[(reg["spec"] == "month_and_trust_fe") & (reg["term"] == "payment_rate")]
        if not g.empty:
            a, s = y.set_index("trust").loc["amex"], y.set_index("trust").loc["synchrony"]
            h.append(f"<p><b>How much of the Amex-against-Synchrony gap is payment rate?</b> Over trust-months, the net "
                     "charge-off rate regressed on the score-mix prediction (section 3, under each of the four loss curves) "
                     "and the payment rate, with month effects: the payment-rate slope accounts for "
                     f"<b>{g['share'].min():.0%} to {g['share'].max():.0%}</b> of the "
                     f"{g['gap'].iloc[0] * 100:.1f}-point mean gap in net loss (Amex pays down {a['payment_rate']:.0%} of "
                     f"balances a month, Synchrony {s['payment_rate']:.0%}), and the score-mix prediction "
                     f"{gp['share'].min():.0%} to {gp['share'].max():.0%}. With six trusts the payment-rate slope rests "
                     "on six trust averages, so this is an accounting of the gap, not an estimate with a usable interval. "
                     "Within a trust, months of higher payment rate do not come with lower loss (slope "
                     f"{fe['coef'].min():+.3f} to {fe['coef'].max():+.3f}, none distinguishable from zero), so the "
                     "cross-trust association is a difference between portfolios, not a lever. Descriptive.</p>")
        rk = int(y["spread_over_loss"].rank(ascending=False)[y["trust"] == "synchrony"].iloc[0])
        below = ", ".join(t.sort_values("spread_over_loss", ascending=False)["trust"].iloc[rk:])
        h.append(f"<p><b>Against price.</b> Synchrony loses {s['net_co'] / a['net_co']:.1f} times Amex's net rate, but "
                 f"its yield is no higher ({s['yield']:.1%} against {a['yield']:.1%}), so the higher loss comes out of its "
                 f"spread: {s['spread_over_loss']:.1%} over loss against Amex's {a['spread_over_loss']:.1%}. It still ranks "
                 f"{rk} of {len(y)} on spread over loss, above {escape(below)}, whose yields are lower. A ranking on loss "
                 "and a ranking on yield minus loss are different orders.</p>")
    h.append("<p class='muted'>Tables: a3_yield_and_payment.csv, a3_payment_regression.csv; method in design/methods.md "
             "section 8.</p>")
    return h


def conclusions_sentence(autos: Path, cards: Path) -> str:
    gap = _opt(autos / "b7_dollar_gap.csv")
    y = _opt(cards / "a3_yield_and_payment.csv")
    reg = _opt(cards / "a3_payment_regression.csv")
    parts = []
    if gap is not None and not gap.empty:
        d = gap[(gap["basis"] == "dollar") & (gap["stat"] == "median")]
        c = gap[(gap["basis"] == "count") & (gap["stat"] == "median_same_buckets")]
        if not d.empty and not c.empty and np.isfinite(d["ratio"].iloc[0]):
            d, c = d.iloc[0], c.iloc[0]
            parts.append(f"Counted in dollars net of recoveries, the same-score auto gap is {d['ratio']:.0f} times "
                         f"(95% interval {d['lo95']:.0f} to {d['hi95']:.0f}) against {c['ratio']:.0f} counted in loans on "
                         "the same buckets: not wider, because the lowest-loss lender there (CarMax) also recovers "
                         "least per default")
    if y is not None and reg is not None and not reg.empty:
        g = reg[(reg["spec"] == "month_fe") & (reg["term"] == "gap_payment_rate")]
        if not g.empty:
            parts.append(f"on cards, payment rate (transactors against revolvers) accounts for {g['share'].min():.0%} to "
                         f"{g['share'].max():.0%} of the Synchrony-over-Amex loss gap across six trusts, and because Synchrony's "
                         "yield is no higher than Amex's its higher loss comes out of its spread over loss")
    if not parts:
        return ""
    return ("<p><b>In dollars and against price.</b> " + escape("; ".join(parts)) + ". Both are descriptive, and the "
            "dollar figures rest on a cross-sectional recovery development (autos page, section 7).</p>")
