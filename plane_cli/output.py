"""Rendering helpers: plain tables and JSON, redaction-aware."""

from __future__ import annotations

import json
import sys
from typing import Iterable, Sequence

from .redact import redact


def print_json(obj, secrets: Iterable[str] = (), file=None) -> None:
    file = file or sys.stdout  # resolve at call time so redirect_stdout works
    text = json.dumps(obj, indent=2, ensure_ascii=False, default=str)
    print(redact(text, list(secrets)), file=file)


def print_table(headers: Sequence[str], rows: Iterable[Sequence], secrets: Iterable[str] = (), file=None) -> None:
    file = file or sys.stdout  # resolve at call time so redirect_stdout works
    secrets = list(secrets)
    str_rows = [[redact(str(cell), secrets) for cell in row] for row in rows]
    widths = [len(str(h)) for h in headers]
    for row in str_rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    fmt = "  ".join("{:<" + str(w) + "}" for w in widths)
    print(fmt.format(*headers), file=file)
    print(fmt.format(*["-" * w for w in widths]), file=file)
    for row in str_rows:
        print(fmt.format(*row), file=file)


def state_name(issue: dict) -> str:
    """Best-effort state name across issues/work-items payload shapes."""
    detail = issue.get("state_detail") or issue.get("state_details") or {}
    if isinstance(detail, dict) and detail.get("name"):
        return detail["name"]
    state = issue.get("state")
    return state if isinstance(state, str) else ""
