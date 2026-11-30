# abs-risk handoff

Rewritten **2026-11-30** (dispatched round-2 order WO-R2-STRUCTURED-CREDIT-1, "losses in dollars, against price";
branch `claude/r2-dollar-loss`). Read `CLAUDE.md` first, then this. **Rewrite this file at the end of every session,
never append.** Under 150 lines. Evidence words are exact: **fixture-proven** = a test on committed fixtures or
synthetic data; **seen on the data** = recomputed here from the committed tables; **seen live** = observed on a real
Actions run or the live Pages; **unverified** = none of these.

## State

- **main is unchanged at `b5a0bc9`** (Duet's R-001 reads it through Wed Dec 2). Nothing in `data/autos/` or
  `data/deals.csv` changed anywhere; no workflow was dispatched; no EDGAR request was made.
- **Branch `claude/work-orders-2026-11-29`** (`89c6882`) = round 1: PR #3 + hygiene fix + WO-2/WO-3 discovery. It
  fast-forwards main. Its verdict and details are in its own HANDOFF (git show 89c6882:HANDOFF.md).
- **Branch `claude/r2-dollar-loss`** = round 1's branch + R2-1 (six commits from `3fa710b`). It fast-forwards from
  round 1's head, so after round 1 lands on main it fast-forwards main too. **Merging waits for Sam's yes, on or
  after Thu Dec 3, after round 1's fast-forward.** R2-2 (rank order) and R2-3 (servicing) branch from this head.
- The live Pages still equal main (CarMax roll 0.96 there; 0.94 in code since PR #3).
- hygiene is red on main since 11-23 (web-flow committer); fixed on both branches, green on main only after the merge.

## Tests (2026-11-30, Linux cloud, BLAS threads 2, `uv run pytest -o addopts=""`)

- Before any change, on `89c6882`: **412 passed, 1 skipped**.
- Branch head: **424 passed, 1 skipped, 0 failed** (re-run after the last code change). New: `tests/test_severity.py`
  (10). `tests/test_run_autos.py` now gives the synthetic loans dollar fields and checks that every b7 file is written.
  `tests/test_cards_results.py` and `tests/test_pages.py` cover the new card tables and pages by rebuild.

## R2-1 results (seen on the data unless marked; all descriptive)

**Recovery development** (`b7_recovery*.csv`; cross-sectional, ultimate = fitted curve at 24 months after charge-off):
honda 62% (59-72), toyota 59% (56-63), exeter 58% (51-65; to date 41%), capone 57% (44-117, thin: no cell past m=7),
americredit 48% (47-49), santander 48% (47-49), carmax 42% (40-60). LGD = 1 - ultimate.
**Held-out** (fit m <= 6, predict m >= 12): developed beats naive at exeter-2025-1 (-11.4 vs -15.0 points) and
sdart-2025-1 (-4.0 vs -12.2), not at amcar-2024-1 (+16.1 vs +9.4). **2 of 3: acceptance met.** AmeriCredit drops most
charge-offs from its file within months, so its curve is weakly identified (stated on the page and in methods.md 8).

**Severity drivers** (matured m >= 9, vs santander, severity points): honda -12 raw / -15 (-20 to -10) at constant
LTV, new/used, age, term; toyota -9 / -11 (-16 to -6). The captive advantage does not shrink when collateral
as recorded is held fixed; brand resale value or remarketing are possible, not separable here.

**Dollar gap** (`b7_dollar_gap.csv`): count median 15.6x over 5 buckets (unchanged, reproduced exactly). Dollar basis is
comparable in 3 buckets (660-700, Santander over CarMax; captives blanked by late entry): **dollar 11.6x (9.7 to 21.7)
against count 13.4x on the same buckets.** The gap does not widen in dollars: CarMax's LGD 58% is above Santander's 52%,
and CarMax's defaulted loans are larger (dollar/count incidence 1.10 vs 1.03). The critique expected a larger dollar
gap; it was reasoning from captive recoveries, but the low end of these ratios is CarMax.

**Spread over loss, autos** (median APR - annualised 12-month net loss; not a profit), pooled per lender: exeter 19.3%,
santander 14.4%, americredit 13.8%, carmax 7.5%, honda 4.8% (toyota, capone too late-entering for 12 months). At 640-700:
exeter ~17-18%, americredit 13-14%, santander 11-13%, carmax 10-14%.

**Cards** (`a3_yield_and_payment.csv`, 2019-01..2026-10): yield minus loss amex 26.1%, comet 24.2%, synchrony 22.3%,
chase 20.8%, citi 18.7%, bofa 16.1%. Payment rate amex 45%, chase 45%, comet 44%, citi 34%, bofa 25%, synchrony 23%.
Payment rate accounts for **18-25%** of the 2.8-point Synchrony-minus-Amex net-loss gap (four loss curves), score mix
63-70%; six trusts, so an accounting, not an estimate. Within-trust slope near zero (+0.010 to +0.018, n.s.).
Synchrony's yield is not above Amex's (27.3 vs 27.9%), so its higher loss comes out of its spread. A first draft of the
page said the yield "absorbs" it; that was wrong and was corrected before commit.

## What changed in code

- `estimate/severity.py` (new): severity sample, development + bootstrap, holdout, severity regression, dollar life
  tables (count floor, dollar weights), b1-cell dollar gap, spread over loss; `run_b7` writes nine `b7_*.csv`.
- `estimate/run_autos.py`: stage `b7` (skip with `--skip b7`). The committed b7 tables were written with
  `absrisk analyze autos --skip b1,b1c,b2,b2x,b3,b3bw,b6`; `loans_summary.csv` came out byte-identical.
- `estimate/cards_price.py` (new), called by `run_cards` (two new `a3_*` files; existing card outputs byte-identical).
- `report/dollar_section.py` (new): autos section 7, cards section 7, a conclusions paragraph. The autos SCOPE note
  now says section 7 is in dollars. `design/methods.md` section 8 (new), section 6 cross-reference.

## Next steps

1. **Sam's yes (Dec 3+)**: round 1 first (`git push origin claude/work-orders-2026-11-29:main`, fast-forward), then
   this branch (`git push origin claude/r2-dollar-loss:main`, fast-forward). Then: hygiene green; Pages show CarMax
   0.94 and the new sections.
2. R2-2 (does the score rank risk; held-out Gini/KS) branches from this head; then R2-3 (servicer behaviour).
3. Round 1's open items still stand: b6 thin-cell blanking (folded into R2-3), composition history phase 2, WO-3 phase B.
4. Possible follow-ups from R2-1: a 24-month dollar figure (the captives enter too late for 12 months); a recovery
   development with timing once a refresh adds months (a second snapshot turns it into a true chain ladder);
   check COMET's yield label for recoveries.

## Unverified or open

- COMET yield: whether it includes recoveries is **unverified** (flagged in the table; shown on the net rate).
- The yield rows are assumed to share each trust's charge-off annualisation; no certificate prints a yield formula.
- The cross-sectional development assumes cohort stationarity. The Exeter held-out shows late recoveries the young
  cells do not reveal. The published ultimates use all cells, but a vintage effect cannot be ruled out.
- Spread over loss uses first-year loss per originated dollar; both biases make it look wider (stated on the page).
- From round 1: `copar-2025-1.parquet` keeps legacy negative recoveries on disk (fixed on load); three COMET 2019
  10-D filings fail printed-vs-recomputed checks; REVIEW round 2 rows R2-10 and R2-13 look open.
- The Drive claim file for this order could not be written (the session's permission check refused the Drive write);
  this claim is recorded in TASKS.md only.

## Needs Sam

1. On or after Thu Dec 3: fast-forward main to round 1's branch, then to `claude/r2-dollar-loss`? Recommended: yes.
   Ask once: "abs-risk: merge the dollar-loss branch to main (fast-forward)? (1) yes (recommended) (2) no."
2. From round 1: CLAUDE.md line 5 local path wording (and the KNOWN entry in `tests/test_no_leaks.py`); WO-3 phase B.

## Rules that matter here

- SEC User-Agent `<name> <contact-email>`, no URL; EDGAR only from a runner, one EDGAR job at a time; never from tests.
- Never dispatch autos-build from a branch (its collect job pushes to main) or with "all".
- Cap BLAS threads on busy machines. After changing card or autos code, rerun analysis and reports.
- **This repo is public.** Check diffs and commit emails before pushing.
