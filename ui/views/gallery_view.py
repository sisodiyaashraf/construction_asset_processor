"""
Gallery View Component (Step 3: Review Screen)
Fast gallery with big filter tabs: All / Keep / Needs Fix / Reject / Duplicates / Text / Watermark / Unreviewed.
Keyboard shortcuts: K = keep, F = needs fix, R = reject, arrows = next/previous.
Live counters, bulk actions, and side-by-side duplicate review.
"""

import math
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
from PySide6.QtCore import QEvent, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QClipboard, QGuiApplication, QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QScrollArea,
    QSplitter, QStackedWidget, QVBoxLayout, QWidget
)

from app.config import THEME_COLORS
from core.database import db
from ui.components.duplicate_dialog import DuplicateInspectorDialog
from ui.components.gallery_card import GalleryCard
from ui.components.gallery_filter_panel import GalleryFilterPanel
from ui.components.gallery_table import GalleryTable
from ui.components.gallery_toolbar import GalleryToolbar


class FlowGridContainer(QWidget):
    """Container widget that arranges GalleryCards dynamically based on available width."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid_layout = QGridLayout(self)
        self.grid_layout.setContentsMargins(10, 10, 10, 10)
        self.grid_layout.setSpacing(12)
        self.grid_layout.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.cards: List[GalleryCard] = []

    def set_cards(self, cards: List[GalleryCard]):
        """Clear existing and populate with new cards."""
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self.cards = cards
        self._relayout()

    def _relayout(self):
        """Calculate column count and place cards in a grid."""
        if not self.cards:
            return
        avail_width = max(self.width() - 30, 360)
        card_w = self.cards[0].CARD_WIDTH + 12 if self.cards else (GalleryCard.CARD_WIDTH + 12)
        cols = max(1, avail_width // card_w)

        for idx, card in enumerate(self.cards):
            r = idx // cols
            c = idx % cols
            self.grid_layout.addWidget(card, r, c)

    def resizeEvent(self, event: QResizeEvent):
        super().resizeEvent(event)
        self._relayout()


class GalleryView(QWidget):
    """Step 3 Review Gallery with big filter tabs, keyboard shortcuts, and live counters."""

    asset_selected = Signal(dict)
    status_updated = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)

        # Internal Query & Pagination State
        self.current_page = 1
        self.page_size = 48
        self.total_matching = 0
        self.current_sort = "filename_asc"
        self.search_query = ""
        self.active_tab_filter = "all"
        self.selected_ids: Set[int] = set()
        self.last_clicked_id: Optional[int] = None
        self.current_assets: List[Dict[str, Any]] = []
        self.current_view_mode = "grid"
        self.card_size_mode = "medium"

        # Main Layout
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. Top Gallery Toolbar
        self.toolbar = GalleryToolbar(self)
        self.toolbar.search_changed.connect(self._on_search_changed)
        self.toolbar.collection_changed.connect(self._on_collection_changed)
        self.toolbar.sort_changed.connect(self._on_sort_changed)
        self.toolbar.size_changed.connect(self._on_size_changed)
        self.toolbar.view_toggled.connect(self._on_view_toggled)
        self.toolbar.refresh_clicked.connect(self.reload_gallery)
        self.toolbar.bulk_action_triggered.connect(self._on_bulk_action)
        main_layout.addWidget(self.toolbar)

        # 2. Big Filter Tabs Bar & Live Counter Pill
        self.tabs_bar = self._create_filter_tabs_bar()
        main_layout.addWidget(self.tabs_bar)

        # 3. Middle Body: Splitter (Filter Panel | Content Workspace)
        body_splitter = QSplitter(Qt.Horizontal)
        body_splitter.setHandleWidth(1)

        # 3a. Filter Sidebar
        self.filter_panel = GalleryFilterPanel(self)
        self.filter_panel.filters_changed.connect(self._on_filters_changed)
        body_splitter.addWidget(self.filter_panel)

        # 3b. Central Workspace Stack (Grid vs List) + Bottom Pagination
        center_widget = QWidget()
        center_layout = QVBoxLayout(center_widget)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(0)

        self.workspace_stack = QStackedWidget()

        # Grid View (View 0)
        self.grid_scroll = QScrollArea()
        self.grid_scroll.setWidgetResizable(True)
        self.grid_scroll.setFrameShape(QFrame.NoFrame)
        self.grid_container = FlowGridContainer()
        self.grid_scroll.setWidget(self.grid_container)
        self.workspace_stack.addWidget(self.grid_scroll)

        # List View (View 1)
        self.table_view = GalleryTable(self)
        self.table_view.asset_selected.connect(self.asset_selected.emit)
        self.table_view.selection_changed_signal.connect(self._on_table_selection_changed)
        self.table_view.header_sort_requested.connect(self._on_table_sort_requested)
        self.workspace_stack.addWidget(self.table_view)

        center_layout.addWidget(self.workspace_stack, stretch=1)

        # 4. Bottom Pagination Bar
        pagination_bar = self._create_pagination_bar()
        center_layout.addWidget(pagination_bar)

        body_splitter.addWidget(center_widget)
        body_splitter.setStretchFactor(0, 0)
        body_splitter.setStretchFactor(1, 1)

        main_layout.addWidget(body_splitter, stretch=1)

        # Initial Load
        self.reload_gallery()

    def _create_filter_tabs_bar(self) -> QFrame:
        """Big linear filter tabs bar with live counter and verdict action buttons."""
        bar = QFrame()
        bar.setFixedHeight(46)
        bar.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME_COLORS['bg_toolbar']};
                border-bottom: 1px solid {THEME_COLORS['border_subtle']};
                padding: 0 10px;
            }}
        """)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(6)

        self.tab_buttons: Dict[str, QPushButton] = {}
        tabs = [
            ("all", "All"),
            ("game_ready", "✅ Game Ready"),
            ("needs_review", "⚠️ Needs Review"),
            ("needs_regenerate", "🔄 Regenerate"),
            ("rejected", "❌ Rejected"),
            ("duplicates", "👯 Duplicates"),
        ]

        self.btn_group = QButtonGroup(self)
        self.btn_group.setExclusive(True)

        for tab_id, label in tabs:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(28)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent;
                    color: {THEME_COLORS['text_secondary']};
                    font-size: 11px;
                    font-weight: 600;
                    padding: 0 10px;
                    border: 1px solid transparent;
                    border-radius: 4px;
                }}
                QPushButton:hover {{
                    background: {THEME_COLORS['bg_card_hover']};
                    color: {THEME_COLORS['text_primary']};
                }}
                QPushButton:checked {{
                    background: {THEME_COLORS['accent_primary']};
                    color: #0D1117;
                    font-weight: 700;
                    border: 1px solid {THEME_COLORS['accent_primary']};
                }}
            """)
            btn.clicked.connect(lambda checked, tid=tab_id: self._on_filter_tab_clicked(tid))
            self.tab_buttons[tab_id] = btn
            self.btn_group.addButton(btn)
            layout.addWidget(btn)

        self.tab_buttons["all"].setChecked(True)
        layout.addSpacing(10)

        # Quick Override Buttons (A / G / R)
        btn_a = QPushButton("A")
        btn_a.setToolTip("Mark Selected as GAME READY / Approved (Shortcut: A / K)")
        btn_a.setCursor(Qt.PointingHandCursor)
        btn_a.setFixedSize(26, 26)
        btn_a.setStyleSheet("background: rgba(16, 185, 129, 0.2); color: #10B981; font-weight: 700; border-radius: 4px; border: 1px solid #10B981;")
        btn_a.clicked.connect(lambda: self._apply_verdict_to_selected("GAME_READY"))
        layout.addWidget(btn_a)

        btn_g = QPushButton("G")
        btn_g.setToolTip("Mark Selected as NEEDS REGENERATE (Shortcut: G)")
        btn_g.setCursor(Qt.PointingHandCursor)
        btn_g.setFixedSize(26, 26)
        btn_g.setStyleSheet("background: rgba(168, 85, 247, 0.2); color: #A855F7; font-weight: 700; border-radius: 4px; border: 1px solid #A855F7;")
        btn_g.clicked.connect(lambda: self._apply_verdict_to_selected("NEEDS_REGENERATE"))
        layout.addWidget(btn_g)

        btn_r = QPushButton("R")
        btn_r.setToolTip("Mark Selected as REJECTED (Shortcut: R)")
        btn_r.setCursor(Qt.PointingHandCursor)
        btn_r.setFixedSize(26, 26)
        btn_r.setStyleSheet("background: rgba(239, 68, 68, 0.2); color: #EF4444; font-weight: 700; border-radius: 4px; border: 1px solid #EF4444;")
        btn_r.clicked.connect(lambda: self._apply_verdict_to_selected("REJECTED"))
        layout.addWidget(btn_r)

        # Duplicate compare button
        btn_dup_dialog = QPushButton("👯 Inspect Dups")
        btn_dup_dialog.setCursor(Qt.PointingHandCursor)
        btn_dup_dialog.setFixedHeight(26)
        btn_dup_dialog.setProperty("class", "btn_secondary")
        btn_dup_dialog.clicked.connect(self._open_duplicate_inspector)
        layout.addWidget(btn_dup_dialog)

        # Judgment & Calibration Buttons (Step 5)
        btn_agree = QPushButton("✓ Correct")
        btn_agree.setToolTip("Mark predicted verdict as CORRECT ground-truth judgment")
        btn_agree.setCursor(Qt.PointingHandCursor)
        btn_agree.setFixedHeight(26)
        btn_agree.setStyleSheet("background: rgba(16, 185, 129, 0.2); color: #10B981; font-weight: 600; border-radius: 4px; border: 1px solid #10B981; padding: 0 6px;")
        btn_agree.clicked.connect(lambda: self._mark_verdict_judgment(True))
        layout.addWidget(btn_agree)

        btn_disagree = QPushButton("✗ Incorrect")
        btn_disagree.setToolTip("Mark predicted verdict as INCORRECT ground-truth judgment")
        btn_disagree.setCursor(Qt.PointingHandCursor)
        btn_disagree.setFixedHeight(26)
        btn_disagree.setStyleSheet("background: rgba(239, 68, 68, 0.2); color: #EF4444; font-weight: 600; border-radius: 4px; border: 1px solid #EF4444; padding: 0 6px;")
        btn_disagree.clicked.connect(lambda: self._mark_verdict_judgment(False))
        layout.addWidget(btn_disagree)

        btn_calib = QPushButton("📊 Calibration")
        btn_calib.setToolTip("View calibration report: agreement between predicted verdicts and your judgments")
        btn_calib.setCursor(Qt.PointingHandCursor)
        btn_calib.setFixedHeight(26)
        btn_calib.setProperty("class", "btn_secondary")
        btn_calib.clicked.connect(self._show_calibration_report)
        layout.addWidget(btn_calib)

        layout.addStretch()

        # Live Counter Pill
        self.lbl_live_counters = QLabel("Kept: 0  |  Fix: 0  |  Reject: 0  |  Unreviewed: 0")
        self.lbl_live_counters.setStyleSheet(f"""
            font-size: 11px;
            font-weight: 600;
            color: {THEME_COLORS['text_primary']};
            background-color: {THEME_COLORS['bg_card']};
            padding: 4px 10px;
            border-radius: 12px;
            border: 1px solid {THEME_COLORS['border_subtle']};
        """)
        layout.addWidget(self.lbl_live_counters)

        return bar

    def _create_pagination_bar(self) -> QFrame:
        """Construct bottom pagination controls."""
        bar = QFrame()
        bar.setFixedHeight(44)
        bar.setStyleSheet(f"""
            background-color: {THEME_COLORS['bg_toolbar']};
            border-top: 1px solid {THEME_COLORS['border_subtle']};
            padding: 0 14px;
        """)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(14, 0, 14, 0)
        layout.setSpacing(10)

        self.lbl_page_info = QLabel("Showing 0–0 of 0 assets")
        self.lbl_page_info.setStyleSheet(f"color: {THEME_COLORS['text_secondary']}; font-size: 12px;")
        layout.addWidget(self.lbl_page_info)
        layout.addStretch()

        self.btn_first = QPushButton("⏮ First")
        self.btn_first.setProperty("class", "btn_secondary")
        self.btn_first.setCursor(Qt.PointingHandCursor)
        self.btn_first.clicked.connect(self._go_first_page)
        layout.addWidget(self.btn_first)

        self.btn_prev = QPushButton("◀ Prev")
        self.btn_prev.setProperty("class", "btn_secondary")
        self.btn_prev.setCursor(Qt.PointingHandCursor)
        self.btn_prev.clicked.connect(self._go_prev_page)
        layout.addWidget(self.btn_prev)

        self.lbl_current_page = QLabel("Page 1 of 1")
        self.lbl_current_page.setStyleSheet(f"color: {THEME_COLORS['text_primary']}; font-weight: 600; font-size: 12px;")
        layout.addWidget(self.lbl_current_page)

        self.btn_next = QPushButton("Next ▶")
        self.btn_next.setProperty("class", "btn_secondary")
        self.btn_next.setCursor(Qt.PointingHandCursor)
        self.btn_next.clicked.connect(self._go_next_page)
        layout.addWidget(self.btn_next)

        self.btn_last = QPushButton("Last ⏭")
        self.btn_last.setProperty("class", "btn_secondary")
        self.btn_last.setCursor(Qt.PointingHandCursor)
        self.btn_last.clicked.connect(self._go_last_page)
        layout.addWidget(self.btn_last)
        layout.addSpacing(12)

        lbl_size = QLabel("Per page:")
        lbl_size.setStyleSheet(f"color: {THEME_COLORS['text_muted']}; font-size: 12px;")
        layout.addWidget(lbl_size)

        self.cmb_page_size = QComboBox()
        self.cmb_page_size.addItem("24", 24)
        self.cmb_page_size.addItem("48", 48)
        self.cmb_page_size.addItem("72", 72)
        self.cmb_page_size.addItem("120", 120)
        self.cmb_page_size.addItem("All", 99999)
        self.cmb_page_size.setCurrentIndex(1)
        self.cmb_page_size.currentIndexChanged.connect(self._on_page_size_changed)
        layout.addWidget(self.cmb_page_size)

        return bar

    def _on_filter_tab_clicked(self, tab_id: str):
        """Switch active filter tab."""
        self.active_tab_filter = tab_id
        self.current_page = 1
        self.reload_gallery()

    def reload_gallery(self):
        """Fetch matching assets from SQLite with filter tabs and render."""
        stats = db.get_filter_stats()
        self.lbl_live_counters.setText(
            f"✅ Ready: {stats['game_ready']}  |  ⚠️ Review: {stats['needs_review']}  |  "
            f"🔄 Regen: {stats['needs_regenerate']}  |  ❌ Reject: {stats['rejected']}"
        )

        # Update tab button labels with counts
        if "all" in self.tab_buttons:
            self.tab_buttons["all"].setText(f"All ({stats['total']})")
        if "game_ready" in self.tab_buttons:
            self.tab_buttons["game_ready"].setText(f"✅ Ready ({stats['game_ready']})")
        if "needs_review" in self.tab_buttons:
            self.tab_buttons["needs_review"].setText(f"⚠️ Review ({stats['needs_review']})")
        if "needs_regenerate" in self.tab_buttons:
            self.tab_buttons["needs_regenerate"].setText(f"🔄 Regen ({stats['needs_regenerate']})")
        if "rejected" in self.tab_buttons:
            self.tab_buttons["rejected"].setText(f"❌ Reject ({stats['rejected']})")
        if "duplicates" in self.tab_buttons:
            self.tab_buttons["duplicates"].setText(f"👯 Dups ({stats['duplicates']})")

        # Query filtered assets
        all_filtered = db.get_filtered_assets(
            tab_filter=self.active_tab_filter,
            search_query=self.search_query,
            sort_by=self.current_sort,
            limit=99999,
            offset=0
        )
        self.total_matching = len(all_filtered)

        total_pages = max(1, math.ceil(self.total_matching / self.page_size))
        if self.current_page > total_pages:
            self.current_page = total_pages

        offset = (self.current_page - 1) * self.page_size
        self.current_assets = all_filtered[offset:offset + self.page_size]

        self.toolbar.update_counts(self.total_matching, len(self.selected_ids))

        start_idx = offset + 1 if self.total_matching > 0 else 0
        end_idx = min(offset + len(self.current_assets), self.total_matching)
        self.lbl_page_info.setText(f"Showing {start_idx}–{end_idx} of {self.total_matching} assets")
        self.lbl_current_page.setText(f"Page {self.current_page} of {total_pages}")

        self.btn_first.setEnabled(self.current_page > 1)
        self.btn_prev.setEnabled(self.current_page > 1)
        self.btn_next.setEnabled(self.current_page < total_pages)
        self.btn_last.setEnabled(self.current_page < total_pages)

        if self.current_view_mode == "grid":
            self._render_grid_view()
        else:
            self._render_list_view()

    def _render_grid_view(self):
        """Create GalleryCard widgets for current page assets."""
        cards: List[GalleryCard] = []
        for asset in self.current_assets:
            card = GalleryCard(asset, size_mode=self.card_size_mode)
            card.set_selected(asset["id"] in self.selected_ids)
            card.clicked.connect(self._on_card_clicked)
            card.status_changed.connect(self._on_card_verdict_changed)
            card.action_requested.connect(self._on_card_action_requested)
            cards.append(card)
        self.grid_container.set_cards(cards)

    def _render_list_view(self):
        """Populate the table view."""
        self.table_view.load_assets(self.current_assets)
        self.table_view.select_asset_ids(self.selected_ids)

    def _on_card_clicked(self, asset_id: int, is_ctrl: bool, is_shift: bool):
        """Handle selection events on grid cards."""
        asset_map = {a["id"]: a for a in self.current_assets}
        target_asset = asset_map.get(asset_id)

        if is_shift and self.last_clicked_id is not None:
            ids_in_order = [a["id"] for a in self.current_assets]
            try:
                idx1 = ids_in_order.index(self.last_clicked_id)
                idx2 = ids_in_order.index(asset_id)
                start, end = min(idx1, idx2), max(idx1, idx2)
                for i in range(start, end + 1):
                    self.selected_ids.add(ids_in_order[i])
            except ValueError:
                self.selected_ids.add(asset_id)
        elif is_ctrl:
            if asset_id in self.selected_ids:
                self.selected_ids.remove(asset_id)
            else:
                self.selected_ids.add(asset_id)
        else:
            self.selected_ids = {asset_id}

        self.last_clicked_id = asset_id

        for card in self.grid_container.cards:
            card.set_selected(card.asset_id in self.selected_ids)

        self.toolbar.update_counts(self.total_matching, len(self.selected_ids))
        if target_asset:
            self.asset_selected.emit(target_asset)

    def _on_table_selection_changed(self, selected_ids: List[int]):
        self.selected_ids = set(selected_ids)
        self.toolbar.update_counts(self.total_matching, len(self.selected_ids))

    def _on_card_verdict_changed(self, asset_id: int, new_verdict: str):
        """Context menu manual override."""
        db.set_filter_user_override(asset_id, new_verdict, "Manual context menu override")
        self.status_updated.emit()
        self.reload_gallery()

    def _apply_verdict_to_selected(self, verdict: str):
        """Apply manual override to all currently selected assets."""
        if not self.selected_ids:
            return
        for aid in self.selected_ids:
            db.set_filter_user_override(aid, verdict, "Bulk / Shortcut override")
        self.status_updated.emit()
        self.reload_gallery()

    def _select_adjacent_asset(self, step: int):
        """Select adjacent card on arrow key press."""
        if not self.current_assets:
            return
        ids_in_order = [a["id"] for a in self.current_assets]
        if not self.selected_ids or self.last_clicked_id not in ids_in_order:
            new_id = ids_in_order[0]
        else:
            cur_idx = ids_in_order.index(self.last_clicked_id)
            new_idx = max(0, min(len(ids_in_order) - 1, cur_idx + step))
            new_id = ids_in_order[new_idx]

        self.selected_ids = {new_id}
        self.last_clicked_id = new_id
        for card in self.grid_container.cards:
            card.set_selected(card.asset_id == new_id)
        self.toolbar.update_counts(self.total_matching, len(self.selected_ids))
        target_asset = next((a for a in self.current_assets if a["id"] == new_id), None)
        if target_asset:
            self.asset_selected.emit(target_asset)

    def keyPressEvent(self, event: QKeyEvent):
        """Support A/K (Approve), R (Reject), G (Regenerate), and Arrow navigation."""
        key = event.key()
        if key in (Qt.Key_A, Qt.Key_K):
            self._apply_verdict_to_selected("GAME_READY")
            event.accept()
            return
        elif key in (Qt.Key_G, Qt.Key_F):
            self._apply_verdict_to_selected("NEEDS_REGENERATE" if key == Qt.Key_G else "NEEDS_REVIEW")
            event.accept()
            return
        elif key == Qt.Key_R:
            self._apply_verdict_to_selected("REJECTED")
            event.accept()
            return
        elif key in (Qt.Key_Left, Qt.Key_Up):
            self._select_adjacent_asset(-1)
            event.accept()
            return
        elif key in (Qt.Key_Right, Qt.Key_Down):
            self._select_adjacent_asset(1)
            event.accept()
            return
        super().keyPressEvent(event)

    def _open_duplicate_inspector(self):
        """Open modal duplicate comparison viewer."""
        dlg = DuplicateInspectorDialog(self)
        dlg.exec()
        self.reload_gallery()

    def _mark_verdict_judgment(self, is_correct: bool):
        if not self.selected_ids:
            QMessageBox.information(self, "No Selection", "Please select at least one asset to judge verdict accuracy.")
            return
        count = 0
        for aid in self.selected_ids:
            if db.record_verdict_judgment(aid, is_correct):
                count += 1
        tag = "Correct ✓" if is_correct else "Incorrect ✗"
        self.status_updated.emit(f"Marked {count} asset(s) verdict as {tag}")
        QMessageBox.information(self, "Verdict Judgment Recorded", f"Recorded {count} asset(s) as {tag}.\nUse 'Calibration' to view agreement metrics.")

    def _show_calibration_report(self):
        calib = db.get_verdict_calibration_report()
        tot = calib["total_judged"]
        if tot == 0:
            QMessageBox.information(self, "Calibration Report", "No verdict judgments recorded yet.\nSelect assets and click '✓ Correct' or '✗ Incorrect' to provide ground-truth judgments.")
            return

        overall_pct = calib["overall_agreement_pct"]
        correct = calib["total_correct"]
        lines = [
            f"Overall Agreement: {overall_pct}% ({correct} / {tot} correct)\n",
            "Breakdown by Predicted Verdict:",
            "---------------------------------------"
        ]
        for v, stats in calib["verdict_breakdown"].items():
            lines.append(f"• {v:<16}: {stats['agreement_pct']}% ({stats['correct']}/{stats['total_judged']})")

        msg = "\n".join(lines)
        QMessageBox.information(self, "Model Calibration Report", msg)

    def _on_card_action_requested(self, action: str, asset_id: int):
        asset = db.get_asset(asset_id)
        if not asset:
            return
        orig_path = asset.get("original_path", "")
        if action == "reveal" and orig_path and os.path.exists(orig_path):
            subprocess.run(["explorer", "/select,", os.path.normpath(orig_path)], check=False)

    def _on_bulk_action(self, action_name: str):
        if action_name == "select_all":
            self.selected_ids = {a["id"] for a in self.current_assets}
            self._sync_selection_visuals()
            return
        elif action_name == "deselect_all":
            self.selected_ids.clear()
            self._sync_selection_visuals()
            return

        if not self.selected_ids:
            QMessageBox.information(self, "No Selection", "Please select at least one asset.")
            return

        if action_name in ("approve", "pending", "reject"):
            v_map = {"approve": "KEEP", "pending": "NEEDS_FIX", "reject": "REJECT"}
            self._apply_verdict_to_selected(v_map[action_name])

    def _sync_selection_visuals(self):
        self.toolbar.update_counts(self.total_matching, len(self.selected_ids))
        for card in self.grid_container.cards:
            card.set_selected(card.asset_id in self.selected_ids)
        self.table_view.select_asset_ids(self.selected_ids)

    def _on_search_changed(self, text: str):
        self.search_query = text.strip()
        self.current_page = 1
        self.reload_gallery()

    def _on_collection_changed(self, collection_id: str):
        self.current_page = 1
        self.reload_gallery()

    def _on_sort_changed(self, sort_key: str):
        self.current_sort = sort_key
        self.current_page = 1
        self.reload_gallery()

    def _on_size_changed(self, size_mode: str):
        self.card_size_mode = size_mode
        if self.current_view_mode == "grid":
            self._render_grid_view()

    def _on_view_toggled(self, mode: str):
        self.current_view_mode = mode
        self.workspace_stack.setCurrentIndex(0 if mode == "grid" else 1)
        if mode == "grid":
            self._render_grid_view()
        else:
            self._render_list_view()

    def _on_filters_changed(self, filters: dict):
        self.current_page = 1
        self.reload_gallery()

    def _on_table_sort_requested(self, col_index: int, order: Qt.SortOrder):
        col_map = {1: "filename_asc", 2: "size_desc", 3: "width_desc"}
        self.current_sort = col_map.get(col_index, "filename_asc")
        self.reload_gallery()

    def _go_first_page(self):
        self.current_page = 1
        self.reload_gallery()

    def _go_prev_page(self):
        if self.current_page > 1:
            self.current_page -= 1
            self.reload_gallery()

    def _go_next_page(self):
        self.current_page += 1
        self.reload_gallery()

    def _go_last_page(self):
        self.current_page = max(1, math.ceil(self.total_matching / self.page_size))
        self.reload_gallery()

    def _on_page_size_changed(self):
        self.page_size = self.cmb_page_size.currentData()
        self.current_page = 1
        self.reload_gallery()
