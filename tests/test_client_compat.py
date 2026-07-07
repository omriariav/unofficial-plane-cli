import os
import unittest

from plane_cli.client import ApiError, PlaneClient
from plane_cli.config import Config
from tests.mock_server import MockPlaneServer

PROJECT_ID = "11111111-1111-1111-1111-111111111111"
TOKEN = "test-secret-token-value-xyz"


def make_config(base_url, endpoint_mode="auto", debug=False):
    os.environ["PLANE_API_TOKEN"] = TOKEN
    os.environ["PLANE_CLI_CONFIG"] = "/nonexistent/plane-cli-test-config.json"
    return Config.load({"base_url": base_url, "endpoint_mode": endpoint_mode, "debug": debug or None})


class TestCompat(unittest.TestCase):
    def tearDown(self):
        os.environ.pop("PLANE_API_TOKEN", None)

    def test_auto_falls_back_to_work_items_on_404(self):
        """Old path 404s -> client resolves to work-items and uses it thereafter."""

        def route(method, path, headers, body):
            if "/issues/" in path:
                return 404, {"detail": "Not found."}
            if "/work-items/" in path:
                return 200, {"results": [{"id": "i1", "sequence_id": 7, "name": "hi"}]}
            return 404, {"detail": "nope"}

        with MockPlaneServer(route) as srv:
            cfg = make_config(srv.base_url, "auto")
            client = PlaneClient(cfg, "personal")
            issues = client.list_issues(PROJECT_ID)
            self.assertEqual(issues[0]["sequence_id"], 7)
            # Resource is cached; a second call must not re-probe issues.
            client.list_issues(PROJECT_ID)
            issue_probes = [r for r in srv.requests if "/issues/" in r["path"]]
            self.assertEqual(len(issue_probes), 1, "should probe /issues/ exactly once")

    def test_auto_uses_issues_when_available(self):
        def route(method, path, headers, body):
            if "/issues/" in path:
                return 200, {"results": [{"id": "i1", "sequence_id": 1, "name": "old"}]}
            return 404, {"detail": "should not be called"}

        with MockPlaneServer(route) as srv:
            cfg = make_config(srv.base_url, "auto")
            client = PlaneClient(cfg, "personal")
            client.list_issues(PROJECT_ID)
            self.assertFalse(any("/work-items/" in r["path"] for r in srv.requests))

    def test_forced_mode_skips_probe(self):
        def route(method, path, headers, body):
            return 200, {"results": []}

        with MockPlaneServer(route) as srv:
            cfg = make_config(srv.base_url, "work-items")
            client = PlaneClient(cfg, "personal")
            client.list_issues(PROJECT_ID)
            self.assertTrue(all("/work-items/" in r["path"] for r in srv.requests))

    def test_api_key_header_sent(self):
        def route(method, path, headers, body):
            return 200, {"results": []}

        with MockPlaneServer(route) as srv:
            cfg = make_config(srv.base_url, "issues")
            client = PlaneClient(cfg, "personal")
            client.list_projects()
            self.assertEqual(srv.requests[0]["headers"].get("X-Api-Key"), TOKEN)

    def test_error_message_redacts_token(self):
        def route(method, path, headers, body):
            # Echo the token back in the error body to prove redaction works.
            return 401, {"detail": f"invalid key {TOKEN}"}

        with MockPlaneServer(route) as srv:
            cfg = make_config(srv.base_url, "issues")
            client = PlaneClient(cfg, "personal")
            with self.assertRaises(ApiError) as ctx:
                client.list_projects()
            self.assertNotIn(TOKEN, str(ctx.exception))
            self.assertEqual(ctx.exception.status, 401)

    def test_list_workspaces_prefers_me_endpoint(self):
        def route(method, path, headers, body):
            if "/users/me/workspaces/" in path:
                return 200, {"results": [{"slug": "personal", "name": "Personal", "id": "w1"}]}
            if "/workspaces/me/" in path or path.rstrip("?").endswith("/workspaces/") or "/workspaces/?" in path:
                return 200, {"results": [{"slug": "should-not-be-used", "name": "x", "id": "w2"}]}
            return 404, {"detail": "nf"}

        with MockPlaneServer(route) as srv:
            cfg = make_config(srv.base_url, "auto")
            client = PlaneClient(cfg, None)
            workspaces = client.list_workspaces()
            self.assertEqual(workspaces[0]["slug"], "personal")

    def test_list_workspaces_falls_back_to_root(self):
        def route(method, path, headers, body):
            if "/users/me/workspaces/" in path:
                return 404, {"detail": "nf"}
            if "/workspaces/me/" in path:
                return 404, {"detail": "nf"}
            if path.rstrip("?").endswith("/workspaces/") or "/workspaces/?" in path:
                return 200, {"results": [{"slug": "cloud-ws", "name": "Cloud", "id": "w9"}]}
            return 404, {"detail": "nf"}

        with MockPlaneServer(route) as srv:
            cfg = make_config(srv.base_url, "auto")
            client = PlaneClient(cfg, None)
            workspaces = client.list_workspaces()
            self.assertEqual(workspaces[0]["slug"], "cloud-ws")

    def test_list_workspaces_mixed_404_401_reports_compat_gap(self):
        # Some routes missing (404) and one rejecting auth (401): a known slug via
        # -w may still work, so keep the compatibility guidance.
        def route(method, path, headers, body):
            if "/users/me/workspaces/" in path:
                return 404, {"detail": "nf"}
            if "/workspaces/me/" in path:
                return 401, {"detail": "Authentication credentials were not provided."}
            if path.rstrip("?").endswith("/workspaces/") or "/workspaces/?" in path:
                return 404, {"detail": "nf"}
            return 404, {"detail": "nf"}

        with MockPlaneServer(route) as srv:
            cfg = make_config(srv.base_url, "auto")
            client = PlaneClient(cfg, None)
            with self.assertRaises(ApiError) as ctx:
                client.list_workspaces()
            self.assertIn("known workspace slug", str(ctx.exception))

    def test_list_workspaces_all_auth_failures_reports_token_error(self):
        # Every route rejects the credentials (401/403): this is a token problem,
        # not an endpoint-compat problem — switching to -w would not help.
        def route(method, path, headers, body):
            if "/users/me/workspaces/" in path:
                return 403, {"detail": "Given API token is not valid"}
            if "/workspaces/me/" in path:
                return 401, {"detail": "Given API token is not valid"}
            if path.rstrip("?").endswith("/workspaces/") or "/workspaces/?" in path:
                return 403, {"detail": "Given API token is not valid"}
            return 403, {"detail": "nf"}

        with MockPlaneServer(route) as srv:
            cfg = make_config(srv.base_url, "auto")
            client = PlaneClient(cfg, None)
            with self.assertRaises(ApiError) as ctx:
                client.list_workspaces()
            msg = str(ctx.exception)
            self.assertIn("rejected the API token", msg)
            self.assertNotIn("known workspace slug", msg)

    def test_list_issues_follows_cursor_pagination(self):
        def route(method, path, headers, body):
            # First page advertises more; second page ends the run.
            if "cursor=PAGE2" in path:
                return 200, {"results": [{"id": "i2", "sequence_id": 2, "name": "b"}],
                             "next_page_results": False, "next_cursor": None}
            if "/issues/" in path:
                return 200, {"results": [{"id": "i1", "sequence_id": 1, "name": "a"}],
                             "next_page_results": True, "next_cursor": "PAGE2"}
            return 404, {"detail": "nf"}

        with MockPlaneServer(route) as srv:
            cfg = make_config(srv.base_url, "issues")
            client = PlaneClient(cfg, "personal")
            issues = client.list_issues(PROJECT_ID)
            self.assertEqual([i["sequence_id"] for i in issues], [1, 2])
            self.assertTrue(any("cursor=PAGE2" in r["path"] for r in srv.requests))

    def test_create_uses_resolved_resource(self):
        created = {}

        def route(method, path, headers, body):
            if method == "POST" and "/work-items/" in path:
                created["body"] = body
                return 201, {"id": "new", "sequence_id": 99, **(body or {})}
            if "/issues/" in path:
                return 404, {"detail": "nf"}
            if "/work-items/" in path:
                return 200, {"results": []}
            return 404, {"detail": "nf"}

        with MockPlaneServer(route) as srv:
            cfg = make_config(srv.base_url, "auto")
            client = PlaneClient(cfg, "personal")
            result = client.create_issue(PROJECT_ID, {"name": "Made by test"})
            self.assertEqual(result["sequence_id"], 99)
            self.assertEqual(created["body"]["name"], "Made by test")


if __name__ == "__main__":
    unittest.main()
