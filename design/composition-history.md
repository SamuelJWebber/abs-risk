# Card composition history, phase 1: what parses today

Written 2026-11-29 (WO-STRUCTURED-CREDIT-2). Phase 1 of the R1-7 look-ahead fix (REVIEW.md "Bigger improvements" 4):
fetch every card-trust prospectus since 2018 and run today's parser on each, changing nothing in `data/`.

## Fetch (seen live)

- scout-edgar run **46320556809** (mode `prospectus_history`, spec `scripts/scout/prospectus_history.json`, since
  2018-01-01), dispatched from branch `claude/work-orders-2026-11-29` at 5390b99, 2026-11-29 22:56 UTC. Green; probe
  ok; **0 errors**.
- Artifact `scout-edgar-prospectus_history-46320556809` (id 15333936412, zip sha256 `10542b77...56e0d5`, kept to
  2026-12-13): **104 prospectus primary documents** (217 files with manifests and submission pages). Nothing from it
  is committed; the raw files are re-downloadable from EDGAR.
- More than the ~87 estimated: Amex 31, COMET 21, BofA 17, Synchrony 15, Citi 11, Chase 9. Forms: 84 424B5, 16 424B2,
  4 424B3 (`fetch.PROSPECTUS_FORMS`).

## Census (seen on the data)

`composition.composition_rows(trust, path, accession)` on every file, offline. "Parses" means it returned the three
tables (FICO, credit limit, account age) with an as-of date and raised nothing; it does not yet mean the numbers were
checked against the filing. Per-file results: `design/composition-history-census.csv`.

| Trust | Files | Parse | Distinct pool as-of dates | As-of range |
|---|---|---|---|---|
| amex | 31 | 31 | 20 | 2018-01-31 to 2026-07-31 |
| bofa | 17 | 17 | 17 | 2018-01-01 to 2026-04-01 |
| citi | 11 | 11 | 5 | 2017-09-26 to 2025-03-30 |
| comet | 21 | 20 | 12 | 2018-03-28 to 2026-06-10 |
| synchrony | 15 | 13 | 13 | 2018-07-31 to 2026-08-31 |
| chase | 9 | 4 | 4 | 2018-03-31 to 2026-03-31 |
| **all** | **104** | **96 (92%)** | 71 | |

Files per trust and filing year:

| Trust | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|
| amex | 9 | 4 | 0 | 1 | 4 | 4 | 3 | 5 | 1 |
| bofa | 4 | 4 | 1 | 1 | 2 | 2 | 1 | 1 | 1 |
| chase | 1 | 0 | 1 | 0 | 1 | 2 | 2 | 1 | 1 |
| citi | 7 | 0 | 0 | 0 | 0 | 2 | 0 | 2 | 0 |
| comet | 2 | 3 | 0 | 3 | 4 | 1 | 1 | 3 | 4 |
| synchrony | 1 | 2 | 0 | 0 | 2 | 2 | 2 | 3 | 3 |

Several 424Bs often share one pool cut (Amex files two or three per issuance), so the time series has 71 distinct
as-of dates, not 104. Citi's five cuts leave 2019-2022 empty: its history is thin whatever the parser does.

## The three failing layout variants

1. **Chase, no credit-limit table found (5 files: 2022-09-12 424B2, 2023-09-08 x2, 2024-01-25 x2).**
   `chase credit_limit: expected exactly one table, got []`. The FICO and account-age tables parse; the credit-limit
   table's header or caption differs in these issues. Look at its label first; do not relax the one-table rule.
2. **COMET 2025-09-11 (0001193125-25-201286): segment tables with different buckets.** The account-age table comes
   in segments whose bucket edges differ, so `combine_segments` refuses. Decide whether the edges can be
   reconciled (a coarser common edge set) or the table must carry its segments separately.
3. **Synchrony 2022-04-12 and 2022-07-13: program partner "Other".** `classify_program_partner` cannot place the
   row "Other" as private label or general purpose. The share of "Other" decides the treatment: if small, flag it
   as unknown and bound `private_label_share` both ways; never guess.

## Fixture plan (phase 2)

One trimmed excerpt per variant, under `tests/fixtures/cards/<slug>/prospectus/<accession>/`, cut to the
composition annex and the table captions around it (as the existing fixtures are), with a test each:

| Variant | Fixture accession | Test |
|---|---|---|
| Chase credit-limit label | 0001193125-23-231405 | three tables parse; credit-limit as-of equals FICO as-of |
| COMET mixed segment buckets | 0001193125-25-201286 | the chosen rule, and a loud failure on any other mismatch |
| Synchrony "Other" partner | 0001104659-22-045140 | "Other" handled as decided; `private_label_share` bounds |
| a parsing 2018 file per trust | the earliest parsing accession each | numbers equal the filing text (golden check) |

## Phase 2, not started (needs its own session)

Parser variants above; `cards_composition.csv` keyed by `prospectus_accession` (the one-accession assertion at
`tests/test_cards_composition.py:252`); point-in-time mix in `absrisk analyze cards`; both pages; REVIEW.md R2-10
(the stale-mix warning on the cards page) and R2-13. Merging any of it needs Sam's yes.
