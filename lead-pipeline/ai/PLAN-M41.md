# M41: Taxonomy review (Phase 2) for review sets, DISCOVERY first

Date: 08.12.2026. Owner: Roman. Basis: `Sanovello x Repuro/0_Documents/261208_Repuro_Taxonomy.md` (codes, prio, funnel stages, out reasons) and the funnel workbook `Sanovello x Repuro/1_Targets/261208_Repuro_Target funnel_v3.xlsx` (Targets tab B4:W4, KPI summary).

## Goal

Review the pre-classified DISCOVERY set (181 firms in the CSV of 19:47; the brief said 182) fast: set taxonomy code, prio and an outcome per firm, then paste the result into the funnel workbook.

## Design decisions

- **No separate app, no separate DB** (Roman, 08.12): new nullable columns on `company_records`; Phase I fields untouched, Phase I data keeps serving dedup.
- **Placement** (Roman, 08.12): side nav Review > **Taxonomy** (`sub.review = 'taxo'`), deep link `http://localhost:8080/#taxonomy`. The first build had a Phase I / Phase 2 switch in the queue head: removed as distracting.
- **Outcome per firm** (Roman, 08.12): three buttons, **Long list** (stays at stage 1), **Enrich** (next step: owner and size, towards Actionable), **Out** with a reason from the taxonomy's 20 out reasons. Replaces keep / dig deeper / drop, which is the Friday per-avenue decision and overlapped Prio. Out sets Prio 4 Out; Long list or Enrich on a 4 Out firm resets Prio to 3 Review. A firm with a 2025 letter is never Prio 4 (taxonomy section 6): Out keeps its Prio and the reason goes to Notes.
- **Default screen = one firm card** (Roman, 08.12, after the second build was "overloaded"): name, domain, city, one meta line (staff, owner, Phase I class, letter sent), Classification (1-8), Prio (Shift+1-4), Outcome (l / e / o), comment. The website sits next to the card by default (Roman 08.12: it is his main source; hiding it was a regression), w hides it; research (r) and the funnel table (f) are toggles, off by default.
- Funnel table = the KPI summary of the workbook (stage x code, cumulative, Hold / Lost / Out (Prio)), computed live in JS and mirrored in `review.funnel_matrix` (same numbers: Long list 181, Actionable 46, Letter Sent 43 on 08.12).
- Export columns = Targets tab B4:W4 exactly (incl. `Stage no.` and `Revenue (M€)`), values where the workbook has formulas, so a paste at Targets!B5 lands column for column.
- CI: the dashboard gets only the `:root` token blocks of `context/repuro-ci.css` injected (`__CI_TOKENS__`); every M41 rule uses `var(--ci-*)` with an ALLEX token fallback (Fly image has no `context/`). No uppercase letter-spaced labels.

## Tasks

| # | Task | Files |
|---|---|---|
| 1 | Columns `klass_taxo`, `prio_taxo`, `review_decision`, `review_comment`, `out_reason`, `taxo_set_by`, `taxo_updated_at`, `review_set`; vocabularies `TAXO_CODES`, `TAXO_PRIOS`, `REVIEW_DECISIONS`, `OUT_REASONS` | `src/pipeline/db.py` |
| 2 | `ingest-discovery --file <csv> [--set DISCOVERY] [--dry-run]` | `src/pipeline/review.py`, `pipeline.py` |
| 3 | Scrape new rows with the existing `scrape --source DISCOVERY` | none (existing command) |
| 4 | PATCH whitelist + `_check_taxo_value` (normalises, rejects, server sets `taxo_set_by='manual'` and `taxo_updated_at`, both not logged in activity_log); `review_research` in `/api/data` from research.db (read-only) | `src/pipeline/dashboard.py` |
| 5 | Taxonomy view (queue, card, toggles, keys, set selector, filters, counter) | `src/pipeline/templates/dashboard_v2.html` |
| 6 | `export-review --set DISCOVERY --out <xlsx> [--dry-run]` | `src/pipeline/review.py`, `pipeline.py` |
| 7 | Tests | `tests/test_m41_review.py` |

## Acceptance

