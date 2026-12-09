"""Build m40_evidence2.json: per domain the two-axis classification (taxonomy v2, 09.12.2026)
from the M40 activity extraction in research.db. No LLM, mapping only.

Axis 1 Segment (what they touch): POC, FIT, MIT, DEV, OTH
Axis 2 Role (how they earn):      OEM, ASM, CDM, DST, SER
Plus role2 (secondary role), customer (from customer_segments), quotes, legacy v1 code.
Run from lead-pipeline/ (needs src.config.settings for RESEARCH_DB_PATH).
"""

import sqlite3, json, collections, re, sys

SP = r"C:\Users\RomanDobriakov\AppData\Local\Temp\claude\s\254557671688\scratchpad"
sys.path.insert(0, ".")
from src.config import settings as _st

c = sqlite3.connect(
    "file:" + str(_st.RESEARCH_DB_PATH).replace(chr(92), "/") + "?mode=ro", uri=True
)
c.row_factory = sqlite3.Row
PV = c.execute(
    "select prompt_version from profiles group by 1 order by count(*) desc limit 1"
).fetchone()[0]
MAPV = "m40-map-v2"

# ---- Axis 2: role per activity -------------------------------------------------
ROLE_OF = {
    "own_brand_medical_devices": "OEM",  # refined to ASM unless production evidence
    "contract_manufacturing_for_oems": "CDM",
    "oem_odm_supply": "CDM",
    "distribution_third_party_devices": "DST",
    "distribution_consumables": "DST",
    "rental_leasing": "DST",
    "multi_vendor_device_service": "SER",
    "safety_checks": "SER",
    "reprocessing_sterilizer_validation": "SER",
    "oem_authorised_service": "SER",
    "installation_rollout": "SER",
    "hospital_it_services": "SER",
    "it_services_general": "SER",
    "healthcare_software": "SER",
    "device_integration_connectivity": "SER",
    # clinic_infrastructure, poc_carts_mounting, medical_it_hardware, lab, non_medical: segment signals,
    # role comes from the other activities (fallback below)
}
ROLE_ORDER = [
    "CDM",
    "OEM",
    "ASM",
    "DST",
    "SER",
]  # tie order when several mains carry a role
PROD_RE = re.compile(
    r"fertig|produktion|produzier|herstell\w*\s+(wir|in)|manufactur|cnc|spritzguss|fräs|dreh|schweiß|"
    r"produktionsst|werk\b|made in germany|eigene[nr]?\s+(fertigung|produktion|entwicklung und fertigung)|"
    r"entwickelt und fertigt|entwicklung und fertigung|develop\w* and manufactur",
    re.I,
)
ASM_RE = re.compile(
    r"montage|montier|assembl|konfektion|zusammenbau|endmontage|integrat|systemintegr",
    re.I,
)

# ---- Axis 1: segment per activity -----------------------------------------------
SEG_OF = {
    "poc_carts_mounting": "POC",
    "clinic_infrastructure": "FIT",
    "medical_it_hardware": "MIT",
    "hospital_it_services": "MIT",
    "healthcare_software": "MIT",
    "device_integration_connectivity": "MIT",
    "it_services_general": "MIT",
    "own_brand_medical_devices": "DEV",
    "distribution_third_party_devices": "DEV",
    "multi_vendor_device_service": "DEV",
    "safety_checks": "DEV",
    "reprocessing_sterilizer_validation": "DEV",
    "oem_authorised_service": "DEV",
    "contract_manufacturing_for_oems": "DEV",
    "oem_odm_supply": "DEV",
    "installation_rollout": None,  # role only
    "rental_leasing": None,
    "lab_equipment_or_services": "OTH",
    "distribution_consumables": "OTH",
    "non_medical_business": "OTH",
}
SEG_ORDER = ["POC", "MIT", "FIT", "DEV", "OTH"]  # specific beats generic
CUST = {
    "hospital": "Hospital",
    "mvz_practice": "Practice",
    "care_home": "Care home",
    "rehab": "Rehab",
    "medtech_oem": "OEM",
    "dealer": "Dealer",
    "lab": "Lab",
    "public_sector": "Public sector",
    "industry_non_medical": "Industry",
    "emergency_services": "Emergency services",
    "pharma": "Pharma",
    "dental": "Dental",
    "veterinary": "Veterinary",
    "homecare_patients": "Patients (B2C)",
}


