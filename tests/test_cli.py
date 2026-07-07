import io
import os
import unittest
from contextlib import redirect_stdout, redirect_stderr

from plane_cli.cli import main
from tests.mock_server import MockPlaneServer

TOKEN = "cli-secret-token-abc-987"
PROJECT_ID = "22222222-2222-2222-2222-222222222222"


def base_argv(base_url, *rest):
    return ["--base-url", base_url, "-w", "personal", *rest]


def full_project_route(method, path, headers, body):
    if path.endswith("/projects/") or "/projects/?" in path:
        return 200, {"results": [{"id": PROJECT_ID, "identifier": "MF", "name": "MetalForge"}]}
    if "/issues/" in path and method == "GET":
        return 200, {
            "results": [
                {"id": "i1", "sequence_id": 41, "priority": "high",
                 "state_detail": {"name": "Todo"}, "name": "Fix crash"},
                {"id": "i2", "sequence_id": 42, "priority": "low",
                 "state_detail": {"name": "Done"}, "name": "Polish UI"},
            ]
        }
    return 404, {"detail": "not found"}


class TestCli(unittest.TestCase):
    def setUp(self):
        os.environ["PLANE_API_TOKEN"] = TOKEN
        os.environ["PLANE_CLI_CONFIG"] = "/nonexistent/plane-cli-cli-test.json"

    def tearDown(self):
        os.environ.pop("PLANE_API_TOKEN", None)
        os.environ.pop("PLANE_CLI_CONFIG", None)

    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_workspaces_table(self):
        def route(method, path, headers, body):
            if "/workspaces/me/" in path:
                return 200, {"results": [
                    {"slug": "personal", "name": "Personal", "id": "w1"},
                    {"slug": "dev-velocity", "name": "Dev Velocity", "id": "w2"},
                ]}
            return 404, {"detail": "nf"}

        with MockPlaneServer(route) as srv:
            # No -w needed: workspace discovery is not workspace-scoped.
            code, out, _ = self._run(["--base-url", srv.base_url, "workspaces"])
        self.assertEqual(code, 0)
        self.assertIn("dev-velocity", out)
        self.assertIn("Personal", out)
        self.assertNotIn(TOKEN, out)

    def test_projects_table(self):
        with MockPlaneServer(full_project_route) as srv:
            code, out, _ = self._run(base_argv(srv.base_url, "projects"))
        self.assertEqual(code, 0)
        self.assertIn("MetalForge", out)
        self.assertIn("MF", out)
        self.assertNotIn(TOKEN, out)

    def test_list_filter_by_state(self):
        with MockPlaneServer(full_project_route) as srv:
            code, out, _ = self._run(base_argv(srv.base_url, "list", "MF", "--state-name", "Todo"))
        self.assertEqual(code, 0)
        self.assertIn("Fix crash", out)
        self.assertNotIn("Polish UI", out)

    def test_get_by_sequence_number(self):
        def route(method, path, headers, body):
            if path.endswith("/projects/") or "/projects/?" in path:
                return 200, {"results": [{"id": PROJECT_ID, "identifier": "MF", "name": "MetalForge"}]}
            if "/issues/i1/" in path:
                return 200, {"id": "i1", "sequence_id": 41, "name": "Fix crash"}
            if "/issues/" in path:
                return 200, {"results": [{"id": "i1", "sequence_id": 41, "name": "Fix crash"}]}
            return 404, {"detail": "nf"}

        with MockPlaneServer(route) as srv:
            code, out, _ = self._run(base_argv(srv.base_url, "get", "MF", "41"))
        self.assertEqual(code, 0)
        self.assertIn("Fix crash", out)

    def test_project_not_found_exit_2(self):
        with MockPlaneServer(full_project_route) as srv:
            code, _, err = self._run(base_argv(srv.base_url, "list", "NOPE"))
        self.assertEqual(code, 2)
        self.assertIn("project not found", err)

    def test_api_error_exit_1_and_redacted(self):
        def route(method, path, headers, body):
            return 500, {"detail": f"boom {TOKEN}"}

        with MockPlaneServer(route) as srv:
            code, _, err = self._run(base_argv(srv.base_url, "projects"))
        self.assertEqual(code, 1)
        self.assertNotIn(TOKEN, err)

    def test_missing_token_reports_cleanly(self):
        os.environ.pop("PLANE_API_TOKEN", None)
        with MockPlaneServer(full_project_route) as srv:
            code, _, err = self._run(base_argv(srv.base_url, "projects"))
        self.assertEqual(code, 2)
        self.assertIn("no API token", err)


if __name__ == "__main__":
    unittest.main()
