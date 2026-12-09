"""Rank candidates: size (reported > estimated), fit, ownership, contact history. Writes shortlist.md + shortlist.csv."""

import csv
import re
import sqlite3
import sys

import orclient as oc

con = oc.con
PIPE = r"C:\Users\X1\Documents\OneDrive - Kamu Kapital\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline\data\pipeline.db"
LEGAL = re.compile(
    r"\b(gmbh|mbh|ag|kg|co\.?|ug|e\.?k\.?|ohg|gesellschaft mit beschränkter haftung|haftungsbeschränkt|&|und|\+)\b",
    re.I,
)


def norm(n):
    n = (n or "").lower()
    n = (
        n.replace("²", "2")
        .replace("ä", "ae")
        .replace("ö", "oe")
        .replace("ü", "ue")
        .replace("ß", "ss")
    )
    n = LEGAL.sub(" ", n)
    n = re.sub(r"[^a-z0-9 ]+", " ", n)
    return " ".join(n.split())


def core(n):
    toks = [
        t
        for t in norm(n).split()
        if len(t) >= 3
        and t
        not in (
            "medizintechnik",
            "medical",
            "medizin",
            "service",
            "vertrieb",
            "vertriebs",
            "handel",
            "handels",
            "labor",
            "gmbh",
        )
    ]
    return toks[0] if toks else norm(n)


# pipeline records (contact history)
pipe = {}
try:
    pc = sqlite3.connect(PIPE)
    for r in pc.execute(
        "SELECT full_name, city, ma_count, revenue_tsd_eur, klass, prio, outreach_status, outreach_sent_at, manual_note, domain FROM company_records"
    ):
        pipe.setdefault(norm(r[0]), []).append(r)
except Exception as e:  # noqa
    print("pipeline.db not readable:", e)


def pipe_status(name, city):
    n = norm(name)
    hits = pipe.get(n) or []
    if not hits:
        c = core(name)
        hits = [
            x for k, v in pipe.items() if k.startswith(c + " ") or k == c for x in v
        ]
        hits = (
            [x for x in hits if (x[1] or "").lower() == (city or "").lower()]
            or hits[:1]
            if hits
            else []
        )
    if not hits:
        return ""
    r = hits[0]
    st = r[6] or ("sent" if r[7] else "in DB, not contacted")
    return f"{st}{' (' + (r[4] or '') + '/' + str(r[5] or '') + ')' if r[4] else ''}"


COMED = {
    norm(x): x
    for x in [
        "AKM Vertriebs-GmbH",
        "Arndt Medizintechnik GmbH",
        "Brune Medizintechnik GmbH",
        "Dammeyer + Selzer GmbH & Co. KG",
        "DocCheck Shop GmbH",
        "Füldner Medizintechnik GmbH",
        "Heine & Böhm GmbH",
        "Heldt + Wien GmbH",
        "hubrich medical GmbH & Co KG",
        "K. Egner GmbH & Co. KG",
        "Knorre & Molder GmbH",
        "Krolicki Medizintechnik GmbH & Co. KG",
        "KS Medizintechnik-Handels GmbH",
        "KVG Vertriebs-GmbH",
        "Medical Eins GmbH",
        "medical plus GmbH",
        "medica nord Vertriebs GmbH",
        "MTR GmbH Praxisplanung",
        "ProBu GmbH",
        "Retzlaff GmbH",
        "Sanitätshaus NORDlicht GmbH",
        "siramed GmbH & Co. KG",
        "Stähle & Co. GmbH",
        "Storch und Beller & Co GmbH",
        "Strätz FN GmbH",
        "Stusche GmbH",
        "TROLAB GmbH & Co. KG",
        "Wiesanha Söhngen GmbH",
        "Zimeda GmbH & Co. KG",
        "Jürgen Puppe GmbH",
        "Med. Steffen und Co. GmbH",
        "m-tec mbH",
    ]
}

SUB_RX = re.compile(
    r"deutschland|germany|europe|europa|\bgmbh deutschland|des herstellers|der firma [a-z]+ (ltd|inc|s\.a|ag|b\.v|corp)|gruppe hergestellt|konzern|verbundene",
    re.I,
)


def bands(cid):
    b = {}
    for dim, lo, hi in con.execute(
        "SELECT dim, lo, hi FROM bands WHERE company_id=? AND dim!='est_ebitda_conf'",
        (cid,),
    ):
        b[dim] = (lo, hi)
    # fallback: coarse band from the harvest filter that matched (second-pass hits have no sweep bands)
    for (sf,) in con.execute(
        "SELECT DISTINCT size_filter FROM hits WHERE company_id=?", (cid,)
    ):
        if sf == "estebitda1" and "est_ebitda" not in b:
            b["est_ebitda"] = (1.0, 8.0)
        if sf == "estrev8" and "est_revenue" not in b:
            b["est_revenue"] = (8, 60)
        if sf == "emp40" and "employees" not in b:
            b["employees"] = (40, 300)
    return b


