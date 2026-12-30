import sqlite3, json, re, collections, sys, datetime
import openpyxl
sys.path.insert(0, r"C:\Users\RomanDobriakov\AppData\Local\Temp\claude\s\475489484821\scratchpad")
from funnel_keywords import decide, KW, ORDER
LP = r"C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline"
SCR = r"C:\Users\RomanDobriakov\AppData\Local\Temp\claude\s\475489484821\scratchpad"
def nd(d): return str(d or "").lower().replace("https://","").replace("http://","").replace("www.","").split("/")[0].strip()
# ---------- pipeline.db
c = sqlite3.connect(f"file:{LP}/data/pipeline.db?mode=ro".replace("\\","/"), uri=True); c.row_factory = sqlite3.Row
recs = [dict(r) for r in c.execute("select * from company_records")]
for r in recs: r["dom"] = nd(r["domain"])
_known = {r["dom"] for r in recs}
# ---------- research.db (M40, latest prompt version per domain)
rc = sqlite3.connect(f"file:{LP}/data/research.db?mode=ro".replace("\\","/"), uri=True)
m40 = {}
for d,pv,a,l,p,m in rc.execute("select domain,prompt_version,avenue,level,primary_flag,main_flag from avenues where mapping_version='m40-map-v2'"):
    m40.setdefault(nd(d), {}).setdefault(pv, []).append((a,l,p,m))
m40acts = collections.defaultdict(set)
for d,pv,a,l in rc.execute("select domain,prompt_version,activity,level from activities where prompt_version='m40-v4' and level='main'"):
    m40acts[nd(d)].add(a)
def m40_primary(dom):
    v = m40.get(dom); 
    if not v: return None, None
    pv = max(v); prim = [a for a,l,p,m in v[pv] if p]
    return (prim[0] if prim else None), pv
# ---------- Targets v6
wb = openpyxl.load_workbook(f"{LP}/260518_Repuro_Medtech_Targets_v6.xlsx", read_only=True, data_only=True)
newcat = {nd(r[1]): r[2] for r in wb["New categories"].iter_rows(min_row=2, values_only=True) if r[1] and r[2]}
oldcat = {nd(r[3] or r[2]): r[5] for r in wb["Categories"].iter_rows(min_row=2, values_only=True) if (r[3] or r[2]) and r[5] and r[5]!="Kategorie_new"}
srm = {}
for r in wb["Städte-Regionen-Matching"].iter_rows(min_row=2, values_only=True):
    if r[0] and r[1]: srm[str(r[0]).strip().lower()] = (str(r[1]).strip(), str(r[3] or "").strip())
sb = {}
for r in wb["Serienbriefe"].iter_rows(min_row=2, values_only=True):
    if r[2]:
        sb[nd(r[2])] = dict(sent=r[1], prio=r[3], cat=r[4], cat_new=r[5], ma=r[6], who=r[9], status=r[11], region=r[22], gesellschafter=r[25], contact=r[37] or r[31], email=r[32], fu=r[46], comment=r[47], platform=r[48])
hs = {}
for r in wb["Hubspot_Export"].iter_rows(min_row=2, values_only=True):
    if r[17]: hs[nd(r[17])] = dict(status=r[2], who=r[9], plz=r[14], city=r[15], region=r[16], street=r[13], contact=f"{r[5] or ''} {r[6] or ''}".strip(), email=r[7])
# ---------- v3 Targets (BA11 rows): detect hand edits vs the v3 auto rule
v3 = openpyxl.load_workbook(f"{SCR}/v3_read.xlsx", read_only=True, data_only=True)["Targets"]
v3rows = {nd(r[3]): dict(cls=r[5], prio=r[7], stage=r[8], who=r[9], notes=r[22], city=r[15], name=r[4]) for r in v3.iter_rows(min_row=5, max_row=1004, values_only=True) if r[3]}
# ---------- maps
PH1 = {"INT":"DST","DEA":"DST","DEA_GEN":"DST","DEA_CON":"DST","SER_MAI":"SER","SER_ITS":"MSP","SER_PLA":"INF","SER_PLA_1":"INF","SER_PLA_2":"INF","OEM":"DEV",
       "B2C":("OTH","Homecare / B2C"),"DEA_B2C":("OTH","Homecare / B2C"),"HEC":("OTH","Healthcare-adjacent"),"OOS":("OTH","Dental or veterinary"),"OTH":("OTH","Not medtech")}