# ---- Prio matrix (taxonomy v2 §2) -----------------------------------------------
# Roman 09.12 11:00: OEM 3 everywhere, 4 in DEV and OTH, except MIT x OEM = 2; CDM unchanged;
# DEV x DST = 2; SER = 1 everywhere, 3 in OTH, FIT x SER = 2; ASM unchanged.
PRIO1 = {("POC", "ASM"), ("MIT", "ASM"), ("POC", "DST"), ("MIT", "DST"), ("POC", "SER"), ("MIT", "SER"), ("DEV", "SER")}
PRIO2 = {("MIT", "OEM"), ("FIT", "ASM"), ("DEV", "ASM"), ("FIT", "DST"), ("DEV", "DST"), ("FIT", "SER")}
PRIO3 = {("POC", "OEM"), ("FIT", "OEM"), ("POC", "CDM"), ("MIT", "CDM"), ("FIT", "CDM"), ("DEV", "CDM"), ("OTH", "SER")}
PRIO4 = {("DEV", "OEM")}


def prio_matrix(seg, role):
    """Pre-set from the segment x role matrix (taxonomy v2 §2). The matrix is a ceiling:
    1 Platform is confirmed only with owner-led and sizeable from the register."""
    if seg is None or role is None:
        return "3 Review"
    if (seg, role) in PRIO3:
        return "3 Review"
    if seg == "OTH" or (seg, role) in PRIO4:
        return "4 Out"
    if (seg, role) in PRIO1:
        return "1 Platform"
    if (seg, role) in PRIO2:
        return "2 Add-on"
    if (seg, role) in PRIO3:
        return "3 Review"
    return "3 Review"


def staff_int(v):
    import re as _re

    m = _re.search(r"(\d{1,5})", str(v or ""))
    return int(m.group(1)) if m else None


def prio_v2(seg, role, flags, staff=None):
    """Matrix cell is a ceiling. Avenue cell (1) pre-sets 1 Platform only with 20+ staff stated;
    otherwise 2 Add-on until the register says sizeable. Soft flags cap at 3 Review."""
    p = prio_matrix(seg, role)
    if p == "1 Platform" and not (staff and staff >= 20):
        p = "2 Add-on"
    if p in ("1 Platform", "2 Add-on") and any(
        f in flags for f in ("software only", "axis from secondary activity")
    ):
        return "3 Review"
    return p


acts = collections.defaultdict(list)
for r in c.execute(
    "select domain, activity, level, evidence_quote from activities where prompt_version=? "
    "order by case level when 'main' then 0 when 'secondary' then 1 else 2 end",
    (PV,),
):
    acts[r["domain"]].append((r["activity"], r["level"], r["evidence_quote"] or ""))
prim = {
    r["domain"]: r["avenue"]
    for r in c.execute(
        "select domain, avenue from avenues where mapping_version=? and primary_flag=1",
        (MAPV,),
    )
}
status = {
    r["domain"]: r["status"]
    for r in c.execute(
        "select domain, status from crawl_runs where id in (select max(id) from crawl_runs group by domain)"
    )
}
prof = {}
for r in c.execute(
    "select domain, raw_json, error from profiles where prompt_version=?", (PV,)
):
    try:
        prof[r["domain"]] = (
            json.loads(r["raw_json"]) if r["raw_json"] else {},
            r["error"],
        )
    except Exception:
        prof[r["domain"]] = ({}, r["error"])

# legacy v1 code (same rule as m40_evidence.py) for the agreement column
AV2CODE = {
    "DEV_SERVICE": "SER",
    "HOSP_IT": "MSP",
    "DEV_SALES": "DST",
    "CLINIC_INFRA": "INF",
    "CDMO": "OTH",
    "LAB": "OTH",
    "OUT": "OTH",
}


def v1code(p, mains):
    if p == "MED_IT_HW":
        return (
            "ITH"
            if "medical_it_hardware" in mains and "poc_carts_mounting" not in mains
            else "POC"
        )
    if p == "OUT" or p is None:
        if "own_brand_medical_devices" in mains:
            return "DEV"
        if "clinic_infrastructure" in mains:
            return "INF"
        return "OTH" if p == "OUT" else None
    if p == "HOSP_IT":
        return (
            "MSP"
            if (
                "hospital_it_services" in mains
                or "device_integration_connectivity" in mains
                or (
                    "it_services_general" in mains
                    and "non_medical_business" not in mains
                )
            )
            else "OTH"
        )
    return AV2CODE.get(p)


