"""Thesis pools for the December outreach (Roman 27.11.2026): every notice gets at most one pool
segment. Segment definitions come from the sources named below; CPV names from the CPV 2008
vocabulary (bau.de list). Keyword rules read title + lot titles, never descriptions.

Pool A, point-of-care IT. Source: Finding-phase brief 27.11.2026, thesis A ("carts, medical PCs and
displays, carrier systems, medical IT hardware; CARE as deal 1"), and the CARE market notes
18.11.2026 (.loop/261116-strada-hospital-tech/sizing/care_market/NOTES.md), blocks A to C:
  A1 Medical PCs, displays and input       block A, clinical computing and visualisation
  A2 IT carts and mounting                 block B, mobile and mounted workplaces
  A3 Electrical safety and isolation       block C, isolators, power strips, isolation transformers
  A4 Point-of-care device systems          Roman 18.11.2026 segment: cart ultrasound, endoscopy towers,
                                           anaesthesia workstations, mobile vital signs, PC-based ECG,
                                           ergometry, lung function. Shown, not in the pool by default.
Out, per the same notes: nursing and medication carts (furniture), ceiling supply units and
room-level power (clinic infrastructure), the device itself and what is sold with it.

Pool B, hospital IT and services. Source: brief 27.11.2026, thesis B ("operations, security, NIS2
and § 391 SGB V compliance, workplace and device fleet"), with software kept as its own segments
because Roman's 27.11 ask names it ("IT, managed services, software"):
  B1 Managed IT and operations      B2 Security and compliance    B3 Network, data centre, cloud
  B4 Clinical software              B5 Other software             B6 Workplace hardware
  B7 IT consulting and projects
"""

import re

from .classify import GENERIC

SEGMENTS = [
    # code, pool, name, short, counted in the pool by default
    ("A1", "A", "Medical PCs, displays and input", "PCs, displays", True),
    ("A2", "A", "IT carts and mounting", "Carts, mounting", True),
    ("A3", "A", "Electrical safety and isolation", "Isolation", True),
    ("A4", "A", "Point-of-care device systems", "Device systems", False),
    ("B1", "B", "Managed IT and operations", "Managed IT", True),
    ("B2", "B", "Security and compliance", "Security", True),
    ("B3", "B", "Network, data centre and cloud", "Network, DC", True),
    ("B4", "B", "Clinical software", "Clinical software", True),
    ("B5", "B", "Other software and licences", "Other software", True),
    ("B6", "B", "Workplace hardware", "Hardware", True),
    ("B7", "B", "IT consulting and projects", "IT consulting", True),
]
SEG = {s[0]: i for i, s in enumerate(SEGMENTS)}
POOLS = {
    "A": {
        "name": "Point-of-care IT",
        "thesis": "MTI point-of-care: medical PCs and displays, IT carts and mounting, electrical safety; CARE as deal 1",
        "src": "Finding-phase brief 27.11.2026, thesis A; CARE market notes 18.11.2026, blocks A to C",
    },
    "B": {
        "name": "Hospital IT and services",
        "thesis": "Managed IT services for hospitals: operations, security, NIS2 and § 391 SGB V, workplace and device fleet; software shown as its own segments",
        "src": "Finding-phase brief 27.11.2026, thesis B; Roman 27.11.2026 (IT, managed services, software)",
    },
}

# First class indices of the IT classes, appended to classify.CLASSES by classify.py.
IT_CPV = re.compile(r"^(72|48|302|503)")

