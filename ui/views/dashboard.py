"""
Summary Dashboard View (Step 7: Landing Screen)
Displays the central status of the 2D construction game asset filter:
Total Assets, Kept, Needs Fix, Rejected, Unreviewed, and Disk Space.
Provides one-click Quick Actions to Run Auto Check, Continue Review, and Export.
"""

from typing import Any, Dict
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget
)

from app.config import THEME_COLORS
from core.database import db, format_bytes
from ui.components.stat_card import StatCard


class DashboardView(QWidget):
    """Summary dashboard with live filter metrics and quick actions."""

    navigate_to_step = Signal(int)  # 0: Import, 1: Auto Check, 2: Review, 3: Fix, 4: Rename, 5: Export

    def __init__(self, parent=None):
        super().__init__(parent)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(18, 16, 18, 16)
        main_layout.setSpacing(14)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        # Header Section
        header_card = QFrame()
        header_card.setProperty("class", "card")
        h_layout = QVBoxLayout(header_card)
        h_layout.setContentsMargins(18, 14, 18, 14)
        h_layout.setSpacing(8)

        title = QLabel("🏗️ Construction Asset Filter Dashboard")
        title.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {THEME_COLORS['accent_primary']};")
        h_layout.addWidget(title)

        subtitle = QLabel(
            "Central control station for raw AI asset filtering: sort raw images into KEEP, NEEDS FIX, or REJECT,\n"
            "repair fixable items without touching originals, and export one clean approved set for Flame."
        )
        subtitle.setStyleSheet(f"font-size: 11px; color: {THEME_COLORS['text_secondary']}; line-height: 1.4;")
        h_layout.addWidget(subtitle)

        # Quick Actions Row
        actions_row = QHBoxLayout()
        actions_row.setSpacing(10)

        self.btn_auto_check = QPushButton("⚡ Run Auto Check")
        self.btn_auto_check.setCursor(Qt.PointingHandCursor)
        self.btn_auto_check.setStyleSheet(f"""
            background-color: {THEME_COLORS['accent_primary']};
            color: #0D1117;
            font-weight: 700;
            padding: 8px 18px;
            border-radius: 4px;
            font-size: 12px;
            border: none;
        """)
        self.btn_auto_check.clicked.connect(lambda: self.navigate_to_step.emit(1))
        actions_row.addWidget(self.btn_auto_check)

        self.btn_review = QPushButton("🔍 Continue Review")
        self.btn_review.setCursor(Qt.PointingHandCursor)
        self.btn_review.setStyleSheet(f"""
            background-color: {THEME_COLORS['bg_card_hover']};
            color: {THEME_COLORS['text_primary']};
            border: 1px solid {THEME_COLORS['border_medium']};
            font-weight: 600;
            padding: 8px 16px;
            border-radius: 4px;
            font-size: 12px;
        """)
        self.btn_review.clicked.connect(lambda: self.navigate_to_step.emit(2))
        actions_row.addWidget(self.btn_review)

        self.btn_fix = QPushButton("🛠️ Fix Assets")
        self.btn_fix.setCursor(Qt.PointingHandCursor)
        self.btn_fix.setStyleSheet(f"""
            background-color: {THEME_COLORS['bg_card_hover']};
            color: {THEME_COLORS['text_primary']};
            border: 1px solid {THEME_COLORS['border_medium']};
            font-weight: 600;
            padding: 8px 16px;
            border-radius: 4px;
            font-size: 12px;
        """)
        self.btn_fix.clicked.connect(lambda: self.navigate_to_step.emit(3))
        actions_row.addWidget(self.btn_fix)

        self.btn_export = QPushButton("📦 Export Approved Set")
        self.btn_export.setCursor(Qt.PointingHandCursor)
        self.btn_export.setStyleSheet(f"""
            background-color: {THEME_COLORS['status_success']};
            color: #0D1117;
            font-weight: 700;
            padding: 8px 18px;
            border-radius: 4px;
            font-size: 12px;
            border: none;
        """)
        self.btn_export.clicked.connect(lambda: self.navigate_to_step.emit(5))
        actions_row.addWidget(self.btn_export)

        actions_row.addStretch()
        h_layout.addLayout(actions_row)
        layout.addWidget(header_card)

        # 6 Summary Metric Cards Grid
        grid = QGridLayout()
        grid.setSpacing(12)

        self.card_total = StatCard("Total Assets", "161", "Cataloged collection", "🖼️")
        self.card_keep = StatCard("Kept", "0", "Approved clean assets", "✅", accent_color=THEME_COLORS['status_success'])
        self.card_fix = StatCard("Needs Fix", "0", "Background / Split / Prompts", "⚠️", accent_color=THEME_COLORS['status_warning'])
        self.card_reject = StatCard("Rejected", "0", "Duplicates, blurry, watermarks", "❌", accent_color=THEME_COLORS['status_error'])
        self.card_unreviewed = StatCard("Unreviewed", "161", "Pending initial check", "⏳", accent_color=THEME_COLORS['text_muted'])
        self.card_space = StatCard("Disk Space", "0 MB", "Total catalog footprint", "💾", accent_color=THEME_COLORS['accent_secondary'])

        grid.addWidget(self.card_total, 0, 0)
        grid.addWidget(self.card_keep, 0, 1)
        grid.addWidget(self.card_fix, 0, 2)
        grid.addWidget(self.card_reject, 1, 0)
        grid.addWidget(self.card_unreviewed, 1, 1)
        grid.addWidget(self.card_space, 1, 2)

        layout.addLayout(grid)

        # Overview Table Card
        table_card = QFrame()
        table_card.setProperty("class", "card")
        t_layout = QVBoxLayout(table_card)
        t_layout.setContentsMargins(16, 12, 16, 12)
        t_layout.setSpacing(8)

        lbl_recent = QLabel("📊 Collection Breakdown by Category")
        lbl_recent.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {THEME_COLORS['text_primary']};")
        t_layout.addWidget(lbl_recent)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Category", "Total", "Kept (Clean)", "Needs Fix", "Rejected"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setFixedHeight(180)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {THEME_COLORS['bg_toolbar']};
                border: 1px solid {THEME_COLORS['border_subtle']};
                border-radius: 4px;
            }}
            QHeaderView::section {{
                background-color: {THEME_COLORS['bg_card']};
                color: {THEME_COLORS['text_secondary']};
                font-weight: 600;
                padding: 6px;
            }}
        """)
        t_layout.addWidget(self.table)
        layout.addWidget(table_card)

        scroll.setWidget(container)
        main_layout.addWidget(scroll)

        self.reload_data()

    def showEvent(self, event):
        super().showEvent(event)
        self.reload_data()

    def reload_data(self):
        """Fetch real SQLite filter metrics and refresh telemetry."""
        stats = db.get_filter_stats()
        self.card_total.set_value(str(stats["total"]))
        self.card_keep.set_value(str(stats["keep"]))
        self.card_fix.set_value(str(stats["needs_fix"]))
        self.card_reject.set_value(str(stats["reject"]))
        self.card_unreviewed.set_value(str(stats["unreviewed"]))
        self.card_space.set_value(stats["total_size_str"])

        # Category breakdown table
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT
                    COALESCE(NULLIF(main_category, ''), 'other') as cat,
                    COUNT(*) as total,
                    SUM(CASE WHEN COALESCE(filter_user_override, filter_verdict) = 'KEEP' THEN 1 ELSE 0 END) as keep_cnt,
                    SUM(CASE WHEN COALESCE(filter_user_override, filter_verdict) = 'NEEDS_FIX' THEN 1 ELSE 0 END) as fix_cnt,
                    SUM(CASE WHEN COALESCE(filter_user_override, filter_verdict) = 'REJECT' THEN 1 ELSE 0 END) as rej_cnt
                FROM assets
                GROUP BY cat
                ORDER BY total DESC;
            """)
            rows = cursor.fetchall()

        self.table.setRowCount(len(rows))
        for idx, r in enumerate(rows):
            self.table.setItem(idx, 0, QTableWidgetItem(str(r["cat"]).replace("_", " ").title()))
            self.table.setItem(idx, 1, QTableWidgetItem(str(r["total"])))

            k_item = QTableWidgetItem(str(r["keep_cnt"]))
            k_item.setForeground(Qt.green)
            self.table.setItem(idx, 2, k_item)

            f_item = QTableWidgetItem(str(r["fix_cnt"]))
            f_item.setForeground(Qt.yellow)
            self.table.setItem(idx, 3, f_item)

            r_item = QTableWidgetItem(str(r["rej_cnt"]))
            r_item.setForeground(Qt.red)
            self.table.setItem(idx, 4, r_item)