def pick(cands, order):
    """cands: list of (code, quote); return (code, quote) by order, first quote for that code."""
    for code in order:
        for cd, q in cands:
            if cd == code:
                return cd, q
    return None, None


out = {}
for d in set(list(acts) + list(prim) + list(status)):
    a = acts.get(d, [])
    p = prim.get(d)
    pj, perr = prof.get(d, ({}, None))
    mains = [x[0] for x in a if x[1] == "main"]
    secs = [x[0] for x in a if x[1] == "secondary"]
    alltext = " ".join(x[2] for x in a) + " " + (pj.get("summary_en") or "")

    # roles carried by main activities, then by secondary ones
    def roles(level_acts):
        res = []
        for act, lvl, q in a:
            if act not in level_acts:
                continue
            r = ROLE_OF.get(act)
            if not r:
                continue
            if r == "OEM":
                # own-brand maker stays OEM unless assembly evidence without production evidence,
                # or a system segment (carts, mounts, PCs, fit-out) with no production words at all
                txt = q + " " + (pj.get("summary_en") or "")
                prod = bool(PROD_RE.search(txt))
                asm = bool(ASM_RE.search(txt))
                sys_seg = any(
                    m in mains
                    for m in (
                        "poc_carts_mounting",
                        "medical_it_hardware",
                        "clinic_infrastructure",
                    )
                )
                if (asm and not prod) or (sys_seg and not prod):
                    r = "ASM"
            res.append((r, q))
        return res

    rm = roles(mains)
    rs = roles(secs)
    role, rq = pick(rm, ROLE_ORDER)
    role_basis = "main" if role else None
    if not role:
        role, rq = pick(rs, ROLE_ORDER)
        role_basis = "secondary" if role else None
    # segment-only mains without a role: infer
    if not role and mains:
        if (
            "clinic_infrastructure" in mains
            or "poc_carts_mounting" in mains
            or "medical_it_hardware" in mains
        ):
            q = next(
                (
                    x[2]
                    for x in a
                    if x[0]
                    in (
                        "clinic_infrastructure",
                        "poc_carts_mounting",
                        "medical_it_hardware",
                    )
                ),
                "",
            )
            role = (
                "OEM"
                if PROD_RE.search(q + " " + (pj.get("summary_en") or ""))
                else "DST"
            )
            rq = q
            role_basis = "inferred from segment activity"
    # role2: next distinct role among mains, then secondaries
    role2 = None
    for cd, q in rm + rs:
        if cd != role:
            role2 = cd
            break
    if role == "ASM" and role2 == "OEM":
        role2 = None

    # customers first (segment rules need them)
    cs = pj.get("customer_segments") or []
    cust = []
    for s in sorted(
        cs, key=lambda s: {"main": 0, "secondary": 1}.get(s.get("level"), 2)
    ):
        n = CUST.get(s.get("segment"), s.get("segment"))
        if n and n not in cust:
            cust.append(n)
    oems = pj.get("oem_customers_named") or []
    if oems and "OEM" not in cust:
        cust.append("OEM")
    brands = pj.get("brands_distributed") or []
    healthcare_cust = any(
        x in cust
        for x in ("Hospital", "Practice", "Care home", "Rehab", "Emergency services")
    )

    def seg_of(act):
        s = SEG_OF.get(act)
        if act == "it_services_general" and not healthcare_cust:
            return "OTH"  # general IT without healthcare customers is not medical IT
        return s

    # segment
    segc = [(seg_of(x[0]), x[2]) for x in a if x[1] == "main" and seg_of(x[0])]
    seg, sq = pick(segc, SEG_ORDER)
    seg_basis = "main" if seg else None
    if not seg:
        segc = [(seg_of(x[0]), x[2]) for x in a if x[1] == "secondary" and seg_of(x[0])]
        seg, sq = pick(segc, SEG_ORDER)
        seg_basis = "secondary" if seg else None
    # a firm whose only main is OTH but with a medtech secondary stays OTH (core business rule)
    seg2 = None
    for cd, q in [
        (seg_of(x[0]), x[2])
        for x in a
        if x[1] in ("main", "secondary") and seg_of(x[0])
    ]:
        if cd != seg and cd != "OTH":
            seg2 = cd
            break

    # flags from mains
    fl = []
    if "distribution_consumables" in mains:
        fl.append("consumables trade")
    if "lab_equipment_or_services" in mains:
        fl.append("lab")
    if "non_medical_business" in mains:
        fl.append("non-medical line")
    if (
        role in ("OEM", "ASM")
        and not PROD_RE.search((rq or "") + " " + (pj.get("summary_en") or ""))
        and not ASM_RE.search(rq or "")
    ):
        fl.append("OEM vs ASM unconfirmed")
    medtech_mains = [
        m
        for m in mains
        if m
        not in (
            "healthcare_software",
            "it_services_general",
            "non_medical_business",
            "installation_rollout",
            "rental_leasing",
        )
    ]
    if "healthcare_software" in mains and not medtech_mains:
        fl.append("software only")
    if role_basis == "secondary" or seg_basis == "secondary":
        fl.append("axis from secondary activity")
    oh = pj.get("ownership_hints") or {}
    if (
        (oh.get("pe_or_investor_name") or {}).get("value")
        if isinstance(oh.get("pe_or_investor_name"), dict)
        else oh.get("pe_or_investor_name")
    ):
        fl.append("investor named on site")
    if (
        (oh.get("group_or_parent_name") or {}).get("value")
        if isinstance(oh.get("group_or_parent_name"), dict)
        else oh.get("group_or_parent_name")
    ):
        fl.append("parent group named on site")

    out[d] = {
        "primary": p,
        "main": ", ".join(mains) if mains else None,
        "secondary": ", ".join(secs) if secs else None,
        "quote": next((x[2] for x in a if x[1] == "main" and x[2]), None)
        or next((x[2] for x in a if x[2]), None),
        "code": v1code(p, mains),
        "segment": seg,
        "segment2": seg2,
        "segment_quote": sq,
        "segment_basis": seg_basis,
        "role": role,
        "role2": role2,
        "role_quote": rq,
        "role_basis": role_basis,
        "customer": ", ".join(cust) if cust else None,
        "brands": ", ".join(brands[:6]) if brands else None,
        "oem_customers": ", ".join(oems[:6]) if oems else None,
        "cell": prio_matrix(seg, role) if (seg or role) else None,
        "prio_v2": prio_v2(
            seg,
            role,
            fl,
            staff_int(
                (pj.get("employees_stated") or {}).get("value")
                if isinstance(pj.get("employees_stated"), dict)
                else pj.get("employees_stated")
            ),
        )
        if (seg or role)
        else None,
        "flags_v2": "; ".join(fl) if fl else None,
        "summary": pj.get("summary_en"),
        "staff_stated": (pj.get("employees_stated") or {}).get("value")
        if isinstance(pj.get("employees_stated"), dict)
        else pj.get("employees_stated"),
        "crawl": status.get(d),
        "extract_error": perr,
    }