MTI_OUT = {"Auftragsfertigung":"Contract manufacturer","Patiententherapie":"Therapy devices","Verbrauch_Hygiene":"Consumables / hygiene","Implantat":"Implants","Pharma_Reagenz":"Pharma / reagents",
           "Homecare":"Homecare / B2C","Nur_Dental":"Dental only","Bildgebung":"Big imaging","Betreiber":"Operator","Software":"Software only","Unpassende_Branche":"Not medtech","Ausland":"Abroad","Tochtergesellschaft":"Subsidiary"}
SECT = {"POC":"POC","SERV":"SER","INFRA":"INF","DEV":"DEV","LAB":("OTH","Lab")}
M40MAP = {"DEV_SERVICE":"SER","HOSP_IT":"MSP","DEV_SALES":"DST","CLINIC_INFRA":"INF","CDMO":("OTH","Contract manufacturer"),"LAB":("OTH","Lab")}
STAGE_HS = {"Letter Sent":"Letter Sent","Follow-Up Sent":"Follow-Up Sent","Follow-up Sent":"Follow-Up Sent","Follow-Up 2 Sent":"Follow-Up 2 Sent","Follow-Up Call done":"Follow-Up Call done",
            "Contact Made":"Contact Made","Initial meeting done":"Initial meeting done","Financials Received":"Financials Received","LOI":"LOI","Converted to deal":"Converted to deal","Hold":"Hold","Lost":"Lost"}
STAGE_DB = {"followup1":"Follow-Up Sent","followup2":"Follow-Up 2 Sent","contact":"Contact Made","meeting":"Initial meeting done","financials":"Financials Received","declined":"Lost","hold":"Hold"}
STAGE_NO = {"Long list":1,"Actionable":2,"Letter Sent":3,"Follow-Up Sent":4,"Follow-Up 2 Sent":5,"Follow-Up Call done":6,"Contact Made":7,"Initial meeting done":8,"Financials Received":9,"Indicative offer sent":10,"LOI":11,"Converted to deal":12}
DEAL_FACTS = {"baaske-medical.de": (10, "Lübbecke", "2026-11-27"), "com2med.de": (20, None, "2026-09-07"), "endoberatung.de": (9, None, "2026-09-07"), "hwv-med.de": (36, "Bremen", None), "medizinservice-sachsen.de": (35, None, "2026-07-29"), "golmed.de": (27, None, "2026-07-29"), "kvggmbh.de": (18, None, "2026-04-10")}  # staff and city per deals.md 08.12.2026
SENT = set(json.load(open(f"{SCR}/sent_domains.json")))
# e-mail outreach 2026 ("Repuro Gruppe", Flo, Roman cc), from both mailboxes: domain -> first mail date
_em1 = json.load(open(f"{LP}/data/input/261208_emailed_domains_BA9_BA10.json", encoding="utf-8"))
_em2 = json.load(open(f"{LP}/data/input/261208_email_outreach_domains.json", encoding="utf-8"))
ALIAS = {"sebagmbh.com":"sebagmbh.de","wefi-medical.de":"shop.wefi-medical.de","medida.de":"medida-shop.de","saarmed.de":"saar-med.de","juntermanns.com":"juntermanns-medizintechnik.de",
         "schupp-gmbh.de":"schupp.shop","vitamed-quinger.com":"home.vitamed4u.de","pinoshop.com":"pinoshop.de","pino-gmbh.de":"pinoshop.de","hansagt.com":"hansagt.de"}
SKIP_MAIL = {"gmx.de","t-online.de","icloud.com","me.com","online.de","aquin.com","everto-consulting.de","quantum-partners.de","hega-medical.de"}  # private mailboxes and advisers
EMAILED = {}
for d, v in _em2.items():
    d2 = ALIAS.get(d, d)
    if d2 in SKIP_MAIL: continue
    EMAILED[d2] = min(EMAILED.get(d2, "9999"), v["first"])
for d, v in _em1.items():
    d2 = ALIAS.get(d, d)
    if d2 in SKIP_MAIL: continue
    EMAILED[d2] = min(EMAILED.get(d2, "9999"), str(v)[:10])
