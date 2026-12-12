## Compact: 2026-12-11 15:43
Dir: C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
1fd33e6 docs(allex): outreach stamps stay visible to Phase 2 logins (Roman 10.12.2026)
776b0a5 merge: live prod (d750135, v2.1.34 / Fly, Chris Phase 2 only) into dev
d750135 fix(allex): no second response after a 413 body
47b48ba fix(allex): review findings — no change log for Phase 2, escaped page data, exact-domain PATCH, body checks
a488d6c feat(allex): Phase 2-only logins — Chris sees the Taxonomy view only (v2.1.34, dashboard v2.1.50)
Uncommitted:
M ../.gitignore
 M ../boardroom/CLAUDE.md
 M ../boardroom/SPEC-investor-split.md
 M ../boardroom/src/api.py
 M ../boardroom/templates/deals/cat.html
 M ../boardroom/templates/deals/fox.html
 M ../boardroom/templates/deals/mantis.html
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/ARCHITECTURE.md
 M ai/ROADMAP.md
 M ai/session-compact-log.md
 M profiles/taxonomy_v2.json
 M scripts/merge_fly_db.py
 M src/pipeline/dashboard.py
 M src/pipeline/db.py
 M src/pipeline/enrich.py
 M src/pipeline/review.py
 M src/pipeline/site_frame.py
 M src/pipeline/taxonomy_v2.py
 M src/pipeline/templates/dashboard_v2.html
 M tests/test_m41_review.py
 M tests/test_m42_taxo_v2.py
 M tests/test_phase2_scope.py
 M ../suite/CHANGELOG.md
 M ../suite/Caddyfile
 M ../suite/Dockerfile
 M ../suite/MODULES.md
 M ../suite/VERSION
 M ../suite/static/index.html
 M ../suite/supervisord.conf
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/golden-updates.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline-edits-backup-2026-11-18.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03b.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-preclear.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-published.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/ai/update-2026-11-18_ANSWERKEY.md
?? ../boardroom/ai/update-2026-12-03_ANSWERKEY.md
?? ../boardroom/ai/update-investor-v2-lessons.md
?? ../boardroom/ai/update-notes-2026-11-18.md
?? ../boardroom/ai/update-notes-2026-11-25.md
?? ../boardroom/ai/update-notes-2026-12-03.md
?? ../boardroom/ai/update-notes-2026-12-10.md
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../boardroom/tools/assemble_local.py
?? ../boardroom/tools/avenue_funnel.py
?? ../boardroom/tools/box_clear_rows.py
?? ../boardroom/tools/box_clear_verify.py
?? ../boardroom/tools/number_ledger_check.py
?? ../boardroom/tools/update_checks.py
?? ../boardroom/tools/view_text.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? ../demand/SPEC-v3.md
?? ai/CALIBRATION-261211.md
?? profiles/register_job_exclude.json
?? scripts/ui_layout_check.py
?? src/pipeline/contact_job.py
?? src/pipeline/openregister_client.py
?? src/pipeline/register_job.py
?? tests/test_m43_actionable.py
?? tests/test_out_reasons_site_pages.py
?? tests/test_register_contact_jobs.py
?? tools/openregister_enrich_2026_12/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-12-11 14:37
Dir: C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
1fd33e6 docs(allex): outreach stamps stay visible to Phase 2 logins (Roman 10.12.2026)
776b0a5 merge: live prod (d750135, v2.1.34 / Fly, Chris Phase 2 only) into dev
d750135 fix(allex): no second response after a 413 body
47b48ba fix(allex): review findings — no change log for Phase 2, escaped page data, exact-domain PATCH, body checks
a488d6c feat(allex): Phase 2-only logins — Chris sees the Taxonomy view only (v2.1.34, dashboard v2.1.50)
Uncommitted:
M ../.gitignore
 M ../boardroom/CLAUDE.md
 M ../boardroom/SPEC-investor-split.md
 M ../boardroom/src/api.py
 M ../boardroom/templates/deals/cat.html
 M ../boardroom/templates/deals/fox.html
 M ../boardroom/templates/deals/mantis.html
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/ARCHITECTURE.md
 M ai/ROADMAP.md
 M ai/session-compact-log.md
 M profiles/taxonomy_v2.json
 M scripts/merge_fly_db.py
 M src/pipeline/dashboard.py
 M src/pipeline/db.py
 M src/pipeline/enrich.py
 M src/pipeline/review.py
 M src/pipeline/site_frame.py
 M src/pipeline/taxonomy_v2.py
 M src/pipeline/templates/dashboard_v2.html
 M tests/test_m41_review.py
 M tests/test_m42_taxo_v2.py
 M ../suite/CHANGELOG.md
 M ../suite/Caddyfile
 M ../suite/Dockerfile
 M ../suite/MODULES.md
 M ../suite/VERSION
 M ../suite/static/index.html
 M ../suite/supervisord.conf
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/golden-updates.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline-edits-backup-2026-11-18.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03b.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-preclear.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-published.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/ai/update-2026-11-18_ANSWERKEY.md
?? ../boardroom/ai/update-2026-12-03_ANSWERKEY.md
?? ../boardroom/ai/update-investor-v2-lessons.md
?? ../boardroom/ai/update-notes-2026-11-18.md
?? ../boardroom/ai/update-notes-2026-11-25.md
?? ../boardroom/ai/update-notes-2026-12-03.md
?? ../boardroom/ai/update-notes-2026-12-10.md
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../boardroom/tools/assemble_local.py
?? ../boardroom/tools/avenue_funnel.py
?? ../boardroom/tools/box_clear_rows.py
?? ../boardroom/tools/box_clear_verify.py
?? ../boardroom/tools/number_ledger_check.py
?? ../boardroom/tools/update_checks.py
?? ../boardroom/tools/view_text.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? ../demand/SPEC-v3.md
?? scripts/ui_layout_check.py
?? src/pipeline/openregister_client.py
?? src/pipeline/register_job.py
?? tests/test_m43_actionable.py
?? tests/test_out_reasons_site_pages.py
?? tools/openregister_enrich_2026_12/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-12-11 14:36
Dir: C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
1fd33e6 docs(allex): outreach stamps stay visible to Phase 2 logins (Roman 10.12.2026)
776b0a5 merge: live prod (d750135, v2.1.34 / Fly, Chris Phase 2 only) into dev
d750135 fix(allex): no second response after a 413 body
47b48ba fix(allex): review findings — no change log for Phase 2, escaped page data, exact-domain PATCH, body checks
a488d6c feat(allex): Phase 2-only logins — Chris sees the Taxonomy view only (v2.1.34, dashboard v2.1.50)
Uncommitted:
M ../.gitignore
 M ../boardroom/CLAUDE.md
 M ../boardroom/SPEC-investor-split.md
 M ../boardroom/src/api.py
 M ../boardroom/templates/deals/cat.html
 M ../boardroom/templates/deals/fox.html
 M ../boardroom/templates/deals/mantis.html
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/ARCHITECTURE.md
 M ai/ROADMAP.md
 M ai/session-compact-log.md
 M profiles/taxonomy_v2.json
 M scripts/merge_fly_db.py
 M src/pipeline/dashboard.py
 M src/pipeline/db.py
 M src/pipeline/enrich.py
 M src/pipeline/review.py
 M src/pipeline/site_frame.py
 M src/pipeline/taxonomy_v2.py
 M src/pipeline/templates/dashboard_v2.html
 M tests/test_m41_review.py
 M tests/test_m42_taxo_v2.py
 M ../suite/CHANGELOG.md
 M ../suite/Caddyfile
 M ../suite/Dockerfile
 M ../suite/MODULES.md
 M ../suite/VERSION
 M ../suite/static/index.html
 M ../suite/supervisord.conf
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/golden-updates.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline-edits-backup-2026-11-18.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03b.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-preclear.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-published.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/ai/update-2026-11-18_ANSWERKEY.md
?? ../boardroom/ai/update-2026-12-03_ANSWERKEY.md
?? ../boardroom/ai/update-investor-v2-lessons.md
?? ../boardroom/ai/update-notes-2026-11-18.md
?? ../boardroom/ai/update-notes-2026-11-25.md
?? ../boardroom/ai/update-notes-2026-12-03.md
?? ../boardroom/ai/update-notes-2026-12-10.md
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../boardroom/tools/assemble_local.py
?? ../boardroom/tools/avenue_funnel.py
?? ../boardroom/tools/box_clear_rows.py
?? ../boardroom/tools/box_clear_verify.py
?? ../boardroom/tools/number_ledger_check.py
?? ../boardroom/tools/update_checks.py
?? ../boardroom/tools/view_text.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? ../demand/SPEC-v3.md
?? scripts/ui_layout_check.py
?? src/pipeline/openregister_client.py
?? tests/test_m43_actionable.py
?? tests/test_out_reasons_site_pages.py
?? tools/openregister_enrich_2026_12/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-12-11 12:20
Dir: C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
1fd33e6 docs(allex): outreach stamps stay visible to Phase 2 logins (Roman 10.12.2026)
776b0a5 merge: live prod (d750135, v2.1.34 / Fly, Chris Phase 2 only) into dev
d750135 fix(allex): no second response after a 413 body
47b48ba fix(allex): review findings — no change log for Phase 2, escaped page data, exact-domain PATCH, body checks
a488d6c feat(allex): Phase 2-only logins — Chris sees the Taxonomy view only (v2.1.34, dashboard v2.1.50)
Uncommitted:
M ../.gitignore
 M ../boardroom/CLAUDE.md
 M ../boardroom/SPEC-investor-split.md
 M ../boardroom/src/api.py
 M ../boardroom/templates/deals/cat.html
 M ../boardroom/templates/deals/fox.html
 M ../boardroom/templates/deals/mantis.html
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/ARCHITECTURE.md
 M ai/ROADMAP.md
 M ai/session-compact-log.md
 M scripts/merge_fly_db.py
 M src/pipeline/dashboard.py
 M src/pipeline/db.py
 M src/pipeline/review.py
 M src/pipeline/taxonomy_v2.py
 M src/pipeline/templates/dashboard_v2.html
 M tests/test_m41_review.py
 M tests/test_m42_taxo_v2.py
 M ../suite/CHANGELOG.md
 M ../suite/Caddyfile
 M ../suite/Dockerfile
 M ../suite/MODULES.md
 M ../suite/VERSION
 M ../suite/static/index.html
 M ../suite/supervisord.conf
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/golden-updates.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline-edits-backup-2026-11-18.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03b.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-preclear.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-published.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/ai/update-2026-11-18_ANSWERKEY.md
?? ../boardroom/ai/update-2026-12-03_ANSWERKEY.md
?? ../boardroom/ai/update-investor-v2-lessons.md
?? ../boardroom/ai/update-notes-2026-11-18.md
?? ../boardroom/ai/update-notes-2026-11-25.md
?? ../boardroom/ai/update-notes-2026-12-03.md
?? ../boardroom/ai/update-notes-2026-12-10.md
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../boardroom/tools/assemble_local.py
?? ../boardroom/tools/avenue_funnel.py
?? ../boardroom/tools/box_clear_rows.py
?? ../boardroom/tools/box_clear_verify.py
?? ../boardroom/tools/number_ledger_check.py
?? ../boardroom/tools/update_checks.py
?? ../boardroom/tools/view_text.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? ../demand/SPEC-v3.md
?? scripts/ui_layout_check.py
?? tests/test_m43_actionable.py
?? tools/openregister_enrich_2026_12/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-12-11 11:37
Dir: C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
1fd33e6 docs(allex): outreach stamps stay visible to Phase 2 logins (Roman 10.12.2026)
776b0a5 merge: live prod (d750135, v2.1.34 / Fly, Chris Phase 2 only) into dev
d750135 fix(allex): no second response after a 413 body
47b48ba fix(allex): review findings — no change log for Phase 2, escaped page data, exact-domain PATCH, body checks
a488d6c feat(allex): Phase 2-only logins — Chris sees the Taxonomy view only (v2.1.34, dashboard v2.1.50)
Uncommitted:
M ../.gitignore
 M ../boardroom/CLAUDE.md
 M ../boardroom/SPEC-investor-split.md
 M ../boardroom/src/api.py
 M ../boardroom/templates/deals/cat.html
 M ../boardroom/templates/deals/fox.html
 M ../boardroom/templates/deals/mantis.html
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/ARCHITECTURE.md
 M ai/ROADMAP.md
 M ai/session-compact-log.md
 M scripts/merge_fly_db.py
 M src/pipeline/dashboard.py
 M src/pipeline/db.py
 M src/pipeline/review.py
 M src/pipeline/taxonomy_v2.py
 M src/pipeline/templates/dashboard_v2.html
 M tests/test_m41_review.py
 M tests/test_m42_taxo_v2.py
 M ../suite/CHANGELOG.md
 M ../suite/Caddyfile
 M ../suite/Dockerfile
 M ../suite/MODULES.md
 M ../suite/VERSION
 M ../suite/static/index.html
 M ../suite/supervisord.conf
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/golden-updates.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline-edits-backup-2026-11-18.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03b.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-preclear.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-published.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/ai/update-2026-11-18_ANSWERKEY.md
?? ../boardroom/ai/update-2026-12-03_ANSWERKEY.md
?? ../boardroom/ai/update-investor-v2-lessons.md
?? ../boardroom/ai/update-notes-2026-11-18.md
?? ../boardroom/ai/update-notes-2026-11-25.md
?? ../boardroom/ai/update-notes-2026-12-03.md
?? ../boardroom/ai/update-notes-2026-12-10.md
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../boardroom/tools/assemble_local.py
?? ../boardroom/tools/avenue_funnel.py
?? ../boardroom/tools/box_clear_rows.py
?? ../boardroom/tools/box_clear_verify.py
?? ../boardroom/tools/number_ledger_check.py
?? ../boardroom/tools/update_checks.py
?? ../boardroom/tools/view_text.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? ../demand/SPEC-v3.md
?? scripts/ui_layout_check.py
?? tests/test_m43_actionable.py
?? tools/openregister_enrich_2026_12/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-12-11 10:58
Dir: C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
1fd33e6 docs(allex): outreach stamps stay visible to Phase 2 logins (Roman 10.12.2026)
776b0a5 merge: live prod (d750135, v2.1.34 / Fly, Chris Phase 2 only) into dev
d750135 fix(allex): no second response after a 413 body
47b48ba fix(allex): review findings — no change log for Phase 2, escaped page data, exact-domain PATCH, body checks
a488d6c feat(allex): Phase 2-only logins — Chris sees the Taxonomy view only (v2.1.34, dashboard v2.1.50)
Uncommitted:
M ../.gitignore
 M ../boardroom/CLAUDE.md
 M ../boardroom/SPEC-investor-split.md
 M ../boardroom/src/api.py
 M ../boardroom/templates/deals/cat.html
 M ../boardroom/templates/deals/fox.html
 M ../boardroom/templates/deals/mantis.html
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/ARCHITECTURE.md
 M ai/ROADMAP.md
 M ai/session-compact-log.md
 M scripts/merge_fly_db.py
 M src/pipeline/dashboard.py
 M src/pipeline/db.py
 M src/pipeline/review.py
 M src/pipeline/taxonomy_v2.py
 M src/pipeline/templates/dashboard_v2.html
 M tests/test_m41_review.py
 M tests/test_m42_taxo_v2.py
 M ../suite/CHANGELOG.md
 M ../suite/Caddyfile
 M ../suite/Dockerfile
 M ../suite/MODULES.md
 M ../suite/VERSION
 M ../suite/static/index.html
 M ../suite/supervisord.conf
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/golden-updates.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline-edits-backup-2026-11-18.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03b.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-preclear.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-published.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/ai/update-2026-11-18_ANSWERKEY.md
?? ../boardroom/ai/update-2026-12-03_ANSWERKEY.md
?? ../boardroom/ai/update-investor-v2-lessons.md
?? ../boardroom/ai/update-notes-2026-11-18.md
?? ../boardroom/ai/update-notes-2026-11-25.md
?? ../boardroom/ai/update-notes-2026-12-03.md
?? ../boardroom/ai/update-notes-2026-12-10.md
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../boardroom/tools/assemble_local.py
?? ../boardroom/tools/avenue_funnel.py
?? ../boardroom/tools/box_clear_rows.py
?? ../boardroom/tools/box_clear_verify.py
?? ../boardroom/tools/number_ledger_check.py
?? ../boardroom/tools/update_checks.py
?? ../boardroom/tools/view_text.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? ../demand/SPEC-v3.md
?? scripts/ui_layout_check.py
?? tests/test_m43_actionable.py
?? tools/openregister_enrich_2026_12/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-12-10 09:52
Dir: C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
dabf246 feat(allex): review filters multi-select, staff up top, Thesis fit / Research fit names
791ad7b docs(allex): ROADMAP M42 row, review without Prio picker (10.12)
3bf4b7c fix(allex): taxonomy review without the Prio picker; matrix fit, red flags on demand
a279e90 content(boardroom): 10/12 matrix without in-cell labels
ede3a58 content(boardroom): investor view 10/12/2026
Uncommitted:
M ../.gitignore
 M ../boardroom/CLAUDE.md
 M ../boardroom/SPEC-investor-split.md
 M ../boardroom/src/api.py
 M ../boardroom/templates/deals/cat.html
 M ../boardroom/templates/deals/fox.html
 M ../boardroom/templates/deals/mantis.html
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/ARCHITECTURE.md
 M ai/DESIGN.md
 M ai/ROADMAP.md
 M ai/session-compact-log.md
 M profiles/taxonomy_v2.json
 M src/pipeline/dashboard.py
 M src/pipeline/db.py
 M src/pipeline/review.py
 M src/pipeline/taxonomy_v2.py
 M tests/test_m41_review.py
 M tests/test_m42_taxo_v2.py
 M ../suite/Caddyfile
 M ../suite/Dockerfile
 M ../suite/MODULES.md
 M ../suite/static/index.html
 M ../suite/supervisord.conf
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/golden-updates.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline-edits-backup-2026-11-18.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03b.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-preclear.json
?? ../boardroom/ai/inline-edits-backup-2026-12-09-published.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/ai/update-2026-11-18_ANSWERKEY.md
?? ../boardroom/ai/update-2026-12-03_ANSWERKEY.md
?? ../boardroom/ai/update-investor-v2-lessons.md
?? ../boardroom/ai/update-notes-2026-11-18.md
?? ../boardroom/ai/update-notes-2026-11-25.md
?? ../boardroom/ai/update-notes-2026-12-03.md
?? ../boardroom/ai/update-notes-2026-12-10.md
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../boardroom/tools/assemble_local.py
?? ../boardroom/tools/avenue_funnel.py
?? ../boardroom/tools/box_clear_rows.py
?? ../boardroom/tools/box_clear_verify.py
?? ../boardroom/tools/number_ledger_check.py
?? ../boardroom/tools/update_checks.py
?? ../boardroom/tools/view_text.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? ../demand/SPEC-v3.md
?? scripts/ui_layout_check.py
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-12-09 18:38
Dir: C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
809cce6 chore: bump dev version to v2.1.47 after deploy
5f630ab feat(allex): M39 to M42 — MTI classifier, research crawl, taxonomy review view, taxonomy v2, Phase 2 round trip (v2.1.30)
739e558 content(boardroom): 03/12 CARE tile states the multiple effect (4.9x to 5.2x at flat earnings)
953071a content(boardroom): 03/12 fold Roman's inline edits (team, Strada support, CARE DD timing) into templates
4f2d314 content(boardroom): investor view 03/12/2026 rework, 4 MTI sections, ITRIS card, no sweep counts
Uncommitted:
M ../.gitignore
 M ../boardroom/CLAUDE.md
 M ../boardroom/SPEC-investor-split.md
 M ../boardroom/src/api.py
 M ../boardroom/templates/deals/cat.html
 M ../boardroom/templates/deals/fox.html
 M ../boardroom/templates/deals/mantis.html
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/session-compact-log.md
 M ../suite/Caddyfile
 M ../suite/Dockerfile
 M ../suite/MODULES.md
 M ../suite/static/index.html
 M ../suite/supervisord.conf
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/golden-updates.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline-edits-backup-2026-11-18.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03b.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/ai/update-2026-11-18_ANSWERKEY.md
?? ../boardroom/ai/update-2026-12-03_ANSWERKEY.md
?? ../boardroom/ai/update-investor-v2-lessons.md
?? ../boardroom/ai/update-notes-2026-11-18.md
?? ../boardroom/ai/update-notes-2026-11-25.md
?? ../boardroom/ai/update-notes-2026-12-03.md
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../boardroom/tools/assemble_local.py
?? ../boardroom/tools/avenue_funnel.py
?? ../boardroom/tools/box_clear_rows.py
?? ../boardroom/tools/box_clear_verify.py
?? ../boardroom/tools/number_ledger_check.py
?? ../boardroom/tools/update_checks.py
?? ../boardroom/tools/view_text.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? ../demand/SPEC-v3.md
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-12-09 12:55
Dir: C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
5f630ab feat(allex): M39 to M42 — MTI classifier, research crawl, taxonomy review view, taxonomy v2, Phase 2 round trip (v2.1.30)
739e558 content(boardroom): 03/12 CARE tile states the multiple effect (4.9x to 5.2x at flat earnings)
953071a content(boardroom): 03/12 fold Roman's inline edits (team, Strada support, CARE DD timing) into templates
4f2d314 content(boardroom): investor view 03/12/2026 rework, 4 MTI sections, ITRIS card, no sweep counts
05cbf49 content(boardroom): 03/12 longlist framing, ITRIS facts, no Ondal/Asker
Uncommitted:
M ../.gitignore
 M ../boardroom/CLAUDE.md
 M ../boardroom/SPEC-investor-split.md
 M ../boardroom/src/api.py
 M ../boardroom/templates/deals/cat.html
 M ../boardroom/templates/deals/fox.html
 M ../boardroom/templates/deals/mantis.html
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ../suite/Caddyfile
 M ../suite/Dockerfile
 M ../suite/MODULES.md
 M ../suite/static/index.html
 M ../suite/supervisord.conf
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/golden-updates.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline-edits-backup-2026-11-18.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03b.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/ai/update-2026-11-18_ANSWERKEY.md
?? ../boardroom/ai/update-2026-12-03_ANSWERKEY.md
?? ../boardroom/ai/update-investor-v2-lessons.md
?? ../boardroom/ai/update-notes-2026-11-18.md
?? ../boardroom/ai/update-notes-2026-11-25.md
?? ../boardroom/ai/update-notes-2026-12-03.md
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../boardroom/tools/assemble_local.py
?? ../boardroom/tools/avenue_funnel.py
?? ../boardroom/tools/box_clear_rows.py
?? ../boardroom/tools/box_clear_verify.py
?? ../boardroom/tools/number_ledger_check.py
?? ../boardroom/tools/update_checks.py
?? ../boardroom/tools/view_text.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? ../demand/SPEC-v3.md
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-12-08 23:48
Dir: C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
739e558 content(boardroom): 03/12 CARE tile states the multiple effect (4.9x to 5.2x at flat earnings)
953071a content(boardroom): 03/12 fold Roman's inline edits (team, Strada support, CARE DD timing) into templates
4f2d314 content(boardroom): investor view 03/12/2026 rework, 4 MTI sections, ITRIS card, no sweep counts
05cbf49 content(boardroom): 03/12 longlist framing, ITRIS facts, no Ondal/Asker
2d6c154 content(boardroom): 03/12 CARE price wording, targets reach-out, no negative framing
Uncommitted:
M ../.gitignore
 M ../boardroom/CLAUDE.md
 M ../boardroom/SPEC-investor-split.md
 M ../boardroom/src/api.py
 M ../boardroom/templates/deals/cat.html
 M ../boardroom/templates/deals/fox.html
 M ../boardroom/templates/deals/mantis.html
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/ARCHITECTURE.md
 M ai/DESIGN.md
 M ai/LEARNINGS.md
 M ai/ROADMAP.md
 M ai/session-compact-log.md
 M pipeline.py
 M profiles/oem_germany.json
 M scripts/ba9_fill_employees.py
 M scripts/push_excel_state_to_fly.sh
 M src/config/profile.py
 M src/config/settings.py
 M src/pipeline/classify.py
 M src/pipeline/dashboard.py
 M src/pipeline/db.py
 M src/pipeline/scrape.py
 M src/pipeline/templates/dashboard_v2.html
 M ../suite/Caddyfile
 M ../suite/Dockerfile
 M ../suite/MODULES.md
 M ../suite/static/index.html
 M ../suite/supervisord.conf
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/golden-updates.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline-edits-backup-2026-11-18.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03b.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/ai/update-2026-11-18_ANSWERKEY.md
?? ../boardroom/ai/update-2026-12-03_ANSWERKEY.md
?? ../boardroom/ai/update-investor-v2-lessons.md
?? ../boardroom/ai/update-notes-2026-11-18.md
?? ../boardroom/ai/update-notes-2026-11-25.md
?? ../boardroom/ai/update-notes-2026-12-03.md
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../boardroom/tools/assemble_local.py
?? ../boardroom/tools/avenue_funnel.py
?? ../boardroom/tools/box_clear_rows.py
?? ../boardroom/tools/box_clear_verify.py
?? ../boardroom/tools/number_ledger_check.py
?? ../boardroom/tools/update_checks.py
?? ../boardroom/tools/view_text.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? ../demand/SPEC-v3.md
?? OPERATOR_RUNBOOK.md
?? ai/CHARGE-9-SCOPE.md
?? ai/OPENREGISTER-SCREEN-2026-09.md
?? ai/PLAN-M39.md
?? ai/PLAN-M40.md
?? ai/PLAN-M41.md
?? ai/t-152-evidence.md
?? profiles/mti_avenues_v1.json
?? profiles/mti_avenues_v2.json
?? profiles/mti_germany.json
?? scripts/build_ba10_payload.py
?? scripts/build_ba9_out_excluded.py
?? scripts/clear_yesspharma_gf.py
?? scripts/fill_batch_owners.py
?? scripts/ingest_batch_payload.py
?? scripts/m39_fixture_check.py
?? scripts/m39_tag_review.py
?? scripts/m40_calibration_check.py
?? scripts/push_batch_payload_to_fly.py
?? scripts/push_batch_payload_to_fly.sh
?? src/pipeline/review.py
?? src/research/
?? tests/fixtures/m40_calibration.json
?? tests/fixtures/m40_pilot_domains.txt
?? tests/fixtures/mti_fixture.json
?? tests/test_m39_mti.py
?? tests/test_m40_research.py
?? tests/test_m40_review.py
?? tests/test_m41_review.py
?? tools/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-12-08 22:45
Dir: C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
739e558 content(boardroom): 03/12 CARE tile states the multiple effect (4.9x to 5.2x at flat earnings)
953071a content(boardroom): 03/12 fold Roman's inline edits (team, Strada support, CARE DD timing) into templates
4f2d314 content(boardroom): investor view 03/12/2026 rework, 4 MTI sections, ITRIS card, no sweep counts
05cbf49 content(boardroom): 03/12 longlist framing, ITRIS facts, no Ondal/Asker
2d6c154 content(boardroom): 03/12 CARE price wording, targets reach-out, no negative framing
Uncommitted:
M ../.gitignore
 M ../boardroom/CLAUDE.md
 M ../boardroom/SPEC-investor-split.md
 M ../boardroom/src/api.py
 M ../boardroom/templates/deals/cat.html
 M ../boardroom/templates/deals/fox.html
 M ../boardroom/templates/deals/mantis.html
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/ARCHITECTURE.md
 M ai/DESIGN.md
 M ai/LEARNINGS.md
 M ai/ROADMAP.md
 M ai/session-compact-log.md
 M pipeline.py
 M profiles/oem_germany.json
 M scripts/ba9_fill_employees.py
 M scripts/push_excel_state_to_fly.sh
 M src/config/profile.py
 M src/config/settings.py
 M src/pipeline/classify.py
 M src/pipeline/dashboard.py
 M src/pipeline/db.py
 M src/pipeline/scrape.py
 M src/pipeline/templates/dashboard_v2.html
 M ../suite/Caddyfile
 M ../suite/Dockerfile
 M ../suite/MODULES.md
 M ../suite/static/index.html
 M ../suite/supervisord.conf
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/golden-updates.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline-edits-backup-2026-11-18.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03b.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/ai/update-2026-11-18_ANSWERKEY.md
?? ../boardroom/ai/update-2026-12-03_ANSWERKEY.md
?? ../boardroom/ai/update-investor-v2-lessons.md
?? ../boardroom/ai/update-notes-2026-11-18.md
?? ../boardroom/ai/update-notes-2026-11-25.md
?? ../boardroom/ai/update-notes-2026-12-03.md
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../boardroom/tools/assemble_local.py
?? ../boardroom/tools/avenue_funnel.py
?? ../boardroom/tools/box_clear_rows.py
?? ../boardroom/tools/box_clear_verify.py
?? ../boardroom/tools/number_ledger_check.py
?? ../boardroom/tools/update_checks.py
?? ../boardroom/tools/view_text.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? ../demand/SPEC-v3.md
?? OPERATOR_RUNBOOK.md
?? ai/CHARGE-9-SCOPE.md
?? ai/OPENREGISTER-SCREEN-2026-09.md
?? ai/PLAN-M39.md
?? ai/PLAN-M40.md
?? ai/t-152-evidence.md
?? profiles/mti_avenues_v1.json
?? profiles/mti_avenues_v2.json
?? profiles/mti_germany.json
?? scripts/build_ba10_payload.py
?? scripts/build_ba9_out_excluded.py
?? scripts/clear_yesspharma_gf.py
?? scripts/fill_batch_owners.py
?? scripts/ingest_batch_payload.py
?? scripts/m39_fixture_check.py
?? scripts/m39_tag_review.py
?? scripts/m40_calibration_check.py
?? scripts/push_batch_payload_to_fly.py
?? scripts/push_batch_payload_to_fly.sh
?? src/pipeline/review.py
?? src/research/
?? tests/fixtures/m40_calibration.json
?? tests/fixtures/m40_pilot_domains.txt
?? tests/fixtures/mti_fixture.json
?? tests/test_m39_mti.py
?? tests/test_m40_research.py
?? tests/test_m40_review.py
?? tests/test_m41_review.py
?? tools/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-12-08 21:02
Dir: C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
739e558 content(boardroom): 03/12 CARE tile states the multiple effect (4.9x to 5.2x at flat earnings)
953071a content(boardroom): 03/12 fold Roman's inline edits (team, Strada support, CARE DD timing) into templates
4f2d314 content(boardroom): investor view 03/12/2026 rework, 4 MTI sections, ITRIS card, no sweep counts
05cbf49 content(boardroom): 03/12 longlist framing, ITRIS facts, no Ondal/Asker
2d6c154 content(boardroom): 03/12 CARE price wording, targets reach-out, no negative framing
Uncommitted:
M ../.gitignore
 M ../boardroom/CLAUDE.md
 M ../boardroom/SPEC-investor-split.md
 M ../boardroom/src/api.py
 M ../boardroom/templates/deals/cat.html
 M ../boardroom/templates/deals/fox.html
 M ../boardroom/templates/deals/mantis.html
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/ARCHITECTURE.md
 M ai/DESIGN.md
 M ai/LEARNINGS.md
 M ai/ROADMAP.md
 M ai/session-compact-log.md
 M pipeline.py
 M profiles/oem_germany.json
 M scripts/ba9_fill_employees.py
 M scripts/push_excel_state_to_fly.sh
 M src/config/profile.py
 M src/config/settings.py
 M src/pipeline/classify.py
 M src/pipeline/dashboard.py
 M src/pipeline/db.py
 M src/pipeline/scrape.py
 M src/pipeline/templates/dashboard_v2.html
 M ../suite/Caddyfile
 M ../suite/Dockerfile
 M ../suite/MODULES.md
 M ../suite/static/index.html
 M ../suite/supervisord.conf
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/golden-updates.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline-edits-backup-2026-11-18.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03.json
?? ../boardroom/ai/inline-edits-backup-2026-12-03b.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/ai/update-2026-11-18_ANSWERKEY.md
?? ../boardroom/ai/update-2026-12-03_ANSWERKEY.md
?? ../boardroom/ai/update-investor-v2-lessons.md
?? ../boardroom/ai/update-notes-2026-11-18.md
?? ../boardroom/ai/update-notes-2026-11-25.md
?? ../boardroom/ai/update-notes-2026-12-03.md
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../boardroom/tools/assemble_local.py
?? ../boardroom/tools/avenue_funnel.py
?? ../boardroom/tools/box_clear_rows.py
?? ../boardroom/tools/box_clear_verify.py
?? ../boardroom/tools/number_ledger_check.py
?? ../boardroom/tools/update_checks.py
?? ../boardroom/tools/view_text.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? ../demand/SPEC-v3.md
?? OPERATOR_RUNBOOK.md
?? ai/CHARGE-9-SCOPE.md
?? ai/OPENREGISTER-SCREEN-2026-09.md
?? ai/PLAN-M39.md
?? ai/PLAN-M40.md
?? ai/t-152-evidence.md
?? profiles/mti_avenues_v1.json
?? profiles/mti_avenues_v2.json
?? profiles/mti_germany.json
?? scripts/build_ba10_payload.py
?? scripts/build_ba9_out_excluded.py
?? scripts/clear_yesspharma_gf.py
?? scripts/fill_batch_owners.py
?? scripts/ingest_batch_payload.py
?? scripts/m39_fixture_check.py
?? scripts/m39_tag_review.py
?? scripts/m40_calibration_check.py
?? scripts/push_batch_payload_to_fly.py
?? scripts/push_batch_payload_to_fly.sh
?? src/pipeline/review.py
?? src/research/
?? tests/fixtures/m40_calibration.json
?? tests/fixtures/m40_pilot_domains.txt
?? tests/fixtures/mti_fixture.json
?? tests/test_m39_mti.py
?? tests/test_m40_research.py
?? tests/test_m40_review.py
?? tools/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-11-17 18:31
Dir: C:\Users\X1\Documents\OneDrive - Kamu Kapital\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
1d4b8ab feat(M37): OEM profile D1/D2, rescan, BA11
c0af9d0 feat(allex): Filter-Grund and Ownership editable in the Lead-Liste
abfb649 fix(allex): hotfix restart matches only the ALLEX dashboard process (the --serve match also killed DEALROOM twice on 2026-09-22)
c246eb8 perf(allex): dashboard payload without raw website text and null fields (9,1 -> 2,8 MB, -70%)
35af0bb fix(allex): hotfix script restart matches only the --serve process, not its own command line; tracker entries for the website shortcut
Uncommitted:
M ../boardroom/src/api.py
 M ../boardroom/templates/deals/_overview.html
 M ../boardroom/templates/deals/mouse.html
 M ../boardroom/templates/sections/act1-thisweek.html
 M ../boardroom/templates/sections/act2-shell.html
 M ../boardroom/templates/sections/act3-pipeline.html
 M ../boardroom/templates/sections/act4-timeline.html
 M ../boardroom/templates/shell-bottom.html
 M ../boardroom/templates/shell-top.html
 M ../boardroom/tests/test_slot_visibility.py
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/session-compact-log.md
 M scripts/ba9_fill_employees.py
 M scripts/push_excel_state_to_fly.sh
 M ../suite/static/index.html
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/ai/update-2026-11-18_ANSWERKEY.md
?? ../boardroom/ai/update-notes-2026-11-18.md
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/templates/deals/care.html
?? ../boardroom/templates/sections/act-team.html
?? ../boardroom/templates/sections/act-thesis.html
?? ../boardroom/tests/test_sanitize.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? OPERATOR_RUNBOOK.md
?? ai/CHARGE-9-SCOPE.md
?? ai/OPENREGISTER-SCREEN-2026-09.md
?? ai/t-152-evidence.md
?? scripts/build_ba10_payload.py
?? scripts/build_ba9_out_excluded.py
?? scripts/clear_yesspharma_gf.py
?? scripts/fill_batch_owners.py
?? scripts/ingest_batch_payload.py
?? scripts/push_batch_payload_to_fly.py
?? scripts/push_batch_payload_to_fly.sh
?? tools/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-11-17 13:17
Dir: C:\Users\X1\Documents\OneDrive - Kamu Kapital\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
1d4b8ab feat(M37): OEM profile D1/D2, rescan, BA11
c0af9d0 feat(allex): Filter-Grund and Ownership editable in the Lead-Liste
abfb649 fix(allex): hotfix restart matches only the ALLEX dashboard process (the --serve match also killed DEALROOM twice on 2026-09-22)
c246eb8 perf(allex): dashboard payload without raw website text and null fields (9,1 -> 2,8 MB, -70%)
35af0bb fix(allex): hotfix script restart matches only the --serve process, not its own command line; tracker entries for the website shortcut
Uncommitted:
M ../boardroom/src/api.py
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/session-compact-log.md
 M scripts/ba9_fill_employees.py
 M scripts/push_excel_state_to_fly.sh
 M ../suite/static/index.html
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? OPERATOR_RUNBOOK.md
?? ai/CHARGE-9-SCOPE.md
?? ai/OPENREGISTER-SCREEN-2026-09.md
?? ai/t-152-evidence.md
?? scripts/build_ba10_payload.py
?? scripts/build_ba9_out_excluded.py
?? scripts/clear_yesspharma_gf.py
?? scripts/fill_batch_owners.py
?? scripts/ingest_batch_payload.py
?? scripts/push_batch_payload_to_fly.py
?? scripts/push_batch_payload_to_fly.sh
?? tools/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-11-17 10:50
Dir: C:\Users\X1\Documents\OneDrive - Kamu Kapital\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
1d4b8ab feat(M37): OEM profile D1/D2, rescan, BA11
c0af9d0 feat(allex): Filter-Grund and Ownership editable in the Lead-Liste
abfb649 fix(allex): hotfix restart matches only the ALLEX dashboard process (the --serve match also killed DEALROOM twice on 2026-09-22)
c246eb8 perf(allex): dashboard payload without raw website text and null fields (9,1 -> 2,8 MB, -70%)
35af0bb fix(allex): hotfix script restart matches only the --serve process, not its own command line; tracker entries for the website shortcut
Uncommitted:
M ../boardroom/src/api.py
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/session-compact-log.md
 M scripts/ba9_fill_employees.py
 M scripts/push_excel_state_to_fly.sh
 M ../suite/static/index.html
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? OPERATOR_RUNBOOK.md
?? ai/CHARGE-9-SCOPE.md
?? ai/OPENREGISTER-SCREEN-2026-09.md
?? ai/t-152-evidence.md
?? scripts/build_ba10_payload.py
?? scripts/build_ba9_out_excluded.py
?? scripts/clear_yesspharma_gf.py
?? scripts/fill_batch_owners.py
?? scripts/ingest_batch_payload.py
?? scripts/push_batch_payload_to_fly.py
?? scripts/push_batch_payload_to_fly.sh
?? tools/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-11-16 11:07
Dir: C:\Users\X1\Documents\OneDrive - Kamu Kapital\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
1d4b8ab feat(M37): OEM profile D1/D2, rescan, BA11
c0af9d0 feat(allex): Filter-Grund and Ownership editable in the Lead-Liste
abfb649 fix(allex): hotfix restart matches only the ALLEX dashboard process (the --serve match also killed DEALROOM twice on 2026-09-22)
c246eb8 perf(allex): dashboard payload without raw website text and null fields (9,1 -> 2,8 MB, -70%)
35af0bb fix(allex): hotfix script restart matches only the --serve process, not its own command line; tracker entries for the website shortcut
Uncommitted:
M ../boardroom/src/api.py
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M ai/session-compact-log.md
 M scripts/ba9_fill_employees.py
 M scripts/push_excel_state_to_fly.sh
 M ../suite/static/index.html
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? OPERATOR_RUNBOOK.md
?? ai/CHARGE-9-SCOPE.md
?? ai/OPENREGISTER-SCREEN-2026-09.md
?? ai/t-152-evidence.md
?? scripts/build_ba10_payload.py
?? scripts/build_ba9_out_excluded.py
?? scripts/clear_yesspharma_gf.py
?? scripts/fill_batch_owners.py
?? scripts/ingest_batch_payload.py
?? scripts/push_batch_payload_to_fly.py
?? scripts/push_batch_payload_to_fly.sh
?? tools/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-11-10 15:00
Dir: C:\Users\X1\Documents\OneDrive - Kamu Kapital\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: dev
Last commits:
1d4b8ab feat(M37): OEM profile D1/D2, rescan, BA11
c0af9d0 feat(allex): Filter-Grund and Ownership editable in the Lead-Liste
abfb649 fix(allex): hotfix restart matches only the ALLEX dashboard process (the --serve match also killed DEALROOM twice on 2026-09-22)
c246eb8 perf(allex): dashboard payload without raw website text and null fields (9,1 -> 2,8 MB, -70%)
35af0bb fix(allex): hotfix script restart matches only the --serve process, not its own command line; tracker entries for the website shortcut
Uncommitted:
M ../boardroom/src/api.py
 M ../cockpit/CLAUDE.md
 M ../cockpit/REMOTE-API.md
 M ../dealroom/ISSUES.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/tools/negotiate_ops.py
 M ../dealroom/tools/test_negotiate_ops.py
 M ../dealroom/v2/migrate_v1.py
 M ../dealroom/v2/repo.py
 M ../dealroom/v2/templates/shell-top.html
 M ../dealroom/v2/tests/test_m2.py
 M ../dealroom/v2/ui_portfolio.py
 M scripts/ba9_fill_employees.py
 M scripts/push_excel_state_to_fly.sh
 M ../suite/static/index.html