json.dump(
    out,
    open(SP + r"\m40_evidence2.json", "w", encoding="utf-8"),
    ensure_ascii=False,
    indent=0,
)
print("prompt_version", PV, "domains", len(out))
print("segment", collections.Counter(v["segment"] for v in out.values()))
print("role", collections.Counter(v["role"] for v in out.values()))
print(
    "seg x role",
    collections.Counter(
        (v["segment"], v["role"]) for v in out.values() if v["segment"]
    ).most_common(25),
)
print("cell", collections.Counter(v["cell"] for v in out.values()))
print("prio_v2", collections.Counter(v["prio_v2"] for v in out.values()))
import csv

cols = [
    "domain",
    "segment",
    "segment2",
    "role",
    "role2",
    "customer",
    "cell",
    "prio_v2",
    "flags_v2",
    "segment_quote",
    "role_quote",
    "main",
    "secondary",
    "code",
    "brands",
    "oem_customers",
    "staff_stated",
    "summary",
    "crawl",
]
w = csv.writer(
    open("data/input/261209_taxo_v2_m40.csv", "w", encoding="utf-8-sig", newline="")
)
w.writerow(cols)
for d, v in sorted(out.items()):
    w.writerow([d] + [v.get(k) for k in cols[1:]])
print("csv rows", len(out))
print("role basis", collections.Counter(v["role_basis"] for v in out.values()))