rows = []
for c in con.execute(
    "SELECT company_id, name, city, zip, legal_form, purpose, score, verdict, reason, segment FROM cls WHERE verdict='FIT'"
):
    cid, name, city, z, lf, purpose, score, verdict, reason, seg = c
    f = con.execute(
        "SELECT fy, revenue, ebitda, ebit, ebitda_proxy, employees, equity, bst FROM fin WHERE company_id=?",
        (cid,),
    ).fetchone()
    o = con.execute(
        "SELECT natural, legal, owner_names, max_age, min_age, legal_names FROM own WHERE company_id=?",
        (cid,),
    ).fetchone()
    b = bands(cid)
    rev = f[1] if f else None
    ebitda = (f[2] if f and f[2] is not None else (f[4] if f else None)) if f else None
    emp = f[5] if f else None
    est_e = b.get("est_ebitda", (None, None))[0]
    est_r = b.get("est_revenue", (None, None))[0]
    emp_b = b.get("employees", (None, None))[0]
    # size class
    if (rev is not None and rev >= 8) or (ebitda is not None and ebitda >= 1.0):
        size = "A"
    elif est_e is not None and est_e >= 1.0:
        size = "B"
    elif (
        (est_r is not None and est_r >= 8)
        or (emp is not None and emp >= 40)
        or (emp_b is not None and emp_b >= 40)
    ):
        size = "C"
    else:
        size = "D"
    # ownership
    own = ""
    own_flag = ""
    if o:
        nat, leg, names, max_age, min_age, legal_names = o
        if nat and not leg:
            own = names
            own_flag = "family" if (max_age or 0) >= 55 else "owner-managed"
        elif leg and not nat:
            own = legal_names
            own_flag = "corporate"
        elif nat and leg:
            own = names + " | " + legal_names
            own_flag = "mixed"
    else:
        own_flag = "n/a"
    sub = "sub?" if SUB_RX.search((name or "") + " " + (purpose or "")) else ""
    contact = pipe_status(name, city)
    comed = "Co-Med" if norm(name) in COMED else ""
    rows.append(
        dict(
            cid=cid,
            name=name,
            city=city,
            zip=z,
            lf=lf,
            seg=seg,
            score=score,
            tags=reason,
            fy=f[0] if f else "",
            rev=rev,
            ebitda=ebitda,
            emp=emp,
            est_e=est_e,
            est_r=est_r,
            emp_b=emp_b,
            size=size,
            own=own,
            own_flag=own_flag,
            sub=sub,
            contact=contact,
            comed=comed,
            purpose=(purpose or "")[:160],
        )
    )

order = {"A": 0, "B": 1, "C": 2, "D": 3}
rows.sort(
    key=lambda r: (
        order[r["size"]],
        -(r["ebitda"] or r["est_e"] or 0),
        -(r["rev"] or r["est_r"] or 0),
        -r["score"],
    )
)

with open("shortlist.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)


def fmt(v, d=1):
    return "" if v is None else (f"{v:.{d}f}".replace(".", ","))


lines = [
    "| # | Company | City | Seg | Size | FY | Rev M€ | EBITDA M€ | Emp | est.EBITDA band | est.Rev band | Owner | Flag | Contact | Sub |",
    "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
]
for i, r in enumerate(rows, 1):
    if r["size"] == "D" and "--all" not in sys.argv:
        continue
    lines.append(
        f"| {i} | {r['name']} | {r['city']} | {r['seg']} | {r['size']} | {(r['fy'] or '')[:4]} | {fmt(r['rev'])} | {fmt(r['ebitda'], 2)} | {r['emp'] or ''} | "
        f"{'' if r['est_e'] is None else fmt(r['est_e']) + '+'} | {'' if r['est_r'] is None else fmt(r['est_r'], 0) + '+'} | {r['own'][:70]} | {r['own_flag']} | {r['contact']} | {r['sub']} |"
    )
open("shortlist.md", "w", encoding="utf-8").write("\n".join(lines))
print(
    "rows:",
    len(rows),
    "by size:",
    {k: sum(1 for r in rows if r["size"] == k) for k in "ABCD"},
)
print("with owners:", sum(1 for r in rows if r["own_flag"] not in ("n/a", "")))
