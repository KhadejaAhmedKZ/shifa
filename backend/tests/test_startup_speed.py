"""The free server sleeps when idle, so what runs before its first answer must stay small."""
import subprocess
import sys
import unittest

from backend.ai.lazy import LazyClient, preload
from backend.api.patient_routes import _DUMMY_HASH
from backend.utils.security import verify_and_upgrade


class StartupSpeedTests(unittest.TestCase):
    def test_ai_libraries_are_not_loaded_at_startup(self):
        code = "import sys, backend.main; print([m for m in ('anthropic', 'google.genai') if m in sys.modules])"
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.strip().splitlines()[-1], "[]", out.stderr[-500:])

    def test_client_is_built_once_on_first_use(self):
        built = []
        client = LazyClient(lambda: built.append(1) or "real")
        self.assertEqual(built, [])
        self.assertEqual(client.upper(), "REAL")
        preload(client, None)
        self.assertEqual(built, [1])

    def test_a_broken_client_does_not_stop_preload(self):
        def fail():
            raise RuntimeError("no")
        preload(LazyClient(fail))

    def test_dummy_hash_costs_the_same_as_a_real_one(self):
        ok, new_hash = verify_and_upgrade("timing-equaliser-not-a-real-password", _DUMMY_HASH)
        self.assertTrue(ok)
        self.assertIsNone(new_hash)  # otherwise the hashing settings changed: make a new one


if __name__ == "__main__":
    unittest.main()
