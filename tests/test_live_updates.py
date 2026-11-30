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


class FakeCursor:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.sql = None
        self.params = None

    def execute(self, sql, params=None):
        self.sql = sql
        self.params = params

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else (0,)

    def close(self):
        pass


class FakeConnection:
    def __init__(self, rows=()):
        self.cursor_obj = FakeCursor(rows)
        self.closed = False

    def cursor(self, **kwargs):
        return self.cursor_obj

    def close(self):
        self.closed = True


class LiveAggregationTests(unittest.TestCase):
    def test_fetch_new_submissions_uses_id_cursor_and_returns_dicts(self):
        rows = [
            {
                "id": 8,
                "zone": "Ashanti Zone A",
                "region": "Kumasi South",
                "division": "Kumasi South div",
                "institution_name": "Kumasi South Technical College",
                "submitted_at": "2026-11-30 09:00:00",
            }
        ]
        connection = FakeConnection(rows)

        with patch.object(attendance_app, "get_connection", return_value=connection):
            result = attendance_app.fetch_new_submissions(7, limit=25)

        self.assertEqual(result, rows)
        self.assertIn("WHERE id > %s", connection.cursor_obj.sql)
        self.assertIn("ORDER BY id ASC LIMIT %s", connection.cursor_obj.sql)
        self.assertEqual(connection.cursor_obj.params, (7, 25))
        self.assertTrue(connection.closed)

    def test_fetch_latest_id_returns_zero_for_an_empty_table(self):
        connection = FakeConnection([(0,)])

        with patch.object(attendance_app, "get_connection", return_value=connection):
            self.assertEqual(attendance_app.fetch_latest_id(), 0)

        self.assertIn("MAX(id)", connection.cursor_obj.sql)

    def test_fetch_latest_id_fails_safely_when_database_is_down(self):
        with patch.object(
            attendance_app, "get_connection", side_effect=RuntimeError("offline")
        ):
            self.assertEqual(attendance_app.fetch_latest_id(), 0)


class LiveEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = attendance_app.app.test_client()
        self.env = patch.dict(os.environ, CREDENTIALS)
        self.env.start()
        self.addCleanup(self.env.stop)

    def sign_in(self):
        self.client.post(
            "/admin/login",
            data={"username": "admin", "password": "correct-horse"},
        )

    def test_endpoint_requires_admin_and_returns_json_not_a_redirect(self):
        response = self.client.get("/admin/api/submissions?since=0")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.mimetype, "application/json")
        self.assertFalse(response.get_json()["ok"])

    def test_endpoint_returns_only_the_requested_payload(self):
        self.sign_in()
        items = [{"id": 8, "division": "Kumasi South div"}]

        with patch.object(
            attendance_app, "fetch_new_submissions", return_value=items
        ) as fetch, patch.object(
            attendance_app, "fetch_latest_id", return_value=8
        ):
            response = self.client.get("/admin/api/submissions?since=7")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(), {"ok": True, "items": items, "latest_id": 8}
        )
        fetch.assert_called_once_with(7)

    def test_endpoint_defaults_to_zero_and_rejects_bad_cursors(self):
        self.sign_in()
        with patch.object(
            attendance_app, "fetch_new_submissions", return_value=[]
        ) as fetch, patch.object(attendance_app, "fetch_latest_id", return_value=11):
            default = self.client.get("/admin/api/submissions")
            bad = self.client.get("/admin/api/submissions?since=abc")
            negative = self.client.get("/admin/api/submissions?since=-2")

        self.assertEqual(default.status_code, 200)
        fetch.assert_called_once_with(0)
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(negative.status_code, 400)
        self.assertFalse(bad.get_json()["ok"])

    def test_endpoint_hides_database_failures(self):
        self.sign_in()
        with patch.object(
            attendance_app,
            "fetch_new_submissions",
            side_effect=RuntimeError("offline"),
        ):
            response = self.client.get("/admin/api/submissions?since=0")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.mimetype, "application/json")
        self.assertFalse(response.get_json()["ok"])


class LiveMarkupTests(unittest.TestCase):
    def setUp(self):
        self.client = attendance_app.app.test_client()
        self.env = patch.dict(os.environ, CREDENTIALS)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client.post(
            "/admin/login",
            data={"username": "admin", "password": "correct-horse"},
        )

    def render_tab(self, tab):
        if tab == "reports":
            data_patch = patch.object(
                attendance_app, "fetch_reports", return_value=[]
            )
        elif tab == "defaulters":
            data_patch = patch.object(
                attendance_app, "fetch_submitted_pairs", return_value=set()
            )
        else:
            data_patch = patch.object(
                attendance_app, "fetch_reports_for_date", return_value=[]
            )
        with data_patch, patch.object(attendance_app, "fetch_latest_id", return_value=42):
            return self.client.get(f"/admin?tab={tab}").get_data(as_text=True)

    def test_every_admin_tab_carries_a_polling_baseline(self):
        for tab in ("reports", "defaulters", "breakdown", "zonal", "institutions"):
            with self.subTest(tab=tab):
                html = self.render_tab(tab)
                self.assertIn('id="adminContent"', html)
                self.assertIn('data-latest-id="42"', html)
                self.assertIn("admin.js", html)


class LiveAssetTests(unittest.TestCase):
    def test_styles_include_a_print_safe_animated_toast(self):
        css = (ROOT / "static" / "admin.css").read_text(encoding="utf-8")

        self.assertIn(".admin-toast", css)
        self.assertIn("@keyframes admin-toast-in", css)
        self.assertRegex(
            css, r"@media print\s*\{[\s\S]*?\.admin-toast\s*\{\s*display:\s*none"
        )
        self.assertRegex(
            css,
            r"@media \(max-width: 40rem\)\s*\{[\s\S]*?\.admin-toast\s*\{",
        )

    def test_real_script_shows_a_toast_and_swaps_the_panel_without_reloading(self):
        result = subprocess.run(
            ["node", str(ROOT / "tests" / "live_updates_harness.js")],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "OK")


if __name__ == "__main__":
    unittest.main()
