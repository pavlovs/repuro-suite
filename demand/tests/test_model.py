"""Model rules on a synthetic TED fixture, and sum consistency on the real build."""

from datetime import date

import pytest

from src import db
from src.dm import classify, model


def awards_by_id(res):
    return {n["id"]: n for n in res["awards"]}


def test_build_fixture(fixture_db):
    path, facts, res = fixture_db
    assert facts["cut"] == "2026-11-20"
    assert facts["buyers"] == 3  # police buyer outside the universe; KV buyer from the IT pull
    # 12 award notices: one repeated procedure+value dropped, one repeat without a value dropped
    # (104-2025 repeats 103-2025 a day later, spec v2), blood products excluded
    assert facts["awards"] == 16  # plus 6 IT awards and 1 cart award from the keyword pull
    assert "111-2024" not in awards_by_id(res)
    assert "106-2024" not in awards_by_id(res)
    assert "104-2025" not in awards_by_id(res) and "103-2025" in awards_by_id(res)
    assert facts["awards_dropped_as_repeat"] == 2
    assert facts["open_tenders"] == 1


def test_values_and_placeholders(fixture_db):
    _, _, res = fixture_db
    a = awards_by_id(res)
    assert a["101-2019"]["value"] == 500000
    assert (
        a["103-2025"]["value"] is None
    )  # eForms placeholder 1 EUR is missing, not a value
    lo, hi, obs = model.values(a["103-2025"], res["stats"])
    assert not obs and lo > 0 and hi >= lo


def test_classes(fixture_db):
    _, _, res = fixture_db
    a = awards_by_id(res)
    names = {k: classify.CLASSES[v["cls"]] for k, v in a.items()}
    assert names["101-2019"] == "Imaging & radiotherapy"
    assert names["102-2023"] == "Consumables & implants"
    assert names["103-2025"] == "Anaesthesia, ventilation & ICU"
    assert names["100-2024"] == "Medical IT"
    assert names["200-2024"] == "Service & maintenance"
    assert (
        names["110-2024"] == "Consumables & implants"
    )  # pacemakers by title, not the defibrillator code
    assert (
        names["112-2023"] == "Service & maintenance"
    )  # pure service title beats a diagnostics CPV


def test_path_a_events(fixture_db):
    _, _, res = fixture_db
    ev = [e for e in res["A"]]
    by = {}
    for e in ev:
        by.setdefault((e["nid"], e["type"]), []).append(e)
    fw = by[("100-2024", "framework re-tender")]
    assert [e["year"] for e in fw] == [
        2028
    ]  # BT-537 end 30.06.2028, next term ends 2032
    assert fw[0]["low"] == 1000000
    fw2 = by[("109-2025", "framework re-tender")]
    assert [e["year"] for e in fw2] == [
        2028,
        2030,
    ]  # 2-year term from 31.12.2026: chains twice
    rep = by[("101-2019", "replacement due")]
    assert [e["year"] for e in rep] == [2029]  # imaging cycle 10 years
    rr = by[("102-2023", "recurring purchases")]
    assert len(rr) == 4 and rr[0]["low"] == pytest.approx(100000 / model.WIN_YEARS)
    assert ("200-2024", "recurring purchases") in by  # service runs at its rate


def test_fit_tiers(fixture_db):
    _, _, res = fixture_db
    a = awards_by_id(res)
    assert a["100-2024"]["fit"]["care"][0] == "direct"
    assert a["100-2024"]["fit"]["cimmed"][0] == "direct"  # Visitenwagen in the title
    assert (
        a["103-2025"]["fit"]["care"][0] == "channel"
    )  # won by Dräger; narcosis devices also thesis, channel is stronger
    assert a["200-2024"]["fit"] == {}  # service contracts never fit
    assert "care" not in a["101-2019"]["fit"]
    sig = [s for s in res["open"] if s["nid"] == "107-2026"][0]
    assert sig["fit"]["care"][0] == "thesis" and sig["low"] == 300000


def test_add_years_half_up():
    assert model.add_years(date(2020, 1, 1), 10) == date(2020, 1, 1).fromordinal(
        date(2020, 1, 1).toordinal() + 3653
    )
    assert model.add_years(date(2020, 1, 1), 6) == date(2020, 1, 1).fromordinal(
        date(2020, 1, 1).toordinal() + 2192
    )


def test_sums_consistent(fixture_db):
    _, _, res = fixture_db
    A = res["A"]
    tot = sum(e["low"] for e in A)
    for key in (
        lambda e: e["year"],
        lambda e: e["cls"],
        lambda e: res["buyers"][e["b"]]["land"],
        lambda e: res["buyers"][e["b"]]["type"],
    ):
        assert sum(v["low"] for v in model.agg(A, key).values()) == pytest.approx(tot)


def test_real_build_paths_agree(built_db):
    conn = db.connect(built_db)
    tot = db.meta(conn, "totals_default_cycles")
    facts = db.meta(conn, "facts")
    conn.close()
    a = sum(model.mid(lo, hi) for lo, hi in tot["A"].values())
    b = sum(model.mid(lo, hi) for lo, hi in tot["B"].values())
    assert abs(a - b) / b < 0.10, (
        "dated model and run-rate drifted more than 10% apart over four years"
    )
    assert facts["buyers"] > 1000 and facts["awards_usable_value"] > 2000


def test_term_chain_and_blocks(monkeypatch):
    """Spec v2: a framework without a published term takes the median published term of its
    segment or family, never the 4-year cap while medians exist; blocks follow segment, then class."""
    from datetime import date

    from src.dm import blocks

    monkeypatch.setattr(model, "TERM_MEDIAN", {"B5": 3.0, "it": 2.5, "med": 3.0})
    n = {"fw": True, "start": [], "end": [], "dur": [], "date": "2025-01-01", "seg": "B5", "cls": 16}
    end, term, basis = model.fw_end(n)
    assert (term, basis) == (3.0, "median published term") and end.year == 2028
    n2 = dict(n, seg="B2", cls=13)
    assert model.fw_end(n2)[1] == 2.5  # family median when the segment has too few terms
    n3 = dict(n, link_dur=2.0)
    assert model.fw_end(n3)[1:] == (2.0, "linked tender notice")
    monkeypatch.setattr(model, "TERM_MEDIAN", {})
    assert model.fw_end(n)[1] == 4.0  # last resort only
    assert blocks.block("A2", 10, False, "") == "poc_cart"
    assert blocks.block(None, 11, True, "Wartung Medizintechnik") == "svc"
    assert blocks.block(None, 1, True, "OP-Leuchten") == "fit_infra"
    assert blocks.block(None, 9, True, "Implantate") is None
    assert blocks.block(None, 3, False, "") is None
    assert date(2028, 1, 1) <= end
