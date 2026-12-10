# M42: Taxonomy v2 in the review view (Segment x Role)

Date: 09.12.2026. Owner: Roman. Basis: `Sanovello x Repuro/0_Documents/261208_Repuro_Taxonomy.md` sections 1 and 2 (version 09.12.2026 11:00: two axes after the stand-up with Christoph, prio matrix as set by Roman). Pre-classification: `data/input/261209_taxo_v2_m40.csv` (4,008 domains, built by m40_evidence2.py). Extends M41 (`ai/PLAN-M41.md`); nothing of M41 removed.

## Goal

Every DISCOVERY-2 and REJECTED-fit1-2 firm pre-filled on the two axes, so Roman reviews in the Taxonomy view (`http://localhost:8080/#taxonomy`) by Segment, Role, Role 2, Customer and the matrix prio.

## Design decisions

- **Config, one place:** `profiles/taxonomy_v2.json` holds segments, roles (labels, keys), customers, prio labels, the Role x Segment matrix, the 20-staff platform rule, soft flags, hard out reasons and the v1 mapping. A rename after review is one edit; the page gets it as `__TAXO2_JSON__`.
- **v1 stays:** `klass_taxo` / `prio_taxo` untouched as legacy (the funnel table and sheet 1 of the export still count by v1 code). The card shows the v1 code next to "Segment".
- **New columns** on `company_records`: `klass_segment`, `klass_role`, `klass_role2` (NULL default), `customer` (comma list), `prio_v2`, `prio_v2_hand`, `taxo_cell`, `taxo_flags`, `segment_quote`, `role_quote`, `taxo_staff`, `taxo2_set_by`, `taxo2_set_at`. `prio_v2_hand` and `taxo_staff` were added beyond the brief: the first is needed for "recompute unless Roman set prio by hand", the second keeps the site-stated staff for the 20-staff rule on later recomputes.
- **prio_v2 is computed, not copied** (section 2): matrix cell; 1 Platform only with 20+ staff (max of register `ma_count` and site `staff_stated`), else 2 Add-on; a soft flag caps at 3 Review (software only, axis from secondary activity, consumables trade; "OEM vs ASM unconfirmed" only without a segment quote); one axis missing = 3; hard out reason = 4; a 2025 letter is never 4 (3 instead); outcome Out = 4 Out, Long list / Enrich on a matrix 4 = 3 Review (same as the M41 outcome rules).
  - Check against the CSV's own `prio_v2` over all 4,008 rows: identical except 179 rows flagged "consumables trade" that the CSV left at 2 Add-on while the doc lists consumables trade as a soft flag. The doc wins (one config line to change if Roman disagrees).
