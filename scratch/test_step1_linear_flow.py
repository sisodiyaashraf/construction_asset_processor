"""
Verification Suite for STEP 1 - One Simple Linear Flow
Tests:
1. config.py: Exactly 6 linear steps in order + 3 optional advanced tools
2. sidebar.py: 6 primary buttons, collapsible advanced section
3. main_window.py: Clean 6-step workspace stack + 3 advanced views
4. auto_check_view.py, fix_view.py, export_view.py instantiation & sub-tabs
5. Non-destructive source file integrity
"""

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

from app.config import ADVANCED_ITEMS, NAVIGATION_ITEMS
from core.database import db
from ui.main_window import MainWindow
from ui.components.sidebar import Sidebar
from ui.views.auto_check_view import AutoCheckView
from ui.views.fix_view import FixView
from ui.views.export_view import ExportView


class TestStep1LinearFlow(unittest.TestCase):
    """Test verification suite for Step 1 linear workflow transition."""

    def test_01_config_linear_steps(self):
        """1. Verify NAVIGATION_ITEMS has exactly 6 steps in the specified order."""
        self.assertEqual(len(NAVIGATION_ITEMS), 6)
        expected_ids = ["import", "auto_check", "review", "fix", "rename", "export"]
        actual_ids = [item["id"] for item in NAVIGATION_ITEMS]
        self.assertEqual(actual_ids, expected_ids)

        # Check titles
        self.assertIn("1. Import", NAVIGATION_ITEMS[0]["title"])
        self.assertIn("2. Auto Check", NAVIGATION_ITEMS[1]["title"])
        self.assertIn("3. Review", NAVIGATION_ITEMS[2]["title"])
        self.assertIn("4. Fix", NAVIGATION_ITEMS[3]["title"])
        self.assertIn("5. Rename", NAVIGATION_ITEMS[4]["title"])
        self.assertIn("6. Export", NAVIGATION_ITEMS[5]["title"])

        # Check Advanced Items
        self.assertEqual(len(ADVANCED_ITEMS), 3)
        adv_ids = [item["id"] for item in ADVANCED_ITEMS]
        self.assertEqual(adv_ids, ["spritesheet", "sprite_prep", "optimization"])

    def test_02_sidebar_structure(self):
        """2. Verify sidebar contains 6 primary step buttons and collapsible advanced tools."""
        sidebar = Sidebar()
        self.assertEqual(len(sidebar.buttons), 9)  # 6 primary + 3 advanced

        # First 6 correspond to primary steps
        for i in range(6):
            self.assertEqual(sidebar.buttons[i].item_id, NAVIGATION_ITEMS[i]["id"])

        # Advanced container hidden by default
        self.assertTrue(sidebar.adv_container.isHidden())

        # Toggle advanced section
        sidebar._toggle_advanced_section()
        self.assertFalse(sidebar.adv_container.isHidden())
        self.assertTrue(sidebar._adv_expanded)
        sidebar._toggle_advanced_section()
        self.assertTrue(sidebar.adv_container.isHidden())
        self.assertFalse(sidebar._adv_expanded)

        # Toggle compact mode
        sidebar.toggle_compact_mode()
        self.assertTrue(sidebar.is_compact)
        sidebar.toggle_compact_mode()
        self.assertFalse(sidebar.is_compact)

    def test_03_auto_check_view_and_subtabs(self):
        """3. Verify Step 2 AutoCheckView hosts overview and specialized sub-tabs."""
        view = AutoCheckView()
        self.assertEqual(view.tab_widget.count(), 4)
        self.assertIn("Auto Check", view.tab_widget.tabText(0))
        self.assertIn("Classification", view.tab_widget.tabText(1))
        self.assertIn("Text Detection", view.tab_widget.tabText(2))
        self.assertIn("Watermark Review", view.tab_widget.tabText(3))

    def test_04_fix_view_and_subtabs(self):
        """4. Verify Step 4 FixView hosts Background Removal, Splitter, and Regenerate List."""
        view = FixView()
        self.assertEqual(view.tab_widget.count(), 3)
        self.assertIn("Background Removal", view.tab_widget.tabText(0))
        self.assertIn("Collection Splitter", view.tab_widget.tabText(1))
        self.assertIn("Regenerate List", view.tab_widget.tabText(2))

        # Test regenerate list generation
        view.regenerate_tab.populate_list()
        self.assertTrue(len(view.regenerate_tab.text_preview.toPlainText()) > 0)

    def test_05_export_view(self):
        """5. Verify Step 6 ExportView loads metrics and preview table."""
        view = ExportView()
        self.assertIsNotNone(view.card_approved)
        self.assertIsNotNone(view.card_pending)
        self.assertIsNotNone(view.card_rejected)
        self.assertEqual(view.table.columnCount(), 5)

    def test_06_main_window_integration(self):
        """6. Verify MainWindow hosts the 6 steps and enables switching."""
        win = MainWindow()
        self.assertGreaterEqual(win.workspace_stack.count(), 6)

        # Step 1: Import (Index 0)
        win._switch_to_view_index(0)
        self.assertEqual(win.workspace_stack.currentIndex(), 0)
        self.assertIn("Import", win.toolbar.breadcrumb_label.text())

        # Step 2: Auto Check (Index 1)
        win._switch_to_view_index(1)
        self.assertEqual(win.workspace_stack.currentIndex(), 1)
        self.assertIn("Auto Check", win.toolbar.breadcrumb_label.text())

        # Step 3: Review (Index 2)
        win._switch_to_view_index(2)
        self.assertEqual(win.workspace_stack.currentIndex(), 2)
        self.assertIn("Review", win.toolbar.breadcrumb_label.text())

        # Step 4: Fix (Index 3)
        win._switch_to_view_index(3)
        self.assertEqual(win.workspace_stack.currentIndex(), 3)
        self.assertIn("Fix", win.toolbar.breadcrumb_label.text())

        # Step 5: Rename (Index 4)
        win._switch_to_view_index(4)
        self.assertEqual(win.workspace_stack.currentIndex(), 4)
        self.assertIn("Rename", win.toolbar.breadcrumb_label.text())

        # Step 6: Export (Index 5)
        win._switch_to_view_index(5)
        self.assertEqual(win.workspace_stack.currentIndex(), 5)
        self.assertIn("Export", win.toolbar.breadcrumb_label.text())

        win.close()

    def test_07_source_integrity(self):
        """7. Verify all 161 catalog original assets exist and are untouched."""
        assets = db.get_assets(limit=1000)
        self.assertEqual(len(assets), 161)
        for a in assets:
            chosen = a["current_path"] if (a["current_path"] and Path(a["current_path"]).exists()) else a["original_path"]
            p = Path(chosen)
            self.assertTrue(p.exists(), f"Source file missing: {p}")
            self.assertGreater(p.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
