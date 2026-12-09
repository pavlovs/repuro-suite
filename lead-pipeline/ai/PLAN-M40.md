# M40 — Research fact layer, part 1: deep crawl, Haiku extraction with evidence, avenue mapping

**Status:** Part 1 code, tests and docs done; code review REVISE (03.12.2026) applied, see "Review round 1" at the end (current: prompt m40-v4, mapping m40-map-v2, 657 tests; see "Round 2"). Pilot on 30 domains run 03.12.2026 (3 crawls, 5 extraction runs). Not run on the full list (brief: pilot only). Not committed (repo convention does not require it; M39 is also uncommitted in the working tree).
**Template:** `ai/PLAN-M39.md`
**Why:** website text per firm is shallow (median 2,500 chars, 354 of 3,265 empty; M39 caps classifier input at 4,000 chars) and classifications carry no evidence. The list is reclassified into avenues calibrated on the Swiss ITRIS group (device sales, independent device service, IT services) plus medical IT hardware, clinic infrastructure and CDMO. Part 1 builds the fact layer; the avenue mapping is re-runnable without LLM calls.
**Precedent:** M37 / M39 second-profile CLI path (`classify_profile_one`: neutral cwd, `--setting-sources "" --strict-mcp-config --tools "" --no-session-persistence`), `../classifier/scrape.py` (decode and mojibake guard, subpage buckets).

---

## Design decisions

1. **Own DB.** `data/research.db` (`settings.RESEARCH_DB_PATH`, `.env` override, covered by `*.db` in `.gitignore`). M40 never writes `pipeline.db`; the crawl selection reads it with `mode=ro`. Verified: `pipeline.db` sha1 `fdbe4762…` and mtime 25.11.2026 11:32 unchanged after all runs.
2. **Schema** as briefed, plus four additive columns: `crawl_runs.id` and `crawl_runs.final_domain` (redirect target), `profiles.seconds` (call time, for throughput), `activities.quote_verified` (quote found in the model input, a hallucination check), `avenues.prompt_version` (which extraction a mapping row came from).
3. **Crawl politeness.** robots.txt per origin (4xx = allow all; 5xx = disallow all per RFC 9309; Crawl-delay honoured up to 10 s), same registrable domain only (small built-in suffix list, no new dependency), per domain sequential with 0.5 to 1 s random delay, 8 domains in parallel, 15 s timeout, UA `Mozilla/5.0 (compatible; RepuroResearchBot/1.0)`, 300 s deadline per domain. `Accept-Encoding: gzip, deflate` (no brotli, classifier T004).
4. **URL ranking.** Buckets from path segments and anchor text (DE/EN, umlauts normalized): section segments (jobs, news, legal) anywhere in the path win, then the last segment, then the anchor, then the full path. Round robin over buckets with caps (products 3, device_service 3, manufacturing 3, about 2, services 2, references 2, partners 2, news 2, jobs 1, certifications 1, locations 1, industries 1, other 1 and only from homepage links). Max 15 pages including homepage and impressum. Skipped: agb, cookie, login, cart / checkout, search, binaries, foreign-language prefixes (fr, it, es ...), WordPress `__trashed`. Datenschutz is stored as kind only (text NULL). Duplicate page text (soft 404) dropped by hash.
5. **Text.** Own `html_to_text` instead of `clean_html`: title and meta description first, `<main>` when it holds >= 200 chars, otherwise body minus nav / header / footer / aside unless that element wraps most of the page (wild.at nests `<main>` inside `<header>`; `clean_html` gave 784 chars for 15 pages, the new cleaner 38,021). Decode: strict UTF-8 first, then header / meta charset, cp1252, latin-1, with the classifier's ASCII-ratio mojibake guard.
6. **Extraction input.** Pages ordered home, about, products, services, device_service, references, partners, manufacturing, certifications, locations, industries, other, jobs, news, impressum; `### <page_kind> <url>` headers; 24,000 chars shared by water-filling (short pages whole, long pages share the rest); impressum last and capped at 1,500 chars; prompt says impressum feeds legal facts only (LEARNINGS).
7. **One CLI call per domain**, `claude -p --model haiku`, `ANTHROPIC_API_KEY` removed from the env, neutral cwd and the M37 flags. JSON tolerated with fence or prose around it; bad JSON or a CLI error is retried once, then stored as an error row. An auth failure stops the run (exit 1). Output validated: unknown vocabulary dropped and logged, quotes clipped to 25 words, duplicate activities keep the strongest level, segments and CDMO technologies checked against the fixed lists.
8. **Prompt versions.** `m40-v1` = brief as written (pilot baseline). `m40-v2` (current default) adds two generic rules after the v1 pilot: product-category activities (medical IT hardware, carts / mounting, clinic infrastructure, lab, healthcare software) are tagged for own-brand makers too, at the same level; `medtech_oem` segment when medtech manufacturers are named as customers. Both versions stay in research.db (PK includes `prompt_version`).
9. **Avenue mapping** in `profiles/mti_avenues_v1.json` (`m40-map-v1`), code reads it. Brief rules verbatim. Primary rule made explicit: first avenue (brief order) carried by a main activity; else OUT if a main activity is own-brand, consumables, non-medical or OEM supply without medtech OEM customers (`primary_out_activities`); else the first avenue carried by a secondary activity; `oem_authorised_service` always counts as secondary. `combo_count` over MED_IT_HW, DEV_SERVICE, HOSP_IT, DEV_SALES; `itris_like` = combo >= 2.
10. **Resume.** crawl skips domains with an ok crawl in the last 30 days (failed ones are retried); extract skips domains with an error-free profile of the same `prompt_version`; `--refresh` overrides. Re-crawl replaces a domain's pages, never appends.

