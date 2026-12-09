import sys, json, datetime, os, collections
sys.path.insert(0, r"C:\Users\RomanDobriakov\AppData\Local\Temp\claude\s\475489484821\scratchpad")
from funnel_keywords import KW, RULES, NON_KEYWORDS, ORDER, P
import win32com.client as w, pythoncom
SCR = r"C:\Users\RomanDobriakov\AppData\Local\Temp\claude\s\475489484821\scratchpad"
SRC = os.path.join(SCR, "v4_build_src.xlsx")
OUTDIR = r"C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\3_Deals\1_Sourcing\Target funnel"
OUT = os.path.join(OUTDIR, "261208_Repuro_Target funnel_v4.xlsx")
rows = json.load(open(os.path.join(SCR, "funnel_v4_rows.json"), encoding="utf-8"))
exp = json.load(open(os.path.join(SCR, "funnel_v4_expected.json")))
CAP = 3404; N = len(rows); LAST = 4 + N
order = {"SER":0,"MSP":1,"ITH":2,"POC":3,"INF":4,"DST":5,"DEV":6,"OTH":7}
STAGE_NO = {"Long list":1,"Actionable":2,"Letter Sent":3,"Follow-Up Sent":4,"Follow-Up 2 Sent":5,"Follow-Up Call done":6,"Contact Made":7,"Initial meeting done":8,"Financials Received":9,"LOI":10,"Converted to deal":11,"Hold":12,"Lost":13}
SORT = {"Converted to deal":0,"LOI":1,"Indicative offer sent":2,"Financials Received":3,"Initial meeting done":4,"Contact Made":5,"Follow-Up Call done":6,"Follow-Up 2 Sent":7,"Follow-Up Sent":8,"Letter Sent":9,"Hold":10,"Actionable":11,"Long list":12,"Lost":13}
rows.sort(key=lambda o: (SORT.get(o["stage"], 13) if o["prio"] != "4 Out" else 14, order[o["cls"]], (o["name"] or "").lower()))
def serial(d):
    if not d: return None
    y,m,dd = map(int, d[:10].split("-")); return (datetime.date(y,m,dd) - datetime.date(1899,12,30)).days
xlPasteFormats, xlValidateList, xlPasteAll = -4122, 3, -4104
pythoncom.CoInitialize()
app = w.DispatchEx("Excel.Application"); app.Visible = False; app.DisplayAlerts = False; app.ScreenUpdating = False
wb = app.Workbooks.Open(SRC); app.Calculation = -4135
def fmt(src, dst): src.Copy(); dst.PasteSpecial(xlPasteFormats); app.CutCopyMode = False
def setlist(rng, formula):
    rng.Validation.Delete(); rng.Validation.Add(xlValidateList, 1, 1, formula); rng.Validation.InCellDropdown = True; rng.Validation.IgnoreBlank = True
