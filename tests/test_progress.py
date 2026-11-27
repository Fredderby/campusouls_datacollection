import unittest
from pathlib import Path


APP_JS = Path(__file__).resolve().parents[1] / "static" / "app.js"


class ProgressWiringTests(unittest.TestCase):
    def test_division_change_refreshes_progress(self):
        source = APP_JS.read_text(encoding="utf-8")

        self.assertIn('divisionSelect.addEventListener("change"', source)
        handler = source.split('divisionSelect.addEventListener("change"', 1)[1].split("});", 1)[0]
        self.assertIn("refreshLiveUi", handler)

    def test_text_input_refreshes_progress(self):
        source = APP_JS.read_text(encoding="utf-8")

        self.assertRegex(source, r'event\.target\.type === "text"')


if __name__ == "__main__":
    unittest.main()
