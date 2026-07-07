"""Configuration and credential resolution.

Precedence (highest first) for every setting is: explicit CLI flag >
environment variable > config file > built-in default. Tokens are resolved
per workspace so a single CLI install can talk to several Plane instances
without cross-contaminating credentials.

The config file is optional. When present it lives at
``$PLANE_CLI_CONFIG`` or ``~/.config/plane-cli/config.json`` and is created
with ``0600`` permissions. Tokens may be stored there, but the recommended
path is environment variables; either way tokens are never echoed back.
"""

from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

DEFAULT_BASE_URL = "http://localhost:8080/api/v1"
DEFAULT_ENDPOINT_MODE = "auto"  # auto | issues | work-items
VALID_ENDPOINT_MODES = ("auto", "issues", "work-items")

# Built-in convenience alias carried over from the original handoff helper.
DEFAULT_WORKSPACE_ALIASES = {"dv": "dev-velocity"}


def config_path() -> Path:
    override = os.environ.get("PLANE_CLI_CONFIG")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(Path.home(), ".config")
    return Path(base) / "plane-cli" / "config.json"


def _load_file(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    except (json.JSONDecodeError, OSError) as exc:  # pragma: no cover - defensive
        raise ConfigError(f"could not read config file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"config file {path} must contain a JSON object")
    return data


class ConfigError(Exception):
    """Raised for user-fixable configuration problems (bad values, missing token)."""


@dataclass
class Config:
    base_url: str = DEFAULT_BASE_URL
    endpoint_mode: str = DEFAULT_ENDPOINT_MODE
    default_workspace: Optional[str] = None
    workspace_aliases: dict = field(default_factory=lambda: dict(DEFAULT_WORKSPACE_ALIASES))
    # tokens map: workspace-slug -> token, plus optional "default" key.
    _tokens: dict = field(default_factory=dict)
    debug: bool = False
    timeout: float = 30.0

    # -- construction ----------------------------------------------------
    @classmethod
    def load(cls, overrides: Optional[dict] = None) -> "Config":
        """Build a Config from config file, environment, then CLI overrides."""
        overrides = overrides or {}
        file_data = _load_file(config_path())

        cfg = cls()
        cfg.base_url = file_data.get("base_url", cfg.base_url)
        cfg.endpoint_mode = file_data.get("endpoint_mode", cfg.endpoint_mode)
        cfg.default_workspace = file_data.get("default_workspace", cfg.default_workspace)
        if isinstance(file_data.get("workspace_aliases"), dict):
            cfg.workspace_aliases.update(file_data["workspace_aliases"])
        if isinstance(file_data.get("tokens"), dict):
            cfg._tokens.update(file_data["tokens"])
        if "timeout" in file_data:
            cfg.timeout = float(file_data["timeout"])

        # Environment overrides.
        cfg.base_url = os.environ.get("PLANE_BASE_URL", cfg.base_url)
        cfg.endpoint_mode = os.environ.get("PLANE_ENDPOINT_MODE", cfg.endpoint_mode)
        cfg.default_workspace = os.environ.get("PLANE_WORKSPACE", cfg.default_workspace)
        if os.environ.get("PLANE_TIMEOUT"):
            cfg.timeout = float(os.environ["PLANE_TIMEOUT"])

        # CLI flag overrides (only apply when not None).
        for key in ("base_url", "endpoint_mode", "default_workspace", "debug", "timeout"):
            if overrides.get(key) is not None:
                setattr(cfg, key, overrides[key])

        cfg.base_url = cfg.base_url.rstrip("/")
        if cfg.endpoint_mode not in VALID_ENDPOINT_MODES:
            raise ConfigError(
                f"invalid endpoint mode {cfg.endpoint_mode!r}; "
                f"expected one of {', '.join(VALID_ENDPOINT_MODES)}"
            )
        return cfg

    # -- workspace / token resolution -----------------------------------
    def resolve_workspace(self, workspace: Optional[str]) -> str:
        ws = workspace or self.default_workspace
        if not ws:
            raise ConfigError(
                "no workspace given and no default configured "
                "(pass a workspace, set PLANE_WORKSPACE, or run `plane config set default_workspace <slug>`)"
            )
        return self.workspace_aliases.get(ws, ws)

    def token_env_key(self, workspace_slug: str) -> str:
        return "PLANE_TOKEN_" + workspace_slug.upper().replace("-", "_")

    def token_for(self, workspace_slug: str) -> str:
        """Resolve the API token for a workspace or raise ConfigError.

        Order: PLANE_TOKEN_<SLUG> env, PLANE_API_TOKEN env, config tokens[slug],
        config tokens["default"].
        """
        token = (
            os.environ.get(self.token_env_key(workspace_slug))
            or os.environ.get("PLANE_API_TOKEN")
            or self._tokens.get(workspace_slug)
            or self._tokens.get("default")
        )
        if not token:
            raise ConfigError(
                f"no API token for workspace {workspace_slug!r}. "
                f"Set {self.token_env_key(workspace_slug)} or PLANE_API_TOKEN, "
                f"or store one with `plane config set-token {workspace_slug} <token>`."
            )
        return token

    def any_token(self) -> str:
        """Resolve a token for non-workspace-scoped calls (e.g. listing workspaces).

        Order: PLANE_API_TOKEN env, any PLANE_TOKEN_* env, config tokens['default'],
        then any stored token. Raises ConfigError if none is available.
        """
        if os.environ.get("PLANE_API_TOKEN"):
            return os.environ["PLANE_API_TOKEN"]
        for key, value in os.environ.items():
            if key.startswith("PLANE_TOKEN_") and value:
                return value
        if self._tokens.get("default"):
            return self._tokens["default"]
        for value in self._tokens.values():
            if value:
                return value
        raise ConfigError(
            "no API token available. Set PLANE_API_TOKEN (or a PLANE_TOKEN_<WORKSPACE>), "
            "or store one with `plane config set-token <workspace> <token>`."
        )

    def known_secrets(self) -> list:
        """Every token value we might hold, for redaction of arbitrary text."""
        secrets = list(self._tokens.values())
        for env in ("PLANE_API_TOKEN",):
            if os.environ.get(env):
                secrets.append(os.environ[env])
        for key, value in os.environ.items():
            if key.startswith("PLANE_TOKEN_") and value:
                secrets.append(value)
        return [s for s in secrets if s]

    # -- persistence -----------------------------------------------------
    def to_public_dict(self) -> dict:
        """Serializable view with tokens masked, safe to print."""
        return {
            "base_url": self.base_url,
            "endpoint_mode": self.endpoint_mode,
            "default_workspace": self.default_workspace,
            "workspace_aliases": dict(self.workspace_aliases),
            "timeout": self.timeout,
            "tokens": {k: "***REDACTED***" for k in self._tokens},
            "config_path": str(config_path()),
        }

    def save(self) -> Path:
        """Persist current settings (including tokens) to the config file at 0600."""
        path = config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "base_url": self.base_url,
            "endpoint_mode": self.endpoint_mode,
            "default_workspace": self.default_workspace,
            "workspace_aliases": {
                k: v for k, v in self.workspace_aliases.items()
                if DEFAULT_WORKSPACE_ALIASES.get(k) != v
            },
            "timeout": self.timeout,
            "tokens": dict(self._tokens),
        }
        # Write with restrictive perms from the start (avoid a brief world-readable window).
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        return path

    def set_token(self, workspace_slug: str, token: str) -> None:
        self._tokens[workspace_slug] = token
