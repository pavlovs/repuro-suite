
# Repuro Lead Pipeline — Roadmap

Last updated: 2026-12-30 (v2.1.59, dashboard v2.1.74, live since 30.12.2026, Fly v164: History and the badge show every contact of the approach record once, Granola calls are a source of the approach master, the first look of a day starts where something is due, CRM counts only what is due, no codes on Actionable; open: whether ALLEX opens on the person's own firms; see suite/CHANGELOG.md). Before: 2026-12-27 (v2.1.57, dashboard v2.1.72, live since 27.12.2026, Fly v162: Market merged into Funnel analysis with every stage and person, own batches out of the analysis, phone, mail, Lusha and OpenRegister filters, Out and Lost count on no later stage, CRM list by next try, talking points under Financials, plain texts; see suite/CHANGELOG.md). Before: 2026-12-16 (v2.1.52, dashboard v2.1.67, not deployed: the Today view; one panel for all four stages (mockup v4: facts first, research last, Long list suggestion, CRM results as funnel steps with the statuses meetingset, nda, loi); CRM only once a person is reached, tried firms wait on Actionable; see suite/CHANGELOG.md). Before: 2026-12-15 (v2.1.45, dashboard v2.1.61: contact workflow rebuilt, see suite/CHANGELOG.md and the Open Issues rows on SMTP and contact research). Before: 2026-12-12 (v2.1.39, dashboard v2.1.55: polish after Roman's first look: one type scale, back a stage per panel, Responsible row and filter, rail Funnel / Fit rules / Funnel analysis / Phase 1, batch labels with the owner and the Master import rows folded into vMaster, analysis from ALLEX stages with the master snapshot line, count lines, copy sweep, phone kind from the contact job; see suite/CHANGELOG.md). Before: 2026-12-11 evening (v2.1.38, dashboard v2.1.54: All batches in the batch dropdown, one stage per firm, stage tabs open · done, Phase 1 approached firms out of the funnel, CRM = Phase 2 contacts, funnel analysis as the first page of Review, No register match as one state, notes authoritative once set; evening: batch picker for several sets, calmer filters with a Register state, manual-work marks in Enriched, editable red flags (column red_flags), Phase 1 list under the Longlist, Actionable Call / Mail switch and Dig deeper, CRM next steps for phoned firms, fit rules as bullets; see suite/CHANGELOG.md. Earlier that day: Phase 2 funnel screen: the approved mock R2 wired on live data, contact_log, next step, target owner, EBITDA band, website pane through the proxy, master link; before: Out reasons 20 -> 6, Actionable step, stage Reviewed, 13 master stages).

---

## Delivered (M1–M23, M28–M29)

All core pipeline stages, outreach data model, Serienbriefe cohort ingest, and dashboard v2 letter review UI implemented. M24–M27 deferred to post-launch.

