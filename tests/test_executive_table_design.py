import unittest
from pathlib import Path

import app as attendance_app  # noqa: F401 - ensures the app module is importable


ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "static" / "admin.css").read_text(encoding="utf-8")
TEMPLATES = ROOT / "templates"


class ExecutiveTableDesignTests(unittest.TestCase):
    def test_tables_use_a_navy_header_ledger_with_tabular_figures(self):
        self.assertRegex(
            CSS,
            r"\.exec-table th\s*\{[^}]*background:\s*var\(--color-ink\)[^}]*color:\s*var\(--color-on-ink\)",
        )
        self.assertRegex(
            CSS, r"\.exec-table\s*\{[^}]*font-variant-numeric:\s*tabular-nums"
        )
        self.assertRegex(
            CSS, r"\.exec-table \.total\s*\{[^}]*color:\s*var\(--color-accent\)"
        )

    def test_hover_is_quiet_and_scoped_to_pointer_devices(self):
        self.assertRegex(
            CSS,
            r"@media \(hover: hover\) and \(pointer: fine\)[\s\S]*?\.exec-table tbody tr:hover",
        )

    def test_print_resets_the_header_band_and_keeps_rules(self):
        print_rules = CSS.split("@media print", 1)[1]
        self.assertRegex(
            print_rules,
            r"\.exec-table th\s*\{[^}]*background:\s*transparent",
        )
        self.assertRegex(
            print_rules,
            r"\.exec-table th,\s*\.exec-table td\s*\{[^}]*border-bottom:\s*0\.5pt solid",
        )

    def test_phone_cards_keep_the_executive_voice(self):
        mobile = CSS.split("@media (max-width: 40rem)", 2)[2]
        self.assertRegex(
            mobile,
            r"\.exec-table tr\s*\{[^}]*border-left:\s*2px solid var\(--color-accent\)",
        )


class HierarchyColumnTests(unittest.TestCase):
    def test_regional_table_has_no_zone_column(self):
        html = (TEMPLATES / "admin_zonal.html").read_text(encoding="utf-8")
        regional = html.split('aria-label="Regional totals"', 1)[1].split("</table>", 1)[0]

        self.assertNotIn('<th scope="col">Zone</th>', regional)
        self.assertNotIn('data-label="Zone"', regional)

    def test_divisional_table_has_no_region_column(self):
        html = (TEMPLATES / "admin_zonal.html").read_text(encoding="utf-8")
        divisions = html.split('aria-label="Divisional totals"', 1)[1].split("</table>", 1)[0]

        self.assertNotIn('<th scope="col">Region</th>', divisions)
        self.assertNotIn('data-label="Region"', divisions)


if __name__ == "__main__":
    unittest.main()
