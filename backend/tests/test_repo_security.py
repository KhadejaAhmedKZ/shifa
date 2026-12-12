"""Security plan items 29 and 30: the safety nets exist and stay switched on."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class RepoSecurity(unittest.TestCase):
    def test_ci_runs_all_three_scanners(self):
        wf = (ROOT / ".github/workflows/security.yml").read_text()
        for tool in ("gitleaks/gitleaks-action", "pip-audit", "npm audit"):
            self.assertIn(tool, wf)
        self.assertIn("fetch-depth: 0", wf)        # whole history scanned
        self.assertIn("pull_request", wf)
        self.assertIn("schedule", wf)

    def test_dependabot_watches_every_ecosystem(self):
        cfg = (ROOT / ".github/dependabot.yml").read_text()
        for eco in ("pip", "npm", "github-actions"):
            self.assertIn(f"package-ecosystem: {eco}", cfg)

    def test_security_policy_says_how_to_report(self):
        text = (ROOT / "SECURITY.md").read_text()
        self.assertIn("Report a vulnerability", text)
        self.assertIn("privately", text)
        self.assertNotIn("@gmail.com", text)  # no personal address published


if __name__ == "__main__":
    unittest.main()
