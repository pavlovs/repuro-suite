"""Target definitions for the fit layer. Every product rule cites its source; nothing is inferred
beyond the source text. Keyword rules read title + lot titles (descriptions only where a rule sets
"desc"); CPV rules read the notice's CPV list. Service and maintenance contracts never fit.

Tiers (strongest wins per target):
  direct    - the lot buys a product the target sells
  component - the lot buys a system of which the target's product is one part
  channel   - the target sells into the winning bidder's offer
  thesis    - point-of-care system in Roman's 18.11.2026 segment (CARE only)
"""

CARE_SRC = {
    "products": "CARE Info-Memo (PKF, 23.09.2026) p8-9: six product areas (medical computer systems, medical displays and touch, medical power strips EN 60601 TÜV-tested for use with anaesthesia devices, medical isolation IEC 60601-1, medical keyboards and mice, Tough-PAC iPad cases)",
    "mix": "RFI answers v4 item 2.1 (broker call 24.09.2026): about one third each network isolators, power strips, iPad cases",
    "channel": "RFI answers v4 item 2.3: Dräger and Bechtle offer Baaske products in their bids (which bids is not stated)",
    "not": "Info-Memo p8-9 and p13; CARE market notes 18.11.2026: no carts, no mounting, no on-site installation",
    "thesis": "Roman 18.11.2026, point-of-care systems segment (.loop/261116-strada-hospital-tech/sizing/care_market/NOTES.md, 'Roman 18.11 segment')",
}
WB = "OEM-light workbook _drafts/261105_Repuro_OEM-light_Targets.xlsx"
EX = "OEM-light exec report _drafts/261105_Repuro_OEM-light_Exec-Report.md (10.11.2026)"
NO_SERVICE = {11}
# Roman 25.11.2026: robotics instruments are not RZ-Medizintechnik's product; a lot won by a surgical
# robot maker is skipped by the RZ rules (rule key "winner_not", matched against the winner names).
ROBOTICS = r"intuitive|cmr surgical|medtronic.*hugo"

