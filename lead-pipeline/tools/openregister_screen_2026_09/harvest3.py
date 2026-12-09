"""Third pass: HRA legal forms (kg, ek, ohg) have no purpose text; harvest them by name tokens + size filters."""

import orclient as oc
from harvest import SIZE

con = oc.con
TOKENS = [
    "Medizintechnik",
    "Medical",
    "Medizin",
    "Medizinprodukte",
    "Medizinbedarf",
    "Praxisbedarf",
    "Ärztebedarf",
    "Arztbedarf",
    "Labor",
    "Laborbedarf",
    "Laborzentrum",
    "Laborgeräte",
    "Labortechnik",
    "Laborsysteme",
    "Laborhandel",
    "Laborservice",
    "Endoskopie",
    "Röntgen",
    "Diagnostik",
    "Diagnostika",
    "Med",
    "Medi",
    "Medic",
    "Medico",
    "Hospital",
    "Klinikbedarf",
    "Praxis",
    "Ultraschall",
    "Sonographie",
    "Chirurgie",
    "Instrumente",
    "Sterilisation",
    "Medizintechnischer",
]
LF = {"field": "legal_form", "values": ["kg", "ek", "ohg"]}


def run(tok, size_name):
    filters = [{"field": "active", "value": "true"}, LF] + SIZE[size_name]
    page, n = 1, 0
    while True:
        res = oc.search(filters, query=tok, page=page, per_page=100)
        if "_status" in res:
            print(f"  ERR {tok}/{size_name}: {str(res)[:160]}")
            return n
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
                    "hra_" + tok,
                    size_name,
                ),
            )
            n += 1
        con.commit()
        pg = res.get("pagination", {})
        if page >= (pg.get("total_pages") or 1):
            break
        page += 1
    return n


if __name__ == "__main__":
    before = con.execute("SELECT COUNT(DISTINCT company_id) FROM hits").fetchone()[0]
    for tok in TOKENS:
        tot = 0
        for sz in ("estebitda1", "estrev8", "emp40"):
            tot += run(tok, sz)
        print(f"{tok}: {tot}")
    after = con.execute("SELECT COUNT(DISTINCT company_id) FROM hits").fetchone()[0]
    print("distinct before/after:", before, after, "credits:", oc.credits_used())