- **Ingest scope:** rows with a `review_set` (optionally one set via `--set`). CSV hit with at least one axis = CSV values, `taxo2_set_by = m40-v2`; otherwise v1 `klass_taxo` mapped per section 1, `v1-mapping`. Rows with `taxo2_set_by = roman` are never touched (since 10.12.2026: any person's login, `taxonomy_v2.is_human_set`); a hand prio survives a re-ingest. Unknown customer values are reported, not stored.
- **Customer list:** the 9 values of section 1 plus `Pharma` and `Consumer`, which the M40 CSV carries (253 and 440 rows of 4,008) and section 1 does not list. Kept as chips (`customers_extra` in the config) so pre-filled data is not lost.
- **Review view:** Segment as a 5-button row (keys 1-5), Role as a 5-button row (keys 6-0), Role 2 as a dropdown (default none, Shift+6-0 toggles), Customer as toggle chips, Prio Shift+1-4 now sets `prio_v2` by hand ("back to matrix" link resets). The brief said dropdowns for Segment and Role; button rows are one click and show the key, as the M41 code grid did. Card head: fit line, then prio_v2, cell, flags, provenance, segment and role quote (two lines each). Queue: `SEG · ROLE+ROLE2`, sorted prio_v2 then fit (default); filters segment, role (matches Role 2 too), prio_v2, flag, plus M41 outcome / source / fit / not reviewed. Default set = newest DISCOVERY set. Outcome l / e / o, reason picker, comment, undo unchanged; undo also restores the v2 fields, `taxo2_set_by` and the hand flag.
- **Server rules** (`taxonomy_v2.apply_v2_rules`, after the M41 outcome rules): any v2 field or an outcome sets `taxo2_set_by = roman` (since 10.12.2026 the deciding person's suite login; a decision confirms the pre-fill), recomputes `taxo_cell` / `prio_v2` unless the prio is by hand; Role 2 equal to Role is cleared. Batch PATCH refuses v2 fields (they need the per-row rules).
- **Export:** `export-review` keeps sheet 1 (funnel Targets layout, M41) and adds sheet "Taxonomy v2": Domain, Name, Segment, Role, Role 2, Customer, Prio, Review, Review comment, Set by.

## Tasks

| # | Task | Files |
|---|---|---|
| 1 | Config | `profiles/taxonomy_v2.json` |
| 2 | Columns | `src/pipeline/db.py` |
| 3 | Prio, mapping, ingest, PATCH rules | `src/pipeline/taxonomy_v2.py` |
| 4 | CLI `ingest-taxo-v2 --csv <csv> [--set NAME] [--dry-run]` | `pipeline.py` |
| 5 | PATCH whitelist, validation, rules, returned record, config injection, batch guard | `src/pipeline/dashboard.py` |
| 6 | View | `src/pipeline/templates/dashboard_v2.html` |
| 7 | Export sheet | `src/pipeline/review.py` |
| 8 | Tests | `tests/test_m42_taxo_v2.py`; M41 key guard updated (1-8 code keys -> 1-5 / 6-0) |

## Acceptance

- [x] Ingest live on `data/pipeline.db` (journal mode DELETE), backup `data/pipeline-backup-2026-12-09-preM42.db` first; re-run changes nothing.
- [x] Roman protection, optional Role 2 (NULL through PATCH, re-ingest and export), v1 fallback, export order: tests.
- [x] View served on :8080, DISCOVERY-2 first, real key presses (7, Shift+9, Shift+2, u x3) changed and restored a row; test traces removed.
- [x] `pytest tests/test_m42_taxo_v2.py tests/test_m41_review.py`: 79 passed, 1 failed (funnel workbook locked, open in Excel). Full suite: 747 passed, 7 failed = the 6 pre-existing (ROADMAP Open Issues) + that lock.
- [ ] PM review (`/review-milestone`): not run.
- [ ] Fly deploy: not done (local only, by brief).

## AI VALIDATION RESULTS

Run 09.12.2026 on the local DB.

| Check | Result |
|---|---|
| Prio rules vs CSV `prio_v2` (4,008 rows) | identical except 179 consumables-trade rows (doc soft flag) |
| `ingest-taxo-v2 --dry-run` | 349 in scope, 348 CSV, 1 v1 mapping, nothing written |
| live / re-run | 349 changed / 0 changed, 349 unchanged |
| Prio differs from CSV (26) | consumables flag 19, register staff 20+ 2, 2025 letter or Roman's M41 outcome 5 |
| DISCOVERY-2 Segment x Role, second path from the CSV | identical except the 1 v1-mapped row (ibhaufe.de, CSV without axes, v1 SER -> DEV x SER) |
| DISCOVERY-2 prio_v2 | 1 Platform 16, 2 Add-on 183, 3 Review 54, 4 Out 7; Role 2 set on 172 |
| View | filters (FIT = 53, as the DB), flag list, prio sort, keys, undo incl. provenance |
| Export (REJECTED-fit1-2, 13 reviewed) | sheet "Taxonomy v2" with the 10 columns in order |

Found in passing: the 13 firms Roman reviewed in M41 (REJECTED-fit1-2) carry `m40-v2`, not `roman`: their review was on the v1 code; their outcomes still drive prio_v2 (bluechip.de, bildfunk.de, bk-netzwerk.de Out = 4 Out).

## PM Review

Not run yet.

## Round 09.12.2026 (Roman via the target-funnel session): Unclear, Role 2 row

- **Unclear** at the end of the Segment and the Role row (keys `?` and `#`; 0 is SER). Stores NULL in `klass_segment` / `klass_role` and a per-axis flag `unclear segment` / `unclear role` in `taxo_flags` (per axis, so the view knows which row is unclear); forces prio_v2 to 3 Review (drops a hand prio; a hard out reason or outcome Out still wins). Role unclear also clears Role 2. Picking a real code removes that axis's flag and the matrix applies again. Re-ingest never touches it (set by roman).
- **Customer Unclear:** chip at the end of the row, exclusive both ways (Unclear clears the others, any other clears Unclear); the server refuses Unclear combined with others; exports as "Unclear".
- **Export:** codes empty, the unclear flags appended to Set by (`roman; unclear segment; unclear role`).
- **Role 2** is its own row under Role: "none" first plus the five roles, ghost buttons, label "Role 2, optional", default none; Shift+6-0 unchanged, footer documents all keys. The dropdown is gone.
- Undo restores the unclear state (the page sends UNCLEAR back when the previous axis was NULL with its flag).
- Checks: `tests/test_m42_taxo_v2.py` +3 tests (unclear round trip PATCH / DB / re-ingest / export, exclusive customer, template); M41 + M42 tests 82 passed, 1 failed (funnel workbook locked in Excel). Browser on :8080 (restarted): `?`, `#`, Unclear chip, Hospital chip, u x4 on arzt-und-computer.de, state and provenance restored, test log rows removed.

## Deploy path (09.12.2026, from the M41 session; decision is Roman's)

Since 09.12 M41 runs on Fly as a live ALLEX code patch and Roman reviews there: Fly's `/data/pipeline.db` holds his `review_decision`, `out_reason`, `review_comment`; the local DB is stale from his next review on. M42 stays local until Roman decides. When he asks for a deploy:
1. Merge Fly into local first, per PLAN-M41 "Fly live patch" (pull, Fly-newer hand edits and Fly-only log rows win).
2. On the merged DB: `ingest-taxo-v2 --csv data/input/261209_taxo_v2_m40.csv`, then `ingest-vmaster --csv data/input/261209_vmaster_rd.csv` (any local vMaster run before the merge is a preview only and is redone here).
3. Commit M42 (Roman's OK), full `/deploy` typed by Roman (replaces the live patch), then put the merged DB on `/data` as the M41 patch did.

Safety for a DB with Roman's Fly decisions: both ingests write only the v2 columns (plus `review_set` and minimal new rows for vMaster); they never touch `review_decision`, `out_reason`, `review_comment`, the v1 columns or any row with `taxo2_set_by = roman` (since 10.12.2026 any person's login) (test `test_ingests_never_touch_roman_decisions`). An outcome-only edit keeps the stored prio_v2 (imported or matrix); only an axis change recomputes it.

## Deploy round 09.12.2026 (deploy session; steps 1-2 of the path above done, 3 pending Roman)

| Check | Result |
|---|---|
| Fly `/data/pipeline.db` pulled 11:33, `scripts/merge_fly_db.py` report then `--apply` | identical to local (3,486 rows, sets 260 / 89, 13 decisions, 3,184 log rows): 0 changes, integrity ok; backup `pipeline-backup-2026-12-09-preFlyMerge2.db` |
| `ingest-taxo-v2` dry run / live on the merged DB | 349 in scope, 0 changed, 348 unchanged, 1 roman kept |
| `ingest-vmaster --csv data/input/261209_vmaster_rd.csv` dry run / live / re-run (12:01) | 1,243 rows: 1,168 matched (989 no set, 110 DISCOVERY-2, 69 REJECTED-fit1-2), 75 created, 12 decisions kept, 1,243 v2 set; re-run 0 changes; DB 3,561 rows, sets vMaster 1,243 / DISCOVERY-2 150 / REJECTED-fit1-2 20; prio_v2 17 / 357 / 195 / 674. Open: 253 OTH rows without a role at 4 Out from the CSV vs matrix rule 3 Review |
| Way back: `export-vmaster --set --out [--all]`, `GET /api/export-vmaster`, "Export to vMaster" link (relative href, works under `/allex`) | 13 REJECTED-fit1-2 rows exported as xlsx and csv, Excel render viewed; fixture tests for columns, scope, csv/xlsx, endpoint 400/404/200 |
| Tests | M41 + M42 + merge: 91 passed, 1 skipped (funnel workbook open in Excel); full suite 758 passed, 7 failed = 6 pre-existing + 1 fixed after the run |

