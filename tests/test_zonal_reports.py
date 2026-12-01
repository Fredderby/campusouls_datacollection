import os
import re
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


def make_row(
    zone,
    region,
    division,
    institution,
    *,
    campus_brothers=0,
    online_male=0,
    submitted_at="2026-11-27 10:00:00",
    row_id=1,
):
    return {
        "id": row_id,
        "zone": zone,
        "region": region,
        "division": division,
        "institution_name": institution,
        "reporting_date": "2026-11-29",
        "submitted_at": submitted_at,
        "total_pastors": 9,
        "workers_brothers": 9,
        "workers_sisters": 9,
        "campus_brothers": campus_brothers,
        "campus_sisters": 0,
        "children_boys": 0,
        "children_girls": 0,
        "online_male": online_male,
        "online_female": 0,
    }


ROWS = [
    make_row(
        "Central-Western Zone", "Tarkwa", "Tarkwa div", "Alpha University",
        campus_brothers=14, online_male=3,
    ),
    make_row(
        "Greater Accra Zone", "Tema", "Tema div", "Beta College",
        campus_brothers=10, online_male=5, row_id=2,
    ),
]


class ZonalAggregationTests(unittest.TestCase):
    def test_builds_three_hierarchy_tables_without_institution_names(self):
        report = attendance_app.build_zonal_breakdown(ROWS)

        self.assertEqual(
            [row["name"] for row in report["zones"]],
            ["Central-Western Zone", "Greater Accra Zone"],
        )
        self.assertEqual(
            [row["name"] for row in report["regions"]], ["Tarkwa", "Tema"]
        )
        self.assertEqual(
            [row["zone"] for row in report["regions"]],
            ["Central-Western Zone", "Greater Accra Zone"],
        )
        self.assertEqual(
            [row["name"] for row in report["divisions"]],
            ["Tarkwa div", "Tema div"],
        )
        self.assertEqual(report["divisions"][0]["region"], "Tarkwa")
        self.assertEqual(report["divisions"][0]["institution_count"], 1)
        self.assertEqual(report["zones"][0]["total"], 17)
        self.assertEqual(report["regions"][1]["in_person"], 10)
        self.assertEqual(report["divisions"][0]["online"], 3)
        self.assertEqual(report["totals"]["total"], 32)
        for table in ("zones", "regions", "divisions"):
            for row in report[table]:
                self.assertNotIn("institution", row)

    def test_omits_divisions_that_did_not_submit(self):
        report = attendance_app.build_zonal_breakdown(ROWS[:1])

        self.assertEqual(len(report["zones"]), 1)
        self.assertEqual(len(report["regions"]), 1)
        self.assertEqual(len(report["divisions"]), 1)


class InstitutionAggregationTests(unittest.TestCase):
    def test_institution_rows_exclude_hierarchy_columns(self):
        report = attendance_app.build_institution_breakdown(ROWS)

        self.assertEqual(
            report["institutions"],
            [
                {
                    "name": "Alpha University",
                    "in_person": 14,
                    "online": 3,
                    "total": 17,
                },
                {
                    "name": "Beta College",
                    "in_person": 10,
                    "online": 5,
                    "total": 15,
                },
            ],
        )
        for institution in report["institutions"]:
            self.assertEqual(
                set(institution), {"name", "in_person", "online", "total"}
            )
        self.assertEqual(report["totals"]["total"], 32)

    def test_ranks_by_total_then_name(self):
        rows = ROWS + [
            make_row(
                "Northern Zone", "Tamale", "Tamale div", "Gamma Institute",
                campus_brothers=10, online_male=5, row_id=3,
            )
        ]

        report = attendance_app.build_institution_breakdown(rows)

        self.assertEqual(
            [row["name"] for row in report["institutions"]],
            ["Alpha University", "Beta College", "Gamma Institute"],
        )


class NewReportRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = attendance_app.app.test_client()
        self.env = patch.dict(os.environ, CREDENTIALS)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client.post(
            "/admin/login",
            data={"username": "admin", "password": "correct-horse"},
        )

    def test_both_tabs_require_sign_in(self):
        client = attendance_app.app.test_client()
        for tab in ("zonal", "institutions"):
            with self.subTest(tab=tab):
                response = client.get(f"/admin?tab={tab}")
                self.assertEqual(response.status_code, 302)
                self.assertIn("/admin/login", response.headers["Location"])

    def test_zonal_tab_renders_three_printable_tables_without_institutions(self):
        with patch.object(
            attendance_app, "fetch_reports_for_date", return_value=ROWS
        ) as fetch:
            response = self.client.get("/admin?tab=zonal")

        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        fetch.assert_called_once_with("2026-11-29")
        for text in (
            "Zonal breakdown",
            "Regional breakdown",
            "Divisional breakdown",
            "Central-Western Zone",
            "Tarkwa",
            "Tarkwa div",
            "Print report",
        ):
            with self.subTest(text=text):
                self.assertIn(text, html)
        self.assertNotIn("Alpha University", html)
        self.assertIn('aria-current="page"', html)
        self.assertIn(">Zonal</a>", html)

    def test_institutions_tab_renders_a_flat_printable_table(self):
        with patch.object(
            attendance_app, "fetch_reports_for_date", return_value=ROWS
        ):
            response = self.client.get("/admin?tab=institutions")

        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        for text in (
            "Institution breakdown",
            "Alpha University",
            "Beta College",
            "Print report",
        ):
            with self.subTest(text=text):
                self.assertIn(text, html)
        for excluded in ("Central-Western Zone", "Tarkwa", "Tarkwa div"):
            with self.subTest(excluded=excluded):
                self.assertNotIn(excluded, html)
        self.assertIn(">Institutions</a>", html)

    def test_new_report_cells_have_mobile_labels(self):
        for tab in ("zonal", "institutions"):
            with self.subTest(tab=tab):
                with patch.object(
                    attendance_app, "fetch_reports_for_date", return_value=ROWS
                ):
                    html = self.client.get(
                        f"/admin?tab={tab}"
                    ).get_data(as_text=True)
                for label in ("In person", "Online", "Total"):
                    self.assertIn(f'data-label="{label}"', html)

    def test_new_reports_surface_database_failure(self):
        for tab in ("zonal", "institutions"):
            with self.subTest(tab=tab):
                with patch.object(
                    attendance_app,
                    "fetch_reports_for_date",
                    side_effect=RuntimeError("offline"),
                ):
                    response = self.client.get(f"/admin?tab={tab}")
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"Could not load reports", response.data)

    def test_seven_tabs_wrap_on_a_phone(self):
        css = (ROOT / "static" / "admin.css").read_text(encoding="utf-8")
        mobile = css.split("@media (max-width: 40rem)", 1)[1].split("@media", 1)[0]

        self.assertRegex(
            mobile, r"\.admin-tabs\s*\{[^}]*grid-template-columns:\s*repeat\(3"
        )
        header = (ROOT / "templates" / "_admin_header.html").read_text(
            encoding="utf-8"
        )
        self.assertEqual(len(re.findall(r'<a class="admin-tab', header)), 7)


if __name__ == "__main__":
    unittest.main()