| Milestone | What it does                                                                                                                                                   | Status |
| --------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------ |
| M1        | Python env, CLI, profile schema, CompanyRecord model                                                                                                           | ✅      |
| M2        | WLW.de scraper → knowledge_base cache → 00_wlw_raw.csv                                                                                                         | ✅      |
| M3        | Ingest all sources → pipeline.db, dedup vs Serienbriefe (domain + name)                                                                                        | ✅      |
| M4        | Hard filters: dental, pharmacy, size, foreign                                                                                                                  | ✅      |
| M5        | Website scraper → scraped_text in pipeline.db                                                                                                                  | ✅      |
| M6        | AI classifier (Claude CLI + API fallback), keyword pre-filter, name-dupe pre-filter                                                                            | ✅      |
| M7        | Ownership enrichment: OffeneRegister (free) → OpenRegister (paid, A/B only)                                                                                    | ✅      |
| M8        | Ownership hard gate: confirmed subsidiary/PE → klass=S                                                                                                         | ✅      |
| M9        | Email enrichment: SMTP candidate test from owner name                                                                                                          | ✅      |
| M10       | Export: 36-col Serienbriefe Excel, outreach tracking cols in DB — Kompliment 2 fixed in M16                                                                    | ✅      |
| M11       | HTML dashboard: local server, write-back API, funnel, lead table, company card, C-review                                                                       | ✅      |
| M12       | Dedup audit: `audit-dedup` command, cross-check DB vs Serienbriefe, `--fix` mode                                                                               | ✅      |
| M13       | ALLEX branding, collapsible legend, D-reason fix, klass badges, HubSpot forward-compat                                                                         | ✅      |
| M14       | Serienbriefe cohort ingest: 367 BA records, granular outreach statuses, data model fix                                                                         | ✅      |
| M15       | Dashboard overhaul: 5-tab operating console (Performance, BA Prep, Requires Attention, Lead Table, Outreach Tracker)                                           | ✅      |
| M16       | BA Prep editing console: inline lead table, email/compliment edit, blocker run-dialog, manual lead add, compliment_2 DB column                                 | ✅      |
| M17       | BA Prep hardening: approved-for-sendout gate, action queue split, Serienbrief field preview + all fields editable, region mapping                              | ✅      |
| M18       | Data quality hardening: ORBIS title-case, umlaut restoration, anrede/salutation normalization, K1/K2/leistung backfill from Excel                              | ✅      |
| M19       | Test coverage: unit tests for classify, export, enrich, dashboard — 120 pure-logic tests, no API mocks                                                         | ✅      |
| M20       | Letter production readiness: Leistung category templates, editable letter template, dashboard UX fixes, DB lock fix, batch approve, impressum auto-fill        | ✅      |
| M21       | Impressum scraper + GF enrichment: /impressum integrated into scrape pass, enrich-gf command, 17/24 A/B records got gf_name                                    | ✅      |
| M22       | PDF Letter Export: single PDF with all approved letters, overflow detection, configurable sender branding (sender.json)                                        | ✅      |
| M23       | Letter Quality Gate + Text Hardening: PDF completeness gate, German umlaut restoration for AI text, compliment grammar fixes, dashboard/check-letter alignment | ✅      |
| M28       | Dashboard v2 shell + Review mode: sidebar nav, design system, per-record editor with "Was fehlt" checklist, filter chips (Fehlend/Prüfen/Gesellschafter), 33 UX fixes (PLAN-M28-V2-FIXES), QA agent 3-phase validation — 85 letter-ready records | ✅      |
| M29       | Dashboard v2 UX/UI redesign: ownership de-duplication, export gate + approval pessimism, `--v1` rollback flag, salutation auto-compute, single teal subnav bar, German labels. v2 promoted to default. | ✅      |
| M32       | Cloud deployment: Fly.io Dockerfile + fly.toml; GitHub Actions auto-deploy from `main`; push-db/pull-db sync scripts; `_ThreadedHTTPServer` for concurrent requests; empty-DB cold-start handling; `src/data/region_mapping.json` (486 cities extracted from Excel — removes runtime Excel dependency). SDK migration, job runner backend, and Pipeline trigger UI deferred (require Anthropic API key). | ✅      |

---

## Current State (2026-04-30) — ALPHA v2.0-alpha

**ALPHA phase started 2026-04-30.** M32 complete: cloud deployment infrastructure in place. Flo accesses dashboard via Fly.io URL once Roman runs `flyctl deploy` and uploads the DB. Canonical DB on Fly persistent volume; code auto-deploys from GitHub `main`.

### Dev/Prod workflow
- `main` branch = production (what Flo uses via `https://repuro-suite.fly.dev/allex/`). Deploy via `/deploy` skill. Never push breaking changes directly here.
- `dev` branch = active development. All code changes land here first, test locally, then merge to `main`.
- Promote: merge `dev` → `main`, bump `DASHBOARD_VERSION` in `dashboard.py`, GitHub Actions deploys automatically.
- Test locally without disrupting Flo: `python pipeline.py dashboard --serve --dev --port 8081`
- Changes since last deploy tracked in `ai/CHANGELOG.md`.

### DB concurrency
- SQLite DELETE journal mode + `busy_timeout=10000` — intentional, WAL disabled (OneDrive 3-file constraint).
- No undo/rollback yet — M27 (activity log + undo) now higher priority given two users writing.
- DB backup not yet automated — manual copy of `pipeline.db` before sessions recommended.

### Records
- 2,420 records in pipeline.db (ORBIS + WLW + Serienbriefe + 71 MANUAL)
- Classifications: A=101, B=312, C=14, D=513, E=4
- 408 already-approached (BA1–BA7), 367 with rich data (ground truth for backtest)
- 71 MANUAL records (pre-classified B): 57 ownership_gated, 23 review_needed, 2 ownership_enriched
- MANUAL field completeness: full_name/domain/klass 100%, gesellschafter_name 92%, city/region/street/gf_name/email <10%
- 553 scraped WLW records not yet classified (backlog)
- 466 scrape-failed records (mostly WLW dead domains)
- Test suite: 480 tests passing (`pytest tests/`)
- **Dashboard v2 is now default** (`python pipeline.py dashboard` serves v2; `--v1` for rollback). M29 complete.
- **Letter review UI feature-complete** (M28): 93 records with letter fields, 85 letter-ready, 8 salutation mismatches. QA agent validated 15/15 features passing.
- Filter chips in queue sidebar (Fehlend/Prüfen/Gesellschafter) replaced sort chips. Multiple UX fixes: field layout, status cards, queue width, Regen positioning, Leistung fields, Grund chip logic.

### Known Breaking Points (2026-04-27 audit)

