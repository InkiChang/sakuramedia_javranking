"""Manifest and settings validation tests for JavRanking."""
import json
import unittest
from pathlib import Path
from pydantic import ValidationError
from sakuramedia_javranking.settings import Settings

ROOT = Path(__file__).resolve().parents[1]


class ManifestTests(unittest.TestCase):
    def test_manifest_declares_release_metadata(self):
        m = json.loads((ROOT / "sakuramedia_javranking" / "manifest.json").read_text("utf-8"))
        self.assertEqual((m["plugin_id"], m["version"], m["host_api_version"]),
                         ("sakuramedia_javranking", "2.1.2", 20))
        self.assertEqual(m["author"], "InkiChang")
        self.assertEqual(m["homepage"], "https://github.com/InkiChang/sakuramedia_javranking")
        self.assertEqual(m["requires_python"], ">=3.10,<3.11")
        self.assertTrue(m["release_api_url"].endswith("/sakuramedia_javranking.json"))


class SettingsTests(unittest.TestCase):
    def test_all_javdb_year_switches_default_to_disabled(self):
        years = json.loads(Settings().javdb_top250_years_json)
        self.assertEqual(set(years), {str(year) for year in range(2008, 2026)})
        self.assertTrue(all(value is False for value in years.values()))

    def test_default_custom_board_is_ltx(self):
        boards = Settings().custom_boards()
        self.assertEqual(len(boards), 1)
        self.assertEqual((boards[0].key, boards[0].slug),
                         ("ltx_ai_uncensored", "curated-ltx-ai-uncensored"))
        self.assertTrue(boards[0].enabled)

    def test_custom_board_requires_exactly_one_locator(self):
        invalid = [{"key":"custom_board","name":"Invalid","slug":"fixed-board",
                    "monthly_prefix":"monthly-board"}]
        with self.assertRaises(ValidationError):
            Settings(custom_boards_json=json.dumps(invalid))

    def test_custom_board_keys_must_be_unique(self):
        board = {"key":"custom_board","name":"Custom","slug":"custom-board",
                 "period":"all","min_items":10,"enabled":True}
        with self.assertRaises(ValidationError):
            Settings(custom_boards_json=json.dumps([board, board]))

    def test_javdb_year_switches_require_boolean_values(self):
        with self.assertRaises(ValidationError):
            Settings(javdb_top250_years_json='{"2025": 1}')


if __name__ == "__main__":
    unittest.main()
