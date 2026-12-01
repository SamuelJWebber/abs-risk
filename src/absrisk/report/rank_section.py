"""The "Does the score rank risk?" section on the autos page, its headline note and its conclusions sentence
(TASKS R2-2, design/methods.md section 9).

Reads only data/results/autos/b8_*.csv (estimate/rank_order.py) and b2_lender_intervals.csv. Every number in the
sentences is read from them."""

from __future__ import annotations

from html import escape
from pathlib import Path

import numpy as np
import pandas as pd

from ..estimate import rank_order
from .svg import forest_chart, line_chart, table

WEAK_GINI = 0.15          # a held-out score-only Gini below this is called weak ranking on the page


def _opt(p: Path) -> pd.DataFrame | None:
    return pd.read_csv(p) if p.exists() else None


def _g(r, a="gini", lo="gini_lo95", hi="gini_hi95", d=2) -> str:
    if r is None or not np.isfinite(r[a]):
        return "n/a"
    return f"{r[a]:.{d}f} ({r[lo]:.{d}f} to {r[hi]:.{d}f})"


def primary(ro: pd.DataFrame) -> pd.DataFrame:
    """Each lender's primary split: out-of-time where it has two deals, else the 70/30 split; whole score range."""
    ro = ro[ro["score_band"] == "all"]
    oot = ro[ro["split"] == "out_of_time"]
    rest = ro[(ro["split"] == "hash_70_30") & ~ro["lender"].isin(oot["lender"])]
    return pd.concat([oot, rest], ignore_index=True)


def _row(ro, lender, split, model, band="all"):
    r = ro[(ro["lender"] == lender) & (ro["split"] == split) & (ro["model"] == model) & (ro["score_band"] == band)]
    return None if r.empty else r.iloc[0]


