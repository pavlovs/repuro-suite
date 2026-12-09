# M39 — MTI profile (A light / B heavy / C / E trader / D out + sectors), scrape, rescan, review

**Status:** M39b rework after Roman's review (23.11.2026): code, tests, docs done; scrape, fixture and `--limit 5` run; full classify run done 24.11.2026 09:58 (2,698 classified)
**Template:** `ai/PLAN-M37.md` (design decisions, scope, acceptance, validation format)
**Thesis (10.11.2026):** MTI (medical technical infrastructure). One supplier bundles certified devices, point-of-care IT hardware and carts, clinic infrastructure, and service / installation / safety checks into one documented system for hospitals, MVZ, practices and care (MDR Art. 22 system statement).
**Precedent:** M37 OEM path; M39 v1 below (20.11.2026, superseded where M39b differs).

---

## M39b design decisions (Roman review, 23.11.2026; supersede v1 where they differ)

1. **Letters** A (light MTI fit, target), B (heavy MTI fit: text names equipment or a plant, target), C (unclear), E (plain trader, kept for review), D (out, only by core business). Rule verbatim from the brief. Reason codes grouped per letter (`classification.reason_groups`), shown per letter in the prompt; a code of another letter falls back to `Modell_unklar`. No data migration (no `klass_mti` value existed).
2. **No 'eigene Fertigung' cue, no mention-level OUT terms** in the MTI profile. `Eigene_Fertigung` renamed `Produktionsanlage`; B few-shots must name equipment or a plant (SCHMITZ u. Söhne and Bissinger replaced by ACL and Geister); B also states "CNC machines or plants at suppliers are A" (STEMA few-shot). The OEM rule keeps its wording (OEM prompt must stay byte-identical).
3. **Keyword set = hint, not gate.** Widened set from `mti_profile_v2.json` (coordinator backtest 43 of 43 in-scope). Matched sectors go into the prompt and into new column `mti_keyword_hit` ('none' for no hit). `--keyword-gate` (opt-in) restores the gate.
4. **Selection** text >= 200, `klass_mti IS NULL`, domain set, INCLUDING Phase I contacted; minus `outreach_status='declined'` and Baaske Medical (live deal).
5. **Scrape first:** `scrape --profile oem --oem-targets --any-stage --workers 8` (M37 path; `--any-stage` drops the stage condition, needed because 85 of the 380 never-contacted short-text records sit at stage scraped / classified). Writes `scraped_text`, `scraped_at`, stage only from ingested / scrape_failed.
6. **Fixture** labels A / B / E / watch; hard: A or B -> D or E, E -> A or B; soft: A <-> B, anything -> C.
7. **Review UI:** BA-Prep MTI section (class, sector editable; reason) above Kategorie, next to the website frame; Lead-Liste MTI columns; OEM columns hidden in the default view. `scripts/m39_tag_review.py` (dry run default) tags Roman's id list BA12, skipping BA1..BA10 / testbatch. Not run.
8. **LAB clarification** (after the first fixture run, Witeg A scored D "non-medical"): LAB is in scope also for research, university or industrial labs.

## M39b AI VALIDATION RESULTS

Run 23.11.2026, local `data/pipeline.db` (backup `data/pipeline-backup-2026-11-23-preM39b.db`, 3,265 rows, integrity ok), every command with `OPENREGISTER_API_KEY` empty.

