"""Security plan item 27: security headers and an exact CORS allowlist."""
import json
import os
import tempfile
import unittest
from pathlib import Path

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_db.name}")
os.environ.setdefault("SEED_ON_START", "false")

from fastapi.testclient import TestClient  # noqa: E402

from backend.config import cors_origins, cors_problems  # noqa: E402
from backend.main import app  # noqa: E402

client = TestClient(app, base_url="https://testserver")
ROOT = Path(__file__).resolve().parents[2]


class ApiHeaders(unittest.TestCase):
    def test_every_response_has_them(self):
        for r in (client.get("/"), client.get("/auth/sessions"), client.post("/patients/login", json={})):
            self.assertEqual(r.headers["x-content-type-options"], "nosniff")
            self.assertIn("frame-ancestors 'none'", r.headers["content-security-policy"])
            self.assertIn("default-src 'none'", r.headers["content-security-policy"])
            self.assertEqual(r.headers["referrer-policy"], "no-referrer")
            self.assertEqual(r.headers["x-frame-options"], "DENY")


class Cors(unittest.TestCase):
    def test_wildcard_refused(self):
        self.assertEqual(cors_origins("*"), [])
        self.assertEqual(cors_origins("https://a.example, https://*.evil.example"), ["https://a.example"])
        self.assertTrue(cors_problems("*"))
        self.assertFalse(cors_problems("https://khadejaahmedkz.github.io"))

    def test_only_listed_site_gets_cors(self):
        ok = client.options("/patients/login", headers={
            "Origin": "https://khadejaahmedkz.github.io", "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type"})
        self.assertEqual(ok.headers.get("access-control-allow-origin"), "https://khadejaahmedkz.github.io")
        bad = client.options("/patients/login", headers={
            "Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        self.assertNotIn("access-control-allow-origin", bad.headers)
        self.assertNotEqual(bad.headers.get("access-control-allow-origin"), "*")


class FrontendHeaders(unittest.TestCase):
    def test_vercel_sends_csp_and_others(self):
        cfg = json.loads((ROOT / "vercel.json").read_text())
        h = {x["key"]: x["value"] for x in cfg["headers"][0]["headers"]}
        self.assertEqual(cfg["headers"][0]["source"], "/(.*)")
        self.assertIn("frame-ancestors 'none'", h["Content-Security-Policy"])
        self.assertIn("object-src 'none'", h["Content-Security-Policy"])
        self.assertNotIn("'unsafe-eval'", h["Content-Security-Policy"])
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        self.assertIn("Referrer-Policy", h)


if __name__ == "__main__":
    unittest.main()
