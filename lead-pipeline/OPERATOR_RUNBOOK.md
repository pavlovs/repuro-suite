# ALLEX Pipeline — Operator Runbook

Reference for running pipeline tasks via Claude Code. All commands run from the `lead-pipeline/` directory.

## Prerequisites

- Python 3.11+ with `pip install -r requirements.txt`
- `.env` file with `PIPELINE_DB_PATH` and `OPENREGISTER_API_KEY` (never blank these out)
- `flyctl` authenticated for Fly.io deployments
- DB: `data/pipeline.db` (SQLite) — the single source of truth

## Pipeline Stages (in order)

```
ingested → filtered → scraped → classified → ownership_enriched → ownership_gated → email_enriched
                                            → ownership_review_needed (manual resolution needed)
```

## Common Tasks

### 1. Add new targets (new Briefaktion)

**Input:** Excel file with target domains/names on a sheet named `BA{n}`

```bash
# Step 1 — Ingest from xlsx (creates records at 'ingested' stage)
python pipeline.py ingest --source path/to/input.xlsx --sheet BA9

# Step 2 — Filter (apply hard pre-qualification: sector, size, geography)
python pipeline.py filter --dry-run        # preview first
python pipeline.py filter

# Step 3 — Scrape websites (homepage, /leistungen, /impressum)
python pipeline.py scrape --limit 5 --dry-run   # test
python pipeline.py scrape

# Step 4 — Classify (AI: assigns klass A/B/C/D/E)
python pipeline.py classify --limit 5 --dry-run  # test
python pipeline.py classify

# Step 5 — Enrich ownership (A/B only, costs 11 OpenRegister credits each)
python pipeline.py enrich --dry-run
python pipeline.py enrich

# Step 6 — Enrich GF name from impressum (free)
python pipeline.py enrich-gf

# Step 7 — Check status
python pipeline.py status
```

### 2. Enrich specific records (e.g. recovered BA9 batch)

If records are already in the DB at `classified` stage with `filter_pass=NULL`:

```bash
# Run ownership enrichment on unprocessed A/B records
python pipeline.py enrich --dry-run
python pipeline.py enrich

# Then GF enrichment
python pipeline.py enrich-gf
```

For BA9-specific scripts (ad-hoc):
```bash
python scripts/ba9_reenrich.py          # re-enrich BA9 records
python scripts/ownership_only.py        # ownership-only pass
python scripts/stage_to_classified.py   # advance scraped→classified
```

### 3. Push the local DB to Fly prod (app `repuro-suite`, ALLEX module)

Only after a merge (section 4) and normally together with a `/deploy`. Roman reviews on Fly, so a push overwrites his edits since the last merge: pull and merge first, always.

```powershell
# PowerShell (Git Bash rewrites /data/... into a Windows path)
fly ssh console -a repuro-suite -C "sh -c 'cp /data/pipeline.db /data/pipeline-backup-$(date +%Y-%m-%d)-prePush.db'"
fly sftp shell -a repuro-suite
put data\pipeline.db /data/pipeline.db
```
Then restart ALLEX (`fly ssh console -a repuro-suite -C "supervisorctl restart allex"`, process name per `suite/supervisord.conf`) and check the row count and `pragma integrity_check` on `/data/pipeline.db` over `fly ssh console -C "python3 -c ..."`.

### 4. Pull Fly prod and merge it into the local DB (Phase 2 review loop)

```powershell
fly sftp get -a repuro-suite /data/pipeline.db data\fly_pull.db
python scripts\merge_fly_db.py --fly data\fly_pull.db            # report: sets, decisions, what would change
python scripts\merge_fly_db.py --fly data\fly_pull.db --apply    # backs up data\pipeline.db first, then merges
```
Rules: Fly-newer review edits and v2 edits win, Fly-only activity_log rows are copied and applied, local-newer rows are kept, nothing else is touched. The v2 ingests are idempotent on the merged DB:

```powershell
python pipeline.py ingest-taxo-v2 --csv data\input\261209_taxo_v2_m40.csv --dry-run
python pipeline.py ingest-taxo-v2 --csv data\input\261209_taxo_v2_m40.csv
python pipeline.py ingest-vmaster --csv data\input\261209_vmaster_rd.csv --dry-run
python pipeline.py ingest-vmaster --csv data\input\261209_vmaster_rd.csv
```

### 4b. Export ALLEX decisions into the Phase 2 master (`Repuro_Target funnel_vMaster.xlsx`)

On Fly: Taxonomy view > "Export to vMaster" (reviewed firms of the selected set; "all" = every firm), or `https://repuro-suite.fly.dev/allex/api/export-vmaster?set=vMaster`. Locally, on a pulled or merged DB:

```powershell
python pipeline.py export-vmaster --set vMaster --out data\exports\261210_vMaster.xlsx          # reviewed only
python pipeline.py export-vmaster --set vMaster --out data\exports\261210_vMaster.csv --all    # whole set, ';' CSV
```
Columns: Domain, Name, Segment, Role, Role 2, Customer, Prio, Funnel stage, Review decision, Out reason, Comment, Set by, Set at. Match into the vMaster by Domain.

### 5. Export Serienbriefe (mail merge)

```bash
# Excel export (approved targets only)
python pipeline.py export --approved-only

# PDF letters
python pipeline.py export-pdf --approved-only

# Output in: data/output/
```

### 6. Run the dashboard locally

```bash
python pipeline.py dashboard --serve
# Opens on localhost:8080
# Use dashboard to: review ownership, approve for sendout, resolve parent companies
```

### 7. Check pipeline status

```bash
python pipeline.py status
# Shows count per stage, per briefaktion, per klass
```

## Key Rules

1. **Never modify `.env` API keys** — read before any write, preserve all values
2. **DB is SQLite, not CSV** — never introduce CSV staging. `settings.py` must have `PIPELINE_DB_PATH`
3. **`--dry-run` first** on any command that hits paid APIs (OpenRegister = 11 credits/company)
4. **Fly prod is what Roman sees** — local DB may diverge. Always pull and merge (section 4) before assuming local = truth; never hand-edit the local DB while Roman reviews on Fly
5. **klass=S is ownership-excluded, not deleted** — Roman reviews S manually in dashboard
6. **Email enrichment (SMTP port 25) is blocked from residential IPs** — outsourced to freelancer

## File Map

| What | Where |
|------|-------|
| CLI entry point | `pipeline.py` |
| Pipeline modules | `src/pipeline/` (ingest, filter, scrape, classify, enrich, export, dashboard) |
| Config | `src/config/settings.py`, `.env`, `profiles/medtech_germany.json` |
| Ad-hoc scripts | `scripts/` (BA9 fixes, sync, backfill) |
| DB | `data/pipeline.db` |
| Output | `data/output/` |
| Plans/arch | `ai/ARCHITECTURE.md`, `ai/DESIGN.md`, `ai/PLAN.md` |
| Knowledge cache | `data/knowledge_base.db` (scrape + ownership cache, never delete) |

## Troubleshooting

- **"No records to process"**: check `pipeline_stage` and `filter_pass` — records may be stuck at wrong stage
- **OpenRegister 429**: rate limited, wait and retry with `--limit` to reduce batch size
- **Fly SSH fails**: check `fly auth login`, app name is `repuro-suite` (the old `repuro-pipeline` app is gone); run `fly sftp` from PowerShell, not Git Bash
- **Records at `ownership_review_needed`**: need manual resolution in dashboard (Resolve Parent button) before they advance
- **Records at `scraped` with no ID**: this is the bug that caused BA9 data loss — always assign IDs at ingest