| Step | Result |
|---|---|
| pytest | 556 passed, same 6 pre-existing failures (552 before the review delta) |
| OEM / ambulatory prompt snapshot | identical to the M37 snapshot; reviewer: 317 inputs byte-identical vs HEAD |
| Scrape dry run / live | 380 selected (295 without `--any-stage`); live: 74 usable, 306 failed, 0 cache hits; stage changes: 10 scrape_failed -> scraped, nothing else |
| Fixture run 1 (before LAB clarification) | 1 hard miss: Witeg A -> D (`Unpassende_Branche`, research lab) |
| Fixture, final code (haiku, 8 workers) | **0 hard misses**, 4 soft. A 5/5 (Baaske A, Bisping A, Innoserv A; STEMA C, Witeg C soft); B 6/6 (Dr. Mach, provita, ACL, Geister B; Bissinger A, SCHMITZ A soft); E 4/4 (Lmt E; PRAXY, GIP, Menke-Med D: consumables core business, allowed); watch CIM med A, iTD A, lean A, WICON / Cereda no record |
| Classify dry run | base 2,725; declined 26; live deal 1; **selected 2,698** (never contacted 2,236, Phase I contacted 462, BA11 374); keyword hit 1,401, no hit 1,297 (still classified); sector hits DEV 1,065, SERV 540, INFRA 159, LAB 98, POC 50 |
| `--limit 5` | 5 classified, 0 errors: A 2, D 2, E 1 (~57 s for 5 calls at 8 workers) |
| Full run (detached, `data/m39_run.log`, 23.11 21:16 to 24.11 09:55, haiku, 8 workers) | 2,693 selected, 2,687 classified, 6 CLI failures (3 timeouts each; 94 timeouts retried in total); retry of the 6 on 24.11: 6 classified, 0 errors. Throughput about 3.7 records per minute, not the 100 min estimate |
| klass_mti (all 2,698) | **A 371, B 47, C 254, D 1,895, E 131**; 0 selected records left NULL |
| A / B / C by primary sector | A: DEV 135, SERV 101, INFRA 69, LAB 42, POC 24. B: DEV 34, INFRA 8, POC 3, LAB 1, SERV 1. C: DEV 119, LAB 39, INFRA 35, POC 14, SERV 4, none 43. E: DEV 50, LAB 9, INFRA 5, POC 4, SERV 2, none 61 |
| Keyword no-hit records (1,297) | A 22, B 1, C 71, D 1,190, E 13: 94 A / B / C fits the keyword set would have dropped (7% of the 1,297; 14% of all A / B / C) |
| Never contacted vs Phase I contacted | never contacted: A 171, B 46, C 209, D 1,774, E 36; Phase I contacted: A 200, B 1, C 45, D 121, E 95 |
| Cross-tab vs klass_oem | A: none 208, D1 63, D 45, D2 28, C 27. B: D2 35, D 7, D1 3, none 2. C: D 66, C 62, none 56, D1 42, D2 28. D: D 1,478, none 184, C 89, D1 83, D2 61. E: none 97, D 29, D1 4, C 1 |
| Second independent query | method 1 SQL GROUP BY and method 2 Python counter over raw rows: identical for class, primary sector, no-hit and contact split |
| Checksums after | A (domain, klass, prio, classified_at) `d30c7086fe99a345` unchanged; B2 (klass_oem, reason, briefaktion, outreach_status) `dd2d8b381e3e10f0` unchanged; C2 (all columns except MTI and scrape columns) `69a9fd41f93e5e1a` unchanged. B and C changed only through the scrape (10 stage moves, scraped_text / scraped_at) |
| OpenRegister credits rows | 1,877 before and after |
| BA12 | 0 (tag script not run) |

## M39b code review

`code-reviewer` (context-free, 23.11.2026) on the M39b delta: **REVISE**. It confirmed: OEM prompt byte-identical on 317 inputs vs HEAD, selection 2,698 on the live DB read-only, both PATCH paths validated, all SQL parameterised or built from constants, no MTI path to scrape or enrich.
- M1 applied: reason codes grouped per letter (`reason_groups`), shown per letter in the prompt; a code of another letter falls back to `Modell_unklar`; test added. OEM keeps the flat list.
- M2 applied: B says "CNC machines or plants at suppliers are A, not B" (matches the STEMA few-shot).
- M3 applied: MTI selection requires a non-empty domain; test added.
- L6 applied (dry run of the tag script takes no write lock), L7 applied (stale letters in comments and help), L8 applied (`--any-stage` without `--oem-targets` exits 2).
- Residual: L4 (`--any-stage` uses the OEM exclusion, so BA11 short-text records are not scraped; 0 today), L5 (a rejected PATCH only logs to the console), L9 (OEM regression test checks start and end; full identity checked by snapshot and by the reviewer).
- Surfaced: item 2 is applied to the MTI profile only; the OEM rule keeps "eigene Fertigung" because the OEM prompt must stay byte-identical.

