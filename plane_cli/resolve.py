"""Resolve human-friendly identifiers to Plane UUIDs.

Users pass project identifiers ("MF"), names, or UUIDs; issue references as
bare sequence numbers ("41"); states and labels by name. These helpers turn
those into the UUIDs the API expects, with clear errors that list valid
options.
"""

from __future__ import annotations

import sys

from .client import ApiError, PlaneClient


class ResolveError(Exception):
    """A friendly identifier could not be matched to a Plane object."""


def _looks_like_uuid(value: str) -> bool:
    return len(value) == 36 and value.count("-") == 4


def resolve_project(client: PlaneClient, ident: str) -> str:
    if _looks_like_uuid(ident):
        return ident
    projects = client.list_projects()
    lowered = ident.lower()
    for project in projects:
        if project.get("identifier", "").lower() == lowered:
            return project["id"]
    for project in projects:
        if project.get("name", "").lower() == lowered:
            return project["id"]
    available = ", ".join(p.get("identifier", "?") for p in projects) or "(none)"
    raise ResolveError(f"project not found: {ident!r}. Available: {available}")


def resolve_issue(client: PlaneClient, project_id: str, ref: str) -> str:
    if _looks_like_uuid(ref):
        return ref
    # Strip an optional "MF-41" style prefix down to the numeric sequence id.
    seq = ref.rsplit("-", 1)[-1] if "-" in ref else ref
    for issue in client.list_issues(project_id):
        if str(issue.get("sequence_id")) == str(seq):
            return issue["id"]
    raise ResolveError(f"issue not found by sequence id: {ref!r}")


def resolve_state(client: PlaneClient, project_id: str, name: str) -> str:
    states = client.list_states(project_id)
    lowered = name.lower()
    for state in states:
        if state.get("name", "").lower() == lowered:
            return state["id"]
    available = ", ".join(s.get("name", "") for s in states)
    raise ResolveError(f"state not found: {name!r}. Available: {available}")


def resolve_labels(client: PlaneClient, project_id: str, names_csv: str) -> list:
    labels = client.list_labels(project_id)
    by_name = {label.get("name", "").lower(): label["id"] for label in labels}
    ids = []
    for raw in names_csv.split(","):
        clean = raw.strip().lower()
        if not clean:
            continue
        if clean in by_name:
            ids.append(by_name[clean])
        else:
            print(f"WARN: label not found, skipping: {raw.strip()}", file=sys.stderr)
    return ids
