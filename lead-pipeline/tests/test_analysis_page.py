"""The one analysis page (Roman 24.12.2026 on Market: "why is this not combined with the funnel analysis? - which stage
does it show - ... We should be able to filter it"). It replaces the Market page of 17./18.12 and keeps what he accepted
there: thesis shading, Priority targets, revenue of all firms, codes with their names on hover."""

import re
from pathlib import Path

TPL = (Path(__file__).resolve().parents[1] / "src" / "pipeline" / "templates" / "dashboard_v2.html").read_text(encoding="utf-8")
BLK = TPL[TPL.index("// ===== FUNNEL ANALYSIS (Roman") : TPL.index("// ===== END FUNNEL ANALYSIS")]


def test_market_is_part_of_the_analysis_and_no_page_of_its_own() -> None:
    assert "renderMarket" not in TPL and "view-market" not in TPL and 'data-mode="market"' not in TPL
    assert "if (mode === 'analysis') { renderFunnelAnalysis(); return; }" in TPL
    assert "col: 'actionable', who: ''" in BLK  # opens on Actionable, All


def test_the_page_reads_the_funnel_batch_and_rules() -> None:
    assert "var recs = p2SetFirms(p2Set());" in BLK and "p2BatchSelect(" in BLK  # picked here or in the Funnel: the same firms
    assert "if (p2Entered(s.id, r)) o[s.id] = 1;" in BLK and "g = p2Got(r)" in BLK
    # every bar reads the value the Funnel's own filter reads: Ownership of a Long list firm comes from its website
    for same in ("own: p2FlagsOf(r).own[0]", "sb: p2StaffBracket(r)", "eb: band", "p2BandOf(r, v)", "p2AgeWord(f.age)"):
        assert same in BLK, same
    today = TPL[TPL.index("function tdPipe(records, who)") : TPL.index("// The board (Roman")]
    assert "got = p2Got(r);" in today  # Activity counts Reached and Meeting the same way


def test_what_he_accepted_on_market_stays() -> None:
    assert "'f4 ' : fit === 3 ? 'f3 '" in BLK and "Priority targets" in BLK
    assert "[f.st * P2_REV_PER_STAFF, 'staff']" in BLK and "0.225" not in BLK
    prio = BLK[BLK.index("function isPrio(f)") :][:220]
    for rule in ("faFit(f.ro, f.sg) === 4", "BIG[f.eb]", "f.own === 'Family'", "f.age >= 60", "!f.in.crm", "!f.in.lost", "!f.in.out"):
        assert rule in prio, rule
    assert "title=\"' + esc(SEGL[sg])" in BLK and "title=\"' + esc(ROLL[ro])" in BLK  # "Full role and segment only shows once you hover over"


def test_every_cut_filters_every_number() -> None:
    # the tiles, the bars and the list read one cut; a bar chart leaves out only its own filter for the light bars
    assert "function cut() { return P.filter(function(f) { return inCell(f) && pass(f); }); }" in BLK
    assert "renderTiles(M); renderChips(); renderMatrix(); renderCharts(M); renderList(M);" in BLK
    assert "SEG = FA_SEG.concat(" in BLK  # a firm without a segment has a cell too, so the matrix adds up


def test_the_page_says_nothing_under_its_numbers() -> None:
    """Roman 23.12: "everything subcommented with these lines - not necessary", "What does in the market even mean?"."""
    for gone in ("in the market", "of the market", "about ", "Click to", "click to", ", assumed", 'class="basis"', 'class="sub"'):
        assert gone not in re.sub(r"//[^\n]*", "", BLK), gone


def test_one_batch_picker_for_all_three_pages() -> None:
    """The Funnel's batch counts on the analysis and on Activity too (review 25.12: Activity counted all batches beside a picked one)."""
    assert "p2BatchSelect(document.getElementById('an-batch')" in BLK
    day = TPL[TPL.index("function renderToday()") : TPL.index("// ===== END TODAY")]
    assert "p2BatchSelect(document.getElementById('td-batch'), renderToday);" in day and "tdPipe(recs" in day and "tdPipe(DATA.records" not in day


def test_ids_and_styles_are_its_own() -> None:
    ids = set(re.findall(r"getElementById\('([^']*)'\)", BLK))
    assert ids and all(i.startswith("an-") or i == "view-analysis" for i in ids)
    a = TPL.index("/* ===== FUNNEL ANALYSIS (Roman 24.12")
    css = re.sub(r"/\*.*?\*/", "", TPL[a : TPL.index("</style>", a)], flags=re.S)
    sels = [sel.strip() for r in css.split("}") if "{" in r for sel in r.split("{")[0].split(",")]
    assert sels and all(s.startswith((".an", "#an-")) or s == ".fa .batchsel" for s in sels), sels  # the batch picker is shared with Activity
