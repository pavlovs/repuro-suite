"""Rule-based fit classification of harvested purposes. Writes table cls."""

import re
import sys

import orclient as oc  # noqa: E402  (orclient already wraps stdout as utf-8)

con = oc.con
con.execute("DROP TABLE IF EXISTS cls")
con.execute(
    "CREATE TABLE cls (company_id TEXT PRIMARY KEY, name TEXT, city TEXT, zip TEXT, legal_form TEXT, purpose TEXT, filters TEXT, score INT, verdict TEXT, reason TEXT, segment TEXT)"
)

HARD_EX = [
    (
        r"orthop[äa]die|orthopädisch|sanitätshaus|sanitätsfachhandel|rehatechnik|rehabilitationstechnik|reha-technik|hilfsmittel(?!.*labor)",
        "orthopaedics/sanitaetshaus",
    ),
    (
        r"homecare|home-care|häusliche|hauskrankenpflege|pflegedienst|pflegeheim|altenpflege|betreuung von",
        "homecare/care",
    ),
    (r"apotheke|pharmazeutisch|arzneimittel|pharma(?!zie)|medikament", "pharma"),
    (r"dental|zahn|kieferorthop", "dental"),
    (r"optik|hörgerät|hörakustik|augenoptik|brille", "optics/hearing"),
    (
        r"luft- und raumfahrt|luftfahrt|automobil|rennfahrzeug|fahrzeugbau|maschinenbau(?!.*medizin)",
        "other industry",
    ),
    (
        r"betrieb von krankenhäusern|betrieb eines krankenhauses|betrieb von kliniken|medizinisches versorgungszentrum|betrieb von arztpraxen|betrieb medizinischer versorgungszentren|krankenhausbetrieb|ambulante und stationäre|betrieb von rehabilitations",
        "provider operator",
    ),
    (
        r"versicherung|bauwerken|bauträger|immobilien(?!.*medizin)|energie|photovoltaik|solar",
        "other",
    ),
    (r"tierärzt|veterinär|tiermedizin|tierarzt", "veterinary"),
    (r"kosmetik|beauty|wellness|fitness", "cosmetics"),
    (r"software|it-dienstleist|edv(?!.*medizintechnik)", "software"),
    (r"personaldienst|zeitarbeit|arbeitnehmerüberlassung", "staffing"),
    (
        r"verwaltung eigenen vermögens|halten von beteiligungen|erwerb und verwaltung von beteiligungen|holding(?!.*handel)",
        "holding",
    ),
    (r"blutspende|plasma|stammzell|gewebe|transplant", "blood/tissue"),
    (
        r"gemeinnützig|konzernverbund|universitätsklinikum|landkreis|kirchlich|caritativ|karitativ|steuerbegünstigte zwecke|für verbundene unternehmen|für andere gesellschaften",
        "group/charity service arm",
    ),
    (r"implantat|prothes|endoprothe", "implants (mfr)"),
]
POS = [
    (
        r"handel|vertrieb|großhandel|grosshandel|verkauf|distribution|import|vermietung|leasing",
        2,
        "trade",
    ),
    (
        r"wartung|instandhaltung|instandsetzung|reparatur|service|technischer dienst|prüfung|sicherheitstechnische|stk|mtk|validierung",
        2,
        "service",
    ),
    (
        r"arztpraxen|praxen|niedergelassen|ambulant|praxisbedarf|sprechstundenbedarf|praxiseinrichtung|arztbedarf",
        3,
        "ambulatory",
    ),
    (r"krankenhäuser|kliniken|klinik|krankenhaus", 1, "hospital"),
    (r"labor|laboratorien|diagnostik|analyse|analytik", 2, "lab"),
    (
        r"endoskop|ultraschall|sonograph|röntgen|bildgeb|beatmung|narkose|sterilis|aufbereitung",
        1,
        "modality",
    ),
    (
        r"medizintechnik|medizintechnisch|medizinprodukte|medizinisch|medical|ärztebedarf|arztbedarf",
        1,
        "medtech",
    ),
]
NEG = [
    (
        r"entwicklung|herstellung|produktion|fertigung|erforschung|forschung",
        -2,
        "manufacturing",
    ),
]


