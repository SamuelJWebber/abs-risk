# abs-risk handoff

Rewritten **2026-12-01** for dispatched round-2 order WO-R2-STRUCTURED-CREDIT-2, "does the score rank risk?", on branch
`claude/r2-held-out-ranking`. Read `CLAUDE.md` first, then this. **Rewrite this file at the end of every session,
never append.** Keep it under 150 lines. Evidence words are exact:
- **fixture-proven**: a test on committed fixtures or synthetic data.
- **seen on the data**: recomputed here from the committed tables.
- **seen live**: observed on a real Actions run or the live Pages.
- **unverified**: none of these.

## State

- **main is unchanged at `b5a0bc9`**. Duet's R-001 reads it through Wed Dec 2. Nothing in `data/autos/` or
  `data/deals.csv` changed anywhere. No workflow was dispatched and no EDGAR request was made.
- The branches stack, and each one fast-forwards from the one before:
  1. `claude/work-orders-2026-11-29` (`89c6882`): round 1.
  2. `claude/r2-dollar-loss` (`f0872f8`): R2-1, losses in dollars. Details are in its HANDOFF
     (`git show f0872f8:HANDOFF.md`).
  3. **`claude/r2-held-out-ranking`**: R2-2, this session's five commits from `da380c5`.
- **Merging waits for Sam's yes, on or after Thu Dec 3, in order: round 1, then R2-1, then R2-2.** Each is a
  fast-forward. Pushing this branch alone also lands the two below it.
- The live Pages still equal main.
- R2-3 (servicer behaviour; it needs a runner job) branches from this head.

## Tests (2026-12-01, Linux cloud, BLAS threads 2, `uv run pytest -o addopts=""`)

- Start, on `f0872f8`: **423 passed, 2 skipped**. The skips are test_no_leaks (shallow clone, before
  `git fetch --unshallow`) and test_shape (CFPB workbooks not downloaded). R2-1's handoff reported 424/1 on a full clone.
- Branch head: **433 passed, 1 skipped (test_shape), 0 failed** after the last code change (full clone).
- New: `tests/test_rank_order.py` (8 tests). A planted signal returns C = Phi(b/sqrt 2); censoring does not bias C; a
  noise feature gives C = 0.5; concordance is checked by hand, including the strata; identical lenders give O/E = 1; a
  lender with twice the hazard gives O/E = 2; the hash split is fixed and near 30%; the out-of-time and hash splits
  are checked. `test_run_autos` checks the b8 files (bootstrap patched to 5). `test_pages` checks that the autos
  section's Gini strings come from b8.

## R2-2 design (frozen before scoring in `da380c5`, design/methods.md 9.1)

- Default = `survival.as_defaults`. At risk from pool month 3 for 12 months.
- A discrete-time logit with age and pool-month terms. Covariates enter as linear splines with knots at the training
  quartiles.
- Each model ranks loans by its covariate index only.
- **Gini = 2C - 1**, where C is a concordance within risk sets: defaults against the loans at risk in the same deal and
  calendar month (incident/dynamic AUC). It handles censoring and late entry without weights. KS is also reported.
- Intervals: 200 loan-bootstrap draws within deal, the same draws for every model, conditional on the fit.
- Splits:
  - out-of-time: CarMax 25-1 -> 26-2, Exeter 25-1 -> 25-5, Santander 25-1 -> 26-1;
  - 70/30 by SHA-256("r2-held-out|deal|asset_id") for every lender (primary for the one-deal lenders).
- Transfer: model (d) fitted on six lenders; O/E overall and by the seventh lender's own score decile.
- Changes after the freeze are listed in methods.md 9.3: the paired-gain table, and the wording threshold
  WEAK_GINI = 0.15.

## R2-2 results (seen on the data; all held-out; descriptive and predictive, not causal)

**Score-only Gini** (primary split, 95% interval):

| lender | Gini | interval | note |
|---|---|---|---|
| honda | 0.64 | 0.58-0.71 | |
| carmax, out of time | 0.56 | 0.41-0.70 | 31 test defaults |
| toyota | 0.56 | 0.47-0.62 | |
| capone | 0.21 | 0.08-0.35 | 57 defaults |
| americredit | 0.13 | 0.10-0.16 | |
| santander, out of time | 0.06 | 0.03-0.08 | |
| exeter, out of time | 0.01 | -0.01 to 0.03 | |

- **APR alone** ranks better than the score at the three subprime lenders (santander 0.45, exeter 0.29,
  americredit 0.29), and at carmax and capone too. Score beats APR at honda and toyota.
- Score + structure + APR: santander 0.47, exeter 0.31, honda 0.78, carmax 0.75.
- Paired gains:
  - APR on top of score + structure: clear of zero at santander +0.18, exeter +0.09, americredit +0.05; about zero at
    the prime lenders.
  - Structure on top of the score: clear of zero at all seven.
