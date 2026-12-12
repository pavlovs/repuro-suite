# -*- coding: utf-8 -*-
"""Operational layer for /repuro:negotiate — SPEC §12 (v4 hardening, 2026-07-10).

Subcommands (all local, stdlib-only, additive writes only):
    migrate                       create §12 tables + columns (WAL-safe backup first)
    watch [--brief] [--days N]    deal-health monitor: milestones, open items,
                                  unlogged interactions, relationship-cold,
                                  stale mirror, missing next steps
    triage <stakeholder> [--mark-read ids --note "..."]   trail skim->read workflow
    trail-add <stakeholder> --source S --date D --subject S [...]
    milestone add|list|set-status
    open-item add|list|resolve
    position add|list|confirm     three-tier terms (preferred/fallback/walk-away
                                  + their_position/prio, SPEC-OFFER §4)
    round add|list|review         quick round capture + self-rating review;
                                  list groups by CHANNEL (pick the reply channel
                                  from evidence — Lion 2026-07: calls won,
                                  emails escalated)
    offer add|list|set-status     append-only offer-event ledger with canonical
                                  bucket terms (SPEC-OFFER-NEGOTIATION-TAB §2-§4)
    prediction add|list|occurred|resolved
                                  expected-objection ledger with outcome flags
                                  (accuracy reviewable; stale predictions decay)

Watch also flags UNRESOLVED verification markers ("zu verifizieren", UNVERIFIED)
in round/offer text — a marker is a blocking TODO, never a footnote.

Morning-brief integration: `watch --brief` prints nothing when all quiet,
pre-formatted alert lines otherwise (same contract as Steuer deadlines.py).
Design rule (codex 2026-07-10): silence must mean VERIFIED-quiet — malformed
dates, unparseable signals, and degraded data sources are ALERTS, not skips.
Companion gate: validate_negotiation.py (per-strategy, blocks delivery).
Regression tests: test_negotiate_ops.py.
"""

import argparse
import json
import re
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "dealroom.db"
DEFAULT_HUBSPOT = Path(r"C:\Users\X1\Documents\CLAUDE_COWORK\repuro-data\hubspot.db")

# unresolved-verification markers in ledger text: each is a blocking TODO, not
# a footnote (2026-07-21 Lion lesson — see collect_watch)
VERIFY_MARKER_RX = re.compile(
    r"(?i)zu\s+verifizieren|verifizieren\s*[\]\)]|noch\s+zu\s+pr(?:ü|ue)fen|UNVERIFIED"
)

MIGRATE_DDL = """
CREATE TABLE IF NOT EXISTS negotiation_milestones (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  strategy_id INTEGER NOT NULL,
  date TEXT NOT NULL,
  label TEXT NOT NULL,
  side TEXT DEFAULT 'both' CHECK (side IN ('ours','theirs','both')),
  consequence TEXT,
  status TEXT DEFAULT 'pending' CHECK (status IN ('pending','met','missed','moved')),
  created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS negotiation_open_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  strategy_id INTEGER NOT NULL,
  item TEXT NOT NULL,
  owner TEXT NOT NULL CHECK (owner IN ('us','them')),
  due TEXT,
  status TEXT DEFAULT 'open' CHECK (status IN ('open','resolved')),
  resolution TEXT,
  created_at TEXT DEFAULT (datetime('now')),
  resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS strategy_parties (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  strategy_id INTEGER NOT NULL,
  stakeholder_id INTEGER NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('primary','co_seller','advisor','influencer')),
  notes TEXT,
  UNIQUE (strategy_id, stakeholder_id)
);
CREATE TABLE IF NOT EXISTS negotiation_positions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  strategy_id INTEGER NOT NULL,
  term TEXT NOT NULL,
  preferred TEXT NOT NULL,
  fallback TEXT,
  walk_away TEXT,
  escalation_required INTEGER DEFAULT 0,
  roman_confirmed INTEGER DEFAULT 0,
  status TEXT DEFAULT 'open' CHECK (status IN ('open','agreed','conceded','escalated')),
  created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS negotiation_offers (
  id INTEGER PRIMARY KEY,
  strategy_id INTEGER NOT NULL REFERENCES negotiation_strategies(id),
  round_id INTEGER REFERENCES negotiation_rounds(id),
  side TEXT NOT NULL CHECK(side IN ('ours','theirs')),
  date TEXT NOT NULL,
  label TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('sent','received','accepted','signed','superseded','withdrawn')),
  source_doc TEXT,
  note TEXT,
  created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS negotiation_offer_terms (
  id INTEGER PRIMARY KEY,
  offer_id INTEGER NOT NULL REFERENCES negotiation_offers(id),
  term_key TEXT NOT NULL,
  label TEXT,
  value_num REAL,
  unit TEXT,
  value_text TEXT,
  note TEXT
);
CREATE TABLE IF NOT EXISTS negotiation_predictions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  strategy_id INTEGER NOT NULL,
  round_id INTEGER,
  objection TEXT NOT NULL,
  tag TEXT DEFAULT 'profile',
  counter TEXT NOT NULL,
  occurred TEXT,
  resolved_at TEXT,
  created_at TEXT DEFAULT (datetime('now'))
);
"""
# additive column adds; each guarded because ALTER has no IF NOT EXISTS
MIGRATE_COLUMNS = [
    ("negotiation_rounds", "counterparty_id", "INTEGER"),
    ("negotiation_rounds", "signals", "TEXT"),
    ("negotiation_strategies", "closed_reason", "TEXT"),
    ("communication_trail", "triage_note", "TEXT"),
    ("negotiation_positions", "their_position", "TEXT"),
    ("negotiation_positions", "prio", "TEXT"),
]
# table -> columns that must exist for the module to work; a PRE-EXISTING
# table with the right name but wrong shape must fail the migration report
# (codex loop-2 #4)
MIGRATE_TABLE_COLUMNS = {
    "negotiation_milestones": {
        "id",
        "strategy_id",
        "date",
        "label",
        "side",
        "consequence",
        "status",
    },
    "negotiation_open_items": {
        "id",
        "strategy_id",
        "item",
        "owner",
        "due",
        "status",
        "resolution",
    },
    "strategy_parties": {"id", "strategy_id", "stakeholder_id", "role"},
    "negotiation_positions": {
        "id",
        "strategy_id",
        "term",
        "preferred",
        "fallback",
        "walk_away",
        "roman_confirmed",
        "status",
    },
    "negotiation_offers": {
        "id",
        "strategy_id",
        "round_id",
        "side",
        "date",
        "label",
        "status",
        "source_doc",
        "note",
    },
    "negotiation_offer_terms": {
        "id",
        "offer_id",
        "term_key",
        "label",
        "value_num",
        "unit",
        "value_text",
        "note",
    },
    "negotiation_predictions": {
        "id",
        "strategy_id",
        "round_id",
        "objection",
        "tag",
        "counter",
        "occurred",
        "resolved_at",
    },
}
MIGRATE_TABLES = tuple(MIGRATE_TABLE_COLUMNS)


