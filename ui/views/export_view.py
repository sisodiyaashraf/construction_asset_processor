"""
Game Ready Export View (Step 5) for Construction Asset Processor.
Displays strictly verified GAME_READY assets (excluding uncleaned legacy KEEP),
provides one-click ZIP download, and supports connecting & transferring directly
into a target game project (e.g. Flutter + Flame construction_simulator).
"""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.config import OUTPUT_DIR, THEME_COLORS
from core.processors.export_processor import (
    export_zip_bundle,
    load_game_project_connection,
    query_game_ready_assets,
    resolve_game_project_subfolder,
    save_game_project_connection,
    transfer_to_game_project,
)
from ui.components.stat_card import StatCard

logger = logging.getLogger("AssetProcessor.ExportView")


class ExportView(QWidget):
    """Step 5 View: Verified Game-Ready Browser, ZIP Download, and Direct Game Project Transfer."""

    status_updated = Signal()

    SCOPE_OPTIONS = [
        ("clean_only", "Perfectly Clean Only (Pass-15 Verified, Zero Flags)"),
        ("clean_and_advisory", "Clean + Advisory Cutouts (All Pass-15 GAME_READY)"),
        ("all_legacy", "All DB Ready (Includes Legacy Uncleaned KEEP)"),
    ]

    LAYOUT_OPTIONS = [
        ("flutter_flame", "Flutter / Flame Layout (assets/images/... & assets/spritesheets/)"),
        ("flat_categories", "Flat Category Folders (<target>/<category>/)"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.default_out_dir = Path(OUTPUT_DIR) / "game_ready"
        self._loaded_assets: List[Dict[str, Any]] = []
        self._filtered_assets: List[Dict[str, Any]] = []
        self._counts: Dict[str, int] = {}
        self._initial_loaded = False
        self._build_ui()
        self._load_connection_state()

    def _build_ui(self):
        c = THEME_COLORS
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(12)

        # Header & Connection Card
        header = QFrame()
        header.setProperty("class", "card")
        h_layout = QVBoxLayout(header)
        h_layout.setContentsMargins(16, 12, 16, 12)
        h_layout.setSpacing(10)

        top_title_row = QHBoxLayout()
        title = QLabel("📦 Game-Ready Assets — Download & Direct Game Project Transfer")
        title.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {c['accent_primary']};")
        top_title_row.addWidget(title)
        top_title_row.addStretch()

        self.lbl_conn_badge = QLabel("⚪ Checking project connection...")
        self.lbl_conn_badge.setStyleSheet("font-size: 11px; font-weight: 600; padding: 3px 8px; border-radius: 4px;")
        top_title_row.addWidget(self.lbl_conn_badge)
        h_layout.addLayout(top_title_row)

        # Connected Game Project Row
        conn_row = QHBoxLayout()
        conn_row.setSpacing(8)
        conn_row.addWidget(QLabel("Game Project Folder:"))
        self.target_input = QLineEdit()
        self.target_input.setPlaceholderText("Select your Flutter/Flame, Unity, Godot, or export folder...")
        self.target_input.editingFinished.connect(self._on_connection_edited)
        conn_row.addWidget(self.target_input, stretch=1)

        self.btn_connect = QPushButton("🔗 Connect Project...")
        self.btn_connect.setCursor(Qt.PointingHandCursor)
        self.btn_connect.clicked.connect(self._browse_target)
        conn_row.addWidget(self.btn_connect)

        self.btn_open_folder = QPushButton("📂 Open Folder")
        self.btn_open_folder.setCursor(Qt.PointingHandCursor)
        self.btn_open_folder.clicked.connect(self._open_connected_folder)
        conn_row.addWidget(self.btn_open_folder)
        h_layout.addLayout(conn_row)

        # Scope & Layout Controls Row
        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)
        filter_row.addWidget(QLabel("Ready Scope:"))
        self.scope_combo = QComboBox()
        for key, label in self.SCOPE_OPTIONS:
            self.scope_combo.addItem(label, key)
        self.scope_combo.currentIndexChanged.connect(self.refresh_preview)
        filter_row.addWidget(self.scope_combo, stretch=1)

        filter_row.addWidget(QLabel("Folder Layout:"))
        self.layout_combo = QComboBox()
        for key, label in self.LAYOUT_OPTIONS:
            self.layout_combo.addItem(label, key)
        self.layout_combo.currentIndexChanged.connect(self._on_layout_changed)
        filter_row.addWidget(self.layout_combo, stretch=1)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 Filter filename / category...")
        self.search_input.setFixedWidth(210)
        self.search_input.textChanged.connect(self._apply_search_filter)
        filter_row.addWidget(self.search_input)
        h_layout.addLayout(filter_row)

        # Action Buttons Row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.btn_preview = QPushButton("🔄 Refresh List")
        self.btn_preview.setCursor(Qt.PointingHandCursor)
        self.btn_preview.clicked.connect(self.refresh_preview)
        btn_row.addWidget(self.btn_preview)

        self.btn_select_all = QPushButton("☑ Select All")
        self.btn_select_all.setCursor(Qt.PointingHandCursor)
        self.btn_select_all.clicked.connect(lambda: self._set_all_checked(True))
        btn_row.addWidget(self.btn_select_all)

        self.btn_select_none = QPushButton("☐ Deselect All")
        self.btn_select_none.setCursor(Qt.PointingHandCursor)
        self.btn_select_none.clicked.connect(lambda: self._set_all_checked(False))
        btn_row.addWidget(self.btn_select_none)

        btn_row.addStretch()

        self.btn_download_zip = QPushButton("📥 Download ZIP Bundle...")
        self.btn_download_zip.setCursor(Qt.PointingHandCursor)
        self.btn_download_zip.setStyleSheet(
            "background-color: #2563EB; color: white; font-weight: 700; padding: 7px 16px; border-radius: 4px; font-size: 12px;"
        )
        self.btn_download_zip.clicked.connect(self.execute_zip_download)
        btn_row.addWidget(self.btn_download_zip)

        self.btn_export = QPushButton("🚀 Direct Transfer to Game Project")
        self.btn_export.setCursor(Qt.PointingHandCursor)
        self.btn_export.setStyleSheet(
            f"background-color: {c['status_success']}; color: #0D1117; font-weight: 700; padding: 7px 18px; border-radius: 4px; font-size: 12px;"
        )
        self.btn_export.clicked.connect(self.execute_export)
        btn_row.addWidget(self.btn_export)

        h_layout.addLayout(btn_row)
        layout.addWidget(header)

        # Metrics Row
        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(10)
        self.card_clean_total = StatCard("Perfectly Clean", "0", "Zero-flag ready", "✅", accent_color=c["status_success"])
        self.card_clean_parents = StatCard("Clean Standalone", "0", "Scenes / Heroes / Sheet", "🖼️", accent_color="#38BDF8")
        self.card_advisory = StatCard("Advisory Cutouts", "0", "Small / 70-85% conf", "⚡", accent_color=c["status_warning"])
        self.card_legacy = StatCard("Legacy Excluded", "0", "Old uncleaned KEEP", "🛡️", accent_color=c["text_muted"])
        for card in (self.card_clean_total, self.card_clean_parents, self.card_advisory, self.card_legacy):
            metrics_row.addWidget(card)
        layout.addLayout(metrics_row)

        # Split Body: Table (left) + Live Asset Preview (right)
        splitter = QSplitter(Qt.Horizontal)

        self.table = QTableWidget()
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels(["Use", "ID", "Target Filename", "QA Tier", "Project Subfolder", "Resolution", "Conf"])
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(28)
        hdr = self.table.horizontalHeader()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, QHeaderView.Fixed)
        hdr.setSectionResizeMode(1, QHeaderView.Fixed)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.Interactive)
        hdr.setSectionResizeMode(4, QHeaderView.Interactive)
        hdr.setSectionResizeMode(5, QHeaderView.Fixed)
        hdr.setSectionResizeMode(6, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 42)
        self.table.setColumnWidth(1, 58)
        self.table.setColumnWidth(3, 92)
        self.table.setColumnWidth(4, 185)
        self.table.setColumnWidth(5, 95)
        self.table.setColumnWidth(6, 65)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        self.table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {c['bg_card']};
                border: 1px solid {c['border_subtle']};
                border-radius: 4px;
            }}
            QHeaderView::section {{
                background-color: {c['bg_toolbar']};
                color: {c['text_secondary']};
                font-weight: 600;
                padding: 6px;
            }}
        """)
        splitter.addWidget(self.table)

        preview_frame = QFrame()
        preview_frame.setMinimumWidth(260)
        preview_frame.setStyleSheet(f"background-color: {c['bg_card']}; border: 1px solid {c['border_subtle']}; border-radius: 6px;")
        pv_layout = QVBoxLayout(preview_frame)
        pv_layout.setContentsMargins(12, 12, 12, 12)
        pv_layout.setSpacing(8)

        pv_hdr = QLabel("Selected Asset Preview")
        pv_hdr.setStyleSheet(f"font-weight: 700; font-size: 12px; color: {c['text_primary']};")
        pv_layout.addWidget(pv_hdr)

        self.preview_img = QLabel("Click any row to inspect")
        self.preview_img.setAlignment(Qt.AlignCenter)
        self.preview_img.setMinimumSize(230, 220)
        self.preview_img.setStyleSheet("background-color: #161B22; border: 1px solid #30363D; border-radius: 4px;")
        pv_layout.addWidget(self.preview_img, stretch=1)

        self.preview_meta = QLabel("No asset selected")
        self.preview_meta.setWordWrap(True)
        self.preview_meta.setStyleSheet(f"font-size: 11px; color: {c['text_secondary']};")
        pv_layout.addWidget(self.preview_meta)

        splitter.addWidget(preview_frame)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, stretch=1)

    def _load_connection_state(self):
        conn = load_game_project_connection()
        self.target_input.setText(conn.get("project_path", str(self.default_out_dir)))
        layout_mode = conn.get("layout_mode", "flutter_flame")
        idx = self.layout_combo.findData(layout_mode)
        if idx >= 0:
            self.layout_combo.blockSignals(True)
            self.layout_combo.setCurrentIndex(idx)
            self.layout_combo.blockSignals(False)
        self._update_connection_badge()

    def _update_connection_badge(self):
        p = Path(self.target_input.text().strip() or str(self.default_out_dir))
        if p.is_dir():
            has_pubspec = (p / "pubspec.yaml").is_file()
            tag = "Flutter/Flame Project" if has_pubspec else "Existing Folder"
            self.lbl_conn_badge.setText(f"🟢 Connected ({tag}): {p.name}")
            self.lbl_conn_badge.setStyleSheet("background-color: rgba(16,185,129,0.16); color: #34D399; font-weight: 600; padding: 3px 8px; border-radius: 4px;")
        else:
            self.lbl_conn_badge.setText(f"🟡 New Target (will be created): {p.name}")
            self.lbl_conn_badge.setStyleSheet("background-color: rgba(245,158,11,0.16); color: #FBBF24; font-weight: 600; padding: 3px 8px; border-radius: 4px;")

    def _on_connection_edited(self):
        save_game_project_connection(self.target_input.text().strip(), self.layout_combo.currentData())
        self._update_connection_badge()
        self._apply_search_filter()

    def _on_layout_changed(self):
        save_game_project_connection(self.target_input.text().strip(), self.layout_combo.currentData())
        self._apply_search_filter()

    def _browse_target(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Connect Game Project Root or Assets Folder", self.target_input.text())
        if dir_path:
            self.target_input.setText(dir_path)
            if (Path(dir_path) / "pubspec.yaml").is_file():
                idx = self.layout_combo.findData("flutter_flame")
                if idx >= 0:
                    self.layout_combo.setCurrentIndex(idx)
            save_game_project_connection(dir_path, self.layout_combo.currentData())
            self._update_connection_badge()
            self._apply_search_filter()

    def _open_connected_folder(self):
        p = Path(self.target_input.text().strip() or str(self.default_out_dir))
        p.mkdir(parents=True, exist_ok=True)
        subprocess.run(["explorer", os.path.normpath(str(p.resolve()))], check=False)

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_initial_loaded", False):
            QTimer.singleShot(0, self._load_once)

    def _load_once(self):
        if not getattr(self, "_initial_loaded", False):
            self.refresh_preview()

    def refresh_preview(self):
        """Query verified GAME_READY assets and update table & cards."""
        self._initial_loaded = True
        scope = self.scope_combo.currentData() or "clean_only"
        assets, counts = query_game_ready_assets(scope=scope)
        self._loaded_assets = assets
        self._counts = counts

        clean_total = counts.get("clean_parents", 0) + counts.get("clean_cutouts", 0)
        self.card_clean_total.set_value(str(clean_total))
        self.card_clean_parents.set_value(str(counts.get("clean_parents", 0)))
        self.card_advisory.set_value(str(counts.get("advisory_cutouts", 0)))
        self.card_legacy.set_value(str(counts.get("legacy_keep", 0)))
        self._apply_search_filter()

    def _apply_search_filter(self):
        q = self.search_input.text().strip().lower() if hasattr(self, "search_input") else ""
        layout_mode = self.layout_combo.currentData() or "flutter_flame"

        filtered = []
        for a in self._loaded_assets:
            fn = str(a.get("_export_name") or a.get("filename") or "").lower()
            cat = str(a.get("main_category") or "").lower()
            if q and q not in fn and q not in cat:
                continue
            filtered.append(a)
        self._filtered_assets = filtered

        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(filtered))
        for row, a in enumerate(filtered):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Checked)
            self.table.setItem(row, 0, chk)

            fn = str(a.get("_export_name") or a.get("filename") or "")
            tier = str(a.get("_qa_tier") or "clean")
            tier_label = "CLEAN" if tier == "clean" else ("ADVISORY" if tier == "advisory" else "LEGACY_KEEP")
            sub = resolve_game_project_subfolder(a, layout_mode=layout_mode)
            dims = f"{int(a.get('width') or 0)}×{int(a.get('height') or 0)}"
            conf = f"{float(a.get('pipeline_confidence') or a.get('confidence_score') or 95.0):.1f}%"

            self.table.setItem(row, 1, QTableWidgetItem(str(a["id"])))
            self.table.setItem(row, 2, QTableWidgetItem(fn))
            self.table.setItem(row, 3, QTableWidgetItem(tier_label))
            self.table.setItem(row, 4, QTableWidgetItem(sub))
            self.table.setItem(row, 5, QTableWidgetItem(dims))
            self.table.setItem(row, 6, QTableWidgetItem(conf))
        self.table.setUpdatesEnabled(True)

    def _set_all_checked(self, checked: bool):
        state = Qt.Checked if checked else Qt.Unchecked
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None:
                item.setCheckState(state)

    def _get_selected_assets(self) -> List[Dict[str, Any]]:
        chosen = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None and item.checkState() == Qt.Checked and row < len(self._filtered_assets):
                chosen.append(self._filtered_assets[row])
        return chosen

    def _on_row_selected(self):
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return
        row = rows[0].row()
        if row < 0 or row >= len(self._filtered_assets):
            return
        a = self._filtered_assets[row]
        src_p = Path(a.get("_resolved_src") or "")
        if src_p.is_file():
            pix = QPixmap(str(src_p))
            if not pix.isNull():
                self.preview_img.setPixmap(pix.scaled(225, 225, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                self.preview_img.setText("Preview unavailable")
        else:
            self.preview_img.setText("File missing")

        self.preview_meta.setText(
            f"Asset #{a['id']} ({a.get('_qa_tier', 'clean').upper()})\n"
            f"Category: {a.get('main_category', 'other')} | {a.get('composition_type', '')}\n"
            f"Parent Verdict: {a.get('_parent_verdict', '')}\n"
            f"Source: {src_p.name}"
        )

    def execute_zip_download(self):
        """Export selected game-ready assets as a downloadable ZIP bundle."""
        selected = self._get_selected_assets()
        if not selected:
            QMessageBox.information(self, "No Assets Selected", "Select at least one asset to download.")
            return

        default_zip = str(Path(OUTPUT_DIR) / f"game_ready_assets_{len(selected)}.zip")
        zip_path_str, _ = QFileDialog.getSaveFileName(self, "Save Game-Ready Assets ZIP", default_zip, "ZIP Archives (*.zip)")
        if not zip_path_str:
            return

        layout_mode = self.layout_combo.currentData() or "flutter_flame"
        summary = export_zip_bundle(selected, Path(zip_path_str), layout_mode=layout_mode)
        size_mb = summary["zip_bytes"] / (1024.0 * 1024.0)
        QMessageBox.information(
            self,
            "ZIP Bundle Ready",
            f"Packaged {summary['exported_count']} verified game-ready assets.\n"
            f"File: {summary['zip_path']}\n"
            f"Archive Size: {size_mb:.2f} MB\n"
            f"Includes manifest.csv and game_assets_manifest.json.",
        )

    def execute_export(self):
        """Direct transfer of selected game-ready assets into the connected game project."""
        selected = self._get_selected_assets()
        if not selected:
            QMessageBox.information(self, "No Assets Selected", "Select at least one asset to transfer.")
            return

        target_str = self.target_input.text().strip() or str(self.default_out_dir)
        layout_mode = self.layout_combo.currentData() or "flutter_flame"
        save_game_project_connection(target_str, layout_mode)
        self._update_connection_badge()

        summary = transfer_to_game_project(selected, Path(target_str), layout_mode=layout_mode)
        QMessageBox.information(
            self,
            "Game Project Transfer Complete",
            f"Target Project: {summary['target_root']}\n"
            f"Copied (new/updated): {summary['copied']}\n"
            f"Already synced (same MD5): {summary['skipped_unchanged']}\n"
            f"Verified MD5 & PNG integrity: {summary['verified']}/{summary['total_processed']}\n"
            f"Failed: {len(summary['failed'])}\n\n"
            f"Manifest: {summary['manifest_json']}",
        )
        self.status_updated.emit()
