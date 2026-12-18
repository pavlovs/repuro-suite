"""Market view (Roman 17./18.12.2026: "something like a DASHBOARD that allows us to build and show the "market"",
"BUild it"): the approved mockup _drafts/261217_Repuro_ALLEX market view_mockup.html, copied into ALLEX. The numbers
were checked against a Python recount on a live copy (56 firms in the thesis fit 4 market, 122 in all)."""

import re
from pathlib import Path

TPL = (Path(__file__).resolve().parents[1] / "src" / "pipeline" / "templates" / "dashboard_v2.html").read_text(encoding="utf-8")
BLK = TPL[TPL.index("// ===== MARKET (Roman") : TPL.index("// ===== END MARKET")]


def test_rail_item_after_funnel_analysis_and_its_view() -> None:
    a, m = TPL.index('data-mode="analysis" title="Funnel analysis"'), TPL.index('data-mode="market" title="Market"')
    assert a < m < TPL.index('data-mode="phase1"')
    assert '<div class="view" id="view-market"></div>' in TPL
    assert "if (mode === 'market') { renderMarket(); return; }" in TPL
    assert "m === 'today' || m === 'market' || PHASE2_ONLY" in TPL


def test_the_population_is_every_firm_that_reached_actionable_crm_included() -> None:
    assert "r.review_set && p2InFunnel(r) && (p2InStage('actionable', r) || p2InStage('crm', r))" in BLK


def test_the_ids_and_styles_are_its_own() -> None:
    ids = set(re.findall(r"getElementById\('([^']*)'\)", BLK))
    assert ids and all(i.startswith("mk-") or i == "view-market" for i in ids)
    css = TPL[TPL.index("/* ===== MARKET (Roman") : TPL.index("/* ===== FUNNEL ANALYSIS (Roman")]
    rules = [r.split("{")[0] for r in css.split("}") if "{" in r and not r.strip().startswith("/*")]
    assert all(sel.strip().startswith((".mk", "/*")) for r in rules for sel in r.split(",") if sel.strip() and not sel.strip().startswith("/*")), rules


def test_revenue_uses_the_page_constant_and_rows_open_the_firm() -> None:
    assert "[f.st * P2_REV_PER_STAFF, 'staff']" in BLK and "0.225" not in BLK
    assert "pf.only = { from: 'Market', label: label, doms: doms };" in BLK
