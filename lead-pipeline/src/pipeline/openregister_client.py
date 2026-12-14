"""The one OpenRegister.de client: cache first, credit cap, dry run.

Credits are money. Every response ever paid for lives in the SQLite cache
(``data/openregister_cache.db``, tables ``cache(k, v, ts)`` and ``credits(ts, endpoint, cost)``),
the same file and key scheme the 2026-09 screen and the 2026-12 enrich tools wrote:
``ac:<query>``, ``owners:<cid>``, ``company:<cid>``, ``fin:<cid>``.

* A cache hit costs nothing and is always served, also in a dry run.
* A dry run never calls the API: a miss raises :class:`DryRunMiss` (a BaseException, so the broad
  ``except Exception`` blocks in enrich.py cannot swallow it) and adds the call's cost to
  ``would_spend``.
* A paid run stops with :class:`CapReached` before the call that would cross ``cap``.
* HTTP 402 (account out of credits) raises :class:`OutOfCredits`.

enrich.py routes its OpenRegister calls through the active client (``enrich.set_openregister_client``),
so the waterfall, the UBO lookup and the register job share one cache and one budget.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from collections import Counter
from pathlib import Path
from typing import Callable, Optional

import httpx

from src.config import settings

logger = logging.getLogger(__name__)

COST: dict[str, int] = {
    "autocomplete": 1,
    "owners": 10,
    "company": 10,
    "financials": 10,
    "search": 10,
    "holdings": 10,
}

DEFAULT_CACHE = Path(__file__).resolve().parents[2] / "data" / "openregister_cache.db"


class DryRunMiss(BaseException):
    """A dry run reached a call that is not in the cache."""

    def __init__(self, endpoint: str, key: str) -> None:
        super().__init__(f"dry run: {endpoint} not cached ({key})")
        self.endpoint = endpoint
        self.key = key


class CapReached(BaseException):
    """The next paid call would cross the run's credit cap."""


class OutOfCredits(BaseException):
    """OpenRegister answered 402: the account has no credits left."""


