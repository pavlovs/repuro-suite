"""Second harvest pass: name/full-text query instead of purpose keywords (catches 'XYZ Medizintechnik GmbH' with generic purpose)."""

import orclient as oc
from harvest import BASEF, SIZE

con = oc.con
QUERIES = {
    "q_medtech": "Medizintechnik",
    "q_medical": "Medical",
    "q_medizin": "Medizin",
    "q_labor": "Labor",
    "q_praxis": "Praxis",
    "q_endo": "Endoskopie",
    "q_diagnostik": "Diagnostik",
}


def run(qname, size_name):
    filters = BASEF + SIZE[size_name]
    page, n = 1, 0
    while True:
        res = oc.search(filters, query=QUERIES[qname], page=page, per_page=100)
        if "_status" in res:
            print(f"  ERR {qname}/{size_name} p{page}: {str(res)[:200]}")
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
                    qname,
                    size_name,
                ),
            )
            n += 1
        con.commit()
        pg = res.get("pagination", {})
        if page >= (pg.get("total_pages") or 1):
            break
        page += 1
    print(f"  {qname}/{size_name}: total={pg.get('total_results')} fetched={n}")
    return n


if __name__ == "__main__":
    before = con.execute("SELECT COUNT(DISTINCT company_id) FROM hits").fetchone()[0]
    for q in QUERIES:
        for sz in ("estebitda1", "estrev8", "emp40"):
            run(q, sz)
    after = con.execute("SELECT COUNT(DISTINCT company_id) FROM hits").fetchone()[0]
    print("distinct before/after:", before, after, "credits:", oc.credits_used())
