"""M40 research fact layer: crawl ranking/skip/robots/sitemap/caps, extraction input/JSON/retry,
activities flattening, avenue mapping. No network, no CLI calls."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from src.research import avenues as av
from src.research import crawl as cr
from src.research import db as rdb
from src.research import extract as ex

# ---------------------------------------------------------------------------
# Fake website
# ---------------------------------------------------------------------------

HTML_CT = "text/html; charset=utf-8"


def page(body: str, title: str = "x") -> str:
    return f"<html><head><title>{title}</title></head><body><main>{body}</main></body></html>"


HOME_HTML = """<html><body>
<nav>
  <a href="/ueber-uns">Über uns</a>
  <a href="/produkte">Produkte</a>
  <a href="/leistungen/wartung">Wartung</a>
  <a href="/referenzen">Referenzen</a>
  <a href="/karriere">Karriere</a>
  <a href="/karriere/job-1">Job 1</a>
  <a href="/aktuelles">Aktuelles</a>
  <a href="/intern/geheim">Intern</a>
  <a href="/warenkorb">Warenkorb</a>
  <a href="/katalog.pdf">Katalog</a>
  <a href="https://other-site.de/partner">Fremd</a>
  <a href="mailto:info@foo.de">Mail</a>
  <a href="/fr/produits">Français</a>
</nav>
<main>Foo Medizintechnik GmbH ist Ihr Partner für Medizintechnik-Service in Bayern.</main>
<footer><a href="/impressum">Impressum</a> <a href="/datenschutz">Datenschutz</a> <a href="/agb">AGB</a></footer>
</body></html>"""

ROBOTS = "User-agent: *\nDisallow: /intern/\nSitemap: https://foo.de/sitemap.xml\n"
SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://foo.de/zertifikate</loc></url>
  <url><loc>https://foo.de/auftragsfertigung</loc></url>
  <url><loc>https://foo.de/irgendwas/tief/unten</loc></url>
</urlset>"""


def site(
    overrides: dict[str, cr.FetchResult] | None = None,
) -> dict[str, cr.FetchResult]:
    s = {
        "https://foo.de/robots.txt": cr.FetchResult(
            "https://foo.de/robots.txt", 200, "text/plain", ROBOTS
        ),
        "https://foo.de/": cr.FetchResult("https://foo.de/", 200, HTML_CT, HOME_HTML),
        "https://foo.de/sitemap.xml": cr.FetchResult(
            "https://foo.de/sitemap.xml", 200, "application/xml", SITEMAP
        ),
    }
    for path, body in {
        "/ueber-uns": "Wir sind ein Familienunternehmen seit 1985.",
        "/produkte": "Medical Panel PCs und Wagen.",
        "/leistungen/wartung": "STK und MTK für alle Hersteller.",
        "/referenzen": "Klinikum Musterstadt.",
        "/karriere": "Wir suchen Servicetechniker.",
        "/karriere/job-1": "Servicetechniker m/w/d.",
        "/aktuelles": "News aus 2026.",
        "/intern/geheim": "SECRET",
        "/zertifikate": "DIN EN ISO 13485:2016 zertifiziert.",
        "/auftragsfertigung": "Wir fertigen für OEM Kunden.",
        "/impressum": "Foo GmbH, Geschäftsführer Max Muster, HRB 1234.",
    }.items():
        url = f"https://foo.de{path}"
        s[url] = cr.FetchResult(url, 200, HTML_CT, page(body))
    s.update(overrides or {})
    return s


def fake_fetch(
    pages: dict[str, cr.FetchResult], log: list[str] | None = None
) -> cr.FetchFn:
    def fetch(url: str) -> cr.FetchResult:
        if log is not None:
            log.append(url)
        return pages.get(url) or cr.FetchResult(url, 404, HTML_CT, error="http_404")

    return fetch


def no_sleep(_s: float) -> None:
    return None


