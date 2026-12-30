# Architecture — Repuro Lead Generation Pipeline

## System Overview

Industry-agnostic lead generation engine. All behavior is driven by a **profile JSON file** that defines the search terms, filter rules, classification criteria, and export format for a given industry/client. The same pipeline code handles any industry.

Linear pipeline: each stage reads from and writes to `data/pipeline.db` (SQLite). Final output goes to `data/output/`. Pipeline state is tracked via `pipeline_stage` column — every command is idempotent and skips already-processed records. Expensive fetches (web scraping, ownership API calls) are cached in a separate **SQLite knowledge base** so they are never repeated.

```
INDUSTRY PROFILE (config)
    profiles/medtech_germany.json       ← drives all pipeline behavior
    profiles/[future_industry].json

    Profile optionally defines supplementary_sources (profile-specific legacy data):
      type: "excel_sheets"
      path: "data/input/260319_Repuro_Medtech_Targets_v3_claude.xlsx"
      ingest_sheets: ["ORBIS_search", "MASTER_Cleaning"]
      dedup_sheets: ["Serienbriefe", "Grande follow-up"]   ← already-approached

KNOWLEDGE BASE (persistent cache)
    data/knowledge_base.db              ← SQLite, never deleted between runs
    Tables: domain_cache, ownership_cache, documents
    → Before any HTTP/API call: check cache first
    → After any HTTP/API call: write result to cache
    → Benefit: scrape once, classify free; never pay OpenRegister twice for same domain

         │
         ▼
    [M2] DISCOVERY SCRAPER
    src/pipeline/wlw_scraper.py
    → Scrapes wer-liefert-was.de with profile.discovery.wlw_search_terms
    → Checks knowledge_base domain_cache before fetching
    → Extracts: name, domain, city, region, phone, description
    → Future sources: Gelbe Seiten, OffeneRegister bulk, Google Maps Places
    → Writes: data/staging/00_discovered.csv

         │
         ▼
    [M3] INGEST (normalize + dedup)
    src/pipeline/ingest.py
    → Loads 00_discovered.csv
    → If profile has supplementary_sources: loads those too
      (medtech: ORBIS_search header=row0, MASTER_Cleaning header=row7)
      ORBIS note: multiple rows per company (merged cells) — dedup by domain col
      ORBIS note: already contains GF birthday (Excel serial), ownership %, CSH data
    → Deduplicates against profile.supplementary_sources.dedup_sheets
      (medtech: Serienbriefe + Grande follow-up = 454 already-approached domains)
    → Normalizes all to CompanyRecord schema
    → Städte-Regionen-Matching sheet (708 cities) loaded for city→region lookup
    → Writes: pipeline.db (pipeline_stage='ingested')

         │
         ▼
    [M4] FILTER (pre-qualification)
    src/pipeline/filter.py
    → Applies profile.filters: dental keywords, NACE exclusions, size bounds, foreign
    → Tags: filter_pass=True/False + filter_reason
    → Writes: pipeline.db (pipeline_stage='filtered')

         │
         ▼
    [M5] SCRAPE
    src/pipeline/scrape.py
    → For each domain: check knowledge_base.domain_cache first (TTL: 90 days)
    → Cache hit → use stored text, no HTTP call
    → Cache miss → fetch homepage + /leistungen + /service + /produkte + /ueber-uns
    → Stores result in knowledge_base.domain_cache
    → Writes scraped_text to pipeline.db (no staging CSV)
    → Also fetches /impressum (M21): stored in knowledge_base.documents (doc_type="impressum")
      Impressum is stored SEPARATELY from scraped_text — never mixed into classification input

         │
         ▼
    [M6] CLASSIFY (AI)
    src/pipeline/classify.py
    → Pre-filter 1 (free): _is_obvious_d() keyword check → auto-D, no Claude call
    → Pre-filter 2 (free): _normalize_company_name() + name index → copy klass from
      already-classified company with same name (different domain/source) → no Claude call
    → Remaining: Claude CLI subprocess (--via-cli, OAuth) or claude-haiku-4-5 API
    → Few-shot examples from profile.classification.examples (2×A, 1×B, 1×D)
    → Output: klass, services_score, ssb_flag, service_flag, distributor_flag,
              leistung_text, reason_code, reasoning
    → Writes result to pipeline.db (pipeline_stage → 'classified')

         │
         ▼
    [M7] ENRICH — Ownership (A/B only)
    src/pipeline/enrich.py
    → CRITICAL: Only called for klass A or B. Never C/D/E. Never realtime=true.
    → Step 0 (free): ORBIS data already in DB (gesellschafter_share_pct not null) — skip API
    → Step 1 (free): OffeneRegister SQL API (db.offeneregister.de)
      → GF name lookup by HRB number — data from 2019, GF name only (no ownership %)
    → Step 2 (paid): OpenRegister.de REST API — 11 credits per company
      → Call 1: GET /v1/autocomplete/company?query={full_name} → 1 credit → company_id
        Match: prefer HRB match, else first active GmbH/UG/AG/KG result
      → Call 2: GET /v1/company/{company_id}/owners → 10 credits → shareholders
        Never use realtime=true (costs extra 10 credits, not needed)
      → Check knowledge_base.ownership_cache first (never pay twice for same domain)
    → Autocomplete waterfall (main targets — has domain, scraped text, impressum):
      W1. full_name as-is
      W2. core name (legal form stripped)
      W3. HRB extracted from scraped text or impressum → retry W1+W2 with HRB filter
      W4. query by HRB number alone
    → Name validation gate: reject autocomplete results where company name doesn't match query
      (prevents false matches, e.g. "Clavaro" returning "DiBuMa Invest GmbH")
    → HRB cross-verification: compare website HRB with OpenRegister company_id register_number
    → Impressum fallback: extract owner/GF from /impressum when API returns no owners (404)
    → UBO resolution for corporate parent owners (_resolve_ubo):
      W1. full holding name as-is
      W2. hyphen/space variant (toggle hyphens↔spaces in compound core)
      W3. core name only (legal form stripped)
      Then: if _parse_owners returns legal entity majority (self-reference, holdco), fallback
      scans raw owners list for largest natural person (handles dispersed ownership)
    → Stage outcomes:
      ownership_enriched      — natural person owner confirmed, OR blocklist-confirmed subsidiary
      ownership_review_needed — legal person owner not on blocklist, or no OpenRegister match
    → Corporate owners blocklist: src/config/corporate_owners_blocklist.json
      Legal person majority owner not on blocklist → manual review, NOT auto-blocked
    → Dashboard Resolve Parent flow:
      POST /api/resolve-parent/{domain} with {"parent_name": "..."} → runs _resolve_ubo
      On success: writes UBO name to record, advances to ownership_enriched
      On failure: returns tried_queries list; UI shows editable field for manual name correction
    → Data completeness on review paths:
      ORBIS corporate-owner unresolved path: writes all_gesellschafter JSON with at least
      the ORBIS owner snapshot (name, type=legal_person, pct) — ensures Investigation column
      is never empty for these records
      OpenRegister no-match path: ownership_reason includes searched company name
      (e.g. "no match for 'AIVIMED GmbH'") for traceability

         │
         ▼
    [M8] OWNERSHIP HARD GATE
    src/pipeline/enrich.py (apply_ownership_gate)
    → Processes pipeline_stage='ownership_enriched' only
    → Skips 'ownership_review_needed' — manual review required first
    → is_subsidiary=True → klass=S, reason="subsidiary — confirmed corporate parent"
    → is_pe_backed=True → klass=S, reason="PE-backed — confirmed fund ownership"
    → is_subsidiary=NULL AND share_pct >= 75% → klass=S (conservative: unknown owner, high %)
    → is_subsidiary=False (natural person confirmed) → always passes regardless of share_pct
    → klass=S NOT klass=D: S is ownership-excluded, D is content no-fit. Roman reviews S manually.
    → Passing records → pipeline_stage='ownership_gated'

         │
         ▼
    [M9] ENRICH — Email (A/B only)
    src/pipeline/enrich.py (enrich_email_batch)
    → Input: pipeline_stage IN ('ownership_gated', 'ownership_enriched', 'classified'),
             klass IN ('A','B'), gf_email IS NULL OR ''
    → SMTP candidate testing from owner name (gesellschafter_name) only
      Build 8 candidates: f.l@, f0.l@, l@, f@, fl@, f0l@, f.l0@, f0.l0@
      Umlaut normalisation before candidate generation (ä→ae, ö→oe, ü→ue, ß→ss)
      SMTP-verify each via DNS MX + RCPT TO port 25 (no API, no cost)
      Catch-all detection: multiple candidates pass → use first (f.l@), log flag
    → ⚠️ KNOWN ISSUE: SMTP port 25 blocked from residential IP (Spamhaus PBL).
      Email enrichment outsourced to freelancer via export list.
    → No impressum scraping — impressum only gives company emails (info@/gf@), not personal
    → If no candidate passes: gf_email=NULL, still advances to email_enriched
    → ⚠️ KNOWN ISSUE: Does NOT pick up 'ownership_review_needed' records — those are stuck
      until manually resolved in dashboard, and even then don't re-enter this stage.
    → owner_name enriched from gesellschafter_name if owner_name currently empty
    → anrede derived from owner first name (German name heuristic, ~85% accuracy)
    → salutation constructed: "Sehr geehrte[r] [Herr/Frau] [Nachname]"
    → ORBIS anrede never overwritten
    → Advances to pipeline_stage='email_enriched'

    [M21] ENRICH — GF from Impressum (A/B only, separate command)
    src/pipeline/enrich.py (enrich_gf_cmd)
    → Command: python pipeline.py enrich-gf [--dry-run] [--limit N]
    → Input: A/B records with already_approached=0 AND (gf_name IS NULL OR gf_name='')
    → Reads /impressum from knowledge_base.documents (doc_type="impressum")
    → Fetches /impressum if not in KB (same HTTP client, polite delay)
    → Regex extraction: Geschäftsführer/Inhaber/Vertreten-durch patterns → gf_name
    → Claude CLI fallback if regex finds nothing (impressum text as stdin)
    → Writes: gf_name, impressum_address (display-only), gf_email (only if currently empty)
    → gf_name is NOT auto-filled into owner_name — surfaced in dashboard for manual decision

         │
         ▼
    [M10] EXPORT → Serienbriefe
    src/pipeline/export.py
    → Generates compliments for A/B records without one (claude CLI via stdin)
    → Maps fields to 36-column schema derived from Word template
      (251111_Repuro_MedTech_Brief_Updated_vF.docx, 19 merge fields confirmed)
      Groups: identity/analytics (9) | Word merge fields (19) | contact (2) | outreach tracking (6)
    → "Region" column uses region_prep (letter form, e.g. "im Allgäu") not bare region name
    → --approved-only flag: only exports records with approved_for_sendout=1 (M17 gate)
    → Never exports: already_approached=True, klass=D/S, filter_pass=False, stage=ingested
    → Runs ensure_schema() to migrate outreach tracking cols if DB is older
    → Writes: data/output/serienbriefe_new_batch_YYYYMMDD.xlsx

         │
         ▼
    [M22] EXPORT → PDF Letters
    src/pipeline/export_pdf.py
    → Reads same records as Excel export via shared _fetch_exportable_records()
    → Parses letter_template.html (BeautifulSoup) into typed LetterBlocks
    → [M23] Completeness gate: check_record_completeness() on 10 REQUIRED_LETTER_FIELDS
      → Incomplete records skipped (not blocked), logged with specific missing fields
    → Pre-render overflow check: estimate_letter_height() → ERROR if any letter > 261mm
    → Renders with fpdf2 (RepuroLetterPDF subclass): logo + sender from sender.json
    → Font: Arial TTF from Windows system fonts (copied to data/fonts/ on first use)
    → One letter per A4 page, single output PDF
    → CLI: python pipeline.py export-pdf [--approved-only] [--dry-run]
    → Dashboard: POST /api/export-pdf → PDF blob download
    → Writes: data/output/serienbriefe_YYYYMMDD.pdf
    
    [M23] AI TEXT POST-PROCESSING (applied at all generation points)
    src/pipeline/normalize.py — restore_umlauts_german(), fix_compliment_text()
    → Umlaut restoration: ~80-word allowlist for common German words (Prüfung, Röntgen, für, etc.)
    → Compliment grammar: strip duplicate prefixes (Besonders/Auch), trailing periods, warn missing verb
    → Applied in: normalize_cmd() step 9b, export._parse_compliment_json(), backfill._parse_json_response()

         │
         ▼
    [M11–M29] DASHBOARD
    src/pipeline/dashboard.py + src/pipeline/templates/dashboard_v2.html
    → Server mode (--serve, default): stdlib HTTP server on localhost:8080
    → Static mode: self-contained HTML with embedded JSON
    → v1 rollback via --v1 flag (frozen 5-tab console)
    → REST endpoints: GET /api/data, PATCH /api/company/{domain}?actor=,
      POST /api/compliment/{domain}, POST /api/ingest-domain, POST /api/export-pdf,
      POST /api/re-enrich/{domain}, POST /api/resolve-parent/{domain},
      GET /api/activity (stub until M27)
    → _WRITEBACK_FIELDS frozenset is the security whitelist — fields not listed are silently
      dropped. Any new editable field MUST be added here.
    → v2 navigation: Review mode (BA-Prep, Lead-Liste, Drop-off, Aenderungslog) +
      Auswertung mode (Funnel, Cohorts, Klassen, Bottlenecks — placeholders until M30)
    → BA-Prep: per-record editor with queue sidebar, filter chips (Fehlend/Pruefen/
      Gesellschafter), "Was fehlt" checklist (4 groups), unified ownership block with
      Resolve/Pass/Exclude, letter preview, website iframe
    → Ownership review integrated into record editor (M28/M29):
      Unified block with status chip, owner chips, Resolve/Pass/Exclude buttons.
      isExportEligible() gate: all required fields filled + approved_for_sendout=1.
      Known limitation: all_gesellschafter stores direct shareholders only. UBO chain
      behind holdings stored in ownership_reason text, not structured field.
    → Writes: data/output/dashboard_{date}.html (static mode)
```

