"""The Repuro records (src/pipeline/records.py): look up, add an entry, and the command line the MCP calls."""

import json
import re
import subprocess
import sys
from datetime import date, timedelta

import pytest

from src.pipeline import records as db

ALLEX = """
CREATE TABLE company_records (domain TEXT, full_name TEXT, master_stage TEXT, master_stage_no INTEGER,
  klass_segment TEXT, prio_v2 TEXT, city TEXT, review_decision TEXT, out_reason TEXT, outreach_status TEXT,
  outreach_comment TEXT, next_step TEXT, manual_note TEXT, target_owner TEXT);
CREATE TABLE activity_log (id INTEGER PRIMARY KEY, domain TEXT, actor TEXT, field TEXT, old_value TEXT,
  new_value TEXT, changed_at TEXT DEFAULT (datetime('now')));
CREATE TABLE contact_log (id INTEGER PRIMARY KEY, domain TEXT, at TEXT, by TEXT, channel TEXT, result TEXT, note TEXT);
INSERT INTO company_records (domain, full_name, master_stage, master_stage_no) VALUES
  ('alpha-med.de', 'Alpha Med GmbH', 'Letter Sent', 4), ('alpha-lab.de', 'Alpha Lab GmbH', NULL, NULL),
  ('oeko.de', 'ÖKO Ärztebedarf GmbH', NULL, NULL);
"""


@pytest.fixture
def conn(tmp_path):
    c = db.connect(str(tmp_path / "t.db"))
    c.executescript(ALLEX)
    db.ensure_schema(c)
    db.add_entry(c, "alpha-med.de", "also called", "Tiger", "01.12.2026", "chat", "Roman")
    db.add_entry(c, "Tiger", "belongs to", "Deals", "01.12.2026", "chat", "Roman")
    db.add_entry(c, "Tiger", "status", "Offer sent.", "02.12.2026", "mail 02.12.", "Roman")
    yield c
    c.close()


def rows(c):
    return [tuple(r) for r in c.execute("SELECT * FROM entries")], [
        tuple(r) for r in c.execute("SELECT * FROM company_records")
    ]


def test_new_status_replaces_old_and_old_stays_in_history(conn):
    db.add_entry(conn, "Tiger", "status", "LOI signed.", "05.12.2026", "signed LOI", "Roman")
    now, past = db.look_up(conn, "Tiger"), db.look_up(conn, "Tiger", history=True)
    assert "LOI signed." in now and "Offer sent." not in now
    assert "History: 1 older entries" in now
    assert "Offer sent." in past and "replaced by #" in past


def test_every_name_of_a_deal_leads_to_the_same_record(conn):
    want = db.look_up(conn, "Tiger")
    for q in ("tiger", "alpha-med.de", "Alpha Med GmbH", "Alpha Med", " ALPHA-MED.DE "):
        assert db.look_up(conn, q) == want


def test_capital_umlauts_are_found(conn):
    for q in ("ÖKO Ärztebedarf GmbH", "öko ärztebedarf gmbh", "ärztebedarf"):
        assert "[oeko.de]" in db.look_up(conn, q)


@pytest.mark.parametrize("record", ["Tig", "Alpha Med", "oeko", "alpha"])
def test_an_entry_goes_to_an_exact_name_only(conn, record):
    """Reading takes a part of a name, writing never does: "Tiger" once hit a firm called after its founder."""
    before = rows(conn)
    with pytest.raises(db.Refused, match=r"use the id of the record you mean: .*\[.*\.de\]"):
        db.add_entry(conn, record, "note", "x", "05.12.2026", "chat", "Roman")
    assert rows(conn) == before
    for exact in ("tiger", "Alpha Med GmbH", "ALPHA-MED.DE", "ÖKO ÄRZTEBEDARF GMBH"):
        assert db.add_entry(conn, exact, "note", f"for {exact}", "05.12.2026", "chat", "Roman").startswith("added to")


def test_a_new_record_says_what_it_is_not_linked_to(conn):
    said = db.add_entry(conn, "Alpha", "name", "Alpha Fund", "05.12.2026", "chat", "Roman")
    assert "new record [alpha], not linked to: " in said and "[alpha-med.de]" in said and "[alpha-lab.de]" in said
    assert db.look_up(conn, "Alpha Fund").startswith("Repuro > ALLEX firms > Alpha Fund [alpha]")
    with pytest.raises(db.Refused, match=r"\[alpha\] exists already"):
        db.add_entry(conn, "Alpha!", "name", "Something else", "06.12.2026", "chat", "Roman")


