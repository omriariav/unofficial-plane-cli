"""Command-line interface for the unofficial Plane CLI.

Global options select the target instance and workspace; subcommands perform
read and write operations. Workspace resolves from ``-w/--workspace``, then
``PLANE_WORKSPACE``, then the configured default. Nothing here ever prints a
token: config output is masked and API responses pass through redaction.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys

from . import __version__
from .client import ApiError, PlaneClient
from .config import Config, ConfigError
from .output import print_json, print_table, state_name
from .resolve import (
    ResolveError,
    resolve_issue,
    resolve_labels,
    resolve_project,
    resolve_state,
)


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _client(cfg: Config, args) -> PlaneClient:
    workspace = cfg.resolve_workspace(getattr(args, "workspace", None))
    return PlaneClient(cfg, workspace)


def _build_issue_payload(args) -> dict:
    """Assemble the create/update body from shared flags. State/labels are
    resolved lazily by the caller since they need a client + project id."""
    data: dict = {}
    if getattr(args, "name", None) is not None:
        data["name"] = args.name
    if getattr(args, "priority", None) is not None:
        data["priority"] = args.priority
    if getattr(args, "description", None) is not None:
        data["description_html"] = args.description
    return data


# --------------------------------------------------------------------------
# command handlers  (return process exit code)
# --------------------------------------------------------------------------
def cmd_workspaces(cfg, args) -> int:
    # Workspace discovery is not scoped to a single workspace.
    client = PlaneClient(cfg, None)
    workspaces = client.list_workspaces()
    if args.json:
        print_json(workspaces, cfg.known_secrets())
        return 0
    print_table(
        ["Slug", "Name", "UUID"],
        [[w.get("slug", ""), w.get("name", ""), w.get("id", "")] for w in workspaces],
        cfg.known_secrets(),
    )
    return 0


def cmd_projects(cfg, args) -> int:
    client = _client(cfg, args)
    projects = client.list_projects()
    if args.json:
        print_json(projects, cfg.known_secrets())
        return 0
    print_table(
        ["ID", "Name", "UUID"],
        [[p.get("identifier", ""), p.get("name", ""), p.get("id", "")] for p in projects],
        cfg.known_secrets(),
    )
    return 0


def cmd_states(cfg, args) -> int:
    client = _client(cfg, args)
    pid = resolve_project(client, args.project)
    states = client.list_states(pid)
    if args.json:
        print_json(states, cfg.known_secrets())
        return 0
    print_table(
        ["Group", "Name", "UUID"],
        [[s.get("group", ""), s.get("name", ""), s.get("id", "")] for s in states],
        cfg.known_secrets(),
    )
    return 0


def cmd_labels(cfg, args) -> int:
    client = _client(cfg, args)
    pid = resolve_project(client, args.project)
    labels = client.list_labels(pid)
    if args.json:
        print_json(labels, cfg.known_secrets())
        return 0
    print_table(
        ["Name", "UUID"],
        [[l.get("name", ""), l.get("id", "")] for l in labels],
        cfg.known_secrets(),
    )
    return 0


def cmd_list(cfg, args) -> int:
    client = _client(cfg, args)
    pid = resolve_project(client, args.project)
    issues = client.list_issues(pid)
    if args.state_name:
        wanted = args.state_name.lower()
        issues = [i for i in issues if state_name(i).lower() == wanted]
    if args.priority:
        issues = [i for i in issues if i.get("priority") == args.priority]
    if args.json:
        print_json(issues, cfg.known_secrets())
        return 0
    print_table(
        ["#", "Priority", "State", "Name"],
        [[i.get("sequence_id", ""), i.get("priority", ""), state_name(i), i.get("name", "")] for i in issues],
        cfg.known_secrets(),
    )
    return 0


def cmd_get(cfg, args) -> int:
    client = _client(cfg, args)
    pid = resolve_project(client, args.project)
    iid = resolve_issue(client, pid, args.issue)
    print_json(client.get_issue(pid, iid), cfg.known_secrets())
    return 0


def cmd_create(cfg, args) -> int:
    client = _client(cfg, args)
    pid = resolve_project(client, args.project)
    data = _build_issue_payload(args)
    data["name"] = args.title  # title is positional and required on create
    if args.state_name:
        data["state"] = resolve_state(client, pid, args.state_name)
    if args.label_names:
        data["labels"] = resolve_labels(client, pid, args.label_names)
    print_json(client.create_issue(pid, data), cfg.known_secrets())
    return 0


def cmd_update(cfg, args) -> int:
    client = _client(cfg, args)
    pid = resolve_project(client, args.project)
    iid = resolve_issue(client, pid, args.issue)
    data = _build_issue_payload(args)
    if args.state_name:
        data["state"] = resolve_state(client, pid, args.state_name)
    if args.label_names:
        data["labels"] = resolve_labels(client, pid, args.label_names)
    if not data:
        print("ERROR: no update fields given", file=sys.stderr)
        return 2
    print_json(client.update_issue(pid, iid, data), cfg.known_secrets())
    return 0


def cmd_comment(cfg, args) -> int:
    client = _client(cfg, args)
    pid = resolve_project(client, args.project)
    iid = resolve_issue(client, pid, args.issue)
    print_json(client.create_comment(pid, iid, args.text), cfg.known_secrets())
    return 0


def cmd_comments(cfg, args) -> int:
    client = _client(cfg, args)
    pid = resolve_project(client, args.project)
    iid = resolve_issue(client, pid, args.issue)
    print_json(client.list_comments(pid, iid), cfg.known_secrets())
    return 0


def cmd_search(cfg, args) -> int:
    client = _client(cfg, args)
    projects = client.list_projects()
    if args.project:
        target = resolve_project(client, args.project)
        projects = [p for p in projects if p.get("id") == target]
    query = args.query.lower()
    matches = []
    for project in projects:
        for issue in client.list_issues(project["id"]):
            if query in issue.get("name", "").lower():
                matches.append([project.get("identifier", ""), issue.get("sequence_id", ""), issue.get("name", "")])
    if args.json:
        print_json(matches, cfg.known_secrets())
        return 0
    print_table(["Project", "#", "Name"], matches, cfg.known_secrets())
    return 0


def cmd_api(cfg, args) -> int:
    """Raw workspace-scoped request for debugging/unsupported endpoints."""
    client = _client(cfg, args)
    data = None
    if args.data:
        try:
            data = json.loads(args.data)
        except json.JSONDecodeError as exc:
            print(f"ERROR: --data is not valid JSON: {exc}", file=sys.stderr)
            return 2
    result = client.request(args.method.upper(), args.path, data=data)
    print_json(result, cfg.known_secrets())
    return 0


def cmd_config_show(cfg, args) -> int:
    print_json(cfg.to_public_dict(), cfg.known_secrets())
    return 0


def cmd_config_set(cfg, args) -> int:
    key, value = args.key, args.value
    allowed = {"base_url", "endpoint_mode", "default_workspace", "timeout"}
    if key not in allowed:
        print(f"ERROR: unknown key {key!r}. Allowed: {', '.join(sorted(allowed))}", file=sys.stderr)
        return 2
    setattr(cfg, key, float(value) if key == "timeout" else value)
    path = cfg.save()
    print(f"Saved {key} to {path}")
    return 0


def cmd_config_set_token(cfg, args) -> int:
    token = args.token
    if not token:
        # Prefer non-echoing input; fall back to PLANE_API_TOKEN env.
        token = os.environ.get("PLANE_API_TOKEN") or getpass.getpass("Plane API token (input hidden): ")
    if not token:
        print("ERROR: no token provided", file=sys.stderr)
        return 2
    slug = cfg.resolve_workspace(args.workspace)
    cfg.set_token(slug, token)
    path = cfg.save()
    print(f"Stored token for workspace {slug!r} in {path} (mode 0600). Token not displayed.")
    return 0


# --------------------------------------------------------------------------
# parser
# --------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plane",
        description="Unofficial Plane CLI (dependency-free). Manage Plane issues/work-items.",
    )
    parser.add_argument("--version", action="version", version=f"plane-cli {__version__}")
    parser.add_argument("-w", "--workspace", help="Workspace slug or alias (default from config/PLANE_WORKSPACE)")
    parser.add_argument("--base-url", dest="base_url", help="Plane API base, e.g. http://localhost:8080/api/v1")
    parser.add_argument(
        "--endpoint-mode",
        dest="endpoint_mode",
        choices=["auto", "issues", "work-items"],
        help="Issue endpoint compatibility mode (default: auto)",
    )
    parser.add_argument("--timeout", type=float, help="HTTP timeout seconds (default 30)")
    parser.add_argument("--debug", action="store_true", help="Print redacted request/response traces to stderr")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of tables where applicable")

    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("workspaces", help="List workspaces visible to the token")
    p.set_defaults(func=cmd_workspaces)

    p = sub.add_parser("projects", help="List projects in the workspace")
    p.set_defaults(func=cmd_projects)

    p = sub.add_parser("states", help="List states for a project")
    p.add_argument("project")
    p.set_defaults(func=cmd_states)

    p = sub.add_parser("labels", help="List labels for a project")
    p.add_argument("project")
    p.set_defaults(func=cmd_labels)

    p = sub.add_parser("list", help="List issues/work-items in a project")
    p.add_argument("project")
    p.add_argument("--state-name")
    p.add_argument("--priority", choices=["urgent", "high", "medium", "low", "none"])
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("get", help="Show one issue by sequence number or UUID")
    p.add_argument("project")
    p.add_argument("issue")
    p.set_defaults(func=cmd_get)

    p = sub.add_parser("create", help="Create an issue (title is positional)")
    p.add_argument("project")
    p.add_argument("title")
    p.add_argument("--description")
    p.add_argument("--state-name")
    p.add_argument("--priority", choices=["urgent", "high", "medium", "low", "none"])
    p.add_argument("--label-names", help="Comma-separated label names")
    p.set_defaults(func=cmd_create)

    p = sub.add_parser("update", help="Update an issue")
    p.add_argument("project")
    p.add_argument("issue")
    p.add_argument("--name", help="Rename the issue")
    p.add_argument("--description")
    p.add_argument("--state-name")
    p.add_argument("--priority", choices=["urgent", "high", "medium", "low", "none"])
    p.add_argument("--label-names", help="Comma-separated label names")
    p.set_defaults(func=cmd_update)

    p = sub.add_parser("comment", help="Add a comment to an issue")
    p.add_argument("project")
    p.add_argument("issue")
    p.add_argument("text")
    p.set_defaults(func=cmd_comment)

    p = sub.add_parser("comments", help="List comments on an issue")
    p.add_argument("project")
    p.add_argument("issue")
    p.set_defaults(func=cmd_comments)

    p = sub.add_parser("search", help="Search issue titles across the workspace")
    p.add_argument("query")
    p.add_argument("--project", help="Restrict search to one project")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("api", help="Raw workspace-scoped API call (debug/escape hatch)")
    p.add_argument("method", help="HTTP method, e.g. GET/POST/PATCH")
    p.add_argument("path", help="Path after /workspaces/<slug>/, e.g. projects/")
    p.add_argument("--data", help="JSON request body")
    p.set_defaults(func=cmd_api)

    cfg_parser = sub.add_parser("config", help="Manage local CLI configuration")
    cfg_sub = cfg_parser.add_subparsers(dest="config_command", required=True)
    cs = cfg_sub.add_parser("show", help="Show current config (tokens masked)")
    cs.set_defaults(func=cmd_config_show)
    cse = cfg_sub.add_parser("set", help="Set a config value")
    cse.add_argument("key")
    cse.add_argument("value")
    cse.set_defaults(func=cmd_config_set)
    cst = cfg_sub.add_parser("set-token", help="Store an API token for a workspace (0600 file)")
    cst.add_argument("workspace")
    cst.add_argument("token", nargs="?", help="Token; omit to enter via hidden prompt")
    cst.set_defaults(func=cmd_config_set_token)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        cfg = Config.load(
            {
                "base_url": args.base_url,
                "endpoint_mode": args.endpoint_mode,
                "default_workspace": args.workspace,
                "debug": args.debug or None,
                "timeout": args.timeout,
            }
        )
    except ConfigError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    try:
        return args.func(cfg, args)
    except (ConfigError, ResolveError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except ApiError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:  # pragma: no cover - piping to head, etc.
        return 0


if __name__ == "__main__":
    sys.exit(main())
