"""Buyer universe, buyer type, Land and device class. Buyer rules are the 25.11 map rules
(demand-map/scripts/build_map.py); class rules extend them (service class, title reclass of 'Other',
defibrillators and heart-lung machines moved out of implants)."""

import collections
import re

LAENDER = [
    "Baden-Württemberg",
    "Bayern",
    "Berlin",
    "Brandenburg",
    "Bremen",
    "Hamburg",
    "Hessen",
    "Mecklenburg-Vorpommern",
    "Niedersachsen",
    "Nordrhein-Westfalen",
    "Rheinland-Pfalz",
    "Saarland",
    "Sachsen-Anhalt",
    "Sachsen",
    "Schleswig-Holstein",
    "Thüringen",
]

CLASSES = [
    "Imaging & radiotherapy",  # 0
    "Surgery & endoscopy",  # 1
    "Anaesthesia, ventilation & ICU",  # 2
    "Diagnostics & monitoring",  # 3
    "Dialysis & infusion",  # 4
    "Beds, OR tables & furniture",  # 5
    "Sterilisation & hygiene",  # 6
    "Medical IT",  # 7
    "Dental",  # 8
    "Consumables & implants",  # 9
    "Other medical equipment",  # 10
    "Service & maintenance",  # 11
    # 12 to 18: hospital IT (pool B, src/dm/pools.py), only for notices outside the CPV 331/504 pulls
    "Managed IT and operations",  # 12
    "Security and compliance",  # 13
    "Network, data centre and cloud",  # 14
    "Clinical software",  # 15
    "Other software and licences",  # 16
    "Workplace hardware",  # 17
    "IT consulting and projects",  # 18
]
IT_CLASS = {f"B{i - 11}": i for i in range(12, 19)}
N_MED_CLASSES = 12

RULES = [
    ("331821", 2),
    ("33186", 2),  # defibrillators, heart-lung machines (moved out of implants)
    ("3314", 9),
    ("33182", 9),
    ("33183", 9),
    ("33184", 9),
    ("33185", 9),
    ("3311", 0),
    ("33151", 0),
    ("33152", 2),
    ("3316", 1),
    ("3317", 2),
    ("33157", 2),
    ("33195", 3),
    ("33124", 3),
    ("3312", 3),
    ("33181", 4),
    ("33194", 4),
    ("33192", 5),
    ("33191", 6),
    ("33197", 7),
    ("3313", 8),
]
RULES.sort(key=lambda r: -len(r[0]))
GENERIC = {
    "33100000",
    "33000000",
    "33190000",
    "33150000",
    "33180000",
    "33196000",
    "33199000",
    "33198000",
}

TITLE_RULES = [  # applied only when the CPV list gives no specific class (10)
    (
        11,
        r"wartung|instandhaltung|instandsetzung|reparatur|servicevertr|serviceleist|wartungsvertr|technischer service|prüfung nach|stk\b|mtk\b",
    ),
    (
        0,
        r"r(ö|oe)ntgen|ultraschall|sonograph|computertomogra|\bct\b|\bmrt\b|magnetresonanz|angiogra|mammogra|c-bogen|strahlenther|linearbeschleun|nuklearmed|\bpet\b|spect",
    ),
    (
        2,
        r"an(ä|ae)sthes|narkose|beatmung|intensiv|ecmo|herz-lungen|reanimation|defibrill|inkubator",
    ),
    (
        1,
        r"endoskop|operations?saal|\bop-|chirurg|laparoskop|elektrochirurg|hochfrequenzchirurg|roboter|instrumente",
    ),
    (
        3,
        r"patientenmonitor|(ü|ue)berwachung|\bekg\b|ergometr|spirometr|lungenfunktion|\beeg\b|\bemg\b|diagnostik",
    ),
    (4, r"dialyse|infusion|spritzenpump|transfusion"),
    (6, r"steril|desinfekt|reinigungs|aufbereitung|\brdg\b|autoklav"),
    (7, r"visitenwagen|\bpc\b|computer|bildschirm|\bit-"),
    (
        5,
        r"\bbett|m(ö|oe)bel|mobiliar|op-tisch|operationstisch|liege|patientenstuhl|pflegewagen",
    ),
]
TITLE_RULES = [(c, re.compile(p, re.I)) for c, p in TITLE_RULES]


