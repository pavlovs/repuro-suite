"""Lusha in the contact search (Roman 17.12: "integrate the free version or low cost version of LUSHA incl. its
Claude MCP/API tool"): it runs last, only for what the site left open, within the month's credit budget, never on a
dry run, and names itself as the source."""

import sqlite3

import httpx

from src.pipeline import contact_job as cj


class _Resp:
    def __init__(self, status: int, data: dict) -> None:
        self.status_code, self._data = status, data

    def json(self) -> dict:
        return self._data

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("x", request=httpx.Request("POST", cj.LUSHA_URL), response=httpx.Response(self.status_code))


def _client(monthly: int, data: dict, status: int = 200) -> tuple[cj.LushaClient, list]:
    calls: list = []

    def post(url, json=None, headers=None, timeout=None):  # noqa: A002
        calls.append({"url": url, "json": json, "headers": headers})
        return _Resp(status, data)

    return cj.LushaClient("k", sqlite3.connect(":memory:"), monthly, post=post), calls


FOUND = {
    "results": [{"clientReferenceId": "a.de", "emails": [{"email": "eva.muster@a.de", "type": "work", "confidence": "A+"}],
                 "phones": [{"number": "+49 171 1234567", "type": "mobile", "doNotCall": False},
                            {"number": "+49 30 111", "type": "work"}]}],
    "billing": {"creditsCharged": 7, "resultsReturned": 1},
}


def test_one_call_with_name_domain_and_only_the_missing_fields() -> None:
    c, calls = _client(40, FOUND)
    out = c.lookup("Eva", "Muster", "a.de", "A GmbH", ["phones"])
    body = calls[0]["json"]
    assert calls[0]["url"] == "https://api.lusha.com/v3/contacts/search-and-enrich" and calls[0]["headers"]["api_key"] == "k"
    assert body["contacts"][0] == {"clientReferenceId": "a.de", "firstName": "Eva", "lastName": "Muster", "companyName": "A GmbH", "companyDomain": "a.de"}
    assert body["reveal"] == ["phones"] and out["credits"] == 7 and c.spent() == 7


def test_the_monthly_budget_stops_the_call() -> None:
    c, calls = _client(19, FOUND)
    c.lookup("Eva", "Muster", "a.de", "A", ["emails", "phones"])  # 13 booked, 7 billed
    out = c.lookup("Jan", "Muster", "b.de", "B", ["emails", "phones"])  # worst case 13 more: over 19
    assert len(calls) == 1 and out["credits"] == 0 and "budget" in out["note"]


def test_lusha_fills_only_what_the_site_left_open() -> None:
    res = {"email": "x@a.de", "email_confidence": "found on a page", "phone": "+49 30 999", "phone_kind": "switchboard"}
    cj.apply_lusha(res, {"emails": FOUND["results"][0]["emails"], "phones": FOUND["results"][0]["phones"]})
    assert res["email"] == "x@a.de"  # the site's own mail stays
    assert res["phone"] == "+49 171 1234567" and res["phone_kind"] == "direct" and res["phone_source"] == "Lusha (mobile)"
    res2 = {}
    cj.apply_lusha(res2, {"emails": FOUND["results"][0]["emails"], "phones": [{"number": "+49 171 1", "type": "mobile", "doNotCall": True}]})
    assert res2["email_confidence"] == "found in Lusha (A+)" and "phone" not in res2  # do not call: skipped
    assert cj.route_label(res2) == "Own email"


def test_gdpr_block_and_no_key() -> None:
    c, _ = _client(40, {}, status=451)
    assert "GDPR" in c.lookup("Eva", "Muster", "a.de", "A", ["emails"])["note"]
    import os
    old = os.environ.pop("LUSHA_API_KEY", None)
    try:
        assert cj.lusha_from_env(None) is None
    finally:
        if old:
            os.environ["LUSHA_API_KEY"] = old