MAIL_REPLIES = {"endomed.de": ("Initial meeting done", "Reply 05.10.2026, Teams meeting 06.10.2026 (Flo), follow-up 16.10.2026", "2026-10-16"),
                "eg-medizin.de": ("Contact Made", "Reply 20.10.2026, Teams meeting proposed for 27.10.2026", "2026-10-21"),
                "mcv-group.de": ("Contact Made", "Reply 24.09.2026", "2026-09-24"),
                "mefina-medical.de": ("Lost", "Project VITA via Aquin: NDA 02.10.2026, factbook received; declined by Roman 01.12.2026 (thesis fit)", "2026-12-01")}  # Sent_BA1-7 and Sent_BA8 of 3_Deals/1_Sourcing/Briefaktion 2/260925_Repuro longlist_v3.xlsx: the 407 letters that went out
DEALS = {  # as of 08.12.2026; before a rerun take the stages from the deal records in ALLEX (MCP repuro)
 "baaske-medical.de": ("Indicative offer sent", "Project CARE: indicative offer signed 13.10.2026; LOI draft sent 05.11.2026, adviser mark-up 27.11.2026"),
 "com2med.de": ("Hold", "LOI signed 05/2026, DD started 06/2026; paused since 09/2026, continuation open"),
 "endoberatung.de": ("Lost", "LOI signed 2026; seller ended the process 06.09.2026"),
 "hwv-med.de": ("Lost", "LOI negotiation 2025/26, dead"),
 "medizinservice-sachsen.de": ("Lost", "Indicative offer 2026, dead 29.07.2026"),
 "golmed.de": ("Lost", "Indicative offer declined 06/2026, dead 29.07.2026"),
 "kvggmbh.de": ("Hold", "Offer negotiation 2026, on hold"),
}
SEP = chr(10) + "§§" + chr(10)
for _d in sorted(EMAILED):
    if _d not in _known:
        _r = {k: None for k in recs[0]}; _r.update(domain=_d, dom=_d, full_name=_d, source="Mail outreach 2026", manual_note="Approached by mail (Flo, Roman cc), not in ALLEX: name and classification to check"); recs.append(_r)
def text_of(r): return (r["full_name"] or "") + " " + r["dom"] + SEP + " ".join(str(x or "") for x in (r["leistung_text"], (r["scraped_text"] or "")[:6000]))
def ith_hint(r):
    h = decide(text_of(r))[2]; return "ITH" in h and sum(w for _,w in h["ITH"]) >= 2
def classify(r):
    """-> code, out_reason, basis, detail"""
    dom = r["dom"]; alt = []
    # 0 hand (v3 edits that differ from v3 auto rule are treated as hand labels)
    # 1 M40
    prim, pv = m40_primary(dom)
    if prim:
        if prim == "MED_IT_HW": code = "ITH" if "medical_it_hardware" in m40acts[dom] else "POC"; return code, None, "M40 research", f"M40 {prim}"
        if prim == "OUT":
            if "own_brand_medical_devices" in m40acts[dom]: return "DEV", None, "M40 research", "M40 OUT, own-brand maker"
            return "OTH", "Not medtech", "M40 research", "M40 OUT"
        m = M40MAP[prim]
        if isinstance(m, tuple): return m[0], m[1], "M40 research", f"M40 {prim}"
        return m, None, "M40 research", f"M40 {prim}"
    # 2 Phase I category (hand-reviewed, 2025)
    cat = newcat.get(dom) or oldcat.get(dom) or (r["klass"] if r["klass"] in PH1 else None)
    if cat and cat in PH1:
        m = PH1[cat]
        if cat == "OEM" and r["klass_mti"] == "D":
            rc_ = (r["klass_mti_reason"] or "").split(":")[0]; return "OTH", MTI_OUT.get(rc_, "Not medtech"), "MTI screen", f"Phase I OEM, MTI D {rc_}"
        if isinstance(m, tuple): return m[0], m[1], "Phase I category", f"Phase I {cat}"
        return m, None, "Phase I category", f"Phase I {cat}"
    # 3 MTI screen (M39, Nov 2026)
    k = r["klass_mti"]
    if k:
        rc_ = (r["klass_mti_reason"] or "").split(":")[0]; secs = [s for s in (r["mti_sector"] or "").split(",") if s]
        if k == "D": return "OTH", MTI_OUT.get(rc_, "Not medtech"), "MTI screen", f"MTI D {rc_}"
        if k == "E": return "DST", None, "MTI screen", f"MTI E plain trader {','.join(secs)}"
        if rc_ == "Technischer_Service": return "SER", None, "MTI screen", f"MTI {k} {rc_} {','.join(secs)}"
        if rc_ == "Einrichtung_Installation": return "INF", None, "MTI screen", f"MTI {k} {rc_} {','.join(secs)}"
        if secs:
            p = secs[0]
            if p == "POC": return ("ITH" if ith_hint(r) else "POC"), None, "MTI screen", f"MTI {k} {rc_} {','.join(secs)}"
            if p == "SERV": return "SER", None, "MTI screen", f"MTI {k} {rc_} {','.join(secs)}"
            m = SECT[p]
            if isinstance(m, tuple): return m[0], m[1], "MTI screen", f"MTI {k} {rc_} {','.join(secs)}"
            if rc_ == "System_Integration" and m == "DEV": return "SER", None, "MTI screen", f"MTI {k} {rc_} {','.join(secs)}"
            return m, None, "MTI screen", f"MTI {k} {rc_} {','.join(secs)}"
        # C without sector -> keywords below
    # 4 Phase I letters (ambulatory distributor thesis 2025)
    if r["klass"] in ("A","B","C"):
        if r["service_flag"] == 1 and r["distributor_flag"] == 0: return "SER", None, "Phase I class", f"Phase I {r['klass']} service only"
        return "DST", None, "Phase I class", f"Phase I {r['klass']}"
    if r["klass"] == "S": return "OTH", "Subsidiary", "Phase I class", "Phase I S"
    # 5 keywords
    code, reason, hits = decide(text_of(r))
    if code: return code, reason, "Keywords", "kw " + ", ".join(k for c_,v in hits.items() for k,_ in v if (c_ == code or c_ == "OUT:" + str(reason)))[:120]
    if r["klass"] == "D": return "OTH", "Not a fit (Phase I)", "Phase I class", "Phase I D"
    if k == "C": return "OTH", None, "MTI screen", "MTI C, no sector"
    return "OTH", None, "Unclassified", ("no website text" if len(r["scraped_text"] or "") < 200 else "no keyword hit")