def classify(purpose, name):
    p = (purpose or "").lower()
    n = (name or "").lower()
    txt = p + " || " + n
    supply_words = r"medizintechnik|medizintechnisch|medizinprodukte|labor|ärztebedarf|arztbedarf|praxisbedarf|sprechstundenbedarf|medizinbedarf|verbandstoffe|medizinischer bedarf|medizinische[nr]? (?:geräte|produkte|verbrauchs)"
    for rx, why in HARD_EX:
        if re.search(rx, txt):
            # allow if ambulatory/medtech supply wording co-exists (practice wholesalers also stock Arzneimittel)
            if (
                re.search(supply_words, txt)
                and re.search(
                    r"handel|vertrieb|service|wartung|großhandel|grosshandel", txt
                )
                and why
                in (
                    "pharma",
                    "holding",
                    "software",
                    "other industry",
                    "hospital operator",
                    "provider operator",
                )
            ):
                continue
            return -9, "EXCLUDE", why, ""
    if not p.strip():
        # HRA legal forms carry no purpose text: classify from the name only
        if re.search(
            r"sanität|orthop|reha|pflege|apothek|pharma|dental|zahn|optik|hörgerät|immobil|verwaltung|beteiligung|holding|grundstück",
            n,
        ):
            return -9, "EXCLUDE", "name: non-fit", ""
        tags = ["name-only"]
        score = 0
        if re.search(
            r"medizintechnik|medical|medizin|medizinprodukte|medizinbedarf|medic|medi\b|med\b",
            n,
        ):
            score += 2
            tags.append("medtech")
        if re.search(r"labor", n):
            score += 2
            tags.append("lab")
        if re.search(r"praxis|ärzte|arzt|hospital|klinik", n):
            score += 2
            tags.append("ambulatory")
        if re.search(r"service|technik|vertrieb|handel|bedarf|systeme|zentrum", n):
            score += 1
            tags.append("trade")
        if re.search(
            r"endoskop|röntgen|ultraschall|sonograph|diagnostik|steril|chirurg|instrument",
            n,
        ):
            score += 1
            tags.append("modality")
        seg = (
            "lab"
            if "lab" in tags
            else (
                "med"
                if "medtech" in tags or "ambulatory" in tags or "modality" in tags
                else "unclear"
            )
        )
        return score, ("FIT" if score >= 3 else "WEAK"), ",".join(tags), seg
    score = 0
    tags = []
    for rx, w, tag in POS:
        if re.search(rx, txt):
            score += w
            tags.append(tag)
    for rx, w, tag in NEG:
        if re.search(rx, txt):
            score += w
            tags.append(tag)
    if "trade" not in tags and "service" not in tags:
        return score, "WEAK", "no trade/service wording", ",".join(tags)
    if (
        "manufacturing" in tags
        and "ambulatory" not in tags
        and "lab" not in tags
        and "service" not in tags
    ):
        return score, "WEAK", "manufacturer profile", ",".join(tags)
    segment = (
        "lab"
        if "lab" in tags and "ambulatory" not in tags
        else (
            "med"
            if "medtech" in tags or "ambulatory" in tags or "modality" in tags
            else "unclear"
        )
    )
    verdict = "FIT" if score >= 3 else "WEAK"
    return score, verdict, ",".join(tags), segment


rows = con.execute(
    "SELECT company_id, MIN(name), MIN(city), MIN(zip), MIN(legal_form), MIN(purpose), GROUP_CONCAT(DISTINCT kw_set||'/'||size_filter) FROM hits GROUP BY company_id"
).fetchall()
cnt = {}
for cid, name, city, z, lf, purpose, filters in rows:
    score, verdict, reason, seg = classify(purpose, name)
    con.execute(
        "INSERT OR REPLACE INTO cls VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (cid, name, city, z, lf, purpose, filters, score, verdict, reason, seg),
    )
    cnt[verdict] = cnt.get(verdict, 0) + 1
con.commit()
print("verdicts:", cnt)
print(
    "FIT by segment:",
    con.execute(
        "SELECT segment, COUNT(*) FROM cls WHERE verdict='FIT' GROUP BY segment"
    ).fetchall(),
)
if "--show" in sys.argv:
    which = sys.argv[sys.argv.index("--show") + 1]
    for r in con.execute(
        "SELECT name, city, score, reason, substr(purpose,1,220) FROM cls WHERE verdict=? ORDER BY score DESC, name",
        (which,),
    ):
        print(f"{r[2]:>3} | {r[0]} | {r[1]} | {r[3]} | {r[4]}")
