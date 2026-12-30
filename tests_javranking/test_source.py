"""Offline regression tests for the JavRanking 2.1.1 source layer."""
import importlib.util
import json
import sys
import unittest
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = ROOT / "sakuramedia_javranking" / "source.py"
SPEC = importlib.util.spec_from_file_location("javranking_source_under_test", SOURCE_PATH)
source = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = source
SPEC.loader.exec_module(source)


def directory(*slugs, canonical=None):
    canonical = canonical or source.BASE
    return "\n".join([f"Canonical HTML: {canonical}", ""] +
                      [f"- [{slug}]({slug}.md)" for slug in slugs])


def markdown_table(slug, codes):
    rows = "\n".join(f"| {i} | {code} | Example title |"
                      for i, code in enumerate(codes, 1))
    return (f"Canonical HTML: {source.BASE}{slug}/\n\n"
            "| Rank | Code | Title |\n| ---: | --- | --- |\n" + rows + "\n")


class SourceTests(unittest.TestCase):
    def test_missing_period_cache_returns_consistent_empty_shape(self):
        with tempfile.TemporaryDirectory() as temp:
            cache = source.load_period_cache(Path(temp) / "missing.json", source.MONTHLY_BOARDS)
        self.assertEqual(cache["years"], ())
        self.assertEqual(cache["months"], {key: () for key in source.MONTHLY_BOARDS})
        self.assertNotIn("javdb_top250", cache["years"])

    def test_corrupt_period_cache_returns_consistent_empty_shape(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "periods.json"
            path.write_text("{invalid", encoding="utf-8")
            cache = source.load_period_cache(path, source.MONTHLY_BOARDS)
        self.assertEqual(cache["years"], ())
        self.assertEqual(cache["months"], {key: () for key in source.MONTHLY_BOARDS})

    def test_valid_period_cache_restores_discovered_months(self):
        payload = {
            "years": {"javdb_top250": ["2025", "2024"]},
            "months": {
                "javlibrary_monthly": ["2026-12", "2026-11"],
                "fanza_monthly": ["2026-12"],
                "javdb_censored_monthly": ["2026-10"],
            },
        }
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "periods.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with patch.object(source, 'date') as clock:
                clock.today.return_value = date(2026, 12, 28)
                cache = source.load_period_cache(path, source.MONTHLY_BOARDS)
        self.assertEqual(cache["years"], ("2025", "2024"))
        self.assertEqual(cache["months"]["javlibrary_monthly"], ("2026-12", "2026-11"))
        self.assertEqual(cache["months"]["fanza_monthly"], ("2026-12",))
        self.assertEqual(cache["months"]["javdb_censored_monthly"], ("2026-10",))

    def test_monthly_periods_are_discovered_and_sorted(self):
        doc = directory("javlibrary-monthly-2026-09", "javlibrary-monthly-2026-11",
                        "javlibrary-monthly-2026-12", "javlibrary-monthly-2027-01",
                        "javlibrary-monthly-2026-13", "javlibrary-monthly-invalid")
        periods = source.list_monthly_periods("javlibrary-monthly", doc,
                                              today=date(2026, 12, 28))
        self.assertEqual(list(periods), ["2026-12", "2026-11", "2026-09"])

    def test_monthly_resolver_selects_latest_and_explicit_published_month(self):
        doc = directory("dmm-monthly-2026-10", "dmm-monthly-2026-12")
        self.assertEqual(source.resolve_monthly_prefix("dmm-monthly", doc,
                         today=date(2026, 12, 28)),
                         ("dmm-monthly-2026-12", "2026-12"))
        self.assertEqual(source.resolve_monthly_prefix("dmm-monthly", doc,
                         period="2026-10", today=date(2026, 12, 28)),
                         ("dmm-monthly-2026-10", "2026-10"))

    def test_monthly_resolver_rejects_unpublished_month(self):
        with self.assertRaises(ValueError):
            source.resolve_monthly_prefix("javlibrary-monthly",
                directory("javlibrary-monthly-2026-11"), period="2026-10")

    def test_monthly_resolver_rejects_bad_canonical(self):
        doc = directory("javlibrary-monthly-2026-11",
                         canonical="https://example.invalid/rankings/")
        with self.assertRaisesRegex(ValueError, "canonical"):
            source.resolve_monthly_prefix("javlibrary-monthly", doc)

    def test_parse_table_returns_rank_ordered_codes(self):
        self.assertEqual(source.parse_table(
            markdown_table("sample-top250", ["AAA-002", "AAA-001"]),
            "sample-top250"), ["AAA-002", "AAA-001"])

    def test_parse_table_rejects_canonical_mismatch(self):
        doc = "Canonical HTML: https://example.invalid/\n\n| Rank | Code | Title |\n| --- | --- | --- |"
        with self.assertRaisesRegex(ValueError, "canonical"):
            source.parse_table(doc, "sample-top250")

    def test_javdb_years_only_include_published_supported_years(self):
        doc = directory("javdb-top250-2025", "javdb-top250-2024",
                        "javdb-top250-2007", "javdb-top250-2027")
        self.assertEqual(source.parse_javdb_top250_years(
            doc, today=date(2026, 12, 28)), ("2025", "2024"))

    def test_awarded_markdown_parses_exactly_one_hundred_unique_entries(self):
        rows = "\n".join(
            f"- [AAA-{i:03}: Example title](https://javranking.cc/zh-hans/videos/{i}/)"
            for i in range(1, 101))
        doc = f"Canonical HTML: {source.SITE}{source.AWARDED}/\n\n{rows}\n"
        with patch.object(source, "download", return_value=doc):
            numbers = source.fetch_awarded()
        self.assertEqual(len(numbers), 100)
        self.assertEqual((numbers[0], numbers[-1]), ("AAA-001", "AAA-100"))

    def test_awarded_markdown_rejects_duplicate_codes(self):
        rows = "\n".join(
            f"- [AAA-{(i % 99) + 1:03}: Example title](https://javranking.cc/zh-hans/videos/{i}/)"
            for i in range(1, 101))
        doc = f"Canonical HTML: {source.SITE}{source.AWARDED}/\n\n{rows}\n"
        with patch.object(source, "download", return_value=doc):
            with self.assertRaisesRegex(ValueError, "重复"):
                source.fetch_awarded()

    def test_download_rejects_non_javranking_host(self):
        with self.assertRaisesRegex(ValueError, "拒绝访问"):
            source.download("https://example.invalid/boards.md")


if __name__ == "__main__":
    unittest.main()
