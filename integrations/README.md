# Agent integrations

Token-safe usage docs for coding agents driving the unofficial Plane CLI.

## Plugin bundles

- `../plugins/plane-cli-codex/` - Codex plugin bundle with
  `.codex-plugin/plugin.json` and a `plane-cli` skill.
- `../plugins/plane-cli-claude/` - Claude Code plugin bundle with
  `.claude-plugin/plugin.json` and the same `plane-cli` skill content.

These are repo-local bundle roots for validation and packaging:

- Codex: `./plugins/plane-cli-codex`
- Claude Code: `./plugins/plane-cli-claude`

Claude Code can install the Claude bundle through the marketplace manifest at
`../.claude-plugin/marketplace.json`:

```bash
claude plugin marketplace add omriariav/unofficial-plane-cli
claude plugin install plane-cli-claude@unofficial-plane-cli
```

The bundles are intentionally duplicated rather than symlinked so archived
plugin installs contain all required skill files. Keep both `SKILL.md` files
aligned when editing token-safety guidance.

The Codex bundle remains a repo-local package source until a runtime-specific
Codex local install or marketplace flow is verified. Use the legacy copy/paste
integration below when a runtime cannot load the bundle directly.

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
