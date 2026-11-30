import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import app as attendance_app


CREDENTIALS = {
    "SECRET_KEY": "unit-test-secret-key",
    "ADMIN_USER": "admin",
    "ADMIN_PASSWORD": "correct-horse",
}

ROOT = Path(__file__).resolve().parents[1]


class PasswordToggleMarkupTests(unittest.TestCase):
    def setUp(self):
        self.client = attendance_app.app.test_client()
        self.env = patch.dict(os.environ, CREDENTIALS)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_login_page_exposes_an_accessible_password_toggle(self):
        html = self.client.get("/admin/login").get_data(as_text=True)

        self.assertIn('id="passwordToggle"', html)
        self.assertIn('type="button"', html)
        self.assertIn('aria-controls="password"', html)
        self.assertIn('aria-pressed="false"', html)
        self.assertIn(">Show</button>", html)
        self.assertIn('class="password-field"', html)
        self.assertIn("admin.js", html)


class PasswordToggleBehaviorTests(unittest.TestCase):
    def test_handler_toggles_visibility_and_restores_the_caret(self):
        result = subprocess.run(
            ["node", str(ROOT / "tests" / "password_toggle_harness.js")],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "OK")


if __name__ == "__main__":
    unittest.main()
