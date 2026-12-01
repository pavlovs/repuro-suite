"""HTTP smoke tests against a server on the fixture db."""

import gzip
import json
import threading
import urllib.error
import urllib.request

import pytest

from src import server


@pytest.fixture(scope="module")
def base_url(fixture_db):
    path, _, _ = fixture_db
    srv = server.make_server(0, str(path))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def get(url, gz=False):
    req = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"} if gz else {})
    with urllib.request.urlopen(req, timeout=10) as r:
        body = r.read()
        return (
            r.status,
            r.headers,
            (
                gzip.decompress(body)
                if r.headers.get("Content-Encoding") == "gzip"
                else body
            ),
        )


def test_health(base_url):
    s, _, b = get(base_url + "/api/health")
    assert s == 200 and json.loads(b)["ok"] is True


def test_data(base_url):
    s, h, b = get(base_url + "/api/data", gz=True)
    assert s == 200 and h.get("Content-Encoding") == "gzip"
    p = json.loads(b)
    assert {
        "facts",
        "years",
        "classes",
        "cycles",
        "targets",
        "buyers",
        "totals_default_cycles",
    } <= set(p)
    assert len(p["buyers"]) == 3
    rows = [r for b_ in p["buyers"] for r in b_["N"]]
    assert all(len(r) == 18 for r in rows)
    assert all(r[12] == {} for r in rows), "no target fit on the wire (spec v2)"
    assert all(r[7] > 0 and r[8] >= r[7] for r in rows), "every notice carries a size"
    assert p["targets"] == [], "no target list on the wire (spec v2)"
    assert p["blocks"] and p["presets"] and all(-1 <= r[17] < len(p["blocks"]) for r in rows)


def test_page_and_assets(base_url):
    for path, ctype in (
        ("/", "text/html"),
        ("/model.js", "text/javascript"),
        ("/repuro-ci.css", "text/css"),
        ("/logo.png", "image/png"),
    ):
        s, h, _ = get(base_url + path)
        assert s == 200 and h["Content-Type"].startswith(ctype), path


def test_unknown_path_404(base_url):
    with pytest.raises(urllib.error.HTTPError) as e:
        get(base_url + "/../src/db.py")
    assert e.value.code == 404