TARGETS = [
    {
        "id": "care",
        "name": "CARE",
        "label": "CARE",
        "status": "Seed, LOI with exclusivity",
        "products": "Medical PCs and displays, medical power strips, network isolators, hygienic keyboards and mice, iPad cases",
        "rules": [
            {
                "tier": "direct",
                "cpv": ["33197000"],
                "cls": {7, 10},
                "exclude": r"software|programmier|lizenz|labor|automatisierung|wagen|halterung|halter\b|tragarm|montage|mikrofon|diktier",
                "why": "CPV 33197000 Computerausrüstung für die Medizin as the lot's class: CARE sells medical computer systems and displays",
                "src": CARE_SRC["products"],
            },
            {
                "tier": "direct",
                "re": r"medizin\w*[- ]?(pc|computer|rechner|arbeitsplatzendger)|medical[- ]?(pc|client|computer|aio)|panel[- ]?pc|\baio[- ]?pc|all[- ]?in[- ]?one|med\. edv|bildschirmarbeitspl|befundmonitor|medizinische (bildschirm|display)|touch[- ]?(monitor|display|pc)|op[- ]?rechner",
                "exclude": r"halterung|halter\b|tragarm|montage",
                "why": "Lot buys medical PCs or displays, a CARE product area",
                "src": CARE_SRC["products"],
            },
            {
                "tier": "direct",
                "re": r"netzwerkisolator|galvanische trennung|trenntransformator|steckdosenleiste|mehrfachsteckdose",
                "desc": True,
                "why": "Lot buys network isolation or medical power distribution (about two thirds of CARE revenue)",
                "src": CARE_SRC["products"] + "; " + CARE_SRC["mix"],
            },
            {
                "tier": "direct",
                "re": r"tastatur|keyboard|ipad|tablet[- ]?(h(ü|ue)lle|case|schutz)",
                "why": "Lot buys keyboards or tablet cases; CARE sells hygienic keyboards and iPad cases",
                "src": CARE_SRC["products"] + "; " + CARE_SRC["mix"],
            },
            {
                "tier": "component",
                "re": r"(visiten|pflege|stations|dokumentations)wagen|it[- ]?wagen|edv[- ]?wagen|mobile (pc|arbeitsstation|arbeitspl)|digitale? (pflege|visiten)",
                "why": "IT cart lot includes PCs and displays; CARE sells the PC, display, isolator and power strip, not the cart",
                "src": CARE_SRC["products"] + "; " + CARE_SRC["not"],
            },
            {
                "tier": "channel",
                "winner": r"dr(ä|ae|a)ger|bechtle",
                "exclude": r"bauarbeit|software|programmier|lizenz|wartung|instandhaltung",
                "why": "Won by Dräger or Bechtle, who offer Baaske products in their bids",
                "src": CARE_SRC["channel"],
            },
            {
                "tier": "thesis",
                "re": r"an(ä|ae)sthesie[- ]?(arbeitspl|ger(ä|ae)t|system|einheit)|narkose[- ]?(ger(ä|ae)t|arbeitspl|system)",
                "why": "Anaesthesia workstation: a point-of-care system in Roman's 18.11 segment; CARE power strips are TÜV-tested for use with anaesthesia devices",
                "src": CARE_SRC["thesis"] + "; " + CARE_SRC["products"],
            },
            {
                "tier": "thesis",
                "re": r"endoskopie[- ]?(turm|t(ü|ue)rme|system|einheit|ausstattung|technik|arbeitspl|ger(ä|ae)t)|video[- ]?endoskop|endosonograph",
                "exclude": r"aufbereitung|reinigung|desinfekt",
                "why": "Endoscopy tower or system: a point-of-care system in Roman's 18.11 segment (scopes alone are out)",
                "src": CARE_SRC["thesis"],
            },
            {
                "tier": "thesis",
                "re": r"ultraschall|sonograph",
                "exclude": r"hochfokus|hifu|therapie|lithotrip|reinigung|kleintier|ultraschallbad",
                "why": "Ultrasound system: cart-based systems are in Roman's 18.11 segment (handhelds are out; titles rarely say which)",
                "src": CARE_SRC["thesis"],
            },
            {
                "tier": "thesis",
                "re": r"\bekg[- ]?(ger(ä|ae)t|system|arbeitspl)|elektrokardiogra|ergometr|spiroergo|lungenfunktion|spirometr|vitaldaten|transportmonitor",
                "exclude": r"elektrode",
                "cls_not": {9},
                "why": "PC-based ECG, ergometry, lung function or mobile vital-signs station: in Roman's 18.11 segment",
                "src": CARE_SRC["thesis"],
            },
        ],
    },
    {
        "id": "rz",
        "name": "RZ-Medizintechnik",
        "label": "RZ-Medizintechnik",
        "status": "OEM-light, light by balance sheet, never contacted",
        "products": "Endoscopes, instruments",
        "rules": [
            {
                "tier": "direct",
                "re": r"endoskop(e|en)?\b|optiken|starre endoskop|instrumente\b|instrumentarium|instrumentensiebe|chirurgische instrumente",
                "exclude": r"aufbereitung|management|roboter|turm|video|system|reinigung|service|antrieb|akku|bohrer|s(ä|ae)ge|motor|ultraschallbad|sterilisier|desinfektion",
                "cls": {1, 10},
                "winner_not": ROBOTICS,
                "why": "Lot buys endoscopes or surgical instruments",
                "src": EX
                + " (target table: endoscopes, instruments); "
                + WB
                + " row RZ-Medizintechnik",
            },
            {
                "tier": "direct",
                "cpv": ["33168100", "33169000", "33162200"],
                "cls": {1},
                "exclude": r"aufbereitung|management|roboter|service|antrieb|akku|bohrer|s(ä|ae)ge|motor|ultraschallbad|sterilisier|desinfektion",
                "winner_not": ROBOTICS,
                "why": "CPV Endoskopen, Chirurgische Instrumente or OP-Instrumente",
                "src": EX + "; CPV names bau.de",
            },
        ],
    },
    {
        "id": "nopa",
        "name": "nopa instruments",
        "label": "nopa instruments",
        "status": "OEM-light, asset-light maker, never contacted",
        "products": "Sterile containers, instruments",
        "rules": [
            {
                "tier": "direct",
                "re": r"sterilcontainer|steril\w*[- ]?container|containersystem|instrumente\b|instrumentarium|chirurgische instrumente",
                "exclude": r"aufbereitung|management|roboter|service|reinigungs|antrieb|akku|bohrer|s(ä|ae)ge|motor|ultraschallbad|sterilisier|desinfektion",
                "cls": {1, 6, 10},
                "why": "Lot buys sterile containers or surgical instruments",
                "src": EX + " (sterile containers, instruments); " + WB + " row nopa",
            },
            {
                "tier": "direct",
                "cpv": ["33169000", "33162200"],
                "cls": {1},
                "exclude": r"aufbereitung|management|roboter|service|antrieb|akku|bohrer|s(ä|ae)ge|motor|ultraschallbad|sterilisier|desinfektion",
                "why": "CPV Chirurgische Instrumente or OP-Instrumente",
                "src": EX + "; CPV names bau.de",
            },
        ],
    },
    {
        "id": "stema",
        "name": "STEMA",
        "label": "STEMA Medizintechnik",
        "status": "OEM-light, light verified",
        "products": "Surgical instruments",
        "rules": [
            {
                "tier": "direct",
                "re": r"instrumente\b|instrumentarium|chirurgische instrumente",
                "exclude": r"aufbereitung|management|roboter|service|antrieb|akku|bohrer|s(ä|ae)ge|motor|ultraschallbad|sterilisier|desinfektion",
                "cls": {1, 10},
                "why": "Lot buys surgical instruments",
                "src": EX + " (instruments); " + WB + " row STEMA",
            },
            {
                "tier": "direct",
                "cpv": ["33169000", "33162200"],
                "cls": {1},
                "exclude": r"aufbereitung|management|roboter|service|antrieb|akku|bohrer|s(ä|ae)ge|motor|ultraschallbad|sterilisier|desinfektion",
                "why": "CPV Chirurgische Instrumente or OP-Instrumente",
                "src": EX + "; CPV names bau.de",
            },
        ],
    },
    {
        "id": "schwarzer",
        "name": "Schwarzer Cardiotek",
        "label": "Schwarzer Cardiotek",
        "status": "OEM-light, asset-light maker, in base, not contacted",
        "products": "Haemodynamic and EP measurement systems",
        "rules": [
            {
                "tier": "direct",
                "re": r"elektrophysiolog|\bep[- ]?(mess|labor|system|arbeitspl|anlage)|\bepu\b|h(ä|ae)modynami|kathetermessplatz|linksherzkathetermess|herzkathetermess",
                "why": "Lot buys haemodynamic or EP measurement",
                "src": WB
                + " row Schwarzer Cardiotek (develops, produces and distributes haemodynamic and EP measurement systems)",
            },
            {
                "tier": "component",
                "re": r"herzkatheter|linksherzkatheter|\bhkl\b|katheterlabor",
                "why": "Cath-lab lot; a haemodynamic recording system is one part of a cath lab",
                "src": WB + " row Schwarzer Cardiotek",
            },
        ],
    },
    {
        "id": "amedtec",
        "name": "AMEDTEC",
        "label": "AMEDTEC",
        "status": "OEM-light, asset-light maker, never contacted",
        "products": "ECG, spirometry",
        "rules": [
            {
                "tier": "direct",
                "re": r"\bekg\b|elektrokardiogra|ergometr|spirometr|spiroergo|lungenfunktion",
                "exclude": r"elektrode|kabel",
                "cls_not": {9},
                "why": "Lot buys ECG, ergometry or spirometry",
                "src": WB
                + " row AMEDTEC (own ECG line plus OEM variants); "
                + EX
                + " (ECG, spirometry)",
            },
            {
                "tier": "direct",
                "cpv": ["33123200", "33123230", "33121500"],
                "cls": {3},
                "why": "CPV Elektrokardiografen, Kardiografen or Elektrokardiogramm",
                "src": WB + "; CPV names bau.de",
            },
        ],
    },
    {
        "id": "asmuth",
        "name": "Asmuth",
        "label": "Asmuth Medizintechnik",
        "status": "OEM-light, light by balance sheet, maker or trader open",
        "products": "Patient-monitoring accessories: ECG, SpO2 and blood-pressure cables, lamps, batteries",
        "rules": [
            {
                "tier": "direct",
                "re": r"spo2|sauerstoffs(ä|ae)ttigung\w*[- ]?sensor|ekg[- ]?kabel|patientenkabel|ableitkabel|blutdruckmanschette|nibp|monitoring[- ]?zubeh(ö|oe)r|zubeh(ö|oe)r (f(ü|ue)r|zur) (das )?(patienten)?(ü|ue)berwachung|ersatzakku|medizinische batterien",
                "why": "Lot buys monitoring cables, sensors, cuffs or batteries",
                "src": WB
                + " row Asmuth (site verbatim: Produkte der Medizintechnik im Bereich des Patientenmonitorings, ECG, SpO2, blood pressure cables, lamps, batteries)",
            },
        ],
    },
    {
        "id": "cimmed",
        "name": "CIM med",
        "label": "CIM med",
        "status": "OEM-light, asset-light maker, not in base",
        "products": "Mounting solutions, carts",
        "rules": [
            {
                "tier": "direct",
                "re": r"halterung|tragarm|wandhalter|ger(ä|ae)tehalter|montage(system|l(ö|oe)sung)|schienensystem|(visiten|pflege|stations|dokumentations)wagen|it[- ]?wagen|edv[- ]?wagen|mobile arbeitsstation",
                "exclude": r"kopfhalter",
                "why": "Lot buys mounting solutions or IT carts",
                "src": WB
                + " row CIM med (site verbatim: We manufacture mounting solutions); "
                + EX
                + " (mounting systems, carts)",
            },
        ],
    },
    {
        "id": "bisping",
        "name": "Bisping",
        "label": "Bisping Medizintechnik",
        "status": "OEM-light, light verified, letter unanswered",
        "products": "Custom procedure and diagnostic sets (kitting)",
        "rules": [
            {
                "tier": "direct",
                "re": r"\b(op|eingriffs|punktions|katheter|angio|diagnostik|komplett|lap|gyn|chirurgie|herz-op|hlm)[- ]?sets?\b|\bcpts?\b|custom[- ]?pack|procedure[- ]?(pack|tray)|\bsets? (f(ü|ue)r|zur)",
                "why": "Lot buys procedure or diagnostic sets",
                "src": WB
                + " row Bisping (site verbatim: Aus über 5.000 Komponenten erstellen wir Ihr individuelles Set)",
            },
            {
                "tier": "direct",
                "cpv": ["33169400"],
                "why": "CPV 33169400 Chirurgische Sets",
                "src": WB + "; CPV names bau.de",
            },
        ],
    },
    {
        "id": "meise",
        "name": "Heinz Meise",
        "label": "Heinz Meise",
        "status": "OEM-light, asset-light maker, letter unanswered",
        "products": "Haemodialysis tubing sets",
        "rules": [
            {
                "tier": "direct",
                "re": r"blutschlauch|schlauchsystem\w* (f(ü|ue)r|zur) (h(ä|ae)mo)?dialyse|dialyse\w*[- ]?(verbrauch|schl(ä|ae)uche|sets?)",
                "why": "Lot buys dialysis tubing or consumables",
                "src": WB
                + " row Heinz Meise (manufacturer of a class IIa haemodialysis tubing set, TGA register)",
            },
            {
                "tier": "direct",
                "cpv": ["33181500", "33181520"],
                "why": "CPV Verbrauchsmaterial für Nierenbehandlung / Nierendialyse",
                "src": WB + "; CPV names bau.de",
            },
        ],
    },
]

