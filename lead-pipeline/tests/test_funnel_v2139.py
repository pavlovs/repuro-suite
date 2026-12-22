"""Polish round after Roman's first look at v2.1.38 (v2.1.39, dashboard v2.1.55, 12.12.2026): one type scale on
the funnel screen, a way back a stage on every panel, one width per button row, the Responsible row and filter,
the rail Funnel / Fit rules / Funnel analysis / Phase 1, batch labels with the owner, the Master import rows
folded into vMaster, the analysis from the funnel's stages, count lines, the copy sweep, the phone kind."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.pipeline import db as pipeline_db
from tests.test_funnel_v2138 import _node
from tests.test_m42_taxo_v2 import _patch, _patch_as, csv_file, db, server  # noqa: F401  (fixtures)
from tests.test_m43_actionable import _review_firm, _row

TPL = Path(__file__).resolve().parents[1] / "src" / "pipeline" / "templates" / "dashboard_v2.html"


def _tpl() -> str:
    return TPL.read_text(encoding="utf-8")


# --- A: one type scale on the funnel screen (C1, C2, C4)
def test_funnel_screen_has_one_type_scale() -> None:
    tpl = _tpl()
    css = tpl[tpl.index(".pf {") : tpl.index(".fa {")]
    sizes = sorted(set(re.findall(r"\.pf[^{]*\{[^}]*?font-size:\s*(\d+)px", css)))
    assert sizes == ["12", "13", "14", "15", "17", "20"], sizes  # 20 / 15: the rules page headings; 14: the site-bar back arrow glyph
    assert ".pf .funnel button .n { font-size: 13px; font-weight: 700;" in css
    assert ".pf .funnel button .n .w { font-size: 13px; font-weight: 700;" in css  # open and done in one size (C1)
    assert ".pf .reason { margin-top: 6px; font-size: 13px;" in css  # the verdict on the body size (C2)
    assert ".pf .facts dd.big { font-weight: 700; }" in css and ".pf .reach-name { font-size: 13px;" in css
    assert "-webkit-line-clamp: 2" in css[css.index(".pf .sugg {") : css.index(".pf .sugg b")]  # the suggestion is never cut after four words
    assert ".pf .row.c2 { grid-template-columns: repeat(2, 1fr); }" in css
    assert "Mail: [['Mail sent', 's'], ['Replied', 'y'], ['Bounced', 'x']]" in tpl  # one letter, one meaning: b Call back, x Bounced, k moves up (16.12)
    assert "'s2'" not in tpl[tpl.index("function p2PanelLonglist") : tpl.index("var P2_PANELS")]


# --- B: back a stage (C3)
def test_every_panel_has_a_way_back_and_the_key() -> None:
    tpl = _tpl()
    panels = tpl[tpl.index("function p2PanelLonglist") : tpl.index("var P2_PANELS")]
    # v4 (16.12): Back, Dig deeper and Out in the same three places on every stage, Undo in the head
    assert panels.count("p2Moves(r, id") == 4 and "' data-t=\"back\"' : ' disabled'" in tpl and 'class="undo" data-t="undo">Undo' in tpl
    assert "(pf.site === false ? '<button type=\"button\" class=\"undo\" data-t=\"site\">Show site'" in tpl and 'id="pf-hide">Hide site' in tpl  # Hide site sits in the website bar
    assert "function p2Back(r)" in tpl and "if (k === 'Backspace' && id !== 'longlist') { e.preventDefault(); p2Tool('back'); return; }" in tpl
    assert "p2SetFields(r, { review_decision: '', act_decision: '' });" in tpl  # Enriched to Longlist: the decision opens again
    assert "By <span class=\"who\">" not in tpl and "pf-whosel" not in tpl  # C5: no floating owner control


def test_back_to_enriched_clears_the_channel_and_undo_restores_it(server: str, db: Path) -> None:  # noqa: F811
    """B4: as the Phase 2 login (chris), the two back payloads and the real undo payload; the stage rules replayed."""
    def stage(dom: str) -> str:  # p2StageOf without a Phase 2 contact
        r = _row(db, dom)
        return "longlist" if r["review_decision"] != "enrich" else "actionable" if r["act_decision"] in ("call", "mail") else "enriched"
    _review_firm(db)
    assert _patch_as(server, "dealer.de", {"act_decision": "mail"}, user="chris")[0] == 200 and stage("dealer.de") == "actionable"
    st, body = _patch_as(server, "dealer.de", {"act_decision": ""}, user="chris")  # "Back to Enriched"
    assert st == 200 and (_row(db, "dealer.de")["act_decision"] or "") == "" and stage("dealer.de") == "enriched"
    undo = {"review_decision": "enrich", "act_decision": "mail", "restore_taxo_set_by": "manual", "restore_taxo2_set_by": "chris", "restore_prio_v2_hand": 0}  # what p2Undo sends
    assert _patch_as(server, "dealer.de", undo, user="chris")[0] == 200 and _row(db, "dealer.de")["act_decision"] == "mail" and stage("dealer.de") == "actionable"
    assert _patch_as(server, "dealer.de", {"act_decision": ""}, user="chris")[0] == 200
    st, body = _patch_as(server, "dealer.de", {"review_decision": "", "act_decision": ""}, user="chris")  # "Back to Longlist"
    assert st == 200 and not _row(db, "dealer.de")["review_decision"] and not _row(db, "dealer.de")["act_decision"] and stage("dealer.de") == "longlist"


# --- C: Responsible, batches, the fold (C5, C7)
def test_responsible_row_filter_and_batch_labels() -> None:
    tpl = _tpl()
    # v4 (16.12): Responsible sits next to Priority in the head of every stage
    assert "[['roman', 'RD'], ['chris', 'CS']].map(function(w) { return '<button type=\"button\" class=\"' + (o === w[0] ? 'on' : '') + '\" data-who-set=\"' + w[0]" in tpl
    head = tpl[tpl.index("function p2PanelHead") : tpl.index("// History: every logged call")]
    assert "data-prio-set" in head and "data-who-set" in head
    assert tpl.count("p2PanelHead(r, v, id)") == 5  # the definition, then Long list, Enriched, Actionable, CRM
    assert "by: stage === 'actionable' ? p2Who(r) : actorLabel(getActor())" in tpl  # the log's by follows the row
    assert "ms('who', 'RD / CS', 'responsible', [['roman', 'RD'], ['chris', 'CS'], ['', 'Not set']]" in tpl
    assert "'vMaster': 'vMaster (Roman)', 'vMaster-CALIB': 'vMaster-CALIB (Roman, calibration)', 'vMaster-CS': 'vMaster-CS (Chris)'" in tpl
    got = _node(
        "DATA.records = [{ domain: 'a.de', review_set: 'vMaster', target_owner: 'roman', full_name: 'A' }, { domain: 'b.de', review_set: 'vMaster', target_owner: 'chris', full_name: 'B' },"
        " { domain: 'c.de', review_set: 'vMaster', full_name: 'C' }]; pf.batch = ['vMaster'];"
        "pf.f = { who: ['chris'] }; var cs = p2Rows('longlist').map(function(r) { return r.domain; });"
        "pf.f = { who: [''] }; var none = p2Rows('longlist').map(function(r) { return r.domain; });"
        "pf.f = {}; console.log(JSON.stringify({ cs: cs, none: none, label: p2SetLabel() }));"
    )
    assert got == {"cs": ["b.de"], "none": ["c.de"], "label": "vMaster (Roman)"}
    assert "function p2Who(r) { var o = r && r.target_owner; return o === 'chris' ? 'Chris' : o === 'roman' ? 'Roman' :" in tpl


def test_master_import_creates_into_vmaster_and_keeps_decisions(tmp_path: Path) -> None:
    assert pipeline_db.MASTER_IMPORT_SET == "vMaster"  # C7: no "Master import" batch any more
    src = Path(__file__).resolve().parents[1] / "src" / "pipeline" / "db.py"
    assert '"Master import"' not in src.read_text(encoding="utf-8")


# --- D: the rail (C6)
def test_rail_and_phase1_pages() -> None:
    tpl = _tpl()
    rail = tpl[tpl.index('<div class="side-modes">') : tpl.index('<div class="side-foot"')]
    assert [m for m in re.findall(r'data-mode="(\w+)" title="([^"]+)"', rail)] == [
        ("funnel", "Funnel"), ("today", "Activity log"), ("rules", "Fit rules"), ("analysis", "Funnel analysis"), ("market", "Market"), ("phase1", "Phase 1")]  # Today since v2.1.52, Market since v2.1.55
    items = re.findall(r"\{ id: '(\w+)',\s+group: '(\w+)'", tpl[tpl.index("var P1_ITEMS = [") : tpl.index("var SUBNAV = {")])
    assert [i[0] for i in items] == ["leads", "batchoverview", "baprep", "export", "followup", "dropoff", "activity", "funnel", "cohorts", "classes", "bottlenecks", "batchmap"]
    assert "if (m === 'phase1') m = sub.p1mode || 'review';" in tpl and "if (p1Mode(m)) sub.p1mode = m;" in tpl
    assert "if (m === 'funnel' || m === 'rules' || m === 'analysis' || m === 'today' || m === 'market' || PHASE2_ONLY) {\n    appEl.classList.remove('panel-open'); showMode(m);" in tpl
    titles = tpl[tpl.index("var TITLES = {") : tpl.index("var P1_ITEMS = [")]
    assert not re.search(r"[äöüÄÖÜ]|Auswertung|Karte|Review\b", titles.replace("'Letter review'", "")), titles


# --- E, F, H: count lines, the copy, the no-match grid, the panel name
def test_count_lines_copy_and_no_match_grid() -> None:
    tpl = _tpl()
    assert "html += '<div class=\"list-note\">' + [['long list', 'Long list'], ['enrich', 'Enrich'], ['out', 'Out']]" in tpl
    assert "Waiting for the register: ' + w" in tpl and "waiting for register data." not in tpl
    assert "(p2Ui.p1Open ? ', hide' : '')" in tpl and "· show" not in tpl
    for gone in ("Out reason, optional", "Next step, by whom", "owner behind it unknown", "Holding, behind it unknown", "s own mail and phone", "Not pulled yet",
                 "No phone or mail: find a contact", "The register lists no owner: who owns it?", "Research running for", "Target owner <select"):
        assert gone not in tpl, gone
    for here in ("Find a direct contact</button>", "Holding (owner unknown)", '<option value="">Out reason</option>', "placeholder=\"' + (crm ? 'Next step' : 'Next try')",
                 "function p2PanelName(r)", "function p2PhoneInfo(r, v)"):
        assert here in tpl, here
    got = _node(
        "var v1 = p2View({ domain: 'x.de', full_name: '1+ Systemhaus GmbH: Praxis-IT und MEDICAL OFFICE a | Startseite', gesellschafter_name: 'ANNA MUSTER', owner_phone: '+49 30 1', owner_phone_kind: 'direct' });"
        "var v2 = p2View({ domain: 'y.de', full_name: 'A very long firm name that goes on and on and on and on and on and on and on GmbH & Co. KG' });"
        "var v3 = p2View({ domain: 'z.de', full_name: 'Z', gesellschafter_name: 'ANNA MUSTER', gesellschafter_age: 62 });"
        "console.log(JSON.stringify({ n1: v1.name, n2: v2.name, l2: v2.name.length, s3: v3.suggestion, s1: v1.suggestion.why, kind: p2PhoneInfo({ owner_phone: '+49 30 1', owner_phone_kind: 'direct' }, v1), kind2: p2PhoneInfo({ owner_phone: '+49 30 1', owner_phone_kind: 'direct' }, { phone: '030 2' }) }));"
    )
    assert got["n1"] == "1+ Systemhaus GmbH: Praxis-IT und MEDICAL OFFICE a" and got["n2"].endswith("GmbH & Co. KG")  # whole, with the legal form (Roman 14.12)
    assert got["s3"] == {"act": "Call", "why": "owner aged 62, family-owned, no contact yet"}
    assert got["s1"] == "family-owned, phone known"  # Roman 15.12: every number says what it is and whether it is confirmed; 16.12: the word a tag, the source a hover
    assert got["kind"] == {"word": "unconfirmed", "src": "marked direct by the old check, may be wrong"} and got["kind2"] == {"word": "unconfirmed", "src": "source unknown"}


# --- I: the phone kind column and the contact job's write
def test_phone_kind_column_and_write(tmp_path: Path) -> None:
    from src.pipeline import contact_job as cj

    d = tmp_path / "pipeline.db"
    pipeline_db.ensure_schema(d)
    with pipeline_db.get_connection(d) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(company_records)")}
        assert "owner_phone_kind" in cols
        conn.execute("INSERT INTO company_records (id, domain, full_name, profile_id, source, ingested_at) VALUES ('k', 'k.de', 'K GMBH', 'mti_germany', 'WLW', '2026-12-01')")
        cj.write_contact(conn, "k.de", {"status": "done", "name": "Anna Muster", "role": "Owner", "phone": "+49 30 1", "phone_source": "imprint", "phone_kind": "switchboard",
                                        "phone_url": "https://k.de/impressum", "email": None})
        row = conn.execute("SELECT owner_phone, owner_phone_kind FROM company_records WHERE domain = 'k.de'").fetchone()
        conn.execute("INSERT INTO company_records (id, domain, full_name, profile_id, source, ingested_at, owner_phone) VALUES ('h', 'h.de', 'H GMBH', 'mti_germany', 'WLW', '2026-12-01', '+49 40 9')")
        cj.write_contact(conn, "h.de", {"status": "done", "name": "Anna Muster", "role": "Owner", "phone": "+49 40 1", "phone_source": "imprint", "phone_kind": "switchboard", "phone_url": "https://h.de/impressum", "email": None})
        hand = conn.execute("SELECT owner_phone, owner_phone_kind FROM company_records WHERE domain = 'h.de'").fetchone()
    assert tuple(row) == ("+49 30 1", "switchboard")
    assert tuple(hand) == ("+49 40 9", None)  # a number a person entered keeps no kind of the job's other number
