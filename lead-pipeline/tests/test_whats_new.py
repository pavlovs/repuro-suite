"""What's new popup (Roman 17.12: "include the popup with the changelog again"): it reads the newest entry of
suite/CHANGELOG.md that has an ALLEX section, shows only the ALLEX sections, and the image carries the file."""

from pathlib import Path

from src.pipeline.dashboard import _parse_latest_changelog

ROOT = Path(__file__).resolve().parents[2]


def test_the_popup_reads_the_newest_allex_entry_of_the_suite_changelog() -> None:
    notes = _parse_latest_changelog()
    text = (ROOT / "suite" / "CHANGELOG.md").read_text(encoding="utf-8")
    entries = text.split("\n## ")[1:]
    newest = next(e for e in entries if "\n### ALLEX" in e).split(" ", 1)[0]  # an entry without one shows nothing
    assert notes["version"] == newest and notes["sections"]
    assert all(not t.startswith("ALLEX") for t in notes["sections"])  # the title without "ALLEX —"
    assert "(" not in notes["date"]


def test_the_image_carries_the_changelog() -> None:
    assert "COPY suite/CHANGELOG.md /app/suite/CHANGELOG.md" in (ROOT / "suite" / "Dockerfile").read_text(encoding="utf-8")
