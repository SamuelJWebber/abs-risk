# abs-risk handoff

Rewritten **2026-11-29** (dispatched work orders WO-STRUCTURED-CREDIT-1, -2, -3 phase A; branch
`claude/work-orders-2026-11-29`). Read `CLAUDE.md` first, then this. **Rewrite this file at the end of every session,
never append.** Under 150 lines. Evidence words are exact: **fixture-proven** = a test on committed fixtures or
synthetic data; **seen on the data** = recomputed here from the committed tables; **seen live** = observed on a real
Actions run or the live Pages; **unverified** = none of these.

## State

- **main is unchanged at `b5a0bc9`** (Duet's R-001 reads it through Wed Dec 2). Nothing in `data/autos/` or
  `data/deals.csv` changed anywhere; no autos-build was dispatched.
- **Branch `claude/work-orders-2026-11-29`** = Codex's PR #3 (`dd5cf89`, `2cb35ff`) + the hygiene fix + WO-2/WO-3
  discovery code and notes. It fast-forwards main. **Merging waits for Sam's yes, on or after Thu Dec 3.**
- The live conclusions page equalled main's `docs/conclusions.html` on 11-29 (evaluator, seen live), so it still
  shows CarMax's roll ratio 0.96 where the code gives 0.94.
- **hygiene has been red since 11-23** (seen live: runs 45118218809 on `b9d4405`, 45118747089 on `b5a0bc9`), from
  GitHub's web-flow committer, not from a leak. Fixed on the branch; green on main only after the merge.

## Tests (2026-11-29, Linux cloud, BLAS threads 2, `pytest -o addopts=""`, full history)

- main `b5a0bc9`: **1 failed, 408 passed, 1 skipped**. The failure is
  `test_commits_since_the_review_carry_noreply_addresses` on `b9d4405` and `b5a0bc9` (committer `noreply@github.com`).
- PR #3's `tests/test_autos_b6_results.py` copied onto main: **1 failed** (`b6_by_score.csv` `entry_rate` differs in
  23.9% of rows). So main's committed b6 tables are stale against main's own code.
