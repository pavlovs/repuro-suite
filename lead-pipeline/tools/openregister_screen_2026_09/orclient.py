"""Minimal OpenRegister.de client with a local SQLite cache (credits are money)."""

import io
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

BASE = "https://api.openregister.de"
ENV = r"C:\Users\X1\Documents\OneDrive - Kamu Kapital\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline\.env"
# Persistent cache: every search / financials / owners response ever paid for lives here. Check it before spending credits.
CACHE = os.path.join(os.path.dirname(ENV), "data", "openregister_cache.db")


def api_key():
    for line in open(ENV, encoding="utf-8"):
        if line.startswith("OPENREGISTER_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("no key")


KEY = api_key()
HDR = {
    "Authorization": f"Bearer {KEY}",
    "Content-Type": "application/json",
    "Accept": "application/json",
    "User-Agent": "python-httpx/0.27.0",
}

con = sqlite3.connect(CACHE)
con.execute("CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, v TEXT, ts REAL)")
con.execute("CREATE TABLE IF NOT EXISTS credits (ts REAL, endpoint TEXT, cost INTEGER)")
con.commit()

COST = {"search": 10, "company": 10, "financials": 10, "owners": 10, "autocomplete": 1}


def _get(url, params=None):
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=HDR)
    return _do(req)


def _post(url, body):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers=HDR, method="POST"
    )
    return _do(req)


def _do(req, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")
            if e.code == 429 and i < tries - 1:
                time.sleep(3 * (i + 1))
                continue
            return e.code, {"error": body}
        except Exception as e:  # noqa
            if i < tries - 1:
                time.sleep(2)
                continue
            return 0, {"error": str(e)}


def cached(key, endpoint, fn):
    row = con.execute("SELECT v FROM cache WHERE k=?", (key,)).fetchone()
    if row:
        return json.loads(row[0])
    status, data = fn()
    if status == 200:
        con.execute(
            "INSERT OR REPLACE INTO cache VALUES (?,?,?)",
            (key, json.dumps(data), time.time()),
        )
        con.execute(
            "INSERT INTO credits VALUES (?,?,?)",
            (time.time(), endpoint, COST.get(endpoint, 0)),
        )
        con.commit()
        time.sleep(0.25)
        return data
    return {"_status": status, **(data if isinstance(data, dict) else {"data": data})}


def search(filters, query=None, page=1, per_page=100):
    body = {"filters": filters, "pagination": {"page": page, "per_page": per_page}}
    if query:
        body["query"] = {"value": query}
    key = "search:" + json.dumps(body, sort_keys=True)
    return cached(key, "search", lambda: _post(f"{BASE}/v1/search/company", body))


def company(cid):
    return cached(f"company:{cid}", "company", lambda: _get(f"{BASE}/v1/company/{cid}"))


def financials(cid):
    return cached(
        f"fin:{cid}", "financials", lambda: _get(f"{BASE}/v1/company/{cid}/financials")
    )


def owners(cid):
    return cached(
        f"owners:{cid}", "owners", lambda: _get(f"{BASE}/v1/company/{cid}/owners")
    )


def autocomplete(q):
    return cached(
        f"ac:{q}",
        "autocomplete",
        lambda: _get(f"{BASE}/v1/autocomplete/company", {"query": q}),
    )


def credits_used():
    return con.execute("SELECT COALESCE(SUM(cost),0) FROM credits").fetchone()[0]


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "probe"
    if cmd == "probe":
        # 1) learn the industry code format from a known company (Fox = Com2Med)
        ac = autocomplete("Com2Med GmbH & Co. KG")
        print("AUTOCOMPLETE:", json.dumps(ac, ensure_ascii=False)[:800])
        results = ac.get("results") or ac.get("data") or []
        if results:
            cid = results[0].get("company_id") or results[0].get("id")
            print("CID", cid)
            c = company(cid)
            print("COMPANY:", json.dumps(c, ensure_ascii=False)[:3000])
        # 2) small probe search
        s = search(
            [
                {"field": "purpose", "keywords": ["Medizintechnik"]},
                {"field": "employees", "min": "40"},
            ],
            per_page=5,
        )
        print("SEARCH:", json.dumps(s, ensure_ascii=False)[:2500])
        print("credits used so far:", credits_used())
