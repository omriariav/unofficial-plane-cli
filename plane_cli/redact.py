"""Secret redaction helpers.

The single most important safety property of this CLI is that Plane API
tokens must never appear in stdout, stderr, logs, or debug output. Every
string that could conceivably reach a human (error messages, debug traces,
header dumps) is passed through :func:`redact` first.

Redaction works two ways so it is robust even if a new code path forgets to
scrub a value explicitly:

1. Known-secret redaction: any exact secret value we hold (the resolved API
   token) is replaced with a placeholder.
2. Pattern redaction: sensitive HTTP headers and common token-shaped query
   parameters are masked regardless of their value.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

PLACEHOLDER = "***REDACTED***"

# Header names whose values must always be masked, compared case-insensitively.
SENSITIVE_HEADERS = frozenset(
    h.lower()
    for h in (
        "x-api-key",
        "authorization",
        "cookie",
        "set-cookie",
        "x-csrftoken",
        "proxy-authorization",
    )
)

# Query/body parameters that commonly carry secrets.
_SENSITIVE_PARAM_RE = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|passwd|pwd|access[_-]?token)"
    r"(\"?\s*[=:]\s*\"?)"          # separator: = or :, optionally JSON-quoted
    r"([^\s&\"',}]+)"              # the value, up to the next delimiter
)


def mask_token(token: Optional[str]) -> str:
    """Return a display-safe fingerprint of a token, never the token itself.

    Shows only that a token is present and its length bucket, e.g.
    ``***REDACTED*** (len=40)``. Useful in ``--debug`` to confirm a token was
    loaded without leaking any characters of it.
    """
    if not token:
        return "<none>"
    return f"{PLACEHOLDER} (len={len(token)})"


def redact(text: str, secrets: Iterable[str] = ()) -> str:
    """Scrub ``text`` of any known secrets and token-shaped patterns.

    ``secrets`` is an iterable of exact values (e.g. the live API token) that
    must be removed. Empty/short values are ignored so we never mask an empty
    string into the whole document.
    """
    if not text:
        return text
    result = text
    for secret in secrets:
        if secret and len(secret) >= 4:
            result = result.replace(secret, PLACEHOLDER)
    result = _SENSITIVE_PARAM_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{PLACEHOLDER}", result)
    return result


def redact_headers(headers: dict, secrets: Iterable[str] = ()) -> dict:
    """Return a copy of ``headers`` with sensitive values masked."""
    safe = {}
    for key, value in headers.items():
        if key.lower() in SENSITIVE_HEADERS:
            safe[key] = PLACEHOLDER
        else:
            safe[key] = redact(str(value), secrets)
    return safe
