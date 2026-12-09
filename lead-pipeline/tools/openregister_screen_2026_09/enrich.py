"""Financials + owners enrichment for classified candidates."""

import datetime as dt
import json
import sys

import orclient as oc

con = oc.con
con.execute(
    "CREATE TABLE IF NOT EXISTS fin (company_id TEXT PRIMARY KEY, fy TEXT, revenue REAL, ebitda REAL, ebit REAL, ebitda_proxy REAL, net_income REAL, employees INT, equity REAL, bst REAL, cash REAL, bank_debt REAL, salaries REAL, materials REAL, years INT, raw TEXT)"
)
con.execute(
    "CREATE TABLE IF NOT EXISTS own (company_id TEXT PRIMARY KEY, n_owners INT, natural INT, legal INT, owner_names TEXT, ages TEXT, max_age INT, min_age INT, legal_names TEXT, best_available INT, raw TEXT)"
)
con.commit()


def m(v):
    return None if v is None else round(v / 100_000_000, 3)  # cents -> M EUR


def parse_fin(cid, f):
    inds = f.get("indicators") or []
    if not inds:
        return (
            cid,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            0,
            json.dumps(f)[:2000],
        )
    # latest period with any P&L or balance data
    inds = sorted(inds, key=lambda x: x.get("date") or "", reverse=True)
    latest = inds[0]
    # prefer the latest year that has revenue if the very latest lacks it (filing lag)
    for x in inds[:3]:
        if x.get("revenue") is not None:
            latest = x
            break
    ebitda = latest.get("ebitda")
    ebit = latest.get("ebit")
    dep = latest.get("operating_depreciation") or 0
    proxy = None
    if ebitda is None:
        if ebit is not None:
            proxy = ebit + dep
        elif latest.get("income_before_tax") is not None:
            proxy = (
                latest["income_before_tax"]
                + (latest.get("interest_expense") or 0)
                - (latest.get("interest_income") or 0)
                + dep
            )
        elif latest.get("net_income") is not None:
            proxy = (
                latest["net_income"]
                + (latest.get("taxes") or 0)
                + (latest.get("interest_expense") or 0)
                + dep
            )
    return (
        cid,
        latest.get("date"),
        m(latest.get("revenue")),
        m(ebitda),
        m(ebit),
        m(proxy),
        m(latest.get("net_income")),
        latest.get("employees"),
        m(latest.get("equity")),
        m(latest.get("balance_sheet_total")),
        m(latest.get("cash")),
        m(latest.get("bank_debt")),
        m(latest.get("salaries")),
        m(latest.get("materials")),
        len(inds),
        json.dumps(inds[:3])[:4000],
    )


def parse_own(cid, o):
    owners = o.get("owners") or []
    nat, leg, names, ages, legal_names = 0, 0, [], [], []
    year = dt.date.today().year
    for w in owners:
        if w.get("type") == "natural_person" and w.get("natural_person"):
            nat += 1
            np_ = w["natural_person"]
            dob = np_.get("date_of_birth")
            age = None
            if dob:
                try:
                    age = year - int(dob[:4])
                except Exception:
                    age = None
            share = w.get("percentage_share")
            names.append(
                f"{np_.get('full_name')} ({age if age else '?'}{', ' + str(round(share)) + '%' if share else ''})"
            )
            if age:
                ages.append(age)
        elif w.get("type") == "legal_person":
            if (w.get("relation_type") or "") == "general_partner":
                continue  # Komplementär-GmbH is structure, not ownership
            leg += 1
            lp = w.get("legal_person") or {}
            legal_names.append(lp.get("name") or w.get("name"))
    return (
        cid,
        len(owners),
        nat,
        leg,
        "; ".join(names),
        ",".join(map(str, ages)),
        max(ages) if ages else None,
        min(ages) if ages else None,
        "; ".join(x for x in legal_names if x),
        1 if o.get("best_available") else 0,
        json.dumps(owners)[:4000],
    )


def targets(mode):
    if mode == "fit":
        return [
            r[0] for r in con.execute("SELECT company_id FROM cls WHERE verdict='FIT'")
        ]
    if mode == "weak_trade":
        return [
            r[0]
            for r in con.execute(
                "SELECT company_id FROM cls WHERE verdict='WEAK' AND reason LIKE '%trade%' AND reason NOT LIKE '%manufacturer%'"
            )
        ]
    if mode == "sized":
        # owners only for companies that clear a size bar
        return [
            r[0]
            for r in con.execute(
                """SELECT c.company_id FROM cls c LEFT JOIN fin f ON f.company_id=c.company_id
               WHERE c.verdict IN ('FIT') AND (
                 COALESCE(f.revenue,0) >= 8 OR COALESCE(f.ebitda, f.ebitda_proxy, 0) >= 0.9 OR COALESCE(f.employees,0) >= 40
                 OR c.company_id IN (SELECT company_id FROM bands WHERE dim='est_ebitda' AND lo >= 1.0)
                 OR c.company_id IN (SELECT company_id FROM bands WHERE dim='est_revenue' AND lo >= 8)
                 OR c.company_id IN (SELECT company_id FROM bands WHERE dim='employees' AND lo >= 40))"""
            )
        ]
    return []


if __name__ == "__main__":
    what = sys.argv[1]  # fin:fit | fin:weak_trade | own:sized
    kind, mode = what.split(":")
    ids = targets(mode)
    done = 0
    for cid in ids:
        if kind == "fin":
            if con.execute("SELECT 1 FROM fin WHERE company_id=?", (cid,)).fetchone():
                continue
            f = oc.financials(cid)
            if "_status" in f:
                print("ERR fin", cid, str(f)[:120])
                continue
            con.execute(
                "INSERT OR REPLACE INTO fin VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                parse_fin(cid, f),
            )
        else:
            if con.execute("SELECT 1 FROM own WHERE company_id=?", (cid,)).fetchone():
                continue
            o = oc.owners(cid)
            if "_status" in o:
                print("ERR own", cid, str(o)[:120])
                continue
            con.execute(
                "INSERT OR REPLACE INTO own VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                parse_own(cid, o),
            )
        con.commit()
        done += 1
    print(
        f"{what}: targets={len(ids)} fetched_now={done} credits_used={oc.credits_used()}"
    )
