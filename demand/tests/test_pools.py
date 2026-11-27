"""Pool segments (A point-of-care IT, B hospital IT), winner grouping and the pool totals."""

import pytest

from src import db
from src.dm import model, pools


def seg_of(res, nid):
    return res["notice"][nid].get("seg")


def test_segments(fixture_db):
    _, _, res = fixture_db
    assert seg_of(res, "300-2024") == "B1"  # IT-Betrieb, service desk
    assert seg_of(res, "301-2023") == "B4"  # KIS
    assert seg_of(res, "302-2025") == "B6"  # notebooks
    assert (
        seg_of(res, "303-2024") == "A1"
    )  # medical PCs under an IT code are point-of-care
    assert seg_of(res, "304-2025") == "B2"  # SOC, § 391 SGB V
    assert seg_of(res, "400-2025") == "A2"  # carts from the keyword pull
    assert seg_of(res, "100-2024") == "A2"  # Medizin-PC und Visitenwagen: the cart wins
    assert seg_of(res, "107-2026") == "A4"  # endoscopy tower: device system, shown only
    assert seg_of(res, "101-2019") is None  # CT scanner is in neither pool
    assert seg_of(res, "200-2024") is None  # device service contract


def test_med_view_unchanged(fixture_db):
    """IT notices never enter the medical-equipment view or its totals."""
    path, _, res = fixture_db
    assert not res["notice"]["300-2024"]["med"] and res["notice"]["100-2024"]["med"]
    conn = db.connect(str(path))
    tot = db.meta(conn, "totals_default_cycles")
    conn.close()
    med = sum(e["low"] for e in res["A"] if res["notice"][e["nid"]]["med"])
    assert sum(lo for lo, _ in tot["A"].values()) == pytest.approx(med)


def test_winner_keys():
    assert pools.winner_key("Bechtle GmbH & Co. KG IT-Systemhaus") == "bechtle"
    assert pools.winner_key("Bechtle AG") == "bechtle"
    assert pools.winner_key("Rein Medical GmbH") == "rein medical"
    assert pools.winner_key("1") == ""


def test_winner_table_splits_lots(fixture_db):
    _, _, res = fixture_db
    w = model.winner_table(res["awards"], res["stats"], "B")
    assert w["bechtle"]["n"] == 2
    assert w["bechtle"]["low"] == pytest.approx(
        2000000 + 200000
    )  # notebooks split with CANCOM
    assert w["cancom"]["low"] == pytest.approx(200000)
    a = model.winner_table(res["awards"], res["stats"], "A")
    assert "rein medical" in a and "bechtle" not in a


def test_pool_totals(fixture_db):
    path, _, res = fixture_db
    conn = db.connect(str(path))
    pt = db.meta(conn, "pool_totals_default_cycles")
    conn.close()
    segs = model.pool_segments("B")
    want = sum(e["low"] for e in res["A"] if res["notice"][e["nid"]].get("seg") in segs)
    assert (
        sum(lo for lo, _ in pt["B"]["A"].values()) == pytest.approx(want) and want > 0
    )
    assert "A4" not in model.pool_segments("A")
    assert "A4" in model.pool_segments("A", all_segs=True)


def test_device_estimates_ignore_it_pulls(fixture_db):
    """Device value cells are identical with and without the it, itk and poc notices."""
    _, _, res = fixture_db
    with_all = model.value_table(res["awards"])
    med_only = model.value_table([n for n in res["awards"] if n["med"]])
    device = {k: v for k, v in with_all.items() if k[0] != "it" and not (isinstance(k[0], int) and k[0] >= 12)}
    assert device == med_only


def test_buyer_types():
    from src.dm.classify import btype

    auth = [
        "DAK-Gesundheit",
        "IKK classic",
        "Bayerisches Landesamt für Gesundheit und Lebensmittelsicherheit (LGL)",
        "Gesundheitsamt der Landeshauptstadt Wiesbaden",
        "Landeszentrum Gesundheit NRW",
        "IQTIG - Institut für Qualitätssicherung und Transparenz im Gesundheitswesen",
        "Kassenärztliche Vereinigung Nordrhein",
    ]
    hosp = [
        "Knappschaft Kliniken Solution GmbH",
        "Berufsgenossenschaftliches Universitätsklinikum Bergmannsheil",
        "Gesundheit Nord",
        "Gesundheitsverbund Landkreis Konstanz",
        "Vivantes - Netzwerk für Gesundheit",
    ]
    assert all(btype(n) == "Insurer or health authority" for n in auth), [(n, btype(n)) for n in auth]
    assert all(btype(n) in ("Public or municipal hospital", "University hospital", "Purchasing group") for n in hosp), [(n, btype(n)) for n in hosp]
    assert btype("ITSCare - IT-Services für den Gesundheitsmarkt GbR") == "Other health buyer"