# ---------- backtests (keyword-only)
def kwonly(r): return decide(text_of(r))[0]
bydom = {r["dom"]: r for r in recs}
def report(name, pairs):
    conf = collections.Counter(); n = 0
    for lab, pred in pairs: conf[(str(lab), pred or "-")] += 1; n += 1
    ok = sum(v for (a,b),v in conf.items() if a == b); cov = sum(v for (a,b),v in conf.items() if b != "-")
    print(f"\n== {name}: n={n}, keyword hit {cov} ({cov/n:.0%}), correct {ok} ({ok/n:.0%} of all, {ok/max(cov,1):.0%} of hits)")
    labs = sorted(set(a for a,_ in conf)); preds = sorted(set(b for _,b in conf))
    print("label\\pred".ljust(10), " ".join(p.rjust(5) for p in preds))
    for a in labs: print(a.ljust(10), " ".join(str(conf.get((a,p),0)).rjust(5) for p in preds))
pairs = []
for d, cat in newcat.items():
    if d in bydom and cat in PH1:
        m = PH1[cat]; lab = m[0] if isinstance(m, tuple) else m
        if len(bydom[d]["scraped_text"] or "") >= 200: pairs.append((lab, kwonly(bydom[d])))
report("Phase I hand categories (New categories, 2025) with site text", pairs)
cal = json.load(open(f"{LP}/tests/fixtures/m40_calibration.json", encoding="utf-8"))["labels"]
AV2CODE = {"MED_IT_HW":"ITH/POC","DEV_SERVICE":"SER","HOSP_IT":"MSP","DEV_SALES":"DST","CLINIC_INFRA":"INF","CDMO":"OTH","LAB":"OTH","OUT":"OTH"}
pairs = []
for l in cal:
    d = nd(l["domain"]); 
    if d in bydom and len(bydom[d]["scraped_text"] or "") >= 200:
        lab = AV2CODE[l["primary"][0]]; p = kwonly(bydom[d]); p = "ITH/POC" if p in ("ITH","POC") else p; pairs.append((lab, p))
report("M40 calibration labels (desk research, 12/2026)", pairs)
fx = json.load(open(f"{LP}/tests/fixtures/mti_fixture.json", encoding="utf-8"))["companies"]
pairs = []
for f in fx:
    d = nd(f.get("domain")); 
    if d in bydom and len(bydom[d]["scraped_text"] or "") >= 200:
        lab = {"A":"MTI","B":"MTI","E":"DST","D":"OTH"}.get(f["label"]); p = kwonly(bydom[d]); 
        if lab == "MTI": p = "MTI" if p in ("POC","ITH","SER","MSP","INF","DEV") else p
        pairs.append((lab, p))
