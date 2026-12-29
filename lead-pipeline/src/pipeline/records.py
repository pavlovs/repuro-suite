"""Repuro records: one table `entries` inside the ALLEX database.

A record is a firm (its ALLEX domain) or another subject (a slug such as `strada`). Each fact is
one entry with date, source and person. A new fact replaces the old one, which stays as history.
The stage of a firm is ALLEX's own field `master_stage`; an entry only adds its date and source.

Command line, one request per call (the Repuro MCP on Roman's laptop calls it over `flyctl ssh`, so the
records have no web address): JSON on stdin, JSON on stdout, both plain ASCII.
    {"do": "look_up", "what": "CARE", "history": false}
    {"do": "add_entry", "record": ..., "kind": ..., "text": ..., "date": ..., "source": ..., "by": ..., "replaces": []}
Standard library only and no import from the package: it runs as a plain file on the server.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from datetime import date as Date
from datetime import datetime

# kind -> label in the tree, in print order. SINGLE kinds hold one current entry per record.
LABELS = {
    "status": "Status",
    "next": "Next",
    "terms": "Terms",
    "figures": "Figures",
    "decision": "Decisions",
    "person": "People",
    "unread": "Not read",
    "file": "Files",
    "note": "Notes",
}
SINGLE = {"name", "belongs to", "stage", "status", "terms", "figures"}
KINDS = SINGLE | set(LABELS) | {"also called", "history"}
MAX_CURRENT = 400  # characters; longer texts belong into kind 'history' or the file itself
# ALLEX funnel (lead-pipeline review.FUNNEL_STAGES); Hold and Lost carry no number
STAGES = (
    "Long list",
    "Reviewed",
    "Actionable",
    "Letter Sent",
    "Follow-Up Sent",
    "Follow-Up 2 Sent",
    "Follow-Up Call done",
    "Contact Made",
    "Initial meeting done",
    "Financials Received",
    "Indicative offer sent",
    "LOI",
    "Converted to deal",
)
OFF_FUNNEL = ("Hold", "Lost")
# from here on a firm is a deal, with or without entries: the stage, and the CRM buttons that lead there
DEAL_STAGES = ("Indicative offer sent", "LOI", "Converted to deal")
DEAL_STATUS = ("offer", "loi", "deal")  # company_records.outreach_status
DEAL_RESULTS = ("Offer sent", "LOI signed")  # contact_log.result

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id          INTEGER PRIMARY KEY,
    subject     TEXT NOT NULL,
    kind        TEXT NOT NULL,
    text        TEXT NOT NULL,
    date        TEXT NOT NULL,
    source      TEXT NOT NULL,
    by          TEXT NOT NULL,
    added_at    TEXT NOT NULL,
    closed_at   TEXT,
    replaced_by INTEGER REFERENCES entries(id)
);
CREATE INDEX IF NOT EXISTS entries_subject ON entries(subject, closed_at);
"""


class Refused(Exception):
    """The request can't be carried out; the message says what to change."""


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=20, isolation_level=None)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    for sql in SCHEMA.split(";"):  # no executescript: it would commit the caller's transaction
        if sql.strip():
            conn.execute(sql)