---

# M39 v1 (20.11.2026, superseded by M39b where they differ)


**Status:** Code, tests and docs done; live classify BLOCKED (Claude CLI OAuth expired, 20.11.2026)
**Template:** `ai/PLAN-M37.md` (design decisions, scope, acceptance, validation format)
**Thesis (10.11.2026):** MTI (medical technical infrastructure). One supplier bundles certified devices, point-of-care IT hardware and carts, clinic infrastructure, and service / installation / safety checks into one documented system for hospitals, MVZ, practices and care (MDR Art. 22 system statement). M37 classified makers only and put service, integration and fit-out companies into D (`Kein_Hersteller`); M39 re-screens never-contacted records for MTI fits.
**Precedent:** M37 OEM path (`classify_oem_cmd`, `oem_germany.json`, `m37_fixture_check.py`, `test_m37_oem.py`).

---

## Design Decisions

1. **Third column set.** `klass_mti` (M1, M2, H, C, D), `mti_sector` (comma list of DEV, POC, INFRA, SERV, LAB, first = primary, empty for D), `klass_mti_reason` (`<reason_code>: <one sentence>`). The MTI path writes only these, only where `klass_mti IS NULL`.
2. **One code path.** The M37 OEM path is generalised (`classify_profile_cmd`, `classify_profile_one`, `_build_profile_prompt`, `_parse_profile_result`, `update_profile_classify_result`); mode-specific values come from the profile (`task`, `class_definitions`, `sectors`, `rule`, `reason_codes`, `examples`, `examples_per_class`, `prefilter`, `output`). OEM behaves exactly as before: prompts byte-identical to a pre-refactor snapshot, M37 names kept as wrappers, M37 tests green unchanged.
3. **Zero OpenRegister calls**, no scrape, no `normalize`, no `ingest-manual`. Classify on existing `scraped_text` only.
4. **Keyword stage before the LLM.** Per-sector regex lists (profile `classification.prefilter`); no hit = no CLI call, no write, counted in the log.
5. **Selection = never contacted.** `klass_mti IS NULL AND length(scraped_text) >= 200` minus approached, `already_approached`, `briefaktion` BA1..BA10 / testbatch, `outreach_status IS NOT NULL`. BA11 included. `--rescan` is required for `--profile mti`.
6. **Model and CLI.** `--model haiku`, `--workers 8`, neutral argv and cwd as M37 OEM mode.
7. **Leave-one-out few-shot** as M37. Verified names only (coordinator correction 20.11.2026).
8. **Sectors:** OP and examination lights are INFRA only (coordinator fix 20.11.2026, applied before any run): removed from DEV, patterns `untersuchungsleuchte`, `op.leuchte` moved to INFRA.

## Scope

