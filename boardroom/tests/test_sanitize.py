"""Paste sanitization: client paste handler present in the editor script,
server sanitizer strips style/wrappers and preserves the semantic whitelist.
"""

import pytest
from fastapi.testclient import TestClient

from src.sanitize import sanitize_inline_html


# ---------------------------------------------------------------------------
# 1. server sanitizer — unit


def test_strips_style_attribute():
    raw = '<span style="font-size:13.5px">hello</span>'
    assert sanitize_inline_html(raw) == "hello"


def test_strips_teams_data_attribute_span():
    raw = '<span data-teams-content-id="1" style="color:red">world</span>'
    assert sanitize_inline_html(raw) == "world"


def test_unwraps_font_and_div_keeps_text():
    raw = '<div><font face="Arial" color="#000">plain</font></div>'
    assert sanitize_inline_html(raw) == "plain"


def test_whitelisted_tags_survive_without_attrs():
    raw = '<b class="x">bold</b> <i style="color:red">italic</i><br><ul><li>one</li></ul><p>para</p>'
    assert (
        sanitize_inline_html(raw)
        == "<b>bold</b> <i>italic</i><br><ul><li>one</li></ul><p>para</p>"
    )


def test_drops_script_and_style_content():
    raw = "<style>.x{color:red}</style>keep<script>alert(1)</script>"
    assert sanitize_inline_html(raw) == "keep"


def test_nested_unwrap_preserves_whitelisted_child():
    raw = '<span style="font-family:Calibri"><b>bold in span</b></span>'
    assert sanitize_inline_html(raw) == "<b>bold in span</b>"


def test_plain_text_passthrough():
    assert sanitize_inline_html("just text") == "just text"


# ---------------------------------------------------------------------------
# 2. server sanitizer — wired into the save endpoint


@pytest.fixture(autouse=True)
def isolated_db(monkeypatch, tmp_path):
    db_path = tmp_path / "test_investor.db"
    monkeypatch.setenv("INVESTOR_DB", str(db_path))

    import src.db as db_mod

    db_mod.close_conn()
    yield str(db_path)
    db_mod.close_conn()


@pytest.fixture()
def client(isolated_db):
    from src import db as db_mod
    from src.api import app

    conn = db_mod.get_conn()
    for uid, name, initials, role in [
        ("rd", "Roman", "RD", "admin"),
        ("strada", "Strada", "ST", "investor"),
    ]:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, name, initials, role) VALUES (?,?,?,?)",
            (uid, name, initials, role),
        )
    conn.commit()

    with TestClient(app) as c:
        yield c


def _admin():
    return {"X-Remote-User": "roman"}


def test_save_strips_style_from_teams_paste(client):
    payload = {
        "edit_id": "tile-3-body",
        "content": '<span style="font-size:13.5px" data-teams-content-id="x">Q3 update</span>',
    }
    r = client.post("/api/inline-edit", json=payload, headers=_admin())
    assert r.status_code == 200

    from src import db as db_mod

    row = (
        db_mod.get_conn()
        .execute("SELECT content FROM inline_edits WHERE edit_id='tile-3-body'")
        .fetchone()
    )
    assert "style=" not in row["content"]
    assert "data-teams" not in row["content"]
    assert row["content"] == "Q3 update"


def test_save_preserves_whitelisted_tags(client):
    payload = {"edit_id": "dec-1-rec", "content": "<b>Approve</b> pending <i>legal</i>"}
    r = client.post("/api/inline-edit", json=payload, headers=_admin())
    assert r.status_code == 200

    from src import db as db_mod

    row = (
        db_mod.get_conn()
        .execute("SELECT content FROM inline_edits WHERE edit_id='dec-1-rec'")
        .fetchone()
    )
    assert row["content"] == "<b>Approve</b> pending <i>legal</i>"


def test_slots_edit_id_bypasses_sanitizer(client):
    """__slots__ carries JSON, not HTML - must not be run through the HTML sanitizer."""
    payload = {"edit_id": "__slots__", "content": '{"tile-5":1,"dec-3":0}'}
    r = client.post("/api/inline-edit", json=payload, headers=_admin())
    assert r.status_code == 200

    from src import db as db_mod

    row = (
        db_mod.get_conn()
        .execute("SELECT content FROM inline_edits WHERE edit_id='__slots__'")
        .fetchone()
    )
    assert row["content"] == '{"tile-5":1,"dec-3":0}'


# ---------------------------------------------------------------------------
# 3. client paste handler — present in the editor bootstrap script


def test_admin_draft_has_paste_handler(client):
    r = client.get("/", headers=_admin())
    html = r.text
    assert "addEventListener('paste'" in html
    assert "e.preventDefault()" in html
    assert "getData('text/plain')" in html
