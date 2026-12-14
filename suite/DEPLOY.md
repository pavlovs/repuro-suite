# Repuro Suite — Deployment

Single Fly.io app hosting ALLEX + DEALROOM + COCKPIT behind Caddy reverse proxy.

## Architecture

```
repuro-suite.fly.dev
├── /          → landing page
├── /allex/    → ALLEX Pipeline (basic auth)
├── /deals/    → Dealroom (basic auth)
├── /cockpit/  → Cockpit (bearer token auth)
└── /investor/ → Investor Room (basic auth; `investor` user confined to /investor)

/data/ volume: pipeline.db, dealroom.db, cockpit.db, investor.db
```

## First-time setup

### 1. Create the app

```bash
cd CLAUDE_REPURO
flyctl launch --copy-config --config suite/fly.toml --no-deploy
```

### 2. Create the persistent volume

```bash
flyctl volumes create suite_data --region fra --size 1 --app repuro-suite
```

### 3. Generate auth credentials

```bash
# Generate bcrypt hashes for basic auth (ALLEX + DEALROOM)
caddy hash-password  # enter Roman's password, copy the hash
```

### 4. Set secrets

```bash
flyctl secrets set \
  AUTH_ROMAN_HASH='$2a$14$...' \
  --app repuro-suite
```

COCKPIT tokens: set in cockpit `.env` or via the API after first deploy.

### 5. Seed databases

Copy existing DBs to the volume on first deploy:

```bash
# SSH into the machine
flyctl ssh console --app repuro-suite

# Inside the machine — DBs will be empty on first run.
# To seed from local, use flyctl sftp:
flyctl sftp shell --app repuro-suite
put pipeline.db /data/pipeline.db
put dealroom.db /data/dealroom.db
put cockpit.db  /data/cockpit.db
```

### 6. Deploy

```bash
cd CLAUDE_REPURO
flyctl deploy --config suite/fly.toml --dockerfile suite/Dockerfile --app repuro-suite
```

The Docker build context is `CLAUDE_REPURO/` (parent of suite/) so it can copy all three apps.

## URLs

- Landing: `https://repuro-suite.fly.dev/`
- ALLEX: `https://repuro-suite.fly.dev/allex/`
- Dealroom: `https://repuro-suite.fly.dev/deals/`
- Cockpit: `https://repuro-suite.fly.dev/cockpit/`
- Investor Room: `https://repuro-suite.fly.dev/investor/`

## Auth

| Login (Caddy basic auth) | Secret | Reaches |
|------|--------|-------|
| `roman` | `AUTH_ROMAN_HASH` | everything (cockpit admin via `md`) |
| `team` (Anton) | `AUTH_TEAM_HASH` | cockpit team scope, ALLEX rw, Dealroom ro; `/investor/` 403 |
| `chris` (Christoph, since 10.12.2026) | `AUTH_CHRIS_HASH` | ALLEX only (cockpit team `allex` = allex:rw); every other path redirects to `/allex/` |
| `investor` (Strada) | `AUTH_INVESTOR_HASH` | `/investor/*` only |

`florian` removed 10.12.2026 (Flo left): no Caddy login, cockpit `ff` + `fc-agent` tokens revoked, `ff` teamless and fail-closed.
Offboarding a cockpit user: `PATCH /api/admin/user/<id>` with `{"teams": [], "login": null, "revoke_token": true}`, remove the Caddy line + secret.

## Updating: release flow (one prod line, since 10.12.2026)

Two branches on GitHub (`pavlovs/repuro-suite`), nothing else:
- `prod/team-login-2026-07-15` = exactly what runs on Fly. Every deploy is built from its tip.
- `dev` = prod plus undeployed work. dev always contains prod (`git merge-base --is-ancestor origin/prod/team-login-2026-07-15 dev` must hold).

`master` was retired on 10.12.2026 (tag `archive/master-2026-07`). The remote `archive` (`pavlovs/REPURO`) is old read-only history.

1. Check: `fly releases -a repuro-suite`, and `git fetch origin`. The newest release must match the prod branch tip; if not, find out which branch it came from before building anything.
2. Build in a clean worktree, never in the shared OneDrive checkout (it holds other sessions' uncommitted edits): `git worktree add -b deploy/<name> <scratch>/wt-<name> origin/prod/team-login-2026-07-15`, then cherry-pick or merge the dev commits to ship.
3. Bump `suite/VERSION` with a `suite/CHANGELOG.md` entry; bump `DASHBOARD_VERSION` in `lead-pipeline/src/pipeline/dashboard.py` when ALLEX changes. Run the module tests; for ALLEX also `python lead-pipeline/tools/data_gate.py --db <copy of the live db>` before and after.
4. Deploy from the worktree root:
   ```bash
   flyctl deploy --config suite/fly.toml --dockerfile suite/Dockerfile --app repuro-suite
   ```
   Verify on the box (hash the shipped files with `\r` stripped against the commit; `fly ssh sftp put` + `python3`).
5. Close the loop in the same session: push the worktree HEAD to `prod/team-login-2026-07-15` (fast-forward), merge it into dev, push dev, delete the worktree and the `deploy/<name>` branch.

Never deploy from an older branch or from dev's working tree: it rolls back features and logins that other sessions shipped.

## Cost

- Compute: shared-cpu-1x, 1 GB (`fly.toml` `[[vm]] memory`; a deploy applies it)
- Volume 1GB: $0.15/mo
- Auto-stop when idle, auto-start on request (~5s cold start)

## Local dev

All apps still work locally unchanged — `BASE_PATH` defaults to empty:

```bash
python pipeline.py dashboard --serve --port 8082
python DEALROOM.py dashboard --serve --port 8090
python cockpit.py serve
```

## Migration from standalone ALLEX (completed 2026-06-15)

Standalone `allex-pipeline.fly.dev` has been shut down (`flyctl scale count 0`).
All traffic now goes to `repuro-suite.fly.dev/allex/`.
The `/deploy` skill deploys the unified suite.