- T1 Schema: three columns in `_OUTREACH_COLUMNS`; `MTI_CLASSES`, `MTI_SECTORS`, `MTI_EXCLUSION_SQL` in `db.py`.
- T2 Profile `profiles/mti_germany.json` (alias `mti`): class and sector definitions verbatim from the brief, rule verbatim, reason codes, prefilter, 4,000-char cap. Built reproducibly by an anchor-phrase script from DB text.
- T3 Few-shot (11): M1 Baaske/CARE (POC), STEMA (DEV), Bisping (DEV, SERV), Innoserv (SERV); M2 Dr. Mach, provita (INFRA), SCHMITZ u. Söhne (INFRA), Bissinger (DEV); H PRAXY (`praxy.de`, from the coordinator's hand-checked trader list); C RZ-Medizintechnik (from the M37 05.11 workbook C); D KREWI (OEM D example, re-coded `Implantat_Verbrauch`). Per prompt 2 M1, 2 M2, 1 H, 1 C, 1 D. Dropped: WICON (no record in the DB). CIM med and iTD were in the brief's M1 list but are watch-list only after the correction.
- T4 Fixture `tests/fixtures/mti_fixture.json` + `scripts/m39_fixture_check.py` (DB text, read-only): M1 Baaske, STEMA, Witeg (LAB), Bisping, Innoserv; M2 Dr. Mach, provita, ACL, Bissinger, SCHMITZ u. Söhne, Geister; H Lmt (`lmt-med.de`), PRAXY, GIP (`gip-handel.info`), Menke-Med; watch CIM med, iTD (`itd-cart.com`, site does not name Pfarrkirchen), lean GmbH (`lean-medical.de`), WICON (not in DB), Cereda (not in DB). Hard: M1 -> M2/H/D, M2 -> M1, H -> M1/M2, no text, CLI error. Soft: H -> C/D.
- T5 `classify --profile mti --rescan [--limit] [--dry-run]`; dry run prints N per rule, N after keyword stage, sector hits.
- T6 Dashboard: payload carries the three columns; Lead-Liste columns MTI, MTI-Sektor, MTI-Grund; filter MTI (values + leer); `klass_mti` and `mti_sector` editable and validated (400 otherwise).
- T7 Tests `tests/test_m39_mti.py` (19, mocked CLI; review additions inside them).

H few-shot candidates for Roman (brief asked for names): the profile uses PRAXY GmbH (`praxy.de`, ambulatory D). Other H candidates seen by text search, not used: Medi-Inn Online GmbH (`medi-inn.de`, B), MMed Medizinprodukte (`mmed-medizinprodukte.com`, D).

**Out:** scrape, MEDICA / EUDAMED slices, enrichment, Fly sync, any change to the ambulatory or OEM prompt.

## Acceptance Items

| # | Item | Check |
|---|---|---|
| A1 | No M2 fixture name classified M1 | `scripts/m39_fixture_check.py` live, haiku |
| A2 | No M1 fixture name classified M2, H or D (C allowed) | same |
| A3 | No H fixture name classified M1 or M2 | same (C / D soft) |
| A4 | Ambulatory and OEM / outreach fields unchanged | checksums of `(domain, klass, prio, classified_at)` and `(domain, klass_oem, klass_oem_reason, briefaktion, pipeline_stage, outreach_status)` before / after, plus all non-MTI columns |
| A5 | MTI path writes only the three columns, only where NULL | pytest |
| A6 | Zero OpenRegister calls | `OPENREGISTER_API_KEY` empty; credits rows 1,877 before / after |
| A7 | Selection honours every exclusion, includes BA11; keyword stage drops no-hit records | pytest + dry run |
| A8 | OEM and ambulatory prompts / argv unchanged | snapshot diff + pytest |
| A9 | Dashboard columns, filter, validation | pytest + local serve |
| A10 | `pytest tests/` no new failures | run |

## AI VALIDATION RESULTS

Run 20.11.2026, local `data/pipeline.db` (backup `data/pipeline-backup-2026-11-20-preM39.db`, 3,265 rows, integrity ok, checksums equal to the live DB before any write), every command with `OPENREGISTER_API_KEY` empty.

| Step | Result (DB query or command log) |
|---|---|
| pytest baseline (HEAD + dirty tree, before edits) | 530 passed, 6 failed (pre-existing: test_dashboard static badge, test_export prio_1 a/b, test_export_pdf basic mapping, test_m16 compliment_2 migration, test_normalize compound city) |
| pytest after | 549 passed, same 6 failed (19 new M39 tests, M37 tests unchanged and green) |
| OEM / ambulatory prompt snapshot (5 OEM prompts, 1 ambulatory, argv, cwd) | identical before / after the refactor; OEM parser returns the same `klass_oem` / `reason_code` / `klass_oem_reason` (plus generic keys) |
| Schema migration | 3 columns added; 0 non-NULL values |
| Checksum A (domain, klass, prio, classified_at) | `d30c7086fe99a345` before and after |
| Checksum B (domain, klass_oem, klass_oem_reason, briefaktion, pipeline_stage, outreach_status) | `5e9eb0d5dd68be90` before and after |
| Checksum C (all columns except the 3 MTI columns) | `c6dc811b880cb286` before and after |
| OpenRegister credits rows | 1,877 before and after (cache 1,876) |
| Dry run `classify --profile mti --rescan --dry-run` (final profile, with LAB list) | base 2,651; excluded approached 73, already_approached 342, BA1..BA10 / testbatch 474, outreach_status 275 (rules overlap); BA11 included 374; **selected 2,163; after keyword stage 708**; no hit 1,455 (no write); sector hits DEV 367, SERV 328, INFRA 55, LAB 46, POC 26 (a record can hit several). Before the review fix (no LAB list, unbounded 0751 / 0834): 684 |
| Fixture keyword stage (read-only, final profile) | all 5 M1 names hit (Baaske POC, STEMA DEV, Witeg LAB, Bisping DEV, Innoserv DEV+SERV); M2 without hit: Dr. Mach, Bissinger, SCHMITZ (would be dropped by the rescan, no write); H without hit: PRAXY, GIP, Menke-Med; WICON, Cereda: no record |
| Fixture check (live, haiku) | **NOT RUN**: every CLI call exits 1 with "Failed to authenticate: OAuth session expired and could not be refreshed" (also for a plain `claude -p --model haiku`). 0 classifications, 0 DB writes |
| `--limit 5`, full rescan | **NOT RUN** (same blocker) |
| klass_mti counts, sector split, cross-tab vs klass_oem, second-query check | pending the live run |

Resume after `claude` re-login (Roman), every command with `OPENREGISTER_API_KEY` empty: `python scripts/m39_fixture_check.py --model haiku --workers 8`, then `python pipeline.py classify --profile mti --rescan --model haiku --workers 8 --limit 5`, then the same without `--limit` (708 calls at about 17 s / 8 workers, roughly 25 min), then checksums A / B / C, credits rows, counts and the second-query check.

Note: the brief expected about 530 after the keyword stage; the run gives 684 with the brief's DEV / POC / INFRA / SERV set unchanged (no inflections added; moving the lights DEV -> INFRA does not change the total) and 708 with the LAB list added after review.

Deviations from the brief: (1) LAB keyword list added (review H1: verified M1 Witeg matched no pattern); (2) `0751` and `0834` got word boundaries (review L7, phone numbers); (3) `--profile mti` exits 2 for any command but classify (review M4); (4) H examples carry no sector (the brief defines empty sector for D only; plain traders fit no sector); (5) the claude CLI error now shows stdout when stderr is empty (auth failures go to stdout).

## Code Review

`code-reviewer` (context-free, 20.11.2026): **REVISE**. Verified independently: OEM prompt byte-identical on 217 inputs vs HEAD, OEM parser outputs equal, selection 2,163 on the live DB read-only, no SQL injection path, both PATCH paths validated.
- H1 applied: LAB prefilter list; fixture check runs the keyword stage and counts an M1 name without a hit as a hard miss; test follows.
- H2 (process) open: A1 to A3, `--limit 5` and the full rescan have no evidence; blocked by the expired CLI OAuth session. Not fixable inside this session.
- M3 applied: writer checks a per-class column set (`PROFILE_COLUMN_SETS`); MTI can never write OEM columns and vice versa; tests added.
- M4 applied: `--profile mti` with scrape / enrich / any non-classify command exits 2; tests added.
- L7 applied (word boundaries). L5 (hand-edited `mti_sector` on a record with `klass_mti` NULL is overwritten by the next rescan), L6 (PATCH can set a sector on a D record; no HTTP test of the bulk path), L8 (dry run on an unmigrated DB errors), L9 (sector blur sends a PATCH without change): residual, accepted.