## Tasks

- T1 `src/research/db.py`: schema, `normalize_domain` (scheme, www, path, e-mail host), `is_real_website` (`*.wlw` out), read-only pipeline.db selection, domains file.
- T2 `src/research/crawl.py`, `pipeline.py crawl [--domains ...] [--domains-file] [--limit] [--workers 8] [--refresh] [--dry-run]`. Default selection: 3,251 distinct real domains of 3,265 records; 13 `*.wlw` skipped (plus 1 e-mail address stored as domain, now normalized to its host).
- T3 `src/research/extract.py`, `pipeline.py extract --model haiku [...]`.
- T4 `src/research/avenues.py`, `pipeline.py avenues [--mapping] [--domains] [--dry-run]`.
- T5 `tests/test_m40_research.py` (69 tests, no network, no CLI).
- T6 `tests/fixtures/m40_calibration.json`, `tests/fixtures/m40_pilot_domains.txt`, `scripts/m40_calibration_check.py` (`--save`, `--compare`).
- Docs: `ai/ARCHITECTURE.md` (M40 section), `ai/ROADMAP.md` (M40 row), `ai/LEARNINGS.md` (3 entries), this plan.

## Acceptance

| # | Item | Result |
|---|---|---|
| A1 | No write to pipeline.db | sha1 and mtime unchanged |
| A2 | Claude only through the CLI, OAuth, haiku, neutral flags | `call_cli`; probe `echo hi \| claude -p --model haiku` ok (6 s) before any live run |
| A3 | `--dry-run` on crawl / extract / avenues; dry crawl creates no DB | tests + runs |
| A4 | Ad-hoc domains, `--domains-file`, resume, `--refresh` | tests + pilot |
| A5 | No OpenRegister or paid calls | every command run with `OPENREGISTER_API_KEY=` ; M40 code has no OpenRegister path |
| A6 | Tests: URL ranking / skip, robots, sitemap, caps, input order and cap, JSON good / fenced / broken / retry, flattening, avenues incl. ties and itris_like | 69 new tests green |
| A7 | Full suite: previous pass count + new, same 6 known failures | 556 -> 625 passed, same 6 failures |

## AI VALIDATION RESULTS

Run 03.12.2026, local `data/research.db`, 30 pilot domains only, `OPENREGISTER_API_KEY` empty.

