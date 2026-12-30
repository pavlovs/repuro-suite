"""Phase 2-only logins (Roman 10.12.2026): Chris sees the Taxonomy view and nothing of Phase 1.

Scope comes from the suite login (X-Remote-User, set by Caddy); ALLEX_PHASE1_USERS (default
roman,team) keeps the full dashboard, any other login is Phase 2 only, local runs stay full.
"""

from __future__ import annotations

import http.server
import io
import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from src.pipeline import db as pipeline_db
from src.pipeline import dashboard as dash
from src.pipeline.dashboard import _DashboardHandler

TEMPLATE = Path(dash.__file__).parent / "templates" / "dashboard_v2.html"


def _insert(db: Path, domain: str, **cols: object) -> None:
    base = {
        "id": domain[:12],
        "domain": domain,
        "full_name": domain.upper(),
        "profile_id": "mti_germany",
        "source": "WLW",
        "ingested_at": "2026-12-09T00:00:00",
    }
    base.update(cols)
    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            f"INSERT INTO company_records ({', '.join(base)}) VALUES ({', '.join('?' * len(base))})",
            list(base.values()),
        )


@pytest.fixture()
def db(tmp_path: Path) -> Path:
    p = tmp_path / "pipeline.db"
    pipeline_db.ensure_schema(p)
    _insert(p, "www.phase2.de", review_set="vMaster", klass_segment="DEV", klass_role="SER",
            gf_email="secret@phase2.de", compliment_draft="KOMPLIMENT-P2-MARKER", briefaktion="BA3")
    _insert(p, "phase1only.de", review_set=None, gf_email="gf@phase1only.de", briefaktion="BA5",
            compliment_draft="Phase-1-Brief")
    with pipeline_db.get_connection(p) as conn:
        conn.execute(
            "INSERT INTO activity_log (domain, actor, field, old_value, new_value, changed_at)"
            " VALUES ('phase1only.de', 'roman', 'outreach_status', '', 'sent', '2026-12-10T10:00:00')"
        )
    return p


@pytest.fixture()
def server(db: Path):
    class H(_DashboardHandler):
        _db_path = db

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _req(base: str, path: str, user: str | None = None, method: str = "GET", body: dict | None = None):
    hdr = {"Content-Type": "application/json"}
    if user:
        hdr["X-Remote-User"] = user
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers=hdr)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_scope_for(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ALLEX_PHASE1_USERS", raising=False)
    assert dash.scope_for(None) == "full" and dash.scope_for("") == "full"  # local, no Caddy
    assert dash.scope_for("roman") == "full" and dash.scope_for("team") == "full"
    assert dash.scope_for("chris") == "phase2" and dash.scope_for("someone-new") == "phase2"
    monkeypatch.setenv("ALLEX_PHASE1_USERS", "roman, chris")
    assert dash.scope_for("chris") == "full" and dash.scope_for("team") == "phase2"


def test_phase2_payload_filters_records_fields_and_aggregates(db: Path) -> None:
    full = dash._load_data(db)
    p2 = dash._phase2_payload(full, {})
    assert [r["domain"] for r in p2["records"]] == ["www.phase2.de"]
    assert set(p2["records"][0]) <= dash.PHASE2_FIELDS
    assert p2["records"][0]["gf_email"] == "secret@phase2.de"  # GF contact data: allowed (Roman 10.12.)
    assert "compliment_draft" not in p2["records"][0] and "briefaktion_counts" in p2
    assert p2["briefaktion_counts"] == [] and p2["funnel"] == {} and p2["dropoff"] == {"stages": [], "total": 0}
    assert p2["last_edited_domain"] == ""  # the last edit was a Phase 1 firm


def test_data_and_page_for_chris(server: str) -> None:
    st, body = _req(server, "/api/data", user="chris")
    data = json.loads(body)
    assert st == 200 and [r["domain"] for r in data["records"]] == ["www.phase2.de"]
    assert "phase1only" not in body.decode() and "KOMPLIMENT-P2-MARKER" not in body.decode()
    st, body = _req(server, "/api/data", user="roman")
    assert {r["domain"] for r in json.loads(body)["records"]} == {"www.phase2.de", "phase1only.de"}
    st, page = _req(server, "/", user="chris")
    page = page.decode()
    assert st == 200 and "const ALLEX_SCOPE = 'phase2'" in page
    assert "const LETTER_TEMPLATE = ``;" in page  # Serienbrief template not shipped
    assert "phase1only" not in page and "Phase-1-Brief" not in page and "KOMPLIMENT-P2-MARKER" not in page
    st, body = _req(server, "/api/me", user="chris")
    assert json.loads(body) == {"user": "chris", "scope": "phase2"}


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/api/activity?limit=100", None),
        ("GET", "/api/activity?domain=phase1only.de&limit=1", None),
        ("GET", "/api/activity?domain=www.phase2.de&limit=100", None),  # history holds notes, drafts
        ("GET", "/api/export-leadliste?batch=BA5", None),
        ("GET", "/api/export-briefmarken?batch=BA5", None),
        ("GET", "/api/site-mode?domain=phase1only.de", None),
        ("PATCH", "/api/batch", {"domains": ["www.phase2.de"], "updates": {"prio": "Prio 1"}}),
        ("PATCH", "/api/company/phase1only.de", {"klass_role": "OEM"}),
        ("PATCH", "/api/company/www.phase2.de", {"anrede": "Frau"}),  # letter fields stay Phase 1 (gf_* are funnel facts since 11.12)
        # the funnel (11.12) lets a Phase 2 login write outreach_status; letter fields stay Phase 1
        ("PATCH", "/api/company/www.phase2.de", {"klass_role": "OEM", "compliment_draft": "x"}),
        ("POST", "/api/contact-log", {"domain": "phase1only.de", "channel": "Call", "result": "Reached"}),
        ("POST", "/api/batch-send", {"batch": "BA5"}),
        ("POST", "/api/ingest-domain", {"domain": "evil.de"}),
        ("POST", "/api/compliment/www.phase2.de", {}),
        ("POST", "/api/export-pdf", {"batch": "BA5"}),
    ],
)
def test_phase1_surfaces_refused_for_chris(server: str, method: str, path: str, body) -> None:
    st, _ = _req(server, path, user="chris", method=method, body=body)
    assert st == 403, (method, path)


