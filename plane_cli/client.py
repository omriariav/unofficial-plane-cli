"""HTTP client for the Plane REST API, with the issues/work-items compat layer.

Plane's self-hosted v1.3.x line exposes issue collections under
``.../projects/{id}/issues/``. Newer Plane builds (and Plane Cloud) renamed
the resource to ``.../projects/{id}/work-items/`` and 404 the old path. This
client hides that difference:

* ``endpoint_mode="issues"``      -> always use ``issues``
* ``endpoint_mode="work-items"``  -> always use ``work-items``
* ``endpoint_mode="auto"``        -> probe ``issues`` first, fall back to
  ``work-items`` on a 404, and cache whichever answered.

All errors are surfaced as :class:`ApiError` with the token scrubbed from any
message, URL, or header dump.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Optional

from .config import Config
from .redact import mask_token, redact, redact_headers


class ApiError(Exception):
    """An HTTP or transport error from the Plane API (message is redaction-safe)."""

    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


class PlaneClient:
    def __init__(self, config: Config, workspace_slug: Optional[str], *, opener=None):
        self.config = config
        self.workspace = workspace_slug
        # workspace_slug may be None for workspace-discovery calls, which are not
        # scoped to a single workspace; fall back to any available token.
        self.token = config.token_for(workspace_slug) if workspace_slug else config.any_token()
        self._secrets = config.known_secrets()
        # Allow tests to inject a urllib opener; default uses the module opener.
        self._urlopen = opener or urllib.request.urlopen
        # Cached resource name once auto-detection has run for this client.
        self._resolved_resource: Optional[str] = (
            None if config.endpoint_mode == "auto" else config.endpoint_mode
        )

    # -- low level -------------------------------------------------------
    def _with_query(self, url: str, params: Optional[dict]) -> str:
        if params:
            query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
            if query:
                url = f"{url}?{query}"
        return url

    def _url(self, path: str, params: Optional[dict] = None) -> str:
        """URL for a workspace-scoped resource. Requires a bound workspace."""
        if not self.workspace:
            raise ApiError("this operation requires a workspace (pass -w/--workspace)")
        url = f"{self.config.base_url}/workspaces/{self.workspace}/{path.lstrip('/')}"
        return self._with_query(url, params)

    def _url_root(self, path: str, params: Optional[dict] = None) -> str:
        """URL relative to the API base, without the /workspaces/<slug>/ prefix."""
        url = f"{self.config.base_url}/{path.lstrip('/')}"
        return self._with_query(url, params)

    def _debug(self, msg: str) -> None:
        if self.config.debug:
            import sys

            print(redact(msg, self._secrets), file=sys.stderr)

    def request(
        self,
        method: str,
        path: str,
        data: Optional[dict] = None,
        params: Optional[dict] = None,
    ) -> Any:
        """Perform a workspace-scoped request; return parsed JSON (or None)."""
        return self._send(method, self._url(path, params), data)

    def request_root(
        self,
        method: str,
        path: str,
        data: Optional[dict] = None,
        params: Optional[dict] = None,
    ) -> Any:
        """Perform a request relative to the API base (no workspace prefix)."""
        return self._send(method, self._url_root(path, params), data)

    def _send(self, method: str, url: str, data: Optional[dict] = None) -> Any:
        body = json.dumps(data).encode() if data is not None else None
        headers = {
            "X-Api-Key": self.token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        self._debug(
            f"--> {method} {url}\n    headers={redact_headers(headers, self._secrets)}\n"
            f"    token={mask_token(self.token)}"
            + (f"\n    body={redact(json.dumps(data), self._secrets)}" if data is not None else "")
        )
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with self._urlopen(req, timeout=self.config.timeout) as resp:
                raw = resp.read()
                status = resp.getcode()
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:800]
            except Exception:  # pragma: no cover - defensive
                pass
            msg = redact(f"HTTP {exc.code} for {method} {url}: {detail}", self._secrets)
            raise ApiError(msg, status=exc.code) from None
        except urllib.error.URLError as exc:
            raise ApiError(
                redact(f"could not reach Plane at {url}: {exc.reason}", self._secrets)
            ) from None
        self._debug(f"<-- {status} ({len(raw)} bytes)")
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw.decode("utf-8", "replace")

    @staticmethod
    def rows(result: Any) -> list:
        """Normalize a Plane list response (paginated dict or bare list)."""
        if isinstance(result, dict) and "results" in result:
            return result["results"]
        return result if isinstance(result, list) else []

    def _get_all(self, path: str, params: Optional[dict] = None) -> list:
        """GET a collection, following Plane's cursor pagination to completion.

        Plane paginates with ``next_page_results``/``next_cursor`` on the
        response envelope. When those keys are absent (bare list, or a build
        that returns everything in one page), this returns the single page — so
        it is backward-compatible with non-paginated responses.
        """
        merged = {"per_page": 100}
        merged.update(params or {})
        items: list = []
        seen_cursors = set()
        while True:
            resp = self.request("GET", path, params=merged)
            items.extend(self.rows(resp))
            if not isinstance(resp, dict) or not resp.get("next_page_results"):
                break
            cursor = resp.get("next_cursor")
            if not cursor or cursor in seen_cursors:
                break  # no cursor or a repeat => stop rather than loop forever
            seen_cursors.add(cursor)
            merged = dict(merged, cursor=cursor)
        return items

    # -- compat resolution ----------------------------------------------
    def resolve_resource(self, project_id: str) -> str:
        """Return the working issue-resource name ('issues' or 'work-items').

        In auto mode this probes the collection endpoint once per client and
        caches the answer. A 404 on ``issues`` triggers the ``work-items``
        fallback; any other status is treated as authoritative for ``issues``.
        """
        if self._resolved_resource is not None:
            return self._resolved_resource
        for candidate in ("issues", "work-items"):
            try:
                self.request("GET", f"projects/{project_id}/{candidate}/", params={"per_page": 1})
                self._resolved_resource = candidate
                self._debug(f"compat: resolved issue resource to '{candidate}'")
                return candidate
            except ApiError as exc:
                if exc.status == 404:
                    continue  # wrong resource name for this server; try the next
                raise
        raise ApiError(
            "could not resolve issue endpoint: both 'issues' and 'work-items' returned 404. "
            "Set --endpoint-mode explicitly if your Plane version uses a different path."
        )

    # -- resource helpers ------------------------------------------------
    def list_workspaces(self) -> list:
        """List workspaces visible to the token.

        Not workspace-scoped, so it does not go through ``request``. Plane
        builds have moved this route around, and some self-hosted versions do
        not allow API-token auth on any workspace-list route. Probe known
        shapes and return a clear compatibility error if none works.
        """
        failures = []
        statuses = []
        for candidate in ("users/me/workspaces/", "workspaces/me/", "workspaces/"):
            try:
                return self.rows(self.request_root("GET", candidate, params={"per_page": 100}))
            except ApiError as exc:
                failures.append(f"{candidate} -> HTTP {exc.status or 'transport'}")
                statuses.append(exc.status)
                if exc.status in (401, 403, 404):
                    continue  # route may be absent (404) or reject token auth (401/403); try next
                raise
        detail = "; ".join(failures)
        # If every route rejected the credentials (401/403) and none were merely
        # missing (404), this is a token problem, not an endpoint-compat problem —
        # switching to -w would fail the same way, so say so plainly.
        if statuses and all(s in (401, 403) for s in statuses):
            raise ApiError(
                f"workspace listing rejected the API token ({detail}). "
                "The token is missing, invalid, or lacks access — check PLANE_API_TOKEN.",
                status=statuses[-1],
            )
        raise ApiError(
            "could not list workspaces with API-token auth "
            f"({detail}). This Plane build may not expose workspace listing to API "
            "tokens; use a known workspace slug with -w."
        )

    def list_projects(self) -> list:
        return self._get_all("projects/")

    def list_states(self, project_id: str) -> list:
        return self.rows(self.request("GET", f"projects/{project_id}/states/", params={"per_page": 100}))

    def list_labels(self, project_id: str) -> list:
        return self.rows(self.request("GET", f"projects/{project_id}/labels/", params={"per_page": 100}))

    def list_issues(self, project_id: str, params: Optional[dict] = None) -> list:
        resource = self.resolve_resource(project_id)
        return self._get_all(f"projects/{project_id}/{resource}/", params)

    def get_issue(self, project_id: str, issue_id: str) -> Any:
        resource = self.resolve_resource(project_id)
        return self.request("GET", f"projects/{project_id}/{resource}/{issue_id}/")

    def create_issue(self, project_id: str, data: dict) -> Any:
        resource = self.resolve_resource(project_id)
        return self.request("POST", f"projects/{project_id}/{resource}/", data=data)

    def update_issue(self, project_id: str, issue_id: str, data: dict) -> Any:
        resource = self.resolve_resource(project_id)
        return self.request("PATCH", f"projects/{project_id}/{resource}/{issue_id}/", data=data)

    def list_comments(self, project_id: str, issue_id: str) -> list:
        resource = self.resolve_resource(project_id)
        return self.rows(
            self.request("GET", f"projects/{project_id}/{resource}/{issue_id}/comments/", params={"per_page": 100})
        )

    def create_comment(self, project_id: str, issue_id: str, comment_html: str) -> Any:
        resource = self.resolve_resource(project_id)
        return self.request(
            "POST",
            f"projects/{project_id}/{resource}/{issue_id}/comments/",
            data={"comment_html": comment_html},
        )