EXCLUDED = -1  # not medical equipment demand (blood and plasma products)
IMPLANT_TITLE = re.compile(
    r"herzschrittmacher|implantat|endoprothes|\bstents?\b|prothese", re.I
)
SERVICE_TITLE = re.compile(
    r"dienstleistung|wartung|instandhaltung|instandsetzung|reparatur|servicevertr|serviceleist",
    re.I,
)
PURCHASE_TITLE = re.compile(
    r"liefer|beschaffung|kauf|erwerb|anschaffung|ersatz|neubau|ausstattung", re.I
)


def class_of(cpvs, text):
    """(class index, basis, determining CPV code or None). Title overrides first: implants are
    consumables, a pure service title is service; blood and plasma products are excluded."""
    specific = [
        c.strip()
        for c in cpvs
        if c.strip().startswith("331") and c.strip() not in GENERIC
    ]
    if specific and all(c.startswith("331415") for c in specific):
        return EXCLUDED, "blood products", None
    if IMPLANT_TITLE.search(text):
        return 9, "title implant", None
    if SERVICE_TITLE.search(text) and not PURCHASE_TITLE.search(text):
        return 11, "title service", None
    for code in specific:
        for pre, idx in RULES:
            if code.startswith(pre):
                return idx, "cpv", code
    if (
        cpvs
        and all(
            c.startswith("50") or c in GENERIC or not c.startswith("33") for c in cpvs
        )
        and any(c.startswith("504") or c.startswith("5042") for c in cpvs)
    ):
        if not re.search(r"lieferung|beschaffung|kauf", text, re.I):
            return 11, "cpv service only", None
    for idx, rx in TITLE_RULES:
        if rx.search(text):
            return idx, "title", None
    return 10, "none", None


LEGAL = r"\b(g?gmbh|mbh|a\.?ö\.?r\.?|k\.?ö\.?r\.?|e\.\s?v\.|ag|kg|eg|se|gag|& co\.?)(?=\s|$|,)"


def primary(b):
    b = b.split(" | ")[0]
    b = re.split(r",|\s+c/o\s+|\s+-\s+Vergabe|\s+–\s+Vergabe", b)[0]
    return re.sub(r"\s+", " ", b).strip()


def norm(b):
    b = re.sub(LEGAL, " ", primary(b).lower())
    b = re.sub(r"[–—\-./()]", " ", b)
    return re.sub(r"\s+", " ", b).strip()


