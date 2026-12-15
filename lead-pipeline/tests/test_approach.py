"""Approach master (Roman 15.12.2026): one check over all proof sources, no batch tag as proof,
matches beyond the domain, and ALLEX refuses Enrich / Call / Mail for approached firms."""

from __future__ import annotations

import csv
import sqlite3

import pytest

from src.pipeline import approach as A
from src.pipeline.approach import Evidence, Firm


def _master(tmp_path, firms):
    p = tmp_path / "approach_master.csv"
    with open(p, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=A.MASTER_COLUMNS)
        w.writeheader()
        for f in firms:
            w.writerow(A.firm_to_row(f))
    A._CACHE.clear()
    return A.load_master(p)


def _firm(domain, name, ev, **kw):
    f = Firm(
        domain=domain,
        domains={domain},
        name=name,
        names={A.name_key(name)},
        evidence=list(ev),
    )
    for k, v in kw.items():
        setattr(f, k, v)
    return f


LETTER = Evidence(
    "2025-06-17", "letter", "letter, sheet status Sent 17/06", "longlist v3:Sent_BA1-7"
)
TAG_BA9 = Evidence(
    "",
    "tag",
    "longlist Output ALLEX status 'Uploaded (BA9)'",
    "longlist v3:Output",
    proof=False,
)


# --- normalizers ------------------------------------------------------------------------------


def test_reg_domain_strips_scheme_www_and_shop_subdomain():
    assert A.reg_domain("https://www.Shop.Wefi-Medical.de/kontakt") == "wefi-medical.de"
    assert A.reg_domain("info@endomed.de") == "endomed.de"
    assert A.reg_domain("example.co.uk") == "example.co.uk"
    assert A.reg_domain("") == "" and A.reg_domain("no domain") == ""


def test_name_key_drops_legal_form_and_umlauts():
    assert A.name_key("Mefina Medical GmbH & Co. KG") == "mefina medical"
    assert A.name_key("die Dr. Wilfried Müller GmbH") == "die dr wilfried mueller"
    assert not A.name_is_distinctive(A.name_key("Medizintechnik Service GmbH"))
    assert A.name_is_distinctive("zimeda")


def test_register_and_address_keys_need_region_and_number():
    assert A.hrb_key("HRB 16322", "48351 Nordwalde") == "HRB16322|48"
    assert (
        A.hrb_key("HRB 16322", "") == ""
    )  # without a region the number could be any court's
    assert (
        A.addr_key("Ziegelhüttenweg 45", "60598 Frankfurt")
        == "60598|ziegelhuettenweg45"
    )
    assert A.addr_key("#REF!", "60598") == ""


def test_tracker_date_swap_and_formats():
    assert A.norm_date("23/06/25") == "2025-06-23"
    assert A.norm_date("24.09.2026") == "2026-09-24"


# --- verdicts ---------------------------------------------------------------------------------


def test_tag_without_proof_is_check_never_approached(tmp_path):
    """MESA (15.12): 'Uploaded (BA9)' and a BA11 tag, no letter, mail or status = check, no block."""
    reg = _master(tmp_path, [_firm("mesamed.de", "MESA Medizintechnik", [TAG_BA9])])
    a = A.assess(
        {
            "domain": "mesamed.de",
            "full_name": "Mesa Medizintechnik GmbH",
            "briefaktion": "BA11",
        },
        reg,
    )
    assert a.state == "check" and not a.proof and not A.blocks(a)
    assert any("no proof" in t for t in a.links)


def test_live_fields_alone_prove_an_approach():
    """endomed / mefina / wefi (15.12): status, master stage and Lost are positive records even
    without a sent date or the already-approached flag."""
    for rec in (
        {
            "domain": "endomed.de",
            "outreach_status": "meeting",
            "master_stage": "Initial meeting done",
        },
        {
            "domain": "mefina-medical.de",
            "outreach_status": "declined",
            "master_stage": "Lost",
        },
        {"domain": "shop.wefi-medical.de", "master_stage": "Lost"},
    ):
        a = A.assess(rec, None)
        assert a.state == "approached" and A.blocks(a), rec


def test_master_hold_stage_is_not_proof():
    a = A.assess({"domain": "x-firm.de", "master_stage": "Hold"}, None)
    assert a.state == "check" and not A.blocks(a)


