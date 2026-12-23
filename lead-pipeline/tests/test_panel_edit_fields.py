"""Roman 15.12.2026: on Actionable and CRM the Who to reach block turned into one link on hover and owner, age,
ownership could not be changed. Two rules hold for good: no section block carries the Fold button's class, and
every fact a person can type is editable on every Phase 2 panel that shows it.
The browser check that clicks each field: tools/ui_edit_check.py (needs the dev server on 8081)."""

from __future__ import annotations

import re
from pathlib import Path

TPL = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "pipeline"
    / "templates"
    / "dashboard_v2.html"
).read_text(encoding="utf-8")


def _fn(name: str) -> str:
    """The body of one top-level JS function in the template."""
    start = TPL.index("function " + name + "(")
    nxt = re.compile(r"\n(?:function |var |// ---)").search(TPL, start + 10)
    return TPL[start : nxt.start() if nxt else len(TPL)]


def test_fold_button_style_never_reaches_a_section_block() -> None:
    assert re.search(r"^\.pf \.fold\s*[{:]", TPL, re.M) is None, (
        "the Fold button rule must be scoped to button.fold"
    )
    assert 'class="sec fold"' not in TPL and "'sec fold'" not in TPL
    # v4 (16.12): a block folds by its own head row, never by a button class on the block
    assert "data-blk=\"' + k + '\" aria-expanded=\"' + open + '\"" in _fn("p2Blk")


def test_typed_facts_editable_on_actionable_and_crm() -> None:
    # v4 (16.12): every stage shows the same blocks (p2PanelBody), so a fact editable on one stage is editable on all
    for name in ("p2PanelLonglist", "p2PanelEnriched", "p2PanelActionable", "p2PanelCrm"):
        assert "p2PanelBody(r, v, id)" in _fn(name), name
    body = _fn("p2PanelBody")
    for blk in ("p2ContactBlk(r, v, id)", "p2CompanyBlk(r, v, id)", "p2FinBlk(r, v, id)"):
        assert blk in body, blk
    contact, company, fin = _fn("p2ContactBlk"), _fn("p2CompanyBlk"), _fn("p2FinBlk")
    assert "p2Ed(r, 'gf_phone'" in contact and "p2Ed(r, 'gf_email'" in contact, "phone and mail not editable"
    assert "p2OwnerEd(r, v)" in company and "p2AgeText(r, v)" in company and "p2Ed(r, 'ma_count'" in company
    assert "p2Ed(r, 'revenue_tsd_eur'" in fin
    owner = _fn("p2OwnerEd")
    assert (
        "p2Ed(r, 'gesellschafter_name'" in owner
        and "'gesellschafter_share_pct'" in owner
    )


def test_ebitda_filter_uses_the_size_block_band() -> None:
    """Roman 15.12: a size filter by EBITDA next to Staff; the band is the one the Size block shows."""
    assert "'ebitda'" in TPL[TPL.index("var P2_FILTER_IDS") :][:200]
    assert "ebitda.indexOf(p2BandOf(r))" in _fn("p2Match")
    assert "var cur = band || p2BandOf(r, v);" in _fn("p2FinBlk")
    assert "ms('ebitda', 'EBITDA'" in TPL


def test_out_on_actionable() -> None:
    """Roman 15.12: Out on Actionable as on Enriched, with the reason picker; Out again restores Call or Mail."""
    act = _fn("p2PanelActionable")
    assert "p2Moves(r, id)" in act and "p2OutPicker(" in act
    assert "data-t=\"out\">Out' + p2K('o')" in _fn("p2Moves")
    tool = _fn("p2Tool")
    assert "t === 'out'" in tool and "bk.act_decision = act0" in tool
    assert "if (k === 'o') { e.preventDefault(); p2Tool('out'); return; }" in TPL


def test_revenue_and_ebitda_hover_and_thesis_fit_line() -> None:
    """Roman 15.12: hover on Revenue and EBITDA shows the filed years, the estimate or the calculation. Roman
    23.12: an estimate reads ~0.5 M€, and the thesis fit stands once, as the first badge."""
    pop = _fn("p2FinPop")
    assert (
        "p2Years(r)" in pop
        and "p2EstLine(e)" in pop
        and "EBITDA margin, assumed" in pop
    )
    fin = _fn("p2FinBlk")
    assert "dd('revenue'," in fin and "dd('ebitda'," in fin and "var pop = p2FinPop(r, v, what);" in fin
    assert "'About '" not in fin and ", assumed'" not in fin and "'~' + p2Eur(" in fin
    assert "Thesis" not in _fn("p2CodesBlk") and "Thesis" not in _fn("p2ResearchBlk") and "'Thesis ' + tf + ' of 4'" in _fn("p2Badges")