report("M39 MTI fixture (verified labels)", pairs)
# ---------- full decision
out = []; stats = collections.Counter()
for r in recs:
    dom = r["dom"]; code, reason, basis, detail = classify(r)
    v3r = v3rows.get(dom)
    # hand edits in v3: classification differs from what v3 auto produced? v3 auto == v3 stored (no hand edits detectable) -> keep v3 Notes text only
    # Prio and Out
    prio, out_reason = None, reason
    sub = r["is_subsidiary"] == 1 or (r["filter_reason"] or "").startswith("confirmed subsidiary") or r["klass"] == "S"
    pe = r["is_pe_backed"] == 1
    ma = r["ma_count"] if isinstance(r["ma_count"], (int,float)) else None
    if dom in DEAL_FACTS:
        ma = DEAL_FACTS[dom][0]
    if r["prio"] == "Duplicate": prio, out_reason = "4 Out", "Duplicate"
    elif code == "OTH" and reason: prio = "4 Out"
    elif sub: prio, out_reason = "4 Out", "Subsidiary"
    elif pe: prio, out_reason = "4 Out", "PE-owned"
    elif ma is not None and 0 < ma < 5: prio, out_reason = "4 Out", "Too small (under 5 staff)"
    elif dom.endswith(".wlw"): prio, out_reason = "4 Out", "No website"
    else:
        strong = (r["klass_mti"] in ("A","B")) or (r["klass"] in ("A","B")) or (newcat.get(dom) or oldcat.get(dom) or r["klass"]) in ("INT","DEA","DEA_GEN","DEA_CON","SER_MAI","SER_ITS","SER_PLA","SER_PLA_1","SER_PLA_2") or (m40_primary(dom)[0] not in (None,"OUT","CDMO","LAB"))
        prio = "2 Add-on" if (strong and code != "OTH") else "3 Review"
    # Stage
    sbr = sb.get(dom); hsr = hs.get(dom)
    stage = None; src_stage = None; notes_batch = None
    if dom in DEALS: stage, note_deal = DEALS[dom]; src_stage = "deals.md"
    else:
        note_deal = None
        if dom in MAIL_REPLIES: stage, src_stage = MAIL_REPLIES[dom][0], "Mailbox"; note_deal = MAIL_REPLIES[dom][1]
        elif sbr and sbr.get("fu") in STAGE_HS and (dom in SENT or dom in EMAILED): stage, src_stage = STAGE_HS[sbr["fu"]], "Letter campaign tracker" if dom in SENT else "Tracker (mail wave)"
        elif sbr and dom not in SENT and dom not in EMAILED and not r["outreach_sent_at"] and not r["outreach_status"]: notes_batch = f"Prepared for {r['briefaktion'] or 'a batch'} ({sbr.get('sent')}), not sent"
        elif hsr and hsr.get("status") in STAGE_HS: stage, src_stage = STAGE_HS[hsr["status"]], "HubSpot"
        elif r["outreach_status"] in STAGE_DB: stage, src_stage = STAGE_DB[r["outreach_status"]], "ALLEX"
        elif r["outreach_sent_at"] or r["pipeline_stage"] == "approached": stage, src_stage = "Letter Sent", "ALLEX"
        elif dom in EMAILED: stage, src_stage = "Letter Sent", "Mail (Flo, Roman cc)"
    owner = r["gesellschafter_name"] or r["owner_name"] or (sbr and sbr.get("gesellschafter") if sbr and isinstance(sbr.get("gesellschafter"), str) and sbr["gesellschafter"] not in ("Gesellschafter","Gesellschafterin") else None)
    if not owner and r["all_gesellschafter"]:
        try:
            g = json.loads(r["all_gesellschafter"]); nat = [x for x in g if x.get("type") == "natural_person"]
            if nat: owner = "; ".join(f"{x['name']} ({x.get('pct','')}%)" if x.get("pct") else x["name"] for x in nat[:3])
        except Exception: pass
    if stage is None:
        if prio == "4 Out": stage = None
        elif prio == "2 Add-on" and owner and not sub and ((ma or 0) >= 5 or r["revenue_tsd_eur"]): stage = "Actionable"
        else: stage = "Long list"
    if stage and stage not in ("Long list","Actionable") and prio == "4 Out":
        prio = "2 Add-on" if (r["klass"] in ("A","B")) else "3 Review"
        if out_reason and out_reason in ("Too small (under 5 staff)","Subsidiary","PE-owned","No website","Duplicate"): notes_pre = f"ALLEX flag: {out_reason}"; out_reason = None
        elif out_reason: notes_pre = f"Outside the MTI thesis: {out_reason}"; out_reason = None
        else: notes_pre = None
        if code == "OTH" and r["klass"] in ("A","B","C"):
            code = "SER" if (r["service_flag"] == 1 and r["distributor_flag"] == 0) else "DST"; basis = "Phase I class"; detail = f"Phase I {r['klass']} (approached 2025)"
    else: notes_pre = None
    # fields
    plz = city = None
    if r["plz_ort"]:
        m = re.match(r"^\s*(\d{4,5})\s+(.*)$", r["plz_ort"]); 
        if m: plz, city = m.group(1), m.group(2).strip().title() if m.group(2).isupper() else m.group(2).strip()
    city = r["city"] or city or (hsr and hsr.get("city")) or (v3r and v3r.get("city")) or (DEAL_FACTS.get(dom, (None, None, None))[1])
    if not plz and hsr: plz = hsr.get("plz")
    region = r["region"] or (sbr and sbr.get("region") and re.sub(r"^(in der|im|in|am|an der|auf der)\s+", "", sbr["region"])) or (hsr and hsr.get("region") and re.sub(r"^(in der|im|in|am|an der|auf der)\s+", "", hsr["region"]))
    if not region and city and city.lower() in srm: region = srm[city.lower()][0]
    contact = r["gf_name"] or (sbr and sbr.get("contact")) or (hsr and hsr.get("contact"))
    email = r["gf_email"] or (sbr and sbr.get("email")) or (hsr and hsr.get("email"))
    def dt(x):
        if not x: return None
        if isinstance(x, datetime.datetime): return x.date()
        try: return datetime.date.fromisoformat(str(x)[:10])
        except Exception: return None
    letter = dt(r["outreach_sent_at"]) or (dt(sbr and sbr.get("sent")) if dom in SENT else None) or dt(EMAILED.get(dom))
    last = max([d for d in (dt(r["followup2_at"]), dt(r["followup1_at"]), letter, dt(DEAL_FACTS.get(dom, (None, None, None))[2]), dt(EMAILED.get(dom)), dt(MAIL_REPLIES.get(dom, (None, None, None))[2])) if d], default=None)
    src = {"WLW":"ALLEX (WLW)","ORBIS":"ALLEX (Orbis)","Orbis":"ALLEX (Orbis)","MANUAL":"ALLEX (manual)","serienbriefe":"Letter campaign 2025","BA11_src":"BA11 OEM longlist (Nov 2026)","Mail outreach 2026":"Mail outreach 2026 (not in ALLEX)"}.get(r["source"], r["source"])
    notes = []
    if notes_pre: notes.append(notes_pre)
    if notes_batch: notes.append(notes_batch)
    if src_stage == "ALLEX" and dom not in SENT and dom not in EMAILED: notes.append("Letter recorded in ALLEX only, not in the Sent sheets")
    if dom in EMAILED: notes.append(f"Mail outreach {EMAILED[dom][8:10]}.{EMAILED[dom][5:7]}.{EMAILED[dom][:4]} (Flo, Roman cc)")
    if note_deal: notes.append(note_deal)
    if v3r and v3r.get("notes"): notes.append(str(v3r["notes"]))
    elif r["manual_note"] and r["source"] != "BA11_src": notes.append(str(r["manual_note"])[:200])
    if sbr and sbr.get("comment"): notes.append(str(sbr["comment"])[:150])
    if sbr and sbr.get("who"): notes.append(f"Letter 2025 by {'FF' if 'Flor' in str(sbr['who']) else 'RD'}")
    if r["klass_mti"] and basis != "MTI screen": notes.append(f"MTI {r['klass_mti']}{(' ' + r['mti_sector']) if r['mti_sector'] else ''}")
    if (newcat.get(dom) or oldcat.get(dom)) and basis != "Phase I category": notes.append(f"Phase I {newcat.get(dom) or oldcat.get(dom)}")
    if r["filter_reason"] and prio == "4 Out" and out_reason in ("Subsidiary","Too small (under 5 staff)"): notes.append(str(r["filter_reason"])[:80])
    kwh = decide(text_of(r))[2]; kwlist = sorted(((sum(w for _,w in v), c_, [k for k,_ in v][:3]) for c_,v in kwh.items()), reverse=True)[:3]
    kwtxt = "; ".join(f"{c_}: {', '.join(ks)}" for s,c_,ks in kwlist)
    stats[(code, prio, stage)] += 1
    out.append(dict(source=src, domain=r["dom"], name=r["full_name"], cls=code, prio=prio, stage=stage, who="RD", staff=ma, revenue=(round(r["revenue_tsd_eur"]/1000,1) if r["revenue_tsd_eur"] else None),
        owner=owner, out_reason=out_reason if prio == "4 Out" else None, plz=plz, city=city, region=region, contact=contact, email=email, letter=letter.isoformat() if letter else None,
        last=last.isoformat() if last else None, notes="; ".join(notes)[:400] or None, batch=r["briefaktion"], basis=basis, detail=detail, kw=kwtxt or None,
        ph1=" ".join(x for x in (r["klass"], newcat.get(dom) or oldcat.get(dom), r["prio"]) if x) or None, mti=(f"{r['klass_mti']} {r['mti_sector'] or ''} {(r['klass_mti_reason'] or '').split(':')[0]}".strip() if r["klass_mti"] else None), stage_src=src_stage))