# ---------- pool A ----------
SOFT_X = r"software|programmier|lizenz|labor|automatisierung"
A1_RE = re.compile(
    r"medizin\w*[- ]?(pc|computer|rechner|arbeitsplatzendger)|medical[- ]?(pc|client|computer|aio|display|monitor)|panel[- ]?pc|\baio[- ]?pc|all[- ]?in[- ]?one|med\. edv|befundmonitor|befundungsmonitor|medizinische\w* (bildschirm|display|monitor)|touch[- ]?(monitor|display|pc)|op[- ]?rechner|op[- ]?monitor|chirurgische\w* (monitor|display)|hygien\w*[- ]?tastatur|desinfizierbar\w*[- ]?tastatur|medizinische\w* tastatur|tablet[- ]?(h(ü|ue)lle|case|schutz)",
    re.I,
)
A2_RE = re.compile(
    r"visitenwagen|dokumentationswagen|it[- ]?wagen|edv[- ]?wagen|pc[- ]?wagen|computerwagen|notebook[- ]?wagen|laptop[- ]?wagen|mobile (pc|arbeitsstation|arbeitspl|edv)|digitale? visite|tragarm|ger(ä|ae)tehalter|halterungssystem|tr(ä|ae)gersystem|wandhalter|montage(system|l(ö|oe)sung)|schienensystem",
    re.I,
)
A2_X = re.compile(r"kopfhalter|deckenversorg|deckenstativ|versorgungseinheit", re.I)
A3_RE = re.compile(
    r"netzwerkisolator|galvanische trennung|trenntransformator|trenntrafo|medizinische\w* steckdosenleiste|steckdosenleiste|mehrfachsteckdose",
    re.I,
)
A4_RULES = [  # the CARE "thesis" rules in targets.py, same text and exclusions
    (
        re.compile(
            r"an(ä|ae)sthesie[- ]?(arbeitspl|ger(ä|ae)t|system|einheit)|narkose[- ]?(ger(ä|ae)t|arbeitspl|system)",
            re.I,
        ),
        None,
    ),
    (
        re.compile(
            r"endoskopie[- ]?(turm|t(ü|ue)rme|system|einheit|ausstattung|technik|arbeitspl|ger(ä|ae)t)|video[- ]?endoskop|endosonograph",
            re.I,
        ),
        re.compile(r"aufbereitung|reinigung|desinfekt", re.I),
    ),
    (
        re.compile(r"ultraschall|sonograph", re.I),
        re.compile(
            r"hochfokus|hifu|therapie|lithotrip|reinigung|kleintier|ultraschallbad",
            re.I,
        ),
    ),
    (
        re.compile(
            r"\bekg[- ]?(ger(ä|ae)t|system|arbeitspl)|elektrokardiogra|ergometr|spiroergo|lungenfunktion|spirometr|vitaldaten|transportmonitor",
            re.I,
        ),
        re.compile(r"elektrode", re.I),
    ),
]
SERVICE_X = re.compile(
    r"wartung|instandhaltung|instandsetzung|reparatur|servicevertr|serviceleist",
    re.I,
)


def _pool_a(n, cls, tl):
    """Segment code or None. Service contracts never count as product demand."""
    if cls == 11 or SERVICE_X.search(tl):
        return None
    if A3_RE.search(tl):
        return "A3"
    if A2_RE.search(tl) and not A2_X.search(tl):
        return "A2"
    if A1_RE.search(tl) and not re.search(SOFT_X, tl, re.I):
        return "A1"
    specific = [
        c for c in n["cpv"] if c.startswith("331") and c not in GENERIC
    ]  # CPV 33197000 Computerausrüstung für die Medizin as the only device code
    if specific and all(c.startswith("33197") for c in specific):
        if not re.search(
            SOFT_X
            + r"|wagen|halterung|halter\b|tragarm|montage|mikrofon|diktier|pacs|\bris\b|archiv",
            tl,
            re.I,
        ):
            return "A1"
    if cls in (9, 11) or not any(c.startswith("331") for c in n["cpv"]):
        return None
    for rx, ex in A4_RULES:
        if rx.search(tl) and not (ex and ex.search(tl)):
            return "A4"
    return None