def deal_firms(conn: sqlite3.Connection) -> dict[str, list[str]]:
    """{domain: other names} of every firm that is or ever was a deal: a record that belongs to a group (Deals),
    a deal stage, or an offer or LOI logged in the CRM. A deal that ends stays one. What ALLEX holds on these
    firms beyond public facts is for Roman's login only (dashboard._deal_view). An offer or LOI that Chris logged
    himself does not lock him out of his own firm; a note or a next step makes no deal."""

    def marks(values: tuple[str, ...]) -> str:
        return ", ".join("?" * len(values))

    by_chris = f"SELECT domain FROM contact_log WHERE result IN ({marks(DEAL_RESULTS)}) AND domain IS NOT NULL AND lower(by) = 'chris'"
    out: dict[str, list[str]] = {
        r[0]: []
        for r in conn.execute(
            f"""SELECT domain FROM company_records WHERE master_stage IN ({marks(DEAL_STAGES)})
                OR domain IN (SELECT subject FROM entries WHERE kind = 'belongs to')
                OR domain IN (SELECT domain FROM activity_log WHERE field = 'master_stage'
                              AND (old_value IN ({marks(DEAL_STAGES)}) OR new_value IN ({marks(DEAL_STAGES)})))
                OR domain IN (SELECT domain FROM contact_log WHERE result IN ({marks(DEAL_RESULTS)})
                              AND lower(coalesce(by, '')) <> 'chris')
                OR (outreach_status IN ({marks(DEAL_STATUS)}) AND domain NOT IN ({by_chris}))""",
            DEAL_STAGES * 3 + DEAL_RESULTS + DEAL_STATUS + DEAL_RESULTS,
        )
    }
    for subject, text in conn.execute(
        "SELECT subject, text FROM entries WHERE kind = 'also called'"
    ):
        if subject in out:
            out[subject].append(text)
    return out