| Step | Result |
|---|---|
| pytest baseline | 556 passed, 6 failed (test_dashboard static badge, test_export prio_1 a/b, test_export_pdf basic mapping, test_m16 compliment_2 migration, test_normalize compound city) |
| pytest after | 625 passed (69 new), same 6 failed |
| CLI probe | `echo hi \| claude -p --model haiku` with the neutral flags: ok, 6.0 s |
| Crawl run 1 (old cleaner) | 30/30 ok, 354 pages, 1.22 M chars, median 13 pages / 37,033 chars, 350 s wall; exposed wild.at (784 chars) |
| Crawl run 2 (final code, `--refresh`) | **30/30 ok, 0 failed**; 349 pages, 1,151,715 chars; median 12 pages (min 1, max 15) and 32,969 chars per domain (min 874 meierhofer.de, max 120,000 medizinio.de at the domain cap); 310 s wall at 8 workers, cereda-systems.de alone about 5 min (server answers in ~10 s per request). Impressum found on 28 of 30. Page kinds: device_service 40, about 39, news 33, products 32, home 30, datenschutz 29 (kind only), impressum 28, other 27, jobs 25, services 22, partners 19, references 17, manufacturing 16, certifications 12, locations 8, industries 1 |
| Same 30 in pipeline.db | 23 have a record, median `scraped_text` 4,000 chars (cap); the crawl gives ~8x the text |
| Extraction input | median 23,994 chars of the 24,000 cap (most domains fill it) |
| Extract m40-v1 | 30/30 ok, 0 JSON failures, 0 retries; median 27.6 s per call, 123 s wall at 8 workers; quotes verified in input 125/125 |
| Extract m40-v2 run 1 | 30/30 ok, 0 JSON failures; median 30.0 s per call, 123 s wall; quotes verified 127/128 |
| Extract m40-v2 run 2 (`--refresh`) | 30/30 ok, 0 JSON failures; median 28.9 s (max 42.4 s), 117 s wall; quotes verified 127/129 |
| Calibration m40-v1 | primary **21/30**, any-avenue 24/30, also-avenues 7/8 |
| Calibration m40-v2 run 1 | primary **22/30**, any-avenue **26/30**, also-avenues 8/8 |
| Calibration m40-v2 run 2 | primary **22/30**, any-avenue 25/30, also-avenues 7/8 |
| Stability v2 run 1 vs run 2 | primary avenue identical **30/30**; avenue set identical 27/30 (itris.ch lost HOSP_IT, baaske-medical.de lost CDMO and CLINIC_INFRA secondaries, sunlife-online.de gained DEV_SALES); mean Jaccard of main/secondary activities 0.85 |
| Avenues m40-v2 run 2 (30) | primary DEV_SERVICE 8, OUT 7, MED_IT_HW 5, DEV_SALES 3, CDMO 3, CLINIC_INFRA 2, LAB 1, HOSP_IT 1; itris_like 9 |
| Second query | snapshots `data/output/m40_calib_*.json` (Python over research.db rows) match the `avenues` log counts of the same run |

Misses (m40-v2 run 2; quotes verbatim from the sites):
- **itris.ch** (label HOSP_IT, got DEV_SERVICE; HOSP_IT only in run 1): group site; IT arm is generic, `non_medical_business` main "Herstellerunabhängige Wartung und Support für Ihre gesamte IT-Infrastruktur", `multi_vendor_device_service` main "Professionelle Wartung und Instandhaltung für medizinische Geräte aller Hersteller".
- **itris.de** (HOSP_IT, got OUT): the site is generic IT hardware maintenance, `non_medical_business` main "Seit fast 40 Jahren liefert die ITRIS Group hochwertige, herstellerunabhängige Wartungs- und Supportleistungen für IT-Hardware." The label and the vocabulary disagree: `hospital_it_services` is defined as IT for healthcare; ITRIS's IT services are not healthcare-specific on its own site.
- **meierhofer.de** (HOSP_IT, got OUT): parked registrar page ("Domain im Kundenauftrag registriert"), `text_quality` parked. Wrong domain in the list; not crawled further (pilot scope).
- **bispingmed.de** (OUT, got DEV_SALES): site states `distribution_third_party_devices` main "Seit dem 1. November 2019 haben wir den Vertrieb und Kundenservice für die Kimal GmbH in Deutschland übernommen"; own manufacturing only secondary. Evidence contradicts the label.
- **sunlife-online.de** (OUT, got CDMO): `contract_manufacturing_for_oems` main "We offer competence and many years of experience in production and launching the following product categories:" (food supplements, OTC, cosmetics) next to `non_medical_business` main. The vocabulary item is not restricted to medtech.
- Any-avenue only: **promedia-med.de** (DEV_SALES label, DEV_SERVICE primary by tie order, both main), **dehas.de** (CDMO label; OUT: own-brand main, `oem_odm_supply` secondary "Individuelle Medizintechnik von DEHAS: OEM, ODM und Auftragsentwicklung ..."), **ondal.de** (CLINIC_INFRA label; MED_IT_HW wins the tie, `poc_carts_mounting` main "Ihr zuverlässiger Partner für Tragesysteme bis zu 1000 kg.").
- v1 -> v2 fixed: witeg.de (v1 `non_medical_business` -> v2 LAB), dr-mach.de (v1 OUT -> v2 CLINIC_INFRA); v2 introduced sunlife-online.de CDMO (run 1 and 2).

