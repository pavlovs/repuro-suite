# Keyword spec for the Repuro classification (one keyword -> exactly one code; weight 2 = core, 1 = support)
# Codes: POC ITH SER MSP DST DEV INF; OUT reasons map to OTH.
import re
def P(s, both=False):
    """readable keyword -> regex: umlaut variants, optional hyphen/space, \\b at start (and end if both)."""
    s = re.escape(s.lower())
    s = s.replace("ä", "(?:ä|ae)").replace("ö", "(?:ö|oe)").replace("ü", "(?:ü|ue)").replace("ß", "(?:ß|ss)")
    s = s.replace(r"\ ", r"[\s\-]?").replace(r"\-", r"[\s\-]?")
    return r"\b" + s + (r"\b" if both else "")
# (code, keyword, lang, weight, regex or None(=P(keyword)), note)
KW = [
 # ---------------- ITH Medical IT hardware
 ("ITH","Medical PC","EN",2,None,""),("ITH","Medizin-PC","DE",2,None,""),("ITH","Panel-PC","EN",2,None,""),("ITH","Medical Display","EN",2,None,""),
 ("ITH","Befundmonitor","DE",2,None,""),("ITH","Medical Computer","EN",2,None,""),("ITH","medizinischer Computer","DE",2,r"medizinische[rn]? computer",""),
 ("ITH","Medical Tablet","EN",2,None,""),("ITH","medizinische Tastatur","DE",2,None,""),("ITH","Medical Keyboard","EN",2,None,""),
 ("ITH","Trenntransformator","DE",2,None,""),("ITH","medizinische Stromversorgung","DE",2,None,""),("ITH","Medical Power Supply","EN",2,None,""),
 ("ITH","Bedside Terminal","EN",2,None,""),("ITH","Patiententerminal","DE",2,None,""),("ITH","Device Connectivity","EN",2,None,"taxonomy: device connectivity"),
 ("ITH","Gerätekonnektivität","DE",2,None,""),("ITH","IEC 80001","EN",2,P("80001",True),"medical IT network risk management"),
 ("ITH","Medical Grade","EN",1,None,""),("ITH","IEC 60601","EN",1,P("60601"),""),("ITH","lüfterlos","DE",1,None,"fanless PC"),("ITH","fanless","EN",1,None,""),
 # ---------------- POC Point-of-care systems
 ("POC","Visitenwagen","DE",2,None,""),("POC","Stationswagen","DE",2,None,""),("POC","Pflegewagen","DE",2,None,""),("POC","Medikamentenwagen","DE",2,None,""),
 ("POC","Notebookwagen","DE",2,None,""),("POC","Laptopwagen","DE",2,None,""),("POC","Computerwagen","DE",2,None,""),("POC","EDV-Wagen","DE",2,None,""),
 ("POC","IT-Wagen","DE",2,None,""),("POC","Gerätewagen","DE",2,None,""),("POC","Endoskopiewagen","DE",2,None,""),("POC","Anästhesiewagen","DE",2,None,""),
 ("POC","Narkosewagen","DE",2,None,""),("POC","Medical Cart","EN",2,None,""),("POC","Workstation on Wheels","EN",2,None,""),("POC","Mobile Workstation","EN",1,None,""),
 ("POC","Tragarm","DE",2,None,"Tragarm, Tragarmsystem"),("POC","Trägersystem","DE",2,None,""),("POC","Geräteträger","DE",2,None,""),("POC","Halterungssystem","DE",2,None,""),
 ("POC","Carrier System","EN",2,None,""),("POC","Mounting Arm","EN",2,None,""),("POC","Support Arm","EN",2,None,""),("POC","Monitorhalterung","DE",2,None,""),
 ("POC","Wandschiene","DE",1,None,""),("POC","Rollwagen","DE",1,None,""),("POC","Point-of-Care","EN",1,None,"alone not enough"),("POC","Mobiler Arbeitsplatz","DE",1,None,""),
 # ---------------- SER Service and safety checks
 ("SER","STK","DE",2,P("stk",True),"sicherheitstechnische Kontrolle"),("SER","MTK","DE",2,P("mtk",True),"messtechnische Kontrolle"),
 ("SER","sicherheitstechnische Kontrolle","DE",2,None,""),("SER","messtechnische Kontrolle","DE",2,None,""),("SER","DGUV V3","DE",2,r"\bdguv[\s\-]?(?:v|vorschrift)[\s\-]?3\b",""),
 ("SER","BGV A3","DE",2,P("bgv a3",True),""),("SER","VDE 0751","DE",2,P("0751",True),""),("SER","IEC 62353","EN",2,P("62353",True),""),
 ("SER","MPBetreibV","DE",2,None,""),("SER","Betreiberverordnung","DE",2,None,""),("SER","Medizintechnik-Service","DE",2,P("medizintechnik service"),"Medizintechnik-Service, Medizintechnikservice"),
 ("SER","medizintechnischer Service","DE",2,None,""),("SER","Service für Medizintechnik","DE",2,None,""),("SER","herstellerunabhängig","DE",2,None,""),
 ("SER","Wartung und Reparatur","DE",2,r"\b(?:wartung(?:en)?[\s,]+(?:und|&)[\s]+reparatur|reparatur(?:en)?[\s,]+(?:und|&)[\s]+wartung)",""),
 ("SER","Geräteprüfung","DE",2,None,""),("SER","Prüfung medizinischer Geräte","DE",2,r"\bpr(?:ü|ue)fung(?:en)? (?:von )?medizin",""),("SER","Gerätemanagement","DE",2,None,""),
 ("SER","Endoskopreparatur","DE",2,r"\b(?:endoskop[\s\-]?reparatur|reparatur (?:von |flexibler |starrer )?endoskop)",""),("SER","Konstanzprüfung","DE",2,None,""),
 ("SER","Multi-Vendor","EN",2,None,""),("SER","Medical Equipment Service","EN",2,r"\b(?:medical (?:equipment|device) (?:service|maintenance|repair)|maintenance of medical)",""),
 ("SER","Wartungsvertrag","DE",2,None,""),("SER","Instandhaltung","DE",1,None,""),("SER","Instandsetzung","DE",1,None,""),("SER","Validierung","DE",1,None,""),
 ("SER","Servicetechniker","DE",1,None,""),("SER","Kalibrierung","DE",1,None,""),("SER","Biomedical","EN",1,None,""),("SER","Inbetriebnahme","DE",1,None,""),
 ("SER","Einweisung","DE",1,None,""),("SER","Reparaturservice","DE",1,None,""),("SER","Ersatzteile","DE",1,None,""),("SER","Medizintechniker","DE",1,None,""),
 # ---------------- MSP Managed IT for hospitals
 ("MSP","Managed Services","EN",2,P("managed service"),""),("MSP","IT-Dienstleister","DE",2,P("it dienstleist"),"IT-Dienstleister, IT-Dienstleistungen"),
 ("MSP","IT-Outsourcing","DE",2,None,""),("MSP","Rechenzentrum","DE",2,None,""),("MSP","NIS2","DE",2,r"\bnis[\s\-]?2\b",""),("MSP","KRITIS","DE",2,P("kritis",True),""),
 ("MSP","B3S","DE",2,P("b3s",True),""),("MSP","Krankenhaus-IT","DE",2,r"\b(?:krankenhaus|klinik)[\s\-]?it\b",""),("MSP","Hospital IT","EN",2,r"\bhospital[\s\-]?it\b",""),
 ("MSP","Krankenhausinformationssystem","DE",2,None,""),("MSP","KIS","DE",2,P("kis",True),""),("MSP","PACS","EN",2,P("pacs",True),""),
 ("MSP","Praxissoftware","DE",2,None,""),("MSP","Praxisverwaltung","DE",2,None,""),("MSP","Telematikinfrastruktur","DE",2,None,""),("MSP","TI-Konnektor","DE",2,None,""),
 ("MSP","Healthcare IT","EN",2,r"\bhealth(?:care)?[\s\-]?it\b",""),("MSP","IT-Sicherheit","DE",1,P("it sicherheit"),""),("MSP","IT Security","EN",1,P("it security"),""),
 ("MSP","Cybersecurity","EN",1,None,""),("MSP","ISO 27001","EN",1,P("27001",True),""),("MSP","Systemhaus","DE",1,None,""),("MSP","IT-Support","DE",1,P("it support"),""),
 ("MSP","Netzwerk","DE",1,None,""),("MSP","Cloud","EN",1,P("cloud",True),""),("MSP","Medizin-IT","DE",1,r"\b(?:medizin|medical)[\s\-]?it\b",""),("MSP","Digitalisierung","DE",1,None,""),
 # ---------------- DST MedTech distribution
 ("DST","Fachhandel","DE",2,P("fachh(?:a|ä)ndel").replace("\\(","(").replace("\\|","|").replace("\\?","?").replace("\\)",")"),"Fachhandel, Fachhändler"),
 ("DST","Medizinbedarf","DE",2,None,""),("DST","Praxisbedarf","DE",2,None,""),("DST","Sprechstundenbedarf","DE",2,None,""),("DST","Klinikbedarf","DE",2,None,""),
 ("DST","Krankenhausbedarf","DE",2,None,""),("DST","Ärztebedarf","DE",2,None,""),("DST","Großhandel","DE",2,None,""),
 ("DST","Medizintechnik-Handel","DE",2,r"\b(?:medizintechnik|medizinprodukte?)[\s\-]?handel",""),("DST","Handel mit Medizinprodukten","DE",2,r"\bhandel mit medizin",""),
 ("DST","Vertrieb von Medizintechnik","DE",2,r"\bvertrieb (?:von|für) medizin",""),("DST","Distributor","EN",2,P("distribut"),"Distributor, Distribution"),
 ("DST","Vertragshändler","DE",2,None,""),("DST","autorisierter Händler","DE",2,r"\bautorisierte[rn]? (?:fach)?h(?:ä|ae)ndler",""),("DST","Wholesale","EN",2,None,""),
 ("DST","Exklusivvertrieb","DE",2,None,""),("DST","Generalvertretung","DE",2,None,""),("DST","Generalimporteur","DE",2,None,""),("DST","Handelsgesellschaft","DE",2,None,"name"),
 ("DST","Handels GmbH","DE",2,r"\bhandels[\s\-]?gmbh","name"),("DST","Vertriebs GmbH","DE",2,r"\bvertriebs[\s\-]?gmbh","name"),
 ("DST","Vertriebspartner","DE",1,None,""),("DST","Dealer","EN",1,P("dealer"),""),("DST","Onlineshop","DE",1,r"\b(?:online[\s\-]?shop|webshop)",""),
 ("DST","Komplettanbieter","DE",1,None,""),("DST","Komplettausstatter","DE",1,None,""),("DST","Sortiment","DE",1,None,""),
 ("DST","führende Hersteller","DE",1,r"\b(?:namhafte[rn]?|f(?:ü|ue)hrende[rn]?|renommierte[rn]?) hersteller","products of leading makers = dealer"),
 ("DST","Medizinprodukteberater","DE",1,None,""),("DST","Lieferprogramm","DE",1,None,""),
 ("DST","Vertrieb und Service","DE",2,r"(?:vertrieb|verkauf|handel)[\s,]+(?:und|&|\+)\s+(?:service|wartung)","integrated dealer-service = DST"),
 ("DST","Praxisausstatter","DE",1,r"praxisausstatt","dealer equipping practices (Phase I INT wording)"),("DST","Verkauf","DE",1,None,""),("DST","Lieferant","DE",1,None,""),
 ("DST","Produktpalette","DE",1,None,""),("DST","Marken","DE",1,P("marken",True),""),("DST","Beratung und Verkauf","DE",1,r"beratung[\s,]+(?:und|&)\s+verkauf",""),
 # ---------------- DEV Medical devices (makers)
 ("DEV","Medizintechnik-Hersteller","DE",2,r"\b(?:medizintechnik|medizinprodukte?|medizinger(?:ä|ae)te)[\s\-]?hersteller",""),
 ("DEV","Hersteller von Medizinprodukten","DE",2,r"\bhersteller (?:von|für) medizin",""),("DEV","Medical Device Manufacturer","EN",2,r"\bmanufacturer of medical|medical device manufacturer",""),
 ("DEV","Entwicklung und Produktion","DE",2,r"\bentwick\w+ (?:und|&) (?:produ|fertig)",""),("DEV","Eigenentwicklung","DE",2,r"\beigene?n? entwicklung|eigenentwick",""),
 ("DEV","Inverkehrbringer","DE",2,None,""),("DEV","Infusionspumpe","DE",1,None,"sector word, not maker evidence"),("DEV","Defibrillator","DE",1,None,"sector word, not maker evidence"),("DEV","Beatmungsgerät","DE",1,None,"sector word, not maker evidence"),
 ("DEV","Patientenmonitor","DE",1,None,"sector word, not maker evidence"),("DEV","EKG-Gerät","DE",1,r"\bekg[\s\-]?ger(?:ä|ae)t",""),("DEV","Spirometer","DE",1,None,"sector word, not maker evidence"),
 ("DEV","eigene Produktion","DE",1,r"\beigene?n? (?:produktion|fertigung)","alone not plant evidence"),("DEV","Eigenmarke","DE",1,None,""),("DEV","Private Label","EN",1,None,""),
 ("DEV","OEM","EN",1,P("oem",True),""),("DEV","ISO 13485","EN",1,P("13485",True),""),("DEV","MDR","EN",1,P("mdr",True),""),("DEV","CE-Kennzeichnung","DE",1,None,""),
 ("DEV","Produktentwicklung","DE",1,None,""),("DEV","Forschung und Entwicklung","DE",1,None,""),("DEV","Chirurgische Instrumente","DE",1,None,""),("DEV","HF-Chirurgie","DE",1,None,""),
 ("DEV","Absauggerät","DE",1,None,""),("DEV","Therapiegerät","DE",1,None,""),("DEV","Stoßwelle","DE",1,None,""),("DEV","Elektrotherapie","DE",1,None,""),
 ("DEV","Made in Germany","EN",1,None,""),("DEV","Produktionsstandort","DE",1,None,""),("DEV","Fertigungsstandort","DE",1,None,""),("DEV","Spritzguss","DE",1,None,""),
 ("DEV","CNC","EN",1,P("cnc",True),""),("DEV","Reinraum","DE",1,None,""),("DEV","Endoskop","DE",1,None,"alone ambiguous (repair, dealer)"),
 # ---------------- INF Clinic infrastructure and fit-out
 ("INF","Lichtruf","DE",2,None,""),("INF","Rufanlage","DE",2,None,""),("INF","Schwesternruf","DE",2,None,""),("INF","Patientenruf","DE",2,None,""),("INF","VDE 0834","DE",2,P("0834",True),""),
 ("INF","Deckenversorgung","DE",2,None,""),("INF","Wandversorgung","DE",2,None,""),("INF","Versorgungseinheit","DE",2,None,""),("INF","Bettenversorgung","DE",2,None,""),
 ("INF","Medienversorgung","DE",2,None,""),("INF","medizinische Gase","DE",2,r"\bmedizinische[rn]? gas",""),("INF","Gasversorgung","DE",2,None,""),("INF","Sauerstoffversorgung","DE",2,None,""),
 ("INF","OP-Leuchte","DE",2,r"\b(?:op|operations)[\s\-]?leuchte",""),("INF","Untersuchungsleuchte","DE",2,None,""),("INF","OP-Licht","DE",2,r"\bop[\s\-]?licht",""),
 ("INF","OP-Tisch","DE",2,r"\b(?:op|operations)[\s\-]?tisch",""),("INF","Krankenhausbett","DE",2,None,""),("INF","Pflegebett","DE",2,None,""),("INF","Klinikbett","DE",2,None,""),
 ("INF","Medizinmöbel","DE",2,None,""),("INF","Praxismöbel","DE",2,None,""),("INF","Krankenhausmobiliar","DE",2,None,""),("INF","medizinisches Mobiliar","DE",2,r"\bmedizin\w* mobiliar",""),
 ("INF","Praxiseinrichtung","DE",2,None,""),("INF","Praxisplanung","DE",2,None,""),("INF","Praxisausstattung","DE",2,r"\bpraxisausstatt",""),("INF","Klinikeinrichtung","DE",2,None,""),
 ("INF","Krankenhauseinrichtung","DE",2,None,""),("INF","OP-Ausstattung","DE",2,r"\bop[\s\-]?(?:ausstattung|einrichtung)",""),("INF","isolierte Netze","DE",2,None,""),
 ("INF","Fachplanung Medizintechnik","DE",2,r"\b(?:fachplanung medizintechnik|medizintechnik[\s\-]?planung|krankenhausplanung)",""),("INF","Ingenieurbüro Medizintechnik","DE",2,None,""),
 ("INF","Steckbeckenspüler","DE",2,None,""),("INF","Funktionsschrank","DE",2,None,""),("INF","Ausstattung medizinischer Räume","DE",2,r"\bausstattung medizinischer",""),
 ("INF","Objekteinrichtung","DE",1,None,""),("INF","Raumlufttechnik","DE",1,None,""),("INF","Einrichtungstechnik","DE",1,None,""),("INF","Fit-out","EN",1,None,""),("INF","Praxiseinrichter","DE",2,None,""),
 # ---------------- OUT reasons (classification OTH)
 ("OUT:Homecare / B2C","Sanitätshaus","DE",2,None,""),("OUT:Homecare / B2C","Homecare","EN",2,None,""),("OUT:Homecare / B2C","Pflegehilfsmittel","DE",2,None,""),
 ("OUT:Homecare / B2C","Inkontinenz","DE",2,None,""),("OUT:Homecare / B2C","Kompressionsstrümpfe","DE",2,None,""),("OUT:Homecare / B2C","Orthopädietechnik","DE",2,None,""),
 ("OUT:Homecare / B2C","Hörgeräte","DE",2,None,""),("OUT:Homecare / B2C","Rollstuhl","DE",1,None,""),("OUT:Homecare / B2C","Rehatechnik","DE",1,None,""),
 ("OUT:Homecare / B2C","für zuhause","DE",1,None,""),("OUT:Homecare / B2C","Privatkunden","DE",1,None,""),("OUT:Homecare / B2C","Endverbraucher","DE",1,None,""),
 ("OUT:Dental only","Dental","EN",2,None,""),("OUT:Dental only","Zahnarzt","DE",2,r"\bzahn(?:arzt|ärzt|aerzt)",""),("OUT:Dental only","Zahntechnik","DE",2,None,""),
 ("OUT:Dental only","Dentallabor","DE",2,None,""),("OUT:Dental only","Kieferorthopädie","DE",2,r"\bkieferorthop",""),
 ("OUT:Pharma / reagents","Arzneimittel","DE",2,None,""),("OUT:Pharma / reagents","Pharma","EN",2,P("pharma"),""),("OUT:Pharma / reagents","Reagenzien","DE",2,P("reagenz"),""),
 ("OUT:Pharma / reagents","Blutprodukte","DE",2,None,""),("OUT:Pharma / reagents","Nahrungsergänzung","DE",2,None,""),("OUT:Pharma / reagents","Apotheke","DE",1,None,""),
 ("OUT:Implants","Implantat","DE",2,None,""),("OUT:Implants","Implant","EN",2,None,""),("OUT:Implants","Endoprothese","DE",2,P("endoprothe"),""),("OUT:Implants","Osteosynthese","DE",1,None,""),
 ("OUT:Consumables / hygiene","Verbrauchsmaterial","DE",2,None,""),("OUT:Consumables / hygiene","Einwegprodukte","DE",2,r"\beinweg|einmalprodukt",""),("OUT:Consumables / hygiene","Disposable","EN",2,None,""),
 ("OUT:Consumables / hygiene","Verbandstoffe","DE",2,r"\bverband(?:stoff|mittel|material)",""),("OUT:Consumables / hygiene","Wundversorgung","DE",2,None,""),
 ("OUT:Consumables / hygiene","Desinfektionsmittel","DE",2,None,""),("OUT:Consumables / hygiene","Desinfektion","DE",1,None,""),("OUT:Consumables / hygiene","Hygieneprodukte","DE",1,r"\bhygiene(?:produkt|artikel)",""),
 ("OUT:Consumables / hygiene","Handschuhe","DE",1,None,""),("OUT:Consumables / hygiene","Kanülen","DE",1,None,""),("OUT:Consumables / hygiene","Spritzen","DE",1,None,""),
 ("OUT:Big imaging","Computertomograph","DE",2,None,""),("OUT:Big imaging","Magnetresonanz","DE",2,None,""),("OUT:Big imaging","Angiograph","DE",2,None,""),("OUT:Big imaging","Mammograph","DE",2,None,""),
 ("OUT:Big imaging","Röntgengerät","DE",1,r"\br(?:ö|oe)ntgen(?:ger(?:ä|ae)t|anlage|system)",""),
 ("OUT:Operator","Klinikum","DE",2,None,"name"),("OUT:Operator","Krankenhaus GmbH","DE",2,r"\bkrankenhaus[\s\-]?(?:gmbh|ggmbh|ag)","name"),("OUT:Operator","MVZ","DE",2,P("mvz",True),""),
 ("OUT:Operator","Pflegeheim","DE",2,None,""),("OUT:Operator","Pflegedienst","DE",2,None,""),("OUT:Operator","Seniorenheim","DE",2,None,""),("OUT:Operator","Praxis für","DE",1,None,"name"),
 ("OUT:Software only","Softwarehaus","DE",1,None,""),("OUT:Software only","Softwarelösung","DE",1,r"\bsoftware[\s\-]?l(?:ö|oe)sung",""),("OUT:Software only","SaaS","EN",1,P("saas",True),""),
 ("OUT:Contract manufacturer","Auftragsfertigung","DE",2,None,""),("OUT:Contract manufacturer","Lohnfertigung","DE",2,None,""),("OUT:Contract manufacturer","Zulieferer","DE",2,None,""),
 ("OUT:Contract manufacturer","CDMO","EN",2,P("cdmo",True),""),("OUT:Contract manufacturer","Contract Manufacturing","EN",2,P("contract manufactur"),""),
 ("OUT:Contract manufacturer","EMS-Dienstleister","DE",2,r"\bems[\s\-]?(?:dienstleist|partner|provider)|electronic manufacturing service",""),
 ("OUT:Contract manufacturer","Komponenten für die Medizintechnik","DE",1,r"\bkomponenten f(?:ü|ue)r",""),("OUT:Contract manufacturer","OEM-Lieferant","DE",1,r"\boem[\s\-]?(?:lieferant|partner|fertigung)",""),
 ("OUT:Contract manufacturer","Feinmechanik","DE",1,None,""),("OUT:Contract manufacturer","Drehteile","DE",1,r"\b(?:dreh|fr(?:ä|ae)s)teile",""),
 ("OUT:Lab","Labortechnik","DE",2,None,""),("OUT:Lab","Laborgeräte","DE",2,P("laborger"),""),("OUT:Lab","Laborbedarf","DE",2,None,""),("OUT:Lab","Labormöbel","DE",2,None,""),
 ("OUT:Lab","Laboreinrichtung","DE",2,None,""),("OUT:Lab","Laborbau","DE",2,None,""),("OUT:Lab","Laborservice","DE",2,None,""),("OUT:Lab","HPLC","EN",2,P("hplc",True),""),
 ("OUT:Lab","Chromatographie","DE",2,P("chromatograph"),""),("OUT:Lab","Laborausstattung","DE",2,None,""),("OUT:Lab","Laboratory","EN",1,None,""),("OUT:Lab","Life Science","EN",1,None,""),
 ("OUT:Lab","Pipette","DE",1,P("pipett"),""),("OUT:Lab","Analysengeräte","DE",1,P("analyse(?:n)?ger").replace("\\(","(").replace("\\?","?").replace("\\)",")"),""),
 ("OUT:Veterinary","Veterinär","DE",2,P("veterin"),""),("OUT:Veterinary","Tiermedizin","DE",2,None,""),("OUT:Veterinary","Tierarzt","DE",2,r"\btier(?:arzt|ärzt|aerzt)",""),
]
NON_KEYWORDS = ["Medizintechnik","Medizinprodukt(e)","medizinische Geräte","Medical Device(s)","Service","Handel","Vertrieb","Produkte","Qualität","Krankenhaus","Klinik","Praxis",
 "Röntgen","eigene Fertigung (alone)","Beratung","Lösungen","Partner","Hersteller (alone)","Monitoring","Diagnostik","Point of Care (alone)","Gesundheitswesen","Healthcare"]
