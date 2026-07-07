# unofficial-plane-cli

A small, **dependency-free** command-line client for the
[Plane](https://plane.so) issue tracker.

- Works against **self-hosted Plane** (including older **v1.3.x** using
  `/issues`) and **Plane Cloud** / newer builds using `/work-items`.
- Automatically bridges the `/issues` ↔ `/work-items` API difference.
- **Never prints, logs, or commits your API token** — redaction is built into
  every output and error path.
- Python 3.9+, standard library only. No `pip` dependencies.

> Unofficial and community-built. Not affiliated with Plane. See
> [`PLAN.md`](PLAN.md) for the architecture and design rationale.

## Install

```bash
# Recommended: isolated executable named `plane`
pipx install .

# Or into the current environment
pip install .

# Or no install at all, from a clone
python -m plane_cli --help
```

## Configure

Two settings matter: the API **base URL** and an **API token**. Tokens are
resolved per workspace, so one install can talk to several instances.

### Base URL

```bash
export PLANE_BASE_URL=http://localhost:8080/api/v1   # self-hosted default
# Plane Cloud: https://api.plane.so/api/v1  (and use --endpoint-mode work-items)
```

### Token (choose one)

Environment variables are the recommended path:

```bash
# Applies to all workspaces. Input is hidden and not stored in shell history.
read -rsp "Plane API token: " PLANE_API_TOKEN && export PLANE_API_TOKEN && printf '\n'

# Per-workspace overrides use PLANE_TOKEN_<SLUG> where the slug is uppercased
# and "-" becomes "_", for example PLANE_TOKEN_DEV_VELOCITY.
```

Or store it in a `0600` config file via a hidden prompt (never echoed, never
in shell history):

```bash
plane config set-token personal          # prompts for the token, input hidden
plane config set base_url http://localhost:8080/api/v1
plane config set default_workspace personal
plane config show                        # tokens shown as ***REDACTED***
```

Generate a token in Plane under **Profile → Settings → API tokens** (or your
instance's Workspace API tokens page).

## Endpoint compatibility (`/issues` vs `/work-items`)

Old self-hosted Plane serves issues at `.../projects/{id}/issues/`; newer Plane
renamed this to `.../work-items/`. Control it with `--endpoint-mode`:

| Mode | Behavior |
| --- | --- |
| `auto` (default) | Probe `issues`, fall back to `work-items` on 404, cache the winner. |
| `issues` | Force the old path (fastest for v1.3.x — skips the probe). |
| `work-items` | Force the new path (Plane Cloud / recent builds). |

```bash
plane --endpoint-mode issues list MF        # local v1.3.1
plane --endpoint-mode work-items list MF     # newer instance
```

## Usage

Global options come **before** the subcommand:
`plane [-w WORKSPACE] [--base-url URL] [--endpoint-mode M] [--json] [--debug] <command>`.

```bash
# Discovery (read-only)
plane workspaces                            # list workspaces the token can see
plane -w personal projects
plane -w personal states MF
plane -w personal labels MF
plane -w personal list MF --state-name Todo --priority high
plane -w personal search "crash" --project MF

# One issue (by sequence number MF-41 -> 41, or by UUID)
plane -w personal get MF 41
plane -w personal comments MF 41

# Writes (only when you intend them)
plane -w personal create MF "Login button misaligned" \
  --description "Steps... Expected... Actual..." \
  --state-name Backlog --priority high --label-names "Bug,UI"

plane -w personal update MF 41 --state-name "In Progress"
plane -w personal comment MF 41 "Root cause: null state on first render."

# Machine-readable output
plane -w personal --json list MF

# Escape hatch: raw workspace-scoped request (redacted output)
plane -w personal api GET projects/
plane -w personal api POST projects/<uuid>/issues/ --data '{"name":"via raw api"}'
```

Notes:
- `plane workspaces` is not workspace-scoped (no `-w` needed). It probes
  `users/me/workspaces/`, `workspaces/me/`, and `workspaces/`. Some Plane builds
  (including local v1.3.1 in API-token mode) do not expose workspace listing to
  API tokens; in that case use a known slug directly with `-w`.
- Use the **project identifier** (`MF`), name, or UUID for `<project>`.
- Use the **bare issue number** (`41`), not `MF-41` (though `MF-41` is accepted
  and stripped). UUIDs also work.
- Built-in workspace alias: `dv` → `dev-velocity` (extend via
  `workspace_aliases` in the config file).
- `list` and `search` follow Plane's cursor pagination, so they return **all**
  matching issues, not just the first 100.

## Safety notes

- **Tokens are never displayed.** `config show` masks them; `--debug` prints only
  a length fingerprint; API error bodies are scrubbed before printing. This is
  covered by tests and verified against a live 403.
- The config file is created with `0600` permissions.
- `config.json`/`*.local.json` are git-ignored so a stored token can't be
  committed.
- There is **no dedicated `delete` command** — the first-class subcommands
  (`list`/`get`/`create`/`update`/`comment`) never delete data. This is a
  scoping choice, not a hard guarantee that the tool cannot delete: the `api`
  escape hatch (below) can issue any HTTP method.
- The `api` command is a raw, workspace-scoped debug escape hatch. It sends
  **whatever method and body you pass**, including destructive ones like
  `DELETE` and `PUT`, so it can modify or remove Plane data. Its output goes
  through the same token redaction, but it performs no confirmation — treat it
  as a power tool and prefer the first-class subcommands for normal work.

## Agent integrations

Token-safe usage docs for coding agents live in [`integrations/`](integrations/):

- `plugins/plane-cli-codex/` — Codex plugin bundle with a `plane-cli` skill.
- `plugins/plane-cli-claude/` — Claude Code plugin bundle with the same
  token-safe `plane-cli` skill.
- `integrations/claude/skills/plane-cli/SKILL.md` — Claude Code skill.
- `integrations/codex/` — Codex CLI config + `AGENTS.md` guidance.

The plugin bundles are present as repo-local package sources for runtimes that
support local plugin-bundle loading or marketplace packaging. Claude Code can
install the Claude bundle through this repo's marketplace manifest:

```bash
claude plugin marketplace add omriariav/unofficial-plane-cli
claude plugin install plane-cli-claude@unofficial-plane-cli
```

The Codex bundle remains a repo-local package source until a runtime-specific
Codex local install or marketplace flow is verified.

All agent integrations instruct the agent to pass tokens via the environment and
never echo them.

## Tests

Standard-library `unittest`, no third-party runner:

```bash
python3 -m unittest discover -s tests -v
```

Covers redaction, config precedence/persistence, the issues→work-items
fallback, and CLI exit codes — all against an in-process mock Plane server.

## Local smoke test

Against a running self-hosted Plane (e.g. the handoff's v1.3.1 compose stack at
`http://localhost:8080`):

```bash
# 1. reachable?
curl -s http://localhost:8080/api/instances/ -o /dev/null -w '%{http_code}\n'   # 200

# 2. safety path: no token -> clean exit 2 (no traceback)
unset PLANE_API_TOKEN
python3 -m plane_cli --base-url http://localhost:8080/api/v1 -w personal projects

# 3. with a real token: list projects
# Set PLANE_API_TOKEN outside this snippet, or use:
#   plane config set-token personal
python3 -m plane_cli --base-url http://localhost:8080/api/v1 -w personal projects

# 4. confirm redaction with a fake sentinel token (safe for shell history)
PLANE_API_TOKEN=plane_cli_redaction_sentinel \
  python3 -m plane_cli --debug --base-url http://localhost:8080/api/v1 -w personal projects 2>&1 \
  | grep plane_cli_redaction_sentinel   # no output
```
