"""
Main Application Window
Construction Asset Processor
Assembles the Left Sidebar, Top Toolbar, Central Workspace Stack,
Right Image Inspector, and Bottom Status Bar into a cohesive desktop app.
"""

import os
import subprocess
from pathlib import Path
from typing import Dict
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QHBoxLayout, QMainWindow, QSplitter,
    QStackedWidget, QVBoxLayout, QWidget
)

from app.config import (
    ADVANCED_ITEMS, APP_NAME, APP_VERSION, NAVIGATION_ITEMS,
    OUTPUT_DIR, THEME_COLORS
)
from core.database import db
from ui.components.inspector import ImageInspector
from ui.components.sidebar import Sidebar
from ui.components.status_bar import StatusBar
from ui.components.toolbar import TopToolbar
from ui.theme import get_application_stylesheet

# Primary Two-Mode Views
from ui.views.import_view import AssetImportView
from ui.views.auto_check_view import AutoCheckView
from ui.views.tools_view import ToolsView
from ui.views.gallery_view import GalleryView
from ui.views.export_view import ExportView
from ui.components.pipeline_settings_dialog import PipelineSettingsDialog

# Optional Advanced Tools (Hidden by default under collapsible menu)
from ui.views.sprite_sheet_editor_view import SpriteSheetEditorView
from ui.views.stage13_sprite_prep_view import Stage13SpritePrepView
from ui.views.asset_optimization_view import AssetOptimizationView


