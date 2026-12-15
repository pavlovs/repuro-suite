"""Register pull (register_job) and owner contact research (contact_job), Roman 11.12.2026.

No network: the OpenRegister client is served from a temporary cache, its HTTP getter is patched to
fail (or to answer with a stub when a test needs a paid call), and the site / mail server steps get
fakes.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from src.pipeline import contact_job as cj
from src.pipeline import db as pipeline_db
from src.pipeline import register_job as rj
from src.pipeline.openregister_client import OpenRegisterClient

CID = "DE-HRB-F1103-12345"


def _db(tmp_path: Path) -> Path:
    p = tmp_path / "pipeline.db"
    pipeline_db.ensure_schema(p)
    return p


def _add(p: Path, domain: str, **kw) -> None:
    cols = {
        "id": domain,
        "domain": domain,
        "full_name": kw.pop("full_name", "Muster Medizintechnik GmbH"),
        "profile_id": "x",
        "source": "t",
        "ingested_at": "2026-12-11",
        "review_decision": "enrich",
        **kw,
    }
    with sqlite3.connect(p) as c:
        c.execute(
            f"INSERT INTO company_records ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
            list(cols.values()),
        )


def _cache(tmp_path: Path, entries: dict) -> Path:
    p = tmp_path / "orc.db"
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE cache (k TEXT PRIMARY KEY, v TEXT, ts REAL)")
    c.execute("CREATE TABLE credits (ts REAL, endpoint TEXT, cost INTEGER)")
    for k, v in entries.items():
        c.execute("INSERT INTO cache VALUES (?,?,0)", (k, json.dumps(v)))
    c.commit()
    c.close()
    return p


def _owners(name="Hans Müller", dob="1960-01-15", share=100.0) -> dict:
    return {
        "owners": [
            {
                "name": name,
                "type": "natural_person",
                "percentage_share": share,
                "natural_person": {
                    "date_of_birth": dob,
                    "first_name": name.split()[0],
                    "last_name": name.split()[-1],
                },
            }
        ]
    }


def _ac(name="Muster Medizintechnik GmbH") -> dict:
    return {
        "results": [
            {
                "company_id": CID,
                "name": name,
                "register_number": "12345",
                "legal_form": "gmbh",
                "active": True,
            }
        ]
    }


FIN = {
    "indicators": [
        {
            "date": "2024-12-31",
            "revenue": 1_250_000_000,
            "employees": 42,
            "ebitda": None,
            "equity": 10_000_000,
            "balance_sheet_total": 50_000_000,
        }
    ]
}


@pytest.fixture()
def no_http(monkeypatch):
    def boom(*a, **k):  # any uncached call in a test is a bug
        raise AssertionError("network call")

    monkeypatch.setattr(OpenRegisterClient, "_get", boom)
    monkeypatch.setattr("src.pipeline.enrich.fetch_impressum_text", lambda d: None)


def _md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


# -- register_job -------------------------------------------------------------------------------


def test_waiting_leaves_out_approached_emailed_excluded_and_done(tmp_path, monkeypatch):
    p = _db(tmp_path)
    _add(p, "a.de")
    _add(p, "sent.de", already_approached=1)
    _add(p, "test.de", briefaktion="testbatch")
    _add(p, "mailed.de")
    _add(p, "deal.de")
    _add(p, "done.de", enriched_at="2026-12-01")
    _add(p, "out.de", review_decision="out")
    em = tmp_path / "em.json"
    em.write_text(json.dumps({"mailed.de": "2026-09-24"}), encoding="utf-8")
    ex = tmp_path / "ex.json"
    ex.write_text(json.dumps({"deal.de": "live deal"}), encoding="utf-8")
    monkeypatch.setattr(rj, "EMAILED_LIST", em)
    monkeypatch.setattr(rj, "EXCLUDE_FILE", ex)
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    assert [r["domain"] for r in rj.waiting(c)] == ["a.de"]


def test_dry_run_writes_nothing_and_estimates_misses(tmp_path, no_http):
    p = _db(tmp_path)
    _add(p, "cached.de", hrb_number="HRB 12345")
    _add(p, "new.de", full_name="Neu GmbH")
    cache = _cache(
        tmp_path,
        {
            "ac:Muster Medizintechnik GmbH": _ac(),
            f"owners:{CID}": _owners(),
            f"fin:{CID}": FIN,
        },
    )
    before = _md5(p)
    s = rj.run(p, dry_run=True, cache_path=cache)
    assert _md5(p) == before
    assert s["status"] == {"found": 1, "dry-run miss": 1}
    assert s["miss_at"] == {"autocomplete": 1}
    assert (
        s["est_low"] >= 11
        and s["est_expected"] >= s["est_low"]
        and s["est_high"] >= s["est_expected"]
    )
    assert s["client"]["spent"] == 0


def test_paid_run_from_cache_fills_only_blanks(tmp_path, no_http):
    p = _db(tmp_path)
    _add(p, "m.de", hrb_number="HRB 12345", gf_name="Set By Roman", ma_count=7)
    cache = _cache(
        tmp_path,
        {
            "ac:Muster Medizintechnik GmbH": _ac(),
            f"owners:{CID}": _owners(),
            f"fin:{CID}": FIN,
        },
    )
    s = rj.run(p, dry_run=False, cap=100, cache_path=cache, requested_by="test")
    assert s["status"] == {"found": 1} and s["client"]["spent"] == 0
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    r = c.execute("SELECT * FROM company_records WHERE domain='m.de'").fetchone()
    assert r["gesellschafter_name"] == "Hans Müller"
    assert 60 <= r["gesellschafter_age"] <= 67  # an age, not the birth year
    assert (
        r["revenue_tsd_eur"] == 12500.0 and r["revenue_fy"] == "2024-12-31"
    )  # cents -> EUR thousands
    assert r["ma_count"] == 7 and r["gf_name"] == "Set By Roman"  # human values win
    assert r["enriched_at"] and r["register_status"] == "found"
    reg = json.loads(r["register_json"])
    assert (
        reg["owner_class"] == "Family"
        and reg["financials"][0]["revenue_eur"] == 12_500_000.0
    )
    log = {
        x[0]
        for x in c.execute(
            "SELECT field FROM activity_log WHERE actor='openregister' AND domain='m.de'"
        )
    }
    assert {
        "gesellschafter_name",
        "revenue_tsd_eur",
        "enriched_at",
    } <= log and "ma_count" not in log
    job = c.execute("SELECT * FROM enrich_jobs WHERE kind='register'").fetchone()
    assert job["status"] == "done" and job["requested_by"] == "test"
    assert rj.status(c)["waiting"] == 0


def test_no_owner_listed_still_sets_enriched_at(tmp_path, no_http):
    p = _db(tmp_path)
    _add(p, "e.de", hrb_number="HRB 12345")
    cache = _cache(
        tmp_path,
        {
            "ac:Muster Medizintechnik GmbH": _ac(),
            f"owners:{CID}": {"owners": []},
            f"company:{CID}": {"representation": [], "legal_form": "gmbh"},
        },
    )
    rj.run(p, dry_run=False, cap=50, cache_path=cache)
    r = (
        sqlite3.connect(p)
        .execute("SELECT enriched_at, register_status FROM company_records")
        .fetchone()
    )
    assert r[0] and r[1] == "no owner listed"


def test_cap_stops_before_the_paid_call(tmp_path, monkeypatch):
    p = _db(tmp_path)
    _add(p, "c.de", hrb_number="HRB 12345")
    cache = _cache(tmp_path, {"ac:Muster Medizintechnik GmbH": _ac()})
    calls = []
    monkeypatch.setattr(
        OpenRegisterClient, "_get", lambda self, *a, **k: calls.append(a)
    )
    monkeypatch.setattr("src.pipeline.enrich.fetch_impressum_text", lambda d: None)
    s = rj.run(p, dry_run=False, cap=5, cache_path=cache)  # owners cost 10 > cap 5
    assert calls == [] and s["stopped"].startswith("cap reached")
    assert (
        sqlite3.connect(p)
        .execute("SELECT enriched_at FROM company_records")
        .fetchone()[0]
        is None
    )


def test_paid_call_is_cached_and_logged(tmp_path, monkeypatch):
    class R:
        status_code = 200
        text = ""

        def json(self):
            return _owners("Eva Schmidt", "1970-06-01")

    monkeypatch.setattr(OpenRegisterClient, "_get", lambda self, *a, **k: R())
    cache = _cache(tmp_path, {})
    cl = OpenRegisterClient(cache_path=cache, dry_run=False, cap=20, delay_s=0, api_key="test")
    assert cl.owners(CID)["owners"][0]["name"] == "Eva Schmidt"
    assert cl.spent == 10 and cl.credits_logged() == 10
    cl.owners(CID)  # second time from the cache
    assert cl.spent == 10 and cl.hits["owners"] == 1


# -- contact_job --------------------------------------------------------------------------------


def _row(**kw) -> dict:
    base = {
        "domain": "muster.de",
        "full_name": "Muster GmbH",
        "gesellschafter_name": None,
        "is_subsidiary": 0,
        "is_pe_backed": 0,
        "gf_name": None,
        "city": "Köln",
        "plz_ort": None,
    }
    base.update(kw)
    return base


def test_target_owner_person_else_managing_director():
    assert cj.target(_row(gesellschafter_name="Jürgen Weiß")) == (
        "Jürgen Weiß",
        "Owner",
    )
    assert cj.target(
        _row(gesellschafter_name="Erbengemeinschaft Ahnfeldt", gf_name="Eva Roth")
    ) == ("Eva Roth", "Managing director")
    assert (
        cj.target(
            _row(gesellschafter_name="Hans Ott", is_subsidiary=1, gf_name="Eva Roth")
        )[1]
        == "Managing director"
    )
    assert cj.target(_row()) is None


def test_candidates_umlauts_titles_and_learned_format_first():
    assert cj.name_parts("Dr. Jürgen Weiß") == ("juergen", "weiss")
    assert cj.name_parts("MR FRANK MIERSCH") == ("frank", "miersch")
    c = cj.candidates("juergen", "weiss", "muster.de", learned="f.last")
    assert (
        c[0] == "j.weiss@muster.de" and "juergen.weiss@muster.de" in c and len(c) == 8
    )


PAGES = {
    "https://muster.de/team": "Unser Team\nAnna Berg Vertrieb a.berg@muster.de\nTom Kurz Technik t.kurz@muster.de",
    "https://muster.de/impressum": "Impressum\nGeschäftsführer: Jürgen Weiß\nTel.: 0221 12345-0\nFax: 0221 12345-99\n"
    "info@muster.de",
}


def test_learn_format_direct_and_phone():
    em = cj.site_emails(PAGES, "muster.de")
    assert cj.learn_format(PAGES, em) == "f.last"
    assert cj.direct_on_site(em, "juergen", "weiss") is None
    assert cj.direct_on_site({"j.weiss@muster.de": "u"}, "juergen", "weiss") == (
        "j.weiss@muster.de",
        "u",
    )
    num, url, kind = cj.find_phone(PAGES, "juergen", "weiss")
    assert kind == "switchboard" and num == "+4922112345-0".replace(
        "-", ""
    )  # fax is never "direct"
    pages = dict(PAGES)
    pages["https://muster.de/team"] += (
        "\nJürgen Weiß, Geschäftsführung, Tel. 0221 12345-11"
    )
    assert cj.find_phone(pages, "juergen", "weiss")[2] == "direct"


def _fake_fetch(url: str):
    html = {
        "https://muster.de": '<a href="/team">Team</a><a href="/impressum">Impressum</a>',
        "https://muster.de/team": PAGES["https://muster.de/team"].replace("\n", "<br>"),
        "https://muster.de/impressum": PAGES["https://muster.de/impressum"].replace(
            "\n", "<br>"
        ),
    }
    return html.get(url.rstrip("/"))


def test_research_pattern_confirmed_by_mail_server(monkeypatch):
    monkeypatch.setattr(cj.time, "sleep", lambda s: None)
    seen = {}

    def smtp(domain, cands, mx):
        seen["cands"] = cands
        return cj.SmtpVerdict("accepted", cands[0], {})

    res = cj.research(
        _row(gesellschafter_name="Jürgen Weiß"),
        fetch=_fake_fetch,
        mx_lookup=lambda d: ["mx.muster.de"],
        smtp_fn=smtp,
    )
    assert seen["cands"][0] == "j.weiss@muster.de"  # the firm's own format first
    assert (
        res["email"] == "j.weiss@muster.de"
        and res["email_source"] == "pattern verified"
    )
    assert (
        res["phone_kind"] == "switchboard"
        and res["status"] == "needs_deeper"
        and "Das Örtliche" in res["deeper_brief"]
    )


def test_research_catch_all_is_not_verifiable(monkeypatch):
    monkeypatch.setattr(cj.time, "sleep", lambda s: None)
    res = cj.research(
        _row(gesellschafter_name="Jürgen Weiß"),
        fetch=_fake_fetch,
        mx_lookup=lambda d: ["mx"],
        smtp_fn=lambda d, c, m: cj.SmtpVerdict("catch-all"),
    )
    # a catch-all guess is never stored as found (Roman 15.12: "Guess, not tested" / not verifiable)
    assert "email" not in res and res["guess"] == {
        "email": "j.weiss@muster.de",
        "label": "Guess, not verifiable (catch-all)",
    }
    assert res["route"] == "Switchboard only"


def test_queue_once_and_write_fill_only(tmp_path):
    p = _db(tmp_path)
    _add(
        p,
        "muster.de",
        gesellschafter_name="Jürgen Weiß",
        is_subsidiary=0,
        is_pe_backed=0,
        owner_phone="+49 221 999",
    )
    _add(p, "nobody.de")
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    j1 = cj.queue(c, "muster.de", "chris")
    assert cj.queue(c, "muster.de", "roman") == j1  # an open job is not queued twice
    assert (
        cj.queue(c, "nobody.de", "chris") is None
    )  # no owner, no managing director: no job
    st = cj.job_state(c, "muster.de")
    assert (
        st["status"] == "queued"
        and st["requested_by"] == "chris"
        and st["target_name"] == "Jürgen Weiß"
    )
    changed = cj.write_contact(
        c,
        "muster.de",
        {
            "status": "done",
            "name": "Jürgen Weiß",
            "role": "Owner",
            "email": "j.weiss@muster.de",
            "email_source": "pattern verified",
            "email_confidence": "pattern confirmed by the mail server",
            "phone": "+4922112345",
            "phone_source": "imprint",
            "phone_kind": "switchboard",
        },
    )
    assert (
        "owner_email" in changed and "owner_phone" not in changed
    )  # the entered phone wins
    r = c.execute(
        "SELECT owner_email, owner_phone, contact_checked_at FROM company_records WHERE domain='muster.de'"
    ).fetchone()
    assert r[0] == "j.weiss@muster.de" and r[1] == "+49 221 999" and r[2]


def test_policy_block_is_not_an_unknown_mailbox():
    assert cj._policy_block(550, b"5.7.1 Service unavailable, Client host [1.2.3.4] blocked using Spamhaus")
    assert not cj._policy_block(550, b"5.1.10 RESOLVER.ADR.RecipientNotFound; Recipient not found")
    assert cj._norm_phone("+49 (0)33755 28588 0") == "+4933755285880"
    assert cj.target(_row(gesellschafter_name="MR FRANK MIERSCH")) == ("Frank Miersch", "Owner")


def test_owners_first_then_financials_pass_and_domain_scope(tmp_path, no_http):
    p = _db(tmp_path)
    _add(p, "m.de", hrb_number="HRB 12345")
    _add(p, "other.de", full_name="Andere GmbH")  # not in the scope: never touched
    cache = _cache(tmp_path, {"ac:Muster Medizintechnik GmbH": _ac(), f"owners:{CID}": _owners(), f"fin:{CID}": FIN})
    s = rj.run(p, dry_run=False, cap=100, cache_path=cache, domains={"m.de"}, financials=False)
    assert s["firms"] == 1 and s["status"] == {"found": 1}
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    r = c.execute("SELECT * FROM company_records WHERE domain='m.de'").fetchone()
    assert r["revenue_tsd_eur"] is None and json.loads(r["register_json"])["financials_pending"] is True
    assert c.execute("SELECT enriched_at FROM company_records WHERE domain='other.de'").fetchone()[0] is None
    dry = rj.financials_pass(p, dry_run=True, cache_path=cache)
    assert dry["firms"] == 1 and dry["cached"] == 1 and dry["to_pay"] == 0
    out = rj.financials_pass(p, dry_run=False, cap=50, cache_path=cache)
    assert out["filled"] == {"revenue_tsd_eur": 1, "revenue_fy": 1, "ma_count": 1}
    r = c.execute("SELECT * FROM company_records WHERE domain='m.de'").fetchone()
    assert r["revenue_tsd_eur"] == 12500.0 and "financials_pending" not in json.loads(r["register_json"])


def test_not_found_writes_no_owner_and_says_what_was_searched(tmp_path, no_http, monkeypatch):
    p = _db(tmp_path)
    _add(p, "imp.de", full_name="Imprint Only GmbH")
    cache = _cache(tmp_path, {"ac:Imprint Only GmbH": {"results": []}, "ac:Imprint Only": {"results": []}})
    monkeypatch.setattr("src.pipeline.enrich.fetch_impressum_text", lambda d: "Inhaber: Karl Imprint")
    rj.run(p, dry_run=False, cap=10, cache_path=cache)
    r = sqlite3.connect(p).execute("SELECT gesellschafter_name, register_status, register_json FROM company_records").fetchone()
    assert r[0] is None and r[1] == "not found" and json.loads(r[2])["queries"] == ["Imprint Only GmbH", "Imprint Only"]
