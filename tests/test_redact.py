import unittest

from plane_cli.redact import mask_token, redact, redact_headers


class TestRedact(unittest.TestCase):
    def test_mask_token_never_shows_value(self):
        secret = "plane_abcdef1234567890"
        masked = mask_token(secret)
        self.assertNotIn(secret, masked)
        self.assertIn("len=", masked)

    def test_mask_token_none(self):
        self.assertEqual(mask_token(None), "<none>")
        self.assertEqual(mask_token(""), "<none>")

    def test_redact_removes_known_secret(self):
        secret = "supersecrettoken42"
        text = f"Authorization failed with key {secret} for user"
        out = redact(text, [secret])
        self.assertNotIn(secret, out)
        self.assertIn("REDACTED", out)

    def test_redact_ignores_short_secrets(self):
        # A 3-char "secret" must not blank out the whole document.
        out = redact("the cat sat", ["cat"])
        self.assertEqual(out, "the cat sat")

    def test_redact_patterns_without_known_secret(self):
        text = 'error: {"api_key": "zzzTOKENzzz", "token=abc123"}'
        out = redact(text, [])
        self.assertNotIn("zzzTOKENzzz", out)
        self.assertNotIn("abc123", out)

    def test_redact_headers_masks_sensitive(self):
        headers = {"X-Api-Key": "secretvalue123", "Accept": "application/json"}
        safe = redact_headers(headers, ["secretvalue123"])
        self.assertNotIn("secretvalue123", str(safe))
        self.assertEqual(safe["Accept"], "application/json")


if __name__ == "__main__":
    unittest.main()