DATE_RX = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _iso(d):
    """ISO read of stored TEXT dates: date or None (caller must treat None on a
    REQUIRED date as an alert, never as a silent skip). Accepts YYYY-MM-DD with
    an optional timestamp tail; '2026-07-10garbage' is None (codex loop-2 #5)."""
    if not d:
        return None
    s = str(d)
    if not re.match(r"^\d{4}-\d{2}-\d{2}($|[T ])", s):
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def _valid_date(s, flag):
    """Strict write-path gate: exactly YYYY-MM-DD or exit — fromisoformat alone
    also accepts '20260710' and ISO week dates (codex loop-2 #7)."""
    if not s or not DATE_RX.match(s):
        sys.exit(f"{flag} must be an ISO date (YYYY-MM-DD), got: {s!r}")
    try:
        date.fromisoformat(s)
    except ValueError:
        sys.exit(f"{flag} is not a real calendar date: {s!r}")
    return s


def _connect(db, readonly=False):
    if readonly:
        con = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
    else:
        con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    return con


def resolve_stakeholder(con, ident):
    """int id or unique name substring -> (id, name). Ambiguity/miss exits."""
    if str(ident).isdigit():
        row = con.execute(
            "SELECT id, name FROM stakeholders WHERE id=?", (int(ident),)
        ).fetchone()
        if not row:
            sys.exit(f"no stakeholder with id {ident}")
        return row["id"], row["name"]
    hits = con.execute(
        "SELECT id, name FROM stakeholders WHERE name LIKE ?", (f"%{ident}%",)
    ).fetchall()
    if len(hits) == 1:
        return hits[0]["id"], hits[0]["name"]
    if not hits:
        sys.exit(f"no stakeholder matching '{ident}'")
    sys.exit("ambiguous: " + ", ".join(f"{h['id']}={h['name']}" for h in hits))


# --------------------------------------------------------------------------
def _backup_db(db):
    """WAL-safe snapshot via SQLite's backup API into a UNIQUE file (codex
    finding 3: shutil.copy2 can miss WAL pages; same-second reruns must not
    overwrite an earlier backup)."""
    backup_dir = db.parent / "backups"
    backup_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    n, target = 0, backup_dir / f"dealroom_pre_migrate_{stamp}.db"
    while target.exists():
        n += 1
        target = backup_dir / f"dealroom_pre_migrate_{stamp}_{n}.db"
    src = sqlite3.connect(db)
    dst = sqlite3.connect(target)
    with dst:
        src.backup(dst)
    dst.close()
    src.close()
    return target


def _widen_status_check(con):
    """The pre-§12 strategies table CHECKs status IN (active|superseded|closed);
    the phase model adds 'executing'. SQLite cannot ALTER a CHECK — rebuild the
    table (create patched copy, move rows, swap) inside one transaction.
    Found live 2026-07-10: additive column migration alone left the CHECK behind."""
    row = con.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='negotiation_strategies'"
    ).fetchone()
    if not row or "'executing'" in row[0] or "CHECK" not in row[0].upper():
        return False
    patched = re.sub(
        r"CHECK\s*\(\s*status\s+IN\s*\([^)]*\)\s*\)",
        "CHECK(status IN ('active','executing','superseded','closed'))",
        row[0],
        flags=re.IGNORECASE,
    )
    if patched == row[0]:
        sys.exit(
            "cannot widen status CHECK automatically — negotiation_strategies DDL "
            "has an unexpected shape; widen it manually"
        )
    patched = patched.replace(
        "CREATE TABLE negotiation_strategies",
        "CREATE TABLE negotiation_strategies_new",
        1,
    )
    cols = [r[1] for r in con.execute("PRAGMA table_info(negotiation_strategies)")]
    collist = ", ".join(cols)
    con.execute("BEGIN")
    con.execute(patched)
    con.execute(
        f"INSERT INTO negotiation_strategies_new ({collist}) "
        f"SELECT {collist} FROM negotiation_strategies"
    )
    con.execute("DROP TABLE negotiation_strategies")
    con.execute(
        "ALTER TABLE negotiation_strategies_new RENAME TO negotiation_strategies"
    )
    con.execute("COMMIT")
    return True