def test_phase2_work_allowed_for_chris(server: str, db: Path) -> None:
    st, body = _req(server, "/api/company/www.phase2.de", user="chris", method="PATCH",
                    body={"klass_role": "OEM", "review_decision": "long list"})
    assert st == 200, body
    rec = json.loads(body)["record"]
    assert rec["klass_role"] == "OEM" and rec["taxo2_set_by"] == "chris"
    st, body = _req(server, "/api/activity?domain=www.phase2.de&limit=1", user="roman")
    assert st == 200 and json.loads(body)[0]["actor"] == "chris"
    st, _ = _req(server, "/api/export-vmaster?set=vMaster&all=1", user="chris")
    assert st == 200


def test_full_logins_unchanged(server: str) -> None:
    assert _req(server, "/api/activity?limit=100", user="roman")[0] == 200
    assert _req(server, "/api/activity?limit=100", user="team")[0] == 200
    assert _req(server, "/api/activity?limit=100")[0] == 200  # local run
    st, _ = _req(server, "/api/company/phase1only.de", user="roman", method="PATCH", body={"klass_role": "OEM"})
    assert st == 200


def test_phase2_fields_cover_taxonomy_view(db: Path) -> None:
    """Every company_records column the Taxonomy view's code can reach is in PHASE2_FIELDS."""
    s = io.open(TEMPLATE, encoding="utf-8").read()
    defs = {m.group(1): m.start() for m in re.finditer(r"\n(?:async\s+)?function (\w+)\s*\(", s)}
    order = sorted(defs.values())

    def body(name: str) -> str:
        st = defs[name]
        return s[st: next((x for x in order if x > st), len(s))]

    seen: set[str] = set()
    todo = [n for n in defs if re.match(r"(renderP2|p2|t2|P2|_p2|_t2|renderFunnelAnalysis|fa[A-Z])", n)]
    while todo:
        n = todo.pop()
        if n in seen:
            continue
        seen.add(n)
        todo += [c for c in set(re.findall(r"\b(\w+)\s*\(", body(n))) if c in defs and c not in seen]
    text = "".join(body(n) for n in seen)
    props = set(re.findall(r"\.([a-z_][a-z0-9_]*)", text)) | set(re.findall(r"['\"]([a-z_][a-z0-9_]*)['\"]", text))
    with pipeline_db.get_connection(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(company_records)")}
    missing = (cols & props) - dash.PHASE2_FIELDS
    assert not missing, f"Taxonomy view reads {sorted(missing)}: add to PHASE2_FIELDS or confirm Phase 1"


def test_index_html_and_empty_env(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    st, page = _req(server, "/index.html", user="chris")
    assert st == 200 and "const ALLEX_SCOPE = 'phase2'" in page.decode() and "phase1only" not in page.decode()
    monkeypatch.setenv("ALLEX_PHASE1_USERS", "")
    assert dash.scope_for("roman") == "phase2"  # empty list = nobody full behind Caddy (fail closed)
    assert dash.scope_for(None) == "full"


def test_record_values_cannot_break_out_of_the_page(db: Path) -> None:
    """A review comment set by a Phase 2 login is embedded in Roman's page: it must stay data."""
    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            "UPDATE company_records SET review_comment = ? WHERE domain = 'www.phase2.de'",
            ("</script><script>alert(1)</script> __API_BASE__ __LETTER_TEMPLATE__",),
        )
    html = dash._build_html(dash._load_data(db), serve_mode=True)
    assert "</script><script>alert(1)" not in html
    assert "\\u003c/script>\\u003cscript>alert(1)" in html
    assert "__API_BASE__ __LETTER_TEMPLATE__" in html  # placeholders inside data stay literal


def test_patch_exact_domain_and_bad_body(server: str, db: Path) -> None:
    _insert(db, "dup.de", review_set=None)  # Phase 1 twin of a review-set www. firm
    _insert(db, "www.dup.de", review_set="vMaster")
    st, _ = _req(server, "/api/company/dup.de", user="chris", method="PATCH", body={"klass_role": "OEM"})
    assert st == 403
    st, _ = _req(server, "/api/company/www.dup.de", user="chris", method="PATCH", body={"klass_role": "OEM"})
    assert st == 200
    req = urllib.request.Request(server + "/api/company/www.dup.de", data=b'["klass_role"]', method="PATCH",
                                 headers={"Content-Type": "application/json", "X-Remote-User": "chris"})
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req)
    assert exc.value.code == 400