---

## HTTP Layer (`src/utils/web.py`)

`fetch_with_retry` and `extract_page_text` — all scraping goes through here.

**Key design decisions (as implemented):**

- **Persistent httpx clients**: Two module-level `httpx.Client` instances reuse TCP connections across multi-page scrapes of the same domain. `_client` (SSL verify on) tried first; `_client_noverify` (SSL verify off) used as fallback for broken/expired certs.
- **Split timeout**: `connect=6s, read=20s` — old Apache servers on German shared hosting (Strato, 1&1) connect fast but are slow to send response body. Flat `timeout=10` was causing false failures.
- **SSL partial chain**: `ssl.VERIFY_X509_PARTIAL_CHAIN` set on the SSL context (Python 3.10+) — resolves `"unable to get local issuer certificate"` errors common on German SME hosts with intermediate CAs.
- **DNS failure fast-exit**: Keywords like `"getaddrinfo"`, `"NXDOMAIN"` detected and treated as permanent failures — no retry, mark as `scrape_failed` immediately.
- **HTTPS-only**: Always tries `https://` — no HTTP fallback (irrelevant for business websites, adds complexity).
- **`extract_page_text(domain)`**: Fetches homepage + `/leistungen` + `/service` + `/produkte` + `/ueber-uns`. Combines and truncates to `max_chars=2500`. Returns empty string on total failure (no exception raised to caller).
- **`fetch_impressum_text(domain)`** (M21): Fetches `/impressum` (+ `.html`, `.php`, `/de/impressum` variants). Returns text or `""`. Stored in `knowledge_base.documents`, never in `scraped_text`.

---

## Knowledge Base (SQLite)

`data/knowledge_base.db` — persistent across all pipeline runs and profiles.

```sql
CREATE TABLE domain_cache (
    domain          TEXT PRIMARY KEY,
    scraped_text    TEXT,
    scraped_at      TIMESTAMP,
    http_status     INTEGER,
    source_urls     TEXT    -- JSON array of URLs fetched
);

CREATE TABLE ownership_cache (
    domain                  TEXT PRIMARY KEY,
    hrb_number              TEXT,
    gesellschafter_name     TEXT,
    gesellschafter_share_pct REAL,
    gesellschafter_age      INTEGER,
    is_subsidiary           INTEGER,    -- 0/1/NULL
    is_pe_backed            INTEGER,    -- 0/1/NULL
    gf_name                 TEXT,
    source                  TEXT,       -- "orbis"/"offeneregister"/"openregister"
    raw_response            TEXT,       -- full JSON for future re-parsing
    fetched_at              TIMESTAMP
);

CREATE TABLE documents (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    domain      TEXT,
    hrb_number  TEXT,
    doc_type    TEXT,       -- "impressum", "handelsregister_excerpt"
    content     TEXT,
    fetched_at  TIMESTAMP
);
```

`src/utils/knowledge_base.py` wraps all DB access:
- `get_scraped_text(domain, max_age_days=90) -> Optional[str]`
- `save_scraped_text(domain, text, status, urls)`
- `get_ownership(domain) -> Optional[dict]`
- `save_ownership(domain, data, source)`
- `get_document(domain, doc_type) -> Optional[str]`
- `save_document(domain, hrb, doc_type, content)`

---

## Industry Profile Schema

```json
{
  "id": "medtech_germany",
  "name": "German Ambulatory Medtech Distributors",
  "geography": { "country": "DE" },
  "discovery": {
    "wlw_search_terms": ["Sprechstundenbedarf", "Medizintechnik", "Praxisbedarf", "Medizinischer Bedarf"],
    "wlw_base_url": "https://www.wer-liefert-was.de"
  },
  "supplementary_sources": [
    {
      "type": "excel_sheets",
      "path": "data/input/260319_Repuro_Medtech_Targets_v3_claude.xlsx",
      "ingest_sheets": ["ORBIS_search", "MASTER_Cleaning"],
      "dedup_sheets": ["Serienbriefe", "Grande follow-up"],
      "city_region_sheet": "Städte-Regionen-Matching"
    }
  ],
  "filters": {
    "ma_min": 5,
    "ma_max": 100,
    "nace_exclude": ["4774"],
    "name_exclude_keywords": ["zahn", "dental", "dent", "mund", "apotheke", "krankenhaus", "klinik"]
  },
  "classification": {
    "target_description": "...",
    "class_definitions": { "A": "...", "B": "...", "C": "...", "D": "...", "E": "..." },
    "examples": []
  },
  "ownership": {
    "hard_disqualify_subsidiary_threshold_pct": 75.0,
    "hard_disqualify_pe_backed": true
  },
  "export": {
    "format": "serienbriefe"
    // Note: region_prepositions loaded from city_region_sheet, not hardcoded here
  }
}
```