**Throughput estimate, full list (3,251 domains):** crawl about 10 s wall per domain at 8 workers (30 in 310 s, dominated by slow hosts) -> about 9 h at 8 workers, about 5 h at 16 (per-domain politeness unchanged; dead domains fail fast, so likely less). Extraction about 4 s wall per domain at 8 workers (30 in 117 to 123 s) -> about 3.5 h for ~3,000 domains with text. Total about 12 h at 8 workers. Not measured at scale; M39 saw CLI timeouts over long runs.

## Open issues

1. Label vs vocabulary for ITRIS IT (itris.ch, itris.de): either add a generic `it_services_non_medical` activity and map it into HOSP_IT for ITRIS-like combos, or relabel. Business decision for Roman.
2. `contract_manufacturing_for_oems` should say "for medical device / medtech OEMs" (prompt m40-v3), or the mapping should need a medical signal for CDMO (sunlife).
3. Tie order MED_IT_HW before CLINIC_INFRA sends Ondal to MED_IT_HW; promedia's DEV_SERVICE before DEV_SALES. Mapping-only change if wanted (no LLM).
4. meierhofer.de is parked; the real site is not in the pilot list. Wrong domains in pipeline.db will surface as `text_quality` parked / not_a_company_site.
5. Run-to-run variance on secondaries (3 of 30 avenue sets changed); primaries were stable. Consider majority of 2 runs only for itris_like decisions.
6. Hosts with ~10 s per response (cereda) set the wall time; the 300 s domain deadline caps them.
7. Part 2: dashboard / reclassification on top of `avenues`, and the full-list run.

## Code review

`code-reviewer` (context-free, 03.12.2026): **REVISE**. All must-fix and should-fix items applied (review round 1 below). Re-review and `/review-milestone` still open.

## Review round 1 (03.12.2026)

Fixes (file:line after the change):
1. Impressum dropped at the domain cap: content pages share `domain_max_chars` minus a 5,000-char impressum reserve (`crawl.py:971`, `CrawlConfig.impressum_max_chars`). Test: 7 pages of 20k at default caps keep the impressum.
2. Auth failure then `CancelledError`: cancelled futures skipped, executor shut down with `cancel_futures=True` (`extract.py:737`, `:766`). Test: 6 domains, slow failing fake CLI, clean `auth_error`.
3. Failed `--refresh` wiped a good profile: failures go to new table `extract_errors` (`db.py:65`, `extract.py:564-585`); a good row of the same prompt_version and its activities stay; first-time failures still write an error row so resume retries. `avenues` removes rows of domains without a good profile (`avenues.py:287-300`).
4. Off-site homepage redirect: stops with `redirect_offsite` (final_domain kept, earlier pages dropped, `crawl.py:899`, `:1042`); same second-level label on another TLD is crawled and flagged `redirect_tld` (`crawl.py:351`).
5. robots.txt: 2xx/3xx body decoded with `errors="replace"` from the raw bytes (new `FetchResult.raw`), 401/403 disallow all (`crawl.py:838`).
6. In-site redirect target checked against robots (`crawl.py:1011`).
7. `call_cli` argv / cwd / env tested with a patched `subprocess.run`; `extract --model` limited to haiku / sonnet (`settings.RESEARCH_EXTRACT_MODELS`, argparse choices, `extract.py:657`).
8. Skip keywords match whole tokens (`crawl.py:376`): `standort-kassel` is crawlable, `kasse` is skipped.
9. Response bodies streamed and capped at 5 MB (`crawl.py:583`, `:690`).
10. `avenues` never creates the DB (`avenues.py:229`).
11. Calibration script reads `--compare` before `--save`, writes via temp file + `os.replace` (`m40_calibration_check.py:236-241`).
12. Quotes verified against non-impressum blocks only; `activities.evidence_impressum` flags impressum evidence and the mapping ignores those activities (`extract.py:322`, `:395`; `db.py` migration adds the column).

