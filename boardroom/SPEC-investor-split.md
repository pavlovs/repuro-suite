# Spec: Investor View, section split and Phase II edit map

**Status**: split IMPLEMENTED 2026-07-02 (per-deal files). Phase II page structure since 2026-12-03 (commit 1e00254).
**Files**: `boardroom/templates/`, assembled per request by `_assemble_page()` in `src/api.py`. The pre-split monolith `static/index.html.pre-split.bak` is rollback only.
**Weekly procedure**: `/update-investor` (`C:\Users\X1\.claude\commands\update-investor.md`). Quality bar: `boardroom/ai/golden-updates.md` (Roman's accepted tiles by type, plus rejected examples).

---

## Page structure (Phase II)

| Band | Section | Template | Inline-editable |
|---|---|---|---|
| top | topbar "Weekly call, dd/mm/yyyy" | `shell-top.html` | no |
| 01 | This week: four tiles (Thesis, Targets, Traction, Team) + decisions | `sections/act1-thisweek.html` | yes: `tile-1..8-title/body`, `dec-1..6-title/comment/rec`, `__slots__` |
| 02 | Market thesis: new since the last call + one card per avenue | `sections/act-thesis.html` | no |
| 03 | Live deals: overview + one tab per live deal, four views | `sections/act2-shell.html` + `deals/<name>.html` | no |
| 04 | Pipeline: avenue funnel + deal table | `sections/act3-pipeline.html` | no |
| 05 | Team & admin | `sections/act-team.html` | no |
| 06 | Phase II timeline | `sections/act4-timeline.html` | no |
| bottom | footer + JS | `shell-bottom.html` | no |

Assembly order in `_assemble_page()`: shell-top, act1, act-thesis, act2 (assembled), act3, act-team, act4, shell-bottom.

Since the 10/12/2026 week (Roman): `act-thesis.html` holds the Pipeline (band 02, id `act3`, target matrix + deal table), `act3-pipeline.html` and `act-team.html` are stubs, Timeline is band 04; nav in `shell-top.html` and `acts` order in `shell-bottom.html` follow. Market thesis and Team & admin are parked in `ai/parked/` (README there says how to restore).

## Weekly edit map

| Weekly task | File | Rule |
|---|---|---|
| Call date | `shell-top.html` topbar + act1 `band-date` | the next call date, from the calendar; both the same |
| Tiles | `sections/act1-thisweek.html` | one per T with news; title = latest step + next step; at most 3 bullets, summary then "(more details in section 0X)" |
| Decisions | `sections/act1-thisweek.html` | real asks to Strada only |
| New comparables, findings, avenue cards | `sections/act-thesis.html` | "New since <last call>" first; avenue card = what it is, comparables, open question; no target counts |
| Deal status, terms, numbers | `deals/<name>.html` (all four views) + `deals/_overview.html` | from the sent document; one number in every view of the deal |
| Avenue funnel | `sections/act3-pipeline.html` (`av-tab`) | from `tools/avenue_funnel.py <pipeline.db>`, base stated in the note |
| Deal table rows | `sections/act3-pipeline.html` (`portfolio-table`) | stage and comment per deal, grouped by stage |
| Workload per workstream | `sections/act-team.html` | short; unconfirmed team items stay out |
| Milestones | `sections/act4-timeline.html` | far milestones live here; dd/mm dates from documents or the calendar |

Format on every surface: English convention, at most one decimal, no ranges, dates dd/mm (dd/mm/yyyy outside the current year), no long dashes. Content gates (no other investors, no pre-LOI real names) per `boardroom/CLAUDE.md`.

## Deal list

Deal files hold one fragment per view behind `<!-- ONEPAGER -->`, `<!-- SCORECARD -->`, `<!-- SU -->`, `<!-- VALUATION -->` markers (no DD view since v15). `act2-shell.html` carries `{{ONEPAGER}}`-style placeholders (CRLF after each; `_assemble_page()` replaces `"{{X}}\r\n"`), so the vgroup wrappers stay verbatim in the template.

Which deals render is hard-coded: `_PAGE_DEALS = ("_overview", "care", "mouse")` in `src/api.py`. Dead deals (fox, mantis, cat) keep their files but are not on the page; they appear only as rows in the 04 deal table.

**Adding a live deal today**
1. `deals/<name>.html` from the current live deal file, with the four markers.
2. A `deal-tab` button (`data-deal="<name>"`) in `act2-shell.html`, columns in `deals/_overview.html`, a row in the 04 deal table.
3. Add the name to `_PAGE_DEALS`. Code change: needs a suite deploy, a template hot-patch does not carry it. `tools/assemble_local.py` reads `_PAGE_DEALS` from `api.py`, so local preview follows.

**Proposed (not built, not deployed): deal manifest**
- `templates/deals/_page.json`: `{"deals": ["_overview", "care", "mouse"]}`, order = tab order.
- `api.py`: `_page_deals()` reads the manifest per request (templates are already read per request), falls back to the current tuple when the file is missing or invalid.
- `assemble_local.py` reads the same manifest.
- Effect: adding or dropping a live deal becomes a template hot-patch (tar onto `/app/boardroom/templates`), no image deploy.
- Test: assembled page with the manifest equals the current output byte for byte; a manifest naming a missing file fails loudly in the local assembly, not on prod.
- Ships with the next suite deploy, on Roman's call.

## Tools (`boardroom/tools/`)

| Tool | Use |
|---|---|
| `update_checks.py <notes.md> <out dir>` | all mechanical checks in one command: assembly, page text, number ledger, retired claims, CI R1; exit 0 only when all pass |
| `assemble_local.py <out.html>` | local assembly identical to `_assemble_page()`; reports duplicate ids |
| `view_text.py <out.txt> [<sections dir>]` | reader-visible text of 01, 02, 04 funnel, 05, 06 (no deal table, no hidden slots, no structural numbering) |
| `number_ledger_check.py <page.txt> <notes.md>` | hard gate: every number and date on the page has a sourced line in the notes' `## Number ledger`; flags more than one decimal, ranges, dd Mon dates, long dashes |
| `check_retired_claims.py <assembled.html>` | hard gate against `ai/retired-claims.json` (closed deal claims, IC phrases) |
| `avenue_funnel.py <pipeline.db>` | ALLEX avenue funnel (A/B fit, independent with 20+ staff, contacted, replied, meeting) |
| `box_clear_verify.py backup / clear / verify <markers>` | runs on the Fly machine: section 01 inline edits backup and clear, draft marker check |

Inline edits are frozen into each publication and KEPT in the draft (`publish_investor_view`), so last week's section 01 edits override new templates until `box_clear_verify.py clear` runs.

---

## History: the 2026-07-02 split

**Problem.** Weekly updates meant scrolling a 1,605-line monolith; ACT 2 (live deals) alone was 840 lines, grouped by view rather than by deal.

**Approach.** Python string assembly with per-deal files instead of Jinja2 (the only Jinja2 feature needed would have been `include`). Deal files map 1:1 to Dealroom deal records; a future `assemble.py` could generate them from Dealroom data.

**Independent review (Sonnet).** Accepted: no Jinja2, a migration diff check, a rollback plan (.bak). Rejected: "comment markers solve it", "AI editing is worse with split files". Acknowledged: data-driven assembly as the long-term direction.

**Migration checklist**
1. [x] Git tag `investor-pre-split-2026-07-02`
2. [x] `templates/` with `sections/` + `deals/`
3. [x] shell-top and shell-bottom extracted
4. [x] ACT 1, 3, 4 into section files
5. [x] ACT 2 shell (toggle + view switch)
6. [x] Per-deal files with markers, four views (DD view removed in v15)
7. [x] `_overview.html`
8. [x] Assembly in `api.py` with placeholder substitution in `act2-shell.html`
9. [x] Diff check: assembled output byte-identical to the old index.html (158,889 bytes incl. BOM + CRLF)
10. [x] `static/index.html` renamed to `index.html.pre-split.bak`
11. [x] `GET /` 200, byte-identical; all deal and view anchors present once
12. [x] First weekly update through templates

**Implementation notes.** Templates are UTF-8 (BOM in shell-top.html only) with CRLF endings; `_tpl()` reads with `newline=""`. The suite Dockerfile copies `boardroom/` to `/app/boardroom/`, so templates ship with every image; between deploys they are hot-patched by tar.
