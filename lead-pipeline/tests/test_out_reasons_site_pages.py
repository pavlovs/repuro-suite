"""Out reasons consolidated to a few groups, and the site view as a clickable browser (Roman 11.12.2026)."""

from __future__ import annotations

import http.server
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from src.pipeline import db as pipeline_db
from src.pipeline import site_frame as sf
from src.pipeline import taxonomy_v2 as t2
from src.pipeline.dashboard import _DashboardHandler, _build_html, _check_taxo_value

OLD_REASONS = (
    "Not medtech", "Contract manufacturer", "Consumables / hygiene", "Pharma / reagents", "Therapy devices",
    "Homecare / B2C", "Implants", "Lab", "Dental only", "Veterinary", "Big imaging", "Operator",
    "Software only", "Healthcare-adjacent", "Abroad", "Subsidiary", "PE-owned",
    "Too small (under 5 staff)", "No website", "Duplicate",
)


def test_out_reasons_are_few_and_every_old_reason_has_a_group() -> None:
    assert len(pipeline_db.OUT_REASONS) <= 6
    for old in OLD_REASONS:
        assert pipeline_db.out_reason_group(old) in pipeline_db.OUT_REASONS, old
    assert set(pipeline_db.OUT_REASON_GROUP.values()) <= set(pipeline_db.OUT_REASONS)
    for new in pipeline_db.OUT_REASONS:
        assert pipeline_db.out_reason_group(new) == new
    assert pipeline_db.out_reason_group(None) is None and pipeline_db.out_reason_group("") == ""
    assert pipeline_db.out_reason_group("Something else") == "Something else"  # unknown stays readable


def test_patch_value_old_reason_stored_as_group_new_accepted_garbage_refused() -> None:
    u = {"out_reason": "subsidiary"}
    assert _check_taxo_value(u) is None and u["out_reason"] == "Group or PE-owned"
    u = {"out_reason": "wrong customer (b2c, dental, vet)"}
    assert _check_taxo_value(u) is None and u["out_reason"] == "Wrong customer (B2C, dental, vet)"
    assert _check_taxo_value({"out_reason": "Because"})


def test_hard_reasons_old_and_new() -> None:
    # MIT x DST is a 1 Platform cell; a hard reason makes it 4 Out, a soft one leaves the matrix prio
    for hard in ("Subsidiary", "Group or PE-owned", "Wrong customer (B2C, dental, vet)", "Abroad"):
        assert t2.compute_prio("MIT", "DST", staff=30, out_reason=hard)[1] == "4 Out", hard
    assert t2.compute_prio("MIT", "DST", staff=30, out_reason="Wrong business (not medtech, pharma, lab)")[1] == "1 Platform"
    assert t2.compute_prio("MIT", "DST", staff=30, out_reason="Operator")[1] == "4 Out"  # older rows keep their hard reason


def test_page_html_carries_groups() -> None:
    html = _build_html({"records": []}, serve_mode=False)
    assert "__OUT_REASON_GROUP_JSON__" not in html and "__OUT_REASONS_JSON__" not in html
    assert '"Lab": "Wrong business (not medtech, pharma, lab)"' in html
    # Roman 11.12: no page picker; the pane works like a browser (proxy, back arrow, path)
    assert 'id="p2-pages"' not in html and "function p2SitePages(" not in html
    assert "function p2ProxyUrl(" in html and 'id="pf-back"' in html and "function p2SiteLoaded()" in html


PAGE = """<html><head><script>var x = '<a href="/evil">evil</a>';</script></head><body>
<nav><a href="/"><img alt="Logo"></a><a href="/produkte">Produkte</a><a href="/ueber-uns">Über uns</a>
<a href="/kontakt/">Kontakt</a><a href="https://www.firm.de/leistungen">Leis<span>tungen</span></a>
<a href="/impressum#top">Impressum</a><a href="/kontakt">Kontakt</a><a href="https://other.de/a">Partner</a>
<a href="/files/a.pdf">Datenblatt</a><a href="mailto:a@firm.de">Mail</a><a href="javascript:void(0)">JS</a>
<a href="https://firm.de:8080/admin">Admin</a><a href="/news" title="Aktuelles"><i></i></a>
<a href="https://shop.firm.de/">Shop</a><a href="/x">x</a><a href="/Warenkorb">Es befinden sich keine Artikel</a>
<a href="/Passwort-vergessen">Passwort vergessen</a><a href="/konto/login">Anmelden</a></nav></body></html>"""