| # | Issue | Impact | Status |
|---|-------|--------|--------|
| BP1 | `ownership_review_needed` was a dead end — no recovery path | Fixed: three-column ownership review UI (Owner / Investigation / Action) with Resolve, Pass, Exclude buttons. Visual flash feedback on decisions. Detail panel shows ownership investigation block. Codex-reviewed 2026-04-27. | Fixed |
| BP2 | `enrich_email_batch` WHERE clause skips `ownership_review_needed` | Still open — even after manual resolution via dashboard, records may not re-enter email enrichment | Open |
| BP3 | `run-all` not implemented (prints "not yet implemented") | No single command to run post-classification pipeline end-to-end | Fixed — `_run_all_stages()` in pipeline.py: sequential filter → scrape → classify → enrich with per-stage timing output |
| BP4 | K1/K2 generated at export time, not as pipeline stage; ~30% fail rate on combined prompt, no retry | Silent incomplete exports | Fixed (M34) — compliments generated via `backfill-compliments` stage; export warns on missing K1/K2 instead of silently generating; K2-only retry pass for truncation |
| BP5 | `normalize` / `backfill` don't change pipeline_stage — no way to tell if a record has been through these steps | No readiness tracking | Open |
| BP6 | No completeness gate before approval — only checked at PDF export time | Approval of incomplete records | Mitigated: `isExportEligible()` gate in M29 — requires all fields filled + approved. Confirm dialog when blocking fields missing. |
| BP7 | 27 K2 compliments have structural grammar issues (missing verb) — detected by normalize but not auto-fixed | Broken letter text | Open |
| BP8 | OpenRegister self-referencing owners: company listed as own shareholder (e.g. MED Laborunion 23.6% of itself) — _parse_owners picks this as "majority" | Mitigated: _resolve_ubo natural-person fallback skips self-refs. _parse_owners itself not yet fixed. | Mitigated |
| BP9 | No API call log or UBO cache — every Resolve click fires fresh API calls, no dedup across targets with same parent | Credits wasted on duplicate lookups | Open |
| BP10 | MANUAL records missing address/contact fields — city 11%, street 4%, gf_name 1%, gf_email 1% | Cannot produce letters without address enrichment (normalize step) | Open |

---

## Roadmap — Next Milestones

