"""M40 review fixes (03.12.2026): impressum reserve, offsite redirects, robots decoding, CLI argv,
auth cancel, failed refresh, avenue cleanup, it_services_general switch, main_flag. No network,
no CLI calls."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import time
from pathlib import Path

import httpx
import pytest

from src.research import avenues as av
from src.research import crawl as cr
from src.research import extract as ex
from tests.test_m40_research import (
    GOOD,
    HOME_HTML,
    HTML_CT,
    fake_fetch,
    no_sleep,
    page,
    site,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def mapping() -> av.Mapping:
    return av.load_mapping()


def A(name: str, level: str = "main") -> dict:
    return {"activity": name, "level": level}


# ---------------------------------------------------------------------------
# Crawl
# ---------------------------------------------------------------------------


def test_impressum_survives_domain_cap_with_default_caps() -> None:
    """review 1: 6+ pages of 20k fill the 120k cap; the impressum must still be stored."""
    words = "Medizintechnik Service " * 2000  # > 20,000 chars of visible text
    urls = (
        "https://foo.de/ueber-uns",
        "https://foo.de/produkte",
        "https://foo.de/leistungen/wartung",
        "https://foo.de/referenzen",
        "https://foo.de/zertifikate",
        "https://foo.de/auftragsfertigung",
    )
    pages = site(
        {
            u: cr.FetchResult(u, 200, HTML_CT, page(f"{i} {words}"))
            for i, u in enumerate(urls)
        }
    )
    pages["https://foo.de/"] = cr.FetchResult(
        "https://foo.de/", 200, HTML_CT, HOME_HTML.replace("</main>", words + "</main>")
    )
    res = cr.crawl_domain("foo.de", fake_fetch(pages), sleep=no_sleep)
    kinds = {p.page_kind: p for p in res.pages}
    assert "impressum" in kinds and "HRB 1234" in (kinds["impressum"].text or "")
    assert res.chars_saved <= cr.CrawlConfig().domain_max_chars


def _redirect_site(final_host: str) -> dict[str, cr.FetchResult]:
    pages = site()
    html = HOME_HTML.replace('href="/', f'href="https://{final_host}/')
    pages["https://foo.de/"] = cr.FetchResult(
        f"https://{final_host}/", 200, HTML_CT, html
    )
    pages[f"https://{final_host}/robots.txt"] = cr.FetchResult(
        f"https://{final_host}/robots.txt",
        200,
        "text/plain",
        "User-agent: *\nDisallow:\n",
    )
    pages[f"https://{final_host}/ueber-uns"] = cr.FetchResult(
        f"https://{final_host}/ueber-uns", 200, HTML_CT, page("Über uns Text")
    )
    return pages


def test_offsite_redirect_stops_and_keeps_final_domain() -> None:
    res = cr.crawl_domain(
        "foo.de", fake_fetch(_redirect_site("buyer-group.com")), sleep=no_sleep
    )
    assert res.status == "failed" and res.error == "redirect_offsite"
    assert res.final_domain == "buyer-group.com" and res.pages == []


def test_same_brand_other_tld_is_crawled_and_flagged() -> None:
    res = cr.crawl_domain(
        "foo.de", fake_fetch(_redirect_site("www.foo.com")), sleep=no_sleep
    )
    assert (
        res.status == "ok"
        and res.error == "redirect_tld"
        and res.final_domain == "foo.com"
    )
    assert any(p.url == "https://www.foo.com/ueber-uns" for p in res.pages)
    assert cr.same_brand("www.meierhofer.com", "meierhofer.de")
    assert not cr.same_brand("a.de", "b.de")


def test_offsite_redirect_drops_old_pages(tmp_path: Path) -> None:
    rdb_path = tmp_path / "research.db"
    cr.crawl_cmd(
        domains=["foo.de"],
        research_db=rdb_path,
        fetcher_factory=lambda: fake_fetch(site()),
        sleep=no_sleep,
    )
    cr.crawl_cmd(
        domains=["foo.de"],
        refresh=True,
        research_db=rdb_path,
        fetcher_factory=lambda: fake_fetch(_redirect_site("buyer-group.com")),
        sleep=no_sleep,
    )
    with sqlite3.connect(rdb_path) as c:
        assert c.execute("SELECT count(*) FROM pages").fetchone()[0] == 0
        last = c.execute(
            "SELECT error, final_domain FROM crawl_runs ORDER BY id DESC"
        ).fetchone()
    assert last == ("redirect_offsite", "buyer-group.com")


def _all_robots(pages: dict[str, cr.FetchResult], make) -> dict[str, cr.FetchResult]:  # type: ignore[no-untyped-def]
    for v in (
        "https://foo.de",
        "https://www.foo.de",
        "http://foo.de",
        "http://www.foo.de",
    ):
        pages[f"{v}/robots.txt"] = make(f"{v}/robots.txt")
    return pages


def test_robots_undecodable_body_is_still_parsed() -> None:
    """review 5: a 2xx robots.txt the HTML decoder rejects must not fail open."""
    raw = b"User-agent: *\nDisallow: /\n# " + bytes(range(128, 256)) * 40
    pages = _all_robots(
        site(),
        lambda u: cr.FetchResult(u, 200, "text/plain", None, error="mojibake", raw=raw),
    )
    assert (
        cr.crawl_domain("foo.de", fake_fetch(pages), sleep=no_sleep).error
        == "robots_disallowed"
    )


@pytest.mark.parametrize("code", [401, 403])
def test_robots_401_403_disallow_all(code: int) -> None:
    pages = _all_robots(
        site(), lambda u: cr.FetchResult(u, code, "text/html", error=f"http_{code}")
    )
    assert (
        cr.crawl_domain("foo.de", fake_fetch(pages), sleep=no_sleep).error
        == "robots_disallowed"
    )


def test_redirect_into_disallowed_path_not_stored() -> None:
    """review 6: /produkte redirects to /intern/... which robots disallows."""
    pages = site(
        {
            "https://foo.de/produkte": cr.FetchResult(
                "https://foo.de/intern/produkte", 200, HTML_CT, page("SECRET PRODUCTS")
            )
        }
    )
    res = cr.crawl_domain("foo.de", fake_fetch(pages), sleep=no_sleep)
    assert all("SECRET" not in (p.text or "") for p in res.pages)


def test_skip_keywords_match_whole_tokens() -> None:
    assert cr.skip_reason("https://foo.de/standort-kassel") is None
    assert cr.skip_reason("https://foo.de/kasse") == "skip_keyword"


def test_http_fetcher_caps_body() -> None:
    big = b"<html><body>" + b"a" * (cr.MAX_BODY_BYTES + 100_000) + b"</body></html>"
    transport = httpx.MockTransport(
        lambda req: httpx.Response(
            200, headers={"content-type": "text/html"}, content=big
        )
    )
    f = cr.HttpFetcher()
    f._client = httpx.Client(transport=transport)
    r = f("https://foo.de/")
    assert r.status == 200 and len(r.raw) == cr.MAX_BODY_BYTES
    f.close()


# ---------------------------------------------------------------------------
# Extract
# ---------------------------------------------------------------------------


class FakePopen:
    """Stands in for subprocess.Popen in call_cli tests (never starts a process)."""

    instances: list["FakePopen"] = []
    script: list = []  # per communicate() call: (stdout, stderr) or an exception to raise

    def __init__(self, argv, **kw):  # type: ignore[no-untyped-def]
        self.argv, self.kw, self.pid, self.returncode = argv, kw, 4242, 0
        self.inputs: list = []
        self.killed = False
        FakePopen.instances.append(self)

    def communicate(self, input=None, timeout=None):  # type: ignore[no-untyped-def]
        self.inputs.append((input, timeout))
        step = FakePopen.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        out, err, rc = step
        self.returncode = rc
        return out, err

    def kill(self) -> None:
        self.killed = True


@pytest.fixture
def fake_popen(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    FakePopen.instances, FakePopen.script = [], []
    monkeypatch.setattr(ex.subprocess, "Popen", FakePopen)
    calls: list = []
    monkeypatch.setattr(ex.subprocess, "run", lambda argv, **kw: calls.append(argv) or subprocess.CompletedProcess(argv, 0, "", ""))
    return calls


def test_call_cli_argv_cwd_and_env(monkeypatch: pytest.MonkeyPatch, fake_popen) -> None:  # type: ignore[no-untyped-def]
    FakePopen.script = [('{"ok": 1}', "", 0)]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-used")
    assert ex.call_cli("PROMPT", "haiku") == '{"ok": 1}'
    proc = FakePopen.instances[0]
    argv = proc.argv
    assert argv[1:6] == ["-p", "--output-format", "text", "--model", "haiku"]
    assert "--strict-mcp-config" in argv and "--no-session-persistence" in argv
    assert argv[argv.index("--tools") + 1] == "" and argv[argv.index("--setting-sources") + 1] == ""
    assert proc.kw["cwd"] == ex._OEM_CLI_CWD and proc.inputs[0][0] == "PROMPT"
    assert "ANTHROPIC_API_KEY" not in proc.kw["env"]


@pytest.mark.parametrize(
    "out,err,rc",
    [
        ("Failed to authenticate: OAuth session expired", "", 1),  # auth on stdout
        ("", "API Error: authentication_error", 1),  # auth on stderr
        ("", "Claude usage limit reached. Your limit will reset at 5pm", 1),
        ("Rate limit exceeded, retry later", "", 1),
        ("Claude AI usage limit reached|1733260800", "", 0),  # exit 0 but only a limit notice
        ("", "API Error: 529 overloaded_error Overloaded", 1),
    ],
)
def test_call_cli_fatal_hints(fake_popen, out: str, err: str, rc: int) -> None:  # type: ignore[no-untyped-def]
    FakePopen.script = [(out, err, rc)]
    with pytest.raises(ex.CliAuthError):
        ex.call_cli("p", "haiku")


def test_call_cli_other_error_is_not_fatal(fake_popen) -> None:  # type: ignore[no-untyped-def]
    FakePopen.script = [("", "something broke", 2)]
    with pytest.raises(RuntimeError) as e:
        ex.call_cli("p", "haiku")
    assert not isinstance(e.value, ex.CliAuthError)


def test_call_cli_timeout_kills_process_tree(fake_popen) -> None:  # type: ignore[no-untyped-def]
    FakePopen.script = [subprocess.TimeoutExpired("claude", 1), ("", "", -9)]
    with pytest.raises(subprocess.TimeoutExpired):
        ex.call_cli("p", "haiku", timeout=1)
    proc = FakePopen.instances[0]
    assert proc.killed and proc.inputs[1][1] == 10  # drained with a 10 s bound
    if ex.os.name == "nt":
        assert fake_popen == [["taskkill", "/T", "/F", "/PID", "4242"]]
        assert proc.kw["creationflags"] == subprocess.CREATE_NEW_PROCESS_GROUP


def test_extract_stops_after_consecutive_cli_failures(tmp_path: Path) -> None:
    doms = [f"d{i:02d}.de" for i in range(25)]
    rdb_path = _crawled_db(tmp_path, doms)

    def cli(prompt: str, model: str) -> str:
        raise RuntimeError("claude CLI exited 1: boom")

    stats = ex.extract_cmd(research_db=rdb_path, cli=cli, workers=1)
    assert "consecutive CLI failures" in str(stats["stop_reason"])
    # the call already running when the limit is hit still finishes; the queued rest is cancelled
    assert ex.MAX_CONSECUTIVE_CLI_FAILURES <= stats["errors"] <= ex.MAX_CONSECUTIVE_CLI_FAILURES + 4 < 25
    assert stats["retried"] == stats["errors"] and set(stats["retried_by_cause"]) == {"cli"}


def _crawled_db(tmp_path: Path, domains: list[str]) -> Path:
    """research.db with the fake foo.de site crawled under each given domain."""
    rdb_path = tmp_path / "research.db"
    base = site()

    def factory() -> cr.FetchFn:
        def fetch(url: str) -> cr.FetchResult:
            for d in domains:
                if f"//{d}/" in url:
                    r = base.get(url.replace(f"//{d}/", "//foo.de/")) or cr.FetchResult(
                        url, 404, HTML_CT, error="http_404"
                    )
                    return cr.FetchResult(
                        r.url.replace("//foo.de/", f"//{d}/"),
                        r.status,
                        r.content_type,
                        r.text,
                        r.error,
                        r.raw,
                    )
            return cr.FetchResult(url, 404, HTML_CT, error="http_404")

        return fetch

    cr.crawl_cmd(
        domains=domains,
        research_db=rdb_path,
        fetcher_factory=factory,
        sleep=no_sleep,
        workers=4,
    )
    return rdb_path


def test_extract_auth_error_returns_cleanly(tmp_path: Path) -> None:
    """review 2: auth failure with queued work cancels the rest without CancelledError."""
    doms = [f"d{i}.de" for i in range(6)]
    rdb_path = _crawled_db(tmp_path, doms)

    def cli(prompt: str, model: str) -> str:
        time.sleep(0.05)
        raise ex.CliAuthError("OAuth session expired")

    stats = ex.extract_cmd(research_db=rdb_path, cli=cli, workers=2)
    assert stats["to_extract"] == 6
    assert stats["auth_error"] and stats["extracted_ok"] == 0


def _set_profile_error(rdb_path: Path) -> None:
    with sqlite3.connect(rdb_path) as c:
        c.execute(
            "UPDATE profiles SET error = ? WHERE domain = ?", ("json: test", "foo.de")
        )


def test_failed_refresh_keeps_good_profile(tmp_path: Path) -> None:
    """review 3: a failed --refresh must not wipe a good profile, its activities or avenues."""
    rdb_path = _crawled_db(tmp_path, ["foo.de"])
    ex.extract_cmd(research_db=rdb_path, cli=lambda p, m: json.dumps(GOOD))
    av.avenues_cmd(research_db=rdb_path)
    stats = ex.extract_cmd(
        research_db=rdb_path, cli=lambda p, m: "{broken", refresh=True
    )
    assert stats["errors"] == 1
    with sqlite3.connect(rdb_path) as c:
        assert c.execute("SELECT error FROM profiles").fetchone()[0] is None
        assert c.execute("SELECT count(*) FROM activities").fetchone()[0] == 3
        assert c.execute("SELECT count(*) FROM extract_errors").fetchone()[0] == 1
    av.avenues_cmd(research_db=rdb_path)
    with sqlite3.connect(rdb_path) as c:
        assert c.execute("SELECT count(*) FROM avenues").fetchone()[0] == 1


def test_first_failure_writes_error_row_for_retry(tmp_path: Path) -> None:
    rdb_path = _crawled_db(tmp_path, ["foo.de"])
    ex.extract_cmd(research_db=rdb_path, cli=lambda p, m: "{broken")
    with sqlite3.connect(rdb_path) as c:
        assert c.execute("SELECT error FROM profiles").fetchone()[0].startswith("json")
    assert (
        ex.extract_cmd(research_db=rdb_path, dry_run=True)["to_extract"] == 1
    )  # retried by resume


def test_avenues_removes_rows_without_good_profile(tmp_path: Path) -> None:
    rdb_path = _crawled_db(tmp_path, ["foo.de"])
    ex.extract_cmd(research_db=rdb_path, cli=lambda p, m: json.dumps(GOOD))
    av.avenues_cmd(research_db=rdb_path)
    _set_profile_error(rdb_path)
    assert av.avenues_cmd(research_db=rdb_path)["stale_removed"] == 1
    with sqlite3.connect(rdb_path) as c:
        assert c.execute("SELECT count(*) FROM avenues").fetchone()[0] == 0


def test_avenues_dry_run_never_creates_db(tmp_path: Path) -> None:
    rdb_path = tmp_path / "none.db"
    assert av.avenues_cmd(dry_run=True, research_db=rdb_path)["domains"] == 0
    assert not rdb_path.exists()


def test_extract_rejects_unknown_model(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        ex.extract_cmd(model="opus", research_db=tmp_path / "x.db")


def test_impressum_quotes_not_verified_and_ignored(mapping: av.Mapping) -> None:
    text = (
        "### home https://foo.de/\nWir warten Geräte aller Hersteller.\n\n"
        "### impressum https://foo.de/impressum\nHandel mit Medizinprodukten aller Art GmbH"
    )
    obj = {
        "activities": [
            {
                "activity": "distribution_third_party_devices",
                "level": "main",
                "evidence_quote": "Handel mit Medizinprodukten aller Art",
                "evidence_url": "https://foo.de/impressum",
            },
            {
                "activity": "multi_vendor_device_service",
                "level": "main",
                "evidence_quote": "Wir warten Geräte aller Hersteller.",
                "evidence_url": "https://foo.de/",
            },
        ]
    }
    e = ex.validate(obj, text)
    d = {a["activity"]: a for a in e.activities}
    assert d["distribution_third_party_devices"]["evidence_impressum"] == 1
    assert d["distribution_third_party_devices"]["quote_verified"] == 0
    assert d["multi_vendor_device_service"]["quote_verified"] == 1
    assert set(av.map_activities(e.activities, [], mapping).avenues) == {"DEV_SERVICE"}


def test_prompt_v3_rules() -> None:
    p = ex.build_prompt("foo.de", "x")
    assert "it_services_general" in p and "NEVER multi_vendor_device_service" in p
    assert "food supplements" in p


# ---------------------------------------------------------------------------
# Mapping v2
# ---------------------------------------------------------------------------


def test_main_flag_marks_every_main_avenue(mapping: av.Mapping) -> None:
    r = av.map_activities(
        [
            A("poc_carts_mounting"),
            A("clinic_infrastructure"),
            A("contract_manufacturing_for_oems", "secondary"),
        ],
        [],
        mapping,
    )
    assert r.primary == "MED_IT_HW" and r.mains == ["MED_IT_HW", "CLINIC_INFRA"]
    flags = {
        row[3]: (row[5], row[6]) for row in av.avenue_rows("o.de", "v", r, mapping)
    }
    assert flags == {"MED_IT_HW": (1, 1), "CLINIC_INFRA": (0, 1), "CDMO": (0, 0)}


def _mapping_with_it_mode(mode: str) -> av.Mapping:
    raw = json.loads(
        (ROOT / "profiles" / "mti_avenues_v2.json").read_text(encoding="utf-8")
    )
    raw["conditional_activities"][0]["mode"] = mode
    return av.mapping_from_dict(raw)


@pytest.mark.parametrize(
    "mode,segments,primary,avenues,tags",
    [
        ("healthcare_customers_only", [], "OUT", set(), {"IT_GENERAL"}),
        (
            "healthcare_customers_only",
            [{"segment": "hospital", "level": "secondary"}],
            "HOSP_IT",
            {"HOSP_IT"},
            set(),
        ),
        (
            "healthcare_customers_only",
            [{"segment": "mvz_practice", "level": "main"}],
            "HOSP_IT",
            {"HOSP_IT"},
            set(),
        ),
        (
            "healthcare_customers_only",
            [{"segment": "hospital", "level": "minor"}],
            "OUT",
            set(),
            {"IT_GENERAL"},
        ),
        ("always", [], "HOSP_IT", {"HOSP_IT"}, set()),
        (
            "never",
            [{"segment": "hospital", "level": "main"}],
            "OUT",
            set(),
            {"IT_GENERAL"},
        ),
    ],
)
def test_it_services_general_switch(
    mode: str, segments: list, primary: str, avenues: set, tags: set
) -> None:
    r = av.map_activities(
        [A("it_services_general")], segments, _mapping_with_it_mode(mode)
    )
    assert r.primary == primary and set(r.avenues) == avenues and set(r.tags) == tags


def test_default_mapping_is_v2_healthcare_only(mapping: av.Mapping) -> None:
    assert mapping.version == "m40-map-v2"
    assert mapping.conditional[0].mode == "healthcare_customers_only"


def test_it_general_tag_row_and_bad_mode() -> None:
    m = _mapping_with_it_mode("never")
    r = av.map_activities(
        [A("it_services_general"), A("safety_checks", "secondary")], [], m
    )
    assert [(row[3], row[5]) for row in av.avenue_rows("i.de", "v", r, m)] == [
        ("DEV_SERVICE", 0),
        ("IT_GENERAL", 0),
        ("OUT", 1),
    ]
    with pytest.raises(ValueError):
        _mapping_with_it_mode("sometimes")


# ---------------------------------------------------------------------------
# m40-v4 (03.12.2026): impressum first, oem_authorised_service medical only
# ---------------------------------------------------------------------------


def test_impressum_fetched_right_after_homepage() -> None:
    log: list[str] = []
    cr.crawl_domain("foo.de", fake_fetch(site(), log), sleep=no_sleep)
    pages_fetched = [u for u in log if not u.endswith(("robots.txt", ".xml"))]
    assert pages_fetched[:2] == ["https://foo.de/", "https://foo.de/impressum"]


def test_domain_deadline_keeps_impressum() -> None:
    """cereda case: the deadline passes after the first content fetch; the impressum is already in."""
    clock = iter([0.0] + [1000.0] * 200)
    real = cr.time.monotonic
    cr.time.monotonic = lambda: next(clock)  # type: ignore[assignment]
    try:
        res = cr.crawl_domain(
            "foo.de",
            fake_fetch(site()),
            cr.CrawlConfig(domain_deadline_sec=1),
            sleep=no_sleep,
        )
    finally:
        cr.time.monotonic = real  # type: ignore[assignment]
    kinds = [p.page_kind for p in res.pages if p.text]
    assert kinds == ["home", "impressum"]


def test_prompt_v4_oem_authorised_service_medical_only() -> None:
    p = ex.build_prompt("foo.de", "x")
    assert "authorised service for named manufacturers of medical devices only" in p
    assert ex.PROMPT_VERSION == "m40-v4"


# ---------------------------------------------------------------------------
# Pre-full-run review (03.12.2026)
# ---------------------------------------------------------------------------


def test_request_total_time_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    """A slow-drip body is cut by the total time cap and reported as timeout (robots, homepage,
    sitemaps and pages all go through the same HttpFetcher call)."""
    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html>" + b"x" * 1000)
    )
    monkeypatch.setattr(cr, "MAX_REQUEST_SECONDS", -1.0)
    f = cr.HttpFetcher()
    f._client = httpx.Client(transport=transport)
    r = f("https://foo.de/robots.txt")
    assert r.error == "timeout" and r.status is None
    f.close()


def test_save_failure_stops_pool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[int] = []

    def factory() -> cr.FetchFn:
        started.append(1)
        time.sleep(0.1)  # a crawl takes time; the save failure must stop the queue behind it
        return fake_fetch(site())

    def boom(conn, res):  # type: ignore[no-untyped-def]
        raise RuntimeError("disk full")

    monkeypatch.setattr(cr, "save_crawl", boom)
    doms = [f"d{i:02d}.de" for i in range(12)]
    with pytest.raises(RuntimeError):
        cr.crawl_cmd(domains=doms, research_db=tmp_path / "r.db", fetcher_factory=factory, sleep=no_sleep, workers=1)
    assert len(started) < len(doms)  # queued domains were cancelled


def test_impressum_reserve_not_counted_twice() -> None:
    words = "Medizintechnik Service " * 400  # ~9,200 chars per page
    urls = ("https://foo.de/ueber-uns", "https://foo.de/produkte", "https://foo.de/referenzen")
    pages = site({u: cr.FetchResult(u, 200, HTML_CT, page(words)) for u in urls})
    pages["https://foo.de/impressum"] = cr.FetchResult(
        "https://foo.de/impressum", 200, HTML_CT, page("Impressum HRB 1234 " + words)
    )
    cfg = cr.CrawlConfig(domain_max_chars=6000, impressum_max_chars=1000)
    res = cr.crawl_domain("foo.de", fake_fetch(pages), cfg, sleep=no_sleep)
    imp = sum(p.text_chars for p in res.pages if p.page_kind == "impressum")
    content = sum(p.text_chars for p in res.pages if p.page_kind != "impressum")
    assert imp == 1000 and content == 5000 and res.chars_saved == 6000