# ---------------------------------------------------------------------------
# URL ranking and skip rules
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url,anchor,bucket",
    [
        ("https://foo.de/ueber-uns", "", "about"),
        ("https://foo.de/%C3%BCber-uns", "", "about"),
        ("https://foo.de/unternehmen/team", "", "about"),
        ("https://foo.de/leistungen/wartung", "", "device_service"),
        ("https://foo.de/service", "", "device_service"),
        ("https://foo.de/services", "", "services"),
        ("https://foo.de/dienstleistungen.html", "", "services"),
        ("https://foo.de/produkte/medical-pc-xyz", "", "products"),
        ("https://foo.de/impressum", "", "impressum"),
        ("https://foo.de/datenschutzerklaerung", "", "datenschutz"),
        ("https://foo.de/karriere", "", "jobs"),
        ("https://foo.de/referenzen", "", "references"),
        ("https://foo.de/auftragsfertigung", "", "manufacturing"),
        ("https://foo.de/oem", "", "manufacturing"),
        ("https://foo.de/qualitaet", "", "certifications"),
        ("https://foo.de/standorte", "", "locations"),
        ("https://foo.de/hersteller", "", "partners"),
        ("https://foo.de/seite-12", "Über uns", "about"),
        (
            "https://foo.de/seite-13",
            "Sicherheitstechnische Kontrollen",
            "device_service",
        ),
        ("https://foo.de/kontakt", "Kontakt", "other"),
        ("https://foo.de/", "", "home"),
    ],
)
def test_classify_url(url: str, anchor: str, bucket: str) -> None:
    assert cr.classify_url(url, anchor) == bucket


@pytest.mark.parametrize(
    "url,reason",
    [
        ("https://foo.de/agb", "skip_keyword"),
        ("https://foo.de/warenkorb", "skip_keyword"),
        ("https://foo.de/shop/checkout", "skip_keyword"),
        ("https://foo.de/login", "skip_keyword"),
        ("https://foo.de/cookie-richtlinie", "skip_keyword"),
        ("https://foo.de/katalog.pdf", "binary"),
        ("https://foo.de/bild.JPG", "binary"),
        ("https://foo.de/fr/produits", "foreign_language"),
        ("https://foo.de/de/produkte", None),
        ("https://foo.de/en/products", None),
        ("https://foo.de/produkte", None),
    ],
)
def test_skip_reason(url: str, reason: str | None) -> None:
    assert cr.skip_reason(url) == reason


def test_registrable_domain() -> None:
    assert cr.registrable_domain("www.foo.de") == "foo.de"
    assert cr.registrable_domain("shop.foo.co.at") == "foo.co.at"
    assert cr.registrable_domain("itris.ch") == "itris.ch"


def test_rank_candidates_caps_reserve_and_order() -> None:
    cands = [
        cr.Candidate(f"https://foo.de/karriere/job-{i}", "", "home") for i in range(5)
    ]
    cands += [cr.Candidate(f"https://foo.de/news/n{i}", "", "home") for i in range(5)]
    cands += [
        cr.Candidate(f"https://foo.de/produkte/p{i}", "", "sitemap") for i in range(6)
    ]
    cands += [cr.Candidate("https://foo.de/produkte", "Produkte", "home")]
    cands += [
        cr.Candidate("https://foo.de/impressum", "", "home"),
        cr.Candidate("https://foo.de/datenschutz", "", "home"),
    ]
    cands += [
        cr.Candidate("https://foo.de/kontakt", "", "home"),
        cr.Candidate("https://foo.de/foo-bar", "", "sitemap"),
    ]
    picked, imp, dsg = cr.rank_candidates(cands, max_pages=15)
    kinds = [c.bucket for c in picked]
    assert imp is not None and imp.url.endswith("/impressum")
    assert dsg is not None and dsg.bucket == "datenschutz"
    assert (
        kinds.count("jobs") == 1
        and kinds.count("news") == 2
        and kinds.count("products") == 3
    )
    assert (
        picked[0].url == "https://foo.de/produkte"
    )  # homepage link before sitemap URLs
    others = [c.url for c in picked if c.bucket == "other"]
    assert others == ["https://foo.de/kontakt"]  # 'other' only from homepage links
    assert len(picked) <= 15 - 2


def test_rank_candidates_respects_max_pages() -> None:
    cands = [
        cr.Candidate(f"https://foo.de/produkte/p{i}", "", "home") for i in range(3)
    ]
    cands += [
        cr.Candidate(f"https://foo.de/leistungen/l{i}", "", "home") for i in range(3)
    ]
    cands += [cr.Candidate("https://foo.de/impressum", "", "home")]
    picked, imp, _ = cr.rank_candidates(cands, max_pages=4)
    assert len(picked) == 2 and imp is not None  # home + impressum + 2


