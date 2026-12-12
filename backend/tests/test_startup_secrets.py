"""The server must refuse to start in production without strong secrets."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

from backend.config import MissingSecretError, Settings, check_secrets

ROOT = Path(__file__).resolve().parents[2]
STRONG = "x" * 40


def make(**values):
    base = dict(env="production", jwt_secret=STRONG, anthropic_api_key=STRONG,
                gemini_api_key=STRONG, vitallens_api_key="", data_keys="k1:" + STRONG)
    base.update(values)
    return Settings(_env_file=None, **base)


class StartupSecrets(unittest.TestCase):
    def test_strong_production_config_starts(self):
        check_secrets(make())  # no error

    def test_missing_or_short_secrets_are_refused(self):
        for field, value in [("jwt_secret", ""), ("jwt_secret", "q9z7tiny"),
                             ("jwt_secret", "change_me_to_a_long_random_string"),
                             ("anthropic_api_key", ""), ("gemini_api_key", "abc"),
                             ("vitallens_api_key", "too-short")]:
            with self.subTest(field=field, length=len(value)):
                with self.assertRaises(MissingSecretError) as ctx:
                    check_secrets(make(**{field: value}))
                self.assertIn(field.upper(), str(ctx.exception))
                if value:
                    self.assertNotIn(value, str(ctx.exception))

    def test_optional_vitallens_may_be_absent(self):
        check_secrets(make(vitallens_api_key=""))

    def test_required_list_is_configurable_but_jwt_always_required(self):
        check_secrets(make(anthropic_api_key="", required_secrets="GEMINI_API_KEY"))
        with self.assertRaises(MissingSecretError):
            check_secrets(make(jwt_secret="", required_secrets=""))

    def test_development_keeps_generated_fallback(self):
        s = Settings(_env_file=None, env="development", jwt_secret="")
        self.assertTrue(s.is_development)
        self.assertFalse(Settings(_env_file=None, env="staging").is_development)

    def test_server_process_exits_without_printing_the_secret(self):
        weak = "weak-value-123"
        env = {k: v for k, v in os.environ.items() if not k.endswith(("_KEY", "SECRET"))}
        env.update(ENV="production", JWT_SECRET=weak, ANTHROPIC_API_KEY="", GEMINI_API_KEY="",
                   DATABASE_URL="sqlite:///:memory:", SEED_ON_START="false")
        out = subprocess.run([sys.executable, "-c", "import backend.main"], cwd="/", env={
            **env, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True, timeout=60)
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("Refusing to start", out.stderr)
        self.assertIn("JWT_SECRET", out.stderr)
        self.assertNotIn(weak, out.stderr + out.stdout)


if __name__ == "__main__":
    unittest.main()