| Milestone | Scope | Status |
|-----------|-------|--------|
| M24 | Classifier refactor — 5-thesis taxonomy (Full-Service / Installation / Specialty / Independent-Service / General-Distributor), keyword pre-scan module, decision-tree LLM prompt, deterministic post-LLM guardrails, 10 trap-paired few-shots. Spec: `ai/PLAN-M24.md`. Backlog reprocess deferred. | 📋 Planned |
| M25 | Scraper refactor — subpage discovery (link extraction primary, sitemap.xml fallback, hardcoded fallback); keyword-scored anchor parsing; `--force-refresh` flag. Spec: `ai/PLAN-M25.md`. | 📋 Planned |
| M26 | **MANUAL Briefaktion readiness + process hardening** — Phase 1 ✅: 71 MANUAL records letter-ready (>90% fill, 2026-04-28). Phase 2: 4 general hardening fixes so next batch of 100 reaches >90% without manual work: output shape validation (H1), external lookup match gate (H2), extraction failure reason logging (H3), cohort-scoped CLI defaults (H4). Spec: `ai/PLAN-M26.md`. | 🔄 Phase 2 |
| M27 | **Activity tracker backend** — `activity_log` table in pipeline.db (id/domain/actor/field/old_value/new_value/changed_at + 2 indexes), `log_activity()` in db.py, real `GET /api/activity` endpoint (replaces stub, supports `?domain=` + `?limit=`), PATCH handler logs per-field changes with actor from `?actor=` param. 9 tests passing. Undo button: deferred. Spec: `ai/PLAN-M27.md`. | ✅ |
| M28 | ✅ Delivered — see Delivered table above |  |
| M29 | ✅ Delivered — see Delivered table above |  |
| M30 | **Analyze mode + polish** — Funnel/Classes/Bottlenecks views respond to BA selector via `getFilteredRows()` (server-computed data used only when no BA selected), empty states added, actor selector radio in tweaks panel (Roman/Flo, persists to `allex_actor` in localStorage). Spec: `ai/PLAN-M30.md`. | ✅ |
| M31 | **Backtest harness** — `--backtest` CLI flag for every pipeline stage. Uses 408 already-approached records (BA1–BA7) as ground truth. Runs stage logic on a sample, compares output to existing data, reports match rate + divergences. Covers: scrape, classify, enrich-ownership, enrich-email, normalize, backfill-compliments. No golden dataset to maintain — the BA records ARE the dataset. | 📋 Planned |
| M37 | **OEM profile D1 light / D2 heavy + BA11** — `profiles/oem_germany.json` (class defs from the 04.11 handover, 17 verbatim few-shots, leave-one-out), `--profile oem`, `scrape --oem-targets --workers` (production paths, 4,000 chars), `classify --profile oem --model haiku --workers --rescan` writing only `klass_oem` / `klass_oem_reason`, dashboard OEM column + filter + editable class, `enrich --include-oem` (opt-in, never from run-all), `ingest-manual --source-tag BA11_src`, `scripts/m37_tag_ba11.py`. Spec: `ai/PLAN-M37.md`. | ✅ 10.11.2026 |
| M38 | OEM follow-ups (`enrich --include-oem` on reviewed D1/C) — **superseded by M39 for enrichment** (thesis moved to MTI on 10.11.2026). MEDICA 2026 (60) and EUDAMED (3,718, slices of 500) name lists stay planned, now under the MTI profile (domain resolution before scrape); separate OEM scrape cache key stays open | ⏸ Superseded |
| M39 | **MTI profile A / B / C / E / D + sectors** (rework 23.11.2026 after Roman's review) — `profiles/mti_germany.json` (`--profile mti`), one generalised second-profile classify path (OEM prompt byte-identical), letters A light fit / B heavy fit (both targets) / C unclear / E plain trader (review) / D out by core business, widened sector keyword set as a prompt hint (`--keyword-gate` opt-in), `classify --profile mti --rescan` over every record with text incl. Phase I contacted (minus declined, live deal) writing only `klass_mti` / `mti_sector` / `klass_mti_reason` / `mti_keyword_hit` where NULL, `scrape --oem-targets --any-stage` for short-text never-contacted records, dashboard BA-Prep MTI section + Lead-Liste MTI columns (OEM columns hidden), `scripts/m39_fixture_check.py`, `scripts/m39_tag_review.py` (BA12, not run). Spec: `ai/PLAN-M39.md`. | 🟡 Run done 24.11.2026: 2,698 classified (A 371, B 47, C 254, E 131, D 1,895); Roman's review and BA12 tagging open |
| M40 | **Research fact layer, part 1** — deep crawler (`pipeline.py crawl`, robots, sitemaps, keyword buckets, 15 pages / 120,000 chars per domain), Haiku extraction (`extract`, one CLI call per domain, fixed activity vocabulary with verbatim evidence quotes, `prompt_version` m40-v4), deterministic avenue mapping (`avenues`, `profiles/mti_avenues_v2.json`, it_services_general switch, main_flag, MED_IT_HW / DEV_SERVICE / HOSP_IT / DEV_SALES / CLINIC_INFRA / CDMO / LAB / OUT, ITRIS combo flag), all in a new `data/research.db` (pipeline.db untouched); calibration on 30 pilot domains (`scripts/m40_calibration_check.py`). Spec: `ai/PLAN-M40.md`. | 🟡 Pilot done; full list and part 2 (reclassification in the dashboard) open |
| M41 | **Taxonomy review (Phase 2) for review sets** — taxonomy 08.12.2026 columns on `company_records` (`klass_taxo`, `prio_taxo`, `review_decision` long list / enrich / out, `out_reason`, `review_comment`, `taxo_set_by`, `taxo_updated_at`, `review_set`), `ingest-discovery --file <csv> [--set]` (BA tags never overwritten, manual values never overwritten), dashboard Review > Taxonomy (`/#taxonomy`): one firm card, keys 1-8 / Shift+1-4 / l e o / j, website, research and funnel table as toggles, `export-review --set --out` in the funnel workbook's Targets column order. Spec: `ai/PLAN-M41.md`. | 🟡 Built and validated locally 08.12.2026 (DISCOVERY 181 loaded, 115 new scraped); ALLEX-only live patch on Fly 09.12.2026 morning; full deploy with M39-M42 09.12.2026 (this commit), Roman reviews on Fly; PM review open |
| M42 | **Taxonomy v2 in the review view** — two axes (Segment POC/MIT/FIT/DEV/OTH x Role DST/SER/ASM/OEM/CDM, keys 6-0 in that order since 10.12, optional Role 2 with none last, Customer list), prio_v2 from the Role x Segment matrix (`profiles/taxonomy_v2.json`), `ingest-taxo-v2 --csv [--set]` (M40 v2 CSV, v1 mapping fallback, `roman` rows never overwritten), Taxonomy view keys 1-5 / 6-0 / Shift+6-0, export sheet "Taxonomy v2". Spec: `ai/PLAN-M42.md`. | 🟡 Built and validated locally 09.12.2026 (349 rows: 348 CSV, 1 v1); deployed with M41 09.12.2026. Phase 2 round trip: `ingest-vmaster` (vMaster), `export-vmaster --set --out` + `GET /api/export-vmaster` ("Export to vMaster" in the Taxonomy view) in the Phase 2 master's columns (Domain ... Comment, Set by, Set at); `scripts/merge_fly_db.py` merges Fly's live review DB into the local Phase 1 master (Fly-newer wins). 10.12.2026 (Roman): no Prio picker in review (thesis fit now, prio after Enrich); matrix cell shown as "Matrix fit" on the research scale (4 best); red flags open from the card's count; set-by, v1 code and site quotes behind Evidence (r). 10.12.2026 (Roman): Category MTI / Hygiene / Other (`company_records.category`, derived from the segment unless picked; pills on the Segment line, `h` toggles Hygiene; vMaster export column Category; carried by the Fly merge). 10.12.2026 (Roman): the suite login is the actor and the v2 set-by (`chris`, `roman`, `team`; `is_human_set` protects any person's decision from both ingests; `GET /api/me`), suite v2.1.33. 11.12.2026 (Roman): Actionable step on the same Taxonomy screen (funnel bar with all 13 master stages over the website, a stage with a work step opens it, `P2_PHASES` with per-step filters / list / panel / keys; next steps contact data and outreach; Actionable = Enrich firms not yet approached; suggested next step with reasons; Call, Mail, Dig deeper, Out; owner age green 60+, Family tag, phone from register or website; sidecar `review_register.json`); funnel stages = the master's 13 with Reviewed (any outcome) and Actionable by hand only; vMaster export: Out = stage Reviewed + Prio 4 Out, new columns Staff, Revenue (M EUR), Owner, Channel, Next step; suite v2.1.35, not deployed yet. PM review open |
| next (MTI) | Roman's review of M1 / C → enrichment decision; MEDICA / EUDAMED slices under MTI | 📋 Planned |
| M34 | **Briefvorbereitung Kompliment-Logik & Defaults** — K1/K2 phrasing hierarchy in prompt (3-tier K1, 4-tier K2). About-page URL discovery (30+ suffixes in scraper). Category-driven Leistung/Mehrwerte defaults. Export-time compliment generation removed (warns instead). `compliment_guide.md` updated with Flo's verbatim cascade. Addresses BP4. Spec: `ai/PLAN-M34.md`. | ✅ |