def test_extract_links_nav_footer_and_skips() -> None:
    links = dict(cr.extract_links(HOME_HTML, "https://foo.de/"))
    assert (
        "https://foo.de/ueber-uns" in links
        and links["https://foo.de/ueber-uns"] == "Über uns"
    )
    assert "https://foo.de/impressum" in links  # footer links are discovered
    assert not any(u.startswith("mailto") for u in links)


# ---------------------------------------------------------------------------
# Sitemap and robots
# ---------------------------------------------------------------------------


def test_parse_sitemap_urlset_index_and_broken() -> None:
    pages, children = cr.parse_sitemap(SITEMAP)
    assert len(pages) == 3 and children == []
    idx = """<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://foo.de/page-sitemap.xml</loc></sitemap>
      <sitemap><loc>https://foo.de/product-sitemap.xml</loc></sitemap></sitemapindex>"""
    pages, children = cr.parse_sitemap(idx)
    assert pages == [] and len(children) == 2
    broken = (
        "<urlset><url><loc>https://foo.de/a</loc></url><url><loc>https://foo.de/b</loc>"
    )
    pages, _ = cr.parse_sitemap(broken)
    assert pages == ["https://foo.de/a", "https://foo.de/b"]


def test_sitemap_index_children_are_followed() -> None:
    idx = """<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://foo.de/page-sitemap.xml</loc></sitemap></sitemapindex>"""
    child = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://foo.de/standorte</loc></url></urlset>'
    pages = site(
        {
            "https://foo.de/sitemap.xml": cr.FetchResult(
                "https://foo.de/sitemap.xml", 200, "application/xml", idx
            ),
            "https://foo.de/page-sitemap.xml": cr.FetchResult(
                "https://foo.de/page-sitemap.xml", 200, "application/xml", child
            ),
            "https://foo.de/standorte": cr.FetchResult(
                "https://foo.de/standorte",
                200,
                HTML_CT,
                page("Standorte München, Berlin."),
            ),
        }
    )
    res = cr.crawl_domain("foo.de", fake_fetch(pages), sleep=no_sleep)
    assert "https://foo.de/standorte" in {p.url for p in res.pages}


def test_crawl_respects_robots_and_skip_rules() -> None:
    log: list[str] = []
    res = cr.crawl_domain("foo.de", fake_fetch(site(), log), sleep=no_sleep)
    assert res.status == "ok"
    fetched = set(log)
    assert "https://foo.de/intern/geheim" not in fetched  # robots Disallow
    assert not any(
        u.endswith((".pdf", "/agb", "/warenkorb"))
        or "other-site.de" in u
        or "/fr/" in u
        for u in fetched
    )
    kinds = {p.url: p.page_kind for p in res.pages}
    assert kinds["https://foo.de/"] == "home"
    assert kinds["https://foo.de/impressum"] == "impressum"
    assert kinds["https://foo.de/zertifikate"] == "certifications"  # from the sitemap
    assert kinds["https://foo.de/auftragsfertigung"] == "manufacturing"
    assert sum(1 for k in kinds.values() if k == "jobs") == 1
    dsg = [p for p in res.pages if p.page_kind == "datenschutz"]
    assert len(dsg) == 1 and dsg[0].text is None  # kind stored, text never
    assert "https://foo.de/datenschutz" not in fetched
    assert all("SECRET" not in (p.text or "") for p in res.pages)


def test_robots_disallow_all_stops_domain() -> None:
    pages = site(
        {
            "https://foo.de/robots.txt": cr.FetchResult(
                "https://foo.de/robots.txt",
                200,
                "text/plain",
                "User-agent: *\nDisallow: /\n",
            )
        }
    )
    for v in ("https://www.foo.de", "http://foo.de", "http://www.foo.de"):
        pages[f"{v}/robots.txt"] = cr.FetchResult(
            f"{v}/robots.txt", 200, "text/plain", "User-agent: *\nDisallow: /\n"
        )
    log: list[str] = []
    res = cr.crawl_domain("foo.de", fake_fetch(pages, log), sleep=no_sleep)
    assert res.status == "failed" and res.error == "robots_disallowed"
    assert all(u.endswith("/robots.txt") for u in log)


