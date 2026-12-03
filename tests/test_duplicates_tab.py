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
    def test_returns_only_institutions_with_multiple_submissions(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 11:00:00"),
            make_row(id=3, institution_name="Beta College", submitted_at="2026-11-29 10:00:00"),
            make_row(
                id=4,
                region="Kasoa",
                division="Weija",
                submitted_at="2026-11-29 10:00:00",
            ),
        ]

        dups = attendance_app.find_duplicate_institutions(rows)

        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0]["division"], "Tamale div")
        self.assertEqual(dups[0]["institution_name"], "Alpha University")
        self.assertEqual(dups[0]["count"], 2)
        self.assertEqual(len(dups[0]["submissions"]), 2)

    def test_different_institutions_in_the_same_division_are_not_duplicates(self):
        rows = [
            make_row(id=1, institution_name="Uni A"),
            make_row(id=2, institution_name="Uni B"),
        ]

        self.assertEqual(attendance_app.find_duplicate_institutions(rows), [])

    def test_same_institution_in_different_divisions_is_not_a_duplicate(self):
        rows = [
            make_row(id=1, division="Tamale div"),
            make_row(id=2, division="Yendi"),
        ]

        self.assertEqual(attendance_app.find_duplicate_institutions(rows), [])

    def test_same_institution_on_different_reporting_dates_is_not_a_duplicate(self):
        rows = [
            make_row(id=1, reporting_date="2026-11-29"),
            make_row(id=2, reporting_date="2026-11-22"),
        ]

        self.assertEqual(attendance_app.find_duplicate_institutions(rows), [])

    def test_normalises_case_and_whitespace_in_institution_names(self):
        rows = [
            make_row(
                id=1,
                institution_name="Peki College of Education",
                submitted_at="2026-11-29 10:00:00",
            ),
            make_row(
                id=2,
                institution_name="  PEKI   COLLEGE OF EDUCATION ",
                submitted_at="2026-11-29 11:00:00",
            ),
        ]

        dups = attendance_app.find_duplicate_institutions(rows)

        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0]["count"], 2)
        self.assertEqual(
            dups[0]["institution_name"].casefold(), "peki college of education"
        )

    def test_submissions_sorted_newest_first(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 12:00:00"),
            make_row(id=3, submitted_at="2026-11-29 11:00:00"),
        ]

        subs = attendance_app.find_duplicate_institutions(rows)[0]["submissions"]

        self.assertEqual(subs[0]["id"], 2)  # newest first
        self.assertEqual(subs[1]["id"], 3)
        self.assertEqual(subs[2]["id"], 1)

    def test_includes_all_submission_details(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 11:00:00"),
        ]

        subs = attendance_app.find_duplicate_institutions(rows)[0]["submissions"]

        self.assertEqual(subs[0]["id"], 2)
        self.assertEqual(subs[0]["institution_name"], "Alpha University")
        self.assertEqual(subs[1]["id"], 1)
        self.assertEqual(subs[1]["institution_name"], "Alpha University")

    def test_marks_the_newest_submission_as_latest_and_older_ones_as_duplicates(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 12:00:00"),
            make_row(id=3, submitted_at="2026-11-29 11:00:00"),
        ]

        dup = attendance_app.find_duplicate_institutions(rows)[0]
        marks = [(sub["id"], sub["is_latest"]) for sub in dup["submissions"]]

        self.assertEqual(marks, [(2, True), (3, False), (1, False)])
        self.assertEqual(dup["duplicates_count"], 2)

    def test_identical_figures_are_a_confirmed_duplicate(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 11:00:00"),
        ]

        dup = attendance_app.find_duplicate_institutions(rows)[0]

        self.assertTrue(dup["figures_match"])

    def test_changed_figures_are_a_revision(self):
        rows = [
            make_row(id=1, campus_brothers=4, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, campus_brothers=5, submitted_at="2026-11-29 11:00:00"),
        ]

        dup = attendance_app.find_duplicate_institutions(rows)[0]

        self.assertFalse(dup["figures_match"])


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

    def test_duplicates_tab_renders_table_with_duplicate_institutions(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 11:00:00"),
        ]
        response = self.get_duplicates_page(rows)
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Duplicates", html)
        self.assertIn("Tamale div", html)
        self.assertIn("Alpha University", html)
        self.assertIn("Institution", html)
        self.assertIn("2", html)  # count

    def test_duplicates_tab_shows_individual_submissions_with_delete_buttons(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 11:00:00"),
        ]
        response = self.get_duplicates_page(rows)
        html = response.get_data(as_text=True)
        self.assertIn('data-delete-action="/admin/reports/1/delete"', html)
        self.assertIn('data-delete-action="/admin/reports/2/delete"', html)

    def test_duplicates_tab_labels_latest_and_duplicate_entries(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 11:00:00"),
        ]
        response = self.get_duplicates_page(rows)
        html = response.get_data(as_text=True)
        self.assertIn("Latest", html)
        self.assertIn("Duplicate", html)
        self.assertIn("1 extra submission", html)

    def test_duplicates_tab_marks_identical_figures(self):
        rows = [
            make_row(id=1, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, submitted_at="2026-11-29 11:00:00"),
        ]
        html = self.get_duplicates_page(rows).get_data(as_text=True)

        self.assertIn("Identical figures", html)

    def test_duplicates_tab_marks_changed_figures_as_a_revision(self):
        rows = [
            make_row(id=1, campus_brothers=4, submitted_at="2026-11-29 10:00:00"),
            make_row(id=2, campus_brothers=5, submitted_at="2026-11-29 11:00:00"),
        ]
        html = self.get_duplicates_page(rows).get_data(as_text=True)

        self.assertIn("Figures changed", html)

    def test_duplicates_tab_ignores_different_institutions_in_one_division(self):
        rows = [
            make_row(id=1, institution_name="Uni A"),
            make_row(id=2, institution_name="Uni B"),
        ]
        html = self.get_duplicates_page(rows).get_data(as_text=True)

        self.assertIn("No duplicate submissions found", html)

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