- [x] Columns added by migration; only new columns written, plus `briefaktion` where it was empty.
- [x] Ingest: existing matched by normalised domain, BA tags never overwritten, new rows created, manual values never overwritten on re-run, idempotent.
- [x] New rows scraped (free, dry-run first).
- [x] Review screen served locally, screenshotted with a real record, website visible on toggle.
- [x] Keyboard flow on three records (real key events).
- [x] Export produced, opened with openpyxl, rendered through Excel and viewed.
- [x] `pytest tests/test_m41_review.py` green; full suite: only the 6 pre-existing failures listed in ROADMAP Open Issues.
- [ ] PM review (`/review-milestone`): not run.
- [x] Fly live patch 09.12.2026 (Roman's go, ALLEX only): code copied onto the running machine, ALLEX restarted via supervisord autorestart; `/data/pipeline.db` replaced by the merged local DB (3,486 rows, integrity ok; 63 Fly-newer hand edits and 164 Fly-only log rows merged in first), `/data/review_research.json` snapshot (349 firms). Verified on the machine: review sets DISCOVERY-2 260 / REJECTED-fit1-2 89, Roman's 13 decisions present, site-mode + proxy answer. Backups on the volume: `/data/pipeline-backup-2026-12-09-preM41.db`, `/data/allex-code-backup-2026-12-09/`. Limits: Playwright not in the image, so blocked sites get the raw static copy (script-built pages may be blank); the code patch is lost when the machine restarts from the image until a full `/deploy` (the DB on /data stays).

## Addition 08.12.2026 (request from the target-funnel session): thesis fit, DISCOVERY-2

- research.db `thesis_fit` (written by `tools/fit_score.py`, read-only here): newest error-free row per domain by the number in `prompt_version` (fit-v3 over fit-v2, v10 over v3), joined into `review_research[domain].fit`.
- Card: one fit line (Fit n pill, ownership signal, staff estimate, ITRIS-like, red-flag count) plus the reason clamped to two lines. Full red flags, staff basis and evidence sit under the Research toggle (r), above the M40 block, in line with Roman's no-overload rule.
- Queue: fit number per row; filter Fit 3-4 / 4 / 3 / 1-2; sort fit high first (default) or name.
- Default set = newest set by name (DISCOVERY-2 before DISCOVERY); the set selector in the queue head switches. `ingest-discovery --set DISCOVERY-2` was already re-runnable; DISCOVERY-2 (168 firms, all with a fit score) was loaded by the target-funnel session.
- xcelsitas.com (BA9, mailed 24.09.2026) was never in the DISCOVERY set: the ingested CSV was the 181-row version.

## Fix 08.12.2026: set overlap

review_set holds one value per firm. My re-runs of the 181-row DISCOVERY ingest moved 88 firms that the target-funnel session had put into DISCOVERY-2 (256, a superset) back to DISCOVERY; that session re-ran its ingest (state now DISCOVERY 93, DISCOVERY-2 256). Root cause: an overlap check against the wrong DISCOVERY-2 file (388-row draft, 0 overlap) instead of the `_fit` superset. Fix: `ingest-discovery` now skips firms already in another set and reports them ("Skipped (in other set)"); `--move` takes them over (and the old set's briefaktion tag). Test `test_ingest_never_steals_from_other_set_unless_move`. Dry run of the old CSV now: 93 matched, 88 skipped.

## Regression list (accepted state, 09.12.2026)

What Roman accepted or asked for; every rework is checked against this list in the browser before it is reported, and `test_taxonomy_view_keeps_accepted_feature` guards the template: website open by default, full height, card narrow on the RIGHT (as in the first accepted build); left nav pane closed when the page opens on Taxonomy; sites that refuse embedding shown as a rendered static copy; no fit number in the queue (read as prio), fit pill on the card only; Taxonomy in the side nav (no switch); counter "Reviewed n of N" once; card with name, domain, city, staff, owner, Phase I class incl. MTI class, letter sent, fit line; code 1-8, prio Shift+1-4, outcome l / e / o with out reason (type-ahead, Enter); j / arrows; filters code, prio, outcome, source, fit, not reviewed; sort by fit; research (r) and funnel table (f) off by default; deep link `#taxonomy`. Phase I Review (BA-Prep) unchanged: queue, letter / website tabs, arrows; Phase 2 keys inert there.

Regressions found by me only after Roman flagged them: website hidden by default (fixed 08.12), card moved to the left of the website (fixed 09.12). Found in my own audit: MTI class dropped from the card (fixed 09.12).

Websites (09.12): 116 of 349 review-set sites (33%) refuse embedding (X-Frame-Options 99, CSP frame-ancestors 11, http only 5, bad certificate 2 of the reasons counted); 6 unreachable from the server (5 .at timeouts, 1 HTTP 403), the page then tries the browser directly. `src/pipeline/site_frame.py` + `/api/site-mode`, `/api/site-proxy`: blocked sites are rendered in headless Chromium (Playwright, local only; consent click + fixed-layer removal), scripts and inline handlers stripped, `<base>` to the site, shown in a script-less sandboxed iframe; known company_records domains only, public hosts only. Checked: chiromed.de, aurosan.de, bursch.de (script-built page, was blank without rendering, cookie wall removed). First render 2-6 s, the page warms the next three firms.

## Round 09.12.2026 (Roman: "Out does not move on", "shortcuts don't work", "no undo", toggles unclear)

Found by a full click-through (mouse and real keys) and fixed:
- Out stopped on the firm waiting for a reason; every outcome now saves and moves on. Reason optional: the picker under the outcome buttons commits Out + reason + next (mouse), Shift+O focuses it (type-ahead, Enter).
- Shortcuts died once the website had focus (the frame takes the keyboard); focus is handed back to the card after a click into the site.
- Undo: u, Ctrl+Z, button; restores code, prio, outcome, reason, comment of the last changed firm and jumps to it.
- Prio/outcome rules ran only in the page, on data loaded at page start, while other sessions re-ingested sets: 10 of Roman's REJECTED reviews were Enrich / Long list with Prio still 4 Out. Rules now enforced server-side against the stored row (`_apply_outcome_rules`), the PATCH answer re-syncs the page; the 10 rows set to 3 Review (activity_log actor `m41-rule`). Data refresh when the tab becomes visible again (max once a minute).
- The website frame could show the previous firm's site (async answer landing in the new frame): bound to its own frame now.
- A sandbox on live sites left some sites blank (system-helden.de): removed for live sites, as in Phase I.
- Blocked sites: links inside the static copy now load inside the frame through the proxy; other sites open a new tab.
- Funnel table had lost its styles in an earlier rework; restored. Toggles relabelled: Undo, Hide site, Evidence (fit reason, red flags, crawl quotes), Funnel.

## AI VALIDATION RESULTS

Run 08.12.2026 on the local DB (`data/pipeline.db`, backup `data/pipeline-backup-2026-12-08-preM41.db` taken before the first write).

| Check | Result |
|---|---|
| `ingest-discovery --dry-run` | 181 rows, 66 matched, 115 new, 0 bad, nothing written |
| `ingest-discovery` live | 66 matched, 115 created, `briefaktion` set on 11 (55 kept their BA / testbatch tag), 181 taxo auto |
| re-run | 181 matched, 0 new, 0 briefaktion changes (idempotent) |
| `scrape --source DISCOVERY --dry-run` / live | 115 selected / 114 scraped, 1 failed, 344 HTTP calls; 16 of the 66 existing rows still have no scraped_text (not in scope) |
| research.db join | 181 of 181 domains with m40-v4 activities and an m40-map-v2 primary avenue |
| Funnel numbers, two paths | JS `p2Matrix()` = Python `funnel_matrix()`: Long list 181, Actionable 46, Letter Sent 43, Out (Prio) 0 |
| Keyboard, round 3 (final screen) | distler.de `l` -> long list + next; shd-online.de `5`, `e` -> DST, enrich + next; elektromed.de `o`, `n` -> out, reason Not medtech, Prio stays 2 Add-on (BA9 letter); `r` / `w` toggles render research / website. Earlier round: endorepair.de `o`, `cons`, Enter -> out, 4 Out, Consumables / hygiene, Out (Prio) 1 |
| Export | 4 test rows, headers identical to Targets!B4:W4, Aptos Narrow, header fill 0891B2, gutter A, table from B2; sent firm's out reason routed to Notes; Excel PDF render viewed |
| Test edits | all reverted (decisions, comments, reasons, taxo back to CSV auto, 23 activity_log rows of the tests removed); set back to 0 of 181 reviewed |
| pytest | `tests/test_m41_review.py` 20 passed; full suite 688 passed, 6 failed (all pre-existing, ROADMAP Open Issues) |

Found in passing (not fixed, input data): the DISCOVERY CSV carries page titles as names for about 26 of the 115 web-discovery firms (e.g. "Effektive IT-Lösungen für Kliniken ...") and two junk cities ("We", "No"). A second set `DISCOVERY-2` (168 firms) was loaded into the same local DB by another session at 20:42; the view handles several sets with a selector in the queue head.

## PM Review

Not run yet.
