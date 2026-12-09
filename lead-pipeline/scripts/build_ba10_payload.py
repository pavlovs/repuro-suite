"""Build the BA10 ingest payload from the BA10 tab + pre-OpenRegister evidence (23.09.2026).

Inputs:  260518_Repuro_Medtech_Targets_v6.xlsx (tab BA10: Source, Domain_clean, Type)
         data/exports/260923_ba10_evidence.json (per domain: legal name, Rechtsform, register, PLZ/Ort, GF,
         MA + source, duplicate-of, notes; assembled from Impressum scrape, register cache, web check)
Output:  data/exports/260923_ba10_payload.json  -> scripts/ingest_batch_payload.py

Prio rule (same as BA9, target band 20-100 MA):
  duplicate of an already-contacted company -> Excluded, "Duplikat: bereits BAx (<domain>)"
  Einzelunternehmen / GbR / e.K. / UG        -> Excluded, "OUT (Rechtsform): <form>"
  size small (MA or bracket upper bound < 20) -> Prio 2 (small), "Zu klein: <20 MA lt. <source>"
  size big (MA > 100)                          -> Prio 2 (big),   "Zu groß: >100 MA lt. <source>"
  else (20-100 or unknown)                   -> Prio 1 (unknown = MA offen, OpenRegister pending)
"""

import json
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.pipeline.category_defaults import apply_category_defaults  # noqa: E402

XLSX = ROOT / "260518_Repuro_Medtech_Targets_v6.xlsx"
EVID = ROOT / "data/exports/260923_ba10_evidence.json"
OUT = ROOT / "data/exports/260923_ba10_payload.json"
OUT_RF = {"Einzelunternehmen", "GbR", "e.K.", "UG"}

ev = json.load(open(EVID, encoding="utf-8"))
ws = openpyxl.load_workbook(XLSX, read_only=True, data_only=True)["BA10"]
records, skipped = [], []
for r in ws.iter_rows(min_row=3, values_only=True):
    dom = (r[3] or "").strip().lower()
    if not dom:
        continue
    if dom not in ev:  # tab rows added after the 23.09 triage: not yet researched
        skipped.append(dom)
        continue
    e = ev[dom]
    klass = r[5]
    f = {
        "full_name": e["name"],
        "impressum_name": e["name"],
        "klass": klass,
        "rechtsform": e["rechtsform"],
        "hrb_number": e["register"],
        "plz_ort": e["plz_ort"],
        "city": e["plz_ort"][6:],
        "gf_name": e["gf"],
        "ma_count": e["ma"],
    }
    if e.get(
        "prio_override"
    ):  # profile misfit that is not about size (liquidation, holding, non-medical ...)
        f["prio"], f["reclassify_reason"] = e["prio_override"], e["reason"]
    elif e.get("dup_of"):
        f["prio"], f["reclassify_reason"] = (
            "Excluded",
            f"Duplikat: bereits {e['dup_of']}",
        )
    elif e["rechtsform"] in OUT_RF:
        f["prio"], f["reclassify_reason"] = (
            "Excluded",
            f"OUT (Rechtsform): {e['rechtsform']}",
        )
    elif e["size"] == "small":
        f["prio"], f["reclassify_reason"] = (
            "Prio 2 (small)",
            e.get("reason") or f"Zu klein: <20 MA lt. {e['ma_kind']}",
        )
    elif e["size"] == "big":
        f["prio"], f["reclassify_reason"] = (
            "Prio 2 (big)",
            f"Zu groß: >100 MA lt. {e['ma_kind']}",
        )
    else:
        f["prio"], f["reclassify_reason"] = "Prio 1", None
    f["filter_reason"] = e["ma_evidence"] or "MA offen (vor OpenRegister)"
    f["manual_note"] = "BA10 Vorprüfung 23.09: " + "; ".join(
        x for x in [f"Quelle {r[1]}", e["ma_evidence"], e.get("note")] if x
    )
    defaults = {
        k: None
        for k in (
            "leistung_text",
            "leistung_absatz_2",
            "mehrwerte",
            "gruppe_1",
            "gruppe_2",
        )
    }
    apply_category_defaults(defaults, klass)
    f.update({k: v for k, v in defaults.items() if v})
    records.append({"domain": dom, "fields": f})

json.dump(
    {"briefaktion": "BA10", "records": records},
    open(OUT, "w", encoding="utf-8"),
    ensure_ascii=False,
    indent=1,
)
print(len(records), "records ->", OUT, "| skipped (no evidence yet):", len(skipped))