def test_robots_specific_agent_block() -> None:
    robots = "User-agent: RepuroResearchBot\nDisallow: /\n\nUser-agent: *\nDisallow:\n"
    rp = cr.parse_robots(robots)
    assert not rp.can_fetch(cr.ROBOTS_AGENT, "https://foo.de/x")
    assert cr.parse_robots("User-agent: *\nDisallow: /intern/\n").can_fetch(
        cr.ROBOTS_AGENT, "https://foo.de/produkte"
    )


def test_robots_404_allows_and_5xx_disallows() -> None:
    no_robots = site()
    del no_robots["https://foo.de/robots.txt"]
    res = cr.crawl_domain("foo.de", fake_fetch(no_robots), sleep=no_sleep)
    assert res.status == "ok"
    err = {
        "https://foo.de/robots.txt": cr.FetchResult(
            "https://foo.de/robots.txt", 503, "text/html", error="http_503"
        )
    }
    for v in ("https://www.foo.de", "http://foo.de", "http://www.foo.de"):
        err[f"{v}/robots.txt"] = cr.FetchResult(
            f"{v}/robots.txt", 503, "text/html", error="http_503"
        )
    res = cr.crawl_domain("foo.de", fake_fetch(site(err)), sleep=no_sleep)
    assert res.error == "robots_disallowed"


def test_dns_failure_is_reported() -> None:
    def fetch(url: str) -> cr.FetchResult:
        return cr.FetchResult(url, None, error="dns")

    res = cr.crawl_domain("gone.de", fetch, sleep=no_sleep)
    assert res.status == "failed" and res.error == "dns"


def test_redirect_to_www_records_final_domain_and_keeps_same_site() -> None:
    pages = site()
    pages["https://foo.de/"] = cr.FetchResult(
        "https://www.foo.de/",
        200,
        HTML_CT,
        HOME_HTML.replace('href="/', 'href="https://www.foo.de/'),
    )
    pages["https://www.foo.de/robots.txt"] = cr.FetchResult(
        "https://www.foo.de/robots.txt", 200, "text/plain", "User-agent: *\nDisallow:\n"
    )
    for k in list(pages):
        if k.startswith("https://foo.de/") and k not in (
            "https://foo.de/",
            "https://foo.de/robots.txt",
        ):
            nk = k.replace("https://foo.de/", "https://www.foo.de/")
            pages[nk] = cr.FetchResult(nk, 200, pages[k].content_type, pages[k].text)
    res = cr.crawl_domain("foo.de", fake_fetch(pages), sleep=no_sleep)
    assert res.final_domain == "foo.de" and res.status == "ok"
    assert any(p.url == "https://www.foo.de/ueber-uns" for p in res.pages)


# ---------------------------------------------------------------------------
# Char caps, dedupe, decode
# ---------------------------------------------------------------------------


def test_char_caps_per_page_and_domain() -> None:
    big = page("wort " * 20000)
    pages = site(
        {
            u: cr.FetchResult(u, 200, HTML_CT, big)
            for u in (
                "https://foo.de/ueber-uns",
                "https://foo.de/produkte",
                "https://foo.de/referenzen",
            )
        }
    )
    cfg = cr.CrawlConfig(page_max_chars=1000, domain_max_chars=2500)
    res = cr.crawl_domain("foo.de", fake_fetch(pages), cfg, sleep=no_sleep)
    assert all(p.text_chars <= 1000 for p in res.pages)
    assert res.chars_saved <= 2500


def test_duplicate_pages_dropped_by_content_hash() -> None:
    same = page("Gleicher Text auf jeder Seite, soft 404.")
    pages = site(
        {
            u: cr.FetchResult(u, 200, HTML_CT, same)
            for u in ("https://foo.de/produkte", "https://foo.de/referenzen")
        }
    )
    res = cr.crawl_domain("foo.de", fake_fetch(pages), sleep=no_sleep)
    hashes = [p.content_hash for p in res.pages if p.text]
    assert len(hashes) == len(set(hashes))