---

### M37 profile fields (optional, absent in medtech_germany.json)

```jsonc
"scrape": {                       // ScrapeConfig; defaults = ambulatory scrape (4 paths, 2,500 chars)
  "extra_paths": [...],           // OEM: /produktion /fertigung /unternehmen /qualitaet /partner /oem /private-label + the 4 defaults
  "max_chars": 4000,
  "homepage_max_chars": 1500,     // homepage share; leftover room is topped up with the rest of the homepage
  "homepage_min_chars": 4000,
  "path_max_chars": 900,
  "skip_duplicate_pages": true,   // soft-404 pages identical to the homepage are dropped
  "link_keywords": [...],         // same-site homepage links whose path holds a keyword are fetched first
  "max_link_pages": 4
},
"classification": {
  "mode": "oem",                  // "ambulatory" (default) | "oem" -> classify_oem_cmd
  "max_text_chars": 4000,         // default 2000
  "rule": "...", "reason_codes": [...], "examples_per_class": {"D1": 2, "D2": 2, "C": 1, "D": 1}
}
```

`--profile` accepts a path or an alias (`oem`, `oem_germany`, `medtech`, `medtech_germany`, see `resolve_profile_path`). Default stays `profiles/medtech_germany.json`. Give `--profile` after the subcommand (`classify --profile oem`): the subparser default overrides a value placed before it.

### M37 columns and flags

| Item | Where | Notes |
|---|---|---|
| `klass_oem TEXT` | `_OUTREACH_COLUMNS` | D1 / D2 / C / D, written only by `classify_oem_cmd` and the dashboard PATCH |
| `klass_oem_reason TEXT` | `_OUTREACH_COLUMNS` | `<reason_code>: <one sentence>` |
| `scrape --oem-targets [--workers N]` | `scrape_oem_targets_cmd` | domain set, text < 200 chars, stage ingested / scrape_failed or source BA11_src, minus exclusions; HTTP in a thread pool, DB and KB writes on the main thread; cached text < 200 chars is bypassed once; stage moves only from ingested / scrape_failed |
| `classify --model <alias>` | `_cli_argv` | adds `--model` only when given (any profile) |
| `classify --profile oem [--rescan] [--workers N]` | `classify_oem_cmd` | see DESIGN.md OEM Profile |
| `ingest-manual --source-tag BA11_src --col-note 8` | `_ingest_raw_leads` | raw-lead mode: insert-only, klass NULL, stage ingested, no briefaktion, note into `manual_note`; without `--source-tag` the legacy path is unchanged |
| enrich selection | `get_records_for_enrich` | also `klass_oem IN ('D1','C')` at a pre-ownership stage and never contacted; S gate unchanged |
| dashboard | `_WRITEBACK_FIELDS`, `_check_oem_value` | `klass_oem` editable (D1 / D2 / C / D / empty, else 400); Lead-Liste column OEM + OEM-Grund and filter OEM |
| scripts | `scripts/m37_build_ba11_src.py`, `m37_fixture_check.py`, `m37_tag_ba11.py` | BA11 source sheet, live fixture check, BA11 tagging (dry-run default, `--apply`) |

### M39 columns and flags (MTI profile, rework 23.11.2026)

| Item | Where | Notes |
|---|---|---|
| `klass_mti TEXT` | `_OUTREACH_COLUMNS` | A / B / C / D / E, written only by `classify_profile_cmd` (mode mti, only where NULL) and the dashboard PATCH |
| `mti_sector TEXT` | `_OUTREACH_COLUMNS` | comma list of DEV, POC, INFRA, SERV, LAB, first = primary, empty for D |
| `klass_mti_reason TEXT` | `_OUTREACH_COLUMNS` | `<reason_code>: <one sentence>`; read-only in the dashboard |
| `mti_keyword_hit TEXT` | `_OUTREACH_COLUMNS` | sectors the keyword hint matched at classify time, or `none`; read-only |
| `--profile mti` | `resolve_profile_path` | aliases `mti`, `mti_germany` -> `profiles/mti_germany.json`; any command but classify exits 2 |
| profile `classification` keys | `ClassificationConfig` | `task`, `output` (class / reason / sector / keyword column, fallbacks, hints), `sectors`, `prefilter`; examples carry `sector`. OEM profile carries `task` + `output` too; ambulatory has none |
| `classify --profile mti --rescan [--keyword-gate] [--limit N] [--dry-run] [--model haiku] [--workers 8]` | `classify_profile_cmd`, `get_records_for_mti_classify`, `mti_selection_breakdown` | `--rescan` required; selection = text >= 200 and `klass_mti` NULL minus `outreach_status='declined'` and `MTI_LIVE_DEAL_DOMAINS` (Phase I contacted included); keyword hint in the prompt, `--keyword-gate` drops no-hit records; dry run prints N per rule |
| `scrape --profile oem --oem-targets --any-stage [--workers N]` | `get_records_for_oem_scrape(any_stage=True)` | never-contacted short-text records at any stage; stage still changes only from ingested / scrape_failed |
| writer | `update_profile_classify_result`, `PROFILE_COLUMN_SETS` | per class column: `klass_oem` + reason; `klass_mti` + reason, sector, keyword hit; `WHERE <class column> IS NULL` |
| dashboard | `_WRITEBACK_FIELDS`, `_check_oem_value`, `dashboard_v2.html` | `klass_mti` (A / B / C / D / E / empty) and `mti_sector` (codes only, normalized) editable, else 400; BA-Prep MTI section (`#sec-mti`) next to the website frame; Lead-Liste MTI, MTI-Sektor, MTI-Grund + MTI filter; OEM columns `hidden: true` in the default view |
| scripts | `scripts/m39_fixture_check.py`, `scripts/m39_tag_review.py` | live fixture check on DB text (read-only); BA12 tag of Roman's review list (dry run default, `--apply`, skips BA1..BA10 / testbatch) |

---

### M40 research fact layer (`src/research/`, own DB `research.db`)

Never writes `pipeline.db` (crawl selection reads it with `mode=ro`). Path `settings.RESEARCH_DB_PATH` (default `data/research.db`; this machine: `.env` points to `C:\Users\X1\Documents\CLAUDE_COWORK\repuro-data\research.db`, outside OneDrive; the lead-pipeline copy is ignored by `*.db`).
EPURO-DATA
ESEARCH.DB`, OUTSIDE ONEDRIVE, ignored by `*.db`).

| Item | Where | Notes |
|---|---|---|
| `pages(domain, url, page_kind, http_status, fetched_at, text, text_chars, content_hash)` PK (domain, url) | `src/research/db.py` | page_kind = home, about, products, services, device_service, manufacturing, references, partners, certifications, locations, industries, jobs, news, other, impressum, datenschutz (kind only, text NULL) |
| `crawl_runs(id, domain, started_at, finished_at, pages_found, pages_saved, chars_saved, status, error, final_domain)` | same | one row per attempt; status ok / failed, error dns / connect / timeout / http_N / robots_disallowed / not_html / mojibake / empty |
| `profiles(domain, model, prompt_version, extracted_at, input_chars, pages_used, raw_json, error, seconds)` PK (domain, prompt_version) | same | raw_json = validated, normalized extraction (or the raw answer on error) |
| `activities(domain, prompt_version, activity, level, evidence_quote, evidence_url, quote_verified, evidence_impressum)` | same | flattened from raw_json; `quote_verified` = quote found in the non-impressum input; `evidence_impressum` = quote taken from the impressum (ignored by the mapping) |
| `extract_errors(id, domain, prompt_version, model, attempted_at, error, raw)` | same | every failed extraction attempt; a failure never replaces an earlier good profile of the same prompt_version |
| `avenues(domain, mapping_version, prompt_version, avenue, level, primary_flag, main_flag, combo_count, itris_like)` | same | one row per avenue; `main_flag` on every avenue carried by a main activity, `primary_flag` on the tie-order pick; tag rows (IT_GENERAL) and an `OUT` row when primary is OUT; rows of domains without a good profile are removed |
| `crawl [--domains ...] [--domains-file F] [--limit N] [--workers 8] [--refresh] [--dry-run]` | `src/research/crawl.py` `crawl_cmd` | default selection: every pipeline.db domain that is a real host (`*.wlw` skipped). Per domain sequential (0.5-1 s, robots Crawl-delay honoured up to 10 s), 15 s timeout, UA `Mozilla/5.0 (compatible; RepuroResearchBot/1.0)`; robots.txt (4xx allow, 5xx disallow, RFC 9309), sitemap / sitemap index, homepage links; URL buckets from path and anchor (DE/EN), round robin with caps (jobs 1, news 2), max 15 pages incl. home and impressum, 20,000 chars per page, 120,000 per domain, same registrable domain, redirects followed (final_domain); homepage redirect to another registrable domain stops with `redirect_offsite` (pages dropped) unless same second-level label on another TLD (`redirect_tld`, crawled); robots.txt 401/403 = disallow all, body decoded leniently; impressum fetched right after the homepage and exempt from the domain deadline, reserve 5,000 chars inside the domain cap; bodies capped at 5 MB, foreign-language prefixes and binaries skipped, duplicate text dropped by hash. Resume: skips domains with an ok crawl in the last 30 days |
| `extract [--model haiku] [--domains ...] [--limit] [--workers 8] [--refresh] [--dry-run]` | `src/research/extract.py` `extract_cmd` | input = pages in bucket order, `### <page_kind> <url>` headers, 24,000 chars shared by water-filling, impressum last and capped at 1,500; one `claude -p --model haiku` call per domain with the neutral cwd and flags of the M37 path; one retry on bad JSON or CLI error; auth failure stops the run (exit 1). Resume: skips domains with an error-free profile of the same `prompt_version` (`m40-v4`; v1 to v3 = earlier pilot runs); `--model` haiku or sonnet only; an auth failure cancels queued calls and exits 1 |
| `avenues [--mapping profiles/mti_avenues_v2.json] [--domains ...] [--dry-run]` | `src/research/avenues.py` `avenues_cmd` | no LLM; mapping JSON (`mapping_version` m40-map-v2; v1 kept for history; `conditional_activities` switch for it_services_general -> HOSP_IT: healthcare_customers_only / always / never) maps main / secondary activities to MED_IT_HW, DEV_SERVICE, HOSP_IT, DEV_SALES, CLINIC_INFRA, CDMO, LAB, else OUT; primary rule and ITRIS combo in the JSON |
| scripts | `scripts/m40_calibration_check.py`, `tests/fixtures/m40_calibration.json`, `tests/fixtures/m40_pilot_domains.txt` | grades primary / any-avenue hits against the desk labels (read-only), `--save` / `--compare` snapshots for run-to-run stability |