exp = {}
for cde in ORDER + ["OTH"]:
    exp[cde] = {}
    for st, n in STAGE_NO.items(): exp[cde][n] = sum(1 for o in out if o["cls"]==cde and o["prio"]!="4 Out" and o["stage"] in STAGE_NO and STAGE_NO[o["stage"]] >= n)
    exp[cde]["Hold"] = sum(1 for o in out if o["cls"]==cde and o["stage"]=="Hold"); exp[cde]["Lost"] = sum(1 for o in out if o["cls"]==cde and o["stage"]=="Lost")
    exp[cde]["Out"] = sum(1 for o in out if o["cls"]==cde and o["prio"]=="4 Out")
json.dump(exp, open(f"{SCR}/funnel_v4_expected.json", "w"), indent=1)
json.dump(out, open(f"{SCR}/funnel_v4_rows.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0, default=str)
print("\n== rows", len(out))
print("classification x prio"); 
t = collections.Counter((o["cls"], o["prio"]) for o in out)
for cde in ORDER + ["OTH"]: print(cde.ljust(4), {p: t.get((cde,p),0) for p in ("2 Add-on","3 Review","4 Out")})
print("basis", collections.Counter(o["basis"] for o in out))
print("stage", collections.Counter(o["stage"] for o in out))
print("stage x cls (not Out)"); t2 = collections.Counter((o["stage"], o["cls"]) for o in out if o["prio"] != "4 Out")
for st in ["Long list","Actionable","Letter Sent","Follow-Up Sent","Follow-Up 2 Sent","Contact Made","Initial meeting done","Financials Received","LOI","Hold","Lost"]:
    print(st.ljust(22), {cde: t2.get((st,cde),0) for cde in ORDER+["OTH"]})
print("out reasons", collections.Counter(o["out_reason"] for o in out if o["prio"]=="4 Out").most_common(20))
print("fill", {f: sum(1 for o in out if o[f]) for f in ("name","staff","revenue","owner","plz","city","region","contact","email","letter","notes","kw")})
print("stage source", collections.Counter(o["stage_src"] for o in out))
print("approached but ALLEX-only stage:", collections.Counter((o["batch"], o["source"]) for o in out if o["stage_src"]=="ALLEX"))
print("out reasons among DST-labelled misses:", collections.Counter(decide(text_of(bydom[d]))[1] for d,cat in newcat.items() if d in bydom and PH1.get(cat)=="DST" and decide(text_of(bydom[d]))[0]=="OTH"))
print("EMAILED", len(EMAILED), "rows added", sum(1 for r in recs if r["source"]=="Mail outreach 2026"), "| stage src", collections.Counter(o["stage_src"] for o in out))
print("BA9/BA10 stages:", collections.Counter((o["batch"], o["stage"]) for o in out if o["batch"] in ("BA9","BA10")))
print("BA11 rows cls", collections.Counter(o["cls"] for o in out if o["source"].startswith("BA11")))