class OpenRegisterClient:
    def __init__(
        self,
        cache_path: Optional[Path] = None,
        api_key: Optional[str] = None,
        dry_run: bool = True,
        cap: Optional[int] = None,
        delay_s: float = 0.3,
    ) -> None:
        self.cache_path = Path(cache_path or DEFAULT_CACHE)
        self.api_key = api_key if api_key is not None else settings.OPENREGISTER_API_KEY
        self.dry_run = dry_run
        self.cap = cap
        self.delay_s = delay_s
        self.spent = 0
        self.hits: Counter[str] = Counter()
        self.paid: Counter[str] = Counter()
        self.would_spend: Counter[str] = Counter()
        self._known: Optional[dict] = None
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(self.cache_path, timeout=10)
        self._con.execute("PRAGMA journal_mode=DELETE")
        self._con.execute(
            "CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, v TEXT, ts REAL)"
        )
        self._con.execute(
            "CREATE TABLE IF NOT EXISTS credits (ts REAL, endpoint TEXT, cost INTEGER)"
        )
        self._con.commit()

    def spent_today(self) -> int:
        midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        return int(self._con.execute("SELECT COALESCE(SUM(cost), 0) FROM credits WHERE ts >= ?", (midnight,)).fetchone()[0])

    # -- core -------------------------------------------------------------------------------
    def peek(self, key: str) -> Optional[dict]:
        row = self._con.execute("SELECT v FROM cache WHERE k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def _cached(
        self, key: str, endpoint: str, fetch: Callable[[], httpx.Response]
    ) -> Optional[dict]:
        hit = self.peek(key)
        if hit is not None:
            self.hits[endpoint] += 1
            return hit
        cost = COST[endpoint]
        if self.dry_run:
            self.would_spend[endpoint] += cost
            raise DryRunMiss(endpoint, key)
        if self.cap is not None and self.spent + cost > self.cap:
            raise CapReached(f"cap {self.cap} reached at {self.spent} credits")
        if not self.api_key:
            raise RuntimeError("OPENREGISTER_API_KEY not set")
        resp = None
        for attempt in range(3):
            try:
                resp = fetch()
            except httpx.HTTPError as e:
                logger.warning("OpenRegister %s %s: %s", endpoint, key, e)
                time.sleep(2 * (attempt + 1))
                continue
            if resp.status_code == 429:
                time.sleep(3 * (attempt + 1))
                continue
            break
        if resp is None:
            return None
        if resp.status_code == 402:
            raise OutOfCredits(resp.text[:200])
        if resp.status_code == 404:  # the register has nothing here (no owner list of an AG): an answer, kept
            self._con.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?)", (key, json.dumps({"not_found": True}), time.time()))
            self._con.commit()
            return {"not_found": True}
        if resp.status_code != 200:
            logger.warning(
                "OpenRegister %s HTTP %d for %s", endpoint, resp.status_code, key
            )
            return None
        data = resp.json()
        now = time.time()
        self._con.execute(
            "INSERT OR REPLACE INTO cache VALUES (?,?,?)", (key, json.dumps(data), now)
        )
        self._con.execute("INSERT INTO credits VALUES (?,?,?)", (now, endpoint, cost))
        self._con.commit()
        if endpoint == "autocomplete" and self._known is not None:
            for r in data.get("results") or []:
                if r.get("company_id"):
                    self._known.setdefault(r["company_id"], r)
        self.spent += cost
        self.paid[endpoint] += 1
        time.sleep(self.delay_s)
        return data

    def _get(self, path: str, params: Optional[dict] = None) -> httpx.Response:
        return httpx.get(
            f"{settings.OPENREGISTER_BASE_URL}{path}",
            params=params,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Accept": "application/json",
            },
            timeout=20,
            follow_redirects=True,  # a company that moved to another court answers 301 with its new id
        )

    def known_company(self, cid: str) -> Optional[dict]:
        """The firm as any paid answer described it (name, address, number, legal form), free."""
        if self._known is None:
            self._known = {}
            for (v,) in self._con.execute("SELECT v FROM cache WHERE k LIKE 'ac:%'"):
                for r in (json.loads(v) or {}).get("results") or []:
                    if r.get("company_id"):
                        self._known.setdefault(r["company_id"], r)
        return self._known.get(cid)

    # -- endpoints ----------------------------------------------------------------------------
    def autocomplete(self, query: str) -> Optional[dict]:
        return self._cached(
            f"ac:{query}",
            "autocomplete",
            lambda: self._get("/v1/autocomplete/company", {"query": query}),
        )

    def owners(self, cid: str) -> Optional[dict]:
        return self._cached(
            f"owners:{cid}", "owners", lambda: self._get(f"/v1/company/{cid}/owners")
        )

    def company(self, cid: str) -> Optional[dict]:
        return self._cached(
            f"company:{cid}", "company", lambda: self._get(f"/v1/company/{cid}")
        )

    def financials(self, cid: str) -> Optional[dict]:
        return self._cached(
            f"fin:{cid}",
            "financials",
            lambda: self._get(f"/v1/company/{cid}/financials"),
        )

    def search(self, body: dict) -> Optional[dict]:
        key = "search:" + json.dumps(body, sort_keys=True)
        return self._cached(
            key,
            "search",
            lambda: httpx.post(
                f"{settings.OPENREGISTER_BASE_URL}/v1/search/company",
                json=body,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Accept": "application/json",
                },
                timeout=30,
            ),
        )

    # -- accounting ---------------------------------------------------------------------------
    def credits_logged(self) -> int:
        return int(
            self._con.execute("SELECT COALESCE(SUM(cost),0) FROM credits").fetchone()[0]
        )

    def stats(self) -> dict:
        return {
            "cache_hits": dict(self.hits),
            "paid_calls": dict(self.paid),
            "spent": self.spent,
            "would_spend": dict(self.would_spend),
        }

    def close(self) -> None:
        self._con.close()
