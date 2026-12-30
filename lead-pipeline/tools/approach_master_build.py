"""Build the approach master: one file with every firm Repuro ever approached (Roman 15.12.2026).

Reads every proof source of Phase 1 and Phase 2, merges them per firm and writes
  lead-pipeline/data/approach_master.csv        one row per firm, all proof, all match keys
  lead-pipeline/data/approach_master.meta.json  build time, sources read, counts, gaps
  lead-pipeline/data/approach_master_report.md  conflicts a person must look at

Sources (positive records only; absence proves nothing):
  1 Letters 2025: 3_Deals/1_Sourcing/Briefaktion 2/260925_Repuro longlist_v3.xlsx, Sent_BA1-7, Sent_BA8
  2 Flo's tracker: lead-pipeline/260518_Repuro_Medtech_Targets_v6.xlsx, Serienbriefe (dates, CRM
    status, March and September 2026 mail waves, register number, owner)
  3 Flo's BA9/BA10 mails (24.09 / 10.09.2026): data/input/261208_emailed_domains_BA9_BA10.json
  4 Mailbox scan of both of Roman's mailboxes (08.12.2026): data/input/261208_email_outreach_domains.json
  5 HubSpot copy (to 20.05.2026): CLAUDE_COWORK/repuro-data/hubspot.db, engagements per company
  6 Phase 2 master: Sanovello x Repuro/1_Targets/Repuro_Target funnel_vMaster.xlsx, Targets
  7 ALLEX live copy (pass --db): outreach fields, statuses, contact log, vMaster mirror
  8 Deals: dealroom/data/dealroom.db, deals
  9 Tags without proof (state "tag only"): longlist v3 Output "ALLEX status", ALLEX batch tags,
    tracker dates 24/09/26 of BA9/BA10 (never released, funnel README 08.12)
 10 Manual decisions: data/approach_manual.csv (recontact marks, sister links, firm aliases, and single
    contacts read in a mail or a note: kinds reply, call, meeting, mail, letter)
 11 Calls and meetings in Granola, matched by the invited mail domain: the newest
    data/input/<yymmdd>_granola_meetings.json, {"exported_at", "account", "total", "meetings": [{"id", "at",
    "domains"}]}. This script cannot reach Granola: before a rebuild ask Claude to list all meetings since
    01.01.2025 and write the file, invited mail domains only, no titles and no names

Usage:
  python tools/approach_master_build.py --db <copy of the live pipeline.db> [--out data/]
Excel files are read from a copy (an open workbook in Roman's Excel stays untouched).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.error
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

LP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LP))

from src.pipeline.approach import (  # noqa: E402
    BROKER_COLUMNS,
    BROKER_NAME,
    GENERIC_MAIL_DOMAINS,
    MAIL_ALIAS,
    MASTER_COLUMNS,
    BrokerListing,
    TAG_ONLY_BATCHES,
    Evidence,
    Firm,
    addr_key,
    firm_to_row,
    hrb_key,
    internal_evidence,
    name_key,
    norm_date,
    person_key,
    plz_region,
    reg_domain,
)

ONEDRIVE = Path(r"C:\OneDrive\OneDrive - Repuro GmbH")
KAMU = ONEDRIVE / "Dokumente - Kamu Kapital"
REPURO = KAMU / "CLAUDE_REPURO"
# The data files live in the shared OneDrive checkout, also when this script runs from a worktree
LP_DATA = REPURO / "lead-pipeline" / "data"
SRC = {
    "longlist": KAMU
    / "3_Deals"
    / "1_Sourcing"
    / "Briefaktion 2"
    / "260925_Repuro longlist_v3.xlsx",
    "tracker": REPURO / "lead-pipeline" / "260518_Repuro_Medtech_Targets_v6.xlsx",
    "ba9ba10": LP_DATA / "input" / "261208_emailed_domains_BA9_BA10.json",
    "mailbox": LP_DATA / "input" / "261208_email_outreach_domains.json",
    "hubspot": Path(
        r"C:\Users\RomanDobriakov\Documents\CLAUDE_COWORK\repuro-data\hubspot.db"
    ),
    "vmaster": ONEDRIVE
    / "Sanovello x Repuro"
    / "1_Targets"
    / "Repuro_Target funnel_vMaster.xlsx",
    "dealroom": REPURO / "dealroom" / "data" / "dealroom.db",
    "manual": LP_DATA / "approach_manual.csv",
    "granola": max((LP_DATA / "input").glob("*_granola_meetings.json"), default=LP_DATA / "input" / "granola_meetings.json"),
    "deals_md": REPURO / "deals.md",
    "deal_folders": KAMU / "3_Deals" / "3_Targets",
    # broker lists (Roman 15.12.2026: the Med-Tec miss). Flo's 2026 list of platform listings,
    # his 2025 Broker sheet (enquiries on nexxt, DUB, Calandi, Amber) and the manual file for
    # broker threads and identified firms
    "broker_2026": KAMU
    / "3_Deals"
    / "2_Target approach"
    / "260824_Broker_Deals_Uebersicht_FC.xlsx",
    "broker_2025": KAMU
    / "3_Deals"
    / "1_Sourcing"
    / "_Archive"
    / "250310_Repuro_Target database_v1.xlsx",
    "broker_manual": LP_DATA / "approach_broker_manual.csv",
    "graph_secret": Path(r"C:\Users\RomanDobriakov\.secrets\email-proxy.json"),
}
MAILBOXES = ("roman.dobriakov@repuro.de", "roman@kamukapital.de")
OWN_MAIL_DOMAINS = frozenset({"repuro.de", "kamukapital.de", "kamu-kapital.de"})
MAIL_SINCE = "2025-01-01T00:00:00Z"
# Serienbriefe stores the wave of 12.05.2026 as 2026-12-05 (day and month swapped by Excel; the
# Tracker sheet lists the same wave after 11.11.2025, and the file dates from May 2026).
TRACKER_DATE_FIX = {"2026-12-05": "2026-05-12"}
# tracker "Sep 26 reachout": X = follow-up mail 10.09.2026; 2nd/Individual = September 2026 mails
SEP26 = {
    "x": "2026-09-10",
    "x (häberle)": "2026-09-15",
    "2nd": "2026-09",
    "individual": "2026-09",
}


class Builder:
    def __init__(self):
        self.firms: dict = {}  # registrable domain or 'name:<key>' -> Firm
        self.counts: Counter = Counter()
        self.notes: list = []
        self.sources_read: dict = {}
        self.broker_rows: list = []  # BrokerListing, written to approach_broker.csv

    # -- firm merge -------------------------------------------------------
    def firm(self, domain: str = "", name: str = "") -> Firm:
        d = reg_domain(MAIL_ALIAS.get(reg_domain(domain), domain)) if domain else ""
        nk = name_key(name) if name else ""
        key = d or (f"name:{nk}" if nk else "")
        if not key:
            raise ValueError("firm needs a domain or a name")
        f = self.firms.get(key)
        if f is None:
            f = Firm(domain=d)
            self.firms[key] = f
        if d:
            f.domains.add(d)
        if name and not f.name:
            f.name = str(name).strip()
        if nk:
            f.names.add(nk)
        return f

    def add(
        self,
        source: str,
        ev: Evidence,
        domain="",
        name="",
        hrb="",
        street="",
        plz="",
        persons=(),
        entities=(),
    ):
        if not (domain or name):
            self.counts[f"{source}: skipped, no domain or name"] += 1
            return None
        d = reg_domain(domain)
        if d in GENERIC_MAIL_DOMAINS:
            self.counts[f"{source}: skipped, mailbox or adviser domain"] += 1
            return None
        f = self.firm(d, name)
        if ev not in f.evidence:
            f.evidence.append(ev)
        h = hrb_key(hrb, plz)
        if h:
            f.hrbs.add(h)
        a = addr_key(street, plz)
        if a:
            f.addrs.add(a)
        r = plz_region(plz)
        if r:
            f.regions.add(r)
        for p in persons:
            pk = person_key(p)
            if pk:
                f.persons.add(pk)
        for e in entities:
            ek = name_key(e)
            if ek:
                f.entities.add(ek)
        self.counts[f"{source}: {'proof' if ev.proof else 'tag'} rows"] += 1
        return f

    # -- sources ------------------------------------------------------------
    def read_xlsx(self, key: str, tmp: Path):
        import openpyxl

        p = SRC[key]
        if not p.exists():
            self.notes.append(f"MISSING source {key}: {p}")
            return None
        c = tmp / f"{key}.xlsx"
        shutil.copy2(p, c)
        self.sources_read[key] = {
            "path": str(p),
            "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(
                timespec="minutes"
            ),
        }
        return openpyxl.load_workbook(c, read_only=True, data_only=True)

    def letters(self, wb):
        ws = wb["Sent_BA1-7"]
        for r in ws.iter_rows(min_row=2, values_only=True):
            dom, date = r[2], norm_date(r[1])
            if not dom:
                continue
            ev = (
                Evidence(
                    date,
                    "letter",
                    f"letter, sheet status {r[8] or '-'}",
                    "longlist v3:Sent_BA1-7",
                )
                if date
                else Evidence(
                    "",
                    "tag",
                    "row in Sent_BA1-7 without a sent date",
                    "longlist v3:Sent_BA1-7",
                    proof=False,
                )
            )
            self.add(
                "Sent_BA1-7", ev, dom, r[11], street=r[14], plz=r[15], persons=[r[25]]
            )
        ws = wb["Sent_BA8"]
        for r in ws.iter_rows(min_row=2, values_only=True):
            dom = r[2]
            if not dom:
                continue
            ev = Evidence(
                "",
                "letter",
                f"BA8 letter (Freigabe {r[7] or '-'})",
                "longlist v3:Sent_BA8",
            )
            self.add(
                "Sent_BA8", ev, dom, r[1], street=r[15], plz=r[16], persons=[r[10]]
            )
        ws = wb["Output"]
        for r in ws.iter_rows(min_row=3, values_only=True):
            st = str(r[15]).strip() if r[15] else ""
            if st and r[4]:
                ev = Evidence(
                    "",
                    "tag",
                    f"longlist Output ALLEX status '{st}'",
                    "longlist v3:Output",
                    proof=False,
                )
                self.add("longlist Output", ev, r[4], r[5])

    def tracker(self, wb):
        ws = wb["Serienbriefe"]
        for r in ws.iter_rows(min_row=2, values_only=True):
            dom = r[2]
            if not dom:
                continue
            raw = r[1]
            date = norm_date(raw)
            date = TRACKER_DATE_FIX.get(date, date)
            name, street, plz = r[12], r[19], r[20]
            persons = [r[37] or r[31]]
            hrb = r[42]
            status = str(r[46]).strip() if r[46] else ""
            unreleased = (
                date == "2026-09-24"
            )  # BA9/BA10 listed as Letter Sent, never released
            kw = dict(
                domain=dom, name=name, hrb=hrb, street=street, plz=plz, persons=persons
            )
            if date and not unreleased:
                self.add(
                    "tracker letters",
                    Evidence(
                        date,
                        "letter",
                        f"letter ({r[11] or 'sent'})",
                        "tracker v6:Serienbriefe",
                    ),
                    **kw,
                )
            elif unreleased:
                self.add(
                    "tracker letters",
                    Evidence(
                        "2026-09-24",
                        "tag",
                        "listed as Letter Sent 24/09/26, BA9/BA10 never released as letters",
                        "tracker v6:Serienbriefe",
                        proof=False,
                    ),
                    **kw,
                )
            gfu = str(r[44] or "").strip().lower()
            if gfu.startswith("yes"):
                self.add(
                    "tracker mails",
                    Evidence(
                        "2026-03",
                        "mail",
                        f"March 2026 follow-up mail (Grande FU {r[44]})",
                        "tracker v6:Serienbriefe",
                    ),
                    **kw,
                )
            sep = str(r[45] or "").strip().lower()
            if sep:
                self.add(
                    "tracker mails",
                    Evidence(
                        SEP26.get(sep, "2026-09"),
                        "mail",
                        f"September 2026 mail (Sep 26 reachout {r[45]})",
                        "tracker v6:Serienbriefe",
                    ),
                    **kw,
                )
            if status and not (unreleased and status.lower() == "letter sent"):
                comment = f", {str(r[47]).strip()[:80]}" if r[47] else ""
                self.add(
                    "tracker status",
                    Evidence(
                        "",
                        "status",
                        f"CRM status {status}{comment}",
                        "tracker v6:Serienbriefe",
                    ),
                    **kw,
                )
            if hrb or street:
                f = self.firms.get(reg_domain(MAIL_ALIAS.get(reg_domain(dom), dom)))
                if f is not None:
                    h, a = hrb_key(hrb, plz), addr_key(street, plz)
                    if h:
                        f.hrbs.add(h)
                    if a:
                        f.addrs.add(a)

    def mails(self):
        for key, label in (
            ("ba9ba10", "Flo BA9/BA10 mails"),
            ("mailbox", "mailbox scan 08.12.2026"),
        ):
            p = SRC[key]
            if not p.exists():
                self.notes.append(f"MISSING source {key}: {p}")
                continue
            self.sources_read[key] = {
                "path": str(p),
                "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(
                    timespec="minutes"
                ),
            }
            data = json.loads(p.read_text(encoding="utf-8"))
            for dom, v in data.items():
                if isinstance(v, dict):
                    date, detail = (
                        norm_date(v.get("first")),
                        f"{v.get('n', '?')} mails in Roman's mailboxes, first {v.get('first')}",
                    )
                else:
                    date, detail = norm_date(str(v)[:10]), str(v)[11:].strip() or "mail"
                self.add(
                    label,
                    Evidence(date, "mail", detail, label),
                    MAIL_ALIAS.get(dom, dom),
                )

    def hubspot(self):
        p = SRC["hubspot"]
        if not p.exists():
            self.notes.append(f"MISSING source hubspot: {p}")
            return
        self.sources_read["hubspot"] = {
            "path": str(p),
            "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(
                timespec="minutes"
            ),
        }
        c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        rows = c.execute(
            """SELECT co.domain_normalized, co.domain, co.name, e.engagement_type, MIN(e.timestamp), MAX(e.timestamp), COUNT(*)
               FROM engagement_company ec JOIN engagements e ON e.id = ec.engagement_id
               JOIN companies co ON co.id = ec.company_id
               GROUP BY co.id, e.engagement_type"""
        ).fetchall()
        for dn, dom, name, typ, t0, t1, n in rows:
            d0 = _hs_date(t0)
            d1 = _hs_date(t1)
            span = f"{d0} to {d1}" if d0 != d1 else d0
            self.add(
                "HubSpot",
                Evidence(
                    d0, "crm", f"HubSpot {n} {str(typ).lower()}(s) {span}", "HubSpot"
                ),
                dn or dom,
                name,
            )
        c.close()

    def vmaster(self, wb):
        ws = wb["Targets"]
        for r in ws.iter_rows(min_row=5, values_only=True):
            dom, name = r[3], r[4]
            if not (dom or name):
                continue
            stage = str(r[11] or "").strip()
            letter = norm_date(r[23])
            appr = str(r[30] or "").strip()
            notes = str(r[25] or "")
            kw = dict(
                domain=dom, name=name, plz=r[17], persons=[r[15]] if r[15] else []
            )
            if letter:
                ph = "Phase 2 letter" if letter >= "2026-10-28" else "letter or mail"
                self.add(
                    "vMaster",
                    Evidence(
                        letter,
                        "letter",
                        f"vMaster Letter sent ({ph})",
                        "vMaster:Targets",
                    ),
                    **kw,
                )
            if appr:
                self.add(
                    "vMaster",
                    Evidence(
                        "",
                        "stage",
                        f"vMaster Approached = {appr}, stage {stage or '-'}",
                        "vMaster:Targets",
                    ),
                    **kw,
                )
            if stage.lower() == "lost":
                self.add(
                    "vMaster",
                    Evidence(
                        "",
                        "stage",
                        "vMaster stage Lost (declined or dropped)",
                        "vMaster:Targets",
                    ),
                    **kw,
                )
            elif stage.lower() == "hold":
                self.add(
                    "vMaster",
                    Evidence(
                        "",
                        "tag",
                        "vMaster stage Hold (parked, contact not proven)",
                        "vMaster:Targets",
                        proof=False,
                    ),
                    **kw,
                )
            if "approached in phase 1" in notes.lower():
                self.add(
                    "vMaster",
                    Evidence(
                        "",
                        "stage",
                        "vMaster note 'Approached in Phase 1'",
                        "vMaster:Targets",
                    ),
                    **kw,
                )

    def allex(self, db: Path):
        if not db or not Path(db).exists():
            self.notes.append(
                "ALLEX live copy not given: ALLEX fields not in this build (ALLEX adds them live)"
            )
            return
        self.sources_read["allex"] = {
            "path": str(db),
            "modified": datetime.fromtimestamp(Path(db).stat().st_mtime).isoformat(
                timespec="minutes"
            ),
        }
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        c.row_factory = sqlite3.Row
        logs = defaultdict(list)
        try:
            for row in c.execute("SELECT domain, at, channel, result FROM contact_log"):
                logs[row["domain"]].append(dict(row))
        except sqlite3.Error:
            pass
        for row in c.execute("SELECT * FROM company_records"):
            rec = dict(row)
            ev = internal_evidence(rec, logs.get(rec["domain"], ()))
            if not ev:
                continue
            owners = []
            for k in ("all_gesellschafter", "parent_owners"):
                try:
                    owners += [
                        x.get("name")
                        for x in json.loads(rec.get(k) or "[]")
                        if isinstance(x, dict)
                    ]
                except Exception:
                    pass
            persons = [
                o
                for o in owners + [rec.get("gesellschafter_name")]
                if o and not _company(o)
            ]
            ents = [
                o
                for o in owners + [rec.get("gesellschafter_name")]
                if o and _company(o)
            ]
            for e in ev:
                self.add(
                    "ALLEX",
                    Evidence(
                        e.date,
                        e.kind,
                        e.detail,
                        "ALLEX live copy"
                        + (":" + e.source.split(":")[1] if ":" in e.source else ""),
                        e.proof,
                    ),
                    rec["domain"],
                    rec.get("full_name"),
                    rec.get("hrb_number"),
                    rec.get("street"),
                    rec.get("plz_ort"),
                    persons,
                    ents,
                )
        c.close()

    def deals(self):
        p = SRC["dealroom"]
        if not p.exists():
            self.notes.append(f"MISSING source dealroom: {p}")
            return
        self.sources_read["dealroom"] = {
            "path": str(p),
            "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(
                timespec="minutes"
            ),
        }
        c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        for dom, name, stage, code in c.execute(
            "SELECT domain, company_name, deal_stage, code_name FROM deals"
        ):
            d = dom if dom and "." in str(dom) else ""
            self.add(
                "deals",
                Evidence(
                    "",
                    "deal",
                    f"dealroom deal {code or ''} stage {stage}".replace("  ", " "),
                    "dealroom",
                ),
                d,
                name,
            )
        c.close()

    def deal_files(self):
        """Firms with a deal folder (3_Deals/3_Targets) or a deals.md row: a deal needs a contact."""
        root = SRC["deal_folders"]
        if root.exists():
            self.sources_read["deal_folders"] = {
                "path": str(root),
                "modified": datetime.fromtimestamp(root.stat().st_mtime).isoformat(
                    timespec="minutes"
                ),
            }
            for d in sorted(root.iterdir()):
                if not d.is_dir() or d.name.startswith(("0_", "_")):
                    continue
                m = re.match(r"(\d{2})(\d{2})(\d{2})_(.+)$", d.name)
                label = m.group(4) if m else d.name
                date = f"20{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""
                firm = re.sub(r"\(.*?\)", " ", label).replace("_", " ").strip()
                firm = re.sub(r"^(Projekt|Project)\s+", "", firm, flags=re.I).strip()
                if firm:
                    self.add(
                        "deal folders",
                        Evidence(
                            date, "deal", f"deal folder opened ({firm})", "3_Targets"
                        ),
                        "",
                        firm,
                    )
        else:
            self.notes.append(f"MISSING source deal folders: {root}")
        p = SRC["deals_md"]
        if not p.exists():
            self.notes.append(f"MISSING source deals.md: {p}")
            return
        self.sources_read["deals_md"] = {
            "path": str(p),
            "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(
                timespec="minutes"
            ),
        }
        col = None
        for ln in p.read_text(encoding="utf-8").splitlines():
            if not ln.startswith("|"):
                col = None
                continue
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if col is None:
                low = [c.lower() for c in cells]
                col = low.index("real name") if "real name" in low else -1
                continue
            if col < 0 or col >= len(cells) or set(cells[col]) <= set("-: "):
                continue
            firm = (
                re.sub(r"\(.*?\)|\*", " ", cells[col])
                .split("/")[0]
                .split("+")[0]
                .strip()
            )
            if firm:
                self.add(
                    "deals.md",
                    Evidence("", "deal", f"deals.md row ({firm})", "deals.md"),
                    "",
                    firm,
                )

    def mailboxes(self, known: set, cache: Path):
        """Every mail in Roman's two mailboxes since 2025 (Microsoft Graph, read only): per external
        domain the mails sent to it (by Roman or Flo with Roman in copy) and received from it. Only
        domains of firms in ALLEX or in this master are kept. Sent = proof; received only = check."""
        msgs = None
        if (
            cache
            and cache.exists()
            and (datetime.now().timestamp() - cache.stat().st_mtime) < 6 * 3600
        ):
            msgs = json.loads(cache.read_text(encoding="utf-8"))
        if msgs is None:
            sec = SRC["graph_secret"]
            if not sec.exists():
                self.notes.append(
                    f"MISSING Graph credentials {sec}: mailboxes not read live (the 08.12 scan stands in)"
                )
                return
            try:
                msgs = _graph_export(sec)
            except Exception as exc:  # network or auth: say so, never pass silently
                self.notes.append(
                    f"Graph mailbox export FAILED ({exc}): mailboxes not read live (the 08.12 scan stands in)"
                )
                return
            if cache:
                cache.write_text(json.dumps(msgs), encoding="utf-8")
        self.sources_read["mailboxes_live"] = {
            "path": ", ".join(MAILBOXES),
            "modified": datetime.now().isoformat(timespec="minutes"),
            "messages": len(msgs),
        }
        per = defaultdict(lambda: {"out": 0, "in": 0, "first": "", "last": ""})
        for m in msgs:
            date = (m.get("d") or "")[:10]
            frm = reg_domain(m.get("f"))
            rcpt = {reg_domain(a) for a in m.get("t", [])}
            if frm in OWN_MAIL_DOMAINS:
                doms, way = rcpt - OWN_MAIL_DOMAINS, "out"
            else:
                doms, way = {frm}, "in"
            for d in doms:
                d = reg_domain(MAIL_ALIAS.get(d, d))
                if not d or d not in known:
                    continue
                x = per[d]
                x[way] += 1
                x["first"] = min(x["first"] or date, date)
                x["last"] = max(x["last"], date)
        for d, x in per.items():
            if x["out"]:
                ev = Evidence(
                    x["first"],
                    "mail",
                    f"{x['out']} mails sent to the firm, {x['in']} received, {x['first']} to {x['last']}",
                    "mailboxes live",
                )
            else:
                ev = Evidence(
                    x["first"],
                    "tag",
                    f"{x['in']} mails received from the firm, none sent ({x['first']} to {x['last']})",
                    "mailboxes live",
                    proof=False,
                )
            self.add("mailboxes live", ev, d)

    # -- broker listings ------------------------------------------------------
    def _broker_add(self, b: BrokerListing) -> None:
        self.broker_rows.append(b)
        self.counts[f"broker {b.source.split(':')[0]}: {b.contact} rows"] += 1
        if b.domain or b.firm_name:
            self.add(
                "broker",
                Evidence(
                    b.date,
                    "broker" if b.approached else "listed",
                    b.detail(),
                    # the master joins evidence with ' | ' and ends each with [source]
                    "broker list:" + re.sub(r"[\[\]|]", "/", b.source),
                    proof=b.approached,
                ),
                b.domain,
                b.firm_name,
            )

    def broker_sheet(self, wb, key: str, sheet: str, by: str, listed: str) -> None:
        """A broker list sheet, columns found by header: platform, listing number, title, link,
        and (2025 sheet) the contact columns Kontakt, Status, Next step, Comment."""
        if sheet not in wb.sheetnames:
            self.notes.append(f"{key}: sheet {sheet!r} missing")
            return
        rows = list(wb[sheet].iter_rows(values_only=True))
        hi = next(
            (
                i
                for i, r in enumerate(rows[:10])
                if any(
                    isinstance(v, str)
                    and re.match(r"^(platt|plat)form", v.strip(), re.I)
                    for v in r
                )
            ),
            None,
        )
        if hi is None:
            self.notes.append(f"{key}: no header row with Platform in {sheet!r}")
            return
        head = [str(v or "").strip().strip('"').lower() for v in rows[hi]]

        def col(*names):
            for n in names:
                for i, h in enumerate(head):
                    if h == n or h.startswith(n):
                        return i
            return None

        c = {
            "platform": col("plattform", "platform"),
            "ref": col("chiffre", "id"),
            "title": col("projekt / titel", "projekt", "titel", "core service"),
            "name": col("name"),
            "region": col("region"),
            "link": col("link"),
            "date": col("date"),  # our entry date; Veröffentlicht is the platform's
            "kontakt": col("kontakt"),
            "status": col("status"),
            "next": col("next step"),
            "comment": col("comment"),
            "person": col("ansprechpartner"),
        }

        def v(r, k):
            i = c[k]
            return "" if i is None or i >= len(r) or r[i] is None else str(r[i]).strip()

        for r in rows[hi + 1 :]:
            title = v(r, "title")
            link = v(r, "link")
            if not (title or link):
                continue
            # Status is our contact status only on a sheet with a Kontakt column (2025); on the
            # 2026 list it is the platform's listing status ("Aktiv, verifiziert")
            ck = (
                ("kontakt", "status", "next", "comment")
                if c["kontakt"] is not None
                else ("next", "comment")
            )
            contact_txt = " ".join(v(r, k) for k in ck)
            enquired = bool(
                re.search(
                    r"\bsent\b|abgeschickt|called|abgesagt|absage|reply|e-?mail|dealcircle|nda|teaser|exposé|expose",
                    contact_txt,
                    re.I,
                )
            )
            plat = v(r, "platform")
            self._broker_add(
                BrokerListing(
                    platform=plat,
                    broker=v(r, "person"),
                    project="",
                    listing_ref=v(r, "ref") or v(r, "name"),
                    url=link if "." in link else "",
                    title=title,
                    region=v(r, "region"),
                    contact="enquired" if enquired else "listed",
                    date=norm_date(v(r, "date")) or listed,
                    by=by,
                    status=" / ".join(
                        x
                        for x in (
                            v(r, "kontakt"),
                            v(r, "status"),
                            v(r, "next"),
                            v(r, "comment"),
                        )
                        if x
                    )[:200],
                    source=f"{key}:{SRC[key].name}",
                )
            )

    def broker_manual(self) -> None:
        p = SRC["broker_manual"]
        if not p.exists():
            self.notes.append(f"MISSING source broker_manual: {p}")
            return
        self.sources_read["broker_manual"] = {
            "path": str(p),
            "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(
                timespec="minutes"
            ),
        }
        with open(p, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                b = BrokerListing(
                    **{k: (r.get(k) or "").strip() for k in BROKER_COLUMNS}
                )
                if b.contact not in ("enquired", "listed"):
                    self.notes.append(
                        f"broker_manual: contact {b.contact!r} for {b.title or b.project} (enquired or listed)"
                    )
                    continue
                b.source = b.source or "manual"
                if not b.source.startswith("broker_manual"):
                    b.source = f"broker_manual:{b.source}"
                self._broker_add(b)

    def granola(self, known: set):
        """Calls and meetings with a firm: Granola's own list, by the mail domains invited to them. MedCare
        Visions was called on 29.09.2026 and no source knew (Roman 30.12.2026)."""
        p = SRC["granola"]
        if not p.exists():
            self.notes.append(f"MISSING Granola export {p}: calls and meetings in Granola not read")
            return
        data = json.loads(p.read_text(encoding="utf-8"))
        self.sources_read["granola"] = {"path": str(p), "modified": data.get("exported_at") or "", "meetings": len(data["meetings"])}
        blind, today = 0, datetime.now().strftime("%Y-%m-%d")
        for m in data["meetings"]:
            doms = {reg_domain(d) for d in m.get("domains", [])} - OWN_MAIL_DOMAINS - GENERIC_MAIL_DOMAINS - {""}
            if not doms:
                blind += 1
                continue
            date = norm_date(m.get("at"))
            if not date or date > today:
                continue
            for d in sorted({reg_domain(MAIL_ALIAS.get(d, d)) for d in doms} & known):
                self.add("Granola", Evidence(date, "meeting", f"call or meeting {m['id']}", "Granola"), d)
        self.notes.append(f"Granola: {blind} of {len(data['meetings'])} meetings have no outside invitee, so they cannot be matched to a firm")

    def manual(self):
        p = SRC["manual"]
        if not p.exists():
            self.notes.append(f"no manual decisions file yet: {p}")
            return
        self.sources_read["manual"] = {
            "path": str(p),
            "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(
                timespec="minutes"
            ),
        }
        with open(p, encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                kind = (row.get("kind") or "").strip()
                dom, name = (
                    (row.get("domain") or "").strip(),
                    (row.get("name") or "").strip(),
                )
                # the evidence column splits at " | " and ends with "[source]"
                row["detail"] = re.sub(r"\s+", " ", (row.get("detail") or "").replace("|", "/").replace("[", "(").replace("]", ")")).strip()
                who = f"{row.get('by') or '?'} {row.get('at') or ''}".strip()
                if kind == "recontact":
                    f = self.firm(dom, name)
                    f.recontact = f"{row.get('detail') or 'recontact'} ({who})"
                    self.counts["manual: recontact"] += 1
                elif kind == "evidence":
                    self.add(
                        "manual",
                        Evidence(
                            norm_date(row.get("date")),
                            "status",
                            f"{row.get('detail')} ({who})",
                            "manual",
                        ),
                        dom,
                        name,
                    )
                elif kind in ("reply", "call", "meeting", "mail", "letter"):  # one contact a person read in the source
                    self.add("manual", Evidence(norm_date(row.get("date")), kind, f"{row.get('detail')} ({who})", "manual"), dom, name)
                elif (
                    kind == "alias"
                ):  # same firm under another domain: merge both into one row
                    f = self.firm(dom, name)
                    other = reg_domain(row.get("detail"))
                    if other:
                        g = self.firms.pop(other, None)
                        f.domains.add(other)
                        if g is not None and g is not f:
                            f.evidence += [e for e in g.evidence if e not in f.evidence]
                            for a in ("names", "hrbs", "addrs", "persons", "entities"):
                                getattr(f, a).update(getattr(g, a))
                        self.firms[other] = f
                    self.counts["manual: alias"] += 1
                elif kind == "sister":  # linked firm, approached through its sister
                    self.add(
                        "manual",
                        Evidence(
                            norm_date(row.get("date")),
                            "link",
                            f"sister of {row.get('detail')} ({who})",
                            "manual",
                        ),
                        dom,
                        name,
                    )
                else:
                    self.notes.append(
                        f"manual.csv: unknown kind {kind!r} for {dom or name}"
                    )


def _graph_export(secret: Path) -> list:
    """from / to / cc addresses and date of every message since MAIL_SINCE in both mailboxes."""
    import urllib.parse
    import urllib.request

    cfg = json.loads(secret.read_text(encoding="utf-8"))
    tenant = cfg.get("tenant_id") or cfg.get("tenant")
    data = urllib.parse.urlencode(
        {
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "grant_type": "client_credentials",
            "scope": "https://graph.microsoft.com/.default",
        }
    ).encode()
    with urllib.request.urlopen(
        urllib.request.Request(
            f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token", data=data
        ),
        timeout=30,
    ) as r:
        token = json.load(r)["access_token"]
    out = []
    for mb in MAILBOXES:
        url = (
            f"https://graph.microsoft.com/v1.0/users/{mb}/messages?$top=1000"
            f"&$select=from,toRecipients,ccRecipients,receivedDateTime"
            "&$filter=" + urllib.parse.quote(f"receivedDateTime ge {MAIL_SINCE}")
        )
        while url:
            for attempt in range(6):
                try:
                    with urllib.request.urlopen(
                        urllib.request.Request(
                            url, headers={"Authorization": "Bearer " + token}
                        ),
                        timeout=120,
                    ) as r:
                        page = json.load(r)
                    break
                except urllib.error.HTTPError as e:
                    if e.code in (429, 503, 504) and attempt < 5:
                        time.sleep(
                            float(e.headers.get("Retry-After") or 5) + attempt * 2
                        )
                        continue
                    raise
            for m in page.get("value", []):
                f = ((m.get("from") or {}).get("emailAddress") or {}).get(
                    "address"
                ) or ""
                t = [
                    (x.get("emailAddress") or {}).get("address") or ""
                    for k in ("toRecipients", "ccRecipients")
                    for x in (m.get(k) or [])
                ]
                out.append(
                    {
                        "f": f.lower(),
                        "t": [a.lower() for a in t if a],
                        "d": m.get("receivedDateTime") or "",
                    }
                )
            url = page.get("@odata.nextLink")
    return out


def _write_atomic(path: Path, text: str) -> None:
    """Temp file, read back, replace (never a half-written file under the final name)."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    if tmp.read_text(encoding="utf-8") != text:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"read-back mismatch for {path}")
    tmp.replace(path)


