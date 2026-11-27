import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FIX = Path(__file__).resolve().parent / "fixtures"
BUILT_DB = ROOT / "data" / "demand.db"


@pytest.fixture(scope="session")
def fixture_db(tmp_path_factory):
    """demand.db built from the synthetic raw pages in tests/fixtures/raw."""
    from src import db

    p = tmp_path_factory.mktemp("db") / "demand.db"
    facts, res = db.build(str(FIX / "raw"), str(p))
    return p, facts, res


@pytest.fixture(scope="session")
def built_db():
    """The real build (data/demand.db); tests that need it skip when it is absent."""
    if not BUILT_DB.exists():
        pytest.skip("data/demand.db not built")
    return str(BUILT_DB)


def notice(**kw):
    base = {
        "id": "1-2026",
        "date": "2026-01-01",
        "ft": "result",
        "nt": "can-standard",
        "td": "",
        "kind": "A",
        "veat": False,
        "buyer": "Klinikum Test",
        "city": "Berlin",
        "activity": "health",
        "cpv": ["33100000"],
        "title": "",
        "lots": "",
        "desc": "",
        "winners": [],
        "winner_src": "",
        "value": None,
        "value_src": "",
        "est": None,
        "est_src": "",
        "fw": False,
        "fw_src": "title",
        "start": [],
        "end": [],
        "dur": [],
        "proc": "",
        "pulls": ["equip"],
    }
    base.update(kw)
    return base


def page(notices):
    return json.dumps(
        {
            "totalNoticeCount": len(notices),
            "notices": notices,
            "iterationNextToken": None,
        },
        ensure_ascii=False,
    )


os.environ.setdefault("PYTHONIOENCODING", "utf-8")