ORDER = ["SER","MSP","ITH","POC","INF","DST","DEV"]
NAME_ONLY = {"Klinikum","Krankenhaus GmbH","MVZ","Praxis für","Handelsgesellschaft","Handels GmbH","Vertriebs GmbH"}
COMPILED = [(c,k,l,w,re.compile(r if r else P(k), re.I),n) for (c,k,l,w,r,n) in KW]
def score(text):
    """text = name and domain, then the separator SEP, then the site text; name-only keywords match the first part only."""
    t = (text or "").lower(); SEP = chr(10) + "§§" + chr(10); name = t.split(SEP)[0] if SEP in t else t
    hits = {}
    for c,k,l,w,rx,n in COMPILED:
        if rx.search(name if k in NAME_ONLY else t): hits.setdefault(c, []).append((k,w))
    return hits
HARD_OUT = {"Operator","Contract manufacturer","Homecare / B2C"}
RULES = ["R1 A hard out reason (operator, contract manufacturer, homecare/B2C) with 2 points or more beats every code it equals or exceeds; operator words count in the company name only.",
 "R2 DST with a core hit (2 points) beats SER, INF and DEV: a dealer with service, fit-out or product lines stays distribution (taxonomy: with or without own service).",
 "R3 POC, ITH and MSP beat DST only when their score exceeds DST by 2 or more (own hardware or IT business is the main line).",
 "R4 Otherwise the highest score wins; ties go in the order SER, MSP, ITH, POC, INF, DST, DEV.",
 "R5 A soft out reason (consumables, lab, implants, big imaging, dental, pharma, veterinary, software) applies only when no code reaches 2 points: dealers sell consumables, lab and pharmacy supplies too.",
 "R6 Below 2 points nothing is classified; the firm stays unclassified for review."]