# ---------- pool B ----------
B_TITLE = [  # applied in this order, first hit wins
    (
        "B2",
        r"it[- ]?sicherheit|informationssicherheit|cyber|security|\bsoc\b|\bsiem\b|\bisms\b|nis[- ]?2|kritis|\bb3s\b|penetration|pentest|schwachstellen|firewall|virenschutz|antivir|endpoint[- ]?(protection|security|detection)|\bedr\b|\bxdr\b|angriffserkennung|§ ?391|notfallmanagement|awareness",
    ),
    (
        "B4",
        r"krankenhausinformationssystem|\bkis\b|\bpacs\b|\bris\b|\blis\b|laborinformationssystem|radiologieinformationssystem|patientendatenmanagement|\bpdms\b|klinische\w* (dokumentation|arbeitsplatz|informationssystem)|pflegedokumentation|elektronische\w* (patientenakte|patientenkurve|fieberkurve|dokumentation)|medikation|arzneimitteltherapiesicherheit|\bamts\b|patientenportal|entlassmanagement|telemedizin|khzg|krankenhauszukunft|digitale\w* (patientenakte|kurve|aufkl(ä|ae)rung)|\bepa\b|archivsystem|langzeitarchiv|bildarchiv|befundung|spracherkennung|diktat|termin(management|vergabe)|bettenmanagement|op[- ]?planung|patientenaufnahme|codier|dokumentenmanagement\w* (klinik|patient)",
    ),
    (
        "B1",
        r"\bbetrieb\b|betriebsf(ü|ue)hrung|managed|outsourcing|service[- ]?desk|helpdesk|help[- ]?desk|user[- ]?help|anwenderbetreuung|anwendersupport|it[- ]?support|vor[- ]?ort[- ]?(service|support)|client[- ]?management|arbeitsplatz[- ]?(service|management|betreuung)|rollout|druck(er)?[- ]?(service|dienst|management|l(ö|oe)sung)|managed print|it[- ]?dienstleistung|it[- ]?services?\b|it[- ]?betreuung|systembetreuung|administration|wartung|it[- ]?infrastrukturbetrieb",
    ),
    (
        "B3",
        r"netzwerk|\blan\b|\bwlan\b|\bwan\b|switch|router|rechenzentrum|server|storage|speichersystem|backup|datensicherung|virtualisierung|cloud|hosting|housing|colocation|glasfaser|verkabelung|telefon|\bvoip\b|kommunikationsanlage|ucc?\b",
    ),
    (
        "B7",
        r"beratung|consulting|projektmanagement|projektsteuerung|konzept|strategie|planungsleistung|ausschreibungsbegleitung|gutachten|analyse",
    ),
    (
        "B6",
        r"notebook|laptop|desktop|thin[- ]?client|\bpcs?\b|arbeitsplatzrechner|arbeitsplatzcomputer|monitor|bildschirm|drucker|multifunktionsger(ä|ae)t|tablet|smartphone|mobilger(ä|ae)t|hardware",
    ),
    (
        "B5",
        r"software|lizenz|\berp\b|\bsap\b|microsoft|m365|office 365|personalmanagement|zeiterfassung|dienstplan|finanzbuchhaltung|controlling|einkaufssystem|warenwirtschaft",
    ),
]
B_TITLE = [(c, re.compile(p, re.I)) for c, p in B_TITLE]

