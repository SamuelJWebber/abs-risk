# abs-risk handoff

**Paused 2026-12-07: fixes only.** The owner does not want more loan-tape research. Start no new study and fetch no
new filings. Land fixes, keep the scheduled refresh honest, and otherwise leave it.
Rewritten 2026-12-07 (Claude Code) on branch `claude/r2-held-out-ranking`. Read `CLAUDE.md` first, then this.
**Rewrite this file, never append.** Under 150 lines. Evidence words: **fixture-proven** = a test on committed
fixtures or synthetic data; **seen on the data** = recomputed from the committed tables; **seen live** = observed on
a real Actions run or the live Pages; **unverified** = none of these.

## Open findings (2026-12-07)

1. **The merge is pending.** `main` has been at `b5a0bc9` since 2026-11-23. This branch holds all three finished
   branches plus the 2026-12-07 fixes, and it fast-forwards from main. The orchestrating session lands it:
   `git fetch origin; git merge-base --is-ancestor origin/main origin/claude/r2-held-out-ranking` (must succeed),
   then `git push origin refs/remotes/origin/claude/r2-held-out-ranking:refs/heads/main` (no force).
   If a cards-refresh commit has moved main in the meantime, merge with `--no-ff` instead and rerun the tests.
   Landing it also marks PR #3 (`codex/replay-published-loss-decomposition`, `2cb35ff`) merged, because its two
   commits are inside this branch.
2. **hygiene on main has been red since 2026-11-23** (run 45118747089). The browser merge `b5a0bc9` has GitHub's
   web-flow committer address. `4ae4062` on this branch allows exactly that address, and nothing broader. It goes
   green with the merge: fixture-proven, not seen live.
3. **cards-refresh starts late.** All of its last seven scheduled runs (2026-11-16 to 2026-12-07) started 9.0 to
   21.7 hours after their slot (table below). None was empty. The receipt and the calendar check (`8ec2953`) take
   effect only after the merge: fixture-proven, not seen live.
4. **The replay manifest fails on Windows checkouts.** `checks/replays/2026-11-28/SHA256SUMS` fails `sha256sum -c`
   on Windows: `core.autocrlf=true` rewrites the CSV and JSON line endings, and `.gitattributes` exempts only
   `tests/fixtures/**` and `data/raw/**`. All 21 hashes match the committed blobs (seen on the data, 2026-12-07).
   Not fixed: adding `-text` there would show every existing Windows clone as modified. The replay script itself
   matched all 21 rows (2026-12-07); `d141b15` stops it crashing on Windows temp-folder cleanup.
5. **Carried over, still unverified:** whether COMET's yield includes recoveries; cohort stationarity of the
   recovery development; legacy negative recoveries in `copar-2025-1` (fixed on load); three COMET 2019 10-Ds
   failing printed-vs-recomputed checks; REVIEW round 2 rows R2-10 and R2-13; Honda's unnamed score model; CarMax
   out-of-time on 31 test defaults; b8 intervals that hold the fitted model fixed; Santander's buy-back wording.
6. **Composition history phase 2 was not started.** Three parser variants fail: Chase credit limit, COMET mixed
   segments, Synchrony "Other". See `design/composition-history.md`.
7. **Local-only branch.** `wip/paused-2026-11-10` (`1e3af87`) exists only in the main clone and is untouched.
   Delete it or keep it.

## Considered, not ordered (each needs the owner's yes; none started)

- **The servicing and extension study** (R2-3): servicer behaviour in the roll stage (extensions, modifications,
  repossession timing). It needs a runner job and would fold in the b6 thin-cell blanking.
- **One run-off deal per lender** (a 2017-2019 vintage), to test whether early-life ranking predicts lifetime loss.
  It needs new ABS-EE fetches.
- **A refresh of the auto loan tapes past July 2026** (autos-build). Every deal ends in July 2026. A refresh would
  allow 24-month windows, a 24-month dollar figure for the captives, and a true chain-ladder recovery development.
- WO-3 phase B (Exeter Select and CarMax Select deals; the scouting is in `design/scout-autos.md` section 13).

