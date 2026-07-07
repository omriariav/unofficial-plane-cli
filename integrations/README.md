# Agent integrations

Token-safe usage docs for coding agents driving the unofficial Plane CLI.

## Plugin bundles

- `../plugins/plane-cli-codex/` - Codex plugin bundle with
  `.codex-plugin/plugin.json` and a `plane-cli` skill.
- `../plugins/plane-cli-claude/` - Claude Code plugin bundle with
  `.claude-plugin/plugin.json` and the same `plane-cli` skill content.

These are repo-local bundle roots for validation, packaging, and runtimes that
explicitly support local plugin-bundle loading:

- Codex: `./plugins/plane-cli-codex`
- Claude Code: `./plugins/plane-cli-claude`

The bundles are intentionally duplicated rather than symlinked so archived
plugin installs contain all required skill files. Keep both `SKILL.md` files
aligned when editing token-safety guidance.

Current Codex and Claude Code plugin commands are marketplace-oriented, and this
repo does not publish those bundles to a marketplace yet. Until a runtime-specific
local install flow is verified, use these directories as plugin package sources or
use the legacy copy/paste integration below.

## Legacy copy/paste integrations

- `claude/skills/plane-cli/SKILL.md` — Claude Code skill. Copy the
  `plane-cli/` folder into a project's `.claude/skills/` (or your global
  `~/.claude/skills/`) to make it available.
- `codex/AGENTS.md` — guidance to paste into a project `AGENTS.md`, or point
  Codex at directly.
- `codex/plane-cli.yaml` — Codex prompt/tool descriptor with the safety rules
  encoded.

Every integration enforces the same rule: **the Plane API token is supplied
only through environment variables and is never printed, logged, or committed.**
The CLI itself redacts tokens from `config show`, `--debug` traces, and error
output, so agents should rely on those surfaces rather than handling raw tokens.
