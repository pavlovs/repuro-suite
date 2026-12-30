"""Deal firms for a Phase 2 login (Roman 29.12.2026): the firm stays visible as approached, with public facts and
its classification; stage, status, notes, next step and figures stay with Roman, and only he can change the firm."""

from __future__ import annotations

import io
import json
from pathlib import Path

import openpyxl
import pytest
from tests.test_phase2_scope import _insert, _req, db, server  # noqa: F401  (fixtures)

from src.pipeline import dashboard as dash
from src.pipeline import db as pipeline_db
from src.pipeline import records

HIDDEN = {  # what the Phase 2 view shows of other firms and never of a deal firm
    "appr_recontact",  # free text from the approach list
    "master_stage",
    "master_stage_no",
    "outreach_status",
    "outreach_comment",
    "followup_comment",
    "review_comment",
    "manual_note",
    "red_flags",
    "next_step",
    "next_step_at",
    "act_decision",
    "act_note",
    "act_set_at",
    "act_set_by",
    "ma_count",
    "taxo_staff",
    "revenue_tsd_eur",
    "revenue_fy",
    "revenue_year",
    "ebitda_band",
}
MARK = "GEHEIM"
TEXTS = {
    f: f"{MARK} {f}"
    for f in (
        "outreach_comment",
        "followup_comment",
        "review_comment",
        "manual_note",
        "red_flags",
        "next_step",
        "act_note",
        "ebitda_band",
    )
}
FACTS = {
    **TEXTS,
    "master_stage": "LOI",
    "master_stage_no": 12,
    "outreach_status": "loi",
    "next_step_at": "2026-12-31",
    "act_decision": "call",
    "ma_count": 7731,
    "taxo_staff": 7732,
    "revenue_tsd_eur": 77330,
    "revenue_year": 2025,
}


@pytest.fixture()
def deals(db: Path) -> Path:  # noqa: F811
    _insert(
        db,
        "deal.de",
        full_name="Muster Medical GmbH (TIGER)",
        review_set="vMaster",
        klass_segment="DEV",
        review_decision="long list",
        briefaktion="BA3",
        outreach_sent_at="2025-06-10",
        city="Bremen",
        **FACTS,
    )
    # no deal stage, but Roman's records count it among the deals
    _insert(
        db,
        "entry.de",
        full_name="Eintrag GmbH (Luchs)",
        review_set="vMaster",
        manual_note=f"{MARK} entry",
    )
    with pipeline_db.get_connection(db) as conn:
        pipeline_db.add_contact_log(
            conn, "deal.de", "Roman", "Call", "NDA signed", f"{MARK} log"
        )
        pipeline_db.add_contact_log(
            conn, "deal.de", "Roman", "Meeting", "Meeting held", f"{MARK} meeting"
        )
        pipeline_db.add_contact_log(
            conn, "www.phase2.de", "Chris", "Call", "Reached", "ruft zurück"
        )
    conn = records.connect(str(db))
    for kind, text in (("also called", "Luchs"), ("belongs to", "Deals"), ("status", f"{MARK} status")):
        records.add_entry(conn, "entry.de", kind, text, "01.12.2026", "chat", "Roman")
    conn.close()
    return db


def _data(server: str, user: str) -> dict:  # noqa: F811
    st, body = _req(server, "/api/data", user=user)
    assert st == 200
    return json.loads(body)


def test_every_field_of_the_phase2_view_is_either_public_or_hidden() -> None:
    """A new field in PHASE2_FIELDS fails here until someone decides whether Chris may see it on a deal firm."""
    assert dash.PHASE2_FIELDS - dash.DEAL_PUBLIC_FIELDS == HIDDEN
    assert not dash.DEAL_PUBLIC_FIELDS - dash.PHASE2_FIELDS


def test_chris_gets_the_firm_without_the_deal(server: str, deals: Path) -> None:  # noqa: F811
    data = _data(server, "chris")
    recs = {r["domain"]: r for r in data["records"]}
    deal, entry = recs["deal.de"], recs["entry.de"]
    assert {f for f in HIDDEN if deal.get(f) is not None} == set()
    assert (
        deal["full_name"] == "Muster Medical GmbH"
        and entry["full_name"] == "Eintrag GmbH"
    )
    assert (deal["city"], deal["klass_segment"], deal["outreach_sent_at"]) == (
        "Bremen",
        "DEV",
        "2025-06-10",
    )
    (row,) = data["contact_log"]["deal.de"]
    assert (row["by"], row["result"], row["note"]) == ("Roman", "Contacted", None)
    assert "Contacted" not in pipeline_db.CONTACT_RESULT_STATUS  # it says nothing about the outcome
    st, page = _req(server, "/", user="chris")
    assert st == 200 and "Muster Medical GmbH" in page.decode()
    for text in (json.dumps(data, ensure_ascii=False), page.decode()):
        for secret in (MARK, "TIGER", "Luchs", "77330", "7731", "7732"):
            assert secret not in text
    assert "NDA signed" not in json.dumps(data) and "Meeting held" not in json.dumps(data) and not {
        "entries",
        "deals",
        "deal_firms",
    } & set(data)


def test_the_last_edited_firm_is_not_named_when_it_is_a_deal(deals: Path) -> None:  # noqa: F811
    data = dash._load_data(deals)
    firms = dash._deals(deals)
    for last, want in (("deal.de", ""), ("www.phase2.de", "www.phase2.de")):
        assert dash._phase2_payload({**data, "last_edited_domain": last}, firms)["last_edited_domain"] == want


