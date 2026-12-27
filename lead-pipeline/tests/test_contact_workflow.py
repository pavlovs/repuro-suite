"""Owner contact workflow (contact_job, rebuilt 15.12.2026).

Every false-positive class of the 48 live "direct" numbers (re-read on their source pages 15.12.2026,
``.active/allex-contact-workflow/chk48_output_20261215.txt``) is a case here, with the page text it
came from (shortened). No network: pages are dicts, fetches are fakes.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from src.pipeline import contact_job as cj
from src.pipeline import db as pipeline_db


def _direct(
    pages: dict[str, str], name: str, others: tuple[str, ...] = (), region: str = "DE"
):
    p = cj.person(name, "Owner")
    oth = [cj.person(o, "Managing director") for o in others]
    r = cj.find_phone(pages, p.first, p.last, oth, region)
    return r if r and r[2] == "direct" else None


IMPRINT = "https://firm.de/impressum"


# -- find_phone: the false-positive classes ------------------------------------------------------


def test_dates_are_no_phone_numbers():
    # medika.de: "1. Mai 2023 Vanessa Rädlein-Weiß wird zum 01.05.2023 ..." became +491052023
    pages = {
        "https://medika.de/news": "1. Mai 2023 Vanessa Rädlein-Weiß wird zum 01.05.2023 offiziell "
        "in die Unternehmensleitung berufen. Stefan Weiss, Geschäftsführer, zum 01.09.2024"
    }
    assert _direct(pages, "Stefan Weiss") is None
    assert cj.parse_phone("01.05.2023") is None and cj.parse_phone("07.12.2021") is None
    assert cj.parse_phone("05.05.2026") is None


def test_tax_number_customs_and_ids_are_no_phone_numbers():
    # m-tec-med.de: "Steuer-Nr.: 056/114/00898" became +495611400898
    pages = {
        IMPRINT: "Geschäftsführer: Andreas Heller Pyrastraße 16 03050 Cottbus HRB 4612 "
        "USt-IdNr.: 184463951 Steuer-Nr.: 056/114/00898"
    }
    assert _direct(pages, "Andreas Heller") is None
    # loewe-med.de: EUDAMED SRN "DE-IM-000013904", EORI, IK after the owner's name
    pages = {
        IMPRINT: "Inhaber: Harald Löwe Steuernummer: 127/246/10194 UST.ID: DE812186019 IK: 590970219 "
        "EORI: DE896930637577181 EUDAMED SRN: Importer, DE-IM-000013904"
    }
    assert _direct(pages, "Harald Löwe") is None
    assert cj.parse_phone("056/114/00898") is None


def test_foreign_sister_firm_number_is_not_the_owner_line():
    # saegeling-mt.de: the Czech sister firm "Telefon 0042 05 48217808" became the owner's line
    pages = {
        "https://saegeling-mt.de/kontakt": "Uwe Saegeling Geschäftsführer Saegeling Medizintechnik s. r. o. "
        "Mírová 1311/9a CZ - 61800 Brno Telefon 0042 05 48217808 Fax 0042 05 48217792"
    }
    assert _direct(pages, "Uwe Saegeling") is None
    assert cj.parse_phone("0042 05 48217808", "DE") is None
    # an Austrian firm's own number is Austrian, not "+49 512 ..." (dengg-med.at)
    assert cj.parse_phone("+43 (0)512 308308", "AT").e164 == "+43512308308"


def test_colleague_with_the_same_surname_is_not_the_target():
    # tekno-medical.com: Harald Mattes' line became Bruno Mattes' direct dial
    pages = {
        "https://tekno-medical.com/vertrieb": "Kunden aus Tadschikistan werden betreut von: Herrn Harald Mattes "
        "Area Sales Manager H.Mattes@tekno-medical.com +49 7461 170 122"
    }
    assert _direct(pages, "Bruno Mattes") is None
    # systemhaus-jerg.de: Florian Blattert's line for Martin Blattert
    pages = {
        "https://systemhaus-jerg.de/team": "Florian Blattert Geschäftsführer f.blattert@jerg.it "
        "Tel. +49 761 888 570 113 Benjamin Blattert Geschäftsführer"
    }
    assert _direct(pages, "Martin Blattert") is None
    # steffen-mt.de: Rudolf's number is the switchboard -0, Fabian's -17 is not his
    pages = {
        "https://steffen-mt.de/team": "Rudolf Steffen - Geschäftsführer Tel. 06838-98182-0 "
        "Fabian Steffen - Geschäftsführer Tel. 06838-98182-17 Mobil: 015144243556"
    }
    assert _direct(pages, "Rudolf Steffen") is None
    assert _direct(pages, "Fabian Steffen")[0] == "+4968389818217"


def test_firm_name_that_is_the_surname_is_not_the_person():
    # werth-systems.com, mayer-medizintechnik.de, rettungstechnik.com (Franke Medizintechnik)
    pages = {
        "https://werth-systems.com/kontakt": "HAUPTGESCHÄFTSSTELLE Werth Systems GmbH Löhner Str. 228, "
        "32120 Herford Tel. +49 (0) 5223 / 94038 – 40 info(at)werth-systems.com"
    }
    assert _direct(pages, "Dirk Werth") is None
    pages = {
        "https://mayer-medizintechnik.de/kontakt": "Mayer Medizintechnik GmbH Unter Buchsteig 1 78532 "
        "Tuttlingen Tel. 07462 925428 Fax 07462 925429"
    }
    assert _direct(pages, "Werner Mayer") is None


def test_switchboard_and_trunk_zero_are_not_direct_but_another_extension_is():
    # health-comm.de: "+49 (0)2534 - 65692 - 0" is the trunk; aurosan.de: -709 on the trunk is direct
    pages = {
        "https://health-comm.de/kontakt": "Geschäftsführer Christoph Schmelter / Thomas Heßling "
        "Informationen und Vertrieb Tel. +49 (0)2534 - 65692 - 0"
    }
    assert _direct(pages, "Christoph Schmelter", ("Thomas Heßling",)) is None
    pages = {
        "https://aurosan.de/impressum": "AUROSAN GmbH Tel.: +49 201 21961-0",
        "https://aurosan.de/ansprechpartner": "Geschäftsführung Dr. med. Michael W. Delfs, MBA, Mediator "
        "Tel.: +49 201 21961-709 E-Mail: info@aurosan.de",
    }
    assert _direct(pages, "Michael W. Delfs")[0] == "+4920121961709"
    # endorepair.de: the imprint main line printed under the person is the switchboard
    pages = {
        "https://endorepair.de/kontakt": "Geschäftsleitung Udo Landsberg Argelsrieder Feld 12 82234 Weßling "
        "Tel. +49 (0)81 53 / 88 92 7 – 0 Fax +49 (0)81 53 / 88 92 7 – 27"
    }
    r = cj.find_phone(pages, "udo", "landsberg")
    assert r[2] == "switchboard" and r[0] == "+498153889270"


def test_two_numbers_run_together_are_split():
    # hb-medizintechnik.de: "0174 3311802 0351 20990812" became one number +49174331180203512
    pages = {
        "https://hb-medizintechnik.de/team": "Filiale DRESDEN Geschäftsführer Ralf Schlechte "
        "Mobil 0174 3311802 0351 20990812 r.schlechte@heine-boehm.de"
    }
    assert _direct(pages, "Ralf Schlechte")[0] == "+491743311802"
    ph = cj.parse_phone("0174 3311802 0351 20990812")
    assert ph.split and ph.mobile and ph.e164 == "+491743311802"


def test_another_person_between_the_name_and_the_number():
    # metzmedic.com: a colleague's number after the target; mk-erlen.de: the surname only in a domain
    pages = {
        "https://metzmedic.com/team": "Anke Luthardt Geschäftsführung Organisation Kathrin Küffner "
        "Leitung Organisation k.kueffner@metzmedic.com Tel. +49 (0) 173 6288 141 Buchhaltung Angela "
        "Janowitz Tel. +49 (0) 4431 74833 93"
    }
    assert _direct(pages, "Anke Luthardt") is None
    pages = {
        "https://mk-erlen.de/team": "Sezer Kisla Tel. +49 2361 9292-44 kisla@erlen.de Mehr zu Sezer Kisla "
        "Diana Papenheim Tel. +49 2361 9292-73 papenheim@erlen.de"
    }
    assert _direct(pages, "Christian Erlen") is None
    # bon.de: the sales head's number under a heading
    pages = {
        "https://bon.de/berater": "Stefan Rüdiger Geschäftsführer. Ihre Medizinprodukteberater Hannes "
        "Claußnitzer Vertriebsleiter Telefon: 0451 / 80 9000"
    }
    assert _direct(pages, "Stefan Rüdiger") is None


def test_no_phone_cue_or_a_fax_is_not_direct():
    # comtec-schiftner.de: the web designer's numbers in the footer, no cue
    pages = {
        "https://comtec-schiftner.de/impressum": "Lars Schiftner Webdesign & Realisierung run-web.de "
        "Am Goldbach 5 35684 Dillenburg 02771 / 208-2000 02771 / 208-2925"
    }
    assert _direct(pages, "Lars Schiftner") is None
    pages = {"https://x.de/team": "Eva Roth Geschäftsführerin Fax: 0221 12345-99"}
    assert _direct(pages, "Eva Roth") is None


def test_own_lines_stay_direct():
    # dts.de, itmediaconsult.de, nispel.de (number in a tel: link)
    pages = {
        "https://dts.de/team": "Management Board Kai Mallmann CEO Tel. +49 5221 1013-025 kai.mallmann@dts.de "
        "Noemi Fechtler Assistenz"
    }
    assert _direct(pages, "Kai Mallmann")[0] == "+4952211013025"
    html = (
        '<p>Geschäftsführung</p><p>Thomas Holtkotte <a href="tel:+492363366310">02363 3663-10</a> '
        '<a href="mailto:thomas.holtkotte@nispel.de">thomas.holtkotte@nispel.de</a></p>'
    )
    pages = {
        "https://nispel.de/team": cj._text(html),
        "https://nispel.de/impressum": "Tel. 02363 3663-0",
    }
    assert _direct(pages, "Thomas Holtkotte")[0] == "+492363366310"
    # a name with a middle initial on the page and the register's full middle name
    pages = {
        "https://winkgen.de/team": "Herr Christoph F. Winkgen Geschäftsführer Durchwahl +49 6441 381437-12"
    }
    assert _direct(pages, "Christoph Friedrich Winkgen")[0] == "+49644138143712"


def test_number_printed_on_many_pages_is_the_switchboard():
    foot = " Tel. +49 6172 4863-60 info@miller-anlagen.de"
    pages = {f"https://miller-anlagen.de/p{i}": f"Seite {i}{foot}" for i in range(6)}
    pages["https://miller-anlagen.de/team"] = "Steffen Miller Geschäftsführer" + foot
    assert _direct(pages, "Steffen Miller") is None


# -- decoders -------------------------------------------------------------------------------------


def test_mail_decoders():
    cf_hex = "".join(
        f"{b:02x}"
        for b in [0x42] + [ord(c) ^ 0x42 for c in "c.fleischer@shelter-com.de"]
    )
    html = (
        '<a href="mailto:racky@bolkojung.de">E-Mail</a>'
        "<span>&#117;&#46;&#107;&#101;&#108;&#108;&#101;&#114;&#64;keller-meditec.de</span>"
        f'<a href="/cdn-cgi/l/email-protection" class="__cf_email__" data-cfemail="{cf_hex}">[email&#160;protected]</a>'
        f'<a href="/cdn-cgi/l/email-protection#{cf_hex}">Mail</a>'
        "<p>gerstmann(at)dost-telecom.de</p><p>moebius [at] praxis-edv-berlin [dot] de</p>"
        "<p>s.koloszar at koloszar dot at</p>"
        '<script>var x="noise@script.de";</script>'
    )
    t = cj._text(html)
    for e in (
        "racky@bolkojung.de",
        "u.keller@keller-meditec.de",
        "c.fleischer@shelter-com.de",
        "gerstmann@dost-telecom.de",
        "moebius@praxis-edv-berlin.de",
        "s.koloszar@koloszar.at",
    ):
        assert e in t, e
    assert "noise@script.de" not in t
    assert cj._cf_decode(cf_hex) == "c.fleischer@shelter-com.de"
    # the address shown as link text is not doubled; logo@2x.png is no address
    assert cj._text('<a href="mailto:a@b.de">a@b.de</a>').count("a@b.de") == 1
    assert cj.site_emails(
        {"u": "logo@2x.png team@firm.de x@notfirm.de"}, "firm.de"
    ) == {"team@firm.de": "u"}


def test_tel_link_gives_a_cue_once():
    t = cj._text(
        '<a href="tel:+4922112345">0221 12345</a> <a href="tel:+4922199"><i class="icon"></i></a>'
    )
    assert t.count("0221 12345") == 1 and "Tel." in t and "+4922199" in t


# -- site scan: sitemaps, priority, PDFs, budget --------------------------------------------------


def test_scan_reads_sitemaps_priority_pages_and_pdfs_within_budget(monkeypatch):
    monkeypatch.setattr(cj.time, "sleep", lambda s: None)
    site = {
        "https://firm.de": '<a href="/produkte/a">A</a><a href="/impressum">Impressum</a>',
        "https://firm.de/robots.txt": "User-agent: *\nSitemap: https://firm.de/sitemap_index.xml",
        "https://firm.de/sitemap_index.xml": "<sitemapindex><sitemap><loc>https://firm.de/page-sitemap.xml</loc>"
        "</sitemap></sitemapindex>",
        "https://firm.de/page-sitemap.xml": "<urlset>"
        + "".join(
            f"<url><loc>https://firm.de/produkte/p{i}</loc></url>" for i in range(80)
        )
        + "<url><loc>https://firm.de/karriere</loc></url><url><loc>https://other.de/team</loc></url></urlset>",
        "https://firm.de/impressum": "Geschäftsführer: Eva Roth",
        "https://firm.de/karriere": '<a href="/downloads/preisliste.pdf">Preise</a><a href="/team">Team</a>',
        "https://firm.de/team": "Eva Roth e.roth@firm.de",
        "https://firm.de/downloads/preisliste.pdf": cj.PDF_MARK
        + "Ansprechpartner Eva Roth Durchwahl 0221 12345-22",
    }
    seen: list[str] = []

    def fetch(url: str):
        seen.append(url)
        return site.get(url.rstrip("/"))

    pages = cj.scan_site("firm.de", fetch, pause=0, max_fetch=10)
    assert {
        "https://firm.de/impressum",
        "https://firm.de/karriere",
        "https://firm.de/team",
        "https://firm.de/downloads/preisliste.pdf",
    } <= set(pages)
    assert not any("other.de" in u for u in seen)  # another site is never fetched
    page_fetches = [
        u
        for u in seen
        if "sitemap" not in u
        and "robots" not in u
        and u.rstrip("/") != "https://firm.de"
    ]
    assert (
        len(page_fetches) <= 10
    )  # the budget holds with 80 product pages in the sitemap
    assert (
        "Durchwahl 0221 12345-22" in pages["https://firm.de/downloads/preisliste.pdf"]
    )


def test_imprint_people_and_second_md(monkeypatch):
    pages = {
        "https://firm.de/impressum": "Firm GmbH\nGeschäftsführer: Matthias Grausam, André Lausecker und Marcel Vogt\nTel. 0221 12345-0"
    }
    names = [n for n, _ in cj.imprint_people(pages)]
    assert names[:3] == ["Matthias Grausam", "André Lausecker", "Marcel Vogt"]
    row = {
        "domain": "firm.de",
        "gesellschafter_name": None,
        "gf_name": None,
        "is_subsidiary": 0,
        "is_pe_backed": 0,
    }
    tgt, others = cj.people(row, pages)
    assert (
        tgt.name == "Matthias Grausam"
        and "imprint" in tgt.role
        and [o.name for o in others][:1] == ["André Lausecker"]
    )


# -- firm mobile, assistant, route labels ---------------------------------------------------------


def test_firm_mobile_and_assistant():
    pages = {
        "https://schubamed.de/kontakt": "Schubamed GmbH Tel. 0351 123456 Mobil: +49 151 50686343"
    }
    assert cj.firm_mobile(pages, [cj.person("Andreas Schubert", "Owner")]) == (
        "+4915150686343",
        "https://schubamed.de/kontakt",
    )
    pages = {
        "https://w.de/impressum": "anna wagner (geschäftsführung) mobil: +49 173 7224336"
    }
    assert (
        cj.firm_mobile(pages, [cj.person("Jürgen Wagner", "Owner")]) is None
    )  # Anna Wagner's
    pages = {
        "https://efe-gmbh.de/team": "Vertrieb Stephanie Eerkens Assistenz Vertrieb Tel. +49 6151 1416-445"
    }
    a = cj.assistant(pages)
    assert a["name"] == "Stephanie Eerkens" and a["phone"] == "+4961511416445"


@pytest.mark.parametrize(
    "res,label",
    [
        (
            {
                "email_confidence": "found on a page",
                "phone_kind": "direct",
                "phone": "+49",
            },
            "Own line and email",
        ),
        (
            {
                "email_confidence": "found on a page",
                "phone_kind": "switchboard",
                "phone": "+49",
            },
            "Own email",
        ),
        ({"email_confidence": "pattern confirmed by the mail server"}, "Own email"),
        ({"phone_kind": "direct", "phone": "+49"}, "Own line"),
        (
            {
                "phone": "+49",
                "phone_kind": "switchboard",
                "firm_mobile": {"phone": "+49151"},
            },
            "Firm mobile",
        ),
        (
            {"phone": "+49", "second_email": {"email": "t.morano@smga.de"}},
            "Second MD's email",
        ),
        (
            {"phone": "+49", "profiles": [{"url": "https://de.linkedin.com/in/x"}]},
            "Profile only",
        ),
        (
            {"phone": "+49", "phone_kind": "switchboard", "guess": {"email": "a@b.de"}},
            "Switchboard only",
        ),
        ({}, "No route found"),
    ],
)
def test_route_labels(res, label):
    assert cj.route_label(res) == label


# -- profile search: provider interface, OFF without a key ---------------------------------------


class FakeSearch:
    name = "fake"

    def __init__(self, hits):
        self.hits, self.queries = hits, []

    def search(self, q):
        self.queries.append(q)
        return self.hits


def test_profile_search_needs_name_and_firm_and_is_off_without_key(monkeypatch):
    monkeypatch.setattr(cj.time, "sleep", lambda s: None)
    for k in ("BRAVE_SEARCH_API_KEY", "SERPER_API_KEY", "CONTACT_SEARCH_PROVIDER"):
        monkeypatch.delenv(k, raising=False)
    assert cj.search_provider_from_env() is None
    monkeypatch.setenv("SERPER_API_KEY", "k")
    assert cj.search_provider_from_env().name == "serper"
    p = cj.person("Dr. Matthias Rychetsky", "Owner")
    hits = [
        cj.Hit(
            "Matthias Rychetsky - Geschäftsführer - EFE GmbH | LinkedIn",
            "https://de.linkedin.com/in/matthias-rychetsky-17777578",
            "Mühltal · EFE Elektronik",
        ),
        cj.Hit(
            "Matthias Rychetsky | LinkedIn",
            "https://de.linkedin.com/in/other",
            "Berlin · Bank",
        ),  # no firm
        cj.Hit(
            "Rychetsky Hans - EFE", "https://de.linkedin.com/in/hans", "EFE"
        ),  # other person
        cj.Hit(
            "Team", "https://efe-gmbh.de/team", "Matthias Rychetsky EFE"
        ),  # the firm's own site
    ]
    s = FakeSearch(hits)
    out = cj.find_profiles(
        p,
        "EFE Elektronik-Forschungs- und Entwicklungsgesellschaft mbH",
        "efe-gmbh.de",
        s,
    )
    assert [o["url"] for o in out] == [
        "https://de.linkedin.com/in/matthias-rychetsky-17777578"
    ]
    assert out[0]["label"] == "LinkedIn profile, from search snippet, not opened"
    assert all('"Matthias Rychetsky"' in q for q in s.queries)  # exact phrase


# -- mail server ----------------------------------------------------------------------------------


def test_m365_unknown_recipient_is_not_a_host_block():
    assert not cj._policy_block(
        550, b"5.4.1 Recipient address rejected: Access denied. AS(201806281)"
    )
    assert cj._policy_block(550, b"5.7.606 Access denied, banned sending IP [1.2.3.4]")


def test_host_without_port_25_stops_after_two_providers(monkeypatch):
    cj.reset_host_state()

    class Refused:
        def __init__(self, *a, **k):
            pass

        def connect(self, host, port):
            raise ConnectionRefusedError("port 25 closed")

        def close(self):
            pass

    monkeypatch.setattr(cj.smtplib, "SMTP", Refused)
    assert cj.smtp_check("a.de", ["x@a.de"], ["mx00.ionos.de"]).state == "blocked"
    assert (
        cj.smtp_check("b.de", ["x@b.de"], ["b-de.mail.protection.outlook.com"]).state
        == "blocked"
    )
    assert (
        cj.smtp_check("c.de", ["x@c.de"], ["mx.c.de"]).state
        == "not possible from this host"
    )
    cj.reset_host_state()


# -- run: panel requests become jobs; route written; dry run writes nothing -----------------------


def _db(tmp_path: Path) -> Path:
    p = tmp_path / "pipeline.db"
    pipeline_db.ensure_schema(p)
    with sqlite3.connect(p) as c:
        c.execute(
            "INSERT INTO company_records (id, domain, full_name, profile_id, source, ingested_at, gf_name,"
            " contact_research_at, contact_research_by) VALUES ('m','muster.de','Muster GmbH','x','t','2026',"
            " 'Jürgen Weiß','2026-12-01T10:00:00','chris')"
        )
    return p


def test_panel_request_runs_and_writes_route(tmp_path, monkeypatch):
    p = _db(tmp_path)
    monkeypatch.setattr(cj.time, "sleep", lambda s: None)
    site = {
        "https://muster.de": '<a href="/team">Team</a><a href="/impressum">Impressum</a>',
        "https://muster.de/impressum": "Geschäftsführer: Jürgen Weiß<br>Tel. 0221 12345-0",
        "https://muster.de/team": "Jürgen Weiß Geschäftsführer<br>Tel. 0221 12345-11<br>j.weiss@muster.de",
    }
    monkeypatch.setattr(cj, "_http_fetch", lambda u: site.get(u.rstrip("/")))
    monkeypatch.setattr(cj, "mx_hosts", lambda d: [])
    out = cj.run(p, smtp=False)
    assert len(out) == 1 and out[0]["route"] == "Own line and email"
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    r = c.execute("SELECT * FROM company_records").fetchone()
    assert r["owner_phone"] == "+492211234511" and r["owner_phone_kind"] == "direct"
    assert (
        r["contact_route"] == "Own line and email"
        and json.loads(r["contact_route_detail"])["email"] == "j.weiss@muster.de"
    )
    assert c.execute("SELECT requested_by, status FROM enrich_jobs").fetchone()[:] == (
        "chris",
        "done",
    )
    assert cj.queue_requests(c) == []  # checked after the request: not queued again



def test_dry_run_domains_writes_nothing(tmp_path, monkeypatch):
    p = _db(tmp_path)
    before = p.read_bytes()
    monkeypatch.setattr(
        cj,
        "research",
        lambda row, **k: {"status": "needs_deeper", "route": "No route found"},
    )
    out = cj.dry_run_domains(p, ["muster.de", "nothere.de"], workers=2)
    assert [o["status"] for o in out] == ["needs_deeper", "not in the DB"]
    assert p.read_bytes() == before


# -- second round, from the 45-firm dry run of 15.12.2026 ----------------------------------------


def test_number_below_the_firm_address_is_the_firms():
    # schubamed.de: the owner's name heads the firm block; the mobile under the address is the firm mobile
    html = (" inh. andreas schubert<br>dr.martin-luther-str. 15 | 92421 schwandorf<br>"
            " nl. schwandorf tel.: 09431-5505850<br>mobil: 0151-50686343")
    pages = {"https://schubamed.de/kontakt": cj._text(html)}
    assert _direct(pages, "Andreas Schubert") is None
    assert cj.firm_mobile(pages, [cj.person("Andreas Schubert", "Owner")])[0] == "+4915150686343"
    # elektromed.de: "alternative telefonnummer: 0231 433568 / 430547" under the address
    pages = {"https://elektromed.de/kontakt": "geschaeftsfuehrer guenter pohl\n gottlieb-daimler-strasse 21\n"
             " 59439 holzwickede\n telefonnummer: 02301 9477-91 / -92\n alternative telefonnummer: 0231 433568 / 430547"}
    assert _direct(pages, "Günter Pohl") is None


def test_alternative_numbers_give_the_first():
    assert cj.parse_phone("0231 433568 / 430547").e164 == "+49231433568"
    assert cj.parse_phone("02301 9477-91 / -92").e164 == "+492301947791"
    assert cj.parse_phone("0451 / 80 9000").e164 == "+49451809000"  # an area code slash is no alternative


def test_imprint_names_without_trailing_text_and_only_from_the_imprint():
    pages = {
        "https://novomed.at/impressum": "Geschäftsführer: Josef Helm (seit 1. Jänner 2023 ist er alleiniger Geschäftsführer)\nTel",
        "https://novomed.at/standorte/kiel": "Geschäftsführung Vertrieb Andreas Draheim Systemberater",
    }
    assert cj.imprint_people(pages) == [("Josef Helm", "Managing director")]


# -- code review 15.12.2026 -------------------------------------------------------------------------


def test_split_numbers_keep_the_direct_half_around_a_trunk():
    pages = {"https://x.de/team": "Jürgen Weiß Tel. 0221 12345-11 0221 12345-0"}
    assert _direct(pages, "Jürgen Weiß")[0] == "+492211234511"
    pages = {"https://x.de/team": "Jürgen Weiß Tel. 0221 12345-0 0171 1234567"}
    assert _direct(pages, "Jürgen Weiß")[0] == "+491711234567"


def test_order_and_common_words_are_no_id_or_person():
    pages = {"https://x.de/team": "Jürgen Weiß Telefon Bestellung: 0221 12345-11"}
    assert _direct(pages, "Jürgen Weiß")[0] == "+492211234511"
    pages = {"https://x.de/team": "Jürgen Weiß nimmt das ernst, Tel. 0221 12345-11"}
    assert _direct(pages, "Jürgen Weiß")[0] == "+492211234511"


def test_title_run_is_bounded():
    import time as _t

    p = cj.person("Hans Ott", "Owner")
    t0 = _t.perf_counter()
    cj._name_rx(p).search("herr " + "dipl" * 40 + " x")
    assert _t.perf_counter() - t0 < 0.5


def test_dry_runs_spend_no_search_queries(tmp_path, monkeypatch):
    p = _db(tmp_path)
    monkeypatch.setenv("SERPER_API_KEY", "k")
    seen = {}
    monkeypatch.setattr(cj, "research", lambda row, **k: seen.setdefault("search", k.get("search")) or {"status": "x"})
    cj.main(["--db", str(p), "--dry-run", "--domains", "muster.de", "--out", str(tmp_path / "o.json")])
    assert seen["search"] is None


def test_no_mx_lookup_without_the_mail_check(monkeypatch):
    monkeypatch.setattr(cj.time, "sleep", lambda s: None)
    monkeypatch.setattr(cj, "mx_hosts", lambda d: (_ for _ in ()).throw(AssertionError("network")))
    site = {"https://muster.de": "Jürgen Weiß Geschäftsführer"}
    row = {"domain": "muster.de", "full_name": "Muster GmbH", "gesellschafter_name": None, "is_subsidiary": 0,
           "is_pe_backed": 0, "gf_name": "Jürgen Weiß", "city": "Köln", "plz_ort": None}
    res = cj.research(row, smtp=False, fetch=lambda u: site.get(u.rstrip("/")), pause=0)
    assert "mx" not in res and res["route"] == "No route found"


# -- relabel script ---------------------------------------------------------------------------------


def _relabel_db(tmp_path: Path) -> Path:
    p = tmp_path / "live.db"
    pipeline_db.ensure_schema(p)
    with sqlite3.connect(p) as c:
        for d, ph in (("a.de", "+491052023"), ("b.de", "+4920121961709"), ("c.de", "+49221999")):
            c.execute(
                "INSERT INTO company_records (id, domain, full_name, profile_id, source, ingested_at, owner_phone,"
                " owner_phone_kind, contact_name) VALUES (?, ?, 'F GmbH', 'x', 't', '2026', ?, 'direct', 'Eva Roth')",
                (d, d, ph),
            )
        c.execute("INSERT INTO activity_log (domain, actor, field, old_value, new_value) VALUES ('c.de', 'chris',"
                  " 'owner_phone', NULL, '+49221999')")
    return p


def _relabel_json(tmp_path: Path) -> Path:
    j = tmp_path / "run.json"
    j.write_text(json.dumps([
        {"domain": "a.de", "status": "needs_deeper", "pages": 9, "phone": "+49221123450", "phone_kind": "switchboard"},
        {"domain": "b.de", "status": "needs_deeper", "pages": 9, "phone": "+4920121961709", "phone_kind": "direct"},
        {"domain": "c.de", "status": "needs_deeper", "pages": 9, "phone": "+49221000", "phone_kind": "switchboard"},
    ]), encoding="utf-8")
    return j


def test_relabel_dry_run_writes_nothing_and_apply_needs_a_backup(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("relabel", Path(__file__).parents[1] / "scripts" / "relabel_contact_phones.py")
    rl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rl)
    p, j = _relabel_db(tmp_path), _relabel_json(tmp_path)
    before = p.read_bytes()
    rl.main(["--db", str(p), "--from-json", str(j), "--out", str(tmp_path / "diff.json")])
    assert p.read_bytes() == before
    diff = {d["domain"]: d["change"] for d in json.loads((tmp_path / "diff.json").read_text(encoding="utf-8"))}
    assert diff == {"a.de": "replace with switchboard", "b.de": "keep direct", "c.de": "keep (typed by a person)"}
    with pytest.raises(SystemExit):
        rl.main(["--db", str(p), "--from-json", str(j), "--apply"])
    backup = tmp_path / "backup.db"
    backup.write_bytes(before)
    rl.main(["--db", str(p), "--from-json", str(j), "--apply", "--backup", str(backup)])
    c = sqlite3.connect(p)
    rows = dict(c.execute("SELECT domain, owner_phone || ' ' || owner_phone_kind FROM company_records").fetchall())
    assert rows == {"a.de": "+49221123450 switchboard", "b.de": "+4920121961709 direct", "c.de": "+49221999 direct"}


def test_relabel_apply_leaves_a_number_changed_since_the_diff(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("relabel", Path(__file__).parents[1] / "scripts" / "relabel_contact_phones.py")
    rl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rl)
    p = _relabel_db(tmp_path)
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    rows = rl.diff(c, {r["domain"]: r for r in json.loads(_relabel_json(tmp_path).read_text(encoding="utf-8"))})
    c.execute("UPDATE company_records SET owner_phone = '+49221777' WHERE domain = 'a.de'")  # written after the diff
    assert rl.apply(c, rows) == 0
    assert c.execute("SELECT owner_phone FROM company_records WHERE domain='a.de'").fetchone()[0] == "+49221777"


def test_switchboard_then_durchwahl_on_the_same_trunk_is_direct():
    pages = {"https://x.de/team": "Jürgen Weiß, Geschäftsführer, Zentrale Tel. 0221 12345-0, Durchwahl 0221 12345-11"}
    assert _direct(pages, "Jürgen Weiß")[0] == "+492211234511"
    assert cj.parse_phone("0221 12345-11 / -2").e164 == "+492211234511"
    # a person card with its own street and no postcode is not the firm block; "durchweg 24h" is no street
    pages = {"https://x.de/team": "Jürgen Weiß\nHauptstraße 5\nTel. 0221 12345-11"}
    assert _direct(pages, "Jürgen Weiß")[0] == "+492211234511"
    pages = {"https://x.de/team": "Jürgen Weiß ist durchweg 24 Stunden erreichbar, Tel. 0221 12345-11"}
    assert _direct(pages, "Jürgen Weiß")[0] == "+492211234511"


def test_block_listed_greeting_stops_the_check_for_the_run(monkeypatch):
    cj.reset_host_state()

    class Greeting554:
        def __init__(self, *a, **k):
            pass

        def connect(self, host, port):
            return 554, b"IP address is block listed"

        def close(self):
            pass

    monkeypatch.setattr(cj.smtplib, "SMTP", Greeting554)
    assert cj.smtp_check("a.de", ["x@a.de"], ["mx00.ionos.de"]).state == "blocked"
    assert cj.smtp_check("b.de", ["x@b.de"], ["b-de.mail.protection.outlook.com"]).state == "blocked"
    assert cj.smtp_check("c.de", ["x@c.de"], ["mx.c.de"]).state == "not possible from this host"
    cj.reset_host_state()


def test_degree_in_brackets_keeps_the_name():
    assert cj._trim_name("Dipl.-Ing. (FH) Ralf Gerstmann") == "Dipl.-Ing. Ralf Gerstmann"
    assert cj.person(cj._trim_name("Dipl.-Ing. (FH) Ralf Gerstmann"), "MD").key == ("ralf", "gerstmann")
    assert cj._trim_name("Josef Helm (seit 1. Jänner 2023 alleiniger Geschäftsführer)") == "Josef Helm"


def test_mobile_beside_the_name_and_related_domain_and_name_cards():
    # hb-medizintechnik.de: no cue, the mobile right after the name (two numbers run together)
    pages = {"https://hb.de/team": "Filiale DRESDEN Geschäftsführer Ralf Schlechte 0174 3311802 0351 20990812"}
    assert _direct(pages, "Ralf Schlechte")[0] == "+491743311802"
    # mk-erlen.de prints christian@erlen.de
    assert "christian@erlen.de" in cj.site_emails({"u": "christian@erlen.de x@other.de"}, "mk-erlen.de")
    # esumedics.com: a list of names, then one number for all of them
    pages = {"https://esumedics.com/team": "geschaeftsfuehrende gesellschafter\nÜmit Coban\nErkan Ertugrul\n"
             "Dr. Wolfram Drescher\nTel.: +49 3729 69212-11"}
    assert _direct(pages, "Ümit Coban") is None


def test_owner_mobile_in_every_footer_stays_his():
    foot = "\nLur SL GmbH\nUntere Bergstraße 9\n56244 Leuterod\nL.Reutelsterz@lursl.de\n015140465217"
    pages = {f"https://lur-bapt.de/p{i}": f"Seite {i}{foot}" for i in range(5)}
    assert _direct(pages, "Lukas Reutelsterz")[0] == "+4915140465217"


def test_related_domain_only_the_firm_name_behind_a_short_prefix():
    assert "c@erlen.de" in cj.site_emails({"u": "c@erlen.de"}, "mk-erlen.de")
    assert cj.site_emails({"u": "a.mueller@berlin.de"}, "medizintechnik-berlin.de") == {}
    pages = {"https://x.de/team": "Jürgen Weiß\nRegion Nord\nTel. 0221 12345-11"}
    assert _direct(pages, "Jürgen Weiß")[0] == "+492211234511"


def test_panel_tags_every_phone_and_mail():
    """Roman 15.12: every phone and mail in the panel says what it is and whether it is confirmed; 16.12: what it is
    as a tag, where it comes from on hover."""
    from tests.test_funnel_v2138 import _node

    got = _node(
        "function actorLabel(a) { return a === 'roman' ? 'Roman' : a === 'chris' ? 'Chris' : a; }"
        "function p2Translit(x) { return x.toLowerCase().replace(/ä/g, 'ae').replace(/ö/g, 'oe').replace(/ü/g, 'ue').replace(/ß/g, 'ss').replace(/[^a-z-]/g, ''); }"
        "var base = { domain: 'x.de', full_name: 'X GmbH', gf_name: 'Eva Roth' };"
        "function tag(r) { var v = p2View(Object.assign({}, base, r)), x = [p2PhoneInfo(Object.assign({}, base, r), v), p2MailInfo(Object.assign({}, base, r), v)];"
        " return x.map(function(i) { return i ? i.word + ' | ' + i.src : ''; }); }"
        "console.log(JSON.stringify({"
        " old: tag({ owner_phone: '+49301234567', owner_phone_kind: 'direct' })[0],"
        " web: tag({ owner_phone: '+49301234567', owner_phone_kind: 'direct', contact_route: 'Own line', contact_route_detail: '{\"phone\": \"+49 30 1234567\", \"phone_kind\": \"direct\", \"phone_url\": \"https://x.de/team\"}' })[0],"
        " stale: tag({ owner_phone: '+49301234567', owner_phone_kind: 'direct', contact_route: 'Switchboard only', contact_route_detail: '{\"phone\": \"+49309876543\", \"phone_kind\": \"switchboard\"}' })[0],"
        " sw: tag({ owner_phone: '+49301234567', owner_phone_kind: 'switchboard' })[0], site: tag({ site_phone: '030 1234567' })[0],"
        " mobile: tag({ site_phone: '0171 1234567' })[0],"
        " typed: tag({ gf_phone: '+49302345678', contact_prov: { gf_phone: 'roman' } })[0],"
        " imp: tag({ gf_phone: '+49302345678', contact_prov: { gf_phone: 'vmaster' } })[0],"
        " pimp: tag({ gf_email: 'e.roth@x.de', contact_prov: { gf_email: 'vmaster' } })[1],"
        " pjob: tag({ owner_email: 'e.roth@x.de', contact_confidence: 'found on a page' })[1],"
        " psmtp: tag({ owner_email: 'e.roth@x.de', contact_confidence: 'pattern confirmed (smtp)' })[1],"
        " other: tag({ owner_email: 'm.klein@x.de', contact_confidence: 'found on a page' })[1],"
        " pjobinfo: tag({ gf_email: 'info@x.de', owner_email: 'e.roth@x.de', contact_confidence: 'found on a page' })[1] }));"
    )
    # Roman 27.12 "should rather be confrimed or unverified or whatever - not clear": one word says what it is worth, the source is the hover
    assert got["old"] == "unverified | Marked as a personal line earlier, nobody checked it"
    assert got["web"] == "personal, confirmed | On their website next to the name" and got["typed"] == "personal, confirmed | Typed by Roman"
    assert got["sw"] == got["site"] == got["stale"] == "switchboard | "  # stale: the search found their switchboard, the old mark is unproven
    assert got["mobile"] == "unverified | A mobile on their website, nobody checked whose"
    assert got["imp"] == "unverified | From the import, nobody checked whose it is" and got["pimp"] == "unverified | From the import, nobody checked it"
    assert got["pjob"] == got["pjobinfo"] == "confirmed | On their website" and got["psmtp"] == "confirmed | Confirmed by their mail server"
    assert got["other"] == "unverified | On their website, may be a colleague\u2019s"


def test_function_inboxes_are_no_mail():
    """Roman 16.12: "info@ ... This is not a mail. you can ignore info@". The panel shows the personal address
    (the job's own when only an inbox was imported), never info@, technik@ or x@x.de as if it were one. Since Roman's
    27.12 "Mail (general / personal)" a firm without a personal address shows its inbox, tagged general."""
    from tests.test_funnel_v2138 import TPL, _node

    got = _node(
        "var base = { domain: 'x.de', full_name: 'X GmbH', gf_name: 'Eva Roth' };"
        "function mail(r) { return p2View(Object.assign({}, base, r)).email; }"
        "console.log(JSON.stringify({"
        " info: mail({ gf_email: 'info@x.de' }), technik: mail({ gf_email: 'technik@x.de' }), firm: mail({ gf_email: 'x@x.de' }),"
        " broken: mail({ gf_email: 'infonospamplease@nospampleasex.de' }), spaced: mail({ gf_email: ' e.roth@x.de ' }),"
        " behind: mail({ gf_email: 'info@x.de', owner_email: 'e.roth@x.de' }), typed: mail({ gf_email: 'e.roth@x.de', owner_email: 'm.k@x.de' }),"
        " gen: (function(r) { var m = p2MailInfo(r, p2View(r)); return [m.m, m.k, m.word]; })(Object.assign({}, base, { gf_email: 'info@x.de' })),"
        " gone: p2MailInfo(Object.assign({}, base, { gf_email: 'infonospamplease@nospampleasex.de' }), {}) }));"
    )
    assert got["info"] is None and got["technik"] is None and got["firm"] is None and got["broken"] is None
    assert got["behind"] == "e.roth@x.de" and got["typed"] == "e.roth@x.de" and got["spaced"] == "e.roth@x.de"
    assert got["gen"] == ["info@x.de", "gen", "general"] and got["gone"] is None
    tpl = TPL.read_text(encoding="utf-8")
    assert "function inbox, not personal" not in tpl and "Mail only" not in tpl and "id === 'actionable' && r.act_decision === 'mail' && v.email ? " in tpl  # Draft only for a personal address
    assert "p2Ed(r, 'gf_email', m ? " in tpl  # the one Contact block of every stage
    assert "id !== 'longlist' && p2Target(v) && !r.contact_route ? '<dt>Direct contact</dt>" in tpl  # the job on Enriched, Actionable, CRM
    # the edit field starts with the shown address; a click without typing writes nothing (code review 16.12)
    assert "if (!save || inp.value.trim() === String(span.dataset.raw).trim()) { renderP2Record(); return; }" in tpl


def test_relabel_never_overwrites_a_register_rematch_value(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("relabel", Path(__file__).parents[1] / "scripts" / "relabel_contact_phones.py")
    rl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rl)
    p = _relabel_db(tmp_path)
    with sqlite3.connect(p) as c:
        c.execute("INSERT INTO activity_log (domain, actor, field, old_value, new_value) VALUES ('a.de', 'register-rematch',"
                  " 'owner_phone_kind', NULL, 'direct')")
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    rows = rl.diff(c, {r["domain"]: r for r in json.loads(_relabel_json(tmp_path).read_text(encoding="utf-8"))})
    assert {d["domain"]: d["change"] for d in rows}["a.de"] == "keep (written by register-rematch, check by hand)"
    stale = [dict(d, change="replace with switchboard") for d in rows if d["domain"] == "a.de"]  # a diff made before
    assert rl.apply(c, stale) == 0
    assert c.execute("SELECT owner_phone FROM company_records WHERE domain='a.de'").fetchone()[0] == "+491052023"


def test_wrong_website_is_never_researched_queued_or_written(tmp_path):
    row = {"domain": "maerz.de", "full_name": "März Internetwork Services AG", "gesellschafter_name": None,
           "is_subsidiary": 0, "is_pe_backed": 0, "gf_name": "Eva Roth", "city": "München", "plz_ort": None,
           "red_flags": "Wrong website: maerz.de belongs to MAERZ Muenchen KG, not to this firm"}
    res = cj.research(row, smtp=False, fetch=lambda u: (_ for _ in ()).throw(AssertionError("fetched")))
    assert res["status"] == "wrong website" and "phone" not in res and "email" not in res
    p = tmp_path / "w.db"
    pipeline_db.ensure_schema(p)
    with sqlite3.connect(p) as c:
        c.execute("INSERT INTO company_records (id, domain, full_name, profile_id, source, ingested_at, gf_name, red_flags)"
                  " VALUES ('m', 'maerz.de', 'März AG', 'x', 't', '2026', 'Eva Roth', 'Wrong website: belongs to MAERZ')")
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    assert cj.queue(c, "maerz.de", "roman") is None
    assert cj.write_contact(c, "maerz.de", {"status": "done", "phone": "+4989123", "phone_kind": "direct",
                                            "phone_source": "site", "name": "Eva Roth"}) == []


# -- Fly runner and address format from search (v2.1.46) -----------------------------------------


def test_lock_allows_one_runner_and_takes_over_a_stale_lock(tmp_path):
    import os as _os

    lock = tmp_path / "contact_job.lock"
    assert cj._take_lock(lock) and not cj._take_lock(lock)
    old = lock.stat().st_mtime - cj.LOCK_STALE_S - 10
    _os.utime(lock, (old, old))
    assert cj._take_lock(lock)


def test_serve_runs_capped_rounds_and_respects_the_hourly_mail_check_limit(tmp_path, monkeypatch):
    p = _db(tmp_path)
    calls = []
    monkeypatch.setattr(cj.time, "sleep", lambda s: None)
    monkeypatch.setattr(cj, "SMTP_PER_HOUR", 3)

    def fake_run(db, limit=None, smtp=True, dry_run=False):
        calls.append((limit, smtp))
        return [{"domain": f"d{i}.de", "status": "done", "route": "Own email"} for i in range(limit)]

    monkeypatch.setattr(cj, "run", fake_run)
    cj.serve(p, interval=0, cap=2, rounds=3)
    assert calls == [(2, True), (1, True), (2, False)]  # 2 + 1 checks reach the limit of 3; then no mail check
    assert not (tmp_path / "contact_job.lock").exists()


def test_queue_stage_takes_enriched_firms_with_a_person_and_no_route(tmp_path):
    p = tmp_path / "s.db"
    pipeline_db.ensure_schema(p)
    with sqlite3.connect(p) as c:
        for d, gf, route, flags, stage in (
            ("a.de", "Eva Roth", None, None, "enrich"),
            ("b.de", "Tom Kurz", "Own email", None, "enrich"),  # already has a route
            ("c.de", None, None, None, "enrich"),  # nobody to research
            ("maerz.de", "Eva Roth", None, "Wrong website: other firm", "enrich"),
            ("e.de", "Eva Roth", None, None, "long list"),
        ):
            c.execute("INSERT INTO company_records (id, domain, full_name, profile_id, source, ingested_at, gf_name,"
                      " contact_route, red_flags, review_decision) VALUES (?, ?, 'F', 'x', 't', '2026', ?, ?, ?, ?)",
                      (d, d, gf, route, flags, stage))
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    assert len(cj.queue_stage(c, "enrich", "roman")) == 1
    assert [r[0] for r in c.execute("SELECT domain FROM enrich_jobs")] == ["a.de"]


def test_address_format_from_a_search_for_the_domain(monkeypatch):
    monkeypatch.setattr(cj.time, "sleep", lambda s: None)
    s = FakeSearch([
        cj.Hit("Kontakt", "https://x.de/k", "Ansprechpartner Anna Berg a.berg@muster.de, Vertrieb info@muster.de"),
        cj.Hit("Messe", "https://medica.de/x", "t.kurz@muster.de Tel. 0221 1"),
        cj.Hit("Other", "https://y.de", "jan.ott@other.de"),
    ])
    assert cj.format_from_search("muster.de", s) == "f.last"
    assert s.queries == ['"@muster.de"']
    assert cj._shape("max.muster") == "first.last" and cj._shape("info") is None


def test_contact_job_on_enriched_actionable_and_crm():
    # Roman 16.12: the job is started from every section until it ran for the firm, also when an old check
    # left a switchboard number; CRM shows its button like Enriched and Actionable
    from tests.test_funnel_v2138 import TPL
    tpl = TPL.read_text(encoding="utf-8")
    assert "if (r.contact_route) return '';" in tpl and "if (r.owner_email || r.owner_phone) return '';" not in tpl
    # one Contact block on every stage (panel v4): the button on Enriched, Actionable and CRM, never on the Long list
    assert tpl.count("(id !== 'longlist' && p2Target(v) && !r.contact_route ? '<dt>Direct contact</dt><dd>' + p2ResearchBlock(r, v) + '</dd>' : '') + p2Route(r)") == 1
    crm = tpl[tpl.index("function p2PanelCrm(r)"):tpl.index("function p2PanelCrm(r)") + 600]
    assert "p2PanelBody(r, v, id)" in crm and "p2ContactBlk(r, v, id)" in tpl[tpl.index("function p2PanelBody("):][:300]
    assert "if (k === 'a' && id !== 'longlist')" in tpl


def test_research_button_runs_on_the_panel_code():
    # the button until the job ran, also over an old switchboard; running while requested; back after a failed search
    from tests.test_funnel_v2138 import TPL, _node

    tpl = TPL.read_text(encoding="utf-8")
    fns = tpl[tpl.index("function p2Target(v)"):tpl.index("function p2General(mail)")]
    fns += tpl[tpl.index("function p2ResearchBlock(r, v)"):tpl.index("// what else the contact job found")]
    got = _node(
        "function actorLabel(a) { return a; }" + fns +
        "var v = { managing_director: 'Eva Roth' };"
        "function blk(r) { var h = p2ResearchBlock(Object.assign({ domain: 'x.de' }, r), v); return h.indexOf('pf-research') >= 0 ? 'button' : h.indexOf('running') >= 0 ? 'running' : h; }"
        "console.log(JSON.stringify({"
        " old: blk({ owner_phone: '+49221123450', owner_phone_kind: 'switchboard', owner_email: 'e.roth@x.de', contact_checked_at: '2026-12-12T09:00:00' }),"
        " asked: blk({ contact_research_at: '2026-12-16T10:00:00', contact_checked_at: '2026-12-12T09:00:00' }),"
        " failed: blk({ contact_research_at: '2026-12-16T10:00:00', contact_checked_at: '2026-12-16T10:05:00' }),"
        " ran: blk({ contact_route: 'Own email', contact_checked_at: '2026-12-16T10:05:00' }),"
        " nobody: p2ResearchBlock({ domain: 'x.de' }, {}).indexOf('No owner or managing director known') >= 0 }));"
    )
    assert got == {"old": "button", "asked": "running", "failed": "button", "ran": "", "nobody": True}


def test_a_failed_search_ends_the_panel_request(tmp_path, monkeypatch):
    p = _db(tmp_path)
    monkeypatch.setattr(cj.time, "sleep", lambda s: None)
    monkeypatch.setattr(cj, "research", lambda row, **k: (_ for _ in ()).throw(RuntimeError("site down")))
    out = cj.run(p, smtp=False)
    assert out[0]["status"] == "failed"
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    r = c.execute("SELECT contact_checked_at, contact_route FROM company_records").fetchone()
    assert r["contact_checked_at"] and r["contact_route"] is None
    assert cj.queue_requests(c) == []  # not queued again every round


def test_one_mail_row_and_a_guess_never_looks_found():
    """Roman 18.12 on schumacher-med.de: "why is there 2 emails?!"; 24.12: "Best route: Own email" repeated the rows above
    it. The Mail row holds the one address: the known one, else the one built from the name, unverified (27.12: "what does
    guess mean"), else Unknown. The row Also only names what else the search found."""
    from tests.test_funnel_v2138 import TPL, _node
    from tests.test_v2157 import _fns

    tpl = TPL.read_text(encoding="utf-8")
    guess = {"guess": {"email": "s.lauterbach@x.de", "label": "Guess, not verifiable (catch-all)"}}
    prof = {"profiles": [{"url": "https://linkedin.com/in/x", "label": "LinkedIn"}], "firm_mobile": {"phone": "+491701234567"}}
    got = _node(
        _fns("p2Translit", "p2Tag", "p2Route", "p2Person", "p2ContactBlk") + "function p2Target() { return null; } function p2Ed(r, f, shown) { return shown; } function p2Blk(k, t, s, b) { return b; }"
        "function blk(detail, mail) { var r = { domain: 'x.de', full_name: 'X GmbH', gf_name: 'S. Lauterbach', gf_email: mail, contact_route: 'Switchboard only', contact_route_detail: JSON.stringify(detail) };"
        " return p2ContactBlk(r, p2View(r), 'crm').replace(/<[^>]+>/g, '|').replace(/[|]+/g, '|'); }"
        f"console.log(JSON.stringify({{ known: blk({json.dumps(guess)}, 'sl@x.de'), guess: blk({json.dumps(guess)}, null), none: blk({{}}, null), also: blk({json.dumps(prof)}, 'sl@x.de') }}));"
    )
    assert "|Mail|sl@x.de|" in got["known"] and "s.lauterbach" not in got["known"] and "Also" not in got["known"]
    assert "|Mail|s.lauterbach@x.de|unverified|" in got["guess"]
    assert "|Mail|Unknown|" in got["none"] and "Switchboard only" not in "".join(got.values())
    assert "|Also|+49 170 1234567|firm mobile|LinkedIn|" in got["also"]
    assert "Best route" not in tpl[tpl.index("function p2ContactBlk(r, v, id)"):tpl.index("function p2TalkBlk(r)")]


def test_an_excel_error_is_no_phone_number():
    """90 firms carry gf_phone "#N/A" from the master import (live copy 20.12); the panel showed "#N/A" as the phone
    and hid the contact job's line behind it (pmt-wiesenburg.de: Best route "Own line", Phone "#N/A")."""
    from tests.test_funnel_v2138 import TPL, _node

    got = _node(
        "var base = { domain: 'x.de', full_name: 'X GmbH', gf_name: 'Eva Roth' };"
        "function ph(r) { return p2View(Object.assign({}, base, r)).phone; }"
        "console.log(JSON.stringify({ na: ph({ gf_phone: '#N/A', owner_phone: '+491702110018' }), none: ph({ gf_phone: '#N/A' }),"
        " cut: ph({ gf_phone: '030 1234', owner_phone: '+491702110018' }), typed: ph({ gf_phone: '030 1234567', owner_phone: '+491702110018' }) }));"
    )
    assert got == {"na": "+491702110018", "none": None, "cut": "+491702110018", "typed": "030 1234567"}
    assert "var phoneCell = /\\d/.test(r.gf_phone || '')" in TPL.read_text(encoding="utf-8")  # the Phase 1 list too
