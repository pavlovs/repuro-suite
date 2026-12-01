# Demand roadmap

## Done 25.11.2026 (local, not deployed)
- TED re-pull with eForms framework flag, contract end, lot titles; model (two paths), fit layer for CARE and 9 OEM-light names, per-tender sizing; map, dossier, ranking, revenue; 13 tests incl. JS/Python parity; suite wiring.

## Done 27.11.2026 (local, not deployed)
- Pools A (point-of-care IT) and B (hospital IT and services) from three new TED pulls; segment filter; insurers and authorities as their own buyer type, hospitals by default; 137 new geocodes; Who wins it tab with firm dossier, renewals and CSV letter list; sourced winner classification table; 19 tests incl. pool and winner parity.

## Done 01.12.2026 (local, not deployed)
- Spec v2: MTI block picker with presets (thesis core, plus managed IT, full MTI, all), map coloured by sector or next tender, hospital card, Competition and Method tabs; call list, dossier, pool switch and target fit removed from the page. Repeat-notice dedupe (1,065 notices), framework term chain without the 4-year default, register join, 41 more winners typed with sources (116 in all); new type "Medical technology service firm".

## Open
- Classify the pool B long tail; lot-level winner values instead of the even split.
- Mixed IT-hardware frameworks with one medical lot count fully in pool A (small values); a lot-level split would fix it.
- Deploy on Roman's yes (demand.db to /data).
- Buyer name variants split one hospital (e.g. ANregiomed twice); merge buyer keys.
- Device service contracts without a framework flag get no dated re-tender; read their contract term.
- Nurse call and building technology need their own TED pull (other CPV codes).
- Legacy (pre-2024) winner names DE-wide from notice XML; 22 buyers without geocode.
- Other layers from the demand-map handoff: Qualitätsbericht, DIVI, Leistungsgruppen, Transformationsfonds.
- Refresh routine: monthly `pull` into a new dir + `build`.
