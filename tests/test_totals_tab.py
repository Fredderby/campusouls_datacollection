import os
import unittest
from pathlib import Path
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
        "zone": "Greater Accra Zone",
        "region": "Kasoa",
        "division": "Weija",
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


class BuildTotalsTests(unittest.TestCase):
    def test_uses_only_the_newest_submission_per_division(self):
        older = make_row(id=1, submitted_at="2026-11-29 08:00:00", total_pastors=100)
        newer = make_row(id=2, submitted_at="2026-11-29 12:00:00", total_pastors=3)
        other_division = make_row(
            id=3,
            region="Accra Metro",
            division="Adabraka",
            submitted_at="2026-11-29 09:00:00",
            total_pastors=4,
        )

        report = attendance_app.build_totals([older, newer, other_division])

        self.assertEqual(report["fields"]["total_pastors"], 7)
        self.assertEqual(report["summary"]["divisions_count"], 2)

    def test_sums_every_collected_field(self):
        first = make_row(id=1)
        second = make_row(
            id=2,
            region="Accra Metro",
            division="Adabraka",
            submitted_at="2026-11-29 11:00:00",
        )

        report = attendance_app.build_totals([first, second])

        self.assertEqual(
            report["fields"],
            {
                "total_pastors": 2,
                "workers_brothers": 4,
                "workers_sisters": 6,
                "campus_brothers": 8,
                "campus_sisters": 10,
                "children_boys": 12,
                "children_girls": 14,
                "online_male": 16,
                "online_female": 18,
            },
        )

    def test_summary_reuses_the_in_person_and_online_definitions(self):
        report = attendance_app.build_totals([make_row()])

        self.assertEqual(report["summary"]["in_person"], 22)
        self.assertEqual(report["summary"]["online"], 17)
        self.assertEqual(report["summary"]["total"], 39)
        self.assertEqual(report["summary"]["divisions_count"], 1)

    def test_removed_fields_are_marked_unavailable_instead_of_zero(self):
        report = attendance_app.build_totals([make_row()])
        retired = next(group for group in report["groups"] if group["retired"])

        self.assertTrue(retired["metrics"])
        for metric in retired["metrics"]:
            with self.subTest(metric=metric["label"]):
                self.assertFalse(metric["available"])

        labels = {metric["label"] for metric in retired["metrics"]}
        self.assertEqual(
            labels,
            {
                "Number of Church Locations",
                "Adults — Male",
                "Adults — Female",
                "Youths — Male",
                "Youths — Female",
                "YPF — Male",
                "YPF — Female",
            },
        )


class TotalsTabRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = attendance_app.app.test_client()
        self.env = patch.dict(os.environ, CREDENTIALS)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client.post(
            "/admin/login",
            data={"username": "admin", "password": "correct-horse"},
        )

    def get_totals_page(self, rows):
        with patch.object(
            attendance_app, "fetch_reports_for_date", return_value=rows
        ), patch.object(attendance_app, "fetch_latest_id", return_value=0):
            return self.client.get("/admin?tab=totals")

    def test_totals_tab_renders_the_kpi_cards(self):
        response = self.get_totals_page([make_row()])

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for label in (
            "Number of Pastors",
            "Church Workers — Brothers",
            "Church Workers — Sisters",
            "Children — Boys",
            "Online Attendees — Female",
        ):
            with self.subTest(label=label):
                self.assertIn(label, html)
        self.assertIn("Totals", html)
        self.assertIn("39", html)

    def test_totals_tab_marks_removed_fields_as_not_collected(self):
        response = self.get_totals_page([make_row()])

        html = response.get_data(as_text=True)
        self.assertIn("Number of Church Locations", html)
        self.assertIn("Not collected in the current form", html)
        self.assertIn("N/A", html)

    def test_totals_tab_is_in_the_admin_navigation(self):
        with patch.object(attendance_app, "fetch_reports", return_value=[]), patch.object(
            attendance_app, "fetch_latest_id", return_value=0
        ):
            html = self.client.get("/admin").get_data(as_text=True)

        self.assertIn('href="/admin?tab=totals"', html)

    def test_totals_tab_survives_database_failure(self):
        with patch.object(
            attendance_app,
            "fetch_reports_for_date",
            side_effect=RuntimeError("offline"),
        ), patch.object(attendance_app, "fetch_latest_id", return_value=0):
            response = self.client.get("/admin?tab=totals")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Could not load reports", response.data)


class TotalsTabDesignTests(unittest.TestCase):
    def setUp(self):
        self.css = (
            Path(__file__).resolve().parents[1] / "static" / "admin.css"
        ).read_text(encoding="utf-8")

    def test_kpi_grid_collapses_to_one_column_on_phones(self):
        mobile = self.css.split("@media (max-width: 40rem)", 2)[2]
        self.assertRegex(
            mobile,
            r"\.exec-kpi-grid\s*\{[^}]*grid-template-columns:\s*minmax\(0, 1fr\)",
        )

    def test_kpi_cards_stay_together_when_printed(self):
        print_rules = self.css.split("@media print", 1)[1]
        self.assertRegex(
            print_rules,
            r"\.exec-kpi\s*\{[^}]*break-inside:\s*avoid",
        )
        self.assertRegex(
            print_rules,
            r"\.exec-kpi\s*\{[^}]*box-shadow:\s*none",
        )


if __name__ == "__main__":
    unittest.main()