def cmd_migrate(args):
    db = Path(args.db)
    if not db.exists():
        sys.exit(f"DB not found: {db}")
    backup = _backup_db(db)
    con = _connect(db)
    widened = _widen_status_check(con)
    con.executescript(MIGRATE_DDL)
    added_cols = []
    for table, col, typ in MIGRATE_COLUMNS:
        cols = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        if col not in cols:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
            added_cols.append(f"{table}.{col}")
    con.commit()
    # post-verify: report success ONLY on a complete schema (codex finding 4 —
    # the migration is idempotent, so a partial failure is fixed by re-running,
    # but it must never be REPORTED as ok)
    have = {
        r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    missing = [t for t in MIGRATE_TABLES if t not in have]
    for table, need_cols in MIGRATE_TABLE_COLUMNS.items():
        if table not in have:
            continue
        got = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        missing += [f"{table}.{c}" for c in sorted(need_cols - got)]
    for table, col, _ in MIGRATE_COLUMNS:
        if col not in {r[1] for r in con.execute(f"PRAGMA table_info({table})")}:
            missing.append(f"{table}.{col}")
    con.close()
    if missing:
        sys.exit(f"migration INCOMPLETE, re-run: missing {missing} (backup: {backup})")
    print(
        json.dumps(
            {
                "ok": True,
                "backup": str(backup),
                "columns_added": added_cols,
                "status_check_widened": widened,
            },
            ensure_ascii=False,
        )
    )


# --------------------------------------------------------------------------
def collect_watch(db, hubspot, days=7, today=None):
    """Pure collection pass -> (alerts, notes). Printing lives in cmd_watch.
    ALERT = needs action / broken data; note = context. Anything malformed on a
    live strategy is an ALERT — a skipped check must never read as quiet."""
    today = today or date.today()
    horizon = today + timedelta(days=days)
    con = _connect(db, readonly=True)
    have = {
        r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    alerts, notes = [], []

    strategies = con.execute(
        "SELECT s.id, s.stakeholder_id, s.context_ref, s.status, "
        "st.name AS who FROM negotiation_strategies s "
        "JOIN stakeholders st ON st.id = s.stakeholder_id "
        "WHERE s.status IN ('active','executing')"
    ).fetchall()

    for s in strategies:
        tag = f"{s['context_ref']}/{s['who'].split()[-1]} (S{s['id']}, {s['status']})"

        # milestones — malformed dates are alerts, not skips
        future_pending = 0
        if "negotiation_milestones" in have:
            for m in con.execute(
                "SELECT id, date, label, side, consequence, status "
                "FROM negotiation_milestones WHERE strategy_id=? AND status='pending'",
                (s["id"],),
            ):
                d = _iso(m["date"])
                if d is None:
                    alerts.append(
                        f"{tag}: milestone {m['id']} has unparseable date "
                        f"{m['date']!r} — fix it (watch is blind to it)"
                    )
                    continue
                if d < today:
                    alerts.append(
                        f"{tag}: milestone OVERDUE {m['date']} — {m['label']}"
                        + (
                            f" | consequence: {m['consequence']}"
                            if m["consequence"]
                            else ""
                        )
                    )
                elif d <= horizon:
                    alerts.append(
                        f"{tag}: milestone in {(d - today).days}d ({m['date']}) — {m['label']}"
                    )
                    future_pending += 1
                else:
                    future_pending += 1
        if s["status"] == "executing" and future_pending == 0:
            alerts.append(
                f"{tag}: EXECUTING with no future milestone — deal is in its riskiest "
                f"phase with no deadline map (run milestone add)"
            )

        # open items
        if "negotiation_open_items" in have:
            for o in con.execute(
                "SELECT id, item, owner, due FROM negotiation_open_items "
                "WHERE strategy_id=? AND status='open'",
                (s["id"],),
            ):
                side = "WE owe" if o["owner"] == "us" else "THEY owe"
                if o["due"]:
                    d = _iso(o["due"])
                    if d is None:
                        alerts.append(
                            f"{tag}: open item {o['id']} has unparseable due date "
                            f"{o['due']!r} — fix it"
                        )
                    elif d < today:
                        alerts.append(
                            f"{tag}: open item PAST DUE ({side}): {o['item']}"
                        )
                    elif d <= horizon:
                        notes.append(
                            f"{tag}: open item due {o['due']} ({side}): {o['item']}"
                        )
                else:
                    notes.append(
                        f"{tag}: open item without due date ({side}): {o['item']}"
                    )

        # rounds vs trail: unlogged interactions + cold seller + stuck strategy
        last_round = con.execute(
            "SELECT MAX(date) FROM negotiation_rounds WHERE strategy_id=? OR stakeholder_id=?",
            (s["id"], s["stakeholder_id"]),
        ).fetchone()[0]
        last_trail = con.execute(
            "SELECT MAX(date) FROM communication_trail WHERE stakeholder_id=?",
            (s["stakeholder_id"],),
        ).fetchone()[0]
        lr, lt = _iso(last_round), _iso(last_trail)
        if lr and lt and lt > lr:
            alerts.append(
                f"{tag}: interaction on {last_trail} newer than last logged round "
                f"({last_round}) — ledger stale, run: /repuro:negotiate {s['context_ref']} round"
            )
        if s["status"] == "executing":
            if lt is None:
                alerts.append(
                    f"{tag}: EXECUTING with no dated contact in the trail at all — "
                    f"trail empty or dates unparseable"
                )
            elif (today - lt).days > 7:
                alerts.append(
                    f"{tag}: no contact for {(today - lt).days}d during EXECUTING — "
                    f"relationship-cold risk (seller withdrawal precedes the formal no)"
                )
        if lr and (today - lr).days > 21:
            notes.append(f"{tag}: no round logged in {(today - lr).days}d")

        # signals of the TRUE latest rounds (codex finding 5: stale signals on an
        # older round must not stand in for the latest interaction)
        rows = con.execute(
            "SELECT date, signals FROM negotiation_rounds "
            "WHERE (strategy_id=? OR stakeholder_id=?) AND date IS NOT NULL "
            "ORDER BY date DESC LIMIT 2",
            (s["id"], s["stakeholder_id"]),
        ).fetchall()
        parsed = []
        for r in rows:
            if r["signals"] is None:
                parsed.append(None)  # pre-signals round — legitimate
                continue
            try:
                sig = json.loads(r["signals"])
                if not isinstance(sig, dict):
                    raise ValueError
                parsed.append(sig)
            except (ValueError, TypeError):
                alerts.append(
                    f"{tag}: unparseable signals JSON on round dated {r['date']} — fix it"
                )
                parsed.append(None)
        if parsed and parsed[0] is not None:
            if parsed[0].get("next_step_committed") is not True:
                alerts.append(
                    f"{tag}: last interaction closed WITHOUT a committed next step"
                )
            if (
                len(parsed) == 2
                and parsed[1] is not None
                and parsed[0].get("pricing_deferred")
                and parsed[1].get("pricing_deferred")
            ):
                alerts.append(
                    f"{tag}: pricing deferred 2 rounds in a row — stall pattern"
                )

        # unresolved verification markers (2026-07-21: Lion — a "gegen
        # Angebots-PDF verifizieren" caveat sat in a round for days and shipped
        # into a reply draft as if verified; a marker is a blocking TODO)
        for r in con.execute(
            "SELECT id, round_no, we_asked, they_asked, we_gave, they_gave, "
            "outcome, next_step FROM negotiation_rounds WHERE strategy_id=?",
            (s["id"],),
        ):
            for field in (
                "we_asked",
                "they_asked",
                "we_gave",
                "they_gave",
                "outcome",
                "next_step",
            ):
                if r[field] and VERIFY_MARKER_RX.search(r[field]):
                    alerts.append(
                        f"{tag}: UNRESOLVED verification marker in round "
                        f"{r['round_no']} (id {r['id']}, {field}) — check the "
                        f"primary document, then reword the entry"
                    )
        for o in con.execute(
            "SELECT o.id, o.label, o.note FROM negotiation_offers o "
            "WHERE o.strategy_id=?",
            (s["id"],),
        ):
            for field in ("label", "note"):
                if o[field] and VERIFY_MARKER_RX.search(o[field]):
                    alerts.append(
                        f"{tag}: UNRESOLVED verification marker on offer "
                        f"{o['id']} ({field}) — check the source doc, then reword"
                    )

    # global: hubspot mirror health — degraded source = ALERT while anything is live
    hs = Path(hubspot)
    if strategies:
        if not hs.exists():
            alerts.append(
                f"hubspot mirror MISSING at {hs} — trail/first-contact guarantees "
                f"are degraded for every live strategy"
            )
        else:
            age = (datetime.now() - datetime.fromtimestamp(hs.stat().st_mtime)).days
            if age > 30:
                alerts.append(
                    f"hubspot mirror is {age}d old — refresh it (first-contact and "
                    f"trail-coverage checks degrade silently)"
                )
    con.close()
    return alerts, notes


def cmd_watch(args):
    alerts, notes = collect_watch(args.db, args.hubspot, args.days)
    if args.brief:
        for a in alerts:
            print(f"- {a}")
        return  # quiet when nothing burns (brief contract)
    n_live = len(
        _connect(args.db, readonly=True)
        .execute(
            "SELECT id FROM negotiation_strategies WHERE status IN ('active','executing')"
        )
        .fetchall()
    )
    print(f"NEGOTIATION WATCH — {date.today().isoformat()} ({n_live} live strategies)")
    if not n_live:
        print("no active/executing strategies")
    for a in alerts:
        print(f"ALERT  {a}")
    for i in notes:
        print(f"note   {i}")
    if n_live and not alerts and not notes:
        print("all quiet")


# --------------------------------------------------------------------------
def cmd_triage(args):
    con = _connect(args.db)
    sid, name = resolve_stakeholder(con, args.stakeholder)
    if args.mark_read:
        if not args.note:
            sys.exit(
                "--note is mandatory with --mark-read (one line: what the batch was)"
            )
        ids = [int(x) for x in re.split(r"[,\s]+", args.mark_read) if x.strip()]
        q = ",".join("?" * len(ids))
        cur = con.execute(
            f"UPDATE communication_trail SET read_status='read', triage_note=? "
            f"WHERE stakeholder_id=? AND id IN ({q}) AND read_status != 'read'",
            [args.note, sid] + ids,
        )
        con.commit()
        print(f"marked {cur.rowcount} item(s) read for {name} — note: {args.note}")
        remaining = con.execute(
            "SELECT COUNT(*) FROM communication_trail "
            "WHERE stakeholder_id=? AND read_status != 'read'",
            (sid,),
        ).fetchone()[0]
        print(f"remaining non-read: {remaining}")
        con.close()
        return
    rows = con.execute(
        "SELECT id, source, date, direction, subject, read_status "
        "FROM communication_trail WHERE stakeholder_id=? AND read_status != 'read' "
        "ORDER BY source, date",
        (sid,),
    ).fetchall()
    con.close()
    if not rows:
        print(f"trail for {name}: nothing to triage (all read)")
        return
    print(f"TRIAGE {name} — {len(rows)} non-read item(s). Read/skim each, then:")
    print(f'  negotiate_ops.py triage {sid} --mark-read <ids> --note "<what it was>"')
    cur_src = None
    for r in rows:
        if r["source"] != cur_src:
            cur_src = r["source"]
            print(f"[{cur_src}]")
        print(
            f"  {r['id']:>4}  {r['date'] or '?':<12} {r['direction'] or '?':<4} "
            f"{(r['subject'] or '')[:70]}"
        )


def cmd_trail_add(args):
    con = _connect(args.db)
    sid, name = resolve_stakeholder(con, args.stakeholder)
    con.execute(
        "INSERT INTO communication_trail "
        "(stakeholder_id, source, ref, date, direction, subject, read_status) "
        "VALUES (?,?,?,?,?,?,?)",
        (
            sid,
            args.source,
            args.ref or "",
            args.date,
            args.direction,
            args.subject,
            "unread" if args.unread else "read",
        ),
    )
    con.commit()
    con.close()
    print(f"trail item added for {name}: {args.source} {args.date} — {args.subject}")


# --------------------------------------------------------------------------
def cmd_milestone(args):
    con = _connect(args.db)
    if args.action == "add":
        con.execute(
            "INSERT INTO negotiation_milestones (strategy_id, date, label, side, consequence) "
            "VALUES (?,?,?,?,?)",
            (args.strategy, args.date, args.label, args.side, args.consequence),
        )
        con.commit()
        print(f"milestone added: S{args.strategy} {args.date} — {args.label}")
    elif args.action == "set-status":
        # transition guard (codex finding 10): only pending milestones move;
        # correcting a wrong terminal state = insert a new milestone row
        cur = con.execute(
            "UPDATE negotiation_milestones SET status=? WHERE id=? AND status='pending'",
            (args.status, args.id),
        )
        con.commit()
        print(
            f"milestone {args.id} -> {args.status}"
            if cur.rowcount
            else f"no-op: milestone {args.id} not found or not pending (terminal "
            f"states are immutable — add a new row to correct)"
        )
    else:  # list
        q = "SELECT * FROM negotiation_milestones"
        rows = (
            con.execute(q + " WHERE strategy_id=? ORDER BY date", (args.strategy,))
            if args.strategy
            else con.execute(q + " ORDER BY strategy_id, date")
        ).fetchall()
        for r in rows:
            print(
                f"{r['id']:>3} S{r['strategy_id']} {r['date']} [{r['status']:<7}] "
                f"({r['side']}) {r['label']}"
                + (f" | {r['consequence']}" if r["consequence"] else "")
            )
    con.close()


def cmd_open_item(args):
    con = _connect(args.db)
    if args.action == "add":
        con.execute(
            "INSERT INTO negotiation_open_items (strategy_id, item, owner, due) "
            "VALUES (?,?,?,?)",
            (args.strategy, args.item, args.owner, args.due),
        )
        con.commit()
        print(f"open item added: S{args.strategy} [{args.owner}] {args.item}")
    elif args.action == "resolve":
        # only open items resolve; a second resolve is a no-op, never an overwrite
        cur = con.execute(
            "UPDATE negotiation_open_items SET status='resolved', resolution=?, "
            "resolved_at=datetime('now') WHERE id=? AND status='open'",
            (args.resolution or "", args.id),
        )
        con.commit()
        print(
            f"item {args.id} resolved"
            if cur.rowcount
            else f"no-op: item {args.id} not found or already resolved"
        )
    else:  # list
        q = (
            "SELECT * FROM negotiation_open_items WHERE status='open'"
            + (" AND strategy_id=?" if args.strategy else "")
            + " ORDER BY owner, due"
        )
        rows = con.execute(q, (args.strategy,) if args.strategy else ()).fetchall()
        for r in rows:
            print(
                f"{r['id']:>3} S{r['strategy_id']} [{'WE owe' if r['owner'] == 'us' else 'THEY owe'}] "
                f"due {r['due'] or '—'}: {r['item']}"
            )
    con.close()


def cmd_position(args):
    con = _connect(args.db)
    if args.action == "add":
        con.execute(
            "INSERT INTO negotiation_positions "
            "(strategy_id, term, preferred, fallback, walk_away, escalation_required, "
            "their_position, prio) VALUES (?,?,?,?,?,?,?,?)",
            (
                args.strategy,
                args.term,
                args.preferred,
                args.fallback,
                args.walk_away,
                1 if args.escalation else 0,
                args.their_position,
                args.prio,
            ),
        )
        con.commit()
        print(
            f"position added (UNCONFIRMED — needs Roman): S{args.strategy} {args.term}"
        )
    elif args.action == "confirm":
        # Only on Roman's explicit instruction — the skill enforces this rule.
        cur = con.execute(
            "UPDATE negotiation_positions SET roman_confirmed=1 WHERE id=?", (args.id,)
        )
        con.commit()
        print(f"position {args.id} confirmed" if cur.rowcount else "no such id")
    else:  # list
        q = "SELECT * FROM negotiation_positions" + (
            " WHERE strategy_id=?" if args.strategy else ""
        )
        rows = con.execute(q, (args.strategy,) if args.strategy else ()).fetchall()
        cols = {r[1] for r in con.execute("PRAGMA table_info(negotiation_positions)")}
        migrated = {"their_position", "prio"} <= cols
        for r in rows:
            conf = "OK Roman" if r["roman_confirmed"] else "UNCONFIRMED"
            prio = r["prio"] if migrated and r["prio"] else None
            print(
                f"{r['id']:>3} S{r['strategy_id']} [{r['status']}, {conf}"
                + (f", prio {prio}" if prio else "")
                + f"] {r['term']}"
            )
            print(f"      preferred: {r['preferred']}")
            if r["fallback"]:
                print(f"      fallback:  {r['fallback']}")
            if r["walk_away"]:
                print(f"      walk-away: {r['walk_away']}")
            if migrated and r["their_position"]:
                print(f"      their pos: {r['their_position']}")
    con.close()


# --------------------------------------------------------------------------
def cmd_round(args):
    con = _connect(args.db)
    if args.action == "add":
        strategy = con.execute(
            "SELECT stakeholder_id FROM negotiation_strategies WHERE id=?",
            (args.strategy,),
        ).fetchone()
        if not strategy:
            sys.exit(f"no strategy {args.strategy}")
        n = con.execute(
            "SELECT COALESCE(MAX(round_no),0)+1 FROM negotiation_rounds WHERE strategy_id=?",
            (args.strategy,),
        ).fetchone()[0]
        signals = None
        if args.signals:
            try:
                parsed = json.loads(args.signals)
                if not isinstance(parsed, dict):
                    raise ValueError
                signals = json.dumps(parsed, ensure_ascii=False)
            except ValueError:
                sys.exit("--signals must be a JSON object")
        cur = con.execute(
            "INSERT INTO negotiation_rounds (strategy_id, stakeholder_id, round_no, date, "
            "channel, we_asked, they_asked, we_gave, they_gave, outcome, next_step, "
            "counterparty_id, signals) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                args.strategy,
                strategy["stakeholder_id"],
                n,
                args.date,
                args.channel,
                args.we_asked or "",
                args.they_asked or "",
                args.we_gave or "",
                args.they_gave or "",
                args.outcome or "",
                args.next_step or "",
                args.counterparty,
                signals,
            ),
        )
        con.commit()
        print(f"round {n} added (id {cur.lastrowid}) for S{args.strategy} {args.date}")
        if args.we_gave and not args.they_gave:
            print(
                "WARNING C1: we gave without logged reciprocity — flag it in the review"
            )
        if not args.next_step:
            print(
                "WARNING: no next step — Gong stall predictor #1; commit one or log why"
            )
    elif args.action == "list":
        # chronological table + channel grouping (2026-07-21 Lion lesson: every
        # breakthrough came via call/video, every escalation via email — the
        # pattern was invisible until hand-assembled; this makes it one command)
        where, params = "", ()
        if args.strategy:
            where, params = "WHERE strategy_id=?", (args.strategy,)
        rows = con.execute(
            f"SELECT id, strategy_id, round_no, date, channel, outcome "
            f"FROM negotiation_rounds {where} ORDER BY date, round_no",
            params,
        ).fetchall()
        for r in rows:
            print(
                f"R{r['round_no']:>2} (id {r['id']:>3}) S{r['strategy_id']} "
                f"{r['date']} [{(r['channel'] or '—'):<11}] "
                f"{(r['outcome'] or '')[:100]}"
            )
        by_channel = {}
        for r in rows:
            by_channel.setdefault(r["channel"] or "—", []).append(r)
        if by_channel:
            print(
                "\nCHANNEL PATTERN (read outcomes per channel before picking "
                "the reply channel):"
            )
            for ch, rs in sorted(by_channel.items(), key=lambda kv: -len(kv[1])):
                print(f"  {ch}: {len(rs)} round(s)")
                for r in rs:
                    print(f"      {r['date']}  {(r['outcome'] or '')[:90]}")
    else:  # review
        con.execute(
            "INSERT INTO negotiation_round_reviews (round_id, went_well, went_wrong, "
            "lesson, self_rating) VALUES (?,?,?,?,?)",
            (args.id, args.went_well, args.went_wrong, args.lesson, args.rating),
        )
        con.commit()
        print(f"review saved for round id {args.id} (self-rating {args.rating}/5)")
    con.close()


def cmd_prediction(args):
    """Prediction ledger: log expected objections, mark them occurred/resolved.
    Closes the loop the module was missing (2026-07-21 Lion): predictions were
    write-only — no way to record that one fired, so accuracy was never
    reviewable and stale predictions looked current."""
    con = _connect(args.db)
    if args.action == "add":
        if not con.execute(
            "SELECT id FROM negotiation_strategies WHERE id=?", (args.strategy,)
        ).fetchone():
            con.close()
            sys.exit(f"no strategy {args.strategy}")
        cur = con.execute(
            "INSERT INTO negotiation_predictions (strategy_id, round_id, "
            "objection, tag, counter) VALUES (?,?,?,?,?)",
            (args.strategy, args.round_id, args.objection, args.tag, args.counter),
        )
        con.commit()
        print(f"prediction {cur.lastrowid} added for S{args.strategy} [{args.tag}]")
    elif args.action == "occurred":
        cur = con.execute(
            "UPDATE negotiation_predictions SET occurred=? WHERE id=? "
            "AND occurred IS NULL",
            (args.date or date.today().isoformat(), args.id),
        )
        con.commit()
        print(
            f"prediction {args.id} marked occurred"
            if cur.rowcount
            else f"no-op: prediction {args.id} not found or already occurred"
        )
    elif args.action == "resolved":
        cur = con.execute(
            "UPDATE negotiation_predictions SET resolved_at=? WHERE id=? "
            "AND resolved_at IS NULL",
            (args.date or date.today().isoformat(), args.id),
        )
        con.commit()
        print(
            f"prediction {args.id} marked resolved"
            if cur.rowcount
            else f"no-op: prediction {args.id} not found or already resolved"
        )
    else:  # list
        where, params = "", ()
        if args.strategy:
            where, params = "WHERE strategy_id=?", (args.strategy,)
        for r in con.execute(
            f"SELECT * FROM negotiation_predictions {where} ORDER BY id", params
        ):
            state = (
                f"OCCURRED {r['occurred']}"
                if r["occurred"]
                else ("resolved " + r["resolved_at"] if r["resolved_at"] else "open")
            )
            print(f"{r['id']:>3} S{r['strategy_id']} [{r['tag']}] ({state})")
            print(f"      objection: {r['objection']}")
            print(f"      counter:   {r['counter']}")
    con.close()


# --------------------------------------------------------------------------
# offer-event ledger (SPEC-OFFER-NEGOTIATION-TAB §2-§4). Append-only: one row
# per package on the table; corrections = new event, NEVER an UPDATE of terms.
CANON_TERM_LABELS = {
    "purchase_price_upfront": "Sofort",
    "earnout_max": "EO max",
    "earnout_threshold": "EO-Schwelle",
    "earnout_multiple": "EO-Multiple",
    "ev_total_max": "Gesamt max",
    "rueckbeteiligung": "Rückbeteiligung",
    "gf_salary": "GF-Gehalt/Tantieme",
    "multiple": "Multiple",
    "other": None,  # free rows — label mandatory via "other:<Label>=..." syntax
}
OFFER_ADD_STATUSES = ("sent", "received", "accepted", "signed")
OFFER_SET_STATUSES = ("superseded", "accepted", "signed", "withdrawn")

GERMAN_THOUSANDS_RX = re.compile(r"^\d{1,3}(\.\d{3})+$")


def _parse_term_value(raw):
    """Term value -> (value_num, value_text), exactly one of them set.
    German decimal commas accepted ('2,75' -> 2.75); dot decimals too
    ('2.75' -> 2.75). AMBIGUITY RULE: a value matching ^\\d{1,3}(\\.\\d{3})+$
    ('3.400', '5.957.500') is German THOUSANDS -> 3400 / 5957500, never 3.4.
    Mixed German form '3.400,50' -> 3400.5. Anything non-numeric -> value_text
    unchanged (unit lives in the unit segment, NEVER inside the value)."""
    v = raw.strip()
    if GERMAN_THOUSANDS_RX.match(v):
        return float(v.replace(".", "")), None
    try:
        if "," in v:
            return float(v.replace(".", "").replace(",", ".")), None
        return float(v), None
    except ValueError:
        return None, v


def _parse_term(spec):
    """--term "key=value|unit|note" -> row dict (unit and note optional).
    key must be canonical (§3); unknown key = hard error listing the valid set.
    'other' requires a display label: --term "other:Kündigungsschutz=+1 MA".
    key:label also works on canonical keys as a display override (§2 label)."""
    if "=" not in spec:
        sys.exit(f'--term must be "key=value|unit|note", got: {spec!r}')
    key_part, _, rest = spec.partition("=")
    key, _, label = key_part.partition(":")
    key, label = key.strip(), (label.strip() or None)
    if key not in CANON_TERM_LABELS:
        sys.exit(
            f"unknown term_key {key!r} — valid keys: "
            + ", ".join(sorted(CANON_TERM_LABELS))
        )
    if key == "other" and not label:
        sys.exit(
            '"other" terms need a label — use --term "other:<Label>=<value>|<unit>|<note>"'
        )
    segs = rest.split("|")
    value = segs[0].strip()
    if not value:
        sys.exit(f"--term {spec!r} has an empty value")
    unit = segs[1].strip() if len(segs) > 1 and segs[1].strip() else None
    note = "|".join(segs[2:]).strip() if len(segs) > 2 else None
    value_num, value_text = _parse_term_value(value)
    return {
        "term_key": key,
        "label": label,
        "value_num": value_num,
        "unit": unit,
        "value_text": value_text,
        "note": note or None,
    }


def cmd_offer(args):
    if args.action == "add":
        if args.status not in OFFER_ADD_STATUSES:
            sys.exit(
                "offer add --status must be one of: "
                + "|".join(OFFER_ADD_STATUSES)
                + " (superseded/withdrawn happen later, via set-status)"
            )
        # parse + validate EVERY term before touching the DB — a bad term must
        # never leave a partial offer row behind
        terms = [_parse_term(t) for t in args.term]
        con = _connect(args.db)
        if not con.execute(
            "SELECT id FROM negotiation_strategies WHERE id=?", (args.strategy,)
        ).fetchone():
            con.close()
            sys.exit(f"no strategy {args.strategy}")
        if (
            args.round_id
            and not con.execute(
                "SELECT id FROM negotiation_rounds WHERE id=?", (args.round_id,)
            ).fetchone()
        ):
            con.close()
            sys.exit(f"no round {args.round_id}")
        cur = con.execute(
            "INSERT INTO negotiation_offers "
            "(strategy_id, round_id, side, date, label, status, source_doc, note) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                args.strategy,
                args.round_id,
                args.side,
                args.date,
                args.label,
                args.status,
                args.source_doc,
                args.note,
            ),
        )
        offer_id = cur.lastrowid
        con.executemany(
            "INSERT INTO negotiation_offer_terms "
            "(offer_id, term_key, label, value_num, unit, value_text, note) "
            "VALUES (?,?,?,?,?,?,?)",
            [
                (
                    offer_id,
                    t["term_key"],
                    t["label"],
                    t["value_num"],
                    t["unit"],
                    t["value_text"],
                    t["note"],
                )
                for t in terms
            ],
        )
        con.commit()
        con.close()
        print(
            f"offer {offer_id} added: S{args.strategy} {args.date} ({args.side}, "
            f"{args.status}) {args.label} — {len(terms)} term(s)"
        )
        if not args.source_doc:
            print(
                "WARNING: no --source-doc — citation discipline: name the file or "
                "mail the numbers come from"
            )
    elif args.action == "set-status":
        if args.status not in OFFER_SET_STATUSES:
            sys.exit(
                "offer set-status --status must be one of: "
                + "|".join(OFFER_SET_STATUSES)
            )
        con = _connect(args.db)
        # transition guard (same discipline as milestone set-status): only
        # sent|received|accepted move; signed/superseded/withdrawn are terminal
        # (correct with a NEW event); terms rows are never UPDATEd, ever
        cur = con.execute(
            "UPDATE negotiation_offers SET status=? WHERE id=? "
            "AND status IN ('sent','received','accepted') AND status<>?",
            (args.status, args.id, args.status),
        )
        con.commit()
        con.close()
        print(
            f"offer {args.id} -> {args.status}"
            if cur.rowcount
            else f"no-op: offer {args.id} not found, already {args.status}, or in "
            f"a terminal state (signed/superseded/withdrawn are immutable — "
            f"correct with a NEW offer event)"
        )
    else:  # list — chronological, terms inline
        con = _connect(args.db, readonly=True)
        offers = con.execute(
            "SELECT * FROM negotiation_offers WHERE strategy_id=? ORDER BY date, id",
            (args.strategy,),
        ).fetchall()
        for o in offers:
            print(
                f"{o['id']:>3} S{o['strategy_id']} {o['date']} [{o['status']:<10}] "
                f"({o['side']}) {o['label']}"
                + (f" | src: {o['source_doc']}" if o["source_doc"] else "")
            )
            if o["note"]:
                print(f"      note: {o['note']}")
            for t in con.execute(
                "SELECT * FROM negotiation_offer_terms WHERE offer_id=? ORDER BY id",
                (o["id"],),
            ):
                val = (
                    f"{t['value_num']:g}"
                    if t["value_num"] is not None
                    else (t["value_text"] or "")
                )
                key = t["term_key"] + (f":{t['label']}" if t["label"] else "")
                print(
                    f"      {key} = {val}"
                    + (f" {t['unit']}" if t["unit"] else "")
                    + (f" | {t['note']}" if t["note"] else "")
                )
        con.close()


