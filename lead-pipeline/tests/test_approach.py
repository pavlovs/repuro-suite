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
    assert A.hrb_key("HRB 16322", "48351 Nordwalde") == "HRB16322|483"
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
    f = _firm("schupp-gmbh.de", "Schupp", [LETTER], hrbs={"HRB16322|483"})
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
    reg = _master(tmp_path, [_firm("comservice.de", "ComService", [lost], regions={"20"})])
    rec = {
        "domain": "nordprax.de",
        "full_name": "Nordprax GmbH",
        "plz_ort": "20095 Hamburg",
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
    out = D._phase2_payload({"records": recs, "approach_master": meta}, {})
    z = next(r for r in out["records"] if r["domain"] == "zimeda.de")
    assert z["appr_proof"] == "SAFE TEXT" and "appr_safe" not in z
    assert out["approach_master"]["loaded"] is True


def test_proof_lines_for_the_record_and_safe_lines_for_phase2(guard_db):
    """Roman 15.12: the Approach section lists every proof line; a Phase 2 login gets only the
    safe lines, also when the firm has no safe line at all (the full proof never leaks)."""
    from src.pipeline import dashboard as D

    recs = [dict(r) for r in guard_db.execute("SELECT * FROM company_records")]
    D._annotate_approach(recs, {})
    by = {r["domain"]: r for r in recs}
    z = by["zimeda.de"]
    assert z["appr_lines"] and len(z["appr_lines"]) == len(set(z["appr_lines"]))
    assert all("[" in t for t in z["appr_lines"])  # every line names its source
    for r in recs:
        r["review_set"] = "vMaster"
    z["appr_safe_lines"] = []
    z["appr_safe"] = ""
    out = D._phase2_payload({"records": recs, "approach_master": {}}, {})
    zz = next(r for r in out["records"] if r["domain"] == "zimeda.de")
    assert zz["appr_lines"] == [] and zz["appr_proof"] == ""
    assert "appr_safe_lines" not in zz


# --- review 15.12: safe text, over-matching, robustness ----------------------------------------


def test_safe_text_hides_stage_status_and_comments(tmp_path):
    """A Phase 2 login sees that and when a contact happened, never LOI, NDA or a comment."""
    loi = Evidence("", "stage", "vMaster Approached = Phase 1, stage LOI", "vMaster:Targets")
    nda = Evidence("", "status", "CRM status Financials Received, NDA sent, Asset Deal", "tracker v6:Serienbriefe")
    reg = _master(tmp_path, [_firm("dealer-x.de", "Dealer X", [loi, nda, LETTER])])
    a = A.assess({"domain": "dealer-x.de", "master_stage": "LOI"}, reg)
    safe = a.short(safe=True, n=9)
    for word in ("LOI", "NDA", "Asset", "Financials", "vMaster", "tracker"):
        assert word not in safe, word
    assert "2025-06-17 letter" in safe and "contact recorded" in safe


def test_holding_of_the_same_surname_is_not_the_firm(tmp_path):
    """'Müller Beteiligungs GmbH' owning a firm is not 'Müller GmbH' (review 15.12)."""
    reg = _master(tmp_path, [_firm("mueller-gmbh.de", "Müller GmbH", [LETTER])])
    rec = {"domain": "other-firm.de", "full_name": "Other Firm GmbH", "all_gesellschafter": '[{"name": "Müller Beteiligungs GmbH", "type": "legal_person"}]'}
    assert A.assess(rec, reg).state != "related"
    assert A.name_key("Müller Holding GmbH") == "mueller holding"


def test_one_word_name_needs_a_second_key(tmp_path):
    f = _firm("kroener-a.de", "Kroener", [LETTER], regions={"10"})
    reg = _master(tmp_path, [f])
    far = A.assess({"domain": "unrelated.de", "full_name": "Kroener GmbH", "plz_ort": "80331 München"}, reg)
    near = A.assess({"domain": "unrelated.de", "full_name": "Kroener GmbH", "plz_ort": "10115 Berlin"}, reg)
    assert far.state == "check" and not A.blocks(far)
    assert near.state == "approached"


def test_hosting_suffixes_keep_the_firm_label():
    assert A.reg_domain("mcd.de.com") == "mcd.de.com"
    assert A.reg_domain("shop.firma.myshopify.com") == "firma.myshopify.com"
    assert A.domain_label("mcd.de.com") == "mcd"


def test_corrupt_master_returns_none_or_last_good(tmp_path):
    p = tmp_path / "approach_master.csv"
    p.write_bytes(b"\xff\xfe\x00garbage\x80\x81")
    A._CACHE.clear()
    assert A.load_master(p) is None
    good = _master(tmp_path, [_firm("a-firm.de", "A Firm", [LETTER])])
    assert good is not None
    import os, time

    p.write_bytes(b"\xff\xfe\x00garbage\x80\x81")
    os.utime(p, (time.time() + 5, time.time() + 5))
    assert A.load_master(p) is good  # the last good copy, not a crash and not an empty master


def test_guard_refuses_dig_deeper(guard_db):
    from src.pipeline.dashboard import _approach_block

    assert _approach_block(guard_db, "zimeda.de", {"act_decision": "deeper"})


# --- HTTP: the server refuses, writes nothing, and never leaks deal wording to Phase 2 --------

import json as _json  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

from tests.test_m42_taxo_v2 import _patch, _row, csv_file, db, server  # noqa: E402,F401
from src.pipeline import db as pipeline_db  # noqa: E402

_LOI = Evidence("", "stage", "vMaster Approached = Phase 1, stage LOI", "vMaster:Targets")


def _req(base, path, body=None, method="PATCH", user=None):
    h = {"Content-Type": "application/json"}
    if user:
        h["X-Remote-User"] = user
    data = _json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(base + path, data=data, method=method if data else "GET", headers=h)
    try:
        with urllib.request.urlopen(r) as x:
            return x.status, _json.loads(x.read())
    except urllib.error.HTTPError as e:
        return e.code, _json.loads(e.read() or b"{}")


@pytest.fixture
def dealer_master(tmp_path, monkeypatch, db):
    p = tmp_path / "approach_master.csv"
    with open(p, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=A.MASTER_COLUMNS)
        w.writeheader()
        w.writerow(A.firm_to_row(_firm("dealer.de", "Dealer", [_LOI, LETTER])))
    A._CACHE.clear()
    monkeypatch.setenv("APPROACH_MASTER_PATH", str(p))
    with pipeline_db.get_connection(db) as c:
        c.execute("UPDATE company_records SET review_set='vMaster', review_decision='long list' WHERE domain='dealer.de'")
    yield p
    A._CACHE.clear()


def test_http_single_patch_409_writes_nothing(server, db, dealer_master):
    st, body = _patch(server, "dealer.de", {"review_decision": "enrich"})
    assert st == 409 and "already approached" in _json.dumps(body)
    assert _row(db, "dealer.de")["review_decision"] == "long list"


def test_http_phase2_409_has_no_deal_wording(server, db, dealer_master):
    st, body = _req(server, "/api/company/dealer.de", {"review_decision": "enrich"}, user="chris")
    assert st == 409 and "LOI" not in _json.dumps(body) and "vMaster" not in _json.dumps(body)


def test_http_batch_409_writes_nothing(server, db, dealer_master):
    st, _ = _req(server, "/api/batch", {"domains": ["other.de", "dealer.de"], "updates": {"review_decision": "enrich"}})
    assert st == 409
    assert _row(db, "other.de")["review_decision"] != "enrich"
    assert _row(db, "dealer.de")["review_decision"] == "long list"


def test_http_phase2_payload_has_no_deal_wording(server, db, dealer_master):
    st, d = _req(server, "/api/data", user="chris")
    rec = next(x for x in d["records"] if x["domain"] == "dealer.de")
    assert rec["appr"] == "approached" and "LOI" not in rec.get("appr_proof", "")
    st, d1 = _req(server, "/api/data")
    rec1 = next(x for x in d1["records"] if x["domain"] == "dealer.de")
    assert "LOI" in rec1["appr_proof"]  # Roman's own login sees the stage


def test_http_missing_or_corrupt_master_keeps_allex_up(server, db, tmp_path, monkeypatch):
    monkeypatch.setenv("APPROACH_MASTER_PATH", str(tmp_path / "none.csv"))
    A._CACHE.clear()
    st, d = _req(server, "/api/data")
    assert st == 200 and d["approach_master"]["loaded"] is False
    bad = tmp_path / "bad.csv"
    bad.write_bytes(b"\xff\xfe\x00garbage\x80\x81")
    monkeypatch.setenv("APPROACH_MASTER_PATH", str(bad))
    A._CACHE.clear()
    st, d = _req(server, "/api/data")
    assert st == 200 and d["approach_master"]["loaded"] is False
    st, _ = _patch(server, "dealer.de", {"review_decision": "enrich"})
    assert st == 200  # live fields only: dealer.de has none, so the move goes through


def test_sister_under_the_same_owning_company_is_related(tmp_path):
    """Review 15.12: a.de and b.de both owned by Zeta Partner Holding GmbH; a.de was approached.
    One identifying word (zeta) needs a second key: same postcode region = related, else check."""
    a_firm = _firm("a-firm.de", "A Firm", [LETTER], entities={A.name_key("Zeta Partner Holding GmbH")}, regions={"20"})
    reg = _master(tmp_path, [a_firm])
    owner = '[{"name": "Zeta Partner Holding GmbH", "type": "legal_person"}]'
    near = A.assess({"domain": "b-firm.de", "full_name": "B Firm GmbH", "plz_ort": "20095 Hamburg", "all_gesellschafter": owner}, reg)
    assert near.state == "related" and A.blocks(near) and "same owning company" in near.links[0]
    far = A.assess({"domain": "b-firm.de", "full_name": "B Firm GmbH", "plz_ort": "80331 München", "all_gesellschafter": owner}, reg)
    assert far.state == "check" and not A.blocks(far)
    two_words = _firm("c-firm.de", "C Firm", [LETTER], entities={A.name_key("Zeta Brenner Holding GmbH")})
    reg2 = _master(tmp_path, [two_words])
    rec = {"domain": "d-firm.de", "full_name": "D Firm GmbH", "all_gesellschafter": '[{"name": "Zeta Brenner Holding GmbH", "type": "legal_person"}]'}
    assert A.assess(rec, reg2).state == "related"  # two identifying words need no second key
    holding = A.assess({"domain": "zeta-holding.de", "full_name": "Zeta Partner Holding GmbH", "plz_ort": "20095 Hamburg"}, reg)
    assert holding.state == "related"  # the holding itself owns an approached firm


def test_signed_and_dd_stages_are_proof():
    for st in ("NDA signed", "DD", "Signed"):
        assert A.assess({"domain": "x-firm.de", "master_stage": st}, None).state == "approached", st


def test_every_allex_outreach_status_counts_as_contact():
    """Every db.OUTREACH_STATUSES value is a contact or an attempt (15.12: 'mailsent' was missed)."""
    from src.pipeline import db as pipeline_db

    assert set(pipeline_db.OUTREACH_STATUSES) <= A.CONTACT_STATUSES
    a = A.assess({"domain": "x-firm.de", "outreach_status": "mailsent"}, None)
    assert a.state == "approached"


def test_phase2_contact_stays_workable():
    """A firm Roman contacted in Phase 2 (contact log 15.12) is approached but not blocked."""
    log = [{"at": "2026-12-15T12:51:29", "channel": "Mail", "result": "Mail sent"}]
    a = A.assess({"domain": "sysmedo.de", "outreach_status": "mailsent"}, None, log)
    assert a.state == "approached" and a.phase == "2" and not A.blocks(a)
    old = A.assess({"domain": "x-firm.de", "outreach_sent_at": "2025-06-10"}, None)
    assert A.blocks(old)


# -- broker listings (15.12.2026: Flo's Med-Tec enquiry via Sparrings & Partner was missed) ----


def _listings():
    B = A.BrokerListing
    return [
        B(platform="Sparrings & Partner", project="Med-Tec", contact="enquired", by="Flo",
          title="Projekt Med-Tec: Medizintechnik, DDC-Software", firm_name="Mesa Medizintechnik GmbH",
          domain="mesamed.de", source="mail"),
        B(platform="DUB", listing_ref="22fc94ce-971e-4dea-b80e-c0037a1b6901", contact="listed", by="Flo",
          url="https://www.dub.de/de/unternehmen-kaufen/expose/dienstleister-fuer-service-refurbishment-und-handel-von-ct-mrt-und/",
          title="Dienstleister für Service, Refurbishment und Handel von CT-, MRT- und Röntgensystemen",
          source="broker_2026"),
        B(platform="biz-trade", listing_ref="ma-12351", url="https://www.biz-trade.de/ma-12351.htm",
          contact="listed", title="Medizintechnik / Orthopädietechnik Vollversorger", source="broker_2026"),
        B(platform="nexxt-change", listing_ref="adId 431024", contact="listed",
          url="https://www.nexxt-change.org/DE/Verkaufsangebot/Detailseite/detailseite_jsp?adId=431024",
          title="Dentaldepot Medizintechnik mit bundesweitem Einsatzgebiet", source="broker_2026"),
    ]


def _hit(q, name=""):
    return [(b.project or b.listing_ref, how, s) for b, how, s in A.broker_hits(q, _listings(), name)]


def test_broker_project_name_and_firm_match():
    assert _hit("Projekt Med-Tec")[0][1:] == ("project name", "direct")
    assert _hit("mesamed.de")[0][1:] == ("firm domain", "direct")
    assert _hit("Mesa Medizintechnik GmbH")[0][1:] == ("firm name", "direct")


def test_broker_url_and_number_match():
    assert _hit("https://www.biz-trade.de/ma-12351.htm")[0][1] == "listing URL"
    assert _hit("biz-trade ma-12351")[0][1] == "listing number"
    assert _hit("https://www.nexxt-change.org/DE/Verkaufsangebot/Detailseite/detailseite_jsp.html?adId=431024")[0][1] == "listing URL"
    assert _hit("dub.de/de/unternehmen-kaufen/expose/dienstleister-fuer-service-refurbishment-und-handel-von-ct-mrt-und")[0][1] == "listing URL"


def test_broker_title_match_is_check_and_generic_words_do_not_match():
    full = _hit("Dienstleister für Service, Refurbishment und Handel von CT-, MRT- und Röntgensystemen")
    assert full and full[0][1:] == ("listing title", "direct")
    hits = _hit("DUB CT/MRT Röntgensystemen Refurbishment")
    assert hits and hits[0][2] == "check"
    assert _hit("Sanitätshaus Medizintechnik Handel Service") == []
    assert _hit("kroener-medical.de") == []


def test_listed_broker_evidence_is_no_proof_after_reload():
    ev = A.parse_evidence("2026-08-24 listed: DUB 22fc: on Repuro broker list [broker list:broker_2026]")
    assert ev and not ev.proof
    ev = A.parse_evidence("broker: Sparrings Projekt Med-Tec: enquired by Flo [broker list:mail]")
    assert ev and ev.proof
    assert "|" not in _listings()[0].detail() and "[" not in _listings()[0].detail()


def test_listing_on_a_broker_list_counts_as_approached():
    """Roman 15.12.2026: on a Repuro broker list = approached (blocking), contact logged or not."""
    B = A.BrokerListing
    assert B(contact="listed").approached and B(contact="enquired").approached
    assert not B(contact="").approached
