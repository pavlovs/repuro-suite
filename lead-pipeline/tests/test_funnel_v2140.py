"""Roman's second look at live v2.1.39 (v2.1.40, dashboard v2.1.56, 12.12.2026): in-site links of the proxied
copy never point at http:// when the page is https (mixed content blocked the Impressum click on dengg-med.at);
the line under the stage tabs is the Phase 1 link only; the firm panel without helper prose."""

from __future__ import annotations

from pathlib import Path

from src.pipeline import site_frame as sf
import re

from src.pipeline.dashboard import _proxy_prefix

TPL = Path(__file__).resolve().parents[1] / "src" / "pipeline" / "templates" / "dashboard_v2.html"


def test_proxy_prefix_follows_the_page_scheme() -> None:
    # Fly ends TLS before Caddy: X-Forwarded-Proto says http, Fly-Forwarded-Proto says https
    assert _proxy_prefix({"Host": "repuro-suite.fly.dev", "X-Forwarded-Proto": "http", "Fly-Forwarded-Proto": "https"}) == "https://repuro-suite.fly.dev/api/site-proxy"
    assert _proxy_prefix({"Host": "repuro-suite.fly.dev", "X-Forwarded-Proto": "https"}) == "https://repuro-suite.fly.dev/api/site-proxy"
    # a plain http page (local preview): http, with the scheme spelled out. The copy carries the firm's
    # <base href>, so a scheme-relative "//host" link would resolve against the firm site's scheme
    # (https://127.0.0.1 locally, http://repuro-suite.fly.dev for an http firm site on Fly)
    assert _proxy_prefix({"Host": "repuro-suite.fly.dev", "X-Forwarded-Proto": "http"}) == "http://repuro-suite.fly.dev/api/site-proxy"
    assert _proxy_prefix({"Host": "127.0.0.1:8097"}) == "http://127.0.0.1:8097/api/site-proxy"
    for h in ({"Host": "x", "X-Forwarded-Proto": "http"}, {"Host": "x"}, {"Host": "x", "Fly-Forwarded-Proto": "https"}):
        assert not _proxy_prefix(h).startswith("//")


def test_rewritten_links_never_start_with_http_on_an_https_page() -> None:
    prefix = _proxy_prefix({"Host": "repuro-suite.fly.dev", "X-Forwarded-Proto": "http", "Fly-Forwarded-Proto": "https"})
    html = sf.proxy_html(sf.SiteFetch("proxy", "https://dengg-med.at/", "", html='<a href="/impressum">Impressum</a><a href="https://other.com/">O</a>'), "dengg-med.at", prefix)
    assert 'href="https://repuro-suite.fly.dev/api/site-proxy?domain=dengg-med.at&amp;url=https%3A%2F%2Fdengg-med.at%2Fimpressum"' in html
    assert 'href="http://' not in html.replace('href="http://other.com', "")
    # an http firm site on Fly: the link still carries the page's https, never the site's http
    site = sf.proxy_html(sf.SiteFetch("proxy", "http://huecker-gmbh.de/", "", html='<a href="/impressum.html">Impressum</a>'), "huecker-gmbh.de", prefix)
    anchors = re.findall(r'<a [^>]*href="([^"]*)"', site)
    assert anchors and all(a.startswith("https://repuro-suite.fly.dev/api/site-proxy?domain=huecker-gmbh.de") for a in anchors), anchors


def test_total_line_is_the_phase1_link_only() -> None:
    tpl = TPL.read_text(encoding="utf-8")
    assert "' firm' + (all === 1 ? '' : 's')" not in tpl  # no "1,850 firms" (Roman 12.12: no decorative text)
    assert "tot.innerHTML = p1 ? '<button type=\"button\" class=\"filter-link\" id=\"pf-p1top\">' + p1.toLocaleString('en') + ' approached in Phase 1</button>' : '';" in tpl
    assert "p2Ui.p1Open = true; if (pf.stage !== 'longlist')" in tpl  # the link opens the Phase 1 list under the Longlist
