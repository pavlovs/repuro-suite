"""M39 (rework 23.11.2026): MTI profile (klass_mti A/B/C/D/E, mti_sector, klass_mti_reason,
mti_keyword_hit), keyword hint (not a gate unless --keyword-gate), selection incl. Phase I
contacted, dashboard validation, BA12 tag script. Temp DBs and a mocked Claude CLI only.
Never touches data/pipeline.db.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from src.config.profile import load_profile, resolve_profile_path
from src.pipeline import classify as classify_mod
from src.pipeline import db as pipeline_db
from src.pipeline.dashboard import _WRITEBACK_FIELDS, _check_oem_value

ROOT = Path(__file__).resolve().parents[1]
MTI_PROFILE = load_profile(ROOT / "profiles" / "mti_germany.json")
OEM_PROFILE = load_profile(ROOT / "profiles" / "oem_germany.json")

MTI_TEXT = (
    "Wir bieten herstellerunabhängige Wartung und sicherheitstechnische Kontrollen. "
    * 5
)
NO_HIT_TEXT = (
    "Wir verkaufen Bürobedarf, Papier und Stifte an Firmenkunden in ganz Deutschland. "
    * 5
)
RULE = (
    "Customer test first: the core customer must be hospitals, MVZ, practices or care homes; a company whose "
    "customers are mainly other manufacturers (contract work) or patients and private buyers is D. "
    "POC exception: a maker or integrator of its own POC hardware (carts, carrier systems, mounting arms, "
    "medical PCs, displays) stays A or B even when it also or mainly supplies device makers (OEM/ODM) or "
    "sells through dealers; that is not contract manufacturing. "
    "Judge the core business, never a single mention. A company that also serves dentists, pharmacies or "
    "homecare, or that sells some consumables next to devices, systems or service, is A, B, C or E, not D. "
    "The phrase 'eigene Fertigung' alone is not evidence of a plant; assign B only when the text names "
    "production equipment or a plant, or shows that the company develops and produces its own devices in house. "
    "When in doubt choose A or C. Germany, Austria, Poland and Czech "
    "Republic are in scope."
)
RET_A = {
    "klass_mti": "A",
    "mti_sector": "SERV",
    "klass_mti_reason": "Technischer_Service: x",
    "klass": "A",
    "reason": "Technischer_Service: x",
    "reason_code": "Technischer_Service",
    "sector": "SERV",
}


@pytest.fixture
def tmp_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "test.db"
    pipeline_db.ensure_schema(db_path)
    return db_path


def _insert(db_path: Path, domain: str, **fields: object) -> None:
    row = {
        "id": fields.pop("id", domain),
        "domain": domain,
        "full_name": fields.pop("full_name", f"{domain} GmbH"),
        "profile_id": "medtech_germany",
        "source": fields.pop("source", "WLW"),
        "ingested_at": "2026-11-23T00:00:00+00:00",
    }
    row.update(fields)
    cols = ", ".join(row)
    qs = ", ".join("?" for _ in row)
    with pipeline_db.get_connection(db_path) as conn:
        conn.execute(
            f"INSERT INTO company_records ({cols}) VALUES ({qs})", list(row.values())
        )


def _get(db_path: Path, domain: str) -> dict:
    with pipeline_db.get_connection(db_path) as conn:
        return dict(
            conn.execute(
                "SELECT * FROM company_records WHERE domain = ?", (domain,)
            ).fetchone()
        )


def _snapshot(db_path: Path) -> dict[str, dict]:
    with pipeline_db.get_connection(db_path) as conn:
        return {
            r["domain"]: dict(r) for r in conn.execute("SELECT * FROM company_records")
        }


# ---------------------------------------------------------------------------
# Schema, profile
# ---------------------------------------------------------------------------


def test_schema_has_mti_columns(tmp_db: Path) -> None:
    with pipeline_db.get_connection(tmp_db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(company_records)")}
    assert {"klass_mti", "mti_sector", "klass_mti_reason", "mti_keyword_hit"} <= cols


def test_profile_alias_and_shape() -> None:
    assert resolve_profile_path("mti").name == "mti_germany.json"
    cls = MTI_PROFILE.classification
    assert (
        MTI_PROFILE.id == "mti_germany"
        and cls.mode == "mti"
        and cls.max_text_chars == 4000
    )
    assert (
        set(cls.class_definitions)
        == set(pipeline_db.MTI_CLASSES)
        == {"A", "B", "C", "D", "E"}
    )
    assert tuple(cls.sectors) == pipeline_db.MTI_SECTORS
    assert set(cls.prefilter) == {"DEV", "POC", "INFRA", "SERV", "LAB"}
    assert cls.rule == RULE
    assert "Reiner_Handel" in cls.reason_codes and "Modell_unklar" in cls.reason_codes
    assert cls.output["keyword_column"] == "mti_keyword_hit"
    # B is a target, E is review, D is core-business only
    assert cls.class_definitions["B"].startswith("MTI fit, heavy (target)")
    assert "Kept for review, not out" in cls.class_definitions["E"]
    assert "CORE business" in cls.class_definitions["D"]


def test_prefilter_is_the_v2_set() -> None:
    pf = MTI_PROFILE.classification.prefilter
    assert {k: len(v) for k, v in pf.items()} == {
        "DEV": 30,
        "POC": 38,
        "INFRA": 28,
        "SERV": 17,
        "LAB": 9,
    }
    assert (
        "untersuchungsleuchte" in pf["INFRA"]
        and "untersuchungsleuchte" not in pf["DEV"]
    )


def test_no_eigene_fertigung_cue_and_no_mention_level_out_terms() -> None:
    cls = MTI_PROFILE.classification
    heavy = (
        cls.class_definitions["B"]
        + " "
        + " ".join(e.reasoning for e in cls.examples if e.klass == "B")
    ).lower()
    assert "eigene fertigung" not in heavy
    assert "Eigene_Fertigung" not in cls.reason_codes
    out = cls.class_definitions["D"].lower()
    for term in ("zahnarzt", "apotheke", "infusion"):
        assert term not in out
    assert "dental-only" in out  # dental only as a core business
    assert "Apotheke" not in cls.reason_codes and "Dental" not in cls.reason_codes


def test_examples_carry_valid_class_sector_reason() -> None:
    cls = MTI_PROFILE.classification
    by = [e.klass for e in cls.examples]
    assert by.count("A") >= 2 and by.count("B") >= 2 and {"C", "D", "E"} <= set(by)
    for e in cls.examples:
        assert e.reason_code in cls.reason_codes and e.scraped_text_excerpt
        codes = [s for s in e.sector.split(",") if s]
        assert all(s in pipeline_db.MTI_SECTORS for s in codes)
        if e.klass == "D":
            assert codes == []
        if e.klass in ("A", "B", "C"):
            assert codes
    # B few-shots name equipment or a plant (SCHMITZ / Bissinger replaced)
    b_dom = {e.domain for e in cls.examples if e.klass == "B"}
    assert b_dom == {
        "dr-mach.de",
        "provita.de",
        "acl.de",
        "geister.com",
        "werth-systems.com",
        "itd-cart.com",
    }


# ---------------------------------------------------------------------------
# Prompt, keyword hint, parser
# ---------------------------------------------------------------------------


def test_mti_prompt_has_classes_sectors_rule_and_hint() -> None:
    cls = MTI_PROFILE.classification
    prompt = classify_mod._build_profile_prompt(
        MTI_PROFILE, "X GmbH", "x.de", "Berlin", MTI_TEXT
    )
    for k, v in cls.class_definitions.items():
        assert f"{k} = {v}" in prompt
    for k, v in cls.sectors.items():
        assert f"{k} = {v}" in prompt
    assert f"Rule: {RULE}" in prompt
    assert '"klass_mti": "A|B|C|D|E"' in prompt and '"mti_sector"' in prompt
    assert (
        "Keyword hints (sectors whose terms appear in the text; a hint, never a verdict): SERV"
        in prompt
    )
    p2 = classify_mod._build_profile_prompt(MTI_PROFILE, "X", "x.de", None, NO_HIT_TEXT)
    assert "a hint, never a verdict): none" in p2
    p3 = classify_mod._build_profile_prompt(
        MTI_PROFILE, "X", "x.de", None, NO_HIT_TEXT, ["LAB"]
    )
    assert "a hint, never a verdict): LAB" in p3


def test_mti_prompt_text_cap_and_leave_one_out() -> None:
    prompt = classify_mod._build_profile_prompt(
        MTI_PROFILE, "X", "x.de", None, "a" * 6000
    )
    assert "a" * 4000 in prompt and "a" * 4001 not in prompt
    prompt = classify_mod._build_profile_prompt(
        MTI_PROFILE, "Innoserv", "www.innoserv.net", None, MTI_TEXT
    )
    assert "(innoserv.net)\nWebsite:" not in prompt


def test_mti_example_mix_per_prompt() -> None:
    cls = MTI_PROFILE.classification
    chosen = classify_mod._select_oem_examples(
        cls.examples, "unrelated.de", cls.examples_per_class
    )
    by = [e.klass for e in chosen]
    assert [by.count(k) for k in ("A", "B", "C", "D", "E")] == [2, 2, 1, 1, 1]


def test_keyword_hits() -> None:
    compiled = classify_mod.compile_prefilter(MTI_PROFILE.classification.prefilter)
    assert classify_mod.prefilter_sectors(NO_HIT_TEXT, compiled) == []
    assert "SERV" in classify_mod.prefilter_sectors(MTI_TEXT, compiled)
    assert "POC" in classify_mod.prefilter_sectors(
        "Unsere Visitenwagen nach EN 60601", compiled
    )
    assert "LAB" in classify_mod.prefilter_sectors("Laborgeräte und HPLC", compiled)


def test_parser() -> None:
    spec = classify_mod.output_spec(MTI_PROFILE.classification)
    p = classify_mod._parse_profile_result
    assert p({}, spec)["klass_mti"] == "C"
    assert (
        p({"klass_mti": "M1"}, spec)["klass_mti"] == "C"
    )  # old letters are unknown now
    assert p({"klass_mti": "a", "mti_sector": "XYZ"}, spec)["mti_sector"] == ""
    r = p(
        {
            "klass_mti": "B",
            "mti_sector": "poc, SERV, foo, POC",
            "reason_code": "Werk_Reinraum",
            "reasoning": "  'im eigenen Werk'  ",
        },
        spec,
    )
    assert (r["klass_mti"], r["mti_sector"], r["klass_mti_reason"]) == (
        "B",
        "POC,SERV",
        "Werk_Reinraum: 'im eigenen Werk'",
    )
    assert p({"klass_mti": "D", "mti_sector": "DEV"}, spec)["mti_sector"] == ""
    assert (
        p({"klass_mti": "E", "reason_code": "Reiner_Handel"}, spec)["reason_code"]
        == "Reiner_Handel"
    )
    assert (
        p({"klass_mti": "A", "reason_code": "Eigene_Fertigung"}, spec)["reason_code"]
        == "Modell_unklar"
    )


# ---------------------------------------------------------------------------
# Selection, writer, hint-not-gate
# ---------------------------------------------------------------------------


def test_selection_includes_phase1_excludes_declined_and_live_deal(
    tmp_db: Path,
) -> None:
    _insert(tmp_db, "ok.de", scraped_text=MTI_TEXT)
    _insert(tmp_db, "ok-ba11.de", briefaktion="BA11", scraped_text=MTI_TEXT)
    _insert(
        tmp_db, "ok-approached.de", pipeline_stage="approached", scraped_text=MTI_TEXT
    )
    _insert(tmp_db, "ok-already.de", already_approached=1, scraped_text=MTI_TEXT)
    _insert(
        tmp_db,
        "ok-ba1.de",
        briefaktion="BA1",
        outreach_status="followup1",
        scraped_text=MTI_TEXT,
    )
    _insert(
        tmp_db,
        "x-declined.de",
        briefaktion="BA5",
        outreach_status="declined",
        scraped_text=MTI_TEXT,
    )
    _insert(tmp_db, "baaske-medical.de", scraped_text=MTI_TEXT)
    _insert(tmp_db, "x-short.de", scraped_text="kurz")
    _insert(tmp_db, "x-done.de", klass_mti="A", scraped_text=MTI_TEXT)
    got = {r["domain"] for r in pipeline_db.get_records_for_mti_classify(tmp_db)}
    assert got == {
        "ok.de",
        "ok-ba11.de",
        "ok-approached.de",
        "ok-already.de",
        "ok-ba1.de",
    }
    b = pipeline_db.mti_selection_breakdown(tmp_db)
    assert b["selected"] == 5 and b["excluded: outreach_status declined"] == 1
    assert b["excluded: live deal (Baaske Medical)"] == 1
    assert (
        b["  of which never contacted"] == 2 and b["  of which Phase I contacted"] == 3
    )
    assert b["  of which BA11"] == 1


def test_writer_touches_only_mti_columns_and_only_where_null(tmp_db: Path) -> None:
    _insert(
        tmp_db,
        "a.de",
        klass="D",
        prio="Prio 2 (other)",
        classified_at="2026-01-01",
        klass_oem="D",
        klass_oem_reason="Kein_Hersteller: x",
        briefaktion="BA3",
        pipeline_stage="approached",
        outreach_status="followup2",
        scraped_text=MTI_TEXT,
        services_score=4,
        mehrwerte="m",
    )
    _insert(tmp_db, "edited.de", klass_mti="B", scraped_text=MTI_TEXT)
    _insert(tmp_db, "nohit.de", scraped_text=NO_HIT_TEXT)
    before = _snapshot(tmp_db)
    with patch.object(classify_mod, "classify_mti_one", return_value=RET_A) as one:
        n = classify_mod.classify_cmd(
            MTI_PROFILE, db_path=tmp_db, rescan=True, model="haiku", workers=2
        )
    assert (
        n == 2 and one.call_count == 2
    )  # hint, not a gate: nohit.de is classified too
    hints = sorted(c.kwargs["keyword_hits"] for c in one.call_args_list)
    assert hints == [[], ["SERV"]]
    after = _snapshot(tmp_db)
    mti_cols = {"klass_mti", "mti_sector", "klass_mti_reason", "mti_keyword_hit"}
    for dom in before:
        changed = {k for k in before[dom] if before[dom][k] != after[dom][k]}
        assert changed == (set() if dom == "edited.de" else mti_cols)
    assert (
        after["a.de"]["mti_keyword_hit"] == "SERV"
        and after["nohit.de"]["mti_keyword_hit"] == "none"
    )
    with pipeline_db.get_connection(tmp_db) as conn:
        assert (
            pipeline_db.update_profile_classify_result(
                conn,
                "edited.de",
                {"klass_mti": "A", "klass_mti_reason": "x"},
                "klass_mti",
            )
            == 0
        )
        for bad_values, col in (
            ({"klass_mti": "A", "klass": "A"}, "klass_mti"),
            ({"klass_mti": "M1"}, "klass_mti"),
            ({"klass": "A"}, "klass"),
            ({"klass_mti": "A", "klass_oem_reason": "x"}, "klass_mti"),
            ({"klass_oem": "D1", "mti_keyword_hit": "POC"}, "klass_oem"),
        ):
            with pytest.raises(ValueError):
                pipeline_db.update_profile_classify_result(
                    conn, "a.de", bad_values, col
                )


def test_keyword_gate_opt_in_drops_no_hit(tmp_db: Path) -> None:
    _insert(tmp_db, "hit.de", scraped_text=MTI_TEXT)
    _insert(tmp_db, "nohit.de", scraped_text=NO_HIT_TEXT)
    with patch.object(classify_mod, "classify_mti_one", return_value=RET_A) as one:
        n = classify_mod.classify_cmd(
            MTI_PROFILE, db_path=tmp_db, rescan=True, keyword_gate=True
        )
    assert n == 1 and one.call_count == 1
    assert _get(tmp_db, "nohit.de")["klass_mti"] is None


def test_mti_dry_run_no_cli_no_write(
    tmp_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _insert(tmp_db, "a.de", scraped_text=MTI_TEXT)
    _insert(tmp_db, "b.de", scraped_text=NO_HIT_TEXT)
    with patch.object(classify_mod, "_call_claude_cli") as cli:
        assert (
            classify_mod.classify_cmd(
                MTI_PROFILE, db_path=tmp_db, rescan=True, dry_run=True
            )
            == 0
        )
    cli.assert_not_called()
    assert _get(tmp_db, "a.de")["klass_mti"] is None
    out = capsys.readouterr().out
    assert (
        "selected" in out
        and "Phase I contacted" in out
        and "no keyword hit (still classified)" in out
    )


def test_mti_cli_end_to_end_mocked(tmp_db: Path) -> None:
    _insert(tmp_db, "a.de", scraped_text=MTI_TEXT)
    raw = {
        "klass_mti": "B",
        "mti_sector": "INFRA",
        "reason_code": "Werk_Reinraum",
        "reasoning": "Own plant.",
    }
    with patch.object(classify_mod, "_call_claude_cli", return_value=raw) as cli:
        classify_mod.classify_cmd(MTI_PROFILE, db_path=tmp_db, rescan=True)
    kwargs = cli.call_args.kwargs
    assert (
        kwargs["model"] is None
        and kwargs["extra_args"] == classify_mod._OEM_CLI_EXTRA_ARGS
    )
    assert kwargs["cwd"] == classify_mod._OEM_CLI_CWD and kwargs["lenient_json"] is True
    assert "a hint, never a verdict): SERV" in cli.call_args.args[0]
    row = _get(tmp_db, "a.de")
    assert (
        row["klass_mti"],
        row["mti_sector"],
        row["klass_mti_reason"],
        row["mti_keyword_hit"],
    ) == ("B", "INFRA", "Werk_Reinraum: Own plant.", "SERV")


# ---------------------------------------------------------------------------
# OEM and ambulatory unchanged; CLI guard; scrape selection
# ---------------------------------------------------------------------------


def test_oem_prompt_and_argv_unchanged() -> None:
    prompt = classify_mod._build_oem_prompt(
        OEM_PROFILE, "X GmbH", "x.de", "Berlin", "Text"
    )
    assert prompt.startswith(
        "Classify this German company by its production model (OEM-light vs OEM-heavy).\n\nTarget: "
    )
    assert prompt.endswith(
        'Return JSON only, no prose:\n{"klass_oem": "D1|D2|C|D", "reason_code": "one of the reason codes above", '
        '"reasoning": "one sentence citing the production evidence from the text"}'
    )
    assert (
        "Sectors" not in prompt
        and "Keyword hints" not in prompt
        and "klass_mti" not in prompt
    )
    assert classify_mod._cli_argv() == [
        classify_mod.settings.CLAUDE_CMD,
        "-p",
        "--output-format",
        "text",
    ]


def test_oem_scrape_selection_any_stage(tmp_db: Path) -> None:
    _insert(tmp_db, "ing.de", pipeline_stage="ingested")
    _insert(tmp_db, "cls.de", pipeline_stage="classified", scraped_text="kurz")
    _insert(tmp_db, "sent.de", pipeline_stage="classified", briefaktion="BA2")
    _insert(tmp_db, "long.de", pipeline_stage="classified", scraped_text=MTI_TEXT)
    default = {r["domain"] for r in pipeline_db.get_records_for_oem_scrape(tmp_db)}
    wide = {
        r["domain"]
        for r in pipeline_db.get_records_for_oem_scrape(tmp_db, any_stage=True)
    }
    assert default == {"ing.de"} and wide == {"ing.de", "cls.de"}


def _cli_module():  # noqa: ANN202
    spec = importlib.util.spec_from_file_location(
        "pipeline_cli_m39", ROOT / "pipeline.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def test_pipeline_guard_and_keyword_gate_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _cli_module()
    monkeypatch.chdir(ROOT)
    captured: dict = {}

    def fake(profile, **kw):  # noqa: ANN001, ANN003
        captured.update(kw)
        return 0

    monkeypatch.setattr(classify_mod, "classify_cmd", fake)
    for argv in (
        ["pipeline.py", "classify", "--profile", "mti", "--dry-run"],
        ["pipeline.py", "scrape", "--profile", "mti", "--dry-run"],
        ["pipeline.py", "enrich", "--profile", "mti", "--dry-run"],
    ):
        monkeypatch.setattr(sys, "argv", argv)
        with pytest.raises(SystemExit) as e:
            mod.main()
        assert e.value.code == 2
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "pipeline.py",
            "classify",
            "--profile",
            "mti",
            "--rescan",
            "--keyword-gate",
            "--dry-run",
        ],
    )
    mod.main()
    assert captured["keyword_gate"] is True and captured["rescan"] is True
    monkeypatch.setattr(
        sys,
        "argv",
        ["pipeline.py", "classify", "--profile", "mti", "--rescan", "--dry-run"],
    )
    mod.main()
    assert captured["keyword_gate"] is False


# ---------------------------------------------------------------------------
# Dashboard, fixture, BA12 tag script
# ---------------------------------------------------------------------------


def test_dashboard_mti_whitelist_and_validation() -> None:
    assert {"klass_mti", "mti_sector"} <= _WRITEBACK_FIELDS
    assert (
        "klass_mti_reason" not in _WRITEBACK_FIELDS
        and "mti_keyword_hit" not in _WRITEBACK_FIELDS
    )
    for good in ("A", "b", "C", "D", "E"):
        u = {"klass_mti": good}
        assert _check_oem_value(u) is None and u["klass_mti"] == good.upper()
    for empty in ("", None, " "):
        u = {"klass_mti": empty, "mti_sector": empty}
        assert (
            _check_oem_value(u) is None
            and u["klass_mti"] is None
            and u["mti_sector"] is None
        )
    for bad in ("M1", "H", "D1", "F", 1):
        assert _check_oem_value({"klass_mti": bad}) is not None
    u = {"mti_sector": "poc, serv,POC"}
    assert _check_oem_value(u) is None and u["mti_sector"] == "POC,SERV"
    assert _check_oem_value({"mti_sector": "POC,XYZ"}) is not None
    assert _check_oem_value({"klass_oem": "D2"}) is None


def test_mti_fields_in_payload_record_panel_and_lead_list(tmp_db: Path) -> None:
    from src.pipeline.dashboard import _load_data

    _insert(
        tmp_db,
        "a.de",
        klass_mti="A",
        mti_sector="POC",
        klass_mti_reason="Eigenmarke_Montage: x",
    )
    rec = next(r for r in _load_data(tmp_db)["records"] if r["domain"] == "a.de")
    assert (rec["klass_mti"], rec["mti_sector"], rec["klass_mti_reason"]) == (
        "A",
        "POC",
        "Eigenmarke_Montage: x",
    )
    html = (ROOT / "src" / "pipeline" / "templates" / "dashboard_v2.html").read_text(
        encoding="utf-8"
    )
    for needle in (
        "{ id: 'klass_mti',   label: 'MTI' }",
        "label: 'MTI-Sektor'",
        "label: 'MTI-Grund'",
        "lt-edit-klass_mti",
        "lt-edit-mti_sector",
        "['', 'A', 'B', 'C', 'E', 'D']",
        'id="sec-mti"',
        'id="field-klass-mti"',
        'id="field-mti-sector"',
        'id="field-mti-reason"',
        "wb('field-klass-mti', 'klass_mti')",
        "wb('field-mti-sector', 'mti_sector')",
        "edit: 'select-oem', hidden: true",
        ".filter(function(c) { return !c.hidden; })",
    ):
        assert needle in html, needle
    assert "'M1', 'M2', 'H'" not in html


def test_fixture_file_shape() -> None:
    data = json.loads(
        (ROOT / "tests" / "fixtures" / "mti_fixture.json").read_text(encoding="utf-8")
    )
    labels = [c["label"] for c in data["companies"]]
    assert set(labels) == {"A", "B", "E", "watch"}
    assert (labels.count("A"), labels.count("B"), labels.count("E")) == (5, 6, 4)


def test_tag_review_script_dry_run_and_apply(tmp_db: Path, tmp_path: Path) -> None:
    _insert(tmp_db, "new.de", id="r1")
    _insert(tmp_db, "ba11.de", id="r2", briefaktion="BA11")
    _insert(tmp_db, "sent.de", id="r3", briefaktion="BA4")
    _insert(tmp_db, "test.de", id="r4", briefaktion="testbatch")
    ids = tmp_path / "ids.txt"
    ids.write_text("r1\nr2\nr3\nr4\nr9\n", encoding="utf-8")
    script = ROOT / "scripts" / "m39_tag_review.py"
    dry = subprocess.run(
        [sys.executable, str(script), "--ids-file", str(ids), "--db", str(tmp_db)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=ROOT,
    )
    assert dry.returncode == 0 and "DRY RUN: would set 2 records" in dry.stdout
    assert _get(tmp_db, "new.de")["briefaktion"] is None
    app = subprocess.run(
        [
            sys.executable,
            str(script),
            "--ids-file",
            str(ids),
            "--db",
            str(tmp_db),
            "--apply",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=ROOT,
    )
    assert app.returncode == 0 and "APPLIED: 2" in app.stdout
    assert [
        _get(tmp_db, d)["briefaktion"]
        for d in ("new.de", "ba11.de", "sent.de", "test.de")
    ] == ["BA12", "BA12", "BA4", "testbatch"]
    assert "sent.de" in app.stdout and "missing" in app.stdout


# ---------------------------------------------------------------------------
# Review delta (23.11.2026): reason codes per letter, empty domains, CNC at suppliers
# ---------------------------------------------------------------------------


def test_reason_codes_grouped_per_letter_in_prompt_and_parser() -> None:
    cls = MTI_PROFILE.classification
    assert sorted(sum(cls.reason_groups.values(), [])) == sorted(cls.reason_codes)
    prompt = classify_mod._build_profile_prompt(
        MTI_PROFILE, "X", "x.de", None, MTI_TEXT
    )
    assert "Reason codes (pick exactly one): A: System_Integration | " in prompt
    assert "; E: Reiner_Handel" in prompt
    spec = classify_mod.output_spec(cls)
    p = classify_mod._parse_profile_result
    assert (
        p({"klass_mti": "A", "reason_code": "Verbrauch_Hygiene"}, spec)["reason_code"]
        == "Modell_unklar"
    )
    assert (
        p({"klass_mti": "D", "reason_code": "Reiner_Handel"}, spec)["reason_code"]
        == "Modell_unklar"
    )
    assert (
        p({"klass_mti": "E", "reason_code": "Reiner_Handel"}, spec)["reason_code"]
        == "Reiner_Handel"
    )
    # OEM keeps the flat list
    assert (
        "Reason codes (pick exactly one): Eigenmarke_Zukauf | Private_Label"
        in classify_mod._build_oem_prompt(OEM_PROFILE, "X", "x.de", None, "Text")
    )


def test_selection_skips_empty_domain(tmp_db: Path) -> None:
    _insert(tmp_db, "", id="nodomain", scraped_text=MTI_TEXT)
    _insert(tmp_db, "ok.de", scraped_text=MTI_TEXT)
    assert {r["domain"] for r in pipeline_db.get_records_for_mti_classify(tmp_db)} == {
        "ok.de"
    }


def test_b_definition_excludes_supplier_cnc() -> None:
    assert (
        "CNC machines at suppliers, are A, not B"
        in MTI_PROFILE.classification.class_definitions["B"]
    )
    assert "Auftragsfertigung" in MTI_PROFILE.classification.class_definitions["D"]


def test_any_stage_needs_oem_targets(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _cli_module()
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(
        sys,
        "argv",
        ["pipeline.py", "scrape", "--profile", "oem", "--any-stage", "--dry-run"],
    )
    with pytest.raises(SystemExit) as e:
        mod.main()
    assert e.value.code == 2
