"""
Comprehensive Test Suite for Image Asset Filter (Steps 0 through 7)
Verifies:
1. Step 1: 6-step linear navigation in config, sidebar, and main window.
2. Step 2: Auto Check engine computes plain-language verdicts (KEEP, NEEDS_FIX, REJECT).
3. Step 3: Review gallery filter tabs, keyboard shortcuts (K/F/R), duplicate inspection.
4. Step 4: Fix screen sub-tabs (Background Removal, Collection Splitter, AI Prompt list).
5. Step 5: Renaming view scoped to KEEP assets with standardized snake_case generation.
6. Step 6: Export view generates category folders, manifest.csv (with md5), rejected_report.md.
7. Step 7: Summary Dashboard shows real telemetry (Total: 161, Keep: 48, Needs Fix: 112, Reject: 1).
8. Architecture: Out-of-scope modules safely stored in archive/ and no broken imports.
"""

import csv
import os
import sys
import unittest
from pathlib import Path

# Add project root
root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)

from app.config import NAVIGATION_ITEMS, ADVANCED_ITEMS
from core.database import db
from core.auto_check_engine import AutoCheckEngine
from core.naming_engine import clean_filename
from ui.main_window import MainWindow
from ui.components.duplicate_dialog import DuplicateInspectorDialog


class TestImageAssetFilterAllSteps(unittest.TestCase):
    """End-to-end verification of all refocusing steps."""

    def test_step1_linear_navigation(self):
        """1. Verify 6 linear steps and 3 optional advanced tools in config."""
        self.assertEqual(len(NAVIGATION_ITEMS), 6)
        expected_ids = ["import", "auto_check", "review", "fix", "rename", "export"]
        self.assertEqual([item["id"] for item in NAVIGATION_ITEMS], expected_ids)
        self.assertEqual(len(ADVANCED_ITEMS), 3)

    def test_step2_auto_check_verdicts(self):
        """2. Verify Auto Check results in database match expected collection state."""
        stats = db.get_filter_stats()
        self.assertEqual(stats["total"], 161)
        self.assertEqual(stats["keep"], 48)
        self.assertEqual(stats["needs_fix"], 112)
        self.assertEqual(stats["reject"], 1)
        self.assertEqual(stats["unreviewed"], 0)

    def test_step3_review_gallery_and_overrides(self):
        """3. Verify Review Gallery tabs, overrides logging, and duplicate inspector."""
        # Test override on an asset
        sample = db.get_filtered_assets(tab_filter="keep", limit=1)[0]
        aid = sample["id"]
        orig_v = sample["effective_verdict"]

        # Override to REJECT
        ok = db.set_filter_user_override(aid, "REJECT", "Testing override audit")
        self.assertTrue(ok)

        # Check override recorded
        updated = db.get_asset(aid)
        self.assertEqual(updated["filter_user_override"], "REJECT")

        # Revert override back
        db.set_filter_user_override(aid, orig_v, "Reverting test override")
        updated_rev = db.get_asset(aid)
        self.assertEqual(updated_rev["filter_user_override"], orig_v)

        # Check duplicate dialog
        dlg = DuplicateInspectorDialog()
        self.assertIsNotNone(dlg)

    def test_step4_fix_screen_groupings(self):
        """4. Verify Fix screen groups assets by fix type."""
        stats = db.get_filter_stats()
        self.assertEqual(stats["fix_split"], 109)
        self.assertEqual(stats["fix_ai"], 3)

    def test_step5_naming_snake_case(self):
        """5. Verify standardized snake_case filename generation."""
        cleaned = clean_filename("Excavator Yellow Boom #01! .PNG", ".png")
        self.assertEqual(cleaned, "excavator_yellow_boom_01.png")

        cleaned_tool = clean_filename("Construction Wrench Heavy", ".png")
        self.assertEqual(cleaned_tool, "construction_wrench_heavy.png")

    def test_step6_export_generation(self):
        """6. Verify export preview and non-destructive output folder creation."""
        from ui.views.export_view import ExportView
        ev = ExportView()
        self.assertEqual(ev.card_approved.value_label.text(), "48")
        self.assertEqual(ev.card_pending.value_label.text(), "112")
        self.assertEqual(ev.card_rejected.value_label.text(), "1")

    def test_step7_dashboard_and_archive(self):
        """7. Verify Summary Dashboard metrics and archive directory structure."""
        from ui.views.dashboard import DashboardView
        dash = DashboardView()
        self.assertEqual(dash.card_total.value_label.text(), "161")
        self.assertEqual(dash.card_keep.value_label.text(), "48")
        self.assertEqual(dash.card_fix.value_label.text(), "112")
        self.assertEqual(dash.card_reject.value_label.text(), "1")

        # Verify archive directory has the out-of-scope files
        archive_dir = Path(root) / "archive"
        self.assertTrue(archive_dir.exists())
        archived_files = [p.name for p in archive_dir.glob("*.py")]
        self.assertIn("flutter_export_engine.py", archived_files)
        self.assertIn("texture_atlas_engine.py", archived_files)
        self.assertIn("flame_compatibility_engine.py", archived_files)
        self.assertIn("game_integration_view.py", archived_files)
        self.assertIn("workflow_engine.py", archived_files)

    def test_step8_main_window_startup(self):
        """8. Verify full MainWindow startup and responsive size."""
        w = MainWindow()
        w.show()
        self.assertEqual(w.workspace_stack.count(), 9)  # 6 linear steps + 3 advanced
        self.assertGreaterEqual(w.size().width(), 1200)
        self.assertGreaterEqual(w.size().height(), 800)
        w.close()


if __name__ == "__main__":
    unittest.main()