def test_new_domain_of_a_letter_firm_matches_by_name(tmp_path):
    """zimeda.de (Discovery 08.12) is the zimeda.eu of the letter of 17.06.2025."""
    reg = _master(tmp_path, [_firm("zimeda.eu", "Zimeda", [LETTER])])
    a = A.assess({"domain": "zimeda.de", "full_name": "Zimeda GmbH & Co. KG"}, reg)
    assert a.state == "approached" and A.blocks(a)
    assert "as zimeda.eu, name match" in a.proof[0]


def test_register_number_match_is_direct(tmp_path):
    f = _firm("schupp-gmbh.de", "Schupp", [LETTER], hrbs={"HRB16322|48"})
    reg = _master(tmp_path, [f])
    a = A.assess(
        {
            "domain": "schupp.shop",
            "full_name": "Other Shop Name",
            "hrb_number": "HRB 16322",
            "plz_ort": "48351 Nordwalde",
        },
        reg,
    )
    assert a.state == "approached"


def test_sister_at_same_address_is_related_and_blocks(tmp_path):
    """smtonline.de shares Ziegelhüttenweg 45 with mts-ffm.de (meeting 2025)."""
    meet = Evidence(
        "", "status", "CRM status Initial meeting done", "tracker v6:Serienbriefe"
    )
    reg = _master(
        tmp_path,
        [_firm("mts-ffm.de", "mts", [meet], addrs={"60598|ziegelhuettenweg45"})],
    )
    a = A.assess(
        {
            "domain": "smtonline.de",
            "full_name": "SMT Service-Medizin-Technik GmbH",
            "street": "ZIEGELHUETTENWEG 45",
            "plz_ort": "60598 FRANKFURT",
        },
        reg,
    )
    assert a.state == "related" and A.blocks(a)
    assert "mts-ffm.de" in a.links[0] and "address" in a.links[0]


def test_owning_company_approached_is_related(tmp_path):
    lost = Evidence("", "status", "CRM status Lost", "tracker v6:Serienbriefe")
    reg = _master(tmp_path, [_firm("comservice.de", "ComService", [lost])])
    rec = {
        "domain": "nordprax.de",
        "full_name": "Nordprax GmbH",
        "all_gesellschafter": '[{"name": "ComService GmbH", "type": "legal_person"}]',
    }
    assert A.assess(rec, reg).state == "related"


def test_same_owner_person_is_check_only(tmp_path):
    reg = _master(
        tmp_path, [_firm("a-firm.de", "A Firm", [LETTER], persons={"anna beispiel"})]
    )
    a = A.assess(
        {
            "domain": "b-firm.de",
            "full_name": "B Firm",
            "gesellschafter_name": "Anna Beispiel",
        },
        reg,
    )
    assert a.state == "check" and not A.blocks(a)


def test_recontact_mark_lifts_the_block(tmp_path):
    reg = _master(
        tmp_path,
        [
            _firm(
                "arndt-medizintechnik.de",
                "Arndt",
                [LETTER],
                recontact="call again (Roman 14.12.2026)",
            )
        ],
    )
    a = A.assess(
        {"domain": "arndt-medizintechnik.de", "full_name": "Arndt Medizintechnik GmbH"},
        reg,
    )
    assert a.state == "approached" and not A.blocks(a)


def test_safe_text_drops_deal_wording(tmp_path):
    deal = Evidence("", "deal", "dealroom deal CARE stage loi_signed", "dealroom")
    reg = _master(tmp_path, [_firm("baaske-medical.de", "Baaske Medical", [deal])])
    a = A.assess({"domain": "baaske-medical.de"}, reg)
    safe = a.short(safe=True)
    assert a.state == "approached"
    assert "loi" not in safe.lower() and "CARE" not in safe and "dealroom" not in safe


def test_master_round_trip_keeps_evidence(tmp_path):
    f = _firm("endomed.de", "ENDOMED", [LETTER, TAG_BA9], recontact="x")
    reg = _master(tmp_path, [f])
    g = reg.firms[0]
    assert g.evidence == [TAG_BA9, LETTER] or set(g.evidence) == {TAG_BA9, LETTER}
    assert g.recontact == "x" and g.state == "approached"


