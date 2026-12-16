"""Phase 2 funnel (Roman 11.12.2026): the approved mock R2 wired into ALLEX on live data.

One screen, landing page: Longlist (review outcome), Enriched (call / mail / dig deeper / Out, the
suggestion rules of extract2.py), Actionable (a contact_log row moves the firm to CRM), CRM (status
buttons, next step). Storage: act_decision, manual_note (Notes), contact_log, next_step / next_step_at,
contact_research_at / _by, target_owner, ebitda_band. Phase 2 logins (Chris) work the same funnel.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.pipeline import db as pipeline_db
from src.pipeline import review as rv
from src.pipeline import taxonomy_v2 as t2
from src.pipeline.dashboard import (
    PHASE2_FIELDS,
    PHASE2_PATCH_KEYS,
    _WRITEBACK_FIELDS,
    _phase2_payload,
)
from tests.test_m42_taxo_v2 import _patch, _patch_as, _row, csv_file, db, server  # noqa: F401  (fixtures)

TPL = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "pipeline"
    / "templates"
    / "dashboard_v2.html"
)


def test_act_rules_need_enrich_and_stamp() -> None:
    u = {"act_decision": "Call"}
    assert t2.apply_act_rules(u, {"review_decision": "enrich"}, "chris") is None
    assert (
        u["act_decision"] == "call" and u["act_set_by"] == "chris" and u["act_set_at"]
    )
    assert t2.apply_act_rules(
        {"act_decision": "call"}, {"review_decision": "long list"}
    )  # not kept: refused
    assert t2.apply_act_rules({"act_decision": "phone"}, {"review_decision": "enrich"})
    assert t2.apply_act_rules({"act_note": 5}, {"review_decision": "enrich"})
    u = {"review_decision": "out"}
    t2.apply_act_rules(u, {"review_decision": "enrich", "act_decision": "mail"})
    assert u["act_decision"] is None  # leaving Enrich leaves the step
    same = {"act_decision": "mail", "act_note": ""}
    t2.apply_act_rules(
        same, {"review_decision": "enrich", "act_decision": "mail", "act_note": None}
    )
    assert same == {}  # unchanged values are no decision (undo, stale page): no stamp


def test_patch_act_round_trip_and_phase2_login(server: str, db: Path) -> None:
    assert {
        "act_decision",
        "act_note",
    } <= _WRITEBACK_FIELDS and t2.ACT_FIELDS <= PHASE2_PATCH_KEYS
    assert (
        _patch(server, "dealer.de", {"act_decision": "call"})[0] == 400
    )  # not Enrich yet
    st, body = _patch_as(
        server, "dealer.de", {"review_decision": "enrich"}, user="chris"
    )
    assert st == 200
    st, body = _patch_as(
        server,
        "dealer.de",
        {"act_decision": "deeper", "act_note": " Who owns X Holding? "},
        user="chris",
    )
    assert (
        st == 200
        and body["record"]["act_decision"] == "deeper"
        and body["record"]["act_note"] == "Who owns X Holding?"
    )
    assert body["record"]["act_set_by"] == "chris"
    st, body = _patch_as(server, "dealer.de", {"act_decision": "deeper"}, user="chris")
    assert st == 200 and body == {
        "ok": True,
        "record": None,
    }  # same step again: nothing written
    st, body = _patch_as(server, "dealer.de", {"act_decision": "mail"}, user="chris")
    assert rv.funnel_stage(_row(db, "dealer.de")) == (3, "Actionable")
    st, body = _patch_as(
        server,
        "dealer.de",
        {"review_decision": "out", "out_reason": "PE-owned"},
        user="chris",
    )
    row = _row(db, "dealer.de")
    assert (
        row["act_decision"] is None
        and row["review_decision"] == "out"
        and row["out_reason"] == "Group or PE-owned"  # an older reason is stored as its group
    )
    with pipeline_db.get_connection(db) as conn:
        fields = {
            r[0]
            for r in conn.execute(
                "SELECT field FROM activity_log WHERE domain='dealer.de'"
            )
        }
    assert (
        "act_decision" in fields and "act_set_by" not in fields
    )  # bookkeeping is not logged


def test_vmaster_export_act_columns(db: Path) -> None:
    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            "UPDATE company_records SET review_set='S', review_decision='enrich', act_decision='call',"
            " ma_count=25, revenue_tsd_eur=12345, gesellschafter_name='Anna Muster' WHERE domain='dealer.de'"
        )
        conn.execute(
            "UPDATE company_records SET review_set='S', review_decision='enrich', act_decision='deeper',"
            " act_note='Who owns X?' WHERE domain='www.service.de'"
        )
        conn.execute(
            "UPDATE company_records SET review_set='S', review_decision='out', prio_taxo='4 Out',"
            " out_reason='Lab' WHERE domain='other.de'"
        )
    rows = {r["Domain"]: r for r in rv.vmaster_rows("S", db_path=db)}
    d = rows["dealer.de"]
    assert (
        d["Funnel stage"],
        d["Channel"],
        d["Staff"],
        d["Revenue (M EUR)"],
        d["Owner"],
    ) == ("Actionable", "Call", 25, 12.3, "Anna Muster")
    s = rows["www.service.de"]
    assert (s["Funnel stage"], s["Channel"], s["Next step"]) == (
        "Reviewed",
        "",
        "Dig deeper: Who owns X?",
    )
    o = rows["other.de"]
    assert (o["Funnel stage"], o["Out reason"]) == (
        "Reviewed",
        "Wrong business (not medtech, pharma, lab)",
    )  # Out = Reviewed + Prio 4 Out; an older reason exports as its group


def test_register_sidecar_loader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rv.settings, "PIPELINE_DB_PATH", tmp_path / "pipeline.db")
    assert rv.load_review_register(["a.de"]) == {}  # no file yet
    (tmp_path / "review_register.json").write_text(
        json.dumps(
            {"a.de": {"owner_class": "interesting", "owners": []}, "b.de": "junk"}
        ),
        encoding="utf-8",
    )
    got = rv.load_review_register(["www.a.de", "b.de", "c.de"])
    assert got == {"www.a.de": {"owner_class": "interesting", "owners": []}}
    (tmp_path / "review_register.json").write_text("{broken", encoding="utf-8")
    assert rv.load_review_register(["a.de"]) == {}


def test_phase2_payload_carries_register_of_review_firms_only() -> None:
    data = {
        "records": [
            {
                "domain": "a.de",
                "review_set": "S",
                "act_decision": "call",
                "hubspot_id": "x",
            },
            {"domain": "z.de", "briefaktion": "BA1"},
        ],
        "review_register": {"a.de": {"owners": []}, "z.de": {"owners": []}},
    }
    out = _phase2_payload(data)
    assert out["review_register"] == {"a.de": {"owners": []}}
    assert out["records"] == [
        {"domain": "a.de", "review_set": "S", "act_decision": "call"}
    ]
    for f in (
        "act_decision",
        "act_note",
        "gesellschafter_age",
        "revenue_tsd_eur",
        "all_gesellschafter",
    ):
        assert f in PHASE2_FIELDS, f


def test_undo_of_unchanged_stale_step_is_not_refused() -> None:
    # a row that kept a step while not on Enrich (batch edit, merge): undo resends it unchanged
    u = {"act_decision": "call", "act_note": ""}
    assert t2.apply_act_rules(u, {"review_decision": "long list", "act_decision": "call"}) is None
    assert u == {}


def test_batch_outcome_clears_the_step(server: str, db: Path) -> None:
    import urllib.request

    with pipeline_db.get_connection(db) as conn:
        conn.execute("UPDATE company_records SET review_decision='enrich', act_decision='mail' WHERE domain='dealer.de'")
    req = urllib.request.Request(
        f"{server}/api/batch",
        data=json.dumps({"domains": ["dealer.de"], "updates": {"review_decision": "long list"}}).encode(),
        method="PATCH",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as r:
        assert r.status == 200
    row = _row(db, "dealer.de")
    assert row["review_decision"] == "long list" and row["act_decision"] is None and row["act_set_at"]


def test_cleared_outcome_clears_the_step() -> None:
    u = {"review_decision": None}
    t2.apply_act_rules(u, {"review_decision": "enrich", "act_decision": "call"})
    assert u["act_decision"] is None and u["act_set_at"]


def test_site_phone_from_full_website_text() -> None:
    from src.pipeline.dashboard import site_phone

    assert site_phone("Impressum ... Tel.: +49 (0) 91 23 / 94 05 0 Fax: 1") == "+49 (0) 91 23 / 94 05 0"
    assert site_phone("Telefon 030 / 971 40 30") == "030 / 971 40 30"
    assert site_phone("Phone: 04331 78710 mail") == "04331 78710"
    assert site_phone("Tel: 12") is None and site_phone("") is None and site_phone(None) is None
    assert "site_phone" in PHASE2_FIELDS  # Chris's page gets it too


# ---------------------------------------------------------------------------
# Funnel screen (11.12): markers, rules in node, storage, contact log, Phase 2 scope
# ---------------------------------------------------------------------------

import re  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

from src.pipeline.dashboard import PHASE2_CRM_FIELDS, PHASE2_FUNNEL_FIELDS, _build_html  # noqa: E402


def test_view_funnel_markers() -> None:
    tpl = TPL.read_text(encoding="utf-8")
    for marker in (
        "function renderP2List()",
        "var P2_PANELS = { longlist: p2PanelLonglist, enriched: p2PanelEnriched, actionable: p2PanelActionable, crm: p2PanelCrm };",
        "p2DecRow([['Long list', 'l'], ['Enrich', 'e']], d === 'Out' ? '' : d, '', 'c2')",  # one width per row (Roman 12.12); Out with the moves (16.12)
        "p2DecRow([['Call', 'c'], ['Mail', 'm']], d === 'Call' || d === 'Mail' ? d : '', d ? '' : s.act, 'c2')",
        "Call: [['Reached', 'r'], ['No answer', 'n'], ['Call back', 'b'], ['Not interested', 'i']], Mail: [['Mail sent', 's'], ['Replied', 'y'], ['Bounced', 'x']]",
        "var P2_CRM_RESULTS = [['Follow-up', ''], ['Reached', ''], ['Meeting arranged', ''], ['Meeting held', ''], ['NDA signed', '']",
        "id=\"pf-nextat\" placeholder=\"' + (crm ? 'Next step' : 'Next try')",
        "fetch('api/contact-log?actor='",
        "fetch('api/contact-log/' + u.log",  # undo of a logged result
        "p2SetFields(r, { contact_research_at: 'now' })",
        "p2SetFields(r, { manual_note: nf.value }, true)",
        "p2SetFields(r, { target_owner: r.target_owner === b.dataset.whoSet ? '' : b.dataset.whoSet }, true)",  # the Responsible row (Roman 12.12)
        "'<dt>EBITDA band</dt>",
        "'<dt>Address</dt>",
        "'<dt>Register</dt>",
        "'</span><span>Register: '",  # the register's events in History (16.12)
        "'name in the owner firm'",
        "o.out_reason = 'Group or PE-owned'",  # known group preselects the reason
        ".pf .green { font-weight: 700; }",  # 12.12: one accent, the fact reads as text
        "--ink-3: #6f6c75;",
    ):
        assert marker in tpl, marker
    # no key hints on code buttons: the code buttons carry the code only
    assert "x.code + '</button>'" in tpl and "x.code + p2K(" not in tpl


def _node_block() -> str:
    html = _build_html({"records": []}, serve_mode=False)
    a = html.index("// ===== PHASE 2 FUNNEL")
    notes = html[html.index("function p2NotesText(r)"):html.index("// owner first, managing director if the owner is no person")]
    mail = html[html.index("function p2General(mail)"):html.index("function p2Translit(x)")]
    return html[a:html.index("// the decision word in the list", a)] + notes + mail  # constants, rules, stages, Notes, mail kinds


def _run_node(cases_js: str) -> object:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    prelude = (
        "var DATA = { records: [], review_research: {}, review_register: {}, contact_log: {} };"
        "function escapeHtml(s) { return String(s == null ? '' : s); }"
        "var location = { search: '' }; var localStorage = { getItem: function() { return null; }, setItem: function() {} };"
        "function URLSearchParams() { return { get: function() { return null; } }; }"
    )
    src = prelude + _node_block() + cases_js
    out = subprocess.run([node], input=src, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _rec(**kw: object) -> dict:
    base = {"domain": "x.de", "full_name": "X GMBH", "review_decision": "enrich", "enriched_at": "2026-12-11"}
    base.update(kw)
    return base


SUGGEST_CASES = [
    # (record, ownership, owner_age, suggestion act, suggestion why)
    # Roman 12.12: reasons read in brackets after the act; a missing contact is the contact job's problem, never a suggestion
    (_rec(gesellschafter_name="ASKER GERMANY HOLDING GMBH", ma_count=205), "Group", None, "Out", "owned by Asker, listed buy-and-build"),
    (_rec(gesellschafter_name="MR FRANK MIERSCH", gesellschafter_age=62, ma_count=8), "Family", 62, "Call", "owner aged 62, family-owned, no contact yet"),
    (_rec(gesellschafter_name="U2 HOLDING GMBH", gesellschafter_age=61, gf_email="info@u2.de"), "Holding", None, "Dig deeper", "owner is a holding"),
    (_rec(gesellschafter_name="ERBENGEMEINSCHAFT AHNFELDT", gf_email="c.ahnfeldt@p.de"), "Family", None, "Mail", "family-owned, no phone"),
    (_rec(gesellschafter_name="ERBENGEMEINSCHAFT AHNFELDT", gf_email="info@p.de"), "Family", None, "Call", "family-owned, no contact yet"),  # info@ is no mail (Roman 16.12)
    (_rec(gesellschafter_name="Anna Müller", gesellschafter_age=64, gf_phone="030 1"), "Family", 64, "Call", "owner aged 64, family-owned, phone known"),
    (_rec(gesellschafter_name="Müller Besitz- und Verwaltungs GmbH", gf_phone="030 1"), "Holding", None, "Dig deeper", "owner is a holding"),
    (_rec(gesellschafter_name="Anna Muster", ma_count=3), "Family", None, "Out", "3 staff"),
    (_rec(gesellschafter_name="", ma_count=20), "", None, "Dig deeper", "no owner in the register"),
    (_rec(gesellschafter_name="Anna Muster", is_pe_backed=1, gf_phone="1"), "PE", None, "Out", "PE-owned"),
    (_rec(gesellschafter_name="Anna Muster", gesellschafter_age=126, site_phone="040 5"), "Family", None, "Call", "family-owned, phone known"),
]


def test_suggestion_and_ownership_rules_in_node() -> None:
    """extract2.py rules: Family only for a named person or heirs, owner age only for a person, known
    group = Out, no contact = find one, phone = Call; a research fit of 1 = Out."""
    recs = [c[0] for c in SUGGEST_CASES] + [_rec(domain="fit1.de", gesellschafter_name="Anna Muster", gf_phone="1")]
    got = _run_node(
        "DATA.review_research = { 'fit1.de': { fit: { fit: 1, red_flags: [] } } };"
        "var R = " + json.dumps(recs, ensure_ascii=False) + ";"
        "console.log(JSON.stringify(R.map(function(r) { var v = p2View(r); return [v.ownership, v.owner_age, v.suggestion.act, v.suggestion.why]; })));"
    )
    want = [[c[1], c[2], c[3], c[4]] for c in SUGGEST_CASES] + [["Family", None, "Out", "research fit 1 of 4"]]
    assert got == want


def _py_nice(name: str | None) -> str | None:  # extract2.py nice(), the mock's name rule
    legal = {"gmbh": "GmbH", "mbh": "mbH", "ag": "AG", "kg": "KG", "ug": "UG", "se": "SE", "ezh": "EZH", "mr": "", "mrs": "", "co.": "Co."}
    if not name or name != name.upper():
        return name
    words = [legal.get(w.lower(), w if (len(w) <= 3 and not re.search(r"[AEIOUY]", w)) else (w.capitalize() if w.isalpha() else w.title())) for w in name.split()]
    return " ".join(w for w in words if w)


def test_register_names_as_the_mock_in_node() -> None:
    names = ["MR FRANK MIERSCH", "U2 HOLDING GMBH", "KRANKENHAUS-SERVICE-ZENTRUM FUER MEDIZINTECHNIK MIERSCH GMBH",
             "ERBENGEMEINSCHAFT AHNFELDT", "MÜLLER & SÖHNE GMBH & CO. KG", "DR. HANS-PETER WEIß", "Already Nice GmbH", "MRS ANNA B. SCHULZ"]
    got = _run_node("console.log(JSON.stringify(" + json.dumps(names, ensure_ascii=False) + ".map(p2Nice)));")
    assert got == [_py_nice(n) for n in names]


def test_stage_membership_in_node() -> None:
    recs = [
        {"domain": "a.de", "review_decision": None},
        {"domain": "b.de", "review_decision": "enrich", "gesellschafter_name": "X"},
        {"domain": "c.de", "review_decision": "enrich"},  # waiting for register data
        {"domain": "d.de", "review_decision": "enrich", "gesellschafter_name": "X", "act_decision": "mail"},
        {"domain": "e.de", "review_decision": "enrich", "gesellschafter_name": "X", "act_decision": "call", "outreach_status": "contact"},  # reached: CRM
        {"domain": "h.de", "review_decision": "enrich", "gesellschafter_name": "X", "act_decision": "call", "outreach_status": "noanswer"},  # tried, nobody reached: Actionable (16.12)
        {"domain": "f.de", "review_decision": "out", "briefaktion": "BA3"},  # a batch tag alone: not approached, Longlist (Roman 11.12)
        {"domain": "g.de", "review_decision": "enrich", "gesellschafter_name": "X", "act_decision": "deeper"},
    ]
    got = _run_node(
        "DATA.contact_log = { 'e.de': [{ id: 1, result: 'Reached' }], 'h.de': [{ id: 2, result: 'No answer' }] };"
        "var R = " + json.dumps(recs) + ";"
        "console.log(JSON.stringify(R.map(function(r) { return ['longlist', 'enriched', 'actionable', 'crm'].filter(function(s) { return p2InStage(s, r); }).concat(p2Waiting(r) ? ['waiting'] : []); })));"
    )
    assert got == [["longlist"], ["enriched"], ["enriched", "waiting"], ["actionable"], ["crm"], ["actionable"], ["longlist"], ["enriched"]]


def _review_firm(db: Path, domain: str = "dealer.de") -> None:
    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            "UPDATE company_records SET review_set='vMaster', review_decision='enrich', act_decision='call',"
            " gesellschafter_name='Anna Muster' WHERE domain=?",
            (domain,),
        )


def test_patch_funnel_fields_round_trip(server: str, db: Path) -> None:
    _review_firm(db)
    st, body = _patch_as(server, "dealer.de", {
        "manual_note": " Owner wants to sell in 2027 ", "next_step": "Chris calls back", "next_step_at": "2027-01-15",
        "target_owner": "Chris", "ebitda_band": "1 to 3 M€", "contact_research_at": "now", "outreach_status": "callback",
    }, user="chris")
    rec = body["record"]
    assert st == 200 and rec["manual_note"] == "Owner wants to sell in 2027" and rec["next_step_at"] == "2027-01-15"
    assert rec["target_owner"] == "chris" and rec["ebitda_band"] == "1 to 3 M€" and rec["outreach_status"] == "callback"
    assert rec["contact_research_by"] == "chris" and rec["contact_research_at"].startswith("20")
    st, body = _patch_as(server, "dealer.de", {"contact_research_at": None, "ebitda_band": "Not set", "next_step_at": ""}, user="chris")
    assert (body["record"]["contact_research_at"], body["record"]["contact_research_by"], body["record"]["ebitda_band"], body["record"]["next_step_at"]) == (None, None, None, None)
    for bad in ({"outreach_status": "maybe"}, {"next_step_at": "15.01.2027"}, {"target_owner": "flo"}, {"ebitda_band": "huge"}, {"manual_note": 5}):
        assert _patch(server, "dealer.de", bad)[0] == 400, bad
    with pipeline_db.get_connection(db) as conn:
        fields = {r[0] for r in conn.execute("SELECT field FROM activity_log WHERE domain='dealer.de'")}
    assert "manual_note" in fields and "contact_research_by" not in fields  # bookkeeping is not logged


def _post(base: str, path: str, body: dict, user: str | None = None, method: str = "POST") -> tuple[int, dict]:
    hdr = {"Content-Type": "application/json"}
    if user:
        hdr["X-Remote-User"] = user
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method=method, headers=hdr)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def test_contact_log_moves_the_firm_to_crm_and_undo(server: str, db: Path) -> None:
    from src.pipeline.dashboard import _load_data

    _review_firm(db)
    st, body = _post(server, "/api/contact-log", {"domain": "dealer.de", "channel": "Call", "result": "Reached",
                                                  "note": "Spoke to Anna, meeting in January", "by": "Chris"}, user="chris")
    assert st == 200 and body["entry"]["by"] == "Chris" and body["entry"]["result"] == "Reached"
    assert body["record"]["outreach_status"] == "contact" and _row(db, "dealer.de")["outreach_status"] == "contact"
    data = _load_data(db)
    assert [e["note"] for e in data["contact_log"]["dealer.de"]] == ["Spoke to Anna, meeting in January"]
    # CRM status buttons: a follow-up stamps its date; Note keeps the status
    st, body = _post(server, "/api/contact-log", {"domain": "dealer.de", "channel": None, "result": "Follow-up 1 sent"})
    assert body["record"]["outreach_status"] == "followup1" and body["record"]["followup1_at"]
    st, body = _post(server, "/api/contact-log", {"domain": "dealer.de", "channel": "Note", "result": "Note", "note": "x"})
    assert st == 200 and body["record"]["outreach_status"] == "followup1"
    # undo: only the newest row; a Note set no status, so its undo restores none (review 11.12)
    first = data["contact_log"]["dealer.de"][0]["id"]
    assert _post(server, f"/api/contact-log/{first}", {"restore": {}}, method="DELETE")[0] == 409
    newest = body["entry"]["id"]
    st, _ = _post(server, f"/api/contact-log/{newest}", {"restore": {"outreach_status": "contact", "followup1_at": None}}, method="DELETE")
    assert st == 200 and _row(db, "dealer.de")["outreach_status"] == "followup1"
    # the Follow-up 1 row is newest now and its status still stands: restored
    fu = _load_data(db)["contact_log"]["dealer.de"][-1]["id"]
    st, body = _post(server, f"/api/contact-log/{fu}", {"restore": {"outreach_status": "contact", "followup1_at": None}}, method="DELETE")
    assert st == 200 and body["record"]["outreach_status"] == "contact"
    row = _row(db, "dealer.de")
    assert (row["outreach_status"], row["followup1_at"]) == ("contact", None)
    assert len(_load_data(db)["contact_log"]["dealer.de"]) == 1
    for bad in ({"domain": "dealer.de", "channel": "Fax", "result": "Reached"}, {"domain": "dealer.de", "channel": "Call", "result": "Great"},
                {"domain": "", "result": "Reached"}):
        assert _post(server, "/api/contact-log", bad)[0] == 400, bad
    assert _post(server, "/api/contact-log", {"domain": "nope.de", "channel": "Call", "result": "Reached"})[0] == 404


def test_phase2_login_works_the_funnel_not_phase1(server: str, db: Path) -> None:
    assert PHASE2_FUNNEL_FIELDS <= PHASE2_PATCH_KEYS and PHASE2_FUNNEL_FIELDS <= _WRITEBACK_FIELDS
    assert {"manual_note", "next_step", "next_step_at", "contact_research_at", "contact_research_by", "target_owner",
            "ebitda_band", "outreach_comment", "street", "plz_ort"} <= PHASE2_FIELDS
    letter = PHASE2_CRM_FIELDS - PHASE2_FUNNEL_FIELDS  # owner_name, anrede, outreach_sent_at, followup_comment
    assert letter and not (letter & PHASE2_PATCH_KEYS)
    with pytest.raises(urllib.error.HTTPError) as e:
        _patch_as(server, "dealer.de", {"owner_name": "Anna Muster"}, user="chris")  # the letter addressee
    assert e.value.code == 403
    # a firm outside every review set: no log for a Phase 2 login
    assert _post(server, "/api/contact-log", {"domain": "noset.de", "channel": "Call", "result": "Reached"}, user="chris")[0] == 403
    assert _post(server, "/api/contact-log", {"domain": "noset.de", "channel": "Call", "result": "Reached"}, user="roman")[0] == 200


def test_contact_log_and_register_events_in_phase2_payload(db: Path) -> None:
    from src.pipeline.dashboard import _load_data

    _review_firm(db)
    with pipeline_db.get_connection(db) as conn:
        pipeline_db.add_contact_log(conn, "dealer.de", "Roman", "Mail", "Mail sent", None)
        pipeline_db.add_contact_log(conn, "noset.de", "Roman", "Mail", "Mail sent", None)
        assert pipeline_db.register_events_by_domain(conn) == {}  # table not built yet: empty state
        conn.execute("CREATE TABLE register_events (domain TEXT, date TEXT, text TEXT)")
        conn.execute("INSERT INTO register_events VALUES ('dealer.de', '2024-03-01', 'New managing director')")
    out = _phase2_payload(_load_data(db))
    assert set(out["contact_log"]) == {"dealer.de"}
    assert out["register_events"] == {"dealer.de": [{"domain": "dealer.de", "date": "2024-03-01", "text": "New managing director"}]}


def test_schema_adds_funnel_storage(db: Path) -> None:
    with pipeline_db.get_connection(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(company_records)")}
        log_cols = [r[1] for r in conn.execute("PRAGMA table_info(contact_log)")]
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    assert {"next_step", "next_step_at", "contact_research_at", "contact_research_by", "target_owner", "ebitda_band", "manual_note", "act_decision"} <= cols
    assert log_cols == ["id", "domain", "at", "by", "channel", "result", "note", "idem_key"]  # idem_key: one row per click (review 11.12)
    assert mode.lower() == "delete"


def test_register_addresses_for_display_in_node() -> None:
    """Roman 11.12: title case and umlauts for register addresses (display only)."""
    cases = {
        "MARIENHUETTE 15": "Marienhütte 15",
        "Suedring 84": "Südring 84",
        "Ernst-Thaelmann-Str. 3": "Ernst-Thälmann-Str. 3",
        "KOENIGS WUSTERHAUSEN": "Königs Wusterhausen",
        "Neue Str. 5": "Neue Str. 5",
        "Feuerweg 2": "Feuerweg 2",
        "SIEGEN": "Siegen",
        "GERSTEINSTR. 7 A": "Gersteinstr. 7 a",
        "Michaelstr. 1": "Michaelstr. 1",
        "St. Michael": "St. Michael",
        "Raphael-Weg 4": "Raphael-Weg 4",
        "Uelzener Str. 9": "Üelzener Str. 9".replace("Üelzener", "Ülzener"),
        "": "",
    }
    got = _run_node("console.log(JSON.stringify(" + json.dumps(list(cases), ensure_ascii=False) + ".map(p2Addr)));")
    assert got == list(cases.values())


def test_enriched_facts_editable_and_marked_by_hand(server: str, db: Path) -> None:
    _review_firm(db)
    st, body = _patch_as(server, "dealer.de", {"ma_count": "42", "revenue_tsd_eur": "12300", "revenue_year": 2024,
                                               "gesellschafter_share_pct": "75,5", "gesellschafter_age": 63,
                                               "gf_name": " Anna Muster ", "gf_phone": "030 1", "street": "Suedring 84"}, user="chris")
    rec = body["record"]
    assert st == 200 and (rec["ma_count"], rec["revenue_tsd_eur"], rec["revenue_year"], rec["gesellschafter_share_pct"], rec["gesellschafter_age"]) == (42, 12300.0, 2024, 75.5, 63)
    assert rec["gf_name"] == "Anna Muster" and rec["street"] == "Suedring 84"  # stored as typed, display does the umlauts
    edits = json.loads(rec["field_edits"])
    assert edits["ma_count"]["by"] == "chris" and edits["street"]["at"] and "gesellschafter_name" not in edits
    for bad in ({"gesellschafter_age": 12}, {"gesellschafter_age": 101}, {"gesellschafter_share_pct": 120}, {"ma_count": "many"}, {"revenue_year": 1800}):
        assert _patch(server, "dealer.de", bad)[0] == 400, bad
    st, body = _patch(server, "dealer.de", {"ma_count": ""})
    assert st == 200 and body["record"]["ma_count"] is None


def test_longlist_head_fixed_without_phase1_line() -> None:
    tpl = TPL.read_text(encoding="utf-8")
    # v4 (16.12): one head on every stage; Phase 1 as the approach words of the head line, no Phase I line
    assert "return p2PanelHead(r, v, id) + p2PanelBody(r, v, id) +" in tpl[tpl.index("function p2PanelLonglist") : tpl.index("function p2PanelEnriched")]
    assert "'Phase I ' + p2Esc(r.klass)" not in tpl and "'Approached in Phase 1'" in tpl
