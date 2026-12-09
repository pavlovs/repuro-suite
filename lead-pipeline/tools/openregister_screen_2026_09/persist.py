"""Persist the OpenRegister screen into the Suite: raw cache copy + query-ready tables in pipeline.db (additive only)."""

import csv
import datetime as dt
import json
import shutil
import sqlite3
from pathlib import Path

SCRATCH = Path(__file__).parent
DATA = Path(
    r"C:\Users\X1\Documents\OneDrive - Kamu Kapital\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline\data"
)
PIPE = DATA / "pipeline.db"
STAMP = dt.date.today().strftime("%Y-%m-%d")

# 1) backup pipeline.db, copy raw cache
(DATA / "backups").mkdir(exist_ok=True)
bak = DATA / "backups" / f"pipeline-backup-{STAMP}-pre-openregister.db"
if not bak.exists():
    shutil.copy2(PIPE, bak)
raw_dst = DATA / "openregister_cache.db"
shutil.copy2(SCRATCH / "or_cache.db", raw_dst)
print("backup:", bak, "| raw cache ->", raw_dst)

src = sqlite3.connect(SCRATCH / "or_cache.db")
src.row_factory = sqlite3.Row
pc = sqlite3.connect(PIPE)

# 2) screen table (one row per classified company + extras) with web verdicts
WEB = {
    "walter - cmp": (
        "STRONG",
        "Praxis-/Klinikbedarf, Distribution + Service seit 1894, Kiel",
    ),
    "euromed medizinische": (
        "STRONG",
        "Praxisbedarf-Distributor, Passau + Schmoelln, hochprofitabel",
    ),
    "medana gmbh": ("STRONG", "OP-Ausstattung + Service fuer ambulante OP-Zentren"),
    "labservice gmbh": (
        "STRONG",
        "Laboranalytik + Service fuer ~200 Arztpraxen, Berlin",
    ),
    "tms neuhaus": (
        "MEDIUM",
        "Praxisbedarf-Grosshandel, nur Verbrauch, Sohn GF seit 2022",
    ),
    "zimeda": (
        "MEDIUM",
        "Praxen + Kliniken, Distribution + Service; Absage 06/2025 Nachfolge geregelt",
    ),
    "promed medical parts": (
        "MEDIUM",
        "Radiologie-Gebrauchtgeraete + Refurb; 2M EBIT at 6M sales (Roman 06/2025)",
    ),
    "praximed": (
        "MEDIUM",
        "Praxisbedarf-Gruppe Sachsen, Sanitaetshaus-Linien, Umsatz 18,9 M EUR ORBIS",
    ),
    "wagner & munz": (
        "MEDIUM",
        "Laborfachhandel Muenchen, Umsatz 23,8 M EUR, duenne Marge",
    ),
    "arndt medizintechnik": (
        "MEDIUM",
        "Praxisbedarf + Service Augsburg, Co-Med, Add-on-Groesse",
    ),
    "wolfgang huber": ("MEDIUM", "Praxisbedarf + Rettungsdienst, Kelheim"),
    "sued-med": ("MEDIUM", "Klinik/Praxis/Pflege-Bedarf, Homecare-Anteil, Bruckmuehl"),
    "kroener": (
        "MEDIUM",
        "Distribution Spezialgeraete, Hersteller-Ueberlappung; Mailverkehr 09-10/2025",
    ),
    "baltic medizintechnik": ("MEDIUM", "Medtech-Grosshandel Rostock, wenig Daten"),
    "tapmed": ("NO", "Klinik-OP-Distribution, Veterinaer-Linie, keine Praxen"),
    "saegeling": ("NO", "ausserklinische Beatmung/Homecare"),
    "cordamed": ("NO", "Homecare-Beatmung, Saegeling-Gruppe"),
    "medika medizintechnik": (
        "NO",
        "Klinikfokus, Praxisgeschaeft 2022 abgegeben, kauft selbst zu",
    ),
    "praxisdienst nordost": ("NO", "Sanitaetshaus/Orthopaedie/Homecare-Mix"),
    "medipro": ("NO", "Homecare-Ernaehrung/Infusion"),
    "serimed": ("NO", "Sanitaetshaus, Homecare"),
    "life systems": ("NO", "PE-finanziert, Kardiotechnik-Personal Unikliniken"),
    "omnilab": ("NO", "Industrie-/Forschungslabor, EBITDA 2023 ~0"),
    "greggersen": ("NO", "Klinik-Gasversorgung, keine Praxen"),
    "hell & co": ("NO", "Sterilset-Herstellung"),
    "akula": (
        "NO",
        "Hersteller-Anteil, Reha/Pflege, unter Schwelle; GF-Wechsel 02/2026",
    ),
    "synmedico": ("NO", "Software"),
    "bekamed": ("NO", "Sanitaetshaus"),
    "1001 artikel": ("NO", "Sanitaetshaus-E-Commerce"),
    "spezimed": ("NO", "Diabetes-Retail B2C"),
    "medico-lab": ("NO", "Diabetes-Homecare-Versand"),
    "meier - medizintechnik": ("NO", "Rettungsdienst/Feuerwehr"),
    "meier-medizintechnik": ("NO", "Rettungsdienst/Feuerwehr"),
    "ils integrated": ("NO", "Industrie-Chemiereaktoren"),
    "g. heinemann": ("NO", "HNO-Hersteller"),
    "i.m.g. gmbh": ("NO", "kein Web-Footprint, Retail-Flag"),
    "labfish": ("NO", "Klinische-Studien-Vermietung"),
    "steiner gmbh chemie": ("NO", "Industrie-Chemikalien"),
    "lischka": ("NO", "Hersteller Pflegetechnik"),
    "mueller & bertram": ("NO", "Hersteller Medizingas-Geraete"),
    "müller & bertram": ("NO", "Hersteller Medizingas-Geraete"),
    "basic medical services": ("NO", "Kurierlogistik"),
    "promedizi": ("NO", "keine Website, Apotheken-Kanal"),
}


