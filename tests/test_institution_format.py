import csv
import io
import os
import unittest
from unittest.mock import patch

import app as attendance_app


CREDENTIALS = {
    "SECRET_KEY": "unit-test-secret-key",
    "ADMIN_USER": "admin",
    "ADMIN_PASSWORD": "correct-horse",
}

RAW_ROW = {
    "id": 7,
    "zone": "Greater Accra Zone",
    "region": "Kasoa",
    "division": "Weija",
    "institution_name": "UNIVERSITY OF GHANA  LEGON",
    "reporting_date": "2026-11-29",
    "submitted_at": "2026-11-26 18:00:00",
    "total_pastors": 3,
    "workers_brothers": 5,
    "workers_sisters": 3,
    "campus_brothers": 0,
    "campus_sisters": 0,
    "children_boys": 6,
    "children_girls": 7,
    "online_male": 1,
    "online_female": 2,
}

FORMATTED = "University Of Ghana Legon"


class FakeCursor:
    def __init__(self, rows, latest=0):
        self.rows = rows
        self.latest = latest

    def execute(self, sql, params=None):
        self.sql = sql
        self.params = params

    def fetchall(self):
        return [dict(row) for row in self.rows]

    def fetchone(self):
        return (self.latest,)

    def close(self):
        pass


class FakeConnection:
    def __init__(self, rows, latest=0):
        self.rows = rows
        self.latest = latest

    def cursor(self, dictionary=False):
        return FakeCursor(self.rows, self.latest)

    def close(self):
        pass


class InstitutionNameFormatTests(unittest.TestCase):
    def test_title_cases_each_word_and_collapses_spaces(self):
        self.assertEqual(
            attendance_app.format_institution_name("UNIVERSITY OF GHANA  LEGON"),
            FORMATTED,
        )
        self.assertEqual(
            attendance_app.format_institution_name("alpha university"),
            "Alpha University",
        )

    def test_fetch_reports_formats_institution_name(self):
        with patch.object(attendance_app, "get_connection", return_value=FakeConnection([RAW_ROW])):
            rows = attendance_app.fetch_reports()

        self.assertEqual(rows[0]["institution_name"], FORMATTED)

    def test_fetch_reports_for_date_formats_institution_name(self):
        with patch.object(attendance_app, "get_connection", return_value=FakeConnection([RAW_ROW])):
            rows = attendance_app.fetch_reports_for_date("2026-11-29")

        self.assertEqual(rows[0]["institution_name"], FORMATTED)

    def test_fetch_new_submissions_formats_institution_name(self):
        with patch.object(attendance_app, "get_connection", return_value=FakeConnection([RAW_ROW])):
            items = attendance_app.fetch_new_submissions(0)

        self.assertEqual(items[0]["institution_name"], FORMATTED)

    def test_build_breakdown_shows_formatted_institution(self):
        breakdown = attendance_app.build_breakdown([dict(RAW_ROW)])

        division = breakdown["zones"][0]["regions"][0]["divisions"][0]
        self.assertEqual(division["institution"], FORMATTED)

    def test_build_institution_breakdown_shows_formatted_name(self):
        report = attendance_app.build_institution_breakdown([dict(RAW_ROW)])

        self.assertEqual(report["institutions"][0]["name"], FORMATTED)


class InstitutionFormatRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = attendance_app.app.test_client()
        self.env = patch.dict(os.environ, CREDENTIALS)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client.post(
            "/admin/login",
            data={"username": "admin", "password": "correct-horse"},
        )

    def patched_connection(self):
        return patch.object(
            attendance_app, "get_connection", return_value=FakeConnection([RAW_ROW], latest=7)
        )

    def test_reports_table_renders_formatted_name(self):
        with self.patched_connection():
            html = self.client.get("/admin").get_data(as_text=True)

        self.assertIn(FORMATTED, html)
        self.assertNotIn("UNIVERSITY OF GHANA", html)

    def test_csv_export_renders_formatted_name(self):
        with self.patched_connection():
            response = self.client.get("/admin/export.csv")

        rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
        self.assertEqual(rows[1][3], FORMATTED)

    def test_live_endpoint_renders_formatted_name(self):
        with self.patched_connection():
            payload = self.client.get("/admin/api/submissions?since=0").get_json()

        self.assertEqual(payload["items"][0]["institution_name"], FORMATTED)

    def test_breakdown_tab_renders_formatted_name(self):
        with self.patched_connection():
            html = self.client.get("/admin?tab=breakdown").get_data(as_text=True)

        self.assertIn(FORMATTED, html)
        self.assertNotIn("UNIVERSITY OF GHANA", html)

    def test_institutions_tab_renders_formatted_name(self):
        with self.patched_connection():
            html = self.client.get("/admin?tab=institutions").get_data(as_text=True)

        self.assertIn(FORMATTED, html)
        self.assertNotIn("UNIVERSITY OF GHANA", html)


if __name__ == "__main__":
    unittest.main()
