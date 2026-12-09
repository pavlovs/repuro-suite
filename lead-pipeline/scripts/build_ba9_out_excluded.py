"""BA9 22.09: (1) current BA9-tab state -> ALLEX (Excel non-empty wins), (2) every tab row marked OUT (...) -> prio
'Excluded' (Roman 22.09: OUT = excluded, not Prio 2), (3) duplicates of companies already contacted in an earlier
batch -> 'Excluded' with the evidence. Payload for apply_excel_state.py (local + push_excel_state_to_fly.sh).
Usage: python scripts/build_ba9_out_excluded.py <v6.xlsx copy> -> data/exports/260922_ba9_excel_state.json
"""

import json
import re
import sys
from pathlib import Path

import openpyxl

LP = Path(__file__).resolve().parent.parent
XLSX = (
    Path(sys.argv[1])
    if len(sys.argv) > 1
    else LP / "260518_Repuro_Medtech_Targets_v6.xlsx"
)
OUT = LP / "data" / "exports" / "260922_ba9_excel_state.json"
COLMAP = {
    "Name": "full_name",
    "Anrede": "anrede",
    "Salutation": "salutation",
    "Ansprechpartner": "owner_name",
    "Name Überschrift": "name_ueberschrift",
    "Name Absatz 1": "name_absatz_1",
    "Name Absatz 3": "name_absatz_3",
    "Straße": "street",
    "PLZ Ort": "plz_ort",
    "Stadt": "city",
    "Region": "region",
    "Region Brief": "region_prep",
    "Kompliment 1": "compliment_draft",
    "Kompliment 2": "compliment_2",
    "Leistung 1": "leistung_text",
    "Leistung 2": "leistung_absatz_2",
    "Mehrwerte": "mehrwerte",
    "Kategorie_neu": "klass",
    "Batch": "briefaktion",
}
# Excel cells that are wrong and must NOT overwrite the DB (grammar typo in the tab, DB already correct)
SKIP = {("mediplan-online.de", "salutation")}
# Duplicates of companies already contacted in an earlier batch (same address + owner in ALLEX)
DUPES = {
    "stk-mtk-pruefungen.de": ("BA8", "rainer-medizintechnik.de", "20.05.2026"),
    "xcelsitas.com": ("BA8", "xcelsitas.de", "20.05.2026"),
    "lmt-medshop.de": ("BA5", "lmt-med.de", "06.08.2025"),
}
ALSO_DUPE = {
    "baymedtec.com": ("BA1", "muenchen-medizintechnik.de", "10.06.2025")
}  # OUT anyway; note only


def nd(d):
    s = str(d or "").strip().lower()
    s = re.sub(r"^https?://(www\.)?", "", s)
    return s.split("/")[0].strip()


def clean(v):
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return s or None


wb = openpyxl.load_workbook(XLSX, read_only=True, data_only=True)
rows = list(wb["BA9"].iter_rows(values_only=True))
hdr = [str(h).strip() if h is not None else "" for h in rows[0]]
payload, tab_doms = [], set()
for r in rows[1:]:
    if all(v is None or str(v).strip() == "" for v in r):
        continue
    rec = dict(zip(hdr, r))
    dom = nd(rec["Domain"])
    tab_doms.add(dom)
    fields = {}
    for xl, dbf in COLMAP.items():
        v = clean(rec.get(xl))
        if v is not None and (dom, dbf) not in SKIP:
            fields[dbf] = v
    p = {
        "domain": dom,
        "fields": fields,
        "briefkopf": clean(rec.get("Firmenname Briefkopf")),
        "av_comment": clean(rec.get("AV comment")),
        "sheet_id": clean(rec.get("# (ID)")),
    }
    prio_tab = clean(rec.get("Priorität")) or ""
    if prio_tab.startswith("OUT"):
        fields["prio"] = "Excluded"
        p["note"] = (
            f"BA9-Tab v6: {prio_tab} → Excluded (RD 22.09: OUT = ausgeschlossen)"
        )
    if dom in ALSO_DUPE:
        ba, other, sent = ALSO_DUPE[dom]
        p["note"] = (
            p.get("note") or ""
        ) + f" | Duplikat: {other} bereits in {ba} kontaktiert ({sent})"
    if (
        p.get("note") and p["av_comment"]
    ):  # apply_excel_state writes ONE note per row: keep both
        p["note"] = f"AV: {p['av_comment']} | {p['note']}"
        p["av_comment"] = None
    payload.append(p)
for dom, (ba, other, sent) in DUPES.items():
    payload.append(
        {
            "domain": dom,
            "fields": {
                "prio": "Excluded",
                "reclassify_reason": f"Duplikat: bereits {ba}",
                "filter_reason": f"Duplikat lt. ALLEX: {other} in {ba} versendet {sent} (gleiche Adresse/Inhaber)",
            },
            "note": f"RD 22.09: Duplikat von {other} ({ba}, versendet {sent}) → Excluded",
        }
    )
    assert dom not in tab_doms or dom == "lmt-medshop.de", dom
json.dump(payload, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
n_out = sum(1 for p in payload if p["fields"].get("prio") == "Excluded")
print(f"rows: {len(payload)} | prio→Excluded: {n_out} -> {OUT}")
for p in payload:
    if p["fields"].get("prio") == "Excluded":
        print(f"  {p['domain']:26} {p.get('note', '')[:110]}")