### M41 taxonomy review (`src/pipeline/review.py`, Review > Taxonomy)

Taxonomy of 08.12.2026 (`Sanovello x Repuro/0_Documents/261208_Repuro_Taxonomy.md`). Only new columns are written, plus `briefaktion` where it was empty.

| Item | Where | Notes |
|---|---|---|
| columns `klass_taxo` (POC, ITH, SER, MSP, DST, DEV, INF, OTH), `prio_taxo` (1 Platform, 2 Add-on, 3 Review, 4 Out), `review_decision` (long list, enrich, out), `out_reason` (6 reasons since 11.12.2026: Too small, Group or PE-owned, Wrong business, Wrong customer, Abroad, No website or duplicate; the 20 older reasons stay stored and count as their group via `OUT_REASON_GROUP` / `out_reason_group` in display, exports and hard-reason checks; a PATCH with an older reason stores its group), `review_comment`, `taxo_set_by` (auto / manual), `taxo_updated_at` (UTC ISO), `review_set` (e.g. DISCOVERY) | `src/pipeline/db.py` `_OUTREACH_COLUMNS`, `TAXO_CODES`, `TAXO_PRIOS`, `REVIEW_DECISIONS`, `OUT_REASONS`, `OUT_REASON_GROUP` | forward-only migration; one review set per firm |
| `ingest-discovery --file <csv> [--set DISCOVERY] [--move] [--dry-run]` | `review.ingest_review_set` | CSV columns domain, name, city, klass_taxo, prio_taxo (others ignored); match by normalised domain; existing: `review_set`, `briefaktion` = set only if empty; new: source = briefaktion = review_set, stage ingested, profile_id mti_germany; taxo auto unless `taxo_set_by='manual'`; a firm already in another set is skipped and reported unless `--move`. Scrape new rows with `scrape --source <set>` |
| PATCH `/api/company/{domain}` | `dashboard._check_taxo_value` | review fields whitelisted and normalised; any review field sets `taxo_set_by='manual'` and `taxo_updated_at` server-side (not logged in activity_log) |
| `/api/data` `review_research` | `review.load_review_research` | read-only join of research.db for review-set domains: activities (prompt m40-v4), avenues of the newest mapping, primary avenue, profile summary; `fit` = newest error-free `thesis_fit` row (tools/fit_score.py) by prompt_version number; `{}` when research.db is absent (Fly) |
| funnel stage | `review.funnel_stage`, `funnel_matrix`; JS `p2Stage`, `p2Matrix` | the master's Stages tab, 13 stages (11.12): declined = Lost, hold = Hold, Prio 4 Out without a 2025 letter = out of the funnel; any review outcome (long list, enrich, out) = Reviewed; Actionable only by hand (outcome Enrich + Actionable step call or mail, never derived from owner and staff); letter = sent batch BA1-BA10 / testbatch or send date; follow-ups and outreach_status raise the stage; cumulative matrix as the workbook's KPI summary |
| `export-review --set <set> --out <xlsx> [--dry-run]` | `review.export_review` | reviewed records only (outcome set); columns = funnel workbook Targets!B4:W4 (No. ... E-mail, Stage no., Letter sent, Last activity, Notes); Aptos Narrow, header 0891B2, gutter column A, table at B2; out reason to Notes for firms with a 2025 letter; enrich adds "Next: enrich (owner, size)"; temp file then replace |
| website embedding | `src/pipeline/site_frame.py`, GET `/api/site-mode?domain=`, `/api/site-proxy?domain=` | homepage fetched once (30 min memory cache, httpx, cert retry); X-Frame-Options / CSP frame-ancestors / http-only / bad cert -> proxy: DOM rendered by Playwright Chromium when installed (local; not in requirements-prod, Fly falls back to the raw HTML), consent click + removal of large fixed layers, scripts / on* / meta CSP stripped, `<base target=_blank>`; served with CSP script-src 'none' into an iframe sandboxed without scripts; only company_records domains on public IPs (no open proxy / SSRF); page picker (11.12.2026): `/api/site-mode` also returns `pages` (`site_frame.page_links`: the site's own pages linked from the homepage, home first, then Impressum, contact, about / team, services, then page order; files, other sites, shop and account links dropped; max 60), shown as "Pages (n)" in the site bar, since the static copy's menus need scripts |
| view | `dashboard_v2.html` `renderP2*`, `p2*` | `sub.review = 'taxo'`, deep link `#taxonomy`; default = website iframe with the card narrow on the right, left nav pane closed; toggles w (website, on by default), r (research), f (funnel table); keys j / arrows, 1-8 code, Shift+1-4 prio, l / e / o outcome, reason select with own type-ahead and Enter; state in localStorage `allex_p2v2` |

### M42 taxonomy v2 (`src/pipeline/taxonomy_v2.py`, `profiles/taxonomy_v2.json`)

Taxonomy of 09.12.2026 (two axes, Segment x Role, prio matrix). v1 columns stay as legacy; only v2 columns are written.

| Item | Where | Notes |
|---|---|---|
| config: segments (POC, MIT, FIT, DEV, OTH), roles (OEM, ASM, CDM, DST, SER), customers (+ `customers_extra` Pharma, Consumer), prio labels, Role x Segment matrix, 20-staff platform rule, soft flags, hard out reasons, v1 mapping | `profiles/taxonomy_v2.json`, `taxonomy_v2.config()` | one edit renames; the page gets it as `__TAXO2_JSON__` |
| columns `klass_segment`, `klass_role`, `klass_role2`, `customer` (comma list), `prio_v2`, `prio_v2_hand`, `taxo_cell`, `taxo_flags`, `segment_quote`, `role_quote`, `taxo_staff`, `taxo2_set_by` (m40-v2 / v1-mapping / vmaster / a person's login, e.g. roman, chris), `taxo2_set_at` | `src/pipeline/db.py` | forward-only migration |
| `prio_v2` = matrix cell; 1 Platform only with 20+ staff; soft flag caps at 3 Review; one axis missing or Unclear = 3; hard out reason = 4; a 2025 letter is never 4; outcome Out = 4 Out, Long list / Enrich on a matrix 4 = 3 Review | `taxonomy_v2.compute_prio`, `prio_for_row` | recomputed on an axis change unless `prio_v2_hand` |
| `ingest-taxo-v2 --csv <csv> [--set NAME] [--dry-run]` | `taxonomy_v2.ingest_taxo_v2` | rows with a `review_set`; CSV hit = CSV values (`m40-v2`), else v1 mapping (`v1-mapping`); rows a person decided (any login) never touched; idempotent |
| `ingest-vmaster --csv <csv> [--set vMaster] [--dry-run]` | `taxonomy_v2.ingest_vmaster` | CSV columns domain, name, segment, role, role2, customer, prio; matched firms move into the set (decisions kept), missing firms created minimally, v2 values from the CSV (`vmaster`), prio empty = matrix; rows a person decided keep their v2 values |
| PATCH rules | `taxonomy_v2.check_v2_value`, `apply_v2_rules` (after `dashboard._apply_outcome_rules`) | any v2 field or outcome sets `taxo2_set_by` = the suite login (X-Remote-User; `roman` when none, 10.12.2026); Unclear = NULL axis + per-axis flag; Customer Unclear exclusive; batch PATCH refuses v2 fields |
| view | `dashboard_v2.html` `t2*`, `renderP2*` | Segment keys 1-5 (`?` Unclear), Role 6-0 (`#` Unclear), Role 2 row Shift+6-0, Customer chips; no Prio picker since 10.12 (Shift+1-4 inert; Thesis fit = matrix cell, Research fit = fit-v3, both 4 best); Category pills MTI / Hygiene / Other on the Segment label line (no own row; outline = from the segment, filled = picked, picked again clears; `h` toggles Hygiene; undoable; `t2Cat` mirrors `effective_category`); queue `SEG · ROLE+ROLE2`; filters = multi-select dropdowns; default set = newest VMASTER set, else newest DISCOVERY set |
| Actionable step (Roman 11.12) | `db.py` `act_decision`, `act_note`, `act_set_by`, `act_set_at`; `taxonomy_v2.ACT_DECISIONS`, `ACT_FIELDS`, `apply_act_rules`; `review.load_review_register`; `dashboard.site_phone`; view `P2_PHASES`, `P2_FDEFS`, `renderP2Flow`, `p2Suggest`, `renderP2Act`, `p2ActDecide` | Same Taxonomy screen, one funnel: the bar over the website (`renderP2Flow`) shows every master stage with the firms at that stage, then Out / Hold / Lost; a stage with a work step opens it (Long list = Review, Reviewed = Actionable; `a` cycles); later steps (contact data, outreach) are `P2_PHASES` entries with their own filters, list row, sort, panel and keys. Left list 300px in every step. Actionable = Enrich firms not yet approached (stage Reviewed or Actionable; 2025 letters, Hold, Lost wait in the bar for outreach); list Firm, Staff, Age, Next (decision, else the suggestion dashed), header click sorts; filters segment, thesis fit, research fit, staff size, owner age, owner type, suggestion, step. Right panel: suggestion with reasons (`p2Suggest`: Out for PE, register owner check not interesting, group, under 5 staff, research fit 1; Dig deeper for unknown owner, company owner without the people behind it, owner check unclear, research fit 2 or 3+ red flags; Call for owner 60+ with a phone; else Mail), Staff, Revenue, Owner, Age and type (Family green, Holding, PE; `p2IsCompany`, Unicode-safe legal forms), Contact (GF, phone from the register or `site_phone` = first number in the full website text, mail), Fit (thesis, research, red flags), 2025 row when approached; Call `c` / Mail `m` (Actionable, next) / Dig deeper `d` (stays Reviewed, note says what to find, Enter saves and moves on; no paid lookup) / Out `o` (Prio 4 Out, reason). Details `r`: website research (fit reason, red flags, quotes), owners, people behind a holding, managing directors, annual accounts (only when the sidecar owner check is `interesting`), register purpose, who decided. PATCH: `act_decision` needs outcome Enrich (400 otherwise); leaving Enrich clears it; unchanged values dropped (empty PATCH answers `{"ok": true, "record": null}`); `act_set_by` = login, bookkeeping not logged; batch PATCH refuses the fields and clears a step (logged) when it moves a firm off Enrich; Phase 2 logins may set them. Sidecar `/data/review_register.json` (enrichment session, keyed by domain; read like `review_research.json`) goes to the page as `review_register`, review-set firms only; the page treats it as untrusted (`p2Reg`, `p2List`) |
| Category (Roman 10.12) | `db.py` `_OUTREACH_COLUMNS` `category`; `taxonomy_v2.categories`, `segment_category`, `effective_category`, `check_extra_value`, `EXTRA_FIELDS` | `category` TEXT, NULL = derived from the segment's `category` key in `taxonomy_v2.json` (OTH = Other, POC/MIT/FIT/DEV = MTI); Hygiene only by hand; PATCH case-insensitive, '' = NULL, sets `taxo_set_by = manual` + `taxo_updated_at`, never touches the v2 axes or prio; batch PATCH refuses it |
| `export-review`: sheet 2 "Taxonomy v2" | `review.review_rows_v2`, `V2_EXPORT_COLUMNS` | Domain, Name, Segment, Role, Role 2, Customer, Prio, Review, Review comment, Set by (unclear flags appended) |

### Phase 2 funnel screen (11.12.2026, replaces the four-step Taxonomy build)

Landing page of ALLEX (`mode = 'funnel'`, view `#view-funnel`, rail Funnel and (i) `rules`); the approved mock `.active/allex-phase2-design/R2` on live data, CSS scoped under `.pf`.

| Part | Where | What |
|---|---|---|
| Stages | template `p2InStage`, `p2Count`, `p2StageAll`, `p2StageOf` | Longlist = no review outcome; Enriched = Enrich + register data in (`p2RegIn`) + not contacted + no call/mail; Actionable = Enrich + act call/mail, and every firm tried in Phase 2 but not reached (`p2Contacted` and not `p2Reached`: No answer, Call back, Mail sent, Bounced; Roman 16.12); CRM = a person reached (`p2Reached`: a Phase 2 contact and a status in `P2_REACHED` = `db.REACHED_STATUSES`: Reached, a reply, a meeting, NDA, financials, offer, LOI, deal, Hold, Lost). Waiting for register data = Enrich without register data (counted under Enriched). Firms decided this session stay listed with their word (`p2Keep`) |
| Contacts on record | `approach.contacts()`, `approach.safe_contacts()`, field `appr_contacts` in `/api/data`; page `p2Contacts` | One row per real contact out of all proofs of the approach master: date, what, note, sources, `n` (1 = counts; an answer, NDA, deal folder or batch tag is listed, not counted). The same day and kind is one row; HubSpot's copy of our mail (inside the thread or 3 days around it) and the same letter dated by two sources (14 days) fold; what the call log holds is left to the log. History, its summary line and the badge read `p2Contacts` = log + this list. A logged result counts when it is a mail we sent, a call or a meeting (`p2LogN`). Phase 2 logins get date and kind only (`safe_contacts`), of a deal firm letters and mails by name and the rest as Contacted (`deal_contacts`) |
| First look of a day | `p2DayStart`, `p2NewDay`, `p2Due`, localStorage `allex_p2day` | Stage CRM when a firm of the signed-in or no person is due, else Actionable, else Enriched. Runs on the data in the page once `/api/me` has answered, again on the fresh data. Who has clicked or typed that day stays where they are; a link with stage, firm or batch wins, a half-written note too. The day begins at 5:00; a page left in front overnight starts it by itself |
| Panels | `p2PanelLonglist`, `p2PanelEnriched`, `p2PanelActionable`, `p2PanelCrm`, `p2View` | One panel since 16.12 (mockup v4): `p2PanelHead` (name, Undo, city, one line staff · ownership · contact · approach with a broken Out rule in red, Priority and Responsible), `p2PanelBody` = blocks History, Contact, Company, Financials, Codes, Research in that order (`p2Blk`; Company and Financials always open, the rest per `P2_BLK_OPEN`, a click opens or folds a block per stage in `pf.blk`; Codes folded everywhere), the bottom = the stage's work (Long list / Enrich with `p2SuggestLl` as a line; Call / Mail with `p2Suggest` outlined; on Actionable and CRM `p2LogForm`: channel, result list, note, next date, Log) and `p2Moves` (Back, Dig deeper, Out). `p2View` derives the mock's fields from the row: owner (`p2Nice`), Family only for a named person or an Erbengemeinschaft, owner age only for a person, known groups, `p2Suggest` (extract2 rules plus PE Out), flag row, EBITDA estimate, ownership tree (`all_gesellschafter`, `parent_owners`), MD tag, register history (`register_events`) |
| Saves | `p2SetFields` (PATCH), `p2AddLog` (POST `api/contact-log`), `p2Undo` | Longlist: `review_decision` (+ prio 4 Out / back); Enriched: `act_decision` call / mail / deeper + `act_note`, Out = review Out path with `out_reason`; Notes `manual_note`; `target_owner`, `ebitda_band`, `contact_research_at`, `next_step`, `next_step_at`; saves made while a data load is on its way are re-applied (`p2MergeLocal`) |
| Server | `dashboard._check_funnel_value`, `PHASE2_FUNNEL_FIELDS`, `_post_contact_log`, `do_DELETE`; `db.contact_log`, `add_contact_log`, `contact_log_by_domain`, `register_events_by_domain`, `OUTREACH_STATUSES` (16.12: + `meetingset`, `nda`, `loi`), `REACHED_STATUSES`, `CONTACT_RESULT_STATUS` (16.12: Replied, Meeting arranged, NDA signed, LOI signed, Follow-up), `TARGET_OWNERS`, `EBITDA_BANDS` | Validation (status values, ISO dates, owners, bands), `contact_research_by` / `target_owner_src` server-set; a log row sets the status its result stands for (and the follow-up date) in one transaction; undo only for the newest row of a firm; `/api/data` carries `contact_log` and `register_events` (Phase 2 payload: review-set firms only) |
| Website pane | template `p2SiteRender`, `p2SiteLoaded`, `p2SiteBack`; `dashboard._serve_site`; `site_frame.fetch_page(render=)`, `_rewrite_links` | Every site through `/api/site-proxy` (frameable sites as a plain copy, no render; framing-blocked ones rendered); same-site links rewritten to the proxy, other sites and forms to a new tab; known domains only, same-site URLs only (no open proxy); the iframe is sandboxed without scripts, same origin so the pane reads the page shown (path, back) |
| Editable facts and addresses | template `p2Ed`, `p2EdStart`, `p2Addr`; `db.FACT_FIELDS`; `dashboard._check_funnel_value` | Enriched facts (`ma_count`, `revenue_tsd_eur` typed in M€, `revenue_year`, owner, share, age, `gf_name`, `gf_phone`, `gf_email`, `street`, `plz_ort`) edit inline; the server validates and stamps `field_edits` ({field: {by, at}}) for the register pull to respect; Phase 2 logins may write them. `p2Addr` = display-only title case and ue/oe/ae -> umlaut rules |
| Master link | `db.import_target_owners`, `db.master_writeback` | Master (copy) Who -> `target_owner` (idempotent, an ALLEX pick wins); ALLEX -> master diff of Funnel stage (never backwards except Hold, Lost, Out), Who, Notes; read only, the write goes through the Office server |
| Funnel analysis | `db.import_master`, rail item Funnel analysis (`renderFunnelAnalysis`, `fa*` in dashboard_v2.html) | Master copy (sheet Targets, header row 4) -> read-only mirror columns `in_master`, `master_segment`, `master_role`, `master_prio`, `master_stage_no`, `master_stage`, `master_approached` (+ Who -> `target_owner`, an ALLEX pick wins). Domains matched without scheme, www., trailing slash; master rows ALLEX lacks (no domain, `n/a`, a second row of the same firm) become records (source `master import`, review set `Master import`, keys `nodomain-<name>` / `master-dup<No.>-<domain>`); other review-set records get `in_master = 0`. Idempotent; never overwrites a value set in ALLEX. Since v2.1.57 the page is the one analysis page (the Market page of v2.1.55 is part of it) and counts ALLEX's own stages, not the master's: `faTable(records)` gives every column (`FA_COLS`) per person with the tabs' rules (`p2Entered`, `p2Got`, `p2InFunnel`), in the Funnel's batch. A click on a number picks those firms; cells, bars, Thesis fit 4 and Hide Out and Lost cut them, and every tile, bar and the list read `cut()`. A row opens the firm through `p2ShowFirms(label, domains, first)`: the list sits in `pf.only`, the user's own filters wait in `pf.only.f` and come back with 'Back to all firms'. Phase 2 logins see it (fields in PHASE2_FIELDS) |
| Custom batches | `db.custom_batches`, `save_custom_batch`, `delete_custom_batch` (tables `custom_batches`, `custom_batch_firms`), POST `/api/custom-batches`, POST / DELETE `/api/custom-batches/<id>`, payload key `batches`; template `p2Batches`, `p2SetFirms`, `p2BatchSelect`, analysis `renderSave` / `renderDelete` | A name plus a fixed list of firms, saved out of the analysis list (Roman 27.12.2026). Picked as `b:<id>` instead of the review sets on Funnel, Activity and Funnel analysis (`p2LandBatch` opens the stage where most of its firms stand when the open one has none); the firm keeps its review set and its stage. Names are unique (review-set names included), firms can be added later, delete is soft and never touches a firm. Both logins may save and delete; a Phase 2 login sees review-set firms only |
| Phone, mail and lookups | template `p2PhoneInfo`, `p2MailInfo`, `p2MailPick`, `p2ContactLook`, `p2RegLook`, `p2LookRow`; `dashboard.lusha_state`, `lusha_found`, `site_phone`, `register_info.at` | One word per number and address: personal (confirmed), unverified, switchboard / general. A personal number counts as confirmed only when somebody typed it in or the firm's own website shows it as the person's line; Lusha and the import are unverified. `p2Person` names whoever the address or own line belongs to: the managing director, the owner or the contact search's person. Filters Phone, Mail, Contact search (Lusha found, Lusha nothing usable, website only, not searched) and OpenRegister; the row "Looked up" in the Contact block carries source and date |
| Out and Lost | template `p2Fell`, `p2Entered`, `p2Got`, `faIn` | A firm that is Out or Lost counts on the Long list and as Out or Lost only, on every page (Roman 27.12.2026) |
| Talking points | `review.write_talking_points`, `review.load_talking_points`, payload key `talking_points`, `p2TalkBlk` in dashboard_v2.html | `talking_points.json` beside pipeline.db, written from research.db (table `talking_points`): newest prompt version per firm, fit yes, quotes verified, no flags. Missing or broken file = no block. Phase 2 logins get it for review-set firms only |

### Phase 2 master export and Fly merge (09.12.2026)

Two masters: Phase 1 = `pipeline.db` (local and Fly `/data/pipeline.db`), Phase 2 = `Sanovello x Repuro/1_Targets/Repuro_Target funnel_vMaster.xlsx`. Roman reviews on Fly; the way back into the Phase 2 master and the way Fly's edits reach the local DB:

| Item | Where | Notes |
|---|---|---|
| `export-vmaster --set vMaster --out <xlsx or csv> [--all] [--dry-run]` | `review.vmaster_rows`, `export_vmaster`, `VMASTER_EXPORT_COLUMNS` | Domain, Name, Segment, Role, Role 2, Customer, Prio, Funnel stage, Review decision, Out reason, Comment, Set by, Set at, Category (effective value, appended 10.12 so earlier columns keep their place), Staff, Revenue (M EUR), Owner, Channel (Call / Mail), Next step ("Dig deeper: <note>") (appended 11.12); Funnel stage of an Out firm = Reviewed (with Prio 4 Out: the master's KPI rows drop it), a 2025 letter keeps its letter stage; reviewed firms only unless `--all`; sorted enrich, long list, out, name; `.csv` = UTF-8 BOM, `;`; `.xlsx` = M41 export style (table at B2, Aptos Narrow, header 0891B2); Set at = newer of `taxo2_set_at` and `taxo_updated_at`, shown in local time; the DB is opened read-only (never created or migrated by the export) |
| GET `/api/export-vmaster?set=<set>&all=0|1` | `dashboard._export_vmaster`, `review.vmaster_xlsx_bytes` | same rows as .xlsx download (`<yymmdd>_<set>_reviewed.xlsx`); 404 when empty, 400 on a bad set name; no link in the funnel since 11.12 (Roman); endpoint and CLI stay |
| `scripts/merge_fly_db.py --fly <pulled db> [--local data/pipeline.db] [--apply] [--no-backup]` | `merge()` | Fly -> local: review fields (`review_set`, `klass_taxo`, `prio_taxo`, `review_decision`, `out_reason`, `review_comment`, `taxo_set_by`, `taxo_updated_at`, `category`) taken when Fly's `taxo_updated_at` is newer; v2 fields when Fly's `taxo2_set_at` is newer; Actionable step (`act_decision`, `act_note`, `act_set_by`, `act_set_at`) when Fly's `act_set_at` is newer; Fly-only `activity_log` rows copied and, per (domain, field), Fly's current value applied unless a local log row is newer; Fly-only firms inserted; local newer rows kept; report mode opens local read-only; `--apply` backs up first. Test `tests/test_fly_merge.py` |

### Phase 2 Enriched stage: Impressum, register pull and contact research (live since v2.1.41)

Feeds the Enriched screen of the R2 mock (`.active/allex-phase2-design/R2/mock.html`); the UI wiring in `dashboard_v2.html` follows separately.

| Item | Where | Notes |
|---|---|---|
| One OpenRegister client | `src/pipeline/openregister_client.py` | cache `data/openregister_cache.db` (`cache(k,v,ts)`, `credits(ts,endpoint,cost)`, keys `ac:`, `owners:`, `company:`, `fin:`) is read first and served free, also in a dry run; a dry run never calls the API (`DryRunMiss`, a BaseException, adds the cost to `would_spend`); a paid run stops before the call that crosses `cap` (`CapReached`); HTTP 402 raises `OutOfCredits`. `enrich.set_openregister_client()` routes enrich.py's autocomplete and owners calls through it (and skips imprint fetches in a dry run); `tools/openregister_enrich_2026_12/orc.py` wraps it. Money fields from OpenRegister are euro cents |
| Register job | `src/pipeline/register_job.py`, CLI `python -m src.pipeline.register_job --db <db> [--paid --cap N] [--limit N] [--cache <db>] [--by <login>]` | waiting = `review_decision='enrich'` and `enriched_at` empty, minus Phase 1 approached (`already_approached`, `briefaktion='testbatch'`, stage approached, `outreach_sent_at`), minus `data/input/261208_emailed_domains_BA9_BA10.json`, minus `profiles/register_job_exclude.json` (live deals). Per firm: company id free from `openregister_screen` (HRB digits plus zip or name) else the autocomplete waterfall; owners (10) with enrich's parse and one-level UBO; company endpoint (10) only when the owner is not a person and `gf_name` is empty; financials (10) only for owner class Family. Fill-only writes (a value already there wins), `activity_log` actor `openregister`, `enriched_at` set also for "no owner listed" and "not found". Default is a dry run that writes nothing |
| Register columns | `db._OUTREACH_COLUMNS` | `revenue_fy` (fiscal year end of `revenue_tsd_eur` / `ma_count`), `register_status` (found, no owner listed, not found), `register_json` (company_id, owner_class Family/Holding/Group/PE/None, owner_reason, owners, ubo, managing_directors, financials by year in EUR, sources, fetched_at). `gesellschafter_age` is written as an age (enrich.py itself stores the birth year: see ROADMAP Open Issues) |
| Job table | `enrich_jobs` (`register_job.ensure_job_schema`) | kind `register` (one row per paid run: status running/done/stopped, n_total, n_done, credits) or `contact` (one row per firm: queued/running/done/needs_deeper/failed, requested_by, target_name, target_role, result JSON). `register_job.status(conn)` = {waiting, last_run} for "N firms are waiting for register data"; `contact_job.job_state(conn, domain)` for "Agent is researching <name>, started by <who>" |
| Contact job | `src/pipeline/contact_job.py`, CLI `python -m src.pipeline.contact_job --db <db> [--queue <domain>... --by <login>] [--run --limit N] [--no-smtp] [--dry-run] [--dry-run --domains <d>... --workers N --out F]` | Rebuilt 15.12.2026 (v2.1.45). Target = owner if a natural person (not group, PE, community of heirs, firm) else `gf_name`; a firm without either is researched under the people its imprint names (`imprint._MD_RE` / `_OWNER_RE`); other managing directors and owners alongside for a second route. `run` first turns panel requests (`contact_research_at` newer than `contact_checked_at`) into jobs. Whole site, max 45 pages per firm (58 fetches with robots, home variants and 8 sitemaps), 0.5 s apart, streamed with 8 MB PDF / 3 MB HTML caps: robots.txt Sitemap lines, sitemap.xml / sitemap_index.xml / page-sitemap.xml / wp-sitemap.xml and nested sitemaps (max 8), home links; priority pages first (imprint, contact, team, about, management; then jobs, press, news, downloads, partners, PDFs) and their links; PDFs (max 8, 8 MB, 25 pages) as text by `pypdf`. Decoders: `mailto:` / `tel:` links, HTML entities, Cloudflare `data-cfemail` and `/cdn-cgi/l/email-protection#`, "(at)" / "[at]" / "(dot)" / "at ... dot" spellings. Mail: an address at the domain carrying the name = found on a page; else address format from other personal addresses; MX by DNS over HTTPS; SMTP RCPT check (random first: accepted = catch-all; Microsoft 365 "5.4.1 Recipient address rejected" = unknown mailbox, not a block; two providers refusing the connection = "not possible from this host" for the rest of the run). A catch-all or untested pattern is only a guess in `contact_route_detail` ("Guess, not verifiable (catch-all)" / "Guess, not tested"), never `owner_email`. Phone (`find_phone`, `phonenumbers`): a valid number of the firm's country (DE, AT for .at, CH for .ch) after the full name ("First [Middle] Last", "F. Last", "Last, First", "Herr Last"; the surname alone never), with a phone cue (Tel, Fon, Mobil, Durchwahl, T:, a `tel:` link), no other person between (given-name list, the other directors) and above the firm's address block (postcode line, house number and postcode, a street with a postcode after it), not a fax, not an id by the words before it (USt, Steuer, HRB, EORI, IK, SRN, IBAN, ...) or by shape (dates, tax numbers), not the switchboard (imprint number, a number on 3+ pages, a trunk ending in -0; another extension on that trunk after it is read on); two numbers run together are split, "/ 430547" or "/ -92" alternatives give the first. Else the imprint number as switchboard. Firm mobile (a mobile on the imprint / contact page with no other person beside it); assistant (Assistenz, Sekretariat, ... with a name and number). Profiles: exact-phrase search behind `SearchProvider` (`BraveSearch`, `SerperSearch`), OFF unless `BRAVE_SEARCH_API_KEY` or `SERPER_API_KEY` is set; a hit counts only with the full name and a firm word in title or snippet, labelled "LinkedIn profile, from search snippet, not opened". Best route `contact_route` (Own line and email / Own email / Own line / Firm mobile / Second MD's email / Profile only / Switchboard only / No route found) and `contact_route_detail` (JSON), replaced each run; panel row "Best route" (Enriched Contact section, Actionable facts); the Mail row falls back to `owner_email`, "Who to reach" to `contact_name`. Dry runs (`--dry-run`, `--domains`) never search and never check mail servers unless `--search-in-dry-run` / `--smtp-in-dry-run`; `--cache DIR` keeps the fetched pages for a re-run. Fill-only to `owner_email`, `owner_phone`, `contact_name`, `contact_role`, `contact_source`, `contact_confidence`, `contact_url`, `contact_checked_at`; actor `contact-research`. Port 25: open from Fly (RCPT checked 15.12.2026 on 14 call-list domains: 9 servers tell real from random addresses, 4 catch-all, 1 timeout), refused from Roman's PC (IONOS block list). Runner on Fly (v2.1.48): supervisord program `contact-job` = `contact_job.py --serve --interval 600 --limit 10` (lock `/data/contact_job.lock`, stale after 2 h; SMTP_PER_HOUR 30); `--queue-stage enrich` queues a stage; `format_from_search` (one `"@domain"` query) gives the address format when the site has none. Relabel of earlier "direct" rows: `scripts/relabel_contact_phones.py` (dry run default; `--apply --backup` on Roman's go) |
| Impressum | `src/pipeline/imprint.py`, CLI `--db --cache [--write] [--no-fetch] [--patch]` | name, address, register number, director, phone, mail from the firm's Impressum; `is_page_title` / `is_stand_in` decide when a stored name is no firm name; street and town are written as one pair; a value a person typed (`hand_edited`) stays |
| Match and owners (v2.1.41) | `register_job.match_company`, `shareholders`, `_ubo`, `_company_name` | evidence per match: register number, exact name plus place, contained name only at the same postcode; KG owners by capital, general partner never; the person behind a holding by register id |
| Owner look-up button | template `p2LookupBtn`, `p2Lookup`; `dashboard._post_owner_lookup`; `register_job.lookup_owner` | one company of the firm's own owner list per click, cap 11 credits, 200 a day; cache beside the database (`OPENREGISTER_CACHE_PATH` overrides) |
| Data run, in this order | `imprint.backfill`, `register_job.audit_matches`, `fill_from_cache`, `run` (paid), `recheck_owners`, `financials_pass` (paid), `tools/data_gate.py` | no register key on Fly: run on a copy of the live db, send the differences back where the live value is still the old one |
| Tests | `tests/test_register_contact_jobs.py`, `tests/test_contact_workflow.py` (one case per false-positive class of the 48 live "direct" numbers, decoders, sitemap budget, routes, search provider, port 25), `tests/test_v2141.py` | no network: cache fixtures, patched HTTP, fake site and mail server |

---

## Excel Sheet Reference (medtech_germany only)

These details are medtech-specific and only relevant for M3 ingest.

| Sheet | Header row | Key columns | Use |
|-------|-----------|-------------|-----|
| ORBIS_search | 0 | col1=domain, Unternehmensname, NACE, Postleitzahl, Ort, Anzahl der Mitarbeiter, GesellschafterName, Gesellschafter-Direkt%, DMNachname, DMGeburtstag (Excel serial) | Primary ingest source |
| MASTER_Cleaning | 7 | Domain Name Clean, Name Briefkopf, Street Address, PLZ+Ort, Stadt | Secondary ingest |
| LLM_prep1 | 2 | URL clean (domain), Full_name, Klass., MA, Services Score, Service, Leistung, Reasoning, Compl. 3 | Few-shot examples for classifier |
| Serienbriefe | 0 | Domain Name Clean | Dedup reference (378 rows) |
| Grande follow-up | 0 | Domain Name Clean | Dedup reference (76 rows) |
| Städte-Regionen-Matching | 0 | Stadt (col0), Region Neu (col1), Präposition (col2), Region mit Präp (col3) | 709-city region lookup — `region_lookup.py` reads this, maps city→(region, region_prep) |

---

## Core Data Model

`src/pipeline/models.py` — `CompanyRecord` dataclass. All sources normalize to this.

Key fields added vs original design:
- `orbis_ownership_source: bool` — True if ownership data came from ORBIS (no API call needed)
- `email_source: str` — "impressum_scrape" / "smtp_pattern" / "manual"

---

## Module Responsibilities

### `src/utils/knowledge_base.py` (new in M2)
- SQLite wrapper — all cached data access
- `KnowledgeBase` class, context manager, thread-safe writes

### `src/pipeline/wlw_scraper.py`
- `scrape_wlw(profile, kb, dry_run) -> list[CompanyRecord]`
- Uses `kb` (KnowledgeBase) for domain dedup check before fetching

### `src/pipeline/ingest.py`
- `load_discovered(path) -> list[CompanyRecord]`
- `load_orbis(path) -> list[CompanyRecord]` — handles merged cells, Excel serial dates
- `load_master_cleaning(path) -> list[CompanyRecord]` — header at row 7
- `deduplicate(records, dedup_domains) -> list[CompanyRecord]`
- `enrich_regions(dry_run) -> dict` — bulk-populate region + region_prep from Städte-Regionen-Matching

### `src/pipeline/region_lookup.py` (new in M17, updated M32)
- `load_region_mapping() -> dict[str, tuple[str, str]]` — lru_cache(1), reads `src/data/region_mapping.json` (486 cities, extracted from Excel once at M32 — no runtime Excel dependency)
- `lookup_region(city) -> tuple[str|None, str|None]` — city → (region, region_prep)

### `src/pipeline/enrich.py`
- `enrich_ownership_batch(profile, dry_run, limit, db_path, kb_path) -> int`
  - Step 0: use ORBIS data if gesellschafter_share_pct not null
  - Step 1: OffeneRegister free SQL API (GF name by HRB)
  - Step 2: OpenRegister.de paid API (A/B only, 11 credits, cache-first)
  - Outcomes: ownership_enriched / ownership_review_needed
- `apply_ownership_gate(profile, db_path) -> int` — M8 hard reclassification to klass=S
- `enrich_email_batch(profile, dry_run, limit, db_path, kb_path) -> int`
  - SMTP candidate testing from gesellschafter_name (8 patterns, umlaut-normalized)
  - No impressum scraping, no paid API
  - Also fills: owner_name, anrede, salutation
- `enrich_gf_cmd(args)` — M21: extract GF name from /impressum (regex + Claude CLI fallback)

### `src/pipeline/normalize.py` (new in M18)
- `title_case_german(text) -> str` — title-case with German legal form preservation (GmbH, KG, etc.)
- `restore_umlauts_city(text, lookup) -> str` — city umlaut restoration from Städte-Regionen-Matching
- `restore_umlauts_pattern(text) -> str` — conservative allowlist (straße, ärzte)
- `normalize_anrede(raw) -> str|None` — MR→Herr, MRS→Frau
- `clean_gesellschafter_name(name) -> str` — strip MR/MRS prefix, preserve DR., title-case
- `enrich_owner_name(owner_name, gesellschafter_name) -> str` — single-word owner_name → full name from gesellschafter
- `build_salutation(anrede, owner_name) -> str|None` — "Sehr geehrte[r] {Herr/Frau} {Nachname}"
- `parse_impressum_address(impressum_text) -> (street|None, plz_ort|None)` — regex extraction of street + PLZ+Stadt from impressum text
- `normalize_cmd(args)` — CLI handler: applies all normalizations to A/B non-serienbriefe records
    - Step 6b: gf_name fallback — only for lastname-only case (owner = single surname matching gf_name). Missing/corporate owner_name flagged for manual review, not auto-replaced.
    - Step 9a: impressum address fill — queries knowledge_base.db for impressum text, extracts street/PLZ+Ort into pipeline.db when fields are empty

### `src/pipeline/backfill.py` (new in M18)
- `backfill_from_excel_cmd(args)` — fill K1/K2/leistung/region from Serienbriefe Excel for matched records
- `backfill_leistung_cmd(args)` — AI-generate leistung fields via Claude CLI for records with scraped_text
- `backfill_compliments_cmd(args)` — AI-generate K1/K2 via Claude CLI, reuses export.py compliment logic

### `src/pipeline/records.py` (new in v2.1.58)

The one record per firm, deal and topic (Roman 29.12.2026). Table `entries`: subject (domain or topic), kind, text, date, by, source, closed_at. `look_up` returns the current state (a part of a name is enough when it fits one record), `add_entry` closes the entry it replaces and sets `master_stage`; it writes to an exact id, domain, name or alias only. The Repuro MCP (`CLAUDE_COWORK/repuro-mcp/`) runs it over `flyctl ssh console`: one JSON request on stdin, one JSON line back; `--db` for a copy. `deal_firms()` feeds the Phase 2 view: every firm that is or ever was a deal (a `belongs to` entry, a deal stage now or in `activity_log`, an offer or LOI logged by anyone but Chris); a note or next step alone changes nothing for Chris. For these firms `dashboard._deal_view` sends only `DEAL_PUBLIC_FIELDS`, and `_phase2_may_write` refuses changes to them. A new column of `company_records` is hidden for deal firms until it is added to `DEAL_PUBLIC_FIELDS`.

### `src/pipeline/export_pdf.py` (new in M22)
- `export_pdf_cmd(profile, dry_run, approved_only, db_path) -> Optional[Path]`
- `check_record_completeness(rec) -> list[str]` — M23 completeness gate (10 required fields)
- `estimate_letter_height(blocks) -> float` — overflow detection (max 261mm)
- Shares `_fetch_exportable_records()` with export.py

### `src/pipeline/check_letter.py` (new in M23)
- `check_letter_cmd(args)` — standalone letter quality validation
- Assembles full letter text before checking (not fragment-based)

### `src/pipeline/audit.py` (new in M12)
- `audit_dedup_cmd(args)` — cross-check DB vs Serienbriefe Excel, `--fix` mode

---

## Data Files

| File | Stage | Contents |
|------|-------|----------|
| `data/staging/00_wlw_raw.csv` | M2 | Raw WLW scraper output (input-only after ingest) — gitignored |
| `data/pipeline.db` | M3–M10 | Primary state store — all pipeline stages live here — gitignored |
| `data/knowledge_base.db` | persistent | HTTP cache (scraped text + ownership) — never deleted — gitignored |
| `data/output/serienbriefe_new_batch_{date}.xlsx` | M10 | Final export — only A/B, not already approached, not D |
| `data/output/serienbriefe_{date}.pdf` | M22 | PDF letters — one per page, all approved records |
| `src/config/sender.json` | M22 | Client branding: logo path, address lines, signatures, city |
| `src/data/region_mapping.json` | M32 | 486-city region lookup (extracted once from Excel) — committed, no runtime Excel dependency |

**No CSV staging files for M3–M10.** `pipeline.db` is the sole state store. `pipeline_stage` column tracks each record's position in the pipeline.

---

## Dashboard Template Architecture

### Template files

| Template | Purpose | Served when |
|----------|---------|-------------|
| `src/pipeline/templates/dashboard_v2.html` | v2 dashboard (default since M29) — sidebar nav, two-mode layout | Default (`python pipeline.py dashboard`) |
| `src/pipeline/templates/dashboard_v1.html` | v1 backup (5-tab console, frozen at M27) | `--v1` flag |
| `src/pipeline/templates/dashboard.html` | Original pre-fork file (kept for compatibility) | Never (legacy) |

Template selection: `_template_name()` in `dashboard.py` checks `_USE_V1` / `_USE_V2` module flags set by CLI args.

### Placeholder injection

Python reads the template and does string replacements at build time:

| Placeholder | Value |
|-------------|-------|
| `__DATA_JSON__` | JSON-serialised pipeline data (records, required_fields, dropoff, briefaktion_counts) |
| `__SERVE_MODE_JS__` | `true` / `false` for JavaScript |
| `__LIVE_BADGE__` | `LIVE` / `STATIC` header badge |
| `__DATE_STR__` | today's date (`YYYY-MM-DD`) |
| `__LOGO_IMG__` | `<img>` tag with base64 PNG, or empty string |
| `__REGION_MAPPING_JSON__` | JSON city-to-region lookup from Stadte-Regionen-Matching (M17) |
| `__LETTER_TEMPLATE__` | HTML letter template string for Brief-Vorschau rendering |
| `__HUBSPOT_PORTAL_ID__` | HubSpot portal ID (forward-compat) |
| `__CI_TOKENS__` | M41: `<style>` with the `:root` token blocks of `context/repuro-ci.css` (empty when the file is absent, e.g. on Fly) |
| `__OUT_REASONS_JSON__` | M41: JSON list of `db.OUT_REASONS` |
| `__OUT_REASON_GROUP_JSON__` | 11.12.2026: older detailed reason -> current group (`db.OUT_REASON_GROUP`), so a stored older reason shows as its group |
| `__TAXO2_JSON__` | M42: `taxonomy_v2.client_config()` (segments, roles, customers, prios, matrix, keys) |

### v2 architecture (M28/M29)

- **Two modes**: Review (BA-Prep, Lead-Liste, Drop-off, Aenderungslog) and Auswertung (Funnel, Cohorts, Klassen, Bottlenecks — placeholders until M30)
- **Design system**: CSS custom properties, Inter font, teal accent (`--spar: #0891B2`), single teal subnav bar
- **Data flow**: `_load_data()` computes `required_fields` (from `check_letter.py`) and `dropoff` (per-stage pipeline attrition), injected via `__DATA_JSON__`. Live-refreshed via `fetch('/api/data')` in serve mode. `records[].scraped_text` is an excerpt (`settings.DASHBOARD_SCRAPED_EXCERPT_CHARS`, 180 chars): the full website text is ~80% of all record bytes and only ever read by pipeline stages from `pipeline.db`; carrying it made every page load a ~8 MB JSON build and OOM-killed the 512 MB prod machine (2026-09-22).
- **Actor identity**: `localStorage.getItem('allex_actor')` (roman/flo) appended as `?actor=` to all PATCH/POST requests
- **Filter chips**: BA-Prep queue sidebar uses Fehlend/Pruefen/Gesellschafter filter chips (replaced sort chips in M28)

**Design rules for future dashboard work:**
1. New views in v2 only. v1 is frozen. Edit `dashboard_v2.html` for all UI changes.
2. New data fields: add to `_load_data()` in `dashboard.py`, reference in template.
3. `--serve` is the primary mode. Design all new views assuming `fetch('/api/data')` is available.
4. Static mode kept for one-off HTML snapshots but is secondary to serve mode.

---

## Key Invariants

- **Phase 2-only logins (10.12.2026):** the scope comes from Caddy's `X-Remote-User`: logins in `ALLEX_PHASE1_USERS` (default `roman,team`) and local runs without a login get everything; any other login (Chris) is `phase2`. For `phase2` the server builds the page per request from `_phase2_payload` (review-set firms, `PHASE2_FIELDS`, empty Phase 1 aggregates, no Serienbrief template; `__ALLEX_SCOPE__` = `phase2` limits the nav to Taxonomy), filters `/api/data` the same way, allows PATCH only with `PHASE2_PATCH_KEYS` on review-set firms (exact stored domain), refuses `/api/activity` (history holds notes and letter drafts), allows the site view only for review-set firms, and answers 403 on the lead list / Briefmarken exports, batch PATCH and every POST. `test_phase2_fields_cover_taxonomy_view` fails when the Taxonomy view starts reading a column that `PHASE2_FIELDS` lacks. The Phase 1 outreach stamps the card needs for the funnel stage (`briefaktion`, `outreach_status`, `outreach_sent_at`, `followup1_at`, `followup2_at`) are visible to Phase 2 logins on purpose (Roman 10.12.2026).

- `id = hashlib.md5(domain.encode()).hexdigest()[:12]` — stable across runs
- `already_approached = True` → never export
- `filter_pass = False` → never scrape/classify
- `klass = D` → never export (content no-fit)
- `klass = S` → never export (ownership-gated: confirmed subsidiary or PE-backed)
- `ownership_pass = None` → proceed to export
- Knowledge base is append-only — never delete cached entries, just check TTL on read
- Master Excel is NEVER modified
- All API-touching commands support `--dry-run`
- All output files are dated (e.g. `serienbriefe_new_batch_{date}.xlsx`, `dashboard_{date}.html`)
- Compliment prompts passed via stdin to claude CLI (not as CLI arg) — avoids Windows shell issues with `&`, `+`, newlines in German company names
