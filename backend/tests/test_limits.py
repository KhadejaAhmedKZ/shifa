"""Security plan item 26: rate limits on every route, maximum request size."""
import os
import tempfile
import time
import unittest
from unittest import mock

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_db.name}")
os.environ.setdefault("SEED_ON_START", "false")

from fastapi.testclient import TestClient  # noqa: E402

from backend.config import settings  # noqa: E402
from backend.database import init_db  # noqa: E402
from backend.main import app  # noqa: E402
from backend.utils import limits  # noqa: E402

init_db()
PW = "a long quiet afternoon"
client = TestClient(app, base_url="https://testserver")


class Limits(unittest.TestCase):
    def setUp(self):
        limits.reset()
        self.on = mock.patch.object(settings, "rate_limits_enabled", True)
        self.on.start()

    def tearDown(self):
        self.on.stop()
        limits.reset()

    def test_every_route_60_per_minute_per_person(self):
        email = f"rl.{time.time_ns()}@example.com"
        client.post("/patients/register", json={"name": "Rate Limit", "email": email, "password": PW, "consent": True})
        token = client.post("/patients/login", json={"email": email, "password": PW}).json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}
        codes = [client.get("/auth/sessions", headers=h).status_code for _ in range(61)]
        self.assertTrue(all(c == 200 for c in codes[:58]), codes)
        r = client.get("/auth/sessions", headers=h)
        self.assertEqual(r.status_code, 429)
        self.assertIn("retry-after", {k.lower() for k in r.headers})

    def test_signin_is_stricter(self):
        body = {"email": "nobody@example.com", "password": "wrong password here"}
        with mock.patch.object(settings, "login_ip_max_failures", 1000), \
                mock.patch.object(settings, "login_max_failures", 1000):
            replies = [client.post("/patients/login", json={**body, "email": f"n{i}@example.com"}) for i in range(11)]
        self.assertNotIn(429, [r.status_code for r in replies[:10]])
        self.assertEqual(replies[10].status_code, 429)
        self.assertIn("Too many requests", replies[10].json()["detail"])

    def test_password_reset_is_stricter(self):
        codes = [client.post("/auth/password-reset/request", json={"email": f"x{i}@example.com"}).status_code
                 for i in range(6)]
        self.assertEqual(codes[-1], 429)

    def test_every_route_is_covered(self):
        """No route is exempt except the camera proxy, which has its own limit."""
        from fastapi.routing import APIRoute

        exempt = [r.path for r in app.routes if isinstance(r, APIRoute) and r.path.startswith(limits.OWN_LIMIT)]
        self.assertTrue(all(p.startswith("/checkin/vitallens/") for p in exempt))


class MaxSize(unittest.TestCase):
    def test_large_json_refused(self):
        big = "x" * (1024 * 1024 + 10)
        r = client.post("/patients/login", json={"email": "a@example.com", "password": big})
        self.assertEqual(r.status_code, 413)

    def test_streamed_body_counted_without_content_length(self):
        def chunks():
            for _ in range(20):
                yield b"x" * 100_000

        r = client.post("/patients/login", content=chunks(), headers={"content-type": "application/json"})
        self.assertEqual(r.status_code, 413)

    def test_upload_routes_get_bigger_limit(self):
        self.assertEqual(limits.max_body("/chat/image") // (1024 * 1024), 8)
        self.assertEqual(limits.max_body("/api/checkin/vitallens/file"), 16 * 1024 * 1024)
        self.assertEqual(limits.max_body("/patients/login"), 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