Coordinator decisions:
- A/B: prompt **m40-v3**: `contract_manufacturing_for_oems` only for makers of medical devices, components or diagnostics (supplements, cosmetics, pharma, non-medical goods -> `non_medical_business`); new activity `it_services_general`; the prompt states IT hardware / infrastructure maintenance is never `multi_vendor_device_service`.
- B: mapping **m40-map-v2** (`profiles/mti_avenues_v2.json`, v1 kept): `conditional_activities` switch for `it_services_general` -> HOSP_IT, values `healthcare_customers_only` (default: hospital or mvz_practice segment at main / secondary) / `always` / `never`; otherwise tag `IT_GENERAL` (row, not an avenue) and primary OUT (`it_services_general` in `primary_out_activities`).
- C: `avenues.main_flag` on every avenue carried by a main activity; primary stays the tie-order pick.
- D: fixture: bispingmed.de relabelled DEV_SALES; meierhofer.de (parked) replaced by meierhofer.com, crawled once and confirmed: impressum "Meierhofer AG ... Einsteinring 30 85609 Aschheim", homepage "führenden Software-Anbietern für Krankenhäuser, Kliniken und Spitälern im DACH-Raum" (Aschheim is the Munich-Dornach business park). Pilot domains file updated.

Tests: 625 -> **654 passed** (29 new in `tests/test_m40_review.py`, 1 expectation in `tests/test_m40_research.py` updated for the new `main_flag` column), same 6 pre-existing failures.

Pilot after the fixes (30 domains, `OPENREGISTER_API_KEY` empty, pipeline.db sha1 unchanged):

| Step | Result |
|---|---|
| Crawl run 3 (`--refresh`, final crawler) | 30/30 ok, 0 redirect_offsite / redirect_tld; 358 pages, 1,195,302 chars, median 12 pages / 36,505 chars, 390 s wall. Impressum on 29 of 30 (cereda-systems.de hit the 300 s domain deadline before its impressum slot) |
| Extract m40-v3 run 1 | 30/30 ok, 0 JSON failures, median 29.4 s per call, 134 s wall, quotes verified 129/129, 0 impressum-evidenced activities |
| Extract m40-v3 run 2 (`--refresh`) | 30/30 ok, 0 JSON failures, median 30.1 s, 129 s wall, quotes verified 137/137 |
| Calibration run 1 | primary **25/30**, any-avenue **29/30**, label among the main avenues 27/30 |
| Calibration run 2 | primary **24/30**, any-avenue **29/30**, label among the main avenues 27/30 |
| Stability run 1 vs 2 | primary same **29/30** (medizinio.de DEV_SALES -> HOSP_IT: `healthcare_software` secondary -> main); avenue set same 24/30; mean main/secondary activity Jaccard 0.78 |