def test_decode_body_latin1_and_mojibake_guard() -> None:
    raw = "<html><body>Geschäftsführer Müller, Straße</body></html>".encode(
        "iso-8859-1"
    )
    txt = cr.decode_body(raw, "text/html")
    assert txt is not None and "Geschäftsführer" in txt
    assert cr.decode_body(bytes(range(128, 256)) * 50, "text/html") is None
    utf = "<html><body>Über uns – Qualität</body></html>".encode("utf-8")
    # a wrong latin-1 header must not turn valid UTF-8 into mojibake
    assert "Über uns" in (cr.decode_body(utf, "text/html; charset=iso-8859-1") or "")


def test_crawl_cmd_resume_and_dry_run(tmp_path: Path) -> None:
    rdb_path = tmp_path / "research.db"
    stats = cr.crawl_cmd(domains=["foo.de"], dry_run=True, research_db=rdb_path)
    assert stats["to_crawl"] == 1 and not rdb_path.exists()
    factory = lambda: fake_fetch(site())  # noqa: E731
    stats = cr.crawl_cmd(
        domains=["foo.de", "x.wlw"],
        workers=2,
        research_db=rdb_path,
        fetcher_factory=factory,
        sleep=no_sleep,
    )
    assert stats["crawled_ok"] == 1 and stats["skipped_wlw"] == 1
    stats = cr.crawl_cmd(
        domains=["foo.de"], research_db=rdb_path, fetcher_factory=factory, sleep=no_sleep
    )
    assert stats["resumed_skip"] == 1 and stats["to_crawl"] == 0
    with sqlite3.connect(rdb_path) as c:
        n_pages = c.execute(
            "SELECT count(*) FROM pages WHERE domain='foo.de'"
        ).fetchone()[0]
    stats = cr.crawl_cmd(
        domains=["foo.de"], refresh=True, research_db=rdb_path, fetcher_factory=factory, sleep=no_sleep
    )
    with sqlite3.connect(rdb_path) as c:
        assert (
            c.execute("SELECT count(*) FROM pages WHERE domain='foo.de'").fetchone()[0]
            == n_pages
        )  # replaced, not doubled
        assert c.execute("SELECT count(*) FROM crawl_runs").fetchone()[0] == 2


def test_normalize_domain_and_wlw() -> None:
    assert rdb.normalize_domain("https://www.Foo.de/x?y") == "foo.de"
    assert rdb.normalize_domain("info@moeller.de") == "moeller.de"
    assert not rdb.is_real_website("abc-123.wlw")
    assert rdb.is_real_website("itris-medical.ch")


# ---------------------------------------------------------------------------
# Extraction input and JSON
# ---------------------------------------------------------------------------


def test_build_input_order_cap_and_impressum_last() -> None:
    pages = [
        ex.PageText("https://foo.de/impressum", "impressum", "I" * 5000),
        ex.PageText("https://foo.de/karriere", "jobs", "J" * 300),
        ex.PageText("https://foo.de/", "home", "H" * 30000),
        ex.PageText("https://foo.de/datenschutz", "datenschutz", "D" * 100),
        ex.PageText("https://foo.de/ueber-uns", "about", "A" * 200),
        ex.PageText("https://foo.de/referenzen", "references", "R" * 400),
    ]
    text, used = ex.build_input(pages, max_chars=6000, impressum_max=500)
    heads = [line for line in text.splitlines() if line.startswith("### ")]
    assert [h.split()[1] for h in heads] == [
        "home",
        "about",
        "references",
        "jobs",
        "impressum",
    ]
    assert used == 5 and len(text) <= 6000
    assert (
        "A" * 200 in text and "R" * 400 in text and "J" * 300 in text
    )  # short pages kept whole
    assert "I" * 500 in text and "I" * 501 not in text  # impressum capped
    assert "datenschutz" not in text and "D" * 100 not in text


def test_build_input_empty() -> None:
    assert ex.build_input([]) == ("", 0)