HOSP = re.compile(
    r"klinik|krankenh|hospital|spital|charit|medizin|vivantes|helios|asklepios|\bsana\b|ameos|agaplesion|gesundheit",
    re.I,
)
EXCL = re.compile(
    r"bundeswehr|beschaffungsamt|polizei|feuerwehr|rettungs|bauamt|zahnmedizin\b(?!.*klinik)",
    re.I,
)
T_EKG = re.compile(
    r"prospitalia|ek.?unico|agkamed|ekk plus|clinicpartner|p\.e\.g|einkaufsgemeinschaft|einkauf (&|und) logistik|einkaufs",
    re.I,
)
T_UNI = re.compile(
    r"univer\w{0,6}klinik|universitätsmedizin|uniklinik|charit|medizinische hochschule|klinikum der universität|rechts der isar|universitäts-?herz|\blmu\b",
    re.I,
)
T_PRIV = re.compile(
    r"helios|asklepios|\bsana\b|ameos|schön klinik|rhön|mediclin|median|artemed|paracelsus|vamed",
    re.I,
)
T_CHURCH = re.compile(
    r"diakon|immanuel|caritas|marien|\bst\.|sankt|evangel|kathol|barmherzig|elisabeth|josef|franziskus|vinzenz|malteser|johanniter|agaplesion|alexianer|\bbbt\b|cellitinnen|kaiserswerth|bethel|mission|krupp|clemens",
    re.I,
)
# Codex review 25.11 (static map M3): hospital service companies and LEG tender for member hospitals;
# construction and lab companies are not hospitals; municipal markers win over saint names.
T_SVC = re.compile(
    r"service gmbh|servicegesellschaft|leistungs- und einkaufsgemeinschaft|^leg\b", re.I
)
T_NOTHOSP = re.compile(
    r"baugesellschaft|\blabor\b|labor berlin|helmholtz|forschungszentrum|krebsforschung|\bingef\b|institut f(ü|ue)r (digitale gesundheitsdaten|angewandte gesundheitsforschung)|it-services f(ü|ue)r den gesundheitsmarkt|gedikom|gesundheits- und pflegeberufe|team gesundheit",
    re.I,
)
T_PUBLIC = re.compile(
    r"städtisch|stadtkrankenhaus|klinikum der stadt|kreiskrankenhaus|kreisklinik|landkreis|kommunal",
    re.I,
)
# Statutory health insurers buy for patients, not as providers: outside the buyer universe.
T_INSURER = re.compile(r"krankenkasse|\bbkk\b|\baok\b|betriebskrankenkasse", re.I)

# 27.11.2026: statutory insurers and their IT bodies, physicians' associations, Medizinischer Dienst,
# gematik and social insurers tender large IT volumes under main activity "health" (about 1.7 B EUR of
# IT award value in the 27.11 build). They are not hospitals: own type, never matched as a hospital
# by the word "Gesundheit". A name with Klinik/Krankenhaus stays a hospital (Knappschaft Kliniken, BG Kliniken).
T_AUTH = re.compile(
    r"\bdak\b|barmer|techniker krankenkasse|\bikk\b|\bhkk\b|\bkkh\b|knappschaft|bitmarck|\bvdek\b|\bgkv\b|gkv-|ersatzkassen|krankenversicherung|pflegekasse|krankenkasse|\bbkk\b|\baok\b|kassen(ä|ae)rztlich|kassenzahn(ä|ae)rztlich|gematik|medizinischer dienst|\bmd-it\b|\bmdk\b|unfallkasse|berufsgenossenschaft|\bdguv\b|rentenversicherung|sozialversicherung|\bitsg\b|informationstechnische servicestelle|\bsbk\b|kv\.digital|mobil isc|kubus it|spectrumk|gemeinsamer bundesausschuss|robert koch|paul-ehrlich|bundesinstitut|ministerium|vergabekammer|abrechnungszentrum|bundeszentrale|landesamt|gesundheitsamt|landesgesundheitsamt|landeszentrum gesundheit|untersuchungsanstalt|iqtig|bundesforschungsinstitut|friedrich-loeffler|akademie f(ü|ue)r (ö|oe)ffentliches|(ö|oe)ffentlichen gesundheitsdi|stiftung f(ü|ue)r qualit|fachbereich \d+ - gesundheitswesen|bezirksamt|senatsverwaltung",
    re.I,
)
T_CLINIC = re.compile(r"klinik|krankenh|hospital|spital", re.I)
HOSPITAL_TYPES = [
    "University hospital",
    "Public or municipal hospital",
    "Church or non-profit",
    "Private chain",
    "Purchasing group",
]
BUYER_TYPES = HOSPITAL_TYPES + ["Insurer or health authority", "Other health buyer"]