def web(name):
    n = (name or "").lower()
    for k, v in WEB.items():
        if k in n:
            return v
    return ("", "")


pc.execute("DROP TABLE IF EXISTS openregister_screen")
pc.execute(
    """CREATE TABLE openregister_screen (
        company_id TEXT PRIMARY KEY, name TEXT, city TEXT, zip TEXT, legal_form TEXT, segment TEXT, cls_verdict TEXT, cls_score INT, cls_tags TEXT,
        size_class TEXT, fy TEXT, revenue_meur REAL, ebitda_meur REAL, ebitda_proxy_meur REAL, employees INT, est_ebitda_lo REAL, est_revenue_lo REAL, emp_band_lo REAL,
        owner_names TEXT, owner_flag TEXT, max_owner_age INT, legal_owners TEXT, pipeline_contact TEXT, comed INT, web_verdict TEXT, web_reason TEXT, purpose TEXT, screened_at TEXT)"""
)
rows = list(csv.DictReader(open(SCRATCH / "shortlist.csv", encoding="utf-8")))
for r in rows:
    o = src.execute(
        "SELECT legal_names, max_age FROM own WHERE company_id=?", (r["cid"],)
    ).fetchone()
    f = src.execute(
        "SELECT ebitda_proxy FROM fin WHERE company_id=?", (r["cid"],)
    ).fetchone()
    wv, wr = web(r["name"])
    pc.execute(
        "INSERT OR REPLACE INTO openregister_screen VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            r["cid"],
            r["name"],
            r["city"],
            r["zip"],
            r["lf"],
            r["seg"],
            "FIT",
            int(r["score"] or 0),
            r["tags"],
            r["size"],
            r["fy"],
            float(r["rev"]) if r["rev"] else None,
            float(r["ebitda"]) if r["ebitda"] else None,
            f[0] if f else None,
            int(float(r["emp"])) if r["emp"] else None,
            float(r["est_e"]) if r["est_e"] else None,
            float(r["est_r"]) if r["est_r"] else None,
            float(r["emp_b"]) if r["emp_b"] else None,
            r["own"],
            r["own_flag"],
            o[1] if o else None,
            o[0] if o else None,
            r["contact"],
            1 if r["comed"] else 0,
            wv,
            wr,
            r["purpose"],
            STAMP,
        ),
    )
# add WEAK/EXCLUDE classified companies too (name-level, so nobody re-screens them)
for c in src.execute(
    "SELECT company_id, name, city, zip, legal_form, segment, verdict, score, reason, purpose FROM cls WHERE verdict!='FIT'"
):
    pc.execute(
        "INSERT OR IGNORE INTO openregister_screen (company_id, name, city, zip, legal_form, segment, cls_verdict, cls_score, cls_tags, purpose, screened_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            c[0],
            c[1],
            c[2],
            c[3],
            c[4],
            c[5],
            c[6],
            c[7],
            c[8],
            (c[9] or "")[:400],
            STAMP,
        ),
    )