GOOD = {
    "text_quality": "ok",
    "company_name": "Foo GmbH",
    "summary_en": "Foo services medical devices.",
    "activities": [
        {
            "activity": "multi_vendor_device_service",
            "level": "main",
            "evidence_quote": "STK und MTK für alle Hersteller.",
            "evidence_url": "https://foo.de/leistungen/wartung",
        },
        {
            "activity": "made_up_activity",
            "level": "main",
            "evidence_quote": "x",
            "evidence_url": None,
        },
        {
            "activity": "safety_checks",
            "level": "minor",
            "evidence_quote": "STK und MTK",
            "evidence_url": None,
        },
        {
            "activity": "safety_checks",
            "level": "secondary",
            "evidence_quote": "STK und MTK für alle",
            "evidence_url": None,
        },
        {
            "activity": "distribution_third_party_devices",
            "level": "weird",
            "evidence_quote": " ".join(["wort"] * 40),
            "evidence_url": None,
        },
    ],
    "cdmo_detail": None,
    "customer_segments": [
        {"segment": "hospital", "level": "main", "evidence_quote": "Klinikum"},
        {"segment": "martians", "level": "main", "evidence_quote": "x"},
    ],
    "brands_distributed": ["Dräger", None, ""],
    "oem_customers_named": [],
    "references_named": ["Klinikum Musterstadt"],
    "certifications": ["ISO 13485"],
    "employees_stated": {"value": "45", "evidence_quote": "45 Mitarbeiter"},
    "founded_year": "1985",
    "locations": ["München"],
    "regions_served": ["Bayern"],
    "ownership_hints": {
        "family_or_owner_managed": {
            "value": True,
            "evidence_quote": "Familienunternehmen",
        },
        "group_or_parent_name": None,
        "pe_or_investor_name": {"value": "", "evidence_quote": None},
        "succession_hint": None,
    },
    "confidence": "high",
}


def test_parse_json_good_fenced_prose_and_broken() -> None:
    raw = json.dumps(GOOD, ensure_ascii=False)
    assert ex.parse_json_answer(raw)["company_name"] == "Foo GmbH"
    assert ex.parse_json_answer(f"```json\n{raw}\n```")["company_name"] == "Foo GmbH"
    assert (
        ex.parse_json_answer(f"Here is the JSON:\n{raw}\nDone.")["company_name"]
        == "Foo GmbH"
    )
    with pytest.raises(ex.ExtractParseError):
        ex.parse_json_answer('{"text_quality": "ok", "activities": [')
    with pytest.raises(ex.ExtractParseError):
        ex.parse_json_answer("Sorry, I cannot help.")


def test_validate_vocabulary_quotes_and_dedupe() -> None:
    src = "Foo GmbH. STK und MTK für alle Hersteller. Klinikum Musterstadt."
    e = ex.validate(GOOD, src)
    names = [a["activity"] for a in e.activities]
    assert "made_up_activity" not in names and "made_up_activity" in e.dropped
    assert names.count("safety_checks") == 1
    sc = next(a for a in e.activities if a["activity"] == "safety_checks")
    assert sc["level"] == "secondary"  # strongest level kept
    dist = next(
        a for a in e.activities if a["activity"] == "distribution_third_party_devices"
    )
    assert dist["level"] == "minor" and len(dist["evidence_quote"].split()) == 25
    mv = next(a for a in e.activities if a["activity"] == "multi_vendor_device_service")
    assert mv["quote_verified"] == 1 and dist["quote_verified"] == 0
    assert [s["segment"] for s in e.data["customer_segments"]] == ["hospital"]
    assert e.data["brands_distributed"] == ["Dräger"]
    assert e.data["founded_year"] == 1985
    assert e.data["ownership_hints"]["family_or_owner_managed"]["value"] is True
    assert e.data["ownership_hints"]["pe_or_investor_name"] is None


def _pages() -> list[ex.PageText]:
    return [
        ex.PageText(
            "https://foo.de/", "home", "Foo GmbH. STK und MTK für alle Hersteller."
        )
    ]


def test_extract_domain_retry_then_ok() -> None:
    answers = iter(["not json at all", json.dumps(GOOD)])
    calls: list[str] = []

    def cli(prompt: str, model: str) -> str:
        calls.append(model)
        return next(answers)

    r = ex.extract_domain("foo.de", _pages(), "haiku", cli=cli)
    assert r.error == "" and r.attempts == 2 and len(calls) == 2
    assert r.extraction is not None and r.extraction.data["company_name"] == "Foo GmbH"


def test_extract_domain_two_failures_store_error() -> None:
    r = ex.extract_domain("foo.de", _pages(), "haiku", cli=lambda p, m: "{broken")
    assert r.error.startswith("json") and r.attempts == 2 and r.extraction is None