?? ../boardroom/ai/.review_tmp/t-575-diff.md
?? ../boardroom/ai/.review_tmp/t-575-evidence.md
?? ../boardroom/ai/inline-edits-backup-2026-07-02.json
?? ../boardroom/ai/inline-edits-backup-2026-07-15.json
?? ../boardroom/ai/inline-edits-backup-2026-07-22.json
?? ../boardroom/ai/inline-edits-backup-2026-07-29.json
?? ../boardroom/ai/inline-edits-backup-2026-08-26.json
?? ../boardroom/ai/inline-edits-backup-2026-08-27.json
?? ../boardroom/ai/inline_edits_backup_2026-08-19.json
?? ../boardroom/ai/inline_edits_backup_2026-08-20_prestrip.json
?? ../boardroom/ai/tmp-assembled-review.html
?? ../boardroom/ai/tmp-comment-update.diff
?? ../boardroom/review/backup-2026-07-02-index.html
?? ../boardroom/src/sanitize.py
?? ../boardroom/static/index.html.pre-v15.bak
?? ../boardroom/tests/test_sanitize.py
?? ../cockpit/ai/DEAL-STREAM-TEMPLATE.md
?? ../cockpit/ai/t-420-agentic-workflow-ranking.md
?? ../cockpit/ai/tmp-review-repro/
?? ../dealroom/ai/SPEC-READINESS-FLAGS.md
?? ../dealroom/data/archive/
?? ../dealroom/state/
?? ../dealroom/tools/contamination_check.py
?? ../dealroom/tools/dd_item.py
?? ../dealroom/tools/deal_state_pack.py
?? ../dealroom/tools/insert_docx_answers.py
?? ../dealroom/tools/mantis/CDD_TEST_PROTOCOL.md
?? ../dealroom/tools/spa_anlagen_mantis/
?? ../dealroom/v2/tests/test_v21_ic.py
?? ../dealroom/v2/tests/test_v21_technical.py
?? ../dealroom/v21/
?? OPERATOR_RUNBOOK.md
?? ai/CHARGE-9-SCOPE.md
?? ai/OPENREGISTER-SCREEN-2026-09.md
?? ai/t-152-evidence.md
?? scripts/build_ba10_payload.py
?? scripts/build_ba9_out_excluded.py
?? scripts/clear_yesspharma_gf.py
?? scripts/fill_batch_owners.py
?? scripts/ingest_batch_payload.py
?? scripts/push_batch_payload_to_fly.py
?? scripts/push_batch_payload_to_fly.sh
?? tools/
?? ../suite/ISSUES-M1tron-2.md
?? ../suite/ISSUES-M1tron.md

