"""
Step 2: Auto Check View
Hosts the primary automated filter scan runner and sub-tabs for
detailed inspection of classification, text, and watermark detections.
"""

import time
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QProgressBar, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget
)

from app.config import THEME_COLORS
from core.auto_check_engine import AutoCheckWorker
from core.database import db
from ui.components.stat_card import StatCard
from ui.views.classification_view import ClassificationView
from ui.views.text_detection_view import TextDetectionView
from ui.views.watermark_review_view import WatermarkReviewView


class AutoCheckOverviewTab(QWidget):
    """Overview panel with single-click scanner trigger, Pause/Resume/Cancel, and live telemetry."""

    scan_finished = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.worker: AutoCheckWorker = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Header card
        header_card = QFrame()
        header_card.setProperty("class", "card")
        h_layout = QVBoxLayout(header_card)
        h_layout.setContentsMargins(18, 14, 18, 14)
        h_layout.setSpacing(6)

        title = QLabel("⚡ Automated Asset Filter Scanner")
        title.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {THEME_COLORS['accent_primary']};")
        h_layout.addWidget(title)

        desc = QLabel(
            "Runs all checks in one background pass with Pause/Resume/Cancel:\n"
            "• Visual Category Classification  • Exact SHA-256 & Perceptual dHash Duplicates\n"
            "• Text, Numbers & Label Detection • Watermark & Attribution Candidates\n"
            "• Composition (Single / Multi / Sprite) • Quality (Blur, solid backgrounds, transparency)\n\n"
            "Every image receives an automated suggested verdict: KEEP, NEEDS FIX, or REJECT."
        )
        desc.setStyleSheet(f"font-size: 12px; color: {THEME_COLORS['text_secondary']}; line-height: 1.4;")
        h_layout.addWidget(desc)

        # Action Buttons Row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.btn_run_scan = QPushButton("▶ Run Full Auto Check Scan")
        self.btn_run_scan.setCursor(Qt.PointingHandCursor)
        self.btn_run_scan.setFixedHeight(34)
        self.btn_run_scan.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME_COLORS['accent_primary']};
                color: #0D1117;
                font-weight: 700;
                font-size: 12px;
                padding: 0 18px;
                border-radius: 4px;
                border: none;
            }}
            QPushButton:hover {{
                background-color: {THEME_COLORS['accent_hover']};
            }}
        """)
        self.btn_run_scan.clicked.connect(self.start_scan)
        btn_row.addWidget(self.btn_run_scan)

        self.btn_pause = QPushButton("⏸ Pause")
        self.btn_pause.setCursor(Qt.PointingHandCursor)
        self.btn_pause.setFixedHeight(34)
        self.btn_pause.setEnabled(False)
        self.btn_pause.setProperty("class", "btn_secondary")
        self.btn_pause.clicked.connect(self.toggle_pause)
        btn_row.addWidget(self.btn_pause)

        self.btn_cancel = QPushButton("⏹ Cancel")
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setFixedHeight(34)
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.setProperty("class", "btn_secondary")
        self.btn_cancel.clicked.connect(self.cancel_scan)
        btn_row.addWidget(self.btn_cancel)

        btn_row.addStretch()
        h_layout.addLayout(btn_row)
        layout.addWidget(header_card)

        # Telemetry Stats Row
        self.stats_row = QHBoxLayout()
        self.stats_row.setSpacing(10)
        self.card_total = StatCard("Total Assets", "161", "Imported catalog", "🖼️")
        self.card_keep = StatCard("Keep", "0", "Clean usable assets", "✅", accent_color=THEME_COLORS["status_success"])
        self.card_fix = StatCard("Needs Fix", "0", "Fixable (BG, split)", "⚠️", accent_color=THEME_COLORS["status_warning"])
        self.card_reject = StatCard("Reject", "0", "Duplicates, watermarks", "❌", accent_color=THEME_COLORS["status_error"])

        for c in [self.card_total, self.card_keep, self.card_fix, self.card_reject]:
            self.stats_row.addWidget(c)
        layout.addLayout(self.stats_row)

        # Live Progress Area
        self.progress_frame = QFrame()
        self.progress_frame.setProperty("class", "card")
        self.progress_frame.setVisible(False)
        pf_layout = QVBoxLayout(self.progress_frame)
        pf_layout.setContentsMargins(14, 10, 14, 10)
        pf_layout.setSpacing(6)

        self.lbl_progress = QLabel("Scanning assets...")
        self.lbl_progress.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {THEME_COLORS['accent_primary']};")
        pf_layout.addWidget(self.lbl_progress)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setTextVisible(False)
        pf_layout.addWidget(self.progress_bar)
        layout.addWidget(self.progress_frame)

        # Live Scanned Results Table
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Asset Filename", "Category", "Verdict", "Suggested Fix", "Reasons"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {THEME_COLORS['bg_card']};
                border: 1px solid {THEME_COLORS['border_subtle']};
                border-radius: 4px;
                gridline-color: {THEME_COLORS['border_subtle']};
                font-size: 11px;
            }}
            QHeaderView::section {{
                background-color: {THEME_COLORS['bg_toolbar']};
                color: {THEME_COLORS['text_secondary']};
                font-weight: 600;
                border: none;
                padding: 6px 8px;
            }}
        """)
        layout.addWidget(self.table, stretch=1)

        self.refresh_stats()

    def refresh_stats(self):
        """Update stat cards and table from database."""
        stats = db.get_filter_stats()
        self.card_total.set_value(str(stats["total"]))
        self.card_keep.set_value(str(stats["keep"]))
        self.card_fix.set_value(str(stats["needs_fix"]))
        self.card_reject.set_value(str(stats["reject"]))

        # Populate table with existing analyzed items if any
        items = db.get_filtered_assets(limit=100)
        self.table.setRowCount(0)
        for row_idx, item in enumerate(items):
            self.table.insertRow(row_idx)
            self._set_table_row(row_idx, item["filename"], item.get("main_category", ""),
                                item.get("effective_verdict", "UNREVIEWED"),
                                item.get("filter_suggested_fix", ""), item.get("filter_reasons", ""))

    def _set_table_row(self, row: int, fn: str, cat: str, verdict: str, fix: str, reasons: str):
        self.table.setItem(row, 0, QTableWidgetItem(fn))
        self.table.setItem(row, 1, QTableWidgetItem(cat or "-"))

        v_item = QTableWidgetItem(verdict)
        if verdict == "KEEP":
            v_item.setForeground(Qt.green)
        elif verdict == "NEEDS_FIX":
            v_item.setForeground(Qt.yellow)
        elif verdict == "REJECT":
            v_item.setForeground(Qt.red)
        self.table.setItem(row, 2, v_item)

        self.table.setItem(row, 3, QTableWidgetItem(fix or "-"))
        self.table.setItem(row, 4, QTableWidgetItem(reasons or "-"))

    def start_scan(self):
        """Launch background AutoCheckWorker."""
        if self.worker and self.worker.isRunning():
            return

        self.progress_frame.setVisible(True)
        self.progress_bar.setValue(0)
        self._scan_start_time = time.perf_counter()
        self.lbl_progress.setText("Starting automated collection scan... (ETA: calculating)")
        self.btn_run_scan.setEnabled(False)
        self.btn_pause.setEnabled(True)
        self.btn_pause.setText("⏸ Pause")
        self.btn_cancel.setEnabled(True)
        self.table.setRowCount(0)

        self.worker = AutoCheckWorker(self)
        self.worker.progress.connect(self._on_progress)
        self.worker.item_checked.connect(self._on_item_checked)
        self.worker.finished.connect(self._on_finished)
        self.worker.error.connect(self._on_error)
        self.worker.start()

    def toggle_pause(self):
        """Toggle worker pause and resume."""
        if not self.worker:
            return
        if self.worker._is_paused:
            self.worker.resume()
            self.btn_pause.setText("⏸ Pause")
            self.lbl_progress.setText("Resuming scan...")
        else:
            self.worker.pause()
            self.btn_pause.setText("▶ Resume")
            self.lbl_progress.setText("Scan paused.")

    def cancel_scan(self):
        """Cancel worker scan."""
        if self.worker:
            self.worker.cancel()
            self.lbl_progress.setText("Cancelling scan...")

    def _on_progress(self, current: int, total: int, fn: str, verdict: str):
        pct = int((current / max(1, total)) * 100)
        self.progress_bar.setValue(pct)
        elapsed = time.perf_counter() - getattr(self, "_scan_start_time", time.perf_counter())
        eta_sec = (elapsed / max(1, current)) * max(0, total - current)
        el_m, el_s = divmod(int(elapsed), 60)
        et_m, et_s = divmod(int(eta_sec), 60)
        self.lbl_progress.setText(
            f"Scanning {current}/{total} ({pct}%) | Elapsed: {el_m:02d}:{el_s:02d} | ETA: {et_m:02d}:{et_s:02d} : {fn} -> [{verdict}]"
        )

    def _on_item_checked(self, res: dict):
        row = self.table.rowCount()
        self.table.insertRow(row)
        filename = db.get_asset(res["asset_id"]).get("filename", f"#{res['asset_id']}") if hasattr(db, "get_asset") else f"#{res['asset_id']}"
        self._set_table_row(row, filename, res.get("main_category", ""), res["verdict"], res.get("suggested_fix", ""), res.get("reasons", ""))
        self.table.scrollToBottom()

    def _on_finished(self, summary: dict):
        self.progress_bar.setValue(100)
        self.lbl_progress.setText(f"Scan complete: {summary.get('keep', 0)} Keep, {summary.get('needs_fix', 0)} Needs Fix, {summary.get('reject', 0)} Reject.")
        self.btn_run_scan.setEnabled(True)
        self.btn_pause.setEnabled(False)
        self.btn_cancel.setEnabled(False)
        self.refresh_stats()
        self.scan_finished.emit(summary)

    def _on_error(self, err_msg: str):
        self.lbl_progress.setText(f"Error during scan: {err_msg}")
        self.btn_run_scan.setEnabled(True)
        self.btn_pause.setEnabled(False)
        self.btn_cancel.setEnabled(False)