def _company(n: str) -> bool:
    from src.pipeline.approach import _is_company_name

    return _is_company_name(n)


def _hs_date(t) -> str:
    if t is None:
        return ""
    try:
        v = float(t)
        if v > 1e11:
            v /= 1000
        return datetime.fromtimestamp(v, timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return norm_date(str(t)[:10])


OUT_OF_SCOPE_ONLY = ("HubSpot", "mailboxes live")
MEDICAL_NAME = re.compile(
    r"medi|med\b|klinik|praxis|dental|labor|sani|health|pharma|endo|ortho|radiolog|sono|ultraschall"
    r"|hygien|steri|reha|care|pflege|arzt|aerzt|hospital|vital|diagnost|therap|chirurg|optik|hör|hoer",
    re.I,
)


def _in_scope(f, allex_domains: set = frozenset()) -> bool:
    """In ALLEX (the medtech universe), a medtech source, or only HubSpot / the live mailbox read
    but a medical name or domain. A firm in ALLEX always stays: its block must never drop."""
    if f.domains & allex_domains:
        return True
    if any(e.source.split(":")[0] not in OUT_OF_SCOPE_ONLY for e in f.evidence):
        return True
    return bool(MEDICAL_NAME.search(" ".join(sorted(f.names) + sorted(f.domains))))


def _write_rows(path: Path, firms: list) -> None:
    tmp = path.with_suffix(".csv.tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=MASTER_COLUMNS)
        w.writeheader()
        for f in firms:
            w.writerow(firm_to_row(f))
    tmp.replace(path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--db",
        type=Path,
        help="copy of the live ALLEX pipeline.db (pull it from Fly first)",
    )
    ap.add_argument(
        "--no-mail", action="store_true", help="skip the live mailbox export (Graph)"
    )
    ap.add_argument(
        "--mail-cache",
        type=Path,
        default=Path(tempfile.gettempdir()) / "approach_master_mail_cache.json",
        help="Graph export cache, reused for 6 hours",
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=LP_DATA,
        help="output folder (default: lead-pipeline/data)",
    )
    a = ap.parse_args(argv)

    b = Builder()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        tmp = Path(td)
        for key, step in (
            ("longlist", b.letters),
            ("tracker", b.tracker),
            ("vmaster", b.vmaster),
        ):
            wb = b.read_xlsx(key, tmp)
            if wb:
                try:
                    step(wb)
                finally:
                    wb.close()  # read-only workbooks hold the file open until closed
        for key, sheet, by, listed in (
            ("broker_2026", "Broker Deals", "Flo", "2026-08-24"),
            ("broker_2025", "Broker", "Flo", "2025-03-10"),
        ):
            wb = b.read_xlsx(key, tmp)
            if wb:
                try:
                    b.broker_sheet(wb, key, sheet, by, listed)
                finally:
                    wb.close()
        b.broker_manual()
        b.mails()
        b.hubspot()
        b.allex(a.db)
        b.deals()
        b.deal_files()
        b.manual()
        # last: the mailbox export keeps only domains already known (ALLEX or this master)
        known = {d for f in b.firms.values() for d in f.domains}
        if a.db and Path(a.db).exists():
            _c = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
            known |= {
                reg_domain(r[0])
                for r in _c.execute("SELECT domain FROM company_records")
            }
            _c.close()
        b.granola(known)
        if not a.no_mail:
            b.mailboxes(known, a.mail_cache)

    # one Firm can sit under several keys (aliases): write each once
    firms, seen = [], set()
    for f in b.firms.values():
        if id(f) not in seen:
            seen.add(id(f))
            firms.append(f)
    # scope (Roman 15.12.2026: "don't count the industry firms"): HubSpot and the live mailbox read
    # log every mail, so they also bring the 2025 industry campaign (Briefaktion 1), investors and
    # advisers. A firm stays only with a medtech source (ALLEX, tracker, longlist, vMaster, BA9/BA10,
    # mailbox scan, manual, deal folders, deals.md, broker lists, dealroom) or a medical name; the
    # rest goes to approach_out_of_scope.csv for review, never counted.
    allex_domains: set = set()
    if a.db and Path(a.db).exists():
        _c = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
        allex_domains = {reg_domain(r[0]) for r in _c.execute("SELECT domain FROM company_records")}
        _c.close()
    out_scope = [f for f in firms if not _in_scope(f, allex_domains)]
    firms = [f for f in firms if _in_scope(f, allex_domains)]
    firms.sort(key=lambda f: (f.state != "approached", f.domain or f.name))
    a.out.mkdir(parents=True, exist_ok=True)
    out = a.out / "approach_master.csv"
    tmp_out = out.with_suffix(".csv.tmp")
    with open(tmp_out, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=MASTER_COLUMNS)
        w.writeheader()
        for f in firms:
            w.writerow(firm_to_row(f))
    # verify before replacing: same row count read back
    with open(tmp_out, encoding="utf-8-sig", newline="") as fh:
        n_back = sum(1 for _ in csv.DictReader(fh))
    if n_back != len(firms):
        print(f"ABORT: wrote {len(firms)} firms, read back {n_back}", file=sys.stderr)
        tmp_out.unlink(missing_ok=True)
        return 1
    tmp_out.replace(out)
    _write_rows(a.out / "approach_out_of_scope.csv", sorted(out_scope, key=lambda f: f.domain or f.name))

    n_appr = sum(1 for f in firms if f.state == "approached")
    n_tag = sum(1 for f in firms if f.state == "check")
    phase2 = sum(
        1 for f in firms if any(e.proof and e.phase == "2" for e in f.evidence)
    )
    meta = {
        "built_at": datetime.now().isoformat(timespec="minutes"),
        "rows": len(firms),
        "approached": n_appr,
        "tag_only": n_tag,
        "phase2_proof": phase2,
        "recontact": sum(1 for f in firms if f.recontact),
        "out_of_scope": len(out_scope),
        "sources": b.sources_read,
        "counts": dict(sorted(b.counts.items())),
        "notes": b.notes,
        "not_covered": [
            "Flo's own mailbox (not reachable with the mail tool); his outreach is covered where Roman was in cc, the tracker or a broker list logged it",
            "broker listings not on a broker list and not in approach_broker_manual.csv (add every broker thread there)",
            (
                f"mails after this build ({datetime.now():%d.%m.%Y %H:%M}); Roman's two mailboxes were read live"
                if "mailboxes_live" in b.sources_read
                else "mails after the mailbox scan of 08.12.2026 (the live mailbox export did not run in this build)"
            ),
            "phone calls not logged in HubSpot, the tracker, the ALLEX contact log or Granola (Roman's account, meetings with the firm's mail domain on the invite)",
        ],
    }
    # every ALLEX firm's match keys (name, address, register, owners) for approach_check.py runs
    # without a live copy: a domain-only query still matches the master by name and address
    if a.db and Path(a.db).exists():
        _c = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
        _c.row_factory = sqlite3.Row
        _cols = (
            "domain",
            "full_name",
            "impressum_name",
            "plz_ort",
            "street",
            "hrb_number",
            "openregister_address",
            "all_gesellschafter",
            "parent_owners",
            "gesellschafter_name",
            "owner_name",
            "review_decision",
            "act_decision",
        )
        _have = {r[1] for r in _c.execute("PRAGMA table_info(company_records)")}
        _sel = ", ".join(c for c in _cols if c in _have)
        _keys = {
            r["domain"]: {k: r[k] for k in r.keys() if r[k] is not None}
            for r in _c.execute(f"SELECT {_sel} FROM company_records")
        }
        _c.close()
        _write_atomic(
            a.out / "approach_allex_keys.json",
            json.dumps(
                {
                    "built_at": datetime.now().isoformat(timespec="minutes"),
                    "records": _keys,
                },
                ensure_ascii=False,
            ),
        )
    # every broker listing (anonymous ones too): approach_check matches URL, number, project, title
    bbuf = io.StringIO()
    bw = csv.DictWriter(bbuf, fieldnames=BROKER_COLUMNS, lineterminator="\n")
    bw.writeheader()
    for bl in sorted(
        b.broker_rows,
        key=lambda x: (not x.enquired, x.date or "0", x.platform),
    ):
        bw.writerow({k: getattr(bl, k) for k in BROKER_COLUMNS})
    _write_atomic(a.out / BROKER_NAME, "﻿" + bbuf.getvalue())
    meta["broker_listings"] = len(b.broker_rows)
    meta["broker_enquired"] = sum(1 for x in b.broker_rows if x.enquired)
    _write_atomic(
        a.out / "approach_master.meta.json",
        json.dumps(meta, indent=1, ensure_ascii=False),
    )

    # report: tag-only firms and firms with one source only
    lines = [
        f"# Approach master build {meta['built_at']}",
        "",
        f"{len(firms)} firms: {n_appr} approached (proof), {n_tag} tag only (no proof), {phase2} with Phase 2 proof, {meta['recontact']} marked for recontact. {meta['out_of_scope']} firms out of scope (industry 2025, investors, advisers: only HubSpot or the live mailbox read, no medical name) are in approach_out_of_scope.csv, not counted.",
        "",
        "## Sources read",
        *[
            f"- {k}: {v['path']} (modified {v['modified']})"
            for k, v in b.sources_read.items()
        ],
        "",
        "## Not covered",
        *[f"- {x}" for x in meta["not_covered"] + b.notes],
        "",
        "## Rows per source",
        *[f"- {k}: {v}" for k, v in sorted(b.counts.items())],
        "",
        f"## Tag only, no proof ({n_tag}): approached = no under the rule of 11.12; listed so nobody reads a tag as an approach or misses one",
        *[
            f"- {f.domain or f.name}: " + "; ".join(e.detail for e in f.evidence)
            for f in firms
            if f.state == "check"
        ],
    ]
    _write_atomic(a.out / "approach_master_report.md", "\n".join(lines) + "\n")
    print(
        f"approach master: {len(firms)} firms, {n_appr} approached, {n_tag} tag only, {phase2} Phase 2 -> {out}"
    )
    for n in b.notes:
        print("NOTE:", n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
