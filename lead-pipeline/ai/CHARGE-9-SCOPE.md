# ALLEX Charge 9 — Scope Proposal
*2026-07-06 | Source: UI-ISSUES.md full review | Agent: RC*

---

## Open Issues — Full Review

### FF Bug-Fixes (5 open)

| # | Issue | Estimated Size | Charge 9? |
|---|-------|---------------|-----------|
| FF-B1 | Website preview fails to load: Habys GmbH, wibu.care, Pielmeier, Grosspietsch, CB-MED | Small (each likely X-Frame-Options or timeout issue; fix = per-domain fallback or iframe sandbox flag) | **YES** |
| FF-B2 | Brief-Vorschau: GF name + Name Absatz 1/3 don't auto-update on edit | Small (event binding / live-render gap) | **YES** |
| FF-B3 | Dermacom GmbH: Region "Franken" wrong (Heilbronn = Baden-Württemberg) | Minimal (single record data fix + verify region_mapping.json coverage for Heilbronn PLZ) | **YES** (2-min fix) |
| FF-B4 | EHP Hygieneprodukte: Street draft includes GF name | Medium (parser normalization — `parse_impressum_address` or normalize street field) | **YES** |
| FF-B5 | Reinert & Bläsius: Street draft includes website URL | Same root cause as FF-B4 | **YES** (same fix) |

### FF Features (2 open)

| # | Feature | Estimated Size | Charge 9? |
|---|---------|---------------|-----------|
| FF-F1 | Website preview: auto-show Impressum tab instead of landing page | Small (default URL = `${domain}/impressum` in iframe src) | **YES** — quick win |
| FF-F2 | Briefvorbereitung: move Ansprechpartner/Anrede/Salutation to Stammdaten | Medium (UI reorg only, no backend changes) | **YES** — already spec'd in M36 T4 |

### RD Issues — v2.0.4 (1 open)

| # | Issue | Status | Charge 9? |
|---|-------|--------|-----------|
| RD-V1 | Enrich logic upgrade: deploy `c870164` (multi-word name match + HRB-first waterfall) | Committed on `dev`, not deployed | **YES** — already coded, just needs deploy + backfill run |

### RD Issues — Pipeline Bugs / BA9 Retro (12 open)

| # | Issue | Severity | Charge 9? |
|---|-------|----------|-----------|
| RD-P1 | 🔴 ROOT CAUSE: MANUAL records never get Impressum-first enrichment | BA10 blocker | **YES — Prio 1** |
| RD-P2 | GmbH & Co. KG ownership — Komplementär chain not resolved | Medium (affects ~4 BA9 records) | **NO** — complex, spec M35 first |
| RD-P3 | `_MALE_NAMES` set incomplete (8 missing names documented, more expected) | BA10 data quality | **YES** — add documented 8 now |
| RD-P4 | 🔴 ingest-manual leaves `pipeline_stage='scraped'` → enrichment silently skips | BA10 blocker | **YES — Prio 1** |
| RD-P5 | 🔴 Claude-CLI backfills fail under PowerShell spawn (WinError 2) | BA10 runner blocker | **YES — Prio 1** (fix CLAUDE_CMD in settings.py) |
| RD-P6 | `parse_impressum_address` misses street when before PLZ line | Data quality | **YES** — partially spec'd, bounded fix |
| RD-P7 | `owner_name` set to corporate entity not natural person | Data quality | **YES** — bounded filter fix |
| RD-P8 | Batch-Übersicht "missing fields" badge undercounts | UI bug | **YES** — small |
| RD-P9 | `gruppe_1/gruppe_2 + gesellschafter_field` not applied to dashboard-added records | BA10 blocker | **YES — Prio 1** |
| RD-P10 | GF extraction misses titles + appends trailing junk | Data quality | **YES** — extend `_GF_PATTERNS` |
| RD-P11 | Email enrichment is time-hog for letter prep (3 min/record via verify) | UX | **NO** — needs design decision (ownership-only flag) |
| RD-P12 | `_MALE_NAMES` gap drops anrede (6 names: Marius, Imad, Heinz, Angelo, Nurzhan, Alan) | BA10 | Covered by RD-P3 |

### RD Features (4 open)

| # | Feature | Charge 9? |
|---|---------|-----------|
| Undo button in review pane | Requires M27 activity log — not done | **NO** — prereq not met |
| Legend (clickable/collapsible) | Spec missing | **NO** — needs spec first |
| Grammar/quality check on export | Spec missing | **NO** |
| Co-Med Filter scraping flag | No scope defined | **NO** |