NOT_MODELLED = [  # "why" is shown on the page; "src" stays here
    {
        "name": "Mouse",
        "why": "Laboratory distribution and service; lab equipment sits outside the medical device codes pulled from TED, so TED cannot show its demand.",
        "src": "deck v5 p4 (75% distribution, 20% service, 5% own products; IEC 61010)",
    },
    {
        "name": "Witeg",
        "why": "Laboratory devices, outside the medical device codes pulled from TED.",
        "src": "not named in the original entry",
    },
    {
        "name": "UEBE",
        "why": "Sells through pharmacies, not to clinics; hospital tenders do not reach it.",
        "src": "OEM-light workbook 05.11.2026",
    },
    {
        "name": "Fox",
        "why": "No product list in the sources for this work.",
        "src": "none",
    },
]

# Short source labels for the page; the full source text stays in the rules above.
CITES = [
    (CARE_SRC["products"], "CARE info memo p8-9"),
    (CARE_SRC["mix"], "CARE RFI answers 2.1"),
    (CARE_SRC["channel"], "CARE RFI answers 2.3"),
    (CARE_SRC["not"], "CARE info memo p13, market notes 18.11.2026"),
    (CARE_SRC["thesis"], "Point-of-care segment, Roman 18.11.2026"),
    (WB, "OEM-light workbook 05.11.2026"),
    (EX, "OEM-light exec report 10.11.2026"),
    ("CPV names bau.de", "CPV list (bau.de)"),
]


def cite(src):
    """Short label(s) for a rule's source text, in source order, without file paths."""
    hits = sorted((src.find(k), lab) for k, lab in CITES if k in src)
    out = []
    for _, lab in hits:
        if lab not in out:
            out.append(lab)
    return "; ".join(out) or "Sourced in targets.py"
