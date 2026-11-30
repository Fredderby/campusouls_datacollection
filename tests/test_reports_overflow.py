import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "static" / "admin.css").read_text(encoding="utf-8")


class ReportsOverflowTests(unittest.TestCase):
    def test_admin_content_grid_item_can_shrink_below_table_width(self):
        """The 19-column reports table must not stretch the grid item past the viewport."""
        self.assertRegex(
            CSS,
            r"#adminContent\s*\{[^}]*min-width:\s*0",
            "the adminContent grid item needs min-width: 0 so the table cannot widen it",
        )

    def test_table_wrapper_stays_within_its_column_and_scrolls_internally(self):
        self.assertRegex(
            CSS,
            r"\.admin-table-wrap\s*\{[^}]*max-width:\s*100%[^}]*overflow-x:\s*auto",
            "the wrapper must be capped at its column and scroll its wide table",
        )


if __name__ == "__main__":
    unittest.main()