try:
    tx = wb.Worksheets("Taxonomy")
    OUT_REASONS = ["Not medtech","Contract manufacturer","Consumables / hygiene","Pharma / reagents","Therapy devices","Homecare / B2C","Implants","Lab","Dental only","Dental or veterinary","Veterinary","Big imaging","Operator","Software only","Healthcare-adjacent","Abroad","Subsidiary","PE-owned","Too small (under 5 staff)","No website","Duplicate","Not a fit (Phase I)"]
    BASIS = ["Hand","M40 research","Phase I category","Phase I class","MTI screen","Keywords","Unclassified"]
    tx.Range("R5").Value = "Out reason"; tx.Range(f"R6:R{5+len(OUT_REASONS)}").Value = [[x] for x in OUT_REASONS]
    tx.Range("T5").Value = "Basis"; tx.Range(f"T6:T{5+len(BASIS)}").Value = [[x] for x in BASIS]
    fmt(tx.Range("N5"), tx.Range("R5")); fmt(tx.Range("N5"), tx.Range("T5")); fmt(tx.Range("L6"), tx.Range(f"R6:R{5+len(OUT_REASONS)}")); fmt(tx.Range("L6"), tx.Range(f"T6:T{5+len(BASIS)}"))
    tx.Columns("Q").ColumnWidth = 3; tx.Columns("R").ColumnWidth = 24; tx.Columns("S").ColumnWidth = 3; tx.Columns("T").ColumnWidth = 18
    tx.Range("B3").Value = "Lists behind the dropdowns. Definitions: 261208_Repuro_Taxonomy.md. Basis = where a firm's classification comes from (hand, M40 research, Phase I category 2025, Phase I class 2025, MTI screen Nov 2026, keywords)."
    # ---- reader H4: stage 10 "Indicative offer sent" (Strada criterion); H3: Hold defined consistently
    st = wb.Worksheets("Stages")
    st.Rows(15).Insert(); st.Range("B14:D14").Copy(); st.Range("B15:D15").PasteSpecial(xlPasteAll); app.CutCopyMode = False
    st.Range("B15:D15").Value = [[10, "Indicative offer sent", "Indicative offer sent to the owner; Strada's Phase II criterion: five by April 2027"]]
    st.Range("B16").Value = 11; st.Range("B17").Value = 12
    st.Range("D18").Value = "Parked by us or the owner; counted on its own row, not in the cumulative stages"
    st.Range("D19").Value = "Declined or dropped; counts as an answer, on its own row, not in the cumulative stages"
    tx.Range("J15").Insert(-4121); tx.Range("J14").Copy(); tx.Range("J15").PasteSpecial(xlPasteFormats); app.CutCopyMode = False; tx.Range("J15").Value = "Indicative offer sent"
    k = wb.Worksheets("KPI summary")
    k.Rows(15).Insert(); k.Range("B14:M14").Copy(); k.Range("B15:M15").PasteSpecial(xlPasteAll); app.CutCopyMode = False
    k.Range("B15").Value = 10; k.Range("C15").Value = "Indicative offer sent"; k.Range("B16").Value = 11; k.Range("B17").Value = 12
    k.Range("M16").Formula = '=IF(L15=0,"",L16/L15)'
    assert k.Range("C18").Value == "Hold" and k.Range("C19").Value == "Lost" and k.Range("C20").Value == "Out (Prio)", (k.Range("C18").Value, k.Range("C19").Value, k.Range("C20").Value)
    ws = wb.Worksheets("Targets")
    ws.Range("B5:W1004").Copy(); ws.Range(f"B1005:W{CAP}").PasteSpecial(xlPasteFormats); app.CutCopyMode = False
    ws.Range("C5:F1004").ClearContents(); ws.Range("H5:S1004").ClearContents(); ws.Range("U5:W1004").ClearContents()
    try: ws.Range("D5:D1004").Hyperlinks.Delete()
    except Exception: pass
    ws.Range(f"B5:B{CAP}").Formula = '=IF(D5="","",ROW()-4)'
    ws.Range(f"G5:G{CAP}").Formula = '=IF(F5="","",IF(F5="OTH","Other","MTI"))'
    ws.Range(f"T5:T{CAP}").Formula = '=IF(I5="","",IFERROR(MATCH(I5,Stages!$C$6:$C$17,0),""))'
    ws.Range("X4:AB4").Value = ["Batch","Basis","Keyword hits","Phase I class","MTI screen"]
    fmt(ws.Range("W4"), ws.Range("X4:AB4")); fmt(ws.Range(f"W5:W{CAP}"), ws.Range(f"X5:AB{CAP}"))
    for col, wd in {"C":22,"X":9,"Y":16,"Z":40,"AA":18,"AB":30}.items(): ws.Columns(col).ColumnWidth = wd
    ws.Columns("C").Hidden = False
    ws.Range(f"O5:O{CAP}").NumberFormat = "@"
    ws.Range(f"U5:V{CAP}").NumberFormatLocal = "TT.MM.JJJJ"
    ws.Range(f"L5:L{CAP}").NumberFormatLocal = "#.##0,0;(#.##0,0);-"
    cols = {"C":"source","D":"domain","E":"name","F":"cls","H":"prio","I":"stage","J":"who","K":"staff","L":"revenue","M":"owner","N":"out_reason","O":"plz","P":"city","Q":"region","R":"contact","S":"email","W":"notes","X":"batch","Y":"basis","Z":"kw","AA":"ph1","AB":"mti"}
    for col, key in cols.items(): ws.Range(f"{col}5:{col}{LAST}").Value = [[o[key] if o[key] not in ("",) else None] for o in rows]
    ws.Range(f"U5:U{LAST}").Value = [[serial(o["letter"])] for o in rows]
    ws.Range(f"V5:V{LAST}").Value = [[serial(o["last"])] for o in rows]
    for i, o in enumerate(rows):
        if o["domain"] and not o["domain"].endswith(".wlw"): ws.Hyperlinks.Add(ws.Range(f"D{5+i}"), "https://" + o["domain"] + "/", "", "", o["domain"])
    ws.Range(f"D5:D{CAP}").Font.Name = "Aptos Narrow"; ws.Range(f"D5:D{CAP}").Font.Size = 10
    setlist(ws.Range(f"F5:F{CAP}"), "=Taxonomy!$B$6:$B$13"); setlist(ws.Range(f"H5:H{CAP}"), "=Taxonomy!$G$6:$G$9")
    setlist(ws.Range(f"I5:I{CAP}"), "=Taxonomy!$J$6:$J$19"); setlist(ws.Range(f"J5:J{CAP}"), "=Taxonomy!$L$6:$L$7")
    setlist(ws.Range(f"N5:N{CAP}"), f"=Taxonomy!$R$6:$R${5+len(OUT_REASONS)}"); setlist(ws.Range(f"Y5:Y{CAP}"), f"=Taxonomy!$T$6:$T${5+len(BASIS)}")
    try: ws.AutoFilterMode = False
    except Exception: pass
    ws.Range(f"B4:AB{CAP}").AutoFilter(1)
    ws.Range("B3").Value = ("One row per firm: the ALLEX universe (WLW, Orbis, manual), the 2025 letter campaign and the BA11 OEM longlist. Blue columns are inputs. "
        "Classification, Prio and Out reason come from the source in Basis (hand > M40 research > Phase I category > MTI screen > Phase I class > keywords); stage from the letter tracker, HubSpot, ALLEX and deals. "
        "Actionable here = Prio 1 or 2, owner named in the register data, 5 or more staff. Sorted by funnel progress.")
    ws.PageSetup.PrintArea = "$B$2:$S$40"
    k = wb.Worksheets("KPI summary")
    k.Cells.Replace("$1004", f"${CAP}", 2, 1, False, False, False, False)
    assert k.Range("C22").Value == "Letters sent" and k.Range("C31").Value == "Actionable" and k.Range("C35").Value == "LOI", (k.Range("C22").Value, k.Range("C31").Value, k.Range("C35").Value)
    # H3: one reconciliation line; letters incl. Hold and Lost
    k.Rows(22).Insert(); k.Range("B23:D23").Copy(); k.Range("B22:D22").PasteSpecial(xlPasteAll); app.CutCopyMode = False
    k.Range("C22").Value = "Firms in the file = long list + Hold + Lost + Out"; k.Range("D22").Formula = "=L6+L18+L19+L20"
    k.Range("C23").Value = "Letters and mails sent (in the funnel, Hold and Lost) = companies contacted"; k.Range("D23").Formula = "=L8+L18+L19"
    # H2: Strada criterion as its own row; H1: Actual = since 28.10.2026, stock as reference column
    k.Rows(36).Insert(); k.Range("B35:G35").Copy(); k.Range("B36:G36").PasteSpecial(xlPasteAll); app.CutCopyMode = False
    k.Range("C36").Value = "Indicative offer sent (Strada criterion)"; k.Range("D36").Value = None; k.Range("G36").Value = "5 by April 2027"
    assert k.Range("C37").Value == "LOI", k.Range("C37").Value
    assert str(k.Range("B30").Value).startswith("KPIs: proposals") and k.Range("E31").Value == "Actual", (k.Range("B30").Value, k.Range("E31").Value)
    k.Range("B30").Value = "KPIs: proposals for 18.12, set together on 08.12. Actual counts Phase II only (letter, mail or activity dated 28.10.2026 or later); the stock of the 2025 campaign plus Phase II stands in the last column."
    k.Range("E31").Value = "Actual since 28.10.2026"; k.Range("H31").Value = "Stock (2025 + Phase II)"; fmt(k.Range("G31"), k.Range("H31")); fmt(k.Range("E32:E37"), k.Range("H32:H37"))
    assert k.Range("C43").Value == "Companies contacted, total", k.Range("C43").Value
    k.Range("D43").Formula = "=D23"; k.Range("B29").Value = None
    D = 'DATE(2026,10,28)'
    k.Range("E32").Formula = f'=COUNTIFS(Targets!$T$5:$T${CAP},">=2",Targets!$V$5:$V${CAP},">="&{D})'
    k.Range("E33").Formula = f'=COUNTIFS(Targets!$U$5:$U${CAP},">="&{D})'
    k.Range("E34").Formula = f'=COUNTIFS(Targets!$T$5:$T${CAP},">=8",Targets!$V$5:$V${CAP},">="&{D})'
    k.Range("E35").Formula = f'=COUNTIFS(Targets!$T$5:$T${CAP},">=9",Targets!$V$5:$V${CAP},">="&{D})'
    k.Range("E36").Formula = f'=COUNTIFS(Targets!$T$5:$T${CAP},">=10",Targets!$V$5:$V${CAP},">="&{D})'
    k.Range("E37").Formula = f'=COUNTIFS(Targets!$T$5:$T${CAP},">=11",Targets!$V$5:$V${CAP},">="&{D})'
    k.Range("H32").Formula = "=L7"; k.Range("H33").Formula = "=L8"; k.Range("H34").Formula = "=L13"; k.Range("H35").Formula = "=L14"; k.Range("H36").Formula = "=L15"; k.Range("H37").Formula = "=L16"
    for r_ in range(32, 38): k.Range(f"F{r_}").Formula = f'=IF(D{r_}="","",E{r_}-D{r_})'
    k.Columns("E").ColumnWidth = 14; k.Columns("G").ColumnWidth = 16; k.Columns("H").ColumnWidth = 14
    assert k.Range("B39").Value and str(k.Range("B39").Value).startswith("This week"), k.Range("B39").Value
    k.Range("B46:M46").Value = None; k.Range("B39:M39").Copy(); k.Range("B46:M46").PasteSpecial(xlPasteAll); app.CutCopyMode = False
    k.Range("B46").Value = "Phase II since 28.10.2026, next week"
    k.Range("C43:D44").Copy(); k.Range("C47:D49").PasteSpecial(xlPasteFormats); app.CutCopyMode = False
    k.Range("C47:C49").Value = [["Letters and mails sent since 28.10.2026"],["Firms with an activity since 28.10.2026"],["Actionable firms without a letter or mail yet"]]
    k.Range("D47").Formula = f'=COUNTIFS(Targets!$U$5:$U${CAP},">="&{D})'
    k.Range("D48").Formula = f'=COUNTIFS(Targets!$V$5:$V${CAP},">="&{D})'
    k.Range("D49").Formula = "=L7-L8"
    k.Range("B3").Value = f"Cumulative counts from Targets by classification ({N:,} firms: ALLEX universe, 2025 letter campaign, BA11 OEM longlist). Out = Prio 4, not in the funnel. Answer rates as in the 2025 letter campaign."
    mk = wb.Worksheets("Market")
    assert mk.Range("C14").Value.startswith("Financials Received to LOI") and mk.Range("C17").Value.startswith("Letter Sent"), (mk.Range("C14").Value, mk.Range("C17").Value)
    mk.Range("C14").Value = "Financials Received to LOI (via Indicative offer sent)"
    mk.Range("F15").Value = "Assumption near the 2025 campaign (this file: 7 of 49)"
    mk.Range("F16").Value = "Assumption near the 2025 campaign (this file: 49 meetings of 71 contacts)"
    mk.Range("F17").Value = "Assumption near the 2025 campaign (this file: 71 positive answers of 441 letters)"
    mk.Range("B3").Value = "Blue cells are inputs. Universe = register count x relevant share x sizeable share / coverage. The 2025 campaign in this file: 441 letters (407 in the Sent sheets, 33 recorded in ALLEX only, CARE), 71 positive answers, 49 meetings, 7 financials; the tracker of 2025 counted 480 letters and 78 positive answers before duplicates and Out-coded firms were removed."
    st = wb.Worksheets("Stages")
    st.Range("D7").Value = "Classification, owner-led and EBITDA band known; a letter can go out. In this file: Prio 1 or 2, owner named in the register data, 5 or more staff"
    kw = wb.Worksheets("Keywords")
    try: kw.AutoFilterMode = False
    except Exception: pass
    kw.Range("B5:Z400").ClearContents(); kw.Range("B5:Z400").ClearFormats()
    kw.Range("B2").Value = "Classification keywords"
    kw.Range("B3").Value = ("One keyword, one code. Core (2 points) is enough on its own, support (1 point) needs a second keyword. The pattern is the regex used by the keyword pass on the site text; name-only keywords match the company name. "
        "Rules R1 to R6 decide when codes compete. Backtest 08.12.2026 on 274 firms hand-labelled in 2025 with site text: a keyword hit for 91%, the right code for 54% of all firms (59% of the hits); the keyword pass is therefore a hint and the fallback basis, never the verdict.")
    kw.Range("B5:H5").Value = ["Code","Keyword","Language","Type","Out reason","Pattern (regex)","Note"]
    data = []
    for c,kwd,l,wt,r,n in KW:
        code = "OTH" if c.startswith("OUT:") else c; reason = c[4:] if c.startswith("OUT:") else None
        data.append([code, kwd, l, "core" if wt == 2 else "support", reason, r if r else P(kwd), n or None])
    data.sort(key=lambda x: (order[x[0]], x[4] or "", 0 if x[3]=="core" else 1, x[1].lower()))
    n = len(data)
    fmt(tx.Range("B5"), kw.Range("B5:H5")); fmt(tx.Range("B6"), kw.Range(f"B6:B{5+n}")); fmt(tx.Range("C6"), kw.Range(f"C6:H{5+n}"))
    kw.Range(f"G6:G{5+n}").NumberFormat = "@"; kw.Range(f"B6:H{5+n}").Value = data; kw.Range(f"C6:H{5+n}").HorizontalAlignment = -4131
    kw.Range(f"B5:H{5+n}").AutoFilter(1)
    r0 = 5
    kw.Range(f"J{r0}").Value = "Rules when codes compete"; fmt(tx.Range("B5"), kw.Range(f"J{r0}:K{r0}"))
    kw.Range(f"J{r0+1}:J{r0+len(RULES)}").Value = [[x.split(" ",1)[0]] for x in RULES]; kw.Range(f"K{r0+1}:K{r0+len(RULES)}").Value = [[x.split(" ",1)[1]] for x in RULES]
    fmt(tx.Range("B6"), kw.Range(f"J{r0+1}:J{r0+len(RULES)}")); fmt(tx.Range("C6"), kw.Range(f"K{r0+1}:K{r0+len(RULES)}")); kw.Range(f"K{r0+1}:K{r0+len(RULES)}").WrapText = True
    r1 = r0 + len(RULES) + 2
    kw.Range(f"J{r1}").Value = "Not keywords (too common or ambiguous; never decide a code)"; fmt(tx.Range("B5"), kw.Range(f"J{r1}:K{r1}"))
    kw.Range(f"K{r1+1}").Value = ", ".join(NON_KEYWORDS); fmt(tx.Range("C6"), kw.Range(f"J{r1+1}:K{r1+1}")); kw.Range(f"K{r1+1}").WrapText = True
    r2 = r1 + 3
    kw.Range(f"J{r2}").Value = "Where the classification of the 3,265 firms comes from (Basis)"; fmt(tx.Range("B5"), kw.Range(f"J{r2}:K{r2}"))
    basis_rows = [["Hand","Set by Roman or Christoph in this file"],["M40 research","Deep crawl and activity extraction, Dec 2026 (30 pilot firms)"],["Phase I category","Hand-reviewed business-model category of the 2025 letter campaign (INT, DEA, SER_MAI, SER_ITS, SER_PLA, OEM, B2C)"],
                  ["MTI screen","ALLEX MTI classifier, Nov 2026: class A to E, sector and reason code"],["Phase I class","ALLEX class of the 2025 distributor thesis (A platform, B add-on, C maybe)"],["Keywords","This keyword pass, when no other source exists"],["Unclassified","No website text or no keyword hit; Prio 3 Review"]]
    kw.Range(f"J{r2+1}:K{r2+len(basis_rows)}").Value = basis_rows; fmt(tx.Range("B6"), kw.Range(f"J{r2+1}:J{r2+len(basis_rows)}")); fmt(tx.Range("C6"), kw.Range(f"K{r2+1}:K{r2+len(basis_rows)}")); kw.Range(f"K{r2+1}:K{r2+len(basis_rows)}").WrapText = True
    for col, wd in {"A":6,"B":7,"C":34,"D":9,"E":9,"F":22,"G":44,"H":36,"I":3,"J":16,"K":90}.items(): kw.Columns(col).ColumnWidth = wd
    kw.Range(f"J{r0+1}:K{r2+len(basis_rows)}").VerticalAlignment = -4160
    kw.Activate(); app.ActiveWindow.DisplayGridlines = False; kw.Range("B2").Select()
    ix = wb.Worksheets("Index")
    ix.Range("B3").Value = "Target funnel for the Strada pipeline report. Last changed 08.12.2026."
    ix.Range("D8").Value = f"One row per firm, {N:,} firms: ALLEX universe, 2025 letter campaign, BA11 OEM longlist; classification, Prio, stage, register data, letter dates; Basis says where the classification comes from"
    ix.Range("D9").Value = "Cumulative count per funnel stage and classification, Hold, Lost, Out, answer rates, KPIs to 18.12 as stock and since 28.10.2026, this week and Phase II"
    ix.Range("B12:D12").Copy(); ix.Range("B13:D13").PasteSpecial(xlPasteAll); app.CutCopyMode = False
    ix.Range("B13:D13").Value = ["Keywords","Input: facts","Classification keywords with code, type and pattern; rules when codes compete; where each classification comes from"]
    app.Calculation = -4105; app.CalculateFull()
    got = {}
    codes = ["POC","ITH","SER","MSP","DST","DEV","INF","OTH"]
    hdr = [k.Range(f"{chr(68+i)}5").Value for i in range(8)]
    assert hdr == codes, hdr
    for i, cde in enumerate(codes):
        col = chr(68+i)
        got[cde] = {str(nn): int(k.Range(f"{col}{5+nn}").Value or 0) for nn in range(1,13)}
        got[cde]["Hold"] = int(k.Range(f"{col}18").Value or 0); got[cde]["Lost"] = int(k.Range(f"{col}19").Value or 0); got[cde]["Out"] = int(k.Range(f"{col}20").Value or 0)
    mism = [(cde, key, got[cde][key], exp[cde][key]) for cde in codes for key in got[cde] if got[cde][key] != exp[cde][key]]
    errors = []
    for sh in wb.Worksheets:
        vals = sh.UsedRange.Value
        if vals is None: continue
        if not isinstance(vals, tuple): vals = ((vals,),)
        for ri, row in enumerate(vals):
            for ci, v in enumerate(row):
                if isinstance(v, int) and -2146827000 < v < -2146826000: errors.append((sh.Name, ri+1, ci+1, v))
    totals = {"long": int(k.Range("L6").Value), "actionable": int(k.Range("L7").Value), "letters": int(k.Range("L8").Value), "meetings": int(k.Range("L13").Value), "offers": int(k.Range("L15").Value), "lost": int(k.Range("L19").Value), "out": int(k.Range("L20").Value), "firms_total": int(k.Range("D22").Value), "contacted": int(k.Range("D23").Value), "phase2_letters": int(k.Range("D47").Value or 0), "phase2_activity": int(k.Range("D48").Value or 0), "actionable_no_letter": int(k.Range("D49").Value), "actual_since": [k.Range(f"E{r_}").Value for r_ in range(32,38)]}
    wb.Worksheets("Index").Activate(); wb.Worksheets("Index").Range("B2").Select()
    print("check:", ws.Range("U5").Text, ws.Range("L6").Text, ws.Range("E5").Text); wb.SaveAs(OUT, 51)
    for sh in wb.Worksheets:
        sh.PageSetup.Orientation = 2; sh.PageSetup.Zoom = False; sh.PageSetup.FitToPagesWide = 1; sh.PageSetup.FitToPagesTall = 1 if sh.Name not in ("Keywords",) else 6
    wb.Worksheets("Keywords").PageSetup.PrintArea = f"$B$2:$K${5+n}"
    wb.ExportAsFixedFormat(0, os.path.join(SCR, "v4.pdf"))
    try: wb.SaveAs(os.path.join(OUTDIR, "261208_Repuro_Target funnel_vMaster.xlsx"), 51); print("vMaster saved")
    except Exception as ex: print("vMaster SaveAs failed, copy from v4 afterwards:", ex)
    res = {"rows": N, "mismatches": mism[:20], "n_mismatch": len(mism), "errors": errors[:10], "n_errors": len(errors), "totals": totals, "keywords": n, "match": not mism and not errors}
    print(json.dumps(res, indent=1)); json.dump(res, open(os.path.join(SCR, "v4_result.json"), "w"), indent=1)
finally:
    wb.Close(False); app.Quit(); del wb, app; pythoncom.CoUninitialize()
