"""Browser check for the Phase 2 panels (Roman 15.12.2026): on Enriched, Actionable and CRM every typed fact opens an
input and sends a save, no section is styled as a link on hover, ownership follows a typed owner, Who to reach folds
and unfolds. Moves three Long list firms to the later stages in page memory only; every save is intercepted, nothing
reaches pipeline.db. Needs the local dev server (see OPERATOR_RUNBOOK.md, port 8081).
Run: python tools/ui_edit_check.py [screenshot folder]. Exit code 1 on any failure."""

from __future__ import annotations

import json
import sys

from playwright.sync_api import sync_playwright

URL = "http://localhost:8081/"
OUT = sys.argv[1] if len(sys.argv) > 1 else "."
MUST = {
    "actionable": [
        "gf_phone",
        "gf_email",
        "gesellschafter_name",
        "gesellschafter_age",
        "ma_count",
        "revenue_tsd_eur",
    ],
    "crm": [
        "gf_phone",
        "gf_email",
        "gesellschafter_name",
        "gesellschafter_age",
        "ma_count",
    ],
    "enriched": [
        "gesellschafter_name",
        "gesellschafter_age",
        "ma_count",
        "revenue_tsd_eur",
        "gf_phone",
        "gf_email",
        "gf_name",
    ],
}
SETUP = """() => {
  mode = 'funnel'; pf.batch = P2_ALL; pf.fold = {};
  var rows = p2StageAll('longlist').filter(function(r) { return r.gesellschafter_name && +r.gesellschafter_age; });
  var a = rows[0], c = rows[1], e = rows[2];
  a.review_decision = 'enrich'; a.act_decision = 'call';
  c.review_decision = 'enrich'; c.act_decision = 'call'; c.outreach_status = 'noanswer';
  e.review_decision = 'enrich'; e.act_decision = null;
  pf.sel = { actionable: a.domain, crm: c.domain, enriched: e.domain };
  return [a.domain, c.domain, e.domain];
}"""
SEC_STYLE = """() => [].slice.call(document.querySelectorAll('#pf-panel .sec')).map(function(s) {
  var cs = getComputedStyle(s); return { label: s.querySelector('.label').firstChild.textContent, cursor: cs.cursor, size: cs.fontSize, deco: cs.textDecorationLine };
})"""
OWN_ROW = """() => { var d = [].slice.call(document.querySelectorAll('#pf-panel dt')).filter(function(x) { return x.textContent === 'Ownership'; })[0];
  return d ? d.nextElementSibling.textContent : null; }"""
EDITING = "() => { var a = document.activeElement; return !!(a && a.classList.contains('edin')); }"
SHOWN = "() => [].slice.call(document.querySelectorAll('#pf-panel .ed[data-ed]')).map(function(s) { return s.dataset.ed; })"


def main() -> int:
    writes: list[str] = []
    fails: list[str] = []

    def block_writes(
        route, request
    ) -> None:  # never write to the shared pipeline.db from a check
        if request.method != "GET":
            writes.append(request.post_data or "")
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"ok": True, "record": {}}),
            )
        else:
            route.continue_()

    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1600, "height": 1000})
        page.route("**/api/**", block_writes)
        page.goto(URL, wait_until="load", timeout=180000)
        page.wait_for_function(
            "() => typeof DATA !== 'undefined' && DATA.records && DATA.records.length > 1000",
            timeout=120000,
        )
        page.wait_for_timeout(6000)  # the page refreshes its data once after load
        print("firms moved in page memory:", page.evaluate(SETUP))
        for stage, must in MUST.items():
            page.evaluate("st => { pf.stage = st; renderCurrent(); }", stage)
            page.wait_for_timeout(500)
            secs = page.locator("#pf-panel .sec")
            for i in range(secs.count()):
                secs.nth(i).hover()
                page.wait_for_timeout(60)
                st = page.evaluate(SEC_STYLE)[i]
                if (
                    st["cursor"] != "auto"
                    or st["size"] != "13px"
                    or st["deco"] != "none"
                ):
                    fails.append(
                        f"{stage}: section {st['label']} styled as a link {st}"
                    )
            page.screenshot(path=f"{OUT}/ui_edit_check_{stage}.png")
            shown = page.evaluate(SHOWN)
            fails += [f"{stage}: {f} not editable" for f in must if f not in shown]
            for f in must:
                if f not in shown:
                    continue
                n0 = len(writes)
                page.locator(f"#pf-panel .ed[data-ed='{f}']").first.click()
                page.wait_for_timeout(120)
                if not page.evaluate(EDITING):
                    fails.append(f"{stage}: {f} click opens no input")
                    continue
                page.keyboard.press("End")
                page.keyboard.type("7")
                page.keyboard.press("Enter")
                page.wait_for_timeout(250)
                if len(writes) == n0 or f not in writes[-1]:
                    fails.append(f"{stage}: {f} sent no save")
            print(stage, "editable:", shown)
        # ownership follows the typed owner (a company name turns Family into Holding)
        page.evaluate("() => { pf.stage = 'actionable'; renderCurrent(); }")
        page.wait_for_timeout(400)
        before = page.evaluate(OWN_ROW)
        page.locator("#pf-panel .ed[data-ed='gesellschafter_name']").first.click()
        page.wait_for_timeout(100)
        page.keyboard.press("Control+A")
        page.keyboard.type("Muster Beteiligungs GmbH")
        page.keyboard.press("Enter")
        page.wait_for_timeout(300)
        after = page.evaluate(OWN_ROW)
        print("ownership before / after typing a company as owner:", before, "/", after)
        if before == after:
            fails.append("ownership did not follow the typed owner")
        # Who to reach folds to one line and unfolds with its editable facts
        page.locator("#pf-panel [data-fold='who']").click()
        page.wait_for_timeout(300)
        folded = page.evaluate(
            "() => !document.querySelector('#pf-panel .ed[data-ed=\"gf_phone\"]') && !!document.querySelector('#pf-panel .fold-sum')"
        )
        page.locator("#pf-panel [data-fold='who']").click()
        page.wait_for_timeout(300)
        back = page.evaluate(
            "() => !!document.querySelector('#pf-panel .ed[data-ed=\"gf_phone\"]')"
        )
        if not (folded and back):
            fails.append("Who to reach fold / unfold broken")
        print("saves sent (intercepted):", len(writes))
        print("FAILS:", fails or "none")
        b.close()
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