def test_allex_facts_stay_until_there_is_a_status(conn):
    conn.execute("UPDATE company_records SET outreach_status = 'callback', manual_note = 'ruft an' WHERE domain = 'alpha-lab.de'")
    db.add_entry(conn, "alpha-lab.de", "note", "Knows the owner of Tiger.", "05.12.2026", "chat", "Roman")
    now = db.look_up(conn, "alpha-lab.de")
    assert "ALLEX outreach: callback" in now and "ALLEX note: ruft an" in now and "Notes: Knows the owner" in now
    db.add_entry(conn, "alpha-lab.de", "status", "Wants to be called in March.", "06.12.2026", "call", "Roman")
    assert "ALLEX note" not in db.look_up(conn, "alpha-lab.de")


def test_ambiguous_or_unknown_name_is_refused_not_guessed(conn):
    with pytest.raises(db.Refused, match="alpha-lab.de"):
        db.look_up(conn, "alpha")
    with pytest.raises(db.Refused, match="no record found"):
        db.add_entry(conn, "Zebra", "status", "x", "01.12.2026", "mail", "Roman")


@pytest.mark.parametrize(
    "change, message",
    [
        ({"source": " "}, "source is missing"),
        ({"date": ""}, "missing or not a day"),
        ({"date": "31.02.2026"}, "missing or not a day"),
        ({"date": (date.today() + timedelta(days=1)).isoformat()}, "future"),
        ({"by": ""}, "by is missing"),
        ({"text": "  "}, "text is empty"),
        ({"text": "x" * 401}, "limit is 400"),
        ({"kind": "state"}, "is unknown"),
        ({"date": "01.12.2026"}, "is newer"),
        ({"replaces": [999]}, "not a current entry"),
    ],
)
def test_incomplete_entry_is_refused_and_changes_nothing(conn, change, message):
    before = rows(conn)
    entry = {"record": "Tiger", "kind": "status", "text": "LOI signed.", "date": "05.12.2026", "source": "LOI", "by": "Roman"}
    with pytest.raises(db.Refused, match=message):
        db.add_entry(conn, **(entry | change))
    assert rows(conn) == before and not conn.in_transaction


def test_next_steps_stand_side_by_side_and_end_by_id(conn):
    a = db.add_entry(conn, "Tiger", "next", "Roman: send the data request.", "05.12.2026", "mail", "Roman")
    db.add_entry(conn, "Tiger", "next", "Seller: fill the data room.", "05.12.2026", "mail", "Roman")
    first = int(re.search(r"#(\d+)", a)[1])
    db.add_entry(conn, "Tiger", "history", "Data request sent.", "06.12.2026", "mail 06.12.", "Roman", [first])
    now = db.look_up(conn, "Tiger")
    assert "fill the data room" in now and "send the data request" not in now
    with pytest.raises(db.Refused, match="not a current entry"):
        db.add_entry(conn, "Tiger", "next", "again", "06.12.2026", "mail", "Roman", [first])


def test_an_entry_of_another_record_cannot_be_ended(conn):
    a = db.add_entry(conn, "alpha-lab.de", "next", "Call the owner.", "05.12.2026", "chat", "Roman")
    with pytest.raises(db.Refused, match="not a current entry of"):
        db.add_entry(conn, "Tiger", "history", "x", "06.12.2026", "chat", "Roman", [int(re.search(r"#(\d+)", a)[1])])
    assert "Call the owner." in db.look_up(conn, "alpha-lab.de")


def test_same_fact_twice_is_stored_once(conn):
    n = len(rows(conn)[0])
    assert db.add_entry(conn, "Tiger", "status", "Offer sent.", "02.12.2026", "mail", "Roman").startswith("already there")
    assert len(rows(conn)[0]) == n


def test_stage_is_allex_own_field_and_is_logged(conn):
    db.add_entry(conn, "Tiger", "stage", "LOI", "05.12.2026", "signed LOI", "Roman")
    firm = conn.execute("SELECT master_stage, master_stage_no FROM company_records WHERE domain = 'alpha-med.de'").fetchone()
    assert tuple(firm) == ("LOI", 12)
    log = [tuple(r) for r in conn.execute("SELECT actor, field, old_value, new_value FROM activity_log ORDER BY id")]
    assert log == [("roman", "master_stage", "Letter Sent", "LOI"), ("roman", "master_stage_no", "4", "12")]
    # a later change on the ALLEX screen wins, the entry's date no longer applies
    conn.execute("UPDATE company_records SET master_stage = 'Hold', master_stage_no = NULL WHERE domain = 'alpha-med.de'")
    assert "Stage: Hold\n" in db.look_up(conn, "Tiger")
    assert "[Hold]" in db.look_up(conn, "deals")
    with pytest.raises(db.Refused, match="stage 'Signed' is unknown"):
        db.add_entry(conn, "Tiger", "stage", "Signed", "05.12.2026", "x", "Roman")


def test_record_that_is_no_firm(conn):
    db.add_entry(conn, "Strada", "name", "Strada Partners", "01.12.2026", "chat", "Roman")
    db.add_entry(conn, "strada", "belongs to", "Investors", "01.12.2026", "chat", "Roman")
    assert db.look_up(conn, "Investors") == "Repuro > Investors (1)\n- Strada Partners: no status"
    with pytest.raises(db.Refused, match="has no stage"):
        db.add_entry(conn, "Strada", "stage", "LOI", "01.12.2026", "chat", "Roman")