Misses m40-v3 (run 2, quotes verbatim):
- itris.de (HOSP_IT, got OUT, both runs): `it_services_general` main "Seit fast 40 Jahren liefert die ITRIS Group hochwertige, herstellerunabhängige Wartungs- und Supportleistungen für IT-Hardware."; segment only `industry_non_medical`, so under the default switch it is IT_GENERAL / OUT.
- itris.ch (HOSP_IT, got DEV_SERVICE primary, HOSP_IT main avenue): `it_services_general` main "Herstellerunabhängige Wartung und Support für Ihre gesamte IT-Infrastruktur", `multi_vendor_device_service` main "Professionelle Wartung und Instandhaltung für medizinische Geräte aller Hersteller"; DEV_SERVICE wins the tie order.
- promedia-med.de (DEV_SALES, got DEV_SERVICE): `multi_vendor_device_service` main "Reparatur medizintechn. Geräte aller führenden Hersteller, inkl. Endkontrolle."; device sales only secondary in run 2 ("aktuelle medizintechnische Geräte führender Hersteller"), main in run 1.
- dehas.de (CDMO, got OUT, both runs): `own_brand_medical_devices` main "DEHAS entwickelt und produziert Medizintechnik für Notfallmedizin, Krankenhaus und Luftfahrt.", `oem_odm_supply` secondary "OEM · ODM · Auftragsentwicklung" without a medtech_oem segment.
- ondal.de (CLINIC_INFRA, got MED_IT_HW primary; CLINIC_INFRA and CDMO also main avenues): tie order.
- medizinio.de (run 2 only, DEV_SALES, got HOSP_IT; DEV_SALES main avenue): `healthcare_software` main "Von Ultraschallgeräten und Praxissoftware bis hin zu Finanzierungs- und Beratungsleistungen."
- Fixed vs v2: sunlife-online.de now OUT (contract manufacturing of supplements -> non_medical), bispingmed.de and meierhofer.com hit.

itris.ch / itris.de under the three switch values (mapping only, no LLM calls; v3 run 1 / run 2 activities):

| Domain, run | Segments (main/secondary) | healthcare_customers_only | always | never |
|---|---|---|---|---|
| itris.ch run 1 | hospital, mvz_practice, care_home (main) | DEV_SERVICE; mains DEV_SERVICE + HOSP_IT; itris_like | same | DEV_SERVICE; HOSP_IT dropped, tag IT_GENERAL; itris_like (DEV_SERVICE + DEV_SALES) |
| itris.ch run 2 | industry_non_medical (main); hospital, mvz_practice, care_home (secondary) | same as run 1 | same | same as run 1 |
| itris.de run 1 | industry_non_medical | OUT, tag IT_GENERAL, DEV_SERVICE secondary (from `oem_authorised_service` for IT vendors) | HOSP_IT primary, itris_like (HOSP_IT + DEV_SERVICE) | OUT, tag IT_GENERAL |
| itris.de run 2 | industry_non_medical | OUT, tag IT_GENERAL | HOSP_IT primary, not itris_like | OUT, tag IT_GENERAL |

Reading: the switch decides itris.de alone; itris.ch gets HOSP_IT under the default only because its hospital segment comes from the group's medical arm (the switch cannot tell which activity a segment belongs to).

Open after round 1:
1. Roman: switch value for `it_services_general` (JSON only).
2. `oem_authorised_service` is not restricted to medical manufacturers: itris.de run 1 got DEV_SERVICE from "autorisierten Service-Partner führender IT-Hersteller" (prompt m40-v4 candidate).
3. Tie order (ondal, itris.ch, promedia) is now visible through `main_flag`; changing it is mapping-only.
4. Secondary-level variance: 6 of 30 avenue sets changed between the two v3 runs (primary 29/30 stable).
5. dehas.de: OEM/ODM supply without a named medtech customer maps to OUT by design.
6. Slow hosts (cereda) hit the 300 s deadline before the impressum slot; the impressum could be fetched first.
7. Re-review by `code-reviewer`, then `/review-milestone`.

## Round 2 (03.12.2026): Roman's decision and m40-v4

Roman: the switch stays `healthcare_customers_only`; full run approved for tonight after this change and a re-review (not started here).

Changes:
- Prompt **m40-v4** (`src/research/extract.py:40`, `src/config/settings.py:76-79`): only the vocabulary line of `oem_authorised_service` changed. It now counts only for manufacturers of medical devices, and authorised service for makers of IT hardware, office or industrial equipment is `it_services_general`. The rest of the prompt is identical to v3.
- Crawl (`src/research/crawl.py:992-996`): the impressum is fetched right after the homepage and is exempt from the domain deadline. It is still stored as kind `impressum` and still capped by the reserve.
- Tests: 3 new (impressum is the second page fetch, deadline keeps the impressum, v4 prompt line) -> **657 passed**, same 6 pre-existing failures.

Pilot (v3 crawl pages, only cereda-systems.de recrawled: 11 pages, 21,653 chars, impressum 3,140 chars, which v3 had lost to the deadline):

