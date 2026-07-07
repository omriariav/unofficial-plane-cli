# Codex agent guide — unofficial-plane-cli

Instructions for a Codex (or any terminal coding agent) that uses this CLI to
operate on Plane. Drop the relevant parts into your project `AGENTS.md`, or
point Codex at this file.

## Command

`plane ...` (pipx/pip install) or `python -m plane_cli ...` from a clone.
Python 3.9+, no third-party dependencies.

## Token safety — non-negotiable

- Do **not** print, echo, log, or commit a Plane API token.
- Pass the token to the CLI **only through environment variables**:
  `PLANE_API_TOKEN` or per-workspace `PLANE_TOKEN_<SLUG>` (slug uppercased,
  `-` → `_`).
- Never run commands whose purpose is to reveal the token (`echo $PLANE_API_TOKEN`,
  `env | grep TOKEN`, printing a config file's raw contents).
- The CLI redacts tokens in `config show`, `--debug`, and error output. Use
  those safe surfaces instead of handling the raw token yourself.
- `config.json` is git-ignored; keep it that way.

## Setup

```bash
export PLANE_BASE_URL=http://localhost:8080/api/v1   # or https://api.plane.so/api/v1
# token already provided via environment; do not print it
export PLANE_WORKSPACE=personal                       # optional default
```

Endpoint mode: `--endpoint-mode issues` for old self-hosted (v1.3.x),
`work-items` for Plane Cloud/newer, omit for `auto`.

## Safe workflow

1. **Read before write.** `plane workspaces` when supported, then
   `plane projects`, `plane list <project>`, `plane get <project> <n>` to
   confirm the target. Some Plane builds do not expose workspace listing to
   API-token auth; use a known slug with `-w` when that happens.
2. **Write only on explicit request.** `create` / `update` / `comment`.
3. Use `--json` when you need to parse results programmatically.
4. Treat non-zero exit codes as failures: `1` = API error, `2` = usage/config.
5. Do not attempt `delete` — it is intentionally unimplemented.

## Reference

```bash
plane workspaces                   # list workspaces (not workspace-scoped)
plane projects
plane states <project>
plane labels <project>
plane list <project> --state-name Todo --priority high
plane get <project> <issue-number>
plane create <project> "Title" --state-name Backlog --priority high --label-names "Bug"
plane update <project> <issue-number> --state-name "In Progress"
plane comment <project> <issue-number> "Note"
plane api GET projects/            # raw escape hatch, still redacted
```

Note: `plane api` sends any method you pass, including destructive ones
(`DELETE`/`PUT`). Prefer the first-class subcommands; only use `api` for reads
or when explicitly authorized for a specific write.