class AutoCheckView(QWidget):
    """Step 2 container view hosting Auto Check overview and specialized sub-tabs."""

    status_updated = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.tab_widget = QTabWidget(self)
        layout.addWidget(self.tab_widget)

        # Tab 0: Auto Check Overview
        self.overview_tab = AutoCheckOverviewTab(self)
        self.overview_tab.scan_finished.connect(lambda s: self.status_updated.emit())
        self.tab_widget.addTab(self.overview_tab, "⚡ Auto Check Scanner")

        # Tab 1: AI Classification Sub-tab
        self.classification_view = ClassificationView(self)
        self.classification_view.status_updated.connect(self.status_updated.emit)
        self.tab_widget.addTab(self.classification_view, "🏷️ AI Classification")

        # Tab 2: Text Detection Sub-tab
        self.text_detection_view = TextDetectionView(self)
        self.text_detection_view.status_updated.connect(self.status_updated.emit)
        self.tab_widget.addTab(self.text_detection_view, "🔍 Text Detection")

        # Tab 3: Watermark Detection Sub-tab
        self.watermark_review_view = WatermarkReviewView(self)
        self.watermark_review_view.status_updated.connect(self.status_updated.emit)
        self.tab_widget.addTab(self.watermark_review_view, "🛡️ Watermark Review")

    def showEvent(self, event):
        super().showEvent(event)
        self.overview_tab.refresh_stats()

    def refresh(self):
        """Refresh active sub-tab data."""
        self.overview_tab.refresh_stats()
        idx = self.tab_widget.currentIndex()
        if idx == 1:
            self.classification_view.reload_view()
        elif idx == 2:
            self.text_detection_view.refresh()
        elif idx == 3:
            self.watermark_review_view.refresh()
