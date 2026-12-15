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
    assert "sec foldable" in _fn("p2FoldSec")


def test_typed_facts_editable_on_actionable_and_crm() -> None:
    act = _fn("p2PanelActionable")
    crm = _fn("p2PanelCrm")
    for body, where in ((act, "Actionable"), (crm, "CRM")):
        for helper in ("p2OwnerEd(r, v)", "p2StaffEd(r, v)", "p2AgeText(r, v)"):
            assert helper in body, f"{where}: {helper} missing"
        assert "'gf_phone'" in body and "'gf_email'" in body, (
            f"{where}: phone and mail not editable"
        )
    assert "p2Ed(r, 'revenue_tsd_eur'" in act
    owner = _fn("p2OwnerEd")
    assert (
        "p2Ed(r, 'gesellschafter_name'" in owner
        and "'gesellschafter_share_pct'" in owner
    )
    assert "p2Ed(r, 'ma_count'" in _fn("p2StaffEd")


def test_ebitda_filter_uses_the_size_block_band() -> None:
    """Roman 15.12: a size filter by EBITDA next to Staff; the band is the one the Size block shows."""
    assert "'ebitda'" in TPL[TPL.index("var P2_FILTER_IDS") :][:200]
    assert "ebitda.indexOf(p2BandOf(r))" in _fn("p2Rows")
    assert "var band = p2BandOf(r, v);" in _fn("p2PanelEnriched")
    assert "ms('ebitda', 'EBITDA'" in TPL


def test_out_on_actionable() -> None:
    """Roman 15.12: Out on Actionable as on Enriched, with the reason picker; Out again restores Call or Mail."""
    act = _fn("p2PanelActionable")
    assert "['Out', 'o', 'out']" in act and "p2OutPicker(" in act
    tool = _fn("p2Tool")
    assert "t === 'out'" in tool and "bk.act_decision = act0" in tool
    assert "id === 'actionable' && k === 'o'" in TPL


def test_revenue_and_ebitda_hover_and_thesis_fit_line() -> None:
    """Roman 15.12: hover on Revenue and EBITDA shows the filed years, the estimate or the calculation; the thesis fit
    leads the Segment and role line on every later stage."""
    pop = _fn("p2FinPop")
    assert (
        "p2Years(r)" in pop
        and "p2EstLine(e)" in pop
        and "EBITDA margin, assumed" in pop
    )
    for name in ("p2PanelActionable", "p2PanelEnriched"):
        body = _fn(name)
        assert "p2FinDd(r, v, 'revenue'" in body and "p2FinDd(r, v, 'ebitda'" in body, (
            name
        )
    assert "Thesis fit ' + tf + ' of 4" in _fn("p2TaxoSec")