B_CPV = [  # longest prefix wins; CPV 2008 names
    ("48180", "B4"),  # Medizinische Softwarepakete
    ("48814", "B4"),  # Medizinische Informationssysteme
    ("4873", "B2"),  # Sicherheitssoftwarepaket
    ("4876", "B2"),  # Virenschutzsoftwarepaket
    ("4882", "B3"),  # Server
    ("4880", "B3"),  # Informationssysteme und Server
    ("48", "B5"),  # Softwarepaket und Informationssysteme
    ("7225", "B1"),  # System- und Unterstützungsdienste
    ("72253", "B1"),  # Helpdesk und Unterstützung
    ("7226", "B5"),  # Software-bezogene Dienste
    ("7221", "B5"),  # Programmierung von Softwarepaketen
    ("7223", "B5"),  # Entwicklung von kundenspezifischer Software
    ("7224", "B5"),  # Systemanalyse und Programmierung
    ("7222", "B7"),  # Beratung im Bereich Systeme und technische Beratung
    ("7221", "B5"),
    ("722", "B5"),  # Softwareprogrammierung und -beratung
    ("721", "B7"),  # Hardwareberatung
    ("7215", "B7"),  # Computer-Audit und Hardwareberatung
    ("723", "B3"),  # Datendienste
    ("724", "B3"),  # Internetdienste
    ("727", "B3"),  # Computernetzdienste
    ("725", "B1"),  # Computerbezogene Dienstleistungen
    ("7251", "B1"),  # Computerbezogene Managementdienste
    ("7254", "B1"),  # Computer-Upgrade
    ("726", "B1"),  # Computerunterstützung und -beratung
    ("728", "B7"),  # Computer-Audit und -Tests
    ("729", "B3"),  # Computer-Backup und Katalogumstellung
    (
        "72",
        "B7",
    ),  # IT-Dienste: Beratung, Software-Entwicklung, Internet und Hilfestellung
    ("30211", "B3"),  # Großrechner
    ("30233", "B3"),  # Datenträger- und Speichergeräte
    ("302", "B6"),  # Computeranlagen und Zubehör
    (
        "503",
        "B1",
    ),  # Reparatur, Wartung von PCs, Büro-, Telekommunikations- und audiovisuellen Geräten
]
B_CPV.sort(key=lambda r: -len(r[0]))
B_ORDER = ["B4", "B2", "B1", "B3", "B5", "B6", "B7"]  # tie-break among CPV votes
GENERIC_IT = {"72000000", "48000000", "30200000", "30000000", "50300000"}


def _cpv_seg(code):
    for pre, s in B_CPV:
        if code.startswith(pre):
            return s
    return None


def _pool_b(n, cls, tl):
    it = [c for c in n["cpv"] if IT_CPV.match(c)]
    if not it:
        return None
    device = [
        c
        for c in n["cpv"]
        if c.startswith("331") and c not in GENERIC and not c.startswith("33197")
    ]
    if device and cls != 7:
        return None  # a device purchase with IT on the side stays a device purchase
    for code, rx in B_TITLE:
        if rx.search(tl):
            return code
    votes = {}
    for c in it:
        if c in GENERIC_IT:
            continue
        s = _cpv_seg(c)
        if s:
            votes[s] = votes.get(s, 0) + 1
    if votes:
        return sorted(votes, key=lambda s: (-votes[s], B_ORDER.index(s)))[0]
    return _cpv_seg(it[0]) or "B7"


def segment(n, cls):
    """Pool segment code (A1..A4, B1..B7) or None. Pool A wins over pool B: a medical PC is
    point-of-care IT even when tendered under an IT code."""
    tl = (n["title"] + " | " + n["lots"]).lower()
    return _pool_a(n, cls, tl) or _pool_b(n, cls, tl)


