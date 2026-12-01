# Demand: project instructions

Hospital tender demand from TED for the MTI thesis (spec v2, SPEC-v2.md, 01.12.2026). Three tabs: Demand (block picker by MTI sector with presets, map of hospitals sized by demand a year and coloured by sector or next tender, hospital card), Competition (firms that won the selected blocks since 2022, type, owner, register staff and EBITDA, CSV), Method. One measure: hospital awards 2022 to the cut per year, held flat to 2030, in M€. Founders only; no codenames or internal notes on screen (the payload still carries the 25.11 target fit, the page does not show it).

## Run
```
python demand.py build --raw <dir of TED pages>   # raw pages from `demand.py pull --out <new dir>` (free API, no key)
python demand.py serve --port 8085                 # http://127.0.0.1:8085/
python -m pytest                                    # 22 tests; parity test needs node
```
Raw pages on Roman's machine: `C:\Users\X1\Documents\CLAUDE_COWORK\demand-map\ted_raw\2611` (equip and maint pulled 25.11.2026; it, itk and poc pulled 27.11.2026; 33,833 notices; not in OneDrive). A running server keeps the payload code in memory: restart it after code changes, or the new page breaks on the old payload.

## Blocks (spec v2, 01.12.2026)
- `src/dm/blocks.py`: one block per notice from its pool segment, then its device class; sectors and presets from thesis v22. Consumables and implants are out. The payload carries the block index (row field 17).
- Repeat award notices (same buyer, segment or class, title, lots and framework flag within 365 days, no value or the same value) are dropped in `model.dedupe`.
- Framework term: BT-537 end, BT-36 duration, the linked notice of the same procedure, then the median published term of the segment or class (30+ terms) or family; the 4-year cap only as last resort.
- Register data: `tools/register_join.py <register_pull_301126.csv>` writes `reference/register_301126.json`, joined to winners by key.

## Pools and winners (27.11.2026)
- `src/dm/pools.py`: one segment per notice (A1 to A4, B1 to B7); definitions and sources in its docstring. Pool A wins over B; a device purchase with IT on the side stays a device purchase. A4 (point-of-care device systems) is shown, never counted by default.
- Notices from the it, itk and poc pulls carry `med = False`: never in the medical view, never in the device value estimates or caps. Pool B notices get IT classes 12 to 18 (`classify.IT_CLASS`) for their own value cells and cycles.
- Buyer default: hospitals and purchasing groups (`classify.HOSPITAL_TYPES`). Insurers, physicians' associations, gematik and ministries are "Insurer or health authority" (`T_AUTH`), outside the default.
- Winners: `pools.winner_key` groups name variants; `model.winner_table` (Python) and `DM.winners` (model.js) must agree (parity test). Firm type and ownership only from `src/dm/winners.py`, each entry with its source URL; no entry means not yet classified.

## Architecture
- `src/dm/`: the model, canonical copy (load, classify, fit, targets, model). `demand-map/model/` in CLAUDE_COWORK is the superseded research copy.
- `src/db.py`: one build from raw pages into `data/demand.db` (temp file, verified, then replaced); stores per notice its size (low, high), basis (published, buyer estimate, class estimate), framework end and fit. Model totals for default cycles go into `meta`.
- `src/payload.py` + `src/server.py`: stdlib HTTP, read-only, `/api/data` gzipped.
- `static/model.js`: the page's sums (path A events, path B run-rate). It mirrors `project()` and `run_rate()`; `tests/test_parity.py` runs it under node against the Python totals. Change both or neither.

## Rules
- Target product lists come only from sourced material (CARE info memo and RFI answers, the 05.11 OEM-light workbook and exec report); every rule in `src/dm/targets.py` names its source. No product class is inferred. Where the material is silent, ask Roman.
- Values: published award value of 20 k€ or more counts; below is a placeholder. Missing: class median (low), class mean capped at p95 (high). Observed values capped at the class p99.
- Lot value is what the hospital buys, not the target's revenue.
- Dates: Python `add_years` rounds half up to match `Math.round` in model.js.

## Deploy (not done; Roman's yes needed)
Suite wiring is in place (Dockerfile, supervisord `[program:demand]`, Caddy `/demand/` with founders-only 403, landing card, MODULES.md). Fly has no raw pages: copy a locally built `demand.db` to `/data/demand.db` (sftp) or run `pull` + `build` on the machine before the first request. Suite deploy drift is a known risk: reconcile per app before a full deploy.