## State (2026-12-07)

- **Public repo.** Pages are built from `main:/docs` (https://samueljwebber.github.io/abs-risk/). They show main,
  not this branch.
- The branches stack, and each is an ancestor of the next (checked 2026-12-07):
  1. `claude/work-orders-2026-11-29` (`89c6882`, 9 ahead of main): Codex's replay and the corrected b6 tables
     (`dd5cf89`, `2cb35ff`), the hygiene fix, the 424B census, and the Select-shelf scouting.
  2. `claude/r2-dollar-loss` (`f0872f8`, 16 ahead): losses in dollars (b7), and cards against price.
  3. `claude/r2-held-out-ranking` (22 ahead at `7259e9f`, plus the 2026-12-07 commits): held-out ranking (b8).
- 2026-12-07 commits on this branch:
  - `3cd2e29`: `CLAUDE.md` line 5 no longer names a local path, and the leak test's exception is gone;
  - `8ec2953`: the cards-refresh receipt and calendar check;
  - `d141b15`: the CFPB replay exits 0 on Windows;
  - this handoff.

## What the merge changes on the pages (seen on the data)

- **Autos, the same-score lender gap.** Before the merge (main) it is counted in loans only. The highest one-year
  default rate is a median 15.6 times the lowest (page: 16, 95% interval 12 to 23), over 5 buckets from 660 to 759
  (bucket range 11.6 to 22.4).
- After the merge, section 7 adds dollars net of recoveries. Dollars can be compared in 3 buckets (660, 680, 700),
  each Santander over CarMax: median **11.6** times (95% interval 9.7 to 21.7), against 13.4 counted in loans on the
  same buckets. The gap is not wider, because CarMax's loss given default (58%) is above Santander's (52%).
- **The b6 rebuild** (Codex, `dd5cf89`): the CarMax roll ratio goes from 0.96 to 0.94, entry's share of the
  advantage from 81-98% to 80-97%, and Exeter's entry ratio from 1.00 to 0.98.
- **Held-out ranking (new, section 8).** Score-only Gini on loans the model never saw, with 95% intervals:
  - Honda 0.64 (0.58-0.71);
  - CarMax out-of-time 0.56 (0.41-0.70);
  - Toyota 0.56 (0.47-0.62);
  - Capital One 0.21 (0.08-0.35);
  - AmeriCredit 0.13 (0.10-0.16);
  - Santander out-of-time 0.06 (0.03-0.08);
  - Exeter out-of-time 0.01 (-0.01 to 0.03).

  APR alone ranks better than the score at the subprime lenders: Santander 0.45, Exeter 0.29, AmeriCredit 0.29. A new
  headline sentence says that "same score" compares unlike borrowers where the score ranks weakly.
- **Cards against price.** Payment rate accounts for 18% to 25% of the Synchrony-over-Amex loss gap.

## Tests (2026-12-07, Windows, BLAS threads 2, `.venv\Scripts\python.exe -m pytest -o addopts=""`)

- `7259e9f`, before today's commits: **433 passed, 1 skipped, 0 failed** (17 min). Today's edits landed mid-run.
- `d141b15`, the code this handoff ships with: **438 passed, 1 skipped, 0 failed** (23 min). The skip is
  `test_shape.py:208`, "CFPB workbooks not downloaded". The new tests are `tests/test_refresh_receipt.py` (4) and
  one in `tests/test_cards_check.py`.

## Scheduled jobs (2026-12-07)

The only scheduled workflow is `cards-refresh` (cron `17 9 * * 1,4`). `autos-build` and `scout` run only when
dispatched, and `hygiene` runs on pushes. Its last seven scheduled runs:

| run | due (UTC) | started | late | listed / new | latest month | result |
|---|---|---|---|---|---|---|
| 47939023212 | Mon 12-07 09:17 | Mon 12-07 22:54 | 13.6 h | 575 / 0 | 2026-10 all six | passed, no changes |
| 47285518183 | Thu 12-03 09:17 | Fri 12-04 06:58 | 21.7 h | 575 / 0 | 2026-10 | passed, no changes |
| 46529105518 | Mon 11-30 09:17 | Mon 11-30 22:38 | 13.4 h | 575 / 0 | 2026-10 | passed, no changes |
| 45880722651 | Thu 11-26 09:17 | Thu 11-26 19:03 | 9.8 h | 575 / 0 | 2026-10 | passed, no changes |
| 45269876271 | Mon 11-23 09:17 | Mon 11-23 21:27 | 12.2 h | 575 / 0 | 2026-10 | passed, no changes |
| 44586415892 | Thu 11-19 09:17 | Thu 11-19 18:18 | 9.0 h | 575 / 0 | 2026-10 | passed, no changes |
| 43941322577 | Mon 11-16 09:17 | Mon 11-16 19:37 | 10.3 h | 575 / 6 | 2026-10 | passed, committed `a3e76ca` |

Each run restored the previous run's filings cache and listed every trust's filings live from EDGAR. Each also
re-parsed and re-checked. The next 10-Ds are due around 2026-12-15.

## Public-safety review of main..branch (2026-12-07)

- Searched: emails, local paths, tokens, browser User-Agents, names, and private process references, in all 53
  changed files plus the whole tree.
- Commits: 20 are by `noreply@anthropic.com` and 2 by the owner's GitHub noreply address. No personal address.
- **Fixed:** `CLAUDE.md:5` named an absolute Windows path with the account name. It was on main already; it is now
  reworded (`3cd2e29`). The old line stays in public history, because no history rewrite was decided on 2026-11-22.
- **Removed by this rewrite:** the 2026-12-01 handoff named the owner's private task system. It mentioned a Drive
  inbox file, a task registry, and another reviewer's queue.
- **Kept:** `checks/replays/2026-11-28/` (Codex: a 20 KB extract of public CFPB figure cells, a replay script, a
  hash manifest); `design/composition-history-census.csv` (104 public accessions); short 424B5 quotes; "Sam" in
  TASKS and the design notes (the owner's name is already public in the account name).
- **SEC User-Agent:** every EDGAR request goes through `absrisk.http.make_session()`. It sends
  `[ABSRISK_NAME] abs-risk/<version> <ABSRISK_CONTACT>`, the contact comes from the Actions secret, and the string
  has no URL and no browser token (`tests/test_http.py`). No other government host is fetched; the CFPB, Fed and
  Experian URLs are citations.

## Decisions taken without asking (reversible)

- **`CLAUDE.md` line 5 was reworded** on the orchestrating session's public-safety order. The 2026-11-21 handoff
  had left it to the owner or a session the owner told to do it. Reverse with `git revert 3cd2e29`.
- **cards-refresh lateness is printed, not fixed.** The machine rule's marker-commit routine is for jobs where the
  hour matters, and here it does not: the 10-Ds arrive monthly, and the cache lives 7 days. A paused project should
  not gain another scheduled routine. Reverse by adding a cloud routine that dispatches `cards-refresh` at the slot.
- **Lateness past 24 hours is a warning, not a failure.** Every run so far would otherwise have emailed.
- **Nothing was merged here.** The orchestrating session lands the merge after reading the review.

## Rules that matter here

- The SEC refuses any User-Agent with a URL in parentheses. The accepted form is `<name> <contact-email>`, with
  `ABSRISK_CONTACT` as an Actions secret. The home IP is blocked, so EDGAR is fetched only on Actions, one job at a
  time, and never from tests.
- Never dispatch autos-build from a branch (its collect job pushes to main), and never with "all".
- After changing card or autos code, rerun the analysis and the reports: `tests/test_cards_results.py` and
  `tests/test_pages.py` fail when results are stale. Cap BLAS threads on a busy machine.
- A worktree can borrow the main clone's venv: `PYTHONPATH=src <clone>\.venv\Scripts\python.exe -m pytest`
  (the editable install is a plain `.pth`, so `src` first wins).
- **This repo is public.** `tests/test_no_leaks.py` is the floor. Read agent output and commit emails before pushing.
