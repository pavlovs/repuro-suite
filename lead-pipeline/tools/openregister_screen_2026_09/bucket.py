"""Bucketed searches to attach size bands (est. EBITDA / est. revenue / employees / reported) to harvested companies."""

import orclient as oc
from harvest import BASEF, KW

con = oc.con
con.execute(
    "CREATE TABLE IF NOT EXISTS bands (company_id TEXT, dim TEXT, lo REAL, hi REAL, PRIMARY KEY (company_id, dim, lo))"
)
con.commit()

M = 100_000_000  # 1 M EUR in cents
DIMS = {
    "est_ebitda": [(1.0, 1.5), (1.5, 2.0), (2.0, 3.0), (3.0, 5.0), (5.0, 8.0)],
    "est_revenue": [(8, 12), (12, 20), (20, 35), (35, 60)],
    "revenue": [(8, 12), (12, 20), (20, 35), (35, 60)],
    "ebitda": [(1.0, 1.5), (1.5, 2.0), (2.0, 3.0), (3.0, 5.0), (5.0, 8.0)],
    "employees": [(40, 60), (60, 100), (100, 150), (150, 300)],
}
FIELD = {
    "est_ebitda": "estimated_ebitda",
    "est_revenue": "estimated_revenue",
    "revenue": "revenue",
    "ebitda": "ebitda",
    "employees": "employees",
}


def sweep(dim, lo, hi, kw_name):
    f = FIELD[dim]
    if dim == "employees":
        rng = {"field": f, "min": str(lo), "max": str(hi - 1)}
    else:
        rng = {"field": f, "min": str(int(lo * M)), "max": str(int(hi * M) - 1)}
    filters = BASEF + [{"field": "purpose", "keywords": KW[kw_name]}, rng]
    page, n = 1, 0
    while True:
        res = oc.search(filters, page=page, per_page=100)
        if "_status" in res:
            print(f"  ERR {dim} {lo}-{hi} {kw_name} p{page}: {str(res)[:200]}")
            return n
        for r in res.get("results", []):
            con.execute(
                "INSERT OR IGNORE INTO bands VALUES (?,?,?,?)",
                (r.get("company_id"), dim, lo, hi),
            )
            n += 1
        con.commit()
        pg = res.get("pagination", {})
        if page >= (pg.get("total_pages") or 1):
            break
        page += 1
    return n


def confidence(kw_name):
    for lvl in ("high", "medium", "low"):
        filters = BASEF + [
            {"field": "purpose", "keywords": KW[kw_name]},
            {"field": "estimated_ebitda", "min": str(1 * M), "max": str(8 * M)},
            {"field": "estimated_ebitda_confidence", "value": lvl},
        ]
        page = 1
        while True:
            res = oc.search(filters, page=page, per_page=100)
            if "_status" in res:
                print(f"  ERR conf {lvl} {kw_name}: {str(res)[:200]}")
                break
            for r in res.get("results", []):
                con.execute(
                    "INSERT OR IGNORE INTO bands VALUES (?,?,?,?)",
                    (
                        r.get("company_id"),
                        "est_ebitda_conf",
                        {"high": 3, "medium": 2, "low": 1}[lvl],
                        0,
                    ),
                )
            con.commit()
            pg = res.get("pagination", {})
            if page >= (pg.get("total_pages") or 1):
                break
            page += 1


if __name__ == "__main__":
    for kw in KW:
        for dim, buckets in DIMS.items():
            for lo, hi in buckets:
                n = sweep(dim, lo, hi, kw)
                print(f"{kw} {dim} {lo}-{hi}: {n}")
        confidence(kw)
    print("bands rows:", con.execute("SELECT COUNT(*) FROM bands").fetchone()[0])
    print("credits used:", oc.credits_used())
