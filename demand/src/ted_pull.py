"""TED re-pull for the demand model (25.11.2026).

Same queries as ted_sample/scripts/pull.py, plus eForms fields for framework flag, contract
start and end, durations, lot and framework values and the procedure identifier. Raw JSON pages
are kept (outdir) so later builds never need a second pull.

Usage: python -I pull_v2.py <outdir>
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")
URL = "https://api.ted.europa.eu/v3/notices/search"
FIELDS = [
    "publication-number",
    "publication-date",
    "notice-type",
    "form-type",
    "TD",
    "buyer-name",
    "buyer-city",
    "buyer-legal-type",
    "main-activity",
    "classification-cpv",
    "notice-title",
    "title-proc",
    "title-lot",
    "description-proc",
    "description-lot",
    "winner-name",
    "organisation-name-tenderer",
    "tender-value",
    "tender-value-cur",
    "total-value",
    "total-value-cur",
    "TVH",
    "TVL",
    "result-value-notice",
    "result-value-lot",
    "BT-161-NoticeResult",
    "BT-118-NoticeResult",
    "BT-709-LotResult",
    "BT-660-LotResult",
    "estimated-value-proc",
    "procedure-type",
    "contract-conclusion-date",
    # added 25.11.2026
    "BT-765-Lot",
    "BT-36-Lot",
    "BT-536-Lot",
    "BT-537-Lot",
    "BT-27-Lot",
    "BT-271-Lot",
    "BT-271-Procedure",
    "BT-04-notice",
    "BT-145-Contract",
]


def post(body, tries=10):
    data = json.dumps(body).encode()
    for i in range(tries):
        try:
            req = urllib.request.Request(
                URL, data=data, headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            wait = min(5 * (2**i), 120) if e.code == 429 else 3 * (i + 1)
            print(f"  HTTP {e.code}, retry in {wait}s", flush=True)
            time.sleep(wait)
        except Exception as e:
            print(f"  error {e}, retry", flush=True)
            time.sleep(5 * (i + 1))
    raise SystemExit("gave up")


def pull(name, query, outdir):
    token, page, got = None, 0, 0
    while True:
        page += 1
        fn = os.path.join(outdir, f"{name}_p{page:03d}.json")
        if os.path.exists(fn):
            d = json.load(open(fn, encoding="utf-8"))
        else:
            body = {
                "query": query,
                "fields": FIELDS,
                "limit": 200,
                "scope": "ALL",
                "paginationMode": "ITERATION",
            }
            if token:
                body["iterationNextToken"] = token
            d = post(body)
            with open(fn + ".tmp", "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
            os.replace(fn + ".tmp", fn)
            time.sleep(2.0)
        total = d.get("totalNoticeCount")
        n = len(d.get("notices", []))
        got += n
        token = d.get("iterationNextToken")
        print(f"{name} page {page}: {n}, cumulative {got}/{total}", flush=True)
        if not token or n == 0 or got >= total:
            break
    print(f"DONE {name}: {got} of {total}", flush=True)


IT_CPV = "(classification-cpv=72* OR classification-cpv=48* OR classification-cpv=302* OR classification-cpv=503*)"
HOSP_NAME = " OR ".join(
    f"buyer-name~{t}*"
    for t in (
        "klinik",
        "universitätsklinik",
        "krankenhaus",
        "universitätsmedizin",
        "charit",
        "uniklinik",
        "hospital",
        "spital",
    )
)
# Point-of-care IT terms (brief 27.11.2026, thesis A; CARE market notes 18.11.2026 blocks A to C).
POC_FT = " OR ".join(
    f"FT~{t}"
    for t in (
        "visitenwagen",
        '"EDV-Wagen"',
        '"IT-Wagen"',
        "dokumentationswagen",
        '"mobile Arbeitsstation"',
        "netzwerkisolator",
        "trenntransformator",
        '"medizinische Steckdosenleiste"',
        '"Medical PC"',
        '"Medizin-PC"',
        '"Panel-PC"',
        "befundmonitor*",
        '"medizinische Monitore"',
        '"medizinische Bildschirme"',
        "tragarmsystem",
    )
)

QUERIES = [
    (
        "equip",
        "buyer-country=DEU AND classification-cpv=331* AND publication-date>=20160101",
    ),
    (
        "maint",
        "buyer-country=DEU AND (classification-cpv=50421000 OR classification-cpv=50400000) AND publication-date>=20160101",
    ),
    # added 27.11.2026: thesis B (hospital IT, managed services, software) and thesis A terms outside CPV 331
    (
        "it",
        f"buyer-country=DEU AND {IT_CPV} AND publication-date>=20160101 AND main-activity=health",
    ),
    (
        "itk",
        f"buyer-country=DEU AND {IT_CPV} AND publication-date>=20160101 AND NOT main-activity=health AND ({HOSP_NAME})",
    ),
    (
        "poc",
        f"buyer-country=DEU AND publication-date>=20160101 AND ({POC_FT}) AND NOT classification-cpv=331* AND NOT classification-cpv=302* AND NOT classification-cpv=72* AND NOT classification-cpv=48* AND NOT classification-cpv=503*",
    ),
]
PAGES = {"equip": 90, "maint": 9, "it": 76, "itk": 3, "poc": 1}


def pull_all(outdir, dry_run=False):
    """Free TED Search API, no key. Existing pages in outdir are reused, so pull into a new dir to refresh."""
    if dry_run:
        for name, q in QUERIES:
            print(f"{name}: {q}  (~{PAGES.get(name, '?')} pages of 200, 2 s apart)")
        return
    os.makedirs(outdir, exist_ok=True)
    for name, q in QUERIES:
        pull(name, q, outdir)


if __name__ == "__main__":
    pull_all(sys.argv[1])