# ---------- winners ----------
WLEGAL = re.compile(
    r"\b(gmbh|mbh|ag|kg|kgaa|se|ug|ohg|gbr|e\.?\s?k\.?|e\.?\s?v\.?|ltd|limited|inc|llc|b\.?v\.?|s\.?a\.?|s\.?r\.?l\.?|n\.?v\.?|plc|co|& co|und co|haftungsbeschr(ä|ae)nkt)\b\.?",
    re.I,
)
# Group variants of the same company under one key (names only; no claim about the company).
ALIASES = [
    (r"\bbechtle\b", "bechtle"),
    (r"\bcancom\b", "cancom"),
    (r"\bcomputacenter\b", "computacenter"),
    (r"\bdedalus\b", "dedalus"),
    (r"compugroup|\bcgm\b", "compugroup medical"),
    (r"\bnexus\b", "nexus"),
    (r"\bmeierhofer\b", "meierhofer"),
    (r"t-systems|deutsche telekom|telekom deutschland", "telekom t-systems"),
    (r"\bsva\b|system vertrieb alexander", "sva"),
    (r"\bmaterna\b", "materna"),
    (r"\bfujitsu\b", "fujitsu"),
    (r"\bdell\b", "dell"),
    (r"hewlett|\bhp\b|\bhpe\b", "hp"),
    (r"\blenovo\b", "lenovo"),
    (r"\bsiemens healthineers\b|\bsiemens healthcare\b", "siemens healthineers"),
    (r"\bphilips\b", "philips"),
    (r"\bagfa\b", "agfa"),
    (r"\bsectra\b", "sectra"),
    (r"\bx-tention\b", "x-tention"),
    (r"\boracle\b|\bcerner\b", "oracle cerner"),
    (r"\bsap\b", "sap"),
    (r"\bmicrosoft\b", "microsoft"),
    (r"\batos\b", "atos"),
    (r"\bkyocera\b", "kyocera"),
    (r"konica minolta", "konica minolta"),
    (r"\bricoh\b", "ricoh"),
    (r"\bcanon\b", "canon"),
    (r"\bdr(ä|ae|a)ger\b", "draeger"),
    (r"\bgeneral electric\b|\bge healthcare\b|\bge medical\b", "ge healthcare"),
    (r"\bolympus\b", "olympus"),
    (r"\bkarl storz\b", "karl storz"),
    (r"\bsoftwareone\b|software one", "softwareone"),
    (r"\bcomparex\b", "comparex"),
    (r"\bdatagroup\b", "datagroup"),
    (r"\bnetgo\b", "netgo"),
    (r"\bitebo\b", "itebo"),
    (r"\bi-solutions\b", "i-solutions"),
    (r"\bmednovo\b", "mednovo"),
    (r"\bvivantes\b", "vivantes"),
    (r"\bm(ä|ae)rz\b.*(network|internetwork)", "maerz network services"),
    (r"\bacp\b.*\bsolution", "acp it solutions"),
    (r"hansen\s*(&|und)?\s*gieraths", "hansen gieraths"),
    (r"research industrial system", "rise"),
    (r"\bkpmg\b", "kpmg"),
    (r"\bdeloitte\b", "deloitte"),
    (r"\bey consulting\b|ernst\s*&\s*young", "ey"),
    (r"\bpwc\b|pricewaterhouse", "pwc"),
    (r"\baxians\b", "axians"),
    (r"\breply\b", "reply"),
    (r"\bcontrolware\b", "controlware"),
    (r"\bconcat\b", "concat"),
    (r"\bmsg\b.*(systems|life|nexinsure|services)|^msg\b", "msg"),
    (r"\binovis\b", "inovis medical"),
    (r"\bintegrion\b", "integrion"),
    (r"\balphatron\b", "alphatron medical"),
]
ALIASES = [(re.compile(p, re.I), k) for p, k in ALIASES]
PLACEHOLDER = re.compile(
    r"^(vertragspartner|auftragnehmer|bieter\w*|bietergemeinschaft|siehe .*|n/?a|keine angabe\w*|unbekannt|diverse|verschiedene|current system \d+|s\. ?o\.?|tbd)$",
    re.I,
)


def winner_key(name):
    """Normalised grouping key for a winner name, or '' for a placeholder."""
    s = re.sub(r"\s+", " ", name or "").strip()
    if len(s) < 3 or re.fullmatch(r"[\d\W_]+", s) or PLACEHOLDER.match(s.strip(" .")):
        return ""
    for rx, k in ALIASES:
        if rx.search(s):
            return k
    s = s.lower().split(",")[0]
    s = re.sub(r"gesellschaft mit beschr(ä|ae)nkter haftung", " ", s)
    s = WLEGAL.sub(" ", s)
    s = re.sub(r"[–—\-./()&+'\"]", " ", s)
    s = re.sub(r"\b(deutschland|germany)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()