def test_extract_domain_cli_error_retried_and_auth_raises() -> None:
    def boom(p: str, m: str) -> str:
        raise RuntimeError("exit 1")

    r = ex.extract_domain("foo.de", _pages(), "haiku", cli=boom)
    assert r.error.startswith("cli") and r.attempts == 2

    def auth(p: str, m: str) -> str:
        raise ex.CliAuthError("OAuth session expired")

    with pytest.raises(ex.CliAuthError):
        ex.extract_domain("foo.de", _pages(), "haiku", cli=auth)


def test_prompt_contains_vocabulary_and_input() -> None:
    p = ex.build_prompt("foo.de", "### home https://foo.de/\nText")
    for k in ex.ACTIVITIES:
        assert k in p
    assert "VERBATIM" in p and "### home https://foo.de/" in p


def test_extract_cmd_flattens_activities(tmp_path: Path) -> None:
    rdb_path = tmp_path / "research.db"
    cr.crawl_cmd(
        domains=["foo.de"],
        research_db=rdb_path,
        fetcher_factory=lambda: fake_fetch(site()),
        sleep=no_sleep,
    )
    assert ex.extract_cmd(dry_run=True, research_db=rdb_path)["to_extract"] == 1
    stats = ex.extract_cmd(
        research_db=rdb_path, cli=lambda p, m: json.dumps(GOOD), workers=2
    )
    assert stats["extracted_ok"] == 1 and stats["errors"] == 0
    with sqlite3.connect(rdb_path) as c:
        rows = c.execute(
            "SELECT activity, level FROM activities WHERE domain='foo.de' ORDER BY activity"
        ).fetchall()
        prof = c.execute(
            "SELECT model, prompt_version, error, raw_json FROM profiles"
        ).fetchone()
    assert ("multi_vendor_device_service", "main") in rows and len(rows) == 3
    assert prof[0] == "haiku" and prof[1] == ex.PROMPT_VERSION and prof[2] is None
    assert json.loads(prof[3])["company_name"] == "Foo GmbH"
    # resume: same prompt_version is skipped, refresh re-extracts without duplicating activities
    assert (
        ex.extract_cmd(research_db=rdb_path, cli=lambda p, m: json.dumps(GOOD))[
            "to_extract"
        ]
        == 0
    )
    ex.extract_cmd(
        research_db=rdb_path, cli=lambda p, m: json.dumps(GOOD), refresh=True
    )
    with sqlite3.connect(rdb_path) as c:
        assert c.execute("SELECT count(*) FROM activities").fetchone()[0] == 3


# ---------------------------------------------------------------------------
# Avenue mapping
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def mapping() -> av.Mapping:
    return av.load_mapping()


def A(name: str, level: str = "main") -> dict:
    return {"activity": name, "level": level}


def test_avenue_basic_and_minor_ignored(mapping: av.Mapping) -> None:
    r = av.map_activities(
        [A("hospital_it_services"), A("distribution_third_party_devices", "minor")],
        [],
        mapping,
    )
    assert r.primary == "HOSP_IT" and set(r.avenues) == {"HOSP_IT"} and not r.itris_like


def test_avenue_tie_uses_order(mapping: av.Mapping) -> None:
    r = av.map_activities(
        [A("distribution_third_party_devices"), A("safety_checks")], [], mapping
    )
    assert r.primary == "DEV_SERVICE"  # DEV_SERVICE before DEV_SALES in the order
    assert r.combo_count == 2 and r.itris_like


def test_avenue_itris_like_needs_two_combo_avenues(mapping: av.Mapping) -> None:
    r = av.map_activities(
        [
            A("medical_it_hardware"),
            A("contract_manufacturing_for_oems", "secondary"),
            A("clinic_infrastructure", "secondary"),
        ],
        [],
        mapping,
    )
    assert r.primary == "MED_IT_HW" and r.combo_count == 1 and not r.itris_like
    r = av.map_activities(
        [
            A("medical_it_hardware"),
            A("hospital_it_services", "secondary"),
            A("multi_vendor_device_service", "secondary"),
        ],
        [],
        mapping,
    )
    assert r.combo_count == 3 and r.itris_like