def test_page_links_order_and_filters() -> None:
    pages = sf.page_links(PAGE, "https://www.firm.de/", "firm.de")
    labels = [lb for lb, _ in pages]
    assert labels[0] == "Startseite" and pages[0][1] == "https://www.firm.de/"
    assert labels[1:5] == ["Impressum", "Kontakt", "Über uns", "Produkte"]  # owner, contact, about, offer first
    assert pages[1][1] == "https://www.firm.de/impressum"  # fragment dropped
    assert "Leistungen" in labels and "Aktuelles" in labels and "Shop" in labels  # nested text, title, subdomain
    for gone in ("Partner", "Datenblatt", "Mail", "JS", "Admin", "evil", "x", "Logo",
                 "Es befinden sich keine Artikel", "Passwort vergessen", "Anmelden"):  # files, other sites, shop plumbing
        assert gone not in labels, gone
    assert labels.count("Kontakt") == 1
    assert sf.page_links("", "https://www.firm.de/", "firm.de") == ()
    # a browser opens evil.com for these, Python would see firm.de: refused (review 11.12.2026)
    tricky = '<a href="https://evil.com\\@firm.de/">Kontakt</a><a href="https://u:p@www.firm.de/a">Team</a>'
    assert [lb for lb, _ in sf.page_links(tricky, "https://www.firm.de/", "firm.de")] == ["Startseite"]
    assert sf.fetch_page("firm.de", "https://evil.com\\@firm.de/").mode == "error"
    copy = sf.proxy_html(sf.SiteFetch("proxy", "https://www.firm.de/", "x", html=tricky), "firm.de", "http://h/api/site-proxy")
    assert "evil.com%5C" not in copy  # never routed through the proxy as a page of firm.de
    many = "".join(f'<a href="/p{i}">Page {i}</a>' for i in range(200))
    assert len(sf.page_links(many, "https://www.firm.de/", "firm.de")) == sf.MAX_PAGES


@pytest.fixture()
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db = tmp_path / "p.db"
    pipeline_db.ensure_schema(db)
    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            "INSERT INTO company_records (id, domain, full_name, profile_id, source, ingested_at, review_set)"
            " VALUES ('f1', 'firm.de', 'Firm', 'mti_germany', 'WLW', '2026-12-09', 'vMaster')"
        )
    monkeypatch.setattr(
        sf, "fetch_site",
        lambda domain, refresh=False, priority=0: sf.SiteFetch(
            "proxy", "https://www.firm.de/", "x-frame-options deny", html=PAGE,
            pages=sf.page_links(PAGE, "https://www.firm.de/", "firm.de"),
        ),
    )

    class H(_DashboardHandler):
        _db_path = db

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_site_mode_returns_pages(server: str) -> None:
    with urllib.request.urlopen(f"{server}/api/site-mode?domain=firm.de") as r:
        m = json.loads(r.read())
    assert m["mode"] == "proxy"
    assert m["pages"][0] == {"label": "Startseite", "url": "https://www.firm.de/"}
    assert m["pages"][1] == {"label": "Impressum", "url": "https://www.firm.de/impressum"}


def _get(url: str) -> tuple[int, str, dict]:
    try:
        with urllib.request.urlopen(url) as r:
            return r.status, r.read().decode("utf-8"), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8"), dict(e.headers)


def test_framing_blocked_site_served_with_links_rewritten(server: str) -> None:
    st, html, hdr = _get(f"{server}/api/site-proxy?domain=firm.de")
    assert st == 200 and "script-src 'none'" in hdr.get("Content-Security-Policy", "")
    assert "<script" not in html.lower()
    assert '<base href="https://www.firm.de/">' in html
    # links within the site load inside the pane, through the proxy
    assert 'target="_self"' in html and "/api/site-proxy?domain=firm.de&amp;url=https%3A%2F%2Fwww.firm.de%2Fimpressum" in html
    # other sites in a new tab, never through the proxy
    assert 'target="_blank" rel="noopener" href="https://other.de/a"' in html
    assert "url=https%3A%2F%2Fother.de" not in html


def test_cross_domain_page_refused(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    called = []
    monkeypatch.setattr(sf._renderer, "render", lambda url, *a, **k: called.append(url) or ("", ""))
    st, html, _ = _get(f"{server}/api/site-proxy?domain=firm.de&url=https%3A%2F%2Fother.de%2Fa")
    assert st == 200 and "could not be loaded here" in html and "not a page of this site" in html
    assert called == []  # nothing fetched for another site (no open proxy)
    st, _, _ = _get(f"{server}/api/site-proxy?domain=unknown.de")
    assert st == 404


def test_direct_site_also_goes_through_the_proxy(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """A site that allows framing used to load live (and stayed blank for some); now it is a copy too."""
    monkeypatch.setattr(sf, "fetch_site", lambda domain, refresh=False, priority=0: sf.SiteFetch("direct", "https://www.firm.de/", ""))
    monkeypatch.setattr(sf, "fetch_page", lambda domain, url, render=True: sf.SiteFetch("proxy", url, "page", html=PAGE))
    st, html, _ = _get(f"{server}/api/site-proxy?domain=firm.de")
    assert st == 200 and "url=https%3A%2F%2Fwww.firm.de%2Fkontakt" in html


def test_forms_open_on_the_site_in_a_new_tab() -> None:
    copy = sf.proxy_html(sf.SiteFetch("proxy", "https://www.firm.de/", "x", html='<form method="get" action="/suche"><input name="q"></form>'),
                         "firm.de", "http://h/api/site-proxy")
    assert '<form target="_blank" method="get" action="https://www.firm.de/suche"' in copy
