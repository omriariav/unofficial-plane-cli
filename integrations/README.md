# Agent integrations

Token-safe usage docs for coding agents driving the unofficial Plane CLI.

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