---

## Charge 9 — Proposed Scope

**Theme: BA10 Unblock + Data Quality Hardening**

### Prio 1 — BA10 Blockers (must do before BA10 can run cleanly)

1. **RD-P4**: `ingest-manual` + dashboard-add → set `pipeline_stage='classified'` not `'scraped'`
2. **RD-P1**: New `prepare-manual` / `scrape-impressum` stage for MANUAL cohorts — fetch Impressum → extract legal name, HRB, GF, address — BEFORE enrich
3. **RD-P9**: `dashboard add-record handler` → call `apply_category_defaults()` + `get_gesellschafter_field()` on save
4. **RD-P5**: Harden `CLAUDE_CMD` in settings.py → check `%APPDATA%\npm\claude.cmd` before `shutil.which`

### Prio 2 — FF Bugs (Flo's reported issues, small, deploy in same charge)

5. **RD-V1**: Deploy `c870164` to dev + run `backfill-impressum --force` for all MANUAL records
6. **RD-P3**: Expand `_MALE_NAMES` — add all 14 documented missing names (8 from v2.0.4 + 6 from BA9 retro: Marius, Imad, Heinz, Angelo, Nurzhan, Alan)
7. **FF-B3+B4+B5**: Fix street normalization in `normalize.py` — strip leading name/label fragments before street token; fix for Dermacom PLZ region
8. **FF-B1**: Website preview fails → add per-domain `sandbox` flag or auto-fallback to Impressum URL
9. **FF-B2**: Brief-Vorschau live-update for GF name + Name fields
10. **FF-F1**: Website preview: default to Impressum tab

### Prio 3 — Data Quality (do after Prio 1+2 verified)

11. **RD-P6**: `parse_impressum_address` — widen back-search window for street before PLZ
12. **RD-P7**: `owner_name` — reject corporate entity strings (GmbH, AG, B.V., a.s., …)
13. **RD-P10**: GF extraction — allow titles (Dipl.-*, Ing., M.Sc.) before name; truncate at trailing label words
14. **RD-P8**: Batch-Übersicht missing-fields badge — align count to full BATCH_READINESS_SPEC blocking fields
15. **FF-F2**: Briefvorbereitung — move Ansprechpartner/Anrede/Salutation to Stammdaten section

---

## Open Points / Blockers for Charge 9

1. **RD-P1 scope confirmation**: The "Impressum-first enrichment for MANUAL cohort" is a new pipeline stage. It's in scope but is the largest item (~2-3h). Should it be its own milestone (M37) or inline in Charge 9? Recommend: inline in Charge 9 since it's a hotfix, not a design change.

2. **FF-B1 (website preview)**: The 5 failing companies (Habys, wibu.care, Pielmeier, Grosspietsch, CB-MED) may fail for different reasons. Need to test each URL before fixing — agent must check whether X-Frame-Options, HTTPS redirect, or domain expiry is the cause. Cannot guarantee all 5 are fixable in one charge.

3. **RD-P5 (Claude-CLI PowerShell)**: Fix is `settings.py` + test on the scheduled runner. Requires confirming `%APPDATA%\npm\claude.cmd` path on Roman's machine before hardcoding.

4. **M35 (GmbH & Co. KG ownership)** is explicitly excluded — it requires HRB-first lookup to work (RD-P1 prerequisite) and has its own spec in PLAN-M35.md. Queue as a separate milestone after Charge 9 is deployed.

5. **`c870164` deploy**: Confirm this commit is clean on dev branch before deploy. Commit message says "fix multi-word + HRB-first waterfall" — verify tests pass.

---

## Not In Charge 9

- Undo button (needs M27 activity log — not built)
- Legend, grammar check, Co-Med Filter (needs spec)
- Email enrichment --ownership-only flag (design decision)
- GmbH & Co. KG ownership (M35 — separate)
- classify.py changes (always out of scope per M36)

---

## Summary

Charge 9 = 15 items. Prio 1 (4 BA10 blockers) are must-have. Prio 2 (6 FF + data items) are fast wins. Prio 3 (5 data quality) can follow once Prio 1+2 verified.

Estimated effort: Prio 1+2 = 1 agent session (~3-4h). Prio 3 = 1 additional pass (~1-2h).
