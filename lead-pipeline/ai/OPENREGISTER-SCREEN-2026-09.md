# OpenRegister anchor-target screen (08.09.2026)

**Why this exists:** 13.392 OpenRegister credits were spent on 08.09.2026 to find owner-managed medtech/lab distributors ≥ 1 M€ EBITDA after the Mantis termination. Everything fetched is persisted here so it is never paid for twice.

## Where the data lives
- `data/openregister_cache.db` — raw API responses (table `cache`, key = `search:<json>` / `fin:<company_id>` / `owners:<company_id>` / `ac:<query>`; table `credits` = spend log). Any future call through `tools/openregister_screen_2026_09/orclient.py` reads this cache first.
- `data/pipeline.db`, additive tables (company_records untouched; backup `data/backups/pipeline-backup-2026-09-08-pre-openregister.db`):
  - `openregister_screen` — 1.985 companies: register data, classifier verdict, size class (A = published revenue ≥ 8 M€ or EBITDA ≥ 1 M€; B = estimated EBITDA ≥ 1 M€; C = ≥ 40 staff or estimated revenue ≥ 8 M€), latest financials, owners + max owner age, pipeline contact status, Co-Med flag, `web_verdict`/`web_reason` for the 39 names verified by web research.
  - `openregister_financials` — 4.303 company-years (values in M€, employees as count) for 481 companies.
  - `openregister_owners` — 774 shareholder rows with dates of birth.
  - `openregister_bands` — estimated EBITDA / estimated revenue / employee bands from the bucket sweep.
- Deliverable: `CLAUDE_COWORK/_drafts/260908_Repuro_Anker-Targets_OpenRegister-Screen.md` + `..._full.csv`.

## Useful queries
```sql
-- owner-managed, EBITDA >= 1 M EUR (reported or estimated), not yet struck
SELECT name, city, ebitda_meur, est_ebitda_lo, employees, owner_names, max_owner_age, pipeline_contact, web_verdict
FROM openregister_screen WHERE owner_flag IN ('family','owner-managed','mixed')
  AND (COALESCE(ebitda_meur,0) >= 1 OR COALESCE(est_ebitda_lo,0) >= 1) AND COALESCE(web_verdict,'') != 'NO'
ORDER BY COALESCE(ebitda_meur, est_ebitda_lo) DESC;
-- multi-year trend for one company
SELECT fy, revenue, ebitda, ebit, net_income, employees, equity FROM openregister_financials WHERE company_id = ? ORDER BY fy DESC;
```

## API facts learned (save credits)
- Cloudflare bans the default Python urllib user-agent; send `User-Agent: python-httpx/0.27.0`.
- Search = 10 credits per page, ~30 results per page regardless of `per_page`. Financials / owners / company = 10 each, autocomplete = 1, UBO = 25.
- `estimated_revenue` / `estimated_ebitda` exist only as search filters, never in a response: bucket the search by ranges to get bands for free.
- HRA legal forms (GmbH & Co. KG, e.K., OHG) carry NO purpose text: keyword screens never see them. Name query is token-based and misses compound names (e.g. "Omnilab-Laborzentrum" does not match "Labor").
- Small GmbHs publish balance sheets only: revenue/EBITDA come from the estimates or from equity movement.

## Coverage gap left open
KG / e.K. universe. Next step if needed: ORBIS or Creditreform pull, NACE 46.46 + 33.13, legal form KG/e.K., then `enrich.py` on the result (10 + 10 credits per company).