---

## Compact: 2026-04-23 18:15
Dir: C:\Users\X1\Documents\OneDrive - Kamu Kapital\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: master
Last commits:
15b9696 fix(dealroom): DR-SV2 review fixes + test rewrite — 126 tests passing
771f770 feat(dealroom): DR-SV2 — Schema v2, EAV → 22 normalized tables
8c195e2 fix(pipeline): route Claude CLI calls through settings.CLAUDE_CMD + strip ANTHROPIC_API_KEY
e034fd2 docs(pipeline): reconcile ROADMAP/PLAN drift from Codex review
74a05f1 docs(M25): plan scraper refactor — subpage discovery via link scoring + sitemap fallback
Uncommitted:
M ../.active/roman.md
 M ../CLAUDE.md
 D ../COLLABORATION_ROADMAP.md
 D ../HANDOFF_NOTE.md
 M ../RACI.md
 D ../README.md
 D ../SETUP.md
 M ../TICKETS.md
 M ../context/glossary.md
 M ../dealroom/DEALROOM.py
 M ../dealroom/ai/PLAN.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/config/settings.py
 M ../dealroom/src/generate/rfi.py
 M ../deals.md
 M CLAUDE.md
 M ai/ARCHITECTURE.md
 M ai/DESIGN.md
 M ai/LEARNINGS.md
 M ai/PLAN.md
 M ai/ROADMAP.md
 M pipeline.py
 M src/config/settings.py
 M src/pipeline/backfill.py
 M src/pipeline/check_letter.py
 M src/pipeline/classify.py
 M src/pipeline/compliment_guide.py
 M src/pipeline/dashboard.py
 M src/pipeline/export.py
 M src/pipeline/ingest.py
 M src/pipeline/normalize.py
 M src/pipeline/scrape.py
 M src/pipeline/templates/dashboard.html
 M src/utils/knowledge_base.py
 M tests/test_m16.py
 D ../project-brief.md
 M ../shared-learnings.md
