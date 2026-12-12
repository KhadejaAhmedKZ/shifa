"""Secret hygiene: no real keys in tracked files, and env files stay ignored.

Runs without gitleaks, so it also protects machines without the pre-commit hook.
"""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PATTERNS = {
    "anthropic key": r"sk-ant-[A-Za-z0-9_-]{20,}",
    "google key": r"AIza[0-9A-Za-z_-]{35}",
    "openai key": r"sk-[A-Za-z0-9]{32,}",
    "github token": r"gh[pousr]_[A-Za-z0-9]{30,}",
    "aws key": r"AKIA[0-9A-Z]{16}",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
}


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


@unittest.skipUnless((ROOT / ".git").exists(), "not a git checkout")
class SecretHygiene(unittest.TestCase):
    def test_no_key_patterns_in_tracked_files(self):
        found = []
        for name in git("ls-files").stdout.splitlines():
            path = ROOT / name
            if not path.is_file() or path.stat().st_size > 2_000_000:
                continue
            try:
                text = path.read_text(errors="ignore")
            except OSError:
                continue
            for label, pattern in PATTERNS.items():
                if re.search(pattern, text):
                    found.append(f"{name}: {label}")  # never print the value
        self.assertEqual(found, [])

    def test_env_files_are_ignored_and_untracked(self):
        for name in (".env", "frontend/.env", "backend/.env", ".env.production"):
            self.assertEqual(git("check-ignore", "-q", name).returncode, 0, f"{name} is not ignored")
        tracked = [f for f in git("ls-files").stdout.splitlines()
                   if re.search(r"(^|/)\.env(\.|$)", f) and not f.endswith(".env.example")]
        self.assertEqual(tracked, [])

    def test_examples_hold_placeholders_only(self):
        for name in (".env.example", "frontend/.env.example"):
            text = (ROOT / name).read_text()
            for label, pattern in PATTERNS.items():
                self.assertIsNone(re.search(pattern, text), f"{name} has a real-looking {label}")


if __name__ == "__main__":
    unittest.main()