# --- ALLEX guard ------------------------------------------------------------------------------


@pytest.fixture
def guard_db(tmp_path, monkeypatch):
    reg_firms = [
        _firm("zimeda.eu", "Zimeda", [LETTER]),
        _firm(
            "arndt-medizintechnik.de",
            "Arndt",
            [LETTER],
            recontact="call again (Roman 14.12.2026)",
        ),
        _firm("mesamed.de", "MESA", [TAG_BA9]),
    ]
    p = tmp_path / "approach_master.csv"
    with open(p, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=A.MASTER_COLUMNS)
        w.writeheader()
        for f in reg_firms:
            w.writerow(A.firm_to_row(f))
    A._CACHE.clear()
    monkeypatch.setenv("APPROACH_MASTER_PATH", str(p))
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE company_records (domain TEXT, full_name TEXT, review_decision TEXT, act_decision TEXT,"
        " contact_research_at TEXT, outreach_status TEXT, outreach_sent_at TEXT, briefaktion TEXT)"
    )
    conn.execute(
        "CREATE TABLE contact_log (domain TEXT, at TEXT, channel TEXT, result TEXT)"
    )
    for d, n in (
        ("zimeda.de", "Zimeda GmbH & Co. KG"),
        ("arndt-medizintechnik.de", "Arndt Medizintechnik GmbH"),
        ("mesamed.de", "Mesa Medizintechnik GmbH"),
        ("newfirm.de", "Neue Firma GmbH"),
    ):
        conn.execute(
            "INSERT INTO company_records (domain, full_name) VALUES (?, ?)", (d, n)
        )
    yield conn
    A._CACHE.clear()


def test_guard_refuses_enrich_call_mail_for_approached(guard_db):
    from src.pipeline.dashboard import _approach_block

    for upd in (
        {"review_decision": "enrich"},
        {"act_decision": "call"},
        {"act_decision": "mail"},
        {"contact_research_at": "2026-12-15"},
    ):
        msg = _approach_block(guard_db, "zimeda.de", upd)
        assert msg and "already approached" in msg and "zimeda.eu" in msg, upd


def test_guard_lets_through_recontact_tags_new_firms_and_out(guard_db):
    from src.pipeline.dashboard import _approach_block

    assert (
        _approach_block(
            guard_db, "arndt-medizintechnik.de", {"review_decision": "enrich"}
        )
        is None
    )
    assert (
        _approach_block(guard_db, "mesamed.de", {"review_decision": "enrich"}) is None
    )
    assert _approach_block(guard_db, "newfirm.de", {"act_decision": "call"}) is None
    assert _approach_block(guard_db, "zimeda.de", {"review_decision": "out"}) is None
    assert (
        _approach_block(guard_db, "zimeda.de", {"review_decision": "long list"}) is None
    )


def test_guard_ignores_the_same_decision_saved_again(guard_db):
    from src.pipeline.dashboard import _approach_block

    guard_db.execute(
        "UPDATE company_records SET review_decision = 'enrich' WHERE domain = 'zimeda.de'"
    )
    assert _approach_block(guard_db, "zimeda.de", {"review_decision": "enrich"}) is None


def test_annotation_and_phase2_payload_are_safe(guard_db, monkeypatch):
    from src.pipeline import dashboard as D

    recs = [dict(r) for r in guard_db.execute("SELECT * FROM company_records")]
    meta = D._annotate_approach(recs, {})
    by = {r["domain"]: r for r in recs}
    assert meta["loaded"] and by["zimeda.de"]["appr"] == "approached"
    assert by["mesamed.de"]["appr"] == "check" and "appr" not in by["newfirm.de"]
    assert by["arndt-medizintechnik.de"]["appr_recontact"].startswith("call again")
    for r in recs:
        r["review_set"] = "vMaster"
    by["zimeda.de"]["appr_safe"] = "SAFE TEXT"
    out = D._phase2_payload({"records": recs, "approach_master": meta})
    z = next(r for r in out["records"] if r["domain"] == "zimeda.de")
    assert z["appr_proof"] == "SAFE TEXT" and "appr_safe" not in z
    assert out["approach_master"]["loaded"] is True