def test_overview_and_plain_allex_firm(conn):
    conn.execute("INSERT INTO contact_log (domain, at, by, channel, result) VALUES ('alpha-lab.de', '2026-12-10', 'roman', 'call', 'no answer')")
    assert db.look_up(conn) == "Repuro\n- Deals: 1 records\n- ALLEX firms: 3, look one up by name or domain"
    assert "ALLEX contact 10.12.2026: roman, call, no answer" in db.look_up(conn, "alpha-lab.de")


# --- the command line
def call(path, request):
    raw = request if isinstance(request, str) else json.dumps(request)
    run = subprocess.run([sys.executable, db.__file__, "--db", str(path)], input=raw, capture_output=True, text=True, timeout=60)
    assert run.returncode == 0 and run.stdout.isascii() and run.stdout.count("\n") == 1, run.stderr
    return json.loads(run.stdout)


def test_command_line_adds_and_looks_up_with_umlauts(conn, tmp_path):
    entry = {"do": "add_entry", "record": "Tiger", "kind": "next", "text": "Müller ruft in Lübbecke an, 4,4 M€",
             "date": "03.12.2026", "source": "Anruf", "by": "Roman"}
    assert call(tmp_path / "t.db", entry)["ok"]
    got = call(tmp_path / "t.db", {"do": "look_up", "what": "Tiger"})
    assert got["ok"] and "Müller ruft in Lübbecke an, 4,4 M€" in got["text"]


@pytest.mark.parametrize("request_, why", [
    ({"do": "add_entry", "record": "Tiger", "kind": "status", "text": "x", "date": "03.12.2026", "source": "", "by": "Roman"}, "source is missing"),
    ({"do": "add_entry", "record": "Tiger"}, "does not fit"),
    ({"do": "drop"}, "unknown"),
    ({}, "unknown"),
    ("[1]", "no JSON object"),
    ("", "no JSON object"),
])
def test_command_line_refuses_and_changes_nothing(conn, tmp_path, request_, why):
    before = rows(conn)
    got = call(tmp_path / "t.db", request_)
    assert not got["ok"] and why in got["text"] and rows(conn) == before


def test_command_line_never_creates_a_database(tmp_path):
    got = call(tmp_path / "none.db", {"do": "look_up", "what": "Tiger"})
    assert not got["ok"] and "no database" in got["text"] and not (tmp_path / "none.db").exists()


def test_command_line_answers_one_line_on_any_error(tmp_path):
    (tmp_path / "t.db").write_text("this is no database, only some text that is long enough to be read")
    got = call(tmp_path / "t.db", {"do": "look_up", "what": "Tiger"})
    assert not got["ok"] and "error in the records" in got["text"] and "Nothing was changed" in got["text"]


def test_deal_firms_are_and_stay_those_that_ever_were_a_deal(conn):
    def firm(domain, stage=None, status=None):
        conn.execute("INSERT INTO company_records (domain, full_name, master_stage, outreach_status) VALUES (?, ?, ?, ?)", (domain, domain, stage, status))

    def logged(domain, result, by):
        conn.execute("INSERT INTO contact_log (domain, at, by, result) VALUES (?, '2026-12-10', ?, ?)", (domain, by, result))

    firm("loi.de", "LOI")
    firm("lost.de", "Lost")  # never a deal
    firm("was-loi.de", "Hold")
    conn.execute("INSERT INTO activity_log (domain, actor, field, old_value, new_value) VALUES ('was-loi.de', 'roman', 'master_stage', 'LOI', 'Hold')")
    firm("offer.de", None, "offer")
    logged("offer.de", "Offer sent", "Roman")
    firm("was-offer.de", None, "declined")
    logged("was-offer.de", "Offer sent", "Roman")
    firm("old-deal.de", None, "deal")  # status without a log row
    logged(None, "Offer sent", "Chris")  # a damaged row opens nothing
    firm("nobody.de", None, "hold")
    logged("nobody.de", "Offer sent", None)
    firm("chris.de", None, "offer")  # his own offer: he goes on working on the firm
    logged("chris.de", "Offer sent", "Chris")
    firm("nda.de", None, "nda")
    logged("nda.de", "NDA signed", "Roman")
    db.add_entry(conn, "alpha-lab.de", "note", "Knows Tiger.", "05.12.2026", "chat", "Roman")  # a note makes no deal
    want = {"alpha-med.de": ["Tiger"], "loi.de": [], "was-loi.de": [], "offer.de": [], "was-offer.de": [], "old-deal.de": [], "nobody.de": []}
    assert db.deal_firms(conn) == want
    logged("chris.de", "LOI signed", "Roman")  # from here on it is Roman's
    assert set(db.deal_firms(conn)) == {*want, "chris.de"}
