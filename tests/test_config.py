import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from plane_cli.config import Config, ConfigError


class ConfigTestBase(unittest.TestCase):
    def setUp(self):
        # Isolate from the developer's real environment and config file.
        self._saved_env = {k: v for k, v in os.environ.items() if k.startswith("PLANE")}
        for k in list(os.environ):
            if k.startswith("PLANE"):
                del os.environ[k]
        self._tmp = tempfile.TemporaryDirectory()
        self.cfg_path = Path(self._tmp.name) / "config.json"
        os.environ["PLANE_CLI_CONFIG"] = str(self.cfg_path)

    def tearDown(self):
        for k in list(os.environ):
            if k.startswith("PLANE"):
                del os.environ[k]
        os.environ.update(self._saved_env)
        self._tmp.cleanup()


class TestConfig(ConfigTestBase):
    def test_defaults(self):
        cfg = Config.load()
        self.assertTrue(cfg.base_url.endswith("/api/v1"))
        self.assertEqual(cfg.endpoint_mode, "auto")

    def test_env_overrides_and_alias(self):
        os.environ["PLANE_BASE_URL"] = "http://example/api/v1/"
        os.environ["PLANE_WORKSPACE"] = "dv"
        cfg = Config.load()
        self.assertEqual(cfg.base_url, "http://example/api/v1")  # trailing slash trimmed
        # built-in alias dv -> dev-velocity
        self.assertEqual(cfg.resolve_workspace(None), "dev-velocity")

    def test_cli_override_beats_env(self):
        os.environ["PLANE_ENDPOINT_MODE"] = "issues"
        cfg = Config.load({"endpoint_mode": "work-items"})
        self.assertEqual(cfg.endpoint_mode, "work-items")

    def test_invalid_endpoint_mode(self):
        with self.assertRaises(ConfigError):
            Config.load({"endpoint_mode": "bogus"})

    def test_token_resolution_order(self):
        cfg = Config.load()
        # No token anywhere -> error
        with self.assertRaises(ConfigError):
            cfg.token_for("personal")
        # PLANE_API_TOKEN is the generic fallback
        os.environ["PLANE_API_TOKEN"] = "generic-tok"
        self.assertEqual(cfg.token_for("personal"), "generic-tok")
        # Per-workspace env wins
        os.environ["PLANE_TOKEN_PERSONAL"] = "personal-tok"
        self.assertEqual(cfg.token_for("personal"), "personal-tok")

    def test_missing_workspace_raises(self):
        cfg = Config.load()
        with self.assertRaises(ConfigError):
            cfg.resolve_workspace(None)

    def test_public_dict_masks_tokens(self):
        cfg = Config.load()
        cfg.set_token("personal", "secret-token-value")
        public = cfg.to_public_dict()
        self.assertNotIn("secret-token-value", json.dumps(public))
        self.assertEqual(public["tokens"]["personal"], "***REDACTED***")

    def test_save_is_0600_and_roundtrips(self):
        cfg = Config.load()
        cfg.base_url = "http://saved/api/v1"
        cfg.set_token("personal", "tok-abc-123")
        path = cfg.save()
        mode = stat.S_IMODE(os.stat(path).st_mode)
        self.assertEqual(mode, 0o600)
        # Reload picks up file values and the stored token resolves.
        cfg2 = Config.load()
        self.assertEqual(cfg2.base_url, "http://saved/api/v1")
        self.assertEqual(cfg2.token_for("personal"), "tok-abc-123")


if __name__ == "__main__":
    unittest.main()
