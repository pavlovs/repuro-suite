"""scripts/merge_fly_db.py: Fly's live review DB merged into the local Phase 1 master. Temp DBs only."""

from __future__ import annotations

import importlib.util
import sqlite3
from pathlib import Path

from src.pipeline import db as pipeline_db

_SPEC = importlib.util.spec_from_file_location(
    "merge_fly_db", Path(__file__).resolve().parents[1] / "scripts" / "merge_fly_db.py"
)
mfd = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mfd)  # type: ignore[union-attr]


def _mk(path: Path, rows: list[dict]) -> Path:
    pipeline_db.ensure_schema(path)
    with pipeline_db.get_connection(path) as conn:
        for r in rows:
            base = {"id": r["domain"][:12], "full_name": r["domain"], "profile_id": "mti_germany",
                    "source": "WLW", "ingested_at": "2026-12-09T00:00:00", "review_set": "DISCOVERY-2"}
            base.update(r)
            conn.execute(
                f"INSERT INTO company_records ({', '.join(base)}) VALUES ({', '.join('?' * len(base))})",
                list(base.values()),
            )
    return path


def _log(path: Path, *rows: tuple) -> None:
    with sqlite3.connect(path) as c:
        c.executemany(
            "INSERT INTO activity_log (domain, actor, field, old_value, new_value, changed_at) VALUES (?,?,?,?,?,?)",
            rows,
        )


def _row(path: Path, dom: str) -> dict:
    with pipeline_db.get_connection(path) as conn:
        return dict(conn.execute("SELECT * FROM company_records WHERE domain = ?", (dom,)).fetchone())


def test_merge_fly_newer_wins_local_newer_kept_log_copied(tmp_path: Path) -> None:
    local = _mk(tmp_path / "local.db", [
        {"domain": "a.de", "review_decision": None, "taxo_updated_at": None, "klass_segment": "POC",
         "taxo2_set_by": "m40-v2", "taxo2_set_at": "2026-12-09T08:00:00"},
        {"domain": "b.de", "review_decision": "enrich", "review_comment": "local newer", "category": "MTI",
         "taxo_set_by": "manual", "taxo_updated_at": "2026-12-09T12:00:00"},
        {"domain": "c.de", "region": "Nord"},
    ])
    fly = _mk(tmp_path / "fly.db", [
        {"domain": "a.de", "review_decision": "out", "out_reason": "Lab", "review_comment": "Fly",
         "taxo_set_by": "manual", "taxo_updated_at": "2026-12-09T11:00:00", "klass_segment": "FIT",
         "klass_role": "SER", "taxo2_set_by": "roman", "taxo2_set_at": "2026-12-09T11:00:00", "category": "Hygiene"},
        {"domain": "b.de", "review_decision": "out", "review_comment": "Fly older", "category": "Other",
         "taxo_set_by": "manual", "taxo_updated_at": "2026-12-09T10:00:00"},
        {"domain": "c.de", "region": "West"},  # Fly's current value; its log rows below lead here
        {"domain": "flyonly.de", "review_set": "vMaster", "review_decision": "long list"},
    ])
    shared = ("c.de", "roman", "prio", None, "Prio 1", "2026-12-08T09:00:00")
    _log(local, shared)
    _log(fly, shared, ("c.de", "roman", "region", "Nord", "Süd", "2026-12-09T09:00:00"),
         ("c.de", "roman", "region", "Süd", "West", "2026-12-09T09:30:00"))

    rep = mfd.merge(fly, local, apply=False)
    assert rep["changes"]["review edits (Fly newer)"] == 1
    assert _row(local, "a.de")["review_decision"] is None  # report only: nothing written

    rep = mfd.merge(fly, local, apply=True)
    a, b, c = _row(local, "a.de"), _row(local, "b.de"), _row(local, "c.de")
    assert (a["review_decision"], a["out_reason"], a["review_comment"]) == ("out", "Lab", "Fly")
    assert (a["klass_segment"], a["klass_role"], a["taxo2_set_by"]) == ("FIT", "SER", "roman")
    assert (b["review_decision"], b["review_comment"]) == ("enrich", "local newer")  # local newer kept
    assert (a["category"], b["category"]) == ("Hygiene", "MTI")  # Category rides with the review fields
    assert c["region"] == "West"  # newest Fly-only log row applied
    assert _row(local, "flyonly.de")["review_set"] == "vMaster"
    with sqlite3.connect(local) as conn:
        assert conn.execute("SELECT COUNT(*) FROM activity_log").fetchone()[0] == 3
    assert rep["changes"]["activity_log rows copied (Fly-only)"] == 2
    assert rep["changes"]["rows inserted (Fly-only firm)"] == 1
    assert rep["integrity"] == "ok"
    # idempotent
    again = mfd.merge(fly, local, apply=True)
    assert sum(again["changes"].values()) == 0


def test_merge_keeps_local_newer_hand_edit_and_null_stamp_never_overwrites(tmp_path: Path) -> None:
    local = _mk(tmp_path / "local.db", [
        {"domain": "c.de", "gf_name": "Local New", "review_decision": "enrich", "taxo_set_by": "manual",
         "taxo_updated_at": "2026-12-09T10:00:00"},
        {"domain": "d.de", "gf_name": "Old", "review_set": "DISCOVERY-2"},
    ])
    fly = _mk(tmp_path / "fly.db", [
        {"domain": "c.de", "gf_name": "Fly Old", "review_decision": None, "taxo_updated_at": None},
        {"domain": "d.de", "gf_name": "Fly Current", "review_set": "vMaster",
         "taxo_set_by": "manual", "taxo_updated_at": "2026-12-09T11:00:00"},
    ])
    _log(fly, ("c.de", "roman", "gf_name", None, "Fly Old", "2026-12-09T08:00:00"),
         ("d.de", "roman", "gf_name", "Old", "Fly Current", "2026-12-09T09:00:00"))
    _log(local, ("c.de", "roman", "gf_name", "Fly Old", "Local New", "2026-12-09T12:00:00"))
    rep = mfd.merge(fly, local, apply=True)
    c, d = _row(local, "c.de"), _row(local, "d.de")
    assert c["gf_name"] == "Local New" and c["review_decision"] == "enrich"  # local newer, NULL Fly stamp
    assert rep["changes"]["hand edits kept (local newer)"] == 1
    assert d["gf_name"] == "Fly Current" and d["review_set"] == "vMaster"  # set travels with the review fields


def test_merge_report_mode_never_creates_a_db(tmp_path: Path) -> None:
    fly = _mk(tmp_path / "fly.db", [{"domain": "a.de"}])
    missing = tmp_path / "nope.db"
    import pytest

    with pytest.raises(FileNotFoundError):
        mfd.merge(fly, missing, apply=False)
    assert not missing.exists()