def test_oem_authorised_service_counts_secondary_only(mapping: av.Mapping) -> None:
    r = av.map_activities([A("oem_authorised_service", "main")], [], mapping)
    assert r.avenues == {"DEV_SERVICE": "secondary"} and r.primary == "DEV_SERVICE"
    r = av.map_activities(
        [A("oem_authorised_service", "main"), A("distribution_third_party_devices")],
        [],
        mapping,
    )
    assert r.primary == "DEV_SALES" and r.avenues["DEV_SERVICE"] == "secondary"


def test_cdmo_via_oem_supply_needs_medtech_oem_segment(mapping: av.Mapping) -> None:
    acts = [A("oem_odm_supply")]
    assert av.map_activities(acts, [], mapping).primary == "OUT"
    seg = [{"segment": "medtech_oem", "level": "main"}]
    assert av.map_activities(acts, seg, mapping).primary == "CDMO"
    assert (
        av.map_activities([A("contract_manufacturing_for_oems")], [], mapping).primary
        == "CDMO"
    )


def test_own_brand_main_is_out_even_with_secondary_avenue(mapping: av.Mapping) -> None:
    r = av.map_activities(
        [
            A("own_brand_medical_devices"),
            A("distribution_third_party_devices", "secondary"),
        ],
        [],
        mapping,
    )
    assert r.primary == "OUT" and "DEV_SALES" in r.avenues


def test_no_main_falls_back_to_secondary_and_empty_is_out(mapping: av.Mapping) -> None:
    r = av.map_activities(
        [
            A("lab_equipment_or_services", "secondary"),
            A("clinic_infrastructure", "secondary"),
        ],
        [],
        mapping,
    )
    assert r.primary == "CLINIC_INFRA"
    assert av.map_activities([], [], mapping).primary == "OUT"
    rows = av.avenue_rows("x.de", "m40-v1", av.map_activities([], [], mapping), mapping)
    assert rows == [("x.de", mapping.version, "m40-v1", "OUT", None, 1, 0, 0, 0)]


def test_avenues_cmd_writes_rows(tmp_path: Path) -> None:
    rdb_path = tmp_path / "research.db"
    cr.crawl_cmd(
        domains=["foo.de"],
        research_db=rdb_path,
        fetcher_factory=lambda: fake_fetch(site()),
        sleep=no_sleep,
    )
    ex.extract_cmd(research_db=rdb_path, cli=lambda p, m: json.dumps(GOOD))
    assert av.avenues_cmd(dry_run=True, research_db=rdb_path)["primary"] == {
        "DEV_SERVICE": 1
    }
    with sqlite3.connect(rdb_path) as c:
        assert c.execute("SELECT count(*) FROM avenues").fetchone()[0] == 0
    av.avenues_cmd(research_db=rdb_path)
    av.avenues_cmd(research_db=rdb_path)  # idempotent
    with sqlite3.connect(rdb_path) as c:
        rows = c.execute(
            "SELECT avenue, level, primary_flag, itris_like FROM avenues"
        ).fetchall()
    assert rows == [("DEV_SERVICE", "main", 1, 0)]


def test_html_to_text_drops_chrome_keeps_main_and_title() -> None:
    html = (
        "<html><head><title>Foo GmbH</title><meta name='description' content='Medizintechnik Service'></head>"
        "<body><header><nav>Menü Startseite Kontakt</nav></header><div>Wir warten Geräte aller Hersteller.</div>"
        "<footer>Copyright Foo</footer><script>var x=1;</script></body></html>"
    )
    t = cr.html_to_text(html)
    assert t.startswith("Foo GmbH | Medizintechnik Service")
    assert "Wir warten Geräte aller Hersteller." in t
    assert "Menü" not in t and "Copyright" not in t and "var x" not in t


def test_html_to_text_broken_markup_main_inside_header() -> None:
    body = "Technologiepartner für Auftragsentwicklung und Auftragsfertigung. " * 5
    html = f"<html><body><header><nav>Menü</nav><ul><li><main>{body}</main></li></ul></header></body></html>"
    assert "Auftragsfertigung" in cr.html_to_text(html)


def test_section_segment_beats_last_segment() -> None:
    assert cr.classify_url("https://foo.de/job/quality-assurance-manager") == "jobs"
    assert cr.classify_url("https://foo.de/news/neue-iso-zertifizierung") == "news"
    assert cr.skip_reason("https://foo.de/en/service-roadmap__trashed") == "skip_keyword"