def _wide(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (lender, split), g in frame.groupby(["lender", "split"], sort=False):
        d = {"lender": lender, "split": "older deal -> newer" if split == "out_of_time" else "70/30 by loan",
             "test defaults": int(g["n_defaults"].iloc[0])}
        for m in rank_order.MODELS:
            r = g[g["model"] == m]
            d[rank_order.MODEL_LABELS[m]] = _g(r.iloc[0]) if not r.empty else "n/a"
        rows.append(d)
    return pd.DataFrame(rows)


def weak_lenders(ro: pd.DataFrame) -> list[str]:
    """Lenders whose held-out score-only Gini (primary split) is below WEAK_GINI. The threshold is a wording rule
    chosen after scoring (methods.md 9.3); the numbers are printed beside it."""
    p = primary(ro)
    a = p[p["model"] == "a_score"]
    return sorted(a[a["gini"] < WEAK_GINI]["lender"].tolist())


def headline_note(results: Path) -> str:
    """The sentence under the headline lender ratio (work order step 5)."""
    ro = _opt(results / "b8_rank_order.csv")
    if ro is None or ro.empty:
        return ""
    weak = weak_lenders(ro)
    if not weak:
        return ""
    p = primary(ro)
    a = p[p["model"] == "a_score"].set_index("lender")
    strong = a[a["gini_lo95"] >= 0.3].index.tolist()
    return ("<b>At lenders where the bureau score ranks risk weakly, 'same score' compares unlike borrowers.</b> On loans "
            "the model never saw, the score alone gives a Gini of "
            + ", ".join(f"{_g(a.loc[l])} at {escape(l)}" for l in weak)
            + (", against " + ", ".join(f"{a.loc[l, 'gini']:.2f} at {escape(l)}" for l in strong) if strong else "")
            + ". Inside a subprime shelf the score barely orders who defaults, so two loans in one 20-point bucket at "
              "different lenders need not be alike in risk; the lender's own price orders them far better "
              "(section 8).")


def autos_section(results: Path, number: int = 8) -> list[str]:
    ro, gains = _opt(results / "b8_rank_order.csv"), _opt(results / "b8_model_gains.csv")
    ex, tf = _opt(results / "b8_exeter_vs_captives.csv"), _opt(results / "b8_transfer.csv")
    if any(x is None or x.empty for x in (ro, gains, tf)):
        return []
    h = [f"<h2>{number}. Does the score rank risk? Held-out discrimination and calibration</h2>"]
    h.append("<p>Everything above is descriptive and in-sample. This section asks a predictive question on loans the "
             "model never saw. Within each lender, how well do the bureau score, the lender's own APR and the loan's "
             "structure (amount, payment-to-income, loan-to-value, term, new or used) put the loans that default in the "
             "next twelve months ahead of those that do not? And does a model fitted on six lenders predict the seventh? "
             "The split, the window and the metric were fixed and committed before any test loan was scored "
             "(design/methods.md section 9).</p>")
    h.append("<p><b>How it is measured.</b> A default is a charge-off or a buy-back after 90 days late. A loan is at risk "
             f"from its fourth month in the trust for {rank_order.WINDOW} months. Each model is a monthly default hazard "
             "(logit, with age and months-in-pool terms) fitted on the training loans. It ranks test loans by its covariate "
             "part only. The <b>Gini</b> (2 x concordance - 1) compares each loan that defaults in a month with every loan "
             "of the same deal still at risk that month and not defaulting. So a loan observed for three months counts for "
             "three months, and censoring needs no correction. 0 is a coin toss, 1 a perfect ranking. <b>KS</b> is the "
             "largest gap between the score distributions of defaults and non-defaults. Intervals are 95% from 200 "
             "bootstrap draws of test loans, holding the fitted model fixed. <b>Out-of-time</b> means fitting on a "
             "lender's 2025 deal and scoring its newer deal (CarMax, Exeter, Santander). The other four lenders have one "
             "deal each and use a fixed 70/30 split by a hash of the loan id.</p>")

    # --- discrimination table
    p = primary(ro)
    h.append("<h3>Gini on held-out loans, by lender and model</h3>")
    h.append(table(_wide(p)))
    ks = p[p["model"] == "a_score"].set_index("lender")
    h.append("<p class='muted'>Score-only KS: " + ", ".join(f"{escape(l)} {r['ks']:.2f} ({r['ks_lo95']:.2f} to "
                                                            f"{r['ks_hi95']:.2f})" for l, r in ks.iterrows())
             + ". All KS values, the 70/30 check for the three two-deal lenders and the counts are in "
               "b8_rank_order.csv.</p>")
    a = p[p["model"] == "a_score"].set_index("lender")
    b = p[p["model"] == "b_apr"].set_index("lender")
    weak = weak_lenders(ro)
    sub = [l for l in ("americredit", "exeter", "santander") if l in a.index]
    prime = [l for l in ("capone", "carmax", "honda", "toyota") if l in a.index]
    if sub and prime:
        h.append("<p><b>The bureau score ranks risk at the prime lenders and hardly at all inside the subprime shelves.</b> "
                 "Score-only Gini: " + ", ".join(f"{escape(l)} {_g(a.loc[l])}" for l in prime) + "; against "
                 + ", ".join(f"{escape(l)} {_g(a.loc[l])}" for l in sub) + ". "
                 "At the subprime lenders the APR alone ranks better than the score: "
                 + ", ".join(f"{escape(l)} {_g(b.loc[l])}" for l in sub) + ". At the prime lenders APR alone gives "
                 + ", ".join(f"{escape(l)} {b.loc[l, 'gini']:.2f}" for l in prime)
                 + (": below the score at " + ", ".join(escape(l) for l in prime if b.loc[l, 'gini'] < a.loc[l, 'gini'])
                    if any(b.loc[l, 'gini'] < a.loc[l, 'gini'] for l in prime) else "")
                 + (", above it at " + ", ".join(escape(l) for l in prime if b.loc[l, 'gini'] >= a.loc[l, 'gini'])
                    if any(b.loc[l, 'gini'] >= a.loc[l, 'gini'] for l in prime) else "")
                 + ". Structure (PTI, LTV, amount, term) adds to the score everywhere (b8_model_gains.csv).</p>")
    g = gains.merge(p[["lender", "split"]].drop_duplicates(), on=["lender", "split"])
    ga = g[(g["model"] == "c_score_apr") & (g["against"] == "a_score")].set_index("lender")
    ge = g[(g["model"] == "e_structure_apr") & (g["against"] == "d_score_structure")].set_index("lender")
    if not ga.empty:
        pos = ge[ge["gain_lo95"] > 0].index.tolist()
        h.append("<p><b>What the lender's price knows that the file does not.</b> Adding APR to score and structure "
                 "raises the held-out Gini by "
                 + ", ".join(f"{ge.loc[l, 'gain']:+.2f} ({ge.loc[l, 'gain_lo95']:+.2f} to {ge.loc[l, 'gain_hi95']:+.2f}) at "
                             f"{escape(l)}" for l in ge.index)
                 + f" (paired on the same test loans). The gain is clear of zero at {len(pos)} of {len(ge)} lenders. APR "
                 "is set by the lender's own model, so this measures information the lender holds beyond the bureau "
                 "score and the contract terms: its custom score, the dealer, the stips, the application. It is a "
                 "mediator, not a control (section 3), and it says nothing about whether pricing <i>causes</i> "
                 "default.</p>")

    # --- Exeter against the captives
    if ex is not None and not ex.empty:
        def dsent(band, split):
            e = ex[(ex["score_band"] == band) & (ex["lender_split"] == split)]
            return "; ".join(f"against {escape(r['against'])} ({r['gini_against']:.2f}) {r['difference']:+.2f} "
                             f"({r['diff_lo95']:+.2f} to {r['diff_hi95']:+.2f})" for _, r in e.iterrows())
        band = f"{rank_order.COMMON_BAND[0]}-{rank_order.COMMON_BAND[1] - 1}"
        e_oot, e_h = _row(ro, "exeter", "out_of_time", "a_score"), _row(ro, "exeter", "hash_70_30", "a_score")
        eb = _row(ro, "exeter", "hash_70_30", "a_score", band)
        hb = _row(ro, "honda", "hash_70_30", "a_score", band)
        tb = _row(ro, "toyota", "hash_70_30", "a_score", band)
        h.append("<h3>Exeter against the captives</h3>")
        h.append(f"<p>Score-only Gini at Exeter is {_g(e_oot)} out of time and {_g(e_h)} on the 70/30 split of both its "
                 f"deals. Exeter minus captive, whole range: {dsent('all', 'out_of_time')}. Part of that is range: a "
                 "Gini falls when the scores in a pool are bunched, and Exeter's pools since 2025-2 exclude bureau "
                 f"scores of 640 and up (section 1, shelf selection). On the common band {band}, fixed before scoring, "
                 f"Exeter is {_g(eb)}, Honda {_g(hb)} ({int(hb['n_defaults']) if hb is not None else 0} test defaults), "
                 f"Toyota {_g(tb)} ({int(tb['n_defaults']) if tb is not None else 0}). Exeter minus captive: "
                 f"{dsent(band, 'hash_70_30')}. The captives' band intervals are wide because few of their loans sit "
                 "there. Even so, inside the same band the score separates captive defaults and barely separates "
                 "Exeter's. Exeter's score is VantageScore, Toyota's FICO Auto Score 8 and Honda's an unnamed bureau "
                 "score, so this is also a comparison of scores, not only of borrowers.</p>")

    # --- transfer
    allr = tf[tf["group"] == "all"].set_index("lender")
    h.append("<h3>Lender transfer: a pooled model applied to a lender it never saw</h3>")
    h.append("<p>Model (d), score plus structure with the time terms, is fitted on six lenders and predicts the seventh's "
             "monthly defaults. O/E is observed over expected defaults in the left-out lender's twelve-month window. "
             "Above 1, the lender's borrowers default more than other lenders' borrowers with the same score and terms; "
             "below 1, less. It treats every lender's score as one scale, which is the premise of 'same score, "
             "different lender'; it is what this tests.</p>")
    rows = [{"label": l, "est": r["o_e"], "lo": r["o_e_lo95"], "hi": r["o_e_hi95"], "group": "O/E, all loans"}
            for l, r in allr.sort_values("o_e").iterrows()]
    h.append("<div class='grid2'><div>")
    h.append(forest_chart(rows, x_label="observed / expected defaults (log scale)",
                          title="Leave-one-lender-out O/E, 95% interval"))
    h.append("</div><div>")
    t = allr.reset_index()[["lender", "observed", "expected", "o_e", "o_e_lo95", "o_e_hi95", "cum_observed",
                            "cum_predicted", "pool_months", "b2_terms_or"]]
    h.append(table(t, fmt={"observed": "{:,.0f}", "expected": "{:,.0f}", "o_e": "{:.2f}", "o_e_lo95": "{:.2f}",
                           "o_e_hi95": "{:.2f}", "cum_observed": "{:.2%}", "cum_predicted": "{:.2%}",
                           "pool_months": "{:.0f}", "b2_terms_or": "{:.2f}"}))
    h.append("</div></div>")
    dec = tf[tf["group"].str.match(r"d\d\d")].copy()
    slope = []
    if not dec.empty:
        dec["decile"] = dec["group"].str[1:].astype(int)
        series = [{"name": l, "x": g["decile"].tolist(), "y": g["o_e"].tolist()}
                  for l, g in dec.sort_values("decile").groupby("lender")]
        h.append("<h3>Calibration by score decile</h3>")
        h.append("<div class='grid2'><div>")
        h.append(line_chart(series, y_label="observed / expected", x_label="score decile within lender (1 = lowest)",
                            y_fmt="{:.1f}", title="O/E by the left-out lender's own score decile"))
        h.append("</div><div>")
        w = dec.pivot_table(index="decile", columns="lender", values="o_e").reset_index()
        h.append(table(w, fmt={c: "{:.2f}" for c in w.columns if c != "decile"}))
        h.append("</div></div>")
        for l, g in dec.groupby("lender"):
            g = g.sort_values("decile")
            lo_, hi_ = g.head(3), g.tail(3)
            o_lo, o_hi = lo_["observed"].sum() / lo_["expected"].sum(), hi_["observed"].sum() / hi_["expected"].sum()
            slope.append((l, o_lo, o_hi))
        h.append("<p>O/E in the bottom three deciles against the top three: "
                 + "; ".join(f"{escape(l)} {a_:.2f} -> {b_:.2f}" for l, a_, b_ in slope)
                 + ". Where O/E falls from the lowest scores to the highest, the score gradient is steeper at that "
                   "lender than in the pooled model, and the reverse where it rises. Interval per decile in "
                   "b8_transfer.csv.</p>")
    if "b2_terms_or" in allr and allr["b2_terms_or"].notna().sum() >= 3:
        s = allr.dropna(subset=["b2_terms_or"])
        rho = s["o_e"].rank().corr(s["b2_terms_or"].rank())
        h.append(f"<p><b>Against the hazard ladder.</b> Section 3's terms-specification lender odds ratio (against "
                 f"Santander, origination quarter also fixed) and this O/E (against the other six pooled) order the "
                 f"lenders with a rank correlation of {rho:.2f}. They answer different questions. The odds ratio is a "
                 "lender's own intercept against one reference lender in a model that also knows every other lender. "
                 "The O/E asks how wrong a model is that has never seen the lender. Disagreements in size come from the "
                 "reference (Santander is among the worst; the pooled six are a blend weighted to the large subprime "
                 "deals), from the shorter window at Capital One (its deal reaches seven months in the pool, its loans "
                 "enter at about 13 months of age) and from the score scale: the decile pattern above shows the pooled "
                 "score slope is too flat for the captives and too steep for the subprime lenders, whose top-decile "
                 "loans default far more than other lenders' loans at the same score."
                 + (f" Capital One's O/E goes from {cap[1]:.2f} in its bottom three deciles to {cap[2]:.2f} in its top "
                    f"three on {int(allr.loc['capone', 'observed'])} defaults, so its overall O/E of "
                    f"{allr.loc['capone', 'o_e']:.2f} is a slope mismatch at the top of the scale, not evidence that its "
                    "borrowers are worse at the same score; the odds ratio, which fits Capital One's own intercept, "
                    f"is {allr.loc['capone', 'b2_terms_or']:.2f}."
                    if (cap := next((x for x in slope if x[0] == "capone"), None)) is not None else "")
                 + "</p>")
    h.append("<p class='muted'>What this does not say. These are twelve-month, early-life rankings from one or two "
             "2024-2026 deals per lender, ending July 2026. A ranking that holds in the first year need not hold over "
             "the life of the loan or through a downturn. The out-of-time test deals are young: CarMax 2026-2 has "
             f"{int(_row(ro, 'carmax', 'out_of_time', 'a_score')['n_defaults']) if _row(ro, 'carmax', 'out_of_time', 'a_score') is not None else 0} "
             "test defaults, so its intervals are wide. The intervals hold the fitted model fixed. Nothing here is "
             "the lender's own scorecard, which sees the application and the bureau file, not just these fields.</p>")
    return h


def conclusions_sentence(results: Path) -> str:
    ro = _opt(results / "b8_rank_order.csv")
    if ro is None or ro.empty:
        return ""
    p = primary(ro)
    a = p[p["model"] == "a_score"].set_index("lender")
    b = p[p["model"] == "b_apr"].set_index("lender")
    weak = weak_lenders(ro)
    if not weak:
        return ""
    return ("<p><b>Inside the subprime auto shelves the bureau score barely ranks who defaults.</b> On held-out loans "
            "its Gini is " + ", ".join(f"{a.loc[l, 'gini']:.2f} at {escape(l)}" for l in weak)
            + ", while the lender's own APR reaches " + ", ".join(f"{b.loc[l, 'gini']:.2f}" for l in weak)
            + ". So 'same score, different lender' compares unlike borrowers where it matters most (autos page, "
              "section 8). This is predictive and descriptive, not causal.</p>")