?? ../.claude/agents/
?? ../.claude/commands/
?? ../.codex/
?? ../.obsidian/
?? ../1_Investors/
?? ../STANDUP.md
?? ../_archive/strategy/
?? ../context/agents/
?? ../context/project-brief.md
?? ../dealroom/ai/PLAN-DR-GC.md
?? ../dealroom/ai/PLAN-DR-M17.md
?? ../dealroom/ai/session-compact-log.md
?? ../dealroom/config/golden/
?? ../dealroom/data/output/dashboard_Cat_20260408.html
?? ../dealroom/data/output/dashboard_Cat_20260410.html
?? ../dealroom/src/golden.py
?? ../dealroom/tests/test_golden.py
?? ../docs/
?? FRONTEND_REDESIGN_PROMPT_v2.md
?? ai/session-compact-log.md
?? ../website/

---

## Compact: 2026-04-22 20:51
Dir: C:\Users\X1\Documents\OneDrive - Kamu Kapital\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline
Branch: master
Last commits:
8c195e2 fix(pipeline): route Claude CLI calls through settings.CLAUDE_CMD + strip ANTHROPIC_API_KEY
e034fd2 docs(pipeline): reconcile ROADMAP/PLAN drift from Codex review
74a05f1 docs(M25): plan scraper refactor — subpage discovery via link scoring + sitemap fallback
216028d docs(M24): update ROADMAP open issues + date — mark classifier non-discrimination as M24-addressed
baf144a docs(M24): plan classifier refactor — 5-thesis taxonomy
Uncommitted:
M ../.active/roman.md
 M ../CLAUDE.md
 D ../COLLABORATION_ROADMAP.md
 D ../HANDOFF_NOTE.md
 M ../RACI.md
 D ../README.md
 D ../SETUP.md
 M ../TICKETS.md
 M ../context/glossary.md
 M ../dealroom/ai/PLAN.md
 M ../dealroom/ai/ROADMAP.md
 M ../dealroom/src/dashboard.py
 M ../dealroom/src/templates/dashboard.html
 M ../deals.md
 M CLAUDE.md
 M ai/ARCHITECTURE.md
 M ai/DESIGN.md
 M ai/LEARNINGS.md
 M ai/PLAN.md
 M ai/ROADMAP.md
 M pipeline.py
 M src/config/settings.py
 M src/pipeline/backfill.py
 M src/pipeline/check_letter.py
 M src/pipeline/classify.py
 M src/pipeline/compliment_guide.py
 M src/pipeline/export.py
 M src/pipeline/normalize.py
 M tests/test_m16.py
 D ../project-brief.md
 M ../shared-learnings.md
?? ../.claude/agents/
?? ../.claude/commands/
?? ../.obsidian/
?? ../1_Investors/
?? ../STANDUP.md
?? ../_archive/strategy/
?? ../context/agents/
?? ../context/project-brief.md
?? ../dealroom/ai/CAT_EXAMPLE_WORKFLOW.md
?? ../dealroom/ai/DEAL_WORKFLOW_SPEC.md
?? ../dealroom/ai/PLAN-DR-M17.md
?? ../dealroom/data/output/dashboard_Cat_20260408.html
?? ../dealroom/data/output/dashboard_Cat_20260410.html
?? ../docs/
?? FRONTEND_REDESIGN_PROMPT_v2.md
?? ../website/

---

