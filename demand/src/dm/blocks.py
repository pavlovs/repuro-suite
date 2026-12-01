"""MTI blocks for the thesis builder (spec v2, 01.12.2026). Sectors follow thesis v22 (slides 8, 9
and 19): service and safety checks, point-of-care systems, clinic infrastructure and fit-out,
medical devices, plus hospital IT as the second pool. Each notice gets at most one block, from its
pool segment (src/dm/pools.py) first, then its device class. Consumables and implants are out
(v22: per-patient supplies are not MTI)."""

import re

SECTORS = [
    # code, name
    ("svc", "Device service and safety checks"),
    ("poc", "Point-of-care systems"),
    ("fit", "Clinic infrastructure and fit-out"),
    ("dev", "Medical devices"),
    ("it", "Hospital IT"),
]

BLOCKS = [
    # code, sector, name
    ("svc", "svc", "Device service and safety checks"),
    ("poc_pc", "poc", "Medical PCs and displays"),
    ("poc_cart", "poc", "IT carts and mounting"),
    ("poc_iso", "poc", "Electrical isolation"),
    ("poc_sys", "poc", "Point-of-care devices"),
    ("fit_infra", "fit", "Ceiling supply units and lights"),
    ("fit_furn", "fit", "Beds, OR tables and furniture"),
    ("dev_img", "dev", "Imaging and radiotherapy"),
    ("dev_surg", "dev", "Surgery and endoscopy"),
    ("dev_icu", "dev", "Anaesthesia, ventilation and ICU"),
    ("dev_diag", "dev", "Diagnostics and monitoring"),
    ("dev_dial", "dev", "Dialysis and infusion"),
    ("dev_steri", "dev", "Sterilisation and hygiene"),
    ("dev_other", "dev", "Other devices"),
    ("it_ops", "it", "Managed IT and operations"),
    ("it_sec", "it", "Security and compliance"),
    ("it_net", "it", "Network and data centre"),
    ("it_hw", "it", "Workplace hardware"),
    ("it_clin", "it", "Clinical software"),
    ("it_sw", "it", "Other software and licences"),
    ("it_cons", "it", "IT consulting and projects"),
]
IDX = {b[0]: i for i, b in enumerate(BLOCKS)}

# Presets: thesis v22 slide 19 (core = device service plus medical IT hardware; second pool = managed
# IT for clinics) and the MTI scope as presented in Antwerp (slide 9: four sectors, big imaging out).
PRESETS = [
    ("Thesis core", ["svc", "poc_pc", "poc_cart", "poc_iso"]),
    (
        "Core plus managed IT",
        ["svc", "poc_pc", "poc_cart", "poc_iso", "it_ops", "it_sec", "it_net", "it_hw"],
    ),
    (
        "Full MTI",
        [
            "svc",
            "poc_pc",
            "poc_cart",
            "poc_iso",
            "poc_sys",
            "fit_infra",
            "fit_furn",
            "dev_surg",
            "dev_icu",
            "dev_diag",
            "dev_dial",
            "dev_steri",
            "dev_other",
        ],
    ),
    ("All tenders", [b[0] for b in BLOCKS]),
]

SEG_BLOCK = {
    "A1": "poc_pc",
    "A2": "poc_cart",
    "A3": "poc_iso",
    "A4": "poc_sys",
    "B1": "it_ops",
    "B2": "it_sec",
    "B3": "it_net",
    "B4": "it_clin",
    "B5": "it_sw",
    "B6": "it_hw",
    "B7": "it_cons",
}
# device class index (classify.CLASSES) to block; 9 consumables and implants is out
CLS_BLOCK = {
    0: "dev_img",
    1: "dev_surg",
    2: "dev_icu",
    3: "dev_diag",
    4: "dev_dial",
    5: "fit_furn",
    6: "dev_steri",
    7: "dev_other",
    8: "dev_other",
    10: "dev_other",
    11: "svc",
}
FIT_INFRA = re.compile(
    r"deckenversorg|medienversorg|versorgungseinheit|deckenstativ|op[- ]?leuchte|operationsleuchte|untersuchungsleuchte",
    re.I,
)


def block(seg, cls, med, text):
    """Block code or None. Pool segment first; medical notices by class, with ceiling supply units
    and lights moved to fit-out unless they are a service contract."""
    if seg in SEG_BLOCK:
        return SEG_BLOCK[seg]
    if not med:
        return None
    if cls != 11 and FIT_INFRA.search(text or ""):
        return "fit_infra"
    return CLS_BLOCK.get(cls)


# One line per block for the Method tab: what the rule takes, in plain words.
RULES = {
    "svc": "Maintenance, repair and safety-check contracts for medical devices",
    "poc_pc": "Medical-grade PCs, monitors and keyboards (CPV 33197000 or title keyword)",
    "poc_cart": "Ward-round and IT carts, arms, rails and mounting",
    "poc_iso": "Isolation transformers, network isolators, medical power strips",
    "poc_sys": "Cart-based ultrasound, endoscopy towers, anaesthesia workstations, ECG, lung function",
    "fit_infra": "Ceiling supply units, medical gas and power supply units, OR and examination lights (title keyword)",
    "fit_furn": "CPV 33192",
    "dev_img": "X-ray, CT, MRI, ultrasound, radiotherapy (CPV 3311, 33151)",
    "dev_surg": "CPV 3316",
    "dev_icu": "Anaesthesia, ventilation, ICU, defibrillators (CPV 3317, 33157, 33186)",
    "dev_diag": "Monitoring and functional diagnostics (CPV 3312, 33195)",
    "dev_dial": "CPV 33181, 33194",
    "dev_steri": "CPV 33191",
    "dev_other": "Dental, other medical equipment and medical IT outside the point-of-care rules",
    "it_ops": "IT operations, service desk, client and print management",
    "it_sec": "IT security, NIS2 and section 391 SGB V compliance",
    "it_net": "Network, servers, storage, data centre, cloud, telephony",
    "it_hw": "PCs, notebooks, thin clients, monitors, printers",
    "it_clin": "Hospital information, PACS, lab, documentation and medication systems",
    "it_sw": "ERP, Microsoft and other licences, other software",
    "it_cons": "IT consulting, projects and audits",
}