class MainWindow(QMainWindow):
    """Primary application window hosting modular views, status and inspector panels."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} — {APP_VERSION}")
        self.resize(1400, 880)
        self.setMinimumSize(1100, 700)

        # Set Window Icon
        icon_path = Path(__file__).resolve().parent.parent / "app" / "assets" / "app_icon.ico"
        if not icon_path.exists():
            icon_path = Path(__file__).resolve().parent.parent / "app_icon.ico"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        # Apply global theme stylesheet
        self.setStyleSheet(get_application_stylesheet())

        # Main Root Layout
        root_widget = QWidget()
        self.setCentralWidget(root_widget)
        root_layout = QVBoxLayout(root_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Top Toolbar
        self.toolbar = TopToolbar(self)
        root_layout.addWidget(self.toolbar)

        # 2. Main Middle Workspace Area (Sidebar + Splitter[Workspace Stack, Inspector])
        middle_container = QWidget()
        middle_layout = QHBoxLayout(middle_container)
        middle_layout.setContentsMargins(0, 0, 0, 0)
        middle_layout.setSpacing(0)

        # 2a. Left Navigation Sidebar (collapsible compact / expanded)
        self.sidebar = Sidebar(self)
        middle_layout.addWidget(self.sidebar)

        # 2b. Central Splitter (Stacked Workspace + Right Inspector)
        self.workspace_splitter = QSplitter(Qt.Horizontal)
        self.workspace_splitter.setHandleWidth(1)

        self.workspace_stack = QStackedWidget()

        # Step 1: Import (Index 0)
        self.import_view = AssetImportView(self)
        self.workspace_stack.addWidget(self.import_view)

        # Step 2: Auto Pipeline (Index 1) - Mode A
        self.auto_check_view = AutoCheckView(self)
        self.workspace_stack.addWidget(self.auto_check_view)

        # Step 3: Separate Tools (Index 2) - Mode B
        self.tools_view = ToolsView(self)
        self.workspace_stack.addWidget(self.tools_view)

        # Step 4: Review Queue (Index 3)
        self.gallery_view = GalleryView(self)
        self.workspace_stack.addWidget(self.gallery_view)
        self.review_view = self.gallery_view

        # Step 5: Export (Index 4) - Non-destructive Game Ready Export
        self.export_view = ExportView(self)
        self.workspace_stack.addWidget(self.export_view)

        # --- Optional Advanced Tools (Indices 5, 6, 7, 8) ---
        # Advanced Tool 1: Dump Truck Studio (Phase 1-6)
        from ui.views.dump_truck_organizer_view import DumpTruckOrganizerView
        self.dump_truck_organizer_view = DumpTruckOrganizerView(self)
        self.workspace_stack.addWidget(self.dump_truck_organizer_view)

        # Advanced Tool 2: Sprite Sheet Editor
        self.sprite_sheet_editor_view = SpriteSheetEditorView(self)
        self.workspace_stack.addWidget(self.sprite_sheet_editor_view)

        # Advanced Tool 3: Excavator Studio (Stage 13)
        self.stage13_sprite_prep_view = Stage13SpritePrepView(self)
        self.workspace_stack.addWidget(self.stage13_sprite_prep_view)

        # Advanced Tool 4: Image Optimization
        self.asset_optimization_view = AssetOptimizationView(self)
        self.workspace_stack.addWidget(self.asset_optimization_view)

        # Aliases for sub-tabs for backward compatibility
        self.classification_view = self.auto_check_view.classification_view
        self.text_detection_view = self.auto_check_view.text_detection_view
        self.watermark_review_view = self.auto_check_view.watermark_review_view
        self.workflow_view = self.auto_check_view
        self.dashboard_view = self.auto_check_view

        self.workspace_splitter.addWidget(self.workspace_stack)

        # 2c. Right Asset Inspector Panel
        self.inspector = ImageInspector(self)
        self.workspace_splitter.addWidget(self.inspector)

        self.workspace_splitter.setCollapsible(0, False)
        self.workspace_splitter.setCollapsible(1, True)
        self.workspace_splitter.setStretchFactor(0, 1)
        self.workspace_splitter.setStretchFactor(1, 0)
        self.workspace_splitter.setSizes([1050, 290])

        middle_layout.addWidget(self.workspace_splitter, stretch=1)

        root_layout.addWidget(middle_container, stretch=1)

        # 3. Bottom Status Bar
        self.status_bar = StatusBar(self)
        root_layout.addWidget(self.status_bar)

        # Connect Event Signals
        self._wire_signals()

        # Update initial metrics
        self._refresh_system_metrics()

    def _wire_signals(self):
        """Bind UI events across components."""
        # Navigation & Sidebar
        self.sidebar.navigation_changed.connect(self._on_navigation_changed)
        self.sidebar.collapsed_changed.connect(self._on_sidebar_collapsed_changed)

        # Toolbar Actions
        self.toolbar.toggle_sidebar_clicked.connect(self.sidebar.toggle_compact_mode)
        self.toolbar.workflow_clicked.connect(self._nav_to_workflow)
        self.toolbar.import_clicked.connect(self._nav_to_import)
        self.toolbar.refresh_clicked.connect(self._refresh_all)
        self.toolbar.open_output_clicked.connect(self._open_output_dir)
        self.toolbar.settings_clicked.connect(self._open_pipeline_settings)
        self.toolbar.toggle_inspector_clicked.connect(self._toggle_inspector)

        # Inspector Actions
        self.inspector.close_requested.connect(lambda: self.inspector.setVisible(False))
        self.inspector.asset_status_updated.connect(self._on_asset_status_updated)

        # Step 1: Import Signals
        self.import_view.asset_selected.connect(self._inspect_asset)
        self.import_view.import_completed.connect(self._on_import_completed)
        self.import_view.navigate_to_step.connect(self.sidebar.select_index)

        # Step 2: Auto Pipeline Signals
        self.auto_check_view.status_updated.connect(self._refresh_all)

        # Step 3: Separate Tools Signals
        self.tools_view.asset_updated.connect(lambda aid: self._refresh_all())

        # Step 4: Review Queue Signals
        self.gallery_view.asset_selected.connect(self._inspect_asset)
        self.gallery_view.status_updated.connect(self._refresh_all)

        # Step 5: Export Signals
        self.export_view.status_updated.connect(self._refresh_all)

        # Advanced Tools Signals
        self.sprite_sheet_editor_view.status_updated.connect(self._refresh_all)
        self.asset_optimization_view.status_updated.connect(self._refresh_all)

    def _on_navigation_changed(self, page_id: str, index: int):
        """Handle screen switching across the 6 steps and optional advanced tools."""
        self.workspace_stack.setCurrentIndex(index)
        if index < len(NAVIGATION_ITEMS):
            title = NAVIGATION_ITEMS[index]["title"]
        elif index < len(NAVIGATION_ITEMS) + len(ADVANCED_ITEMS):
            title = ADVANCED_ITEMS[index - len(NAVIGATION_ITEMS)]["title"]
        else:
            title = "View"
        self.toolbar.set_breadcrumb(title)

        # Auto-hide generic inspector on views with dedicated right inspectors (e.g. Sprite Prep Studio)
        if index == 7:  # Excavator Studio
            self.inspector.setVisible(False)
        else:
            self.inspector.setVisible(True)

        if index == 0:
            pass  # Step 1: Import
        elif index == 1:
            self.auto_check_view.refresh()  # Step 2: Auto Pipeline
        elif index == 2:
            self.tools_view.refresh_assets()  # Step 3: Separate Tools
        elif index == 3:
            self.gallery_view.reload_gallery()  # Step 4: Review Queue
        elif index == 4:
            self.export_view.refresh_preview()  # Step 5: Export
        elif index == 5:
            self.sprite_sheet_editor_view.refresh()  # Advanced: Sprite Sheet Editor
        elif index == 6:
            self.stage13_sprite_prep_view.refresh_data()  # Advanced: Excavator Studio
        elif index == 7:
            self.asset_optimization_view.refresh_all()  # Advanced: Image Optimization
        self._refresh_system_metrics()

    def _open_pipeline_settings(self):
        """Open modal settings dialog for Auto Pipeline."""
        dlg = PipelineSettingsDialog(self)
        dlg.exec()

    def _switch_to_view_index(self, index: int):
        """Programmatically switch sidebar and workspace to given view index."""
        total_items = len(NAVIGATION_ITEMS) + len(ADVANCED_ITEMS)
        if 0 <= index < total_items:
            page_id = NAVIGATION_ITEMS[index]["id"] if index < len(NAVIGATION_ITEMS) else ADVANCED_ITEMS[index - len(NAVIGATION_ITEMS)]["id"]
            self.sidebar.select_index(index)
            self._on_navigation_changed(page_id, index)

    def _nav_to_auto_check(self):
        """Quick jump to Step 2: Auto Check view."""
        self._switch_to_view_index(1)

    def _nav_to_workflow(self):
        """Quick jump to Step 2: Auto Check view."""
        self._nav_to_auto_check()

    def _on_sidebar_collapsed_changed(self, collapsed: bool):
        mode_str = "Compact (icons only)" if collapsed else "Expanded"
        self.status_bar.set_status(f"Sidebar set to {mode_str} mode.", "info")

    def _nav_to_import(self):
        """Quick jump to Step 1: Import view."""
        self._switch_to_view_index(0)

    def _nav_to_gallery(self):
        """Quick jump to Step 3: Review view."""
        self._switch_to_view_index(2)

    def _inspect_asset(self, asset_dict: Dict):
        """Open and populate the right inspector with given asset."""
        self.inspector.setVisible(True)
        self.inspector.inspect_asset(asset_dict)

    def _toggle_inspector(self):
        """Toggle right panel visibility."""
        self.inspector.setVisible(not self.inspector.isVisible())

    def _open_output_dir(self):
        """Open output directory in file explorer."""
        p = Path(OUTPUT_DIR)
        if not p.exists():
            p.mkdir(parents=True, exist_ok=True)
        subprocess.run(["explorer", os.path.normpath(str(p.resolve()))], check=False)

    def _refresh_active_view(self):
        """Refresh only the currently visible workspace view to maintain high UI responsiveness."""
        current = self.workspace_stack.currentWidget()
        if current == getattr(self, "auto_check_view", None):
            self.auto_check_view.refresh()
        elif current == getattr(self, "gallery_view", None):
            self.gallery_view.reload_gallery()
        elif current == getattr(self, "fix_view", None):
            self.fix_view.refresh()
        elif current == getattr(self, "renaming_view", None):
            self.renaming_view.refresh()
        elif current == getattr(self, "export_view", None):
            self.export_view.refresh_preview()
        elif current == getattr(self, "sprite_sheet_editor_view", None):
            self.sprite_sheet_editor_view.refresh()
        elif current == getattr(self, "stage13_sprite_prep_view", None):
            self.stage13_sprite_prep_view.refresh_data()
        elif current == getattr(self, "asset_optimization_view", None):
            self.asset_optimization_view.refresh_all()
        self._refresh_system_metrics()

    def _refresh_all(self):
        """Manual user refresh via toolbar button."""
        self._refresh_active_view()
        self.status_bar.set_status("Active view and database statistics synchronized.", "success")

    def _on_asset_status_updated(self, asset_id: int, new_status: str):
        """Handle status change in inspector without freezing background views."""
        self._refresh_active_view()
        self.status_bar.set_status(f"Asset #{asset_id} updated to {new_status.capitalize()}.", "info")

    def _on_import_completed(self, summary: Dict):
        """Handle completed scan batch."""
        self.gallery_view.reload_gallery()
        if hasattr(self, "auto_check_view"):
            self.auto_check_view.refresh()
        if hasattr(self, "fix_view"):
            self.fix_view.refresh()
        if hasattr(self, "renaming_view"):
            self.renaming_view.refresh()
        if hasattr(self, "export_view"):
            self.export_view.refresh_preview()
        self._refresh_system_metrics()
        self.status_bar.set_status(
            f"Import complete: {summary['new_imported']} added, {summary['updated']} updated.",
            "success"
        )

    def _refresh_system_metrics(self):
        """Sync bottom status bar with real database values."""
        stats = db.get_dashboard_stats()
        self.status_bar.update_metrics(stats["total_images"], stats["total_storage_formatted"])

    def closeEvent(self, event):
        """Clean up background workers on window close."""
        for attr in ["import_view", "classification_view", "auto_check_view", "collection_splitter_view"]:
            v = getattr(self, attr, None)
            if v and hasattr(v, "worker") and v.worker and v.worker.isRunning():
                cancel_fn = getattr(v.worker, "request_cancel", getattr(v.worker, "cancel", None))
                if cancel_fn:
                    cancel_fn()
                v.worker.wait(1500)
        if hasattr(self, "asset_optimization_view"):
            if getattr(self.asset_optimization_view, "opt_worker", None) and self.asset_optimization_view.opt_worker.isRunning():
                self.asset_optimization_view.opt_worker.cancel()
                self.asset_optimization_view.opt_worker.wait(1500)
            if getattr(self.asset_optimization_view, "val_worker", None) and self.asset_optimization_view.val_worker.isRunning():
                self.asset_optimization_view.val_worker.cancel()
                self.asset_optimization_view.val_worker.wait(1500)
        if hasattr(self, "stage13_sprite_prep_view"):
            self.stage13_sprite_prep_view.cleanup_workers()
        event.accept()
