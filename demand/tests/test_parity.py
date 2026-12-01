"""The page's sums (static/model.js under node) equal the Python model's totals in demand.db.
Runs on the synthetic fixture (always) and on the real build (when data/demand.db exists)."""

import json
import shutil
import subprocess

import pytest

from src import db
from src.payload import build_payload

from .conftest import ROOT


def js_totals(db_path, tmp_path):
    conn = db.connect(str(db_path))
    payload = build_payload(conn)
    py = db.meta(conn, "totals_default_cycles")
    py["pools"] = db.meta(conn, "pool_totals_default_cycles")
    py["winners"] = db.meta(conn, "winners")
    conn.close()
    pf = tmp_path / "payload.json"
    pf.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run(
        ["node", str(ROOT / "tests" / "parity.js"), str(pf)],
        capture_output=True,
        encoding="utf-8",
        text=True,
        check=True,
    ).stdout
    return py, json.loads(out)


def assert_equal(py, js):
    assert py["A"] and py["B"]
    pairs = [((p,), py[p], js[p]) for p in ("A", "B")]
    for pool in ("A", "B"):
        for p in ("A", "B"):
            pairs.append(((pool, p), py["pools"][pool][p], js["pools"][pool][p]))
    for pool in ("A", "B"):
        pw, jw = py["winners"][pool], js["winners"][pool]
        assert set(pw) == set(jw), (pool, set(pw) ^ set(jw))
        for k, v in pw.items():
            assert jw[k][0] == v["n"], (pool, k)
            tol = max(1, 0.5 * v["n"])  # the payload rounds each notice's value to whole euros
            assert jw[k][1] == pytest.approx(v["low"], rel=1e-6, abs=tol), (pool, k, "low")
            assert jw[k][2] == pytest.approx(v["high"], rel=1e-6, abs=tol), (pool, k, "high")
    for where, a, b in pairs:
        for y, (lo, hi) in a.items():
            jlo, jhi = b[str(y)]
            assert jlo == pytest.approx(lo, rel=1e-4, abs=50), (where, y, "low")
            assert jhi == pytest.approx(hi, rel=1e-4, abs=50), (where, y, "high")


needs_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


@needs_node
def test_js_totals_match_python_fixture(tmp_path, fixture_db):
    path, _, _ = fixture_db
    py, js = js_totals(path, tmp_path)
    assert_equal(py, js)
    assert (
        py["A"]["2028"][0] > 0 and py["A"]["2030"][0] > 0
    )  # framework chain reaches 2030 in the fixture


@needs_node
def test_js_totals_match_python_real(tmp_path, built_db):
    py, js = js_totals(built_db, tmp_path)
    assert_equal(py, js)