# --------------------------------------------------------------------------
def main(argv=None):
    p = argparse.ArgumentParser(prog="negotiate_ops")
    p.add_argument("--db", default=str(DEFAULT_DB))
    p.add_argument("--hubspot", default=str(DEFAULT_HUBSPOT))
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("migrate")

    pw = sub.add_parser("watch")
    pw.add_argument("--brief", action="store_true")
    pw.add_argument("--days", type=int, default=7)

    pt = sub.add_parser("triage")
    pt.add_argument("stakeholder")
    pt.add_argument("--mark-read")
    pt.add_argument("--note")

    pa = sub.add_parser("trail-add")
    pa.add_argument("stakeholder")
    pa.add_argument(
        "--source", required=True, choices=("email_live", "granola", "hubspot", "other")
    )
    pa.add_argument("--date", required=True)
    pa.add_argument("--subject", required=True)
    pa.add_argument("--direction", default="in", choices=("in", "out"))
    pa.add_argument("--ref")
    pa.add_argument("--unread", action="store_true")

    pm = sub.add_parser("milestone")
    pm.add_argument("action", choices=("add", "list", "set-status"))
    pm.add_argument("--strategy", type=int)
    pm.add_argument("--date")
    pm.add_argument("--label")
    pm.add_argument("--side", default="both", choices=("ours", "theirs", "both"))
    pm.add_argument("--consequence")
    pm.add_argument("--id", type=int)
    pm.add_argument("--status", choices=("pending", "met", "missed", "moved"))

    po = sub.add_parser("open-item")
    po.add_argument("action", choices=("add", "list", "resolve"))
    po.add_argument("--strategy", type=int)
    po.add_argument("--item")
    po.add_argument("--owner", choices=("us", "them"))
    po.add_argument("--due")
    po.add_argument("--id", type=int)
    po.add_argument("--resolution")

    pp = sub.add_parser("position")
    pp.add_argument("action", choices=("add", "list", "confirm"))
    pp.add_argument("--strategy", type=int)
    pp.add_argument("--term")
    pp.add_argument("--preferred")
    pp.add_argument("--fallback")
    pp.add_argument("--walk-away", dest="walk_away")
    pp.add_argument("--escalation", action="store_true")
    pp.add_argument("--their-position", dest="their_position")
    pp.add_argument("--prio", choices=("high", "med", "low"))
    pp.add_argument("--id", type=int)

    pf = sub.add_parser(
        "offer",
        description=(
            "Append-only offer-event ledger (SPEC-OFFER-NEGOTIATION-TAB). "
            "Term values: parse as float -> value_num, else -> value_text. "
            'German decimal commas accepted ("2,75" -> 2.75), dot decimals too. '
            "AMBIGUITY RULE: a value matching ^\\d{1,3}(\\.\\d{3})+$ "
            '("3.400", "5.957.500") is read as GERMAN THOUSANDS -> 3400 / '
            "5957500, never 3.4. Units belong in the unit segment, not the value."
        ),
    )
    pf.add_argument("action", choices=("add", "list", "set-status"))
    pf.add_argument("--strategy", type=int)
    pf.add_argument("--side", choices=("ours", "theirs"))
    pf.add_argument("--date")
    pf.add_argument("--label")
    pf.add_argument(
        "--status",
        choices=("sent", "received", "accepted", "signed", "superseded", "withdrawn"),
        help="add: sent|received|accepted|signed; "
        "set-status: superseded|accepted|signed|withdrawn (signed is terminal)",
    )
    pf.add_argument("--round", type=int, dest="round_id")
    pf.add_argument("--source-doc", dest="source_doc")
    pf.add_argument("--note")
    pf.add_argument(
        "--term",
        action="append",
        default=[],
        metavar='"key=value|unit|note"',
        help="repeatable; unit and note optional. key: purchase_price_upfront, "
        "earnout_max, earnout_threshold, earnout_multiple, ev_total_max, "
        "rueckbeteiligung, gf_salary, multiple, other. 'other' needs a label: "
        '"other:Kuendigungsschutz=+1 MA". value: "2,75" -> 2.75 (comma '
        'decimal); "3.400" -> 3400 (German thousands, ^\\d{1,3}(\\.\\d{3})+$); '
        "non-numeric -> value_text",
    )
    pf.add_argument("--id", type=int)

    pr = sub.add_parser("round")
    pr.add_argument("action", choices=("add", "list", "review"))
    pr.add_argument("--strategy", type=int)
    pr.add_argument("--date")
    pr.add_argument("--channel")
    pr.add_argument("--we-asked", dest="we_asked")
    pr.add_argument("--they-asked", dest="they_asked")
    pr.add_argument("--we-gave", dest="we_gave")
    pr.add_argument("--they-gave", dest="they_gave")
    pr.add_argument("--outcome")
    pr.add_argument("--next-step", dest="next_step")
    pr.add_argument("--counterparty", type=int)
    pr.add_argument("--signals")
    pr.add_argument("--id", type=int)
    pr.add_argument("--went-well", dest="went_well")
    pr.add_argument("--went-wrong", dest="went_wrong")
    pr.add_argument("--lesson")
    pr.add_argument("--rating", type=int, choices=range(1, 6))

    pq = sub.add_parser(
        "prediction",
        help="expected-objection ledger: add, list, mark occurred/resolved",
    )
    pq.add_argument("action", choices=("add", "list", "occurred", "resolved"))
    pq.add_argument("--strategy", type=int)
    pq.add_argument("--objection")
    pq.add_argument("--counter")
    pq.add_argument("--tag", default="profile")
    pq.add_argument("--round", dest="round_id", type=int)
    pq.add_argument("--id", type=int)
    pq.add_argument("--date")

    args = p.parse_args(argv)
    # minimal required-arg checks per action (argparse subcommand limitation)
    reqs = {
        ("milestone", "add"): ("strategy", "date", "label"),
        ("milestone", "set-status"): ("id", "status"),
        ("open-item", "add"): ("strategy", "item", "owner"),
        ("open-item", "resolve"): ("id",),
        ("position", "add"): ("strategy", "term", "preferred"),
        ("position", "confirm"): ("id",),
        ("round", "add"): ("strategy", "date", "channel"),
        ("round", "review"): ("id", "went_well", "went_wrong", "lesson", "rating"),
        ("offer", "add"): ("strategy", "side", "date", "label", "status"),
        ("offer", "list"): ("strategy",),
        ("offer", "set-status"): ("id", "status"),
        ("prediction", "add"): ("strategy", "objection", "counter"),
        ("prediction", "occurred"): ("id",),
        ("prediction", "resolved"): ("id",),
    }
    need = reqs.get((args.cmd, getattr(args, "action", None)))
    if need:
        missing = [k for k in need if getattr(args, k, None) in (None, "")]
        if missing:
            sys.exit(
                f"missing required: {', '.join('--' + m.replace('_', '-') for m in missing)}"
            )
    # strict ISO enforcement on every write-path date (codex finding 7)
    if args.cmd == "trail-add":
        _valid_date(args.date, "--date")
    if args.cmd == "milestone" and args.action == "add":
        _valid_date(args.date, "--date")
    if args.cmd == "open-item" and args.action == "add" and args.due:
        _valid_date(args.due, "--due")
    if args.cmd == "round" and args.action == "add":
        _valid_date(args.date, "--date")
    if args.cmd == "offer" and args.action == "add":
        _valid_date(args.date, "--date")
    if (
        args.cmd == "prediction"
        and args.action in ("occurred", "resolved")
        and args.date
    ):
        _valid_date(args.date, "--date")

    {
        "migrate": cmd_migrate,
        "watch": cmd_watch,
        "triage": cmd_triage,
        "trail-add": cmd_trail_add,
        "milestone": cmd_milestone,
        "open-item": cmd_open_item,
        "position": cmd_position,
        "round": cmd_round,
        "offer": cmd_offer,
        "prediction": cmd_prediction,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
