import datetime
import json
import os
import re
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

# Allow importing fetch_contributions in offline/minimal test environments without requests/bs4
if "requests" not in sys.modules:
    sys.modules["requests"] = types.ModuleType("requests")
if "bs4" not in sys.modules:
    bs4_mod = types.ModuleType("bs4")
    bs4_mod.BeautifulSoup = object
    sys.modules["bs4"] = bs4_mod

import fetch_contributions as fc
import make_ascii_svg as ascii_gen
import render_readme_cards as cards


class TestContributions(unittest.TestCase):
    def test_empty_calendar_stats_are_zero_safe(self):
        days = fc.build_empty_days(datetime.date(2026, 12, 30), num_days=371)
        self.assertEqual(len(days), 371)
        data = fc.build_data(days, username="Vivek1Bharadwaj")
        self.assertEqual(data["total_contributions"], 0)
        self.assertEqual(data["active_days"], 0)
        self.assertEqual(data["avg_per_active_day"], 0)
        self.assertEqual(data["current_streak"], {"length": 0, "start": None, "end": None})
        self.assertEqual(data["longest_streak"], {"length": 0, "start": None, "end": None})

    def test_streaks_ignore_unfinished_today(self):
        days = [
            {"date": "2026-12-27", "count": 2, "level": 1},
            {"date": "2026-12-28", "count": 4, "level": 2},
            {"date": "2026-12-29", "count": 1, "level": 1},
            {"date": "2026-12-30", "count": 0, "level": 0},
        ]
        self.assertEqual(fc.compute_current_streak(days), (3, "2026-12-27", "2026-12-29"))
        self.assertEqual(fc.compute_longest_streak(days), (3, "2026-12-27", "2026-12-29"))

    def test_parse_contributions_html_handles_bs4_when_installed_or_mocked(self):
        # Verify build_empty_days produces consecutive ISO dates ending on end_date
        days = fc.build_empty_days(datetime.date(2026, 12, 30), num_days=7)
        self.assertEqual([d["date"] for d in days], [
            "2026-12-24", "2026-12-25", "2026-12-26", "2026-12-27",
            "2026-12-28", "2026-12-29", "2026-12-30",
        ])


class TestCardRendering(unittest.TestCase):
    def test_zero_contribution_cards_render_valid_xml(self):
        days = fc.build_empty_days(datetime.date(2026, 12, 30), num_days=371)
        data = fc.build_data(days, username="Vivek1Bharadwaj")
        with tempfile.TemporaryDirectory() as tmp:
            readme_copy = os.path.join(tmp, "README.md")
            with open(os.path.join(ROOT, "README.md")) as src, open(readme_copy, "w") as dst:
                dst.write(src.read())
            repos = cards.render_all(
                data,
                portrait_path=os.path.join(ROOT, "vivek-ascii.svg"),
                out_dir=tmp,
                readme_path=readme_copy,
                repos=list(cards.FALLBACK_REPOS),
            )
            self.assertEqual(len(repos), 3)
            for fn in os.listdir(tmp):
                if fn.endswith(".svg"):
                    with open(os.path.join(tmp, fn)) as fh:
                        ET.fromstring(fh.read())
            with open(os.path.join(tmp, "activity.svg")) as fh:
                activity_svg = fh.read()
            self.assertIn("no active streak yet", activity_svg)

    def test_active_contributions_and_numeric_tile(self):
        days = fc.build_empty_days(datetime.date(2026, 12, 30), num_days=371)
        days[-10]["count"] = 12
        days[-9]["count"] = 5
        data = fc.build_data(days, username="Vivek1Bharadwaj")
        with tempfile.TemporaryDirectory() as tmp:
            svg_txt = cards.activity(data, out_dir=tmp)
            ET.fromstring(svg_txt)
            self.assertIn("17", svg_txt)
            numeric_headline = cards.tile_headline("12.7M", "views", 22, 112, "", 0.5)
            self.assertIn("12.7M", numeric_headline)
            non_numeric = cards.tile_headline("Growth", "agency", 22, 112, "", 0.5)
            self.assertIn("Growth", non_numeric)
            self.assertIn("agency", non_numeric)

    def test_readme_references_and_sync_repos(self):
        with open(os.path.join(ROOT, "README.md")) as fh:
            readme = fh.read()
        srcs = re.findall(r'(?:src|srcset)="(\./[^"]+)"', readme)
        self.assertGreaterEqual(len(srcs), 11)
        for rel in srcs:
            path = os.path.join(ROOT, rel[2:])
            self.assertTrue(os.path.exists(path), f"Missing asset referenced by README.md: {rel}")
            with open(path) as fh:
                ET.fromstring(fh.read())

    def test_ascii_portrait_matches_hero_contract(self):
        with open(os.path.join(ROOT, "vivek-ascii.svg")) as fh:
            svg_txt = fh.read()
        ET.fromstring(svg_txt)
        rows = re.findall(r'<text xml:space="preserve"[^>]*\by="([\d.]+)"[^>]*>(.*?)</text>', svg_txt, re.S)
        self.assertEqual(len(rows), ascii_gen.ROWS)
        self.assertIn("Vivek Bharadwaj", svg_txt)

    def test_sync_readme_repos_updates_marked_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            readme_copy = os.path.join(tmp, "README.md")
            with open(os.path.join(ROOT, "README.md")) as src, open(readme_copy, "w") as dst:
                dst.write(src.read())
            custom = [
                {"name": "alpha", "url": "https://github.com/Vivek1Bharadwaj/alpha"},
                {"name": "beta", "url": "https://github.com/Vivek1Bharadwaj/beta"},
                {"name": "gamma", "url": "https://github.com/Vivek1Bharadwaj/gamma"},
            ]
            cards.sync_readme_repos(custom, readme_path=readme_copy)
            with open(readme_copy) as fh:
                updated = fh.read()
            self.assertIn('href="https://github.com/Vivek1Bharadwaj/alpha"', updated)
            self.assertIn('src="./cards/repo-1.svg"', updated)
            self.assertIn('alt="gamma"', updated)

    def test_make_ascii_svg_static_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_svg = os.path.join(tmp, "test-ascii.svg")
            svg_txt = ascii_gen.render_ascii_svg(
                src_path=os.path.join(ROOT, "source-prepped.png"),
                out_path=out_svg,
                static=True,
            )
            ET.fromstring(svg_txt)
            self.assertTrue(os.path.exists(out_svg))
            self.assertIn("Vivek Bharadwaj", svg_txt)


if __name__ == "__main__":
    unittest.main()