---

## Future Integration (Blocked on Other Projects)

| Feature | Blocked on | Status |
|---------|-----------|--------|
| HubSpot sync — pull deal stage, contact, company into pipeline.db | Dealroom project stable + clear handoff point | Blocked |
| Granola sync — pull meeting summaries into deal view | HubSpot sync done first | Blocked |

## Delivered (Previously Deferred)

| Feature | Delivered in |
|---------|-------------|
| Per-record "Export as Serienbrief" button | M17 |
| Full BA batch review workflow (`--approved-only` export) | M17 |
| Compliment guide v2 — Best Practices Excel → compliment_guide.md | M18-session (pre-migration commit df9abcd) |
| Cloud Function email verification (Spamhaus PBL workaround) | M9 post-session (pre-migration commit 1d791b8) |

---

## DX — Developer Experience

| Item | Scope | Priority |
|------|-------|----------|
| DX1 — Hot reload | File watcher on `dashboard_v2.html` that rebuilds `_html_content` cache without full server restart. Eliminates 10s+ restart cycle per template change. | High |
| DX2 — `make dev` one-liner | Script or Makefile that runs `python pipeline.py dashboard --serve --port 8082 --v2` from the right directory. Removes command discovery friction every session. | High |
| DX3 — Changelog automation | Auto-generate `ai/CHANGELOG.md` entries from conventional commit messages (`feat:`, `fix:`) during `/deploy`. | Medium |
| DX4 — Frontend module split | Break `dashboard_v2.html` (4000+ lines) into separate CSS/JS files concatenated at build time. Enables isolated reasoning, better diffs, future testability. | Medium |
| DX5 — Smoke tests | Automated tests: template renders without JS errors, key DOM elements present, API endpoints respond. Catches 80% of regressions without manual clicking. Depends on DX4. | Low (after DX4) |

## Deferred (Nice-to-Have, Not Confirmed)

| Item | Reason deferred |
|------|----------------|
| Gelbe Seiten scraper | WLW + ORBIS sufficient for current scale |
| Dashboard blocker buttons — execute scrape/classify from browser | Risk of uncontrolled API spend; revisit when test coverage improves |
| OffeneRegister.de bulk download | Complexity vs benefit low at <500 A/B companies |
| Google Maps Places API | Lead quality lower than WLW; cost |
| Hunter.io email enrichment | SMTP pattern matching covers ~40%; Hunter $49/mo only for scale |
| A/B double-check (second Claude call) | Token cost; manual C-review covers gap |
| Multi-profile support | Only one client right now |
| SaaS/API layer | Long-term vision only |

---

## Open Issues (Known Bugs / Tech Debt)

Verified against codebase 2026-04-29.