def decide(text):
    """-> (code, out_reason, hits); code None when nothing reaches 2 points"""
    hits = score(text)
    sc = {c: sum(w for _,w in v) for c,v in hits.items()}
    mti = {c:s for c,s in sc.items() if not c.startswith("OUT:")}
    out = {c[4:]:s for c,s in sc.items() if c.startswith("OUT:")}
    best = max(mti.items(), key=lambda x:(x[1], -ORDER.index(x[0]))) if mti else (None,0)
    hard = max(((r,s) for r,s in out.items() if r in HARD_OUT and s >= 2), key=lambda x:x[1], default=None)
    if hard and hard[1] >= best[1]: return "OTH", hard[0], hits                       # R1
    cand = dict(mti)
    if cand.get("DST",0) >= 2:
        for c in ("SER","INF","DEV"): cand.pop(c, None)                              # R2
        for c in ("POC","ITH","MSP"):
            if cand.get(c,0) < cand["DST"] + 2: cand.pop(c, None)                    # R3
    if cand:
        b = max(cand.items(), key=lambda x:(x[1], -ORDER.index(x[0])))               # R4
        if b[1] >= 2: return b[0], None, hits
    soft = max(((r,s) for r,s in out.items() if s >= 2), key=lambda x:x[1], default=None)
    if soft and best[1] < 2: return "OTH", soft[0], hits                              # R5
    return None, None, hits                                                           # R6
if __name__ == "__main__":
    import collections
    codes = collections.Counter(c for c,*_ in KW)
    print(len(KW), "keywords", dict(codes))
    dup = [k for k,n in collections.Counter((k.lower()) for _,k,*__ in KW).items() if n>1]
    print("duplicate keywords:", dup)
    for c,k,l,w,rx,n in COMPILED: pass
    print(decide("Wir bieten STK und MTK sowie Wartung und Reparatur herstellerunabhängig für Krankenhäuser"))
    print(decide("Visitenwagen und Stationswagen mit Medizin-PC"))
