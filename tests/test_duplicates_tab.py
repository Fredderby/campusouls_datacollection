import os
import unittest
from unittest.mock import patch

import app as attendance_app


CREDENTIALS = {
    "SECRET_KEY": "unit-test-secret-key",
    "ADMIN_USER": "admin",
    "ADMIN_PASSWORD": "correct-horse",
}


def make_row(**overrides):
    row = {
        "id": 1,
        "zone": "Northern Zone",
        "region": "Tamale",
        "division": "Tamale div",
        "institution_name": "Alpha University",
        "reporting_date": "2026-11-29",
        "submitted_at": "2026-11-29 10:00:00",
        "total_pastors": 1,
        "workers_brothers": 2,
        "workers_sisters": 3,
        "campus_brothers": 4,
        "campus_sisters": 5,
        "children_boys": 6,
        "children_girls": 7,
        "online_male": 8,
        "online_female": 9,
    }
    row.update(overrides)
    return row


class FindDuplicatesTests(unittest.TestCase):
    def test_returns_only_divisions_with_multiple_submissions(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 11:00:00"),
            make_row(id=3, region="Kasoa", division="Weija", submitted_at="2026-11-29 10:00:00"),
        ]
        dups = attendance_app.find_duplicate_divisions(rows)
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0]["division"], "Tamale div")
        self.assertEqual(dups[0]["count"], 2)
        self.assertEqual(len(dups[0]["submissions"]), 2)

    def test_submissions_sorted_newest_first(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 12:00:00"),
            make_row(id=3, submitted_at="2026-11-29 11:00:00"),
        ]
        dups = attendance_app.find_duplicate_divisions(rows)
        subs = dups[0]["submissions"]
        self.assertEqual(subs[0]["id"], 2)  # newest first
        self.assertEqual(subs[1]["id"], 3)
        self.assertEqual(subs[2]["id"], 1)

    def test_includes_all_submission_details(self):
        rows = [
            make_row(id=1, institution_name="Uni A", submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, institution_name="Uni B", submitted_at="2026-11-29 11:00:00"),
        ]
        dups = attendance_app.find_duplicate_divisions(rows)
        subs = dups[0]["submissions"]
        self.assertEqual(subs[0]["id"], 2)
        self.assertEqual(subs[0]["institution_name"], "Uni B")
        self.assertEqual(subs[1]["id"], 1)
        self.assertEqual(subs[1]["institution_name"], "Uni A")

    def test_marks_the_newest_submission_as_latest_and_older_ones_as_duplicates(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 12:00:00"),
            make_row(id=3, submitted_at="2026-11-29 11:00:00"),
        ]
        dup = attendance_app.find_duplicate_divisions(rows)[0]
        marks = [(sub["id"], sub["is_latest"]) for sub in dup["submissions"]]
        self.assertEqual(marks, [(2, True), (3, False), (1, False)])
        self.assertEqual(dup["duplicates_count"], 2)


class DuplicatesTabRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = attendance_app.app.test_client()
        self.env = patch.dict(os.environ, CREDENTIALS)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client.post(
            "/admin/login",
            data={"username": "admin", "password": "correct-horse"},
        )

    def get_duplicates_page(self, rows):
        with patch.object(
            attendance_app, "fetch_reports_for_date", return_value=rows
        ), patch.object(attendance_app, "fetch_latest_id", return_value=0):
            return self.client.get("/admin?tab=duplicates")

    def test_duplicates_tab_renders_table_with_duplicate_divisions(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 11:00:00"),
        ]
        response = self.get_duplicates_page(rows)
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Duplicates", html)
        self.assertIn("Tamale div", html)
        self.assertIn("2", html)  # count

    def test_duplicates_tab_shows_individual_submissions_with_delete_buttons(self):
        rows = [
            make_row(id=1, institution_name="Uni A", submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, institution_name="Uni B", submitted_at="2026-11-29 11:00:00"),
        ]
        response = self.get_duplicates_page(rows)
        html = response.get_data(as_text=True)
        self.assertIn("Uni A", html)
        self.assertIn("Uni B", html)
        self.assertIn('data-delete-action="/admin/reports/1/delete"', html)
        self.assertIn('data-delete-action="/admin/reports/2/delete"', html)

    def test_duplicates_tab_labels_latest_and_duplicate_entries(self):
        rows = [
            make_row(id=1, institution_name="Uni A", submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, institution_name="Uni B", submitted_at="2026-11-29 11:00:00"),
        ]
        response = self.get_duplicates_page(rows)
        html = response.get_data(as_text=True)
        self.assertIn("Latest", html)
        self.assertIn("Duplicate", html)
        self.assertIn("1 extra submission", html)

    def test_duplicates_tab_stacks_the_submission_date_and_time(self):
        from datetime import datetime

        rows = [
            make_row(id=1, submitted_at=datetime(2026, 11, 29, 10, 0)),
            make_row(id=2, submitted_at=datetime(2026, 11, 29, 11, 0)),
        ]
        response = self.get_duplicates_page(rows)

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('class="dup-stamp-date"', html)
        self.assertIn('class="dup-stamp-time"', html)
        self.assertIn("2026-11-29", html)
        self.assertIn("11:00", html)

    def test_duplicates_toggle_uses_a_visible_light_surface_style(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 11:00:00"),
        ]
        html = self.get_duplicates_page(rows).get_data(as_text=True)

        self.assertIn('class="admin-btn duplicates-toggle"', html)
        self.assertNotIn("admin-btn-quiet duplicates-toggle", html)

    def test_duplicates_tab_shows_entries_expanded_by_default(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 11:00:00"),
        ]
        html = self.get_duplicates_page(rows).get_data(as_text=True)

        self.assertNotIn('class="duplicates-detail" hidden', html)
        self.assertIn('aria-expanded="true"', html)
        self.assertIn("Hide submissions", html)
        self.assertNotIn(">Show submissions<", html)

    def test_duplicates_tab_survives_database_failure(self):
        with patch.object(
            attendance_app,
            "fetch_reports_for_date",
            side_effect=RuntimeError("offline"),
        ), patch.object(attendance_app, "fetch_latest_id", return_value=0):
            response = self.client.get("/admin?tab=duplicates")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Could not load reports", response.data)

    def test_duplicates_tab_is_in_admin_navigation(self):
        with patch.object(attendance_app, "fetch_reports", return_value=[]), patch.object(
            attendance_app, "fetch_latest_id", return_value=0
        ):
            html = self.client.get("/admin").get_data(as_text=True)
        self.assertIn('href="/admin?tab=duplicates"', html)


if __name__ == "__main__":
    unittest.main()