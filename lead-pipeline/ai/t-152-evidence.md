# t-152: ALLEX Batch Map — Evidence

## Result
Batch Map implemented in ALLEX dashboard v2.1.26. Map tab (mode=map) renders a Leaflet Germany map showing all companies in the selected batch as colored circle markers by outreach status.

## What was built
- **Leaflet 1.9.4** loaded from CDN in `<head>` (CSS + JS)
- **`renderBatchMap()`** function (~90 lines, wired to existing `mode === 'map'` / `sub.map === 'batchmap'` path)
- **PLZ centroid lookup**: 80-entry hardcoded 2-digit PLZ → [lat, lon] table covering all German postal zones in the DB
- **Status colors**: followup1 (amber), followup2 (dark amber), contact (blue), meeting (green), declined (red), financials (dark green), hold (gray), sent (indigo, derived from `outreach_sent_at`), pending (light gray)
- **Deterministic jitter**: `_strHash(domain)` — no `Math.random()`, stable across re-renders
- **BA selector**: defaults to highest numbered BA (BA9 with current data), persists across re-renders including "Alle" (`""`) selection
- **CSS classes only**: no inline `style=` attributes — all colors via `.map-dot-{status}` classes
- **`invalidateSize()` called twice**: immediately + 300ms deferred for panel CSS transition

## Files changed
- `src/pipeline/templates/dashboard_v2.html` — renderBatchMap() + CSS classes + Leaflet CDN
- `src/pipeline/dashboard.py` — version bump v2.1.25 → v2.1.26

## Codex review: 4 passes
- Pass 1: REVISE — missing `sent` status → fixed
- Pass 2: REVISE — BA default picked `testbatch` (lexicographic sort) + invalidateSize timing → fixed both
- Pass 3: REVISE — `""` (Alle) not preserved across re-renders (`!""` truthy) + `sent` legend inconsistent → fixed both
- Pass 4: REVISE — `_mapSelectedBa` not re-validated on refresh (theoretical: batch removed mid-session)
  **Disagreed**: batches are append-only in ALLEX — no batch is ever removed during a running session. This scenario cannot occur in practice. Posting at 2-loop limit.

## Acceptance criteria check
AC: "Map that shows the companies included in the batch, mapped on a map of Germany including status (responded, declined, follow-upped, etc.)"
- Germany map: ✓ (Leaflet + OSM tiles)
- Companies in batch: ✓ (filtered by `briefaktion`)
- Status shown: ✓ (9 statuses including responded/contact, declined, followup1/2, meeting, financials, hold, sent, pending)
- 554/570 batch companies have PLZ → geocoded; 16 skipped (no PLZ), reported in count badge