- **Exeter against the captives** (score only, Exeter minus captive):
  - whole range: -0.63 against honda, -0.55 against toyota;
  - frozen common band 560-679: -0.36 (-0.50 to -0.23) against honda, -0.19 (-0.36 to -0.02) against toyota, on only
    52 and 37 captive test defaults.
  - Range restriction does not explain it all. VantageScore (Exeter) cannot be separated from population.
- **Leave-one-lender-out O/E**: honda 0.36, carmax 0.37, toyota 0.49, americredit 0.86, santander 1.21, capone 1.25,
  exeter 1.29. Rank correlation with b2's terms odds ratio is 0.86.
  - Capone is the outlier: its O/E goes from 0.9 to 3.1 across deciles, on 177 defaults in a 7-month window. That is
    a slope mismatch, not worse borrowers; b2 gives 0.34.
  - The top score decile defaults 4.2x what the pooled model predicts at santander and 2.7x at exeter, so the pooled
    slope is too steep for subprime lenders and too flat for honda.
- **On the page**:
  - Autos section 8 has the Gini table, KS, gains, the Exeter comparison, an O/E forest chart with a table, and an
    O/E-by-decile chart with a table.
  - The sentence under the headline lender ratio reads: "At lenders where the bureau score ranks risk weakly, 'same
    score' compares unlike borrowers" (americredit, exeter, santander).
  - The conclusions page has one paragraph.

## What changed in code

- `estimate/rank_order.py` (new): prepare, hash split, segments, spline design, Newton binomial logit, risk-set
  concordance and KS, bootstrap, splits, model gains, Exeter differences, transfer, and `run_b8`.
  - `run_autos` stage `b8` (`--skip b8`) writes the four `b8_*.csv` files.
  - The committed b8 tables were written by `rank_order.run_b8` alone, which took 15 minutes. Other result files are
    untouched.
- `report/rank_section.py` (new), called from `autos_page.build` (section 8 plus the headline note) and
  `conclusions_page.build`. Only `docs/autos.html` and `docs/conclusions.html` changed.
- `design/methods.md` section 9: 9.1 protocol (frozen), 9.2 results, 9.3 changes.

## Next steps

1. **Sam's yes (Dec 3+)**, fast-forward each step, in order:
   1. `git push origin claude/work-orders-2026-11-29:main`
   2. `git push origin claude/r2-dollar-loss:main`
   3. `git push origin claude/r2-held-out-ranking:main`

   Then hygiene goes green and Pages show CarMax 0.94, section 7 and section 8.
2. R2-3 (servicer behaviour in the roll stage; runner job; folds in the b6 thin-cell fix) branches from this head.
3. Possible R2-2 follow-ups:
   - Refit-inside-bootstrap intervals, which include training noise.
   - A 24-month window once a refresh adds months.
   - A run-off 2017-2019 deal per lender, to test whether early-life ranking predicts lifetime loss. This was
     considered and not ordered, and it needs Sam.

## Unverified or open

- Honda's reported score type is "Credit Bureau", with no model named. The page says unnamed.
- CarMax out-of-time rests on 31 defaults in one pool month, and its 560-679 band row is meaningless (11 defaults,
  printed in the CSV only). Capital One's band has no loans.
- Intervals hold the fitted model fixed, so they understate total uncertainty for the small-event lenders.
- Everything carried over from R2-1 and round 1 still stands:
  - the COMET yield label;
  - cohort stationarity of the recovery development;
  - legacy negative recoveries in `copar-2025-1`;
  - three COMET 2019 check failures;
  - REVIEW round 2 rows R2-10 and R2-13.
- Drive: the claim was filed as `INBOX-Claude-Code-abs-risk-rank-order-claim-2026-12-01.md`, because
  TASK-REGISTRY.md is read-only to this connector. The done row is filed the same way.

## Needs Sam

1. On or after Thu Dec 3, fast-forward main through the three branches in order? Recommended: yes. Ask once:
   "abs-risk: merge the held-out-ranking branch to main (fast-forward, after round 1 and dollar-loss)? (1) yes
   (recommended) (2) no."
2. Still open from round 1: CLAUDE.md line 5 local-path wording, and WO-3 phase B.

## Rules that matter here

- SEC User-Agent is `<name> <contact-email>`, with no URL. EDGAR only from a runner, one EDGAR job at a time, never
  from tests.
- Never dispatch autos-build from a branch (its collect job pushes to main) or with "all".
- Cap BLAS threads on busy machines. After changing card or autos code, rerun the analysis and the reports.
- **This repo is public.** Check diffs and commit emails before pushing.