| Issue | Severity | Status |
|-------|----------|--------|
| **Email SMTP verification blocked** — Spamhaus PBL (residential IP), port 25 blocked. Decision: export missing-email list for freelancer instead. | High | Root cause found 15.12.2026 (v2.1.45, not deployed): the check never ran where it can. Nothing on Fly runs `contact_job` (no worker; panel requests were never turned into jobs; the live DB has no `enrich_jobs` table), the 12.12 batch ran off-box where port 25 is refused (IONOS "IP address is block listed"), and even on Fly every Microsoft 365 domain would have read "blocked" (its "5.4.1 Recipient address rejected: Access denied" for an unknown mailbox matched the block words). Fixed in code: 5.4.1 = unknown mailbox; panel requests become jobs (`queue_requests`); a host refused by two mail providers stops ("not possible from this host"). Verified from Fly 15.12 (RCPT only, nothing sent): of 14 call-list domains 9 servers reject a random address and accept the known one, 4 are catch-all, 1 timed out. Open: a trigger on Fly (`fly ssh console -C "python -m src.pipeline.contact_job --db /data/pipeline.db --run --limit N"` by hand, or cron) after deploy |
| **Phase 2 funnel screen** (Roman 11.12.2026) — the approved mock R2 as ALLEX's landing page (Longlist, Enriched, Actionable, CRM; fit rules screen), `contact_log` table and endpoints, `next_step` / `next_step_at`, `contact_research_at` / `_by`, `target_owner` (+ master import), `ebitda_band`, Notes = `manual_note`, website pane through the proxy with back and path. Open: deploy (Roman); the master write-back through the Office server (diff function built, dry run only); Granola call notes; target_owner import on Fly; related firms and register history wait for the register pull | High | Built, tests pass, preview on a Fly copy 11.12; not deployed |
| **Funnel analysis** (Roman 11.12.2026, mock R5) — rail item with the master's KPI counts by stage and a role x segment matrix; `db.import_master` mirrors the master copy into `in_master` / `master_*` (+ records for the 14 master rows ALLEX lacked). Open: run `db.import_master` on Fly with a fresh master copy after deploy (Roman); the master lists werth-systems.com twice (rows 352 and 838), so ALLEX keeps a second record `master-dup838-werth-systems.com` until one master row is deleted | Medium | Built, tests pass, preview on the demo copy 11.12; not deployed |
| **Phase 2 register pull and contact research** (Roman 11.12.2026) — `register_job.py` (cache first, dry run default, hard cap), `contact_job.py` (owner or managing director mail and phone), `enrich_jobs` table, columns `revenue_fy`, `register_status`, `register_json`, `owner_email`, `owner_phone`, `contact_*`. Open: Roman's yes to the credit estimate for the first paid run; the trigger on Fly (supervisord or cron, per-run cap) and the copy of `openregister_cache.db` to `/data` need a deploy; the deeper search (`needs_deeper` jobs) needs an agent runner (claude CLI, not on the Fly image); UI wiring in dashboard_v2 Contact workflow rebuilt 15.12.2026 (v2.1.45, not deployed): whole site with sitemaps and PDFs, mail-link decoders, `find_phone` rules (valid number, cue, full name, nobody between, no switchboard, ids or dates, splits joined numbers), firm mobile and assistant, profile search behind a provider interface (OFF, no key), best route per firm (`contact_route`, panel row Best route), panel requests turned into jobs, relabel script for the earlier "direct" rows (`scripts/relabel_contact_phones.py`, dry run; apply on Roman's go after a backup); it never overwrites a value the 14.12 register rematch wrote last (20 of 48 kept for a check by hand); firms flagged Wrong website (maerz.de) are never researched. Deployed v2.1.45 and relabelled 24 live rows 15.12. v2.1.48 (built, not deployed; v2.1.46 and v2.1.47 are taken by approach-master and phase1-status): runner on Fly (supervisord `contact-job`), `--queue-stage`, address format from an "@domain" search. Open: deploy v2.1.48, the yield check from Fly, a search key (Roman). | High | Built, tests pass, dry run on a Fly copy 11.12; not deployed |
| **`gesellschafter_age` holds a birth year for some firms** — `enrich._parse_owners` / `_resolve_ubo` store `int(date_of_birth[:4])`; the UI reads an age ("J."). Fly copy 11.12: 117 values > 1900, 332 ages. `register_job` writes ages | Medium | Open: fix enrich.py and backfill (age = year now minus birth year) |
| **K1+K2 CLI truncation** — combined prompt too long, ~30% fail rate. K2-only retry works. | Medium | Mitigated (K2-only prompt) |
| **Classifier non-discriminating on thesis** — single-axis target_description, no way to distinguish Installation-Partner vs. Full-Service vs. Specialty. | High | 📋 Addressed by M24 |
| Classifier examples static — dashboard reclassifications don't feed back into few-shot | High | Partially addressed by M24; auto-harvest still open |
| Dedup: approached companies may slip through on domain change | Medium | Mitigated (M12 audit command) |
| No persistent API usage counters / call log | Medium | Open (BP9) |
| Knowledge base TTL (90d scrape, 180d ownership) not tested in production | Low | Open |
| Dashboard iframe: many German SME sites block framing (X-Frame-Options) | Low | Fixed — 4s timer-based fallback + "open in new tab" link (v2.0.2) |
| **`ownership_review_needed` dead end** — 23 records pending review, now actionable via dashboard | High | Fixed (BP1) — three-column review UI, Resolve/Pass/Exclude, Codex-reviewed |
| **`run-all` not implemented** — post-classification pipeline requires 5+ manual commands in sequence | High | Fixed (BP3) — `_run_all_stages()` wired |
| **No readiness stage** — normalize/backfill don't update pipeline_stage, no way to track completion | Medium | Open (BP5) |
| **27 K2 grammar issues** — missing verb detected by normalize but not auto-fixed | Medium | Open (BP7) |
| **PATCH whitelist too broad** — `pipeline_stage`, `is_subsidiary`, `is_pe_backed` writable without server-side transition checks | Medium | Open (Codex C4) |
| **Inline onclick XSS** — `escHtml` doesn't escape single quotes; parent names in `onclick` handlers could break JS or inject | Low | Open (Codex C6, localhost-only) |
| **"majority owner" label misleading** — `_parse_owners` selects largest share, not necessarily >50%; label should say "largest owner" when <50% | Low | Open (Codex C3) |
| **No parent_owners storage** — `_resolve_ubo` finds UBO behind holding company but doesn't store the holding's shareholder list; detail panel can't show multi-level drill-down | Medium | Open (Codex finding 3) |
| **Ownership provenance not tracked** — no DB column distinguishes whether gesellschafter_name came from ORBIS, OpenRegister, impressum, or manual entry | Low | Open (Codex finding 1) |
| **Auswertung counted Prio 1 only for a selected batch** — Funnel/Klassen/Bottlenecks used `getFilteredRows()` (Review queue), so BA9 showed Total 25 instead of 86 and the Prio-2 drop was invisible | High | Fixed 2026-09-21 — `getBatchRows()`; hot-patched on prod (template + process restart), commit on dev, ships with next deploy |
| **Batch funnel showed ingest stages, not the batch process** — Filtered/Scraped/Classified say nothing for a manually assembled batch; the two real steps (OUT in the batch Excel / Duplikat / Excluded, then the manual size/ownership check) and their reasons were only in Drop-Off | Medium | Fixed 2026-09-21 — Auswertung › Funnel with a batch selected = `_computeDropoffBatch` (Zugewiesen → Vorprüfung → Manuelle Prüfung → Freigabe → Versendet) with drop reasons per step from `reclassify_reason`/prio; works for every batch; Drop-Off split the same way |
| **Prod OOM-killed on page loads** (512 MB machine shared by all modules; 5 kills 2026-09-22, browser saves in the gaps lost as 502): every page load built a ~9 MB JSON of all records, 81% of it `scraped_text` the UI never shows beyond 180 chars, half of the rest repeated key names + null fields | High | Fixed 2026-09-22: `scraped_text` cut to `settings.DASHBOARD_SCRAPED_EXCERPT_CHARS` in `_load_data`, null fields dropped in `_payload_json` (page data + `/api/data`); payload 9,1 → 2,8 MB (−70%), page 9,6 → 3,3 MB; hot-patched on prod (settings.py + dashboard.py + restart), on dev for the next deploy. Full text stays in `pipeline.db` for the pipeline stages |
| **Filter-Grund / Ownership not editable in the Lead-Liste** (readonly columns + not in `_WRITEBACK_FIELDS`; the batch "Prio 2" action's `filter_reason` patch was silently dropped by the server for the same reason) | Medium | Fixed 2026-09-23: text areas with blur-save, `filter_reason` + `ownership_reason` whitelisted; hot-patched on prod (template + dashboard.py + restart). Note `filter_pass` is still not whitelisted, so that batch action's `filter_pass: 0` is still dropped |
| **Lead-Liste serves stale `/api/data` after external DB writes** — prio/reason changes made via scripts show only after hard reload | Medium | Open (TICKETS T007 — add `Cache-Control: no-store`) |
| **Lead-Liste prio dropdown lacks `Duplicate`**: Duplicate records render as "Prio 1"; a save would overwrite | Medium | Fixed 2026-09-22: `Duplicate` added to the row prio select (TICKETS T008); on dev, ships with next deploy |
| **Lead-Liste had only a "Prio 2 anzeigen" toggle**: no way to slice the list by prio, MA, region or klass | Medium | Fixed 2026-09-22: multi-select filter toolbar (queue-filter popover component): Batch / Prio (incl. "Prio 2 (alle)", "(leer)") / Klass / Region with facet counts (a list counts what the other filters + search + MA leave over; 0-count options hidden unless ticked) + search for long lists, MA von/bis, "Filter zurücksetzen"; OR within a field, AND across fields; persists per browser (`allex_leads_filters`, arrays); new dimension = one line in `LEADS_FILTER_DEFS`; columns Rechtsform + Reklassifiz. dropped, Name/Prio cells never clipped, "↗" website shortcut after the name; hot-patched on prod 2026-09-22 (template + process restart), on dev for the next deploy |
| **`test_static_badge_not_in_serve_mode` fails on committed template** | Low | Open (TICKETS T009) |
| **5 more pre-existing test failures** (test_export prio_1 a/b, test_export_pdf datum, test_m16 compliment_2 migration, test_normalize compound_city); confirmed on a `git archive HEAD` copy 10.11.2026, unrelated to M37 | Medium | Open |
| **OEM scrape shares the KB scrape cache with the ambulatory scrape** — an ambulatory cache hit (2,500 chars, no production pages) is reused for OEM and vice versa (M37 review L6) | Low | Open (M38) |
| **OEM scrape moved ~900 base records from `ingested` / `scrape_failed` to `scraped` without the ambulatory hard filter** (M37 decision 6); a later ambulatory `classify` would classify them (BA11_src records are excluded from ambulatory filter and classify) | Medium | Open: decide before the next ambulatory classify run |
| **Contact status of source rows whose domain was already in the DB is not carried into `manual_note`** (M37 review L8); checked 10.11.2026: all such rows with a letter / decline status already have `already_approached=1` and a BA | Low | Open |
| **`normalize --dry-run` scrapes live** — `ensure_scrape_for_briefaktion` runs before the dry-run check; 12 batched records were re-scraped on 10.11.2026 before the run was stopped | Medium | Open |
| **`--profile` before the subcommand is ignored** (subparser default overrides it); always `classify --profile oem` | Low | Open |
| **Local DB diverges from Fly prod**: two copies of the Phase 1 master. Rule since 09.12.2026: Roman reviews on Fly, Fly is the truth for review and v2 fields; the local DB is never hand-edited; merge direction Fly -> local (`scripts/merge_fly_db.py`, report then `--apply`), local -> Fly only with a deploy (`fly sftp` put + ALLEX restart, OPERATOR_RUNBOOK section 3) | Medium | Mitigated 09.12.2026 (procedure + script; no automatic sync) |

---

## Shared Access (Co-founder Dashboard)

**Implemented in M32: Fly.io cloud deployment.**

- Dashboard hosted at `https://repuro-suite.fly.dev/allex/` (unified Repuro Suite, Fly.io `fra` region)
- SQLite `pipeline.db` lives on a Fly persistent volume mounted at `/data` inside the container
- Auto-deploys from GitHub `main` branch via `FLY_API_TOKEN` secret
- Sync scripts: `scripts/push-db.sh` (upload local → Fly), `scripts/pull-db.sh` (download Fly → local)
- No LAN requirement — Flo accesses via URL from anywhere
- Pipeline jobs (classify/enrich/backfill) still triggered locally by Roman — cloud is view/edit only until Anthropic API key is available

**Phase 2-only logins (10.12.2026, suite v2.1.34):** logins outside `ALLEX_PHASE1_USERS` (fly.toml, `roman,team`), today Chris, see Review > Taxonomy only. The server sends review-set firms only (Taxonomy fields + GF contact + scraped excerpt) and answers 403 on every Phase 1 endpoint (`dashboard.scope_for`, `PHASE2_FIELDS`, `PHASE2_PATCH_KEYS`, `tests/test_phase2_scope.py`).

**Revisit if**: co-founder needs to run pipeline commands or write back to DB. At that point, consider Turso (hosted SQLite, free tier, HTTP API) — but adds infrastructure overhead.

**Setup time**: ~30 minutes. Path change in settings.py + move files.

---

## Principles for Future Milestones

1. **One milestone = one commit set = one PLAN-M{n}.md**. No batch commits.
2. **DB-first**: all new data goes to pipeline.db. No intermediate CSVs.
3. **Dry-run always**: any command hitting external APIs needs `--dry-run`.
4. **Migration forward-only**: new DB columns via `ALTER TABLE ADD COLUMN` in `ensure_schema()`. Never drop or rename columns.
5. **Deal tracking lives in the Dealroom project** — ALLEX pipeline tracks the approach funnel (sourcing → export → outreach status). Post-send deal stage, financials, and meeting notes are the Dealroom's domain. HubSpot/Granola sync will bridge the two when ready.
6. **MCP tools for HubSpot/Granola** already connected in Claude Code — no new API libraries needed when that sync is scheduled.