def btype(name):
    """name is the full raw buyer string (descriptor after the comma kept), as in build_map.py."""
    if T_AUTH.search(name) and not T_CLINIC.search(name):
        return "Insurer or health authority"
    if T_EKG.search(name) or T_SVC.search(name):
        return "Purchasing group"
    if T_NOTHOSP.search(name):
        return "Other health buyer"
    if T_UNI.search(name):
        return "University hospital"
    if T_PRIV.search(name):
        return "Private chain"
    if T_PUBLIC.search(name):
        return "Public or municipal hospital"
    if T_CHURCH.search(name):
        return "Church or non-profit"
    if re.search(r"klinik|krankenh|hospital|spital|gesundheit", name, re.I):
        return "Public or municipal hospital"
    return "Other health buyer"


def in_universe(r):
    p = primary(r["buyer"])
    if EXCL.search(p) and not re.search(r"klinik|krankenh", p, re.I):
        return False
    if T_INSURER.search(r["buyer"].split(" | ")[0]) and not re.search(
        r"klinik|krankenh|hospital|spital", p, re.I
    ):
        return False
    return "health" in r["activity"] or bool(HOSP.search(p))


# Ambiguous city names that Nominatim resolved to the wrong place. TED notices carry no NUTS code or
# postcode in the pulled fields (checked 25.11.2026 over all 18,584 notices), so the city string is
# all there is. Each entry is checked against the buyers that use it.
#   Fürth: Nominatim returns Fürth (Odenwald, Kreis Bergstraße, Hessen); the TED buyers with city
#   "Fürth" (Klinikum Fürth) sit in Fürth, Bayern.
GEO_OVERRIDES = {
    "Fürth": {
        "lat": 49.4771,
        "lon": 10.9887,
        "display": "Fürth, Mittelfranken, Bayern, 90762, Deutschland",
    },
}


def geo_lookup(geo, city):
    """geo_cities.json has failed lookups ({'error': ...}); try the city, 'city, Deutschland', and the
    first part of multi-city strings, ASCII-umlaut variants included. GEO_OVERRIDES wins."""
    first = city.split("|")[0].split(",")[0].strip()
    for c in (city.strip(), first):
        if c in GEO_OVERRIDES:
            return GEO_OVERRIDES[c]
    cands = [city, f"{city}, Deutschland", first, f"{first}, Deutschland"]
    alt = first.replace("oe", "ö").replace("ue", "ü").replace("ae", "ä")
    cands += [alt, f"{alt}, Deutschland"]
    for c in cands:
        g = geo.get(c)
        if g and "lat" in g:
            return g
    return {}


def build_buyers(rows, geo):
    """Group health-sector notices by normalised buyer; attach city, Land, type, coordinates."""
    groups = collections.defaultdict(list)
    for r in rows.values():
        if r["kind"] and in_universe(r):
            groups[norm(r["buyer"])].append(r)
    buyers, dropped = {}, 0
    for key, rs in groups.items():
        names = collections.Counter(primary(r["buyer"]) for r in rs)
        name = re.sub(
            r"\s+", " ", re.sub(LEGAL, " ", names.most_common(1)[0][0], flags=re.I)
        ).strip(" ,.&-")
        cities = collections.Counter(r["city"] for r in rs if r["city"]).most_common(1)
        city = cities[0][0] if cities else ""
        g = geo_lookup(geo, city)
        parts = [x.strip() for x in g.get("display", "").split(",")]
        land = next((p for p in reversed(parts) if p in LAENDER), "")
        if "lat" not in g:
            dropped += 1
        buyers[key] = {
            "key": key,
            "name": name,
            "city": city,
            "land": land or "Unknown",
            "type": btype(
                collections.Counter(r["buyer"].split(" | ")[0] for r in rs).most_common(
                    1
                )[0][0]
            ),
            "lat": round(g["lat"], 5) if "lat" in g else None,
            "lon": round(g["lon"], 5) if "lon" in g else None,
            "notices": sorted(rs, key=lambda r: r["date"]),
        }
    return buyers, dropped