# manual extras (fin/own fetched outside cls)
for f in src.execute(
    "SELECT company_id FROM fin WHERE company_id NOT IN (SELECT company_id FROM cls)"
):
    cid = f[0]
    ac = None
    for k, v in src.execute("SELECT k, v FROM cache WHERE k LIKE 'ac:%'"):
        for res in json.loads(v).get("results") or []:
            if res.get("company_id") == cid:
                ac = res
                break
        if ac:
            break
    name = ac.get("name") if ac else cid
    a = (ac or {}).get("address") or {}
    fr = src.execute(
        "SELECT fy, revenue, ebitda, ebitda_proxy, employees FROM fin WHERE company_id=?",
        (cid,),
    ).fetchone()
    o = src.execute(
        "SELECT owner_names, legal_names, max_age FROM own WHERE company_id=?", (cid,)
    ).fetchone()
    wv, wr = web(name)
    pc.execute(
        "INSERT OR IGNORE INTO openregister_screen (company_id, name, city, zip, legal_form, cls_verdict, fy, revenue_meur, ebitda_meur, ebitda_proxy_meur, employees, owner_names, legal_owners, max_owner_age, web_verdict, web_reason, screened_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            cid,
            name,
            a.get("city"),
            a.get("postal_code"),
            (ac or {}).get("legal_form"),
            "MANUAL",
            fr[0] if fr else None,
            fr[1] if fr else None,
            fr[2] if fr else None,
            fr[3] if fr else None,
            fr[4] if fr else None,
            o[0] if o else None,
            o[1] if o else None,
            o[2] if o else None,
            wv,
            wr,
            STAMP,
        ),
    )

# 3) full per-year financials (flattened) and owners
pc.execute("DROP TABLE IF EXISTS openregister_financials")
pc.execute(
    "CREATE TABLE openregister_financials (company_id TEXT, fy TEXT, revenue REAL, gross_profit REAL, ebitda REAL, ebit REAL, income_before_tax REAL, net_income REAL, employees INT, equity REAL, balance_sheet_total REAL, cash REAL, bank_debt REAL, liabilities REAL, salaries REAL, materials REAL, operating_depreciation REAL, taxes REAL, PRIMARY KEY (company_id, fy))"
)
KEYS = [
    "revenue",
    "gross_profit",
    "ebitda",
    "ebit",
    "income_before_tax",
    "net_income",
    "employees",
    "equity",
    "balance_sheet_total",
    "cash",
    "bank_debt",
    "liabilities",
    "salaries",
    "materials",
    "operating_depreciation",
    "taxes",
]
n_fin = 0
for k, v in src.execute("SELECT k, v FROM cache WHERE k LIKE 'fin:%'"):
    cid = k[4:]
    for x in json.loads(v).get("indicators") or []:
        vals = [
            x.get(key) if key == "employees" or x.get(key) is None else x[key] / 1e8
            for key in KEYS
        ]  # cents -> M EUR
        pc.execute(
            "INSERT OR REPLACE INTO openregister_financials VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, x.get("date"), *vals),
        )
        n_fin += 1
pc.execute("DROP TABLE IF EXISTS openregister_owners")
pc.execute(
    "CREATE TABLE openregister_owners (company_id TEXT, owner_name TEXT, owner_type TEXT, relation TEXT, date_of_birth TEXT, share_pct REAL, nominal REAL, legal_city TEXT, PRIMARY KEY (company_id, owner_name, relation))"
)
n_own = 0
for k, v in src.execute("SELECT k, v FROM cache WHERE k LIKE 'owners:%'"):
    cid = k[7:]
    for w in json.loads(v).get("owners") or []:
        np_ = w.get("natural_person") or {}
        lp = w.get("legal_person") or {}
        pc.execute(
            "INSERT OR REPLACE INTO openregister_owners VALUES (?,?,?,?,?,?,?,?)",
            (
                cid,
                w.get("name"),
                w.get("type"),
                w.get("relation_type"),
                np_.get("date_of_birth"),
                w.get("percentage_share"),
                w.get("nominal_share"),
                lp.get("city"),
            ),
        )
        n_own += 1
pc.execute("DROP TABLE IF EXISTS openregister_bands")
pc.execute(
    "CREATE TABLE openregister_bands AS SELECT company_id, dim, lo, hi FROM main.openregister_bands_tmp"
) if False else None
pc.execute(
    "CREATE TABLE IF NOT EXISTS openregister_bands (company_id TEXT, dim TEXT, lo REAL, hi REAL, PRIMARY KEY (company_id, dim, lo))"
)
pc.execute("DELETE FROM openregister_bands")
for b in src.execute(
    "SELECT company_id, dim, lo, hi FROM bands WHERE dim!='est_ebitda_conf'"
):
    pc.execute("INSERT OR IGNORE INTO openregister_bands VALUES (?,?,?,?)", tuple(b))
pc.commit()
print(
    "openregister_screen rows:",
    pc.execute("SELECT COUNT(*) FROM openregister_screen").fetchone()[0],
)
print(
    "openregister_financials rows:",
    n_fin,
    "| owners rows:",
    n_own,
    "| bands:",
    pc.execute("SELECT COUNT(*) FROM openregister_bands").fetchone()[0],
)
print(
    "web-verified:",
    pc.execute(
        "SELECT COUNT(*) FROM openregister_screen WHERE web_verdict!='' AND web_verdict IS NOT NULL"
    ).fetchone()[0],
)
