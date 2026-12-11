"""Layout regression check for the Review > Taxonomy view (Roman 09.12.2026).

Measures the new build against the committed base at four viewports and fails when the
record panel scrolls more, the filter block grows, the queue list shrinks, or the page
overflows horizontally. Both servers must be running (new: --url, base: --base-url).

    python scripts/ui_layout_check.py --url http://localhost:8080 --base-url http://localhost:8090 --out data/output/ui_layout.json

Exit code 0 = every viewport PASS, 1 = at least one FAIL.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

from playwright.sync_api import Page, sync_playwright

VIEWPORTS: tuple[tuple[int, int], ...] = (
    (800, 842),
    (1280, 720),
    (1536, 864),
    (1920, 1080),
)

# The firm whose research fit carries the most red flags (the tallest record) in the chosen set.
_PICK_JS = """(set) => {
  const rows = (DATA.records || []).filter(r => r.review_set === set);
  let best = null, n = -1;
  rows.forEach(r => { const f = ((DATA.review_research || {})[r.domain] || {}).fit;
    const k = f && f.red_flags ? f.red_flags.length : 0; if (k > n) { n = k; best = r.domain; } });
  return best;
}"""

_MEASURE_JS = """() => {
  const rec = document.getElementById('record');
  const body = rec ? rec.querySelector('.p2-body') : null;
  const ov = el => el ? Math.max(0, el.scrollHeight - el.clientHeight) : 0;
  const last = document.getElementById('p2-comment');
  const filters = document.getElementById('p2-filters');
  const qlist = document.getElementById('qlist');
  const de = document.documentElement;
  return {
    record_overflow: ov(rec) + ov(body),
    last_control_below_fold: last ? Math.max(0, Math.round(last.getBoundingClientRect().bottom - window.innerHeight)) : null,
    filters_height: filters ? filters.offsetHeight : null,
    qlist_height: qlist ? qlist.clientHeight : null,
    h_overflow: Math.max(0, de.scrollWidth - de.clientWidth),
    active: (document.querySelector('#record .p2-name') || {}).textContent || ''
  };
}"""


def measure(page: Page, base_url: str, review_set: str, w: int, h: int) -> dict:
    page.set_viewport_size({"width": w, "height": h})
    page.goto(base_url.rstrip("/") + "/#taxonomy", wait_until="domcontentloaded")
    page.evaluate(
        "(s) => localStorage.setItem('allex_p2v2', JSON.stringify({set: s}))",
        review_set,
    )
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("#qlist .qitem", timeout=30000)
    domain: Optional[str] = page.evaluate(_PICK_JS, review_set)
    if domain:
        page.fill("#qsearch", domain)
        page.wait_for_timeout(300)
        page.click("#qlist .qitem")
    page.wait_for_timeout(600)
    out = page.evaluate(_MEASURE_JS)
    out["domain"] = domain
    return out


def verdict(base: dict, new: dict) -> list[str]:
    fails = []
    if new["record_overflow"] > base["record_overflow"]:
        fails.append(
            f"record overflow {new['record_overflow']} > base {base['record_overflow']}"
        )
    nb, bb = new["last_control_below_fold"] or 0, base["last_control_below_fold"] or 0
    if nb > bb:
        fails.append(f"comment box {nb}px below the fold > base {bb}px")
    if (new["filters_height"] or 0) > (base["filters_height"] or 0) + 4:
        fails.append(
            f"filters {new['filters_height']}px > base {base['filters_height']}px + 4"
        )
    if (new["qlist_height"] or 0) < (base["qlist_height"] or 0) - 10:
        fails.append(
            f"queue list {new['qlist_height']}px < base {base['qlist_height']}px - 10"
        )
    if new["h_overflow"] > 0:
        fails.append(f"horizontal overflow {new['h_overflow']}px")
    return fails


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--url", default="http://localhost:8080", help="server with the new build"
    )
    ap.add_argument(
        "--base-url",
        default="http://localhost:8090",
        help="server with the committed base",
    )
    ap.add_argument("--set", dest="review_set", default="vMaster-CALIB")
    ap.add_argument(
        "--out", type=Path, default=None, help="write the measurements as JSON"
    )
    ap.add_argument(
        "--screenshots",
        type=Path,
        default=None,
        help="folder for new-build screenshots",
    )
    args = ap.parse_args(argv)

    rows = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        for w, h in VIEWPORTS:
            base = measure(page, args.base_url, args.review_set, w, h)
            new = measure(page, args.url, args.review_set, w, h)
            if args.screenshots:
                args.screenshots.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(args.screenshots / f"taxonomy_{w}x{h}.png"))
            fails = verdict(base, new)
            rows.append(
                {"viewport": f"{w}x{h}", "base": base, "new": new, "fails": fails}
            )
        browser.close()

    keys = (
        "record_overflow",
        "last_control_below_fold",
        "filters_height",
        "qlist_height",
        "h_overflow",
    )
    print(f"firm: {rows[0]['new']['domain']}")
    print(f"{'viewport':<10} {'metric':<24} {'base':>6} {'new':>6}")
    for r in rows:
        for k in keys:
            print(
                f"{r['viewport']:<10} {k:<24} {str(r['base'][k]):>6} {str(r['new'][k]):>6}"
            )
        print(
            f"{r['viewport']:<10} {'verdict':<24} {'PASS' if not r['fails'] else 'FAIL: ' + '; '.join(r['fails'])}"
        )
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    return 0 if all(not r["fails"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
