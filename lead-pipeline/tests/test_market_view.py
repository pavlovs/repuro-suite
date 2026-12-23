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
    a = TPL.index("/* ===== MARKET (Roman")
    css = re.sub(r"/\*.*?\*/", "", TPL[a : TPL.index("</style>", a)], flags=re.S)
    rules = [r.split("{")[0] for r in css.split("}") if "{" in r]
    assert all(sel.strip().startswith((".mk", "/*")) for r in rules for sel in r.split(",") if sel.strip() and not sel.strip().startswith("/*")), rules


def test_revenue_uses_the_page_constant_and_rows_open_the_firm() -> None:
    assert "[f.st * P2_REV_PER_STAFF, 'staff']" in BLK and "0.225" not in BLK
    assert "pf.only = { from: 'Market', label: label, doms: doms };" in BLK


def test_the_page_opens_on_every_actionable_firm_and_says_nothing_twice() -> None:
    """Roman 23.12: "Why does the market and the funnel show different numbers?", "What does in the market even mean?",
    "everything subcommented with these lines - not necessary", "literally "about 285" in the calling card"."""
    assert "function inSel(f) { return !picked() || !!sel[key(f.ro, f.sg)]; }" in BLK  # nothing picked = all, as the Funnel tab
    boot = BLK[BLK.index("window.renderMarket = function()") :]
    assert "pickTf4()" in boot and boot.count("pickTf4()") == 1  # only behind its link
    for gone in ("in the market", "of the market", "'about ", "about ' +", "mk-sub", 'class="basis"', 'class="c"', "Click to", "click to", "Band from", ", assumed"):
        assert gone not in BLK.split("var DIMS")[0].split("function build()")[1] + BLK[BLK.index("var sel = {}") :], gone
    assert "t === '-0.0' ? '0.0' : t" in BLK
    assert "SEG = FA_SEG.concat(" in BLK  # a firm without a segment has a cell too, so the matrix adds up
    assert "faPct(via.filter(f).length, p)" in TPL and "faPct(via.length, pre.length)" in TPL  # never above 100%
