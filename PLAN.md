# Unofficial Plane CLI — Product & Architecture Plan

## Goal

A small, safe, dependency-free command-line client for the [Plane](https://plane.so)
issue tracker. It targets self-hosted Plane (including older **v1.3.x** instances
that expose `/issues`) and Plane Cloud, and transparently handles the
`/issues` → `/work-items` API rename that causes newer tools to 404 against
older servers.

Non-goals: it is not an official product, does not vendor or copy another
unofficial CLI, and deliberately avoids destructive or side-effecting
operations beyond the issue CRUD the user explicitly invokes.

## Language & Tooling Choice

**Python 3.9+, standard library only.**

| Consideration | Rationale |
| --- | --- |
| Precedent | The handoff shipped a sanitized `scripts/plane-cli.py` using `urllib`. Staying in Python keeps one language for the team and lets us reuse the proven request/resolve shapes. |
| Zero dependencies | The whole client is built on `urllib`, `argparse`, `json`, `getpass`. No `pip install` of third-party packages, no supply-chain surface, works on any stock macOS/Linux Python. |
| Distribution | A `pyproject.toml` exposes a `plane` console script and `python -m plane_cli`. Install is `pip install .` (or `pipx install .` for an isolated binary), or just run the module from a clone — no build step. |
| Testability | `http.server` gives an in-process mock Plane API, so the compat layer and CLI are tested end-to-end over real HTTP with no network or live instance. |
| Maintainability | Small, typed, single-purpose modules; `py.typed` marker included. |

Alternatives considered: **Go** (single static binary is nice for distribution,
but adds a compile/release pipeline and diverges from the existing Python
helper) and **Node** (heavier install, no repo precedent). Python wins on
"conservative and maintainable" given the starting point.

## Architecture

```
plane_cli/
  config.py    Config resolution (flag > env > file > default) + token store, 0600 file
  redact.py    Token/secret redaction — the core safety primitive
  client.py    urllib HTTP client + issues/work-items compatibility layer
  resolve.py   Friendly id -> UUID (project identifier, issue #, state/label names)
  output.py    Redaction-aware table + JSON rendering
  cli.py       argparse command surface and error->exit-code mapping
tests/         stdlib unittest + in-process mock Plane server
integrations/  Claude skill + Codex agent config (token-safe usage docs)
```

Data flow: `cli` builds a `Config`, constructs a `PlaneClient` for a resolved
workspace, uses `resolve` to turn friendly ids into UUIDs, calls the client,
and renders through `output`. Every rendering and error path runs text through
`redact` seeded with the set of known token values.

## Compatibility Layer (`/issues` vs `/work-items`)

`--endpoint-mode` (config `endpoint_mode`, env `PLANE_ENDPOINT_MODE`):

- `issues` — always use `.../projects/{id}/issues/` (old self-hosted, e.g. local v1.3.1).
- `work-items` — always use `.../projects/{id}/work-items/` (newer builds / Cloud).
- `auto` (default) — probe `issues` first; on **404** fall back to `work-items`,
  and cache whichever answered for the life of the client. A 404 only triggers
  fallback at the *collection* probe; non-404 statuses (401/403/etc.) are raised
  as-is so auth problems aren't misread as a wrong endpoint.

Read rendering tolerates both payload shapes (`state_detail`/`state_details`/
`state`) so listing works across versions.

**Workspace discovery** (`plane workspaces`) is not workspace-scoped, so it
bypasses the `/workspaces/{slug}/` prefix and probes known route shapes
(`users/me/workspaces/`, `workspaces/me/`, `workspaces/`). Local Plane v1.3.1
does not expose a successful workspace-list response to API-token auth in the
dogfood environment, so the command fails clearly and instructs the user to pass
a known workspace slug with `-w`. Its token is resolved leniently
(`Config.any_token`) since no workspace is selected yet.

## Auth & Redaction Model

- **Resolution order** per workspace: `PLANE_TOKEN_<SLUG>` env → `PLANE_API_TOKEN`
  env → config-file `tokens[slug]` → config-file `tokens.default`.
- **Storage**: env vars are the recommended path. If stored in the config file
  (`plane config set-token`), the file is written with `O_CREAT|0600` and
  re-`chmod`ed to `0600`; tokens are entered via a hidden `getpass` prompt if not
  passed as an argument.
- **Redaction** is defense-in-depth:
  1. exact known-secret replacement (every token value we hold),
  2. pattern masking of sensitive headers (`X-Api-Key`, `Authorization`, …) and
     token-shaped `key=value` / `"key": "value"` fragments.
  `config show` masks tokens; `--debug` prints only a token *fingerprint*
  (`***REDACTED*** (len=N)`), never characters. Verified against a live 403.

## Install / Distribution

```bash
pipx install .        # isolated executable named `plane`  (recommended)
pip install .         # into current environment
python -m plane_cli   # no install, from a clone
```

`.gitignore` excludes `config.json`/`*.local.json` so a local token store is
never committed.

## Testing Strategy

- `unittest` (stdlib) — no pytest dependency.
- In-process `MockPlaneServer` exercises: auto→work-items fallback, forced modes,
  `X-Api-Key` header emission, token redaction in error bodies, create/list/get,
  config precedence, `0600` persistence, and CLI exit-code mapping.
- Live smoke test against the local v1.3.1 instance covers the no-token and
  invalid-token safety paths with redaction confirmed under `--debug`.

## Remaining Gaps / Future Work

- No authenticated live CRUD smoke test yet (no API token was provisioned to the
  implementer; only the redaction/auth-failure paths were exercised live).
- Field-name differences on **write** between very new Plane and v1.3.1 are
  assumed compatible (`name`, `priority`, `state`, `labels`, `description_html`);
  documented rather than exhaustively verified against a Cloud instance.
- `list`/`search` and project listing follow Plane's cursor pagination
  (`next_page_results`/`next_cursor`); `states`/`labels` still fetch a single
  100-item page (bounded sets in practice).
- No dedicated `delete` subcommand by design; the raw `api` escape hatch can
  still issue destructive methods (documented in README safety notes).
