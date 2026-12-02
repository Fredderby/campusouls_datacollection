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

ROOT = Path(__file__).resolve().parents[1]


def make_row(
    zone,
    region,
    division,
    *,
    campus_brothers=0,
    campus_sisters=0,
    children_boys=0,
    children_girls=0,
    online_male=0,
    online_female=0,
    total_pastors=99,
    workers_brothers=99,
    workers_sisters=99,
    institution_name="Alpha University",
    submitted_at="2026-11-27 10:00:00",
    row_id=1,
):
    return {
        "id": row_id,
        "zone": zone,
        "region": region,
        "division": division,
        "institution_name": institution_name,
        "reporting_date": "2026-11-29",
        "submitted_at": submitted_at,
        "total_pastors": total_pastors,
        "workers_brothers": workers_brothers,
        "workers_sisters": workers_sisters,
        "campus_brothers": campus_brothers,
        "campus_sisters": campus_sisters,
        "children_boys": children_boys,
        "children_girls": children_girls,
        "online_male": online_male,
        "online_female": online_female,
    }


class BreakdownAggregationTests(unittest.TestCase):
    def test_newest_submission_wins_for_a_division(self):
        older = make_row(
            "Central-Western Zone", "Tarkwa", "Tarkwa div",
            campus_brothers=1, campus_sisters=1,
            submitted_at="2026-11-27 09:00:00", row_id=1,
        )
        newer = make_row(
            "Central-Western Zone", "Tarkwa", "Tarkwa div",
            campus_brothers=10, campus_sisters=15,
            submitted_at="2026-11-27 11:00:00", row_id=2,
        )

        breakdown = attendance_app.build_breakdown([older, newer])
        division = breakdown["zones"][0]["regions"][0]["divisions"][0]

        self.assertEqual(division["total"], 25)
        self.assertEqual(breakdown["totals"]["divisions_count"], 1)

    def test_rolls_totals_from_division_to_region_to_zone_to_grand(self):
        rows = [
            make_row(
                "Central-Western Zone", "Tarkwa", "Tarkwa div",
                campus_brothers=2, campus_sisters=3,
                children_boys=4, children_girls=5,
                online_male=1, online_female=2,
            ),
            make_row(
                "Central-Western Zone", "Tarkwa", "Enchi",
                campus_brothers=1, campus_sisters=1,
                children_boys=1, children_girls=1,
            ),
            make_row(
                "Central-Western Zone", "Takoradi", "Takoradi div",
                campus_brothers=10, online_male=5, online_female=5,
            ),
        ]

        breakdown = attendance_app.build_breakdown(rows)
        zone = breakdown["zones"][0]
        tarkwa = zone["regions"][0]
        takoradi = zone["regions"][1]

        self.assertEqual(tarkwa["divisions"][0]["in_person"], 14)
        self.assertEqual(tarkwa["divisions"][0]["online"], 3)
        self.assertEqual(tarkwa["divisions"][0]["total"], 17)
        self.assertEqual(tarkwa["divisions"][0]["in_person_male"], 6)
        self.assertEqual(tarkwa["divisions"][0]["in_person_female"], 8)
        self.assertEqual(tarkwa["divisions"][0]["online_male"], 1)
        self.assertEqual(tarkwa["divisions"][0]["online_female"], 2)
        self.assertEqual(tarkwa["total"], 21)
        self.assertEqual(takoradi["total"], 20)
        self.assertEqual(zone["total"], 41)
        self.assertEqual(breakdown["totals"], {
            "in_person": 28,
            "in_person_male": 18,
            "in_person_female": 10,
            "online": 13,
            "online_male": 6,
            "online_female": 7,
            "total": 41,
            "divisions_count": 3,
            "regions_count": 2,
            "zones_count": 1,
        })
        self.assertEqual(zone["in_person_male"], 18)
        self.assertEqual(zone["in_person_female"], 10)
        self.assertEqual(zone["online_male"], 6)
        self.assertEqual(zone["online_female"], 7)
        self.assertEqual(tarkwa["in_person_male"], 8)
        self.assertEqual(tarkwa["in_person_female"], 10)
        self.assertEqual(tarkwa["online_male"], 1)
        self.assertEqual(tarkwa["online_female"], 2)
        self.assertEqual(zone["share"], 100.0)
        self.assertAlmostEqual(tarkwa["share"], 51.2, places=1)

    def test_omits_unsubmitted_divisions_and_empty_regions(self):
        rows = [
            make_row(
                "Central-Western Zone", "Tarkwa", "Tarkwa div",
                campus_brothers=4,
            )
        ]

        breakdown = attendance_app.build_breakdown(rows)
        zone = breakdown["zones"][0]

        self.assertEqual(zone["name"], "Central-Western Zone")
        self.assertEqual([region["name"] for region in zone["regions"]], ["Tarkwa"])
        self.assertEqual(
            [division["name"] for division in zone["regions"][0]["divisions"]],
            ["Tarkwa div"],
        )

    def test_uses_existing_in_person_and_online_definitions(self):
        row = make_row(
            "Central-Western Zone", "Tarkwa", "Tarkwa div",
            campus_brothers=2, campus_sisters=3,
            children_boys=4, children_girls=5,
            online_male=7, online_female=11,
        )

        breakdown = attendance_app.build_breakdown([row])
        division = breakdown["zones"][0]["regions"][0]["divisions"][0]

        self.assertEqual(division["in_person"], 14)
        self.assertEqual(division["online"], 18)
        self.assertEqual(division["total"], 32)
        self.assertEqual(division["in_person_male"], 6)
        self.assertEqual(division["in_person_female"], 8)
        self.assertEqual(division["online_male"], 7)
        self.assertEqual(division["online_female"], 11)

    def test_workforce_totals_use_newest_submission_per_division(self):
        older = make_row(
            "Central-Western Zone", "Tarkwa", "Tarkwa div",
            total_pastors=100, workers_brothers=1, workers_sisters=2,
            submitted_at="2026-11-27 09:00:00", row_id=1,
        )
        newer = make_row(
            "Central-Western Zone", "Tarkwa", "Tarkwa div",
            total_pastors=3, workers_brothers=4, workers_sisters=5,
            submitted_at="2026-11-27 11:00:00", row_id=2,
        )
        other = make_row(
            "Central-Western Zone", "Takoradi", "Takoradi div",
            total_pastors=7, workers_brothers=8, workers_sisters=9,
        )

        breakdown = attendance_app.build_breakdown([older, newer, other])

        self.assertEqual(
            breakdown["workforce"],
            {"pastors": 10, "workers_brothers": 12, "workers_sisters": 14},
        )

    def test_keeps_hierarchy_order_instead_of_alphabetical_order(self):
        rows = [
            make_row("Northern Zone", "Wa", "Wa div"),
            make_row("Central-Western Zone", "Tarkwa", "Tarkwa div"),
            make_row("Greater Accra Zone", "Tema", "Tema div"),
            make_row("Greater Accra Zone", "Accra Metro", "La-Osu"),
            make_row("Greater Accra Zone", "Accra Metro", "Abeka-Lapaz"),
        ]

        breakdown = attendance_app.build_breakdown(rows)

        self.assertEqual(
            [zone["name"] for zone in breakdown["zones"]],
            ["Central-Western Zone", "Greater Accra Zone", "Northern Zone"],
        )
        accra = breakdown["zones"][1]
        self.assertEqual(
            [region["name"] for region in accra["regions"]],
            ["Accra Metro", "Tema"],
        )
        self.assertEqual(
            [division["name"] for division in accra["regions"][0]["divisions"]],
            ["Abeka-Lapaz", "La-Osu"],
        )


class AdminBreakdownRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = attendance_app.app.test_client()
        self.env = patch.dict(os.environ, CREDENTIALS)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_breakdown_requires_sign_in(self):
        response = self.client.get("/admin?tab=breakdown")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_breakdown_tab_renders_the_executive_report(self):
        row = make_row(
            "Central-Western Zone", "Tarkwa", "Tarkwa div",
            campus_brothers=2, campus_sisters=3,
            children_boys=4, children_girls=5,
            online_male=1, online_female=2,
        )
        self.client.post(
            "/admin/login",
            data={"username": "admin", "password": "correct-horse"},
        )

        with patch.object(
            attendance_app, "fetch_reports_for_date", return_value=[row]
        ) as fetch:
            response = self.client.get("/admin?tab=breakdown")

        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        fetch.assert_called_once_with("2026-11-29")
        for text in (
            "Deeper Life Campus Fellowship",
            "Membership Report",
            "Central-Western Zone",
            "Tarkwa div",
            "Print report",
        ):
            with self.subTest(text=text):
                self.assertIn(text, html)
        self.assertIn('aria-current="page"', html)
        self.assertIn(">Breakdown</a>", html)

    def test_single_division_reads_as_singular(self):
        row = make_row(
            "Central-Western Zone", "Tarkwa", "Tarkwa div",
            campus_brothers=2,
        )
        self.client.post(
            "/admin/login",
            data={"username": "admin", "password": "correct-horse"},
        )

        with patch.object(
            attendance_app, "fetch_reports_for_date", return_value=[row]
        ):
            html = self.client.get("/admin?tab=breakdown").get_data(as_text=True)

        self.assertIn("1 division ·", html)
        self.assertNotIn("1 divisions", html)

    def test_breakdown_renders_one_continuous_ledger_with_gender_columns(self):
        rows = [
            make_row(
                "Central-Western Zone", "Tarkwa", "Tarkwa div",
                campus_brothers=2, campus_sisters=3,
                children_boys=4, children_girls=5,
                online_male=1, online_female=2,
            ),
            make_row(
                "Central-Western Zone", "Takoradi", "Takoradi div",
                campus_brothers=10, online_male=5, online_female=5,
            ),
        ]
        self.client.post(
            "/admin/login",
            data={"username": "admin", "password": "correct-horse"},
        )

        with patch.object(
            attendance_app, "fetch_reports_for_date", return_value=rows
        ):
            html = self.client.get("/admin?tab=breakdown").get_data(as_text=True)

        self.assertEqual(html.count('class="exec-ledger"'), 1)
        self.assertNotIn('class="exec-region"', html)
        for text in (
            "Pastors &amp; workforce",
            "Number of Pastors",
            "Church Workers — Brothers",
            "Church Workers — Sisters",
            "In person", "Online", "Male", "Female", "Grand total",
            "Tarkwa div", "Takoradi div",
        ):
            with self.subTest(text=text):
                self.assertIn(text, html)
        # Tarkwa: in-person male 6, female 8; online male 1, female 2.
        for value in (">6</td>", ">8</td>", ">1</td>", ">2</td>"):
            with self.subTest(value=value):
                self.assertIn(value, html)

    def test_breakdown_prints_as_one_aligned_table_with_repeating_header(self):
        css = (ROOT / "static" / "admin.css").read_text(encoding="utf-8")
        print_rules = css.split("@media print", 1)[1]

        self.assertRegex(
            print_rules, r"\.exec-ledger\s*\{[^}]*table-layout:\s*fixed"
        )
        self.assertRegex(
            print_rules,
            r"\.exec-ledger thead\s*\{[^}]*display:\s*table-header-group",
        )
        self.assertRegex(
            print_rules, r"\.exec-ledger tr\s*\{[^}]*break-inside:\s*avoid"
        )
        self.assertNotRegex(
            print_rules,
            r"\.exec-ledger-zone\s*\{[^}]*break-inside:\s*avoid",
        )
        self.assertRegex(
            print_rules,
            r"\.exec-ledger-row th,\s*\.exec-ledger-row td\s*\{[^}]*border-right",
        )

    def test_breakdown_surfaces_database_failure(self):
        self.client.post(
            "/admin/login",
            data={"username": "admin", "password": "correct-horse"},
        )

        with patch.object(
            attendance_app,
            "fetch_reports_for_date",
            side_effect=RuntimeError("offline"),
        ):
            response = self.client.get("/admin?tab=breakdown")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Could not load reports", response.data)

    def test_three_admin_tabs_fit_across_a_phone(self):
        css = (ROOT / "static" / "admin.css").read_text(encoding="utf-8")
        mobile = css.split("@media (max-width: 40rem)", 1)[1].split("@media", 1)[0]

        self.assertRegex(
            mobile, r"\.admin-tabs\s*\{[^}]*grid-template-columns:\s*repeat\(3"
        )
        self.assertRegex(mobile, r"\.admin-tab\s*\{[^}]*min-height:\s*2\.75rem")
        self.assertRegex(
            css.split("@media", 1)[0],
            r"\.admin-tab\s*\{[^}]*min-height:\s*2\.75rem",
        )

    def test_print_button_is_wired(self):
        source = (ROOT / "static" / "admin.js").read_text(encoding="utf-8")

        self.assertIn('getElementById("printReportBtn")', source)
        self.assertIn("window.print()", source)

    def test_print_styles_are_scoped_to_a4(self):
        css = (ROOT / "static" / "admin.css").read_text(encoding="utf-8")

        self.assertIn("@media print", css)
        self.assertIn("size: A4 portrait", css)

    def test_print_layout_uses_a_white_executive_page(self):
        css = (ROOT / "static" / "admin.css").read_text(encoding="utf-8")
        print_rules = css.split("@media print", 1)[1]

        self.assertRegex(print_rules, r"body\.report-page\s*\{[^}]*background")
        self.assertRegex(
            print_rules, r"\.exec-masthead\s*\{[^}]*flex-direction:\s*row"
        )
        self.assertRegex(
            print_rules, r"\.exec-zone\s*\{[^}]*break-inside:\s*avoid"
        )
        self.assertRegex(print_rules, r"\.exec-footer\s*\{[^}]*flex-wrap:\s*wrap")
        self.assertRegex(
            print_rules, r"\.exec-footer\s*\{[^}]*break-before:\s*avoid"
        )
        self.assertRegex(
            print_rules, r"\.exec-region\s*\{[^}]*margin-top:\s*7pt"
        )
        self.assertRegex(
            print_rules, r"\.exec-table\s*\{[^}]*margin-bottom:\s*6pt"
        )


if __name__ == "__main__":
    unittest.main()
