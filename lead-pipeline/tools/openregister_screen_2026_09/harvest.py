"""Harvest candidate universe from OpenRegister search into or_cache.db table hits."""

import json
import sqlite3
import sys

import orclient as oc

con = oc.con
con.execute(
    "CREATE TABLE IF NOT EXISTS hits (company_id TEXT, name TEXT, city TEXT, zip TEXT, legal_form TEXT, active INT, purpose TEXT, kw_set TEXT, size_filter TEXT, PRIMARY KEY (company_id, kw_set, size_filter))"
)
con.commit()

KW = {
    "med": [
        "Medizintechnik",
        "Medizinprodukte",
        "medizintechnische",
        "medizintechnischen",
        "medizinischen Geräten",
        "medizinische Geräte",
        "medizinischer Geräte",
        "Praxisbedarf",
        "Praxiseinrichtung",
        "Medizinbedarf",
        "Arztbedarf",
        "Sprechstundenbedarf",
        "Endoskop",
        "Endoskopie",
        "Ultraschall",
        "Sonographie",
        "Röntgen",
        "Medizinprodukten",
        "Medical",
        "medizinischer Produkte",
        "medizinischen Produkten",
        "Klinikbedarf",
    ],
    "lab": [
        "Laborbedarf",
        "Laborgeräte",
        "Laborsysteme",
        "Laborausstattung",
        "Labortechnik",
        "Laboreinrichtung",
        "Laboreinrichtungen",
        "Analysengeräte",
        "Analysegeräte",
        "Diagnostika",
        "In-vitro",
        "Labormedizin",
        "Laborgeräten",
        "Laborprodukte",
        "Laborverbrauchsmaterial",
        "Laborchemikalien",
        "Laborautomation",
    ],
}
SIZE = {
    "rev8": [{"field": "revenue", "min": "800000000", "max": "6000000000"}],
    "emp40": [{"field": "employees", "min": "40", "max": "300"}],
    "estrev8": [
        {"field": "estimated_revenue", "min": "800000000", "max": "6000000000"}
    ],
    "estebitda1": [
        {"field": "estimated_ebitda", "min": "100000000", "max": "800000000"}
    ],
    "ebitda1": [{"field": "ebitda", "min": "100000000", "max": "800000000"}],
}
BASEF = [{"field": "active", "value": "true"}]


def run(kw_name, size_name, per_page=100):
    filters = BASEF + [{"field": "purpose", "keywords": KW[kw_name]}] + SIZE[size_name]
    page = 1
    total = None
    n = 0
    while True:
        res = oc.search(filters, page=page, per_page=per_page)
        if "_status" in res:
            print(f"  ERR {kw_name}/{size_name} p{page}: {str(res)[:300]}")
            if res.get("_status") == 400 and per_page > 50:
                return run(kw_name, size_name, per_page=50)
            return n
        pg = res.get("pagination", {})
        total = pg.get("total_results")
        for r in res.get("results", []):
            a = r.get("address") or {}
            con.execute(
                "INSERT OR IGNORE INTO hits VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    r.get("company_id"),
                    r.get("name"),
                    a.get("city"),
                    a.get("postal_code"),
                    r.get("legal_form"),
                    1 if r.get("active") else 0,
                    r.get("purpose"),
                    kw_name,
                    size_name,
                ),
            )
            n += 1
        con.commit()
        if page >= (pg.get("total_pages") or 1):
            break
        page += 1
    print(f"  {kw_name}/{size_name}: total={total} fetched={n} pages={page}")
    return n


if __name__ == "__main__":
    which = sys.argv[1:] or ["all"]
    for kw in KW:
        for sz in SIZE:
            if which != ["all"] and f"{kw}/{sz}" not in which:
                continue
            run(kw, sz)
    print(
        "distinct companies:",
        con.execute("SELECT COUNT(DISTINCT company_id) FROM hits").fetchone()[0],
    )
    print("credits used:", oc.credits_used())