- Branch at `c7de057` (PR #3 + hygiene fix + WO-2 code): **412 passed, 1 skipped, 0 failed**. Later commits are
  docs, a census CSV and scout JSON only; `tests/test_no_leaks.py` re-run on the final head.

## WO-1: PR #3 verdict — **merge as it is** (fast-forward, with the hygiene fix)

- (a) its test fails on main, as above; (b) the suite passes on the branch; (c) `sha256sum -c
  checks/replays/2026-11-28/SHA256SUMS` all OK and `cfpb_figures.py` "Matched all 21 calibration rows" offline;
  (d) the page text changes only in b6 numbers (CarMax roll 0.96 -> 0.94, entry share 81-98% -> 80-97%, three other
  ratios by 0.02-0.08). `src/` is untouched: the PR only makes the committed tables match the 11-22 code (the
  50-loan floor in `decompose._cif`). Both commits use noreply addresses; no leaks.
- Minor: PR #3 adds a "Score-bucket auto decomposition replay" section above section 0 of TASKS.md. Harmless.
- **(e) Method follow-up, not a merge blocker (seen on the data).** The floor zeroes the hazard wherever fewer than
  50 loans are at risk, which biases a cumulative rate down; b1 blanks such cells, b6 does not. Of the 67 published
  b6 cells, **19 have ages past their first well-observed age with under 50 at risk**: the roll stage at high scores
  (CarMax 720-780, Honda 740-800, Santander 760-800, Toyota 760-780) and the entry stage at Exeter (460-500,
  660-700; Exeter 460 entry 63.5% -> 56.6%). **2 cells (Toyota 640, 660) start past `MAX_FIRST_AGE` = 6** and would
  be blanked under b1's rule. CarMax's 0.94 median includes thin-roll cells 720 and 740. Proposed: b6 applies
  `lender_gap.blank_late_entry_cells`' rule and blanks (or flags) a cell whose risk set drops under the floor inside
  the horizon; then rebuild b6 and both pages. Its own session, after the merge.

## WO-1: hygiene fix (fixture-proven)

`tests/test_no_leaks.py`: `ALLOWED_EMAIL` also accepts exactly `noreply@github.com` (anchored; no other local part,
no other domain). New test: a web-flow commit is not flagged; a planted personal author on it is; look-alikes (another local part
at github.com, a longer domain, a shorter one) are not allowed. `tests/test_no_leaks.py` with full history: 5 passed.

## WO-2: card composition history, phase 1 (seen live + seen on the data)

- `cards/fetch.list_prospectuses(session, trust, since, cache_dir)` (fixture-proven, `tests/test_cards_fetch.py`),
  scout mode `prospectus_history` (spec `scripts/scout/prospectus_history.json`).
- scout-edgar run **46320556809**, green, 0 errors: **104 prospectuses** (Amex 31, COMET 21, BofA 17, Synchrony 15,
  Citi 11, Chase 9). Artifact kept to 2026-12-13; nothing committed from it.
- Census: **96 of 104 parse** (71 distinct pool as-of dates). Failing variants: Chase credit-limit table (5 files),
  COMET 2025-09 segment buckets (1), Synchrony 2022 partner "Other" (2). Details, fixture plan and phase 2 scope in
  `design/composition-history.md`; per-file CSV beside it.

## WO-3: Select shelves, phase A

Both Select shelves file public loan-level ABS-EE (seen live, runs **46320825599** and **46321039934**, 0 errors;
details in `design/scout-autos.md` section 13; specs `scripts/scout/select_shelves*.json`).
- **Exeter Select** (2025-1..2026-2, VantageScore labelled "Consumer Credit Bureau"): 424B5 eligibility is bureau
  score >= 640 and proprietary >= 240, printed as 0.00% below 640, yet **~6% of ABS-EE scores are below 640**: the
  ABS-EE score is not the eligibility score (cause unverified). Ids persist month to month; keep-all retention.
- **CarMax Select** (2024-A..2026-C, "Bureau"/FICO, co-obligors averaged): pool is the core portfolio's FICO < 650
  plus selected >= 650 exceptions and non-core originations; 42,299 loans kept as at cutoff; 7.9% no score.
- Scout quirk: `second_pass` keys searches by name, so two searches with one name overwrite each other.
- Phase B (deal rows, autos-build from main with explicit slugs, the filter measurement) not started: Dec 3+ and
  Sam's yes.

## Next steps

1. **Sam's yes (Dec 3+)**: `git push origin <branch>:main`, fast-forward only. Then: hygiene run on that push green;
   Pages shows CarMax 0.94 (WO-1 step 7). Optional: dispatch cards-refresh with `rebuild=true` outside Mon/Thu
   09-20 UTC, expect "check passed" and no unexpected commit.
2. b6 thin-cell blanking (above), its own session.
3. Composition history phase 2 (`design/composition-history.md`), its own session; folds in R2-10 and R2-13.
4. WO-3 phase B on or after Dec 3 with Sam's yes (new deal rows with their own lender values, autos-build from
   main with explicit slugs, never "all").

## Unverified or open

- REVIEW.md round 2 rows have no status lines; **R2-10** (cards page lacks the promised stale-mix warning) and
  **R2-13** (tight months not listed) still look open.
- `copar-2025-1.parquet` keeps legacy negative recoveries on disk; `run_autos.load_loans` fixes them on load.
- Three COMET 2019 10-D filings still fail printed-vs-recomputed checks (documented, left failing).
- "Parses" in the census does not yet mean the numbers match each filing.

## Needs Sam

1. On or after Thu Dec 3: fast-forward main to this branch (PR #3 + hygiene fix + WO-2/3 code)? Recommended: yes.
2. `CLAUDE.md` line 5 local path -> "the credit-dashboard repository next to this one", then delete the KNOWN entry
   in `tests/test_no_leaks.py`? Recommended: yes. Not done: CLAUDE.md is edited only on his yes in-session.
3. WO-3 phase B (Dec 3+): build the Select deals.

## Rules that matter here

- SEC User-Agent `<name> <contact-email>`, no URL; EDGAR only from a runner, one EDGAR job at a time; never from tests.
- Never dispatch autos-build from a branch (its collect job pushes to main) or with "all".
- Cap BLAS threads on busy machines. After changing card or autos code, rerun analysis and reports.
- **This repo is public.** Check diffs and commit emails before pushing.