def firms_with_stage(conn: sqlite3.Connection) -> set[str]:
    """Records whose stage is kept here: the import of the Excel master leaves it alone."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'entries'").fetchone():
        return set()
    return {r[0] for r in conn.execute("SELECT subject FROM entries WHERE kind = 'stage'")}


def _day(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}"


def _iso(value: str) -> str:
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            day = datetime.strptime((value or "").strip(), fmt).date()
        except ValueError:
            continue
        if day > Date.today():
            raise Refused(
                f"date {value} lies in the future. The date says when the fact came up; a deadline goes into the text."
            )
        return day.isoformat()
    raise Refused(f"date '{value}' is missing or not a day. Use DD.MM.YYYY.")


def _firm(conn: sqlite3.Connection, domain: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM company_records WHERE domain = ? COLLATE NOCASE", (domain,)
    ).fetchone()


def _current(conn: sqlite3.Connection, subject: str, kind: str = "") -> list:
    return conn.execute(
        "SELECT * FROM entries WHERE subject = ? AND closed_at IS NULL AND (? = '' OR kind = ?) ORDER BY date DESC, id",
        (subject, kind, kind),
    ).fetchall()


def _one(conn: sqlite3.Connection, subject: str, kind: str) -> str:
    rows = _current(conn, subject, kind)
    return rows[0]["text"] if rows else ""


def _name(conn: sqlite3.Connection, subject: str) -> str:
    firm = _firm(conn, subject)
    return _one(conn, subject, "name") or (firm["full_name"] if firm else subject)


def _fold(text: str | None) -> str:
    return " ".join((text or "").split()).casefold()  # SQLite's own lower() and LIKE leave Ä, Ö, Ü alone


def find(conn: sqlite3.Connection, what: str) -> tuple[list[str], list[str]]:
    """(exact, similar) subjects for `what`: exact = its id, domain, name or alias; similar = contains it."""
    q = _fold(what)
    if not q:
        return [], []
    named = [
        tuple(r)
        for r in conn.execute(
            "SELECT subject, text FROM entries WHERE closed_at IS NULL AND kind IN ('name', 'also called')"
        )
    ]
    records = [(r[0], r[0]) for r in conn.execute("SELECT DISTINCT subject FROM entries")]
    firms = conn.execute("SELECT domain, full_name FROM company_records ORDER BY domain").fetchall()
    exact = {s for s, name in named + records if _fold(name) == q}
    exact |= {f["domain"] for f in firms if q in (_fold(f["domain"]), _fold(f["full_name"]))}
    word = re.compile(r"(?<!\w)" + re.escape(q))
    similar = sorted({s for s, name in named + records if word.search(_fold(name))} - exact)
    similar += [
        f["domain"]
        for f in firms
        if (q in _fold(f["domain"]) or q in _fold(f["full_name"])) and f["domain"] not in {*exact, *similar}
    ]
    return sorted(exact), similar


def _shown(conn: sqlite3.Connection, subjects: list[str]) -> str:
    more = " and more" if len(subjects) > 20 else ""
    return "; ".join(f"{_name(conn, s)} [{s}]" for s in subjects[:20]) + more


def _resolve(conn: sqlite3.Connection, what: str, write: bool = False) -> str:
    """The one record `what` means. Reading takes a part of a name when it fits one record only; an entry is
    written only to an exact id, domain, name or alias."""
    exact, similar = find(conn, what)
    hits = exact or similar
    if len(exact) == 1 or (len(hits) == 1 and not write):
        return hits[0]
    if not hits:
        raise Refused(
            f"no record found for '{what}' in the Repuro records and the ALLEX firms (name, alias, domain)."
        )
    if len(exact) > 1 or not write:
        raise Refused(f"'{what}' fits several records, use one id: {_shown(conn, hits)}")
    raise Refused(f"'{what}' is no exact name, use the id of the record you mean: {_shown(conn, hits)}")


def _stage(conn: sqlite3.Connection, subject: str) -> str:
    firm = _firm(conn, subject)
    return (firm["master_stage"] or "") if firm else ""


def _tail(e: sqlite3.Row) -> str:
    return f"({_day(e['date'])}, {e['by']}, {e['source']}) #{e['id']}"


def _record(conn: sqlite3.Connection, subject: str, history: bool) -> str:
    firm = _firm(conn, subject)
    rows = _current(conn, subject)
    by_kind: dict[str, list] = {}
    for e in rows:
        by_kind.setdefault(e["kind"], []).append(e)
    group = _one(conn, subject, "belongs to")
    also = ", ".join(e["text"] for e in by_kind.get("also called", []))
    head = _name(conn, subject) + (f" (also: {also})" if also else "")
    lines = [f"Repuro > {group or 'ALLEX firms'} > {head} [{subject}]"]
    if firm:
        stage = by_kind.get("stage", [])
        since = (
            " " + _tail(stage[0])
            if stage and stage[0]["text"] == firm["master_stage"]
            else ""
        )
        lines.append(f"Stage: {firm['master_stage'] or 'none in ALLEX'}{since}")
        if "status" not in by_kind:  # no status on record: what ALLEX itself knows
            facts = {
                "segment": firm["klass_segment"],
                "prio": firm["prio_v2"],
                "city": firm["city"],
                "decision": firm["review_decision"],
                "out reason": firm["out_reason"],
                "outreach": firm["outreach_status"],
                "outreach comment": firm["outreach_comment"],
                "next step": firm["next_step"],
                "note": firm["manual_note"],
                "owner": firm["target_owner"],
            }
            lines += [f"ALLEX {k}: {v}" for k, v in facts.items() if v not in (None, "")]
        for c in conn.execute(
            "SELECT * FROM contact_log WHERE domain = ? ORDER BY at DESC, id DESC LIMIT 3",
            (firm["domain"],),
        ):
            bits = [c["by"], c["channel"], c["result"], c["note"]]
            lines.append(
                f"ALLEX contact {_day(c['at'])}: " + ", ".join(b for b in bits if b)
            )
    for kind, label in LABELS.items():
        found = by_kind.get(kind, [])
        if len(found) == 1:
            lines.append(f"{label}: {found[0]['text']} {_tail(found[0])}")
        elif found:
            lines.append(f"{label}:")
            lines += [f"- {e['text']} {_tail(e)}" for e in found]
    old = conn.execute(
        "SELECT * FROM entries WHERE subject = ? AND (closed_at IS NOT NULL OR kind = 'history') ORDER BY date DESC, id DESC",
        (subject,),
    ).fetchall()
    if old and not history:
        lines.append(
            f"History: {len(old)} older entries, {_day(old[-1]['date'])} to {_day(old[0]['date'])} (look_up with history=true)"
        )
    elif old:
        lines.append("History, newest first (no longer current):")
        lines += [
            f"- [{e['kind']}] {e['text']} {_tail(e)}"
            + (f" replaced by #{e['replaced_by']}" if e["replaced_by"] else "")
            for e in old
        ]
    return "\n".join(lines)


def _groups(conn: sqlite3.Connection) -> list:
    return conn.execute(
        "SELECT text, count(*) AS n FROM entries WHERE kind = 'belongs to' AND closed_at IS NULL GROUP BY text ORDER BY n DESC, text"
    ).fetchall()


def _group(conn: sqlite3.Connection, group: str) -> str:
    subjects = [
        r["subject"]
        for r in conn.execute(
            "SELECT subject FROM entries WHERE kind = 'belongs to' AND closed_at IS NULL AND text = ?",
            (group,),
        )
    ]
    order = {s: i for i, s in enumerate(reversed(STAGES))} | {"": 50, "Hold": 60, "Lost": 70}
    rows = []
    for s in subjects:
        stage = _stage(conn, s)
        status = _current(conn, s, "status")
        text = f"{status[0]['text']} ({_day(status[0]['date'])})" if status else "no status"
        day = status[0]["date"] if status else ""
        rows.append((order.get(stage, 55), day, _name(conn, s), stage, text))
    rows.sort(key=lambda r: r[1], reverse=True)
    rows.sort(key=lambda r: r[0])
    return "\n".join(
        [f"Repuro > {group} ({len(rows)})"]
        + [f"- {name}{f' [{stage}]' if stage else ''}: {text}" for _, _, name, stage, text in rows]
    )


def look_up(conn: sqlite3.Connection, what: str = "", history: bool = False) -> str:
    q = " ".join((what or "").split()).lower()
    groups = _groups(conn)
    if q in ("", "repuro"):
        firms = conn.execute("SELECT count(*) FROM company_records").fetchone()[0]
        return "\n".join(
            ["Repuro"]
            + [f"- {g['text']}: {g['n']} records" for g in groups]
            + [f"- ALLEX firms: {firms}, look one up by name or domain"]
        )
    for g in groups:
        if q == g["text"].lower():
            return _group(conn, g["text"])
    return _record(conn, _resolve(conn, what), history)


def add_entry(
    conn: sqlite3.Connection,
    record: str,
    kind: str,
    text: str,
    date: str,
    source: str,
    by: str,
    replaces: list[int] | None = None,
) -> str:
    """Add one fact. Returns the line as stored, or raises Refused and changes nothing."""
    kind = (kind or "").strip().lower()
    text = " ".join((text or "").split()) if kind != "history" else (text or "").strip()
    source, by = (source or "").strip(), (by or "").strip()
    if kind not in KINDS:
        raise Refused(f"kind '{kind}' is unknown. Use one of: {', '.join(sorted(KINDS))}.")
    if not text:
        raise Refused("text is empty.")
    if not source:
        raise Refused("source is missing: name the mail, document, call or chat the fact comes from.")
    if not by:
        raise Refused("by is missing: name the person who said, decided or did it.")
    day = _iso(date)
    if kind != "history" and len(text) > MAX_CURRENT:
        raise Refused(
            f"text has {len(text)} characters, the limit is {MAX_CURRENT}. Keep the fact; the detail goes into kind 'history' or stays in the file."
        )
    if kind == "stage" and text not in STAGES + OFF_FUNNEL:
        raise Refused(f"stage '{text}' is unknown. ALLEX uses: {', '.join(STAGES + OFF_FUNNEL)}.")
    replaces = list(dict.fromkeys(replaces or []))
    conn.execute("BEGIN IMMEDIATE")
    try:
        exact, similar = find(conn, record)
        started = ""
        if kind == "name" and not exact:
            subject = re.sub(r"[^a-z0-9.]+", "-", (record or "").lower()).strip("-")
            if not subject:
                raise Refused("record is empty.")
            if find(conn, subject)[0]:
                raise Refused(f"the record [{subject}] exists already, use this id.")
            started = f"new record [{subject}]" + (
                f", not linked to: {_shown(conn, similar)}" if similar else ""
            )
        else:
            subject = _resolve(conn, record, write=True)
        firm = _firm(conn, subject)
        if kind == "stage" and not firm:
            raise Refused(f"{subject} is not a firm in ALLEX, so it has no stage. Use kind 'status'.")
        now = datetime.now().isoformat(timespec="seconds")
        current = _current(conn, subject, kind)
        same = [e for e in current if (e["text"], e["date"]) == (text, day)]
        if same and not replaces:
            conn.execute("ROLLBACK")
            return f"already there: {same[0]['text']} {_tail(same[0])}"
        if kind in SINGLE and current:
            if day < current[0]["date"]:
                raise Refused(
                    f"the current {kind} is newer: {current[0]['text']} {_tail(current[0])}. An older fact goes into kind 'history'."
                )
            replaces = list(dict.fromkeys(replaces + [e["id"] for e in current]))
        for i in replaces:
            old = conn.execute("SELECT subject, closed_at FROM entries WHERE id = ?", (i,)).fetchone()
            if not old or old["subject"] != subject or old["closed_at"]:
                raise Refused(f"#{i} is not a current entry of {_name(conn, subject)}.")
        new = conn.execute(
            "INSERT INTO entries (subject, kind, text, date, source, by, added_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (subject, kind, text, day, source, by, now),
        ).lastrowid
        for i in replaces:
            conn.execute("UPDATE entries SET closed_at = ?, replaced_by = ? WHERE id = ?", (now, new, i))
        if kind == "stage" and firm["master_stage"] != text:
            number = STAGES.index(text) + 1 if text in STAGES else None
            for field, value in (("master_stage", text), ("master_stage_no", number)):
                if firm[field] != value:
                    conn.execute(f"UPDATE company_records SET {field} = ? WHERE domain = ?", (value, firm["domain"]))
                    conn.execute(
                        "INSERT INTO activity_log (domain, actor, field, old_value, new_value) VALUES (?, ?, ?, ?, ?)",
                        (firm["domain"], by.lower(), field, firm[field], value),
                    )
        stored = conn.execute("SELECT * FROM entries WHERE id = ?", (new,)).fetchone()
        name = _name(conn, subject)
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    gone = f"; moved to history: {', '.join(f'#{i}' for i in replaces)}" if replaces else ""
    line = f"added to {name}: [{kind}] {stored['text']} {_tail(stored)}{gone}"
    return f"{line}\n{started}" if started else line


def _as_owner(path: str) -> None:
    """On the server the call arrives as root; take the rights of the database's owner, so that no file
    next to the database ever belongs to root and locks the dashboard out."""
    if os.name == "posix" and os.geteuid() == 0:
        st = os.stat(path)
        os.setgid(st.st_gid)
        os.setuid(st.st_uid)


def answer(path: str, request: dict) -> str:
    """Carry out one request; raises Refused with the reason."""
    if not os.path.isfile(path):
        raise Refused(f"no database at {path}.")
    want = dict(request)
    do = want.pop("do", "")
    calls = {"look_up": look_up, "add_entry": add_entry}
    if do not in calls:
        raise Refused(f"'{do}' is unknown. Use look_up or add_entry.")
    conn = connect(path)
    try:
        return calls[do](conn, **want)
    except TypeError as exc:
        raise Refused(f"the request does not fit {do}: {exc}") from exc
    except sqlite3.OperationalError as exc:
        raise Refused(f"the database did not answer ({exc}). Nothing was changed.") from exc
    finally:
        conn.close()


def main() -> None:
    ap = argparse.ArgumentParser(description="One look-up or one new entry in the Repuro records.")
    ap.add_argument("--db", default=os.environ.get("PIPELINE_DB_PATH") or "/data/pipeline.db")
    db_path = ap.parse_args().db
    try:
        request = json.loads(sys.stdin.read())
        if not isinstance(request, dict):
            raise ValueError("not an object")
        if os.path.isfile(db_path):
            _as_owner(db_path)
        out = {"ok": True, "text": answer(db_path, request)}
    except Refused as exc:
        out = {"ok": False, "text": str(exc)}
    except ValueError as exc:
        out = {"ok": False, "text": f"the request is no JSON object: {exc}"}
    except Exception as exc:  # the caller always gets one line; add_entry has rolled back by now
        out = {"ok": False, "text": f"error in the records: {type(exc).__name__}: {exc}. Nothing was changed."}
    print(json.dumps(out))


if __name__ == "__main__":
    main()