def test_an_offer_takes_the_firm_out_of_chris_reach_and_a_note_does_not(server: str, db: Path) -> None:  # noqa: F811
    def chris_writes() -> int:
        body = {"domain": "www.phase2.de", "channel": "Call", "result": "Reached"}
        return _req(server, "/api/contact-log", user="chris", method="POST", body=body)[0]

    before = _data(server, "chris")
    conn = records.connect(str(db))
    records.add_entry(conn, "www.phase2.de", "note", f"{MARK} note", "01.12.2026", "chat", "Roman")
    conn.close()
    assert _data(server, "chris")["records"] == before["records"] and chris_writes() == 200
    offer = {"domain": "www.phase2.de", "channel": None, "result": "Offer sent", "note": f"{MARK} 4 M"}
    assert _req(server, "/api/contact-log", user="roman", method="POST", body=offer)[0] == 200
    lost = {**offer, "result": "Lost", "note": f"{MARK} no"}
    for step in (None, lost):  # it stays hidden after the deal has ended
        if step:
            assert _req(server, "/api/contact-log", user="roman", method="POST", body=step)[0] == 200
        data = _data(server, "chris")
        rec = next(r for r in data["records"] if r["domain"] == "www.phase2.de")
        assert not rec.get("outreach_status") and MARK not in json.dumps(data)
        assert "Offer sent" not in json.dumps(data["contact_log"]) and chris_writes() == 403


def test_other_firms_and_roman_see_what_they_saw(server: str, deals: Path) -> None:  # noqa: F811
    full = dash._load_data(deals)
    sent = json.loads(dash._payload_json(dash._phase2_payload(full, {})))  # as before the block
    plain = {r["domain"]: r for r in sent["records"]}
    chris = _data(server, "chris")
    other = next(r for r in chris["records"] if r["domain"] == "www.phase2.de")
    assert other == plain["www.phase2.de"]
    assert chris["contact_log"]["www.phase2.de"][0]["note"] == "ruft zurück"
    roman = _data(server, "roman")
    deal = next(r for r in roman["records"] if r["domain"] == "deal.de")
    assert {f: deal[f] for f in FACTS} == FACTS and deal[
        "full_name"
    ] == "Muster Medical GmbH (TIGER)"
    assert roman["contact_log"]["deal.de"][0]["note"] == f"{MARK} log"
    assert f"{MARK} status" not in json.dumps(
        roman
    )  # the entries reach no page, whatever the login


@pytest.mark.parametrize("domain", ["deal.de", "entry.de"])
def test_chris_cannot_change_a_deal_firm(server: str, deals: Path, domain: str) -> None:  # noqa: F811
    with pipeline_db.get_connection(deals) as conn:
        log_id = pipeline_db.add_contact_log(
            conn, domain, "Roman", "Call", "Reached", None
        )

    def state() -> list:
        with pipeline_db.get_connection(deals) as conn:
            return [
                [tuple(r) for r in conn.execute(f"SELECT * FROM {t}")]
                for t in ("company_records", "contact_log", "entries")
            ]

    before = state()
    for method, path, body in (
        ("PATCH", f"/api/company/{domain}", {"manual_note": "neu"}),
        ("PATCH", f"/api/company/{domain}", {"klass_role": "OEM"}),
        (
            "POST",
            "/api/contact-log",
            {"domain": domain, "channel": "Call", "result": "Reached"},
        ),
        ("DELETE", f"/api/contact-log/{log_id}", {}),
        (
            "POST",
            "/api/owner-lookup",
            {"domain": domain, "name": "Muster Holding GmbH"},
        ),
    ):
        st, answer = _req(server, path, user="chris", method=method, body=body)
        assert st == 403 and MARK not in answer.decode(), (method, path, answer)
    assert state() == before
    st, _ = _req(
        server,
        f"/api/company/{domain}",
        user="roman",
        method="PATCH",
        body={"manual_note": "neu"},
    )
    assert st == 200


def test_export_for_chris_and_for_roman(server: str, deals: Path) -> None:  # noqa: F811
    def cells(user: str) -> dict:
        st, body = _req(server, "/api/export-vmaster?set=vMaster&all=1", user=user)
        assert st == 200
        ws = openpyxl.load_workbook(io.BytesIO(body)).active
        head = [c.value for c in ws[2]][1:]
        return {
            r[1]: dict(zip(head, r[1:]))
            for r in ws.iter_rows(min_row=3, values_only=True)
        }

    chris, roman = cells("chris"), cells("roman")
    assert set(chris) == set(roman) and chris["www.phase2.de"] == roman["www.phase2.de"]
    deal = chris["deal.de"]
    assert (
        deal["Name"] == "Muster Medical GmbH"
        and deal["Segment"] == "DEV"
        and deal["Funnel stage"] == "Letter Sent"
    )
    assert [
        deal[c] for c in ("Comment", "Staff", "Revenue (M EUR)", "Next step", "Channel")
    ] == [None] * 5
    assert (
        roman["deal.de"]["Funnel stage"] == "LOI"
        and roman["deal.de"]["Comment"] == f"{MARK} review_comment"
    )


def test_no_answer_when_the_deal_check_fails(
    server: str, deals: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: F811
    def broken(conn):
        raise pipeline_db.sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(dash, "deal_firms", broken)
    st, body = _req(server, "/api/data", user="chris")
    assert st == 500 and MARK not in body.decode()
    st, _ = _req(
        server,
        "/api/company/www.phase2.de",
        user="chris",
        method="PATCH",
        body={"klass_role": "OEM"},
    )
    assert st == 403
    assert _req(server, "/api/data", user="roman")[0] == 200