def test_the_panel_names_lusha_as_the_source() -> None:
    from pathlib import Path

    tpl = (Path(__file__).resolve().parents[1] / "src" / "pipeline" / "templates" / "dashboard_v2.html").read_text(encoding="utf-8")
    from tests.test_funnel_v2138 import _node

    assert tpl.count("'Lusha, unverified'") == 3  # the mail, the phone and the line a later search left in place
    got = _node(
        "function t(r) { var v = p2View(r), p = p2PhoneInfo(r), m = p2MailInfo(r, v); return [p && [p.k, p.word, p.src], m && [m.k, m.word, m.src]]; }"
        "var d = JSON.stringify({ phone: '+49 171 3269921', phone_kind: 'direct' });"
        "console.log(JSON.stringify([t({ domain: 'x.de', contact_route_detail: d, site_phone: '0361 5558880' }), t({ domain: 'x.de', owner_email: 'e.roth@x.de', contact_confidence: 'found in Lusha (A+)' })]));"
    )
    assert got[0] == [["un", "Lusha, unverified", "From Lusha, nobody checked it\nOther number: 0361 5558880"], None]
    assert got[1] == [None, ["un", "Lusha, unverified", "From Lusha, grade A+"]]


def test_research_asks_lusha_last_and_labels_the_route(monkeypatch) -> None:
    monkeypatch.setattr(cj.time, "sleep", lambda s: None)
    site = {"https://muster.de": "Jürgen Weiß Geschäftsführer"}
    row = {"domain": "muster.de", "full_name": "Muster GmbH", "gesellschafter_name": None, "is_subsidiary": 0,
           "is_pe_backed": 0, "gf_name": "Jürgen Weiß", "city": "Köln", "plz_ort": None}
    found = {"results": [{**FOUND["results"][0], "emails": [{"email": "j.weiss@muster.de", "type": "work", "confidence": "A"}]}],
             "billing": FOUND["billing"]}
    c, calls = _client(40, found)
    res = cj.research(row, smtp=False, fetch=lambda u: site.get(u.rstrip("/")), pause=0, lusha=c)
    assert calls[0]["json"]["contacts"][0]["firstName"] == "Jürgen" and calls[0]["json"]["reveal"] == ["emails", "phones"]
    assert res["route"] == "Own line and email" and res["status"] == "done"
    assert any(t.startswith("Lusha (emails, phones): mail and line, 7 credits") for t in res["tried"])
    res2 = cj.research(row, smtp=False, fetch=lambda u: site.get(u.rstrip("/")), pause=0)
    assert "Lusha: off (no key)" in res2["tried"]


def test_a_missing_credit_count_books_the_worst_case_and_a_bad_body_keeps_the_booking() -> None:
    c, calls = _client(40, {"results": [{"emails": []}]})  # no billing block
    c.lookup("Eva", "Muster", "a.de", "A", ["emails", "phones"])
    assert c.spent() == 13  # 1 + 2 + 10 booked, never 0

    class _Bad(_Resp):
        def json(self) -> dict:
            raise ValueError("not json")

    c2 = cj.LushaClient("k", sqlite3.connect(":memory:"), 40, post=lambda *a, **k: _Bad(200, {}))
    try:
        c2.lookup("Eva", "Muster", "a.de", "A", ["emails"])
    except ValueError:
        pass
    assert c2.spent() == 3  # booked before the call went out


def test_no_second_call_after_402_and_no_reask_within_90_days() -> None:
    c, calls = _client(400, {}, status=402)
    c.lookup("Eva", "Muster", "a.de", "A", ["emails"])
    out = c.lookup("Jan", "Muster", "b.de", "B", ["emails"])
    assert len(calls) == 1 and "no credits" in out["note"] and c.spent() == 0  # a refused call costs nothing
    c2, _ = _client(400, FOUND)
    c2.lookup("Eva", "Muster", "a.de", "A", ["emails"])
    assert c2.asked("a.de") and not c2.asked("b.de")


def test_known_mail_or_line_is_not_bought_and_other_domains_are_skipped(monkeypatch) -> None:
    monkeypatch.setattr(cj.time, "sleep", lambda s: None)
    site = {"https://muster.de": "Jürgen Weiß Geschäftsführer"}
    row = {"domain": "muster.de", "full_name": "Muster GmbH", "gesellschafter_name": None, "is_subsidiary": 0,
           "is_pe_backed": 0, "gf_name": "Jürgen Weiß", "city": "Köln", "plz_ort": None,
           "owner_email": "j.weiss@muster.de", "owner_phone_kind": "switchboard"}
    c, calls = _client(40, FOUND)
    cj.research(row, smtp=False, fetch=lambda u: site.get(u.rstrip("/")), pause=0, lusha=c)
    assert calls[0]["json"]["reveal"] == ["phones"]  # the mail in ALLEX is not bought again
    res = {}
    cj.apply_lusha(res, {"emails": [{"email": "eva@parent.com", "type": "work"}], "phones": []}, "a.de")
    assert "email" not in res
