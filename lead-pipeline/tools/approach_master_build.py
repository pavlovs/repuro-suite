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
 10 Manual decisions: data/approach_manual.csv (recontact marks, sister links, firm aliases)

Usage:
  python tools/approach_master_build.py --db <copy of the live pipeline.db> [--out data/]
Excel files are read from a copy (an open workbook in Roman's Excel stays untouched).
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sqlite3
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

LP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LP))

from src.pipeline.approach import (  # noqa: E402
    GENERIC_MAIL_DOMAINS,
    MAIL_ALIAS,
    MASTER_COLUMNS,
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
}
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
        return datetime.utcfromtimestamp(v).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return norm_date(str(t)[:10])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--db",
        type=Path,
        help="copy of the live ALLEX pipeline.db (pull it from Fly first)",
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
        b.mails()
        b.hubspot()
        b.allex(a.db)
        b.deals()
        b.manual()

    # one Firm can sit under several keys (aliases): write each once
    firms, seen = [], set()
    for f in b.firms.values():
        if id(f) not in seen:
            seen.add(id(f))
            firms.append(f)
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
        return 1
    tmp_out.replace(out)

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
        "sources": b.sources_read,
        "counts": dict(sorted(b.counts.items())),
        "notes": b.notes,
        "not_covered": [
            "Flo's own mailbox (not reachable with the mail tool); his outreach is covered where Roman was in cc or the tracker logged it",
            "mails after the mailbox scan of 08.12.2026 (sent items of both of Roman's mailboxes were read on 15.12.2026: no target outreach after 08.12)",
            "phone calls not logged in HubSpot, the tracker or the ALLEX contact log",
        ],
    }
    (a.out / "approach_master.meta.json").write_text(
        json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8"
    )

    # report: tag-only firms and firms with one source only
    lines = [
        f"# Approach master build {meta['built_at']}",
        "",
        f"{len(firms)} firms: {n_appr} approached (proof), {n_tag} tag only (no proof), {phase2} with Phase 2 proof, {meta['recontact']} marked for recontact.",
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
    (a.out / "approach_master_report.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    print(
        f"approach master: {len(firms)} firms, {n_appr} approached, {n_tag} tag only, {phase2} Phase 2 -> {out}"
    )
    for n in b.notes:
        print("NOTE:", n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