| Step | Result |
|---|---|
| Extract m40-v4 | 30/30 ok, 0 JSON failures, median 35.8 s per call, 156 s wall at 8 workers, quotes verified 123/124 |
| Avenues m40-map-v2 | primary DEV_SERVICE 8, OUT 7, MED_IT_HW 5, DEV_SALES 3, CLINIC_INFRA 2, HOSP_IT 2, CDMO 2, LAB 1; IT_GENERAL tag 1; itris_like 8 |
| Calibration | primary **25/30**, any-avenue **29/30**, label among the main avenues **28/30** (v3 run 2: 24, 29, 27) |
| vs v3 run 2 | primary same 29/30 (medizinio.de back to DEV_SALES); avenue set same 25/30; Jaccard 0.78 |

- itris.de: OUT, tag IT_GENERAL, no other avenue. It has `it_services_general` and `non_medical_business` as main activities and no `oem_authorised_service` any more (v3 run 1 had DEV_SERVICE from IT-vendor service).
- itris.ch: primary DEV_SERVICE, main avenues DEV_SERVICE + HOSP_IT, itris_like. HOSP_IT comes through the switch via the group's hospital and MVZ segments.
- Remaining misses: itris.de (label HOSP_IT); itris.ch, promedia-med.de and ondal.de (tie order, the label is among the main avenues); dehas.de (OEM/ODM supply without a named medtech customer).

## Round 3 (03.12.2026): hardening before the full run

No prompt change (still m40-v4), no new LLM calls except the smoke run below.
- CLI call (`src/research/extract.py:262-335`): `Popen` with `CREATE_NEW_PROCESS_GROUP`; on timeout `taskkill /T /F /PID` (claude.CMD leaves node.exe otherwise), then `communicate(timeout=10)`. Fatal hints checked on stdout and stderr: auth plus "usage limit", "rate limit", "limit reached", "authentication_error", "overloaded"; exit 0 with only such a notice is fatal too. The run stops after 20 consecutive CLI failures (`MAX_CONSECUTIVE_CLI_FAILURES`, `:257`, log line "STOPPING extract run", `:824`).
- Each worker reads its own pages (`extract.py:785`); the raw answer is dropped after the save. Stats: `retried` and `retried_by_cause` replace `json_failures_first_attempt` (`:845`).
- Crawl: a request is cut after 30 s total and counted as a timeout (`crawl.py:583`, `:705`). This covers robots, homepage, sitemap and page fetches, which all go through `HttpFetcher`. If `save_crawl` fails, the failing domain is logged, the queue is cancelled and the pool shuts down (`:1205-1223`). Page text is dropped after the save; the stats come from `CrawlSummary` (`:791`). Impressum chars are no longer counted against the content cap (`content_total`, `:988`).
- `pipeline.py:397` help names mapping v2.
- `.env`: one line appended, `RESEARCH_DB_PATH=C:\Users\X1\Documents\CLAUDE_COWORK\repuro-data\research.db`; the first 30 lines are byte-identical (sha1 checked). The pilot DB was copied there with the SQLite backup API. Row counts are equal (pages 389, crawl_runs 92, profiles 120, activities 515, avenues 122) and integrity is ok. The original `data/research.db` is kept.
- Tests: 668 passed (11 new; the Popen argv / env test replaces the earlier subprocess.run one; 6 fatal-hint cases, non-fatal error, timeout kill, 20-failure stop, total request cap, save failure stops the pool, reserve not counted twice), same 6 pre-existing failures.
- Smoke (new DB, `--refresh`, itris.ch, acl.de, hermed.de): crawl 3/3 ok, 32 pages in 40 s; extract 3/3 ok, 0 retries, 16/16 quotes verified; avenues: primary DEV_SERVICE 2 (itris.ch, hermed.de), MED_IT_HW 1 (acl.de).
- Full-selection dry runs: crawl 3,252 selected, 13 `*.wlw` skipped, 23 recently crawled, **3,229 to crawl**. Extract: 31 domains have pages today, 1 to extract (meierhofer.de, the parked domain kept from the first pilot); the real extract selection exists only after the crawl.
