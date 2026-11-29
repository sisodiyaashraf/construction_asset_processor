"""
Duplicate Inspector Dialog (Step 3)
Side-by-side inspection of exact and perceptual duplicate pairs
with one-click "Keep Best, Reject Others" resolution.
"""

from pathlib import Path
from typing import Any, Dict, List
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QVBoxLayout, QWidget
)

from app.config import THEME_COLORS
from core.database import db, format_bytes
from core.pixmap_cache import pixmap_cache


class DuplicatePairWidget(QFrame):
    """Side-by-side card showing original vs duplicate asset."""

    resolved = Signal()

    def __init__(self, pair: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.pair = pair
        self.setProperty("class", "card")
        self.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME_COLORS['bg_card']};
                border: 1px solid {THEME_COLORS['border_subtle']};
                border-radius: 6px;
                padding: 10px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        # Header info
        dup_type = "Exact SHA-256 Match" if pair.get("duplicate_type") == "exact_sha256" else "Perceptual Visual Near-Duplicate"
        lbl_type = QLabel(f"👯 {dup_type}")
        lbl_type.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {THEME_COLORS['accent_primary']};")
        layout.addWidget(lbl_type)

        # Side by side row
        row = QHBoxLayout()
        row.setSpacing(14)

        # Left: Original / Master
        left_box = self._create_asset_box("Master / Original", pair["orig_filename"], pair["orig_path"],
                                          pair["orig_width"], pair["orig_height"], pair["orig_size"],
                                          pair["orig_verdict"], is_master=True)
        row.addWidget(left_box, stretch=1)

        # Center arrow
        lbl_vs = QLabel("VS")
        lbl_vs.setAlignment(Qt.AlignCenter)
        lbl_vs.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {THEME_COLORS['text_muted']};")
        row.addWidget(lbl_vs)

        # Right: Duplicate
        right_box = self._create_asset_box("Duplicate", pair["dup_filename"], pair["dup_path"],
                                           pair["dup_width"], pair["dup_height"], pair["dup_size"],
                                           pair["dup_verdict"], is_master=False)
        row.addWidget(right_box, stretch=1)
        layout.addLayout(row)

        # Action button
        btn_resolve = QPushButton("🌟 Keep Master, Reject Duplicate")
        btn_resolve.setCursor(Qt.PointingHandCursor)
        btn_resolve.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME_COLORS['accent_primary']};
                color: #0D1117;
                font-weight: 700;
                font-size: 11px;
                padding: 6px 14px;
                border-radius: 4px;
                border: none;
            }}
            QPushButton:hover {{
                background-color: {THEME_COLORS['accent_hover']};
            }}
        """)
        btn_resolve.clicked.connect(self._resolve)
        layout.addWidget(btn_resolve, alignment=Qt.AlignRight)

    def _create_asset_box(self, role: str, fn: str, p: str, w: int, h: int, size: int, verdict: str, is_master: bool) -> QWidget:
        box = QFrame()
        box.setStyleSheet(f"""
            background-color: {THEME_COLORS['bg_toolbar']};
            border: 1px solid {'#10B981' if is_master else '#EF4444'};
            border-radius: 4px;
            padding: 6px;
        """)
        b_layout = QVBoxLayout(box)
        b_layout.setContentsMargins(6, 6, 6, 6)
        b_layout.setSpacing(4)

        lbl_role = QLabel(f"{role} [{verdict}]")
        lbl_role.setStyleSheet(f"font-weight: 700; font-size: 10px; color: {'#10B981' if is_master else '#EF4444'};")
        b_layout.addWidget(lbl_role)

        lbl_img = QLabel()
        lbl_img.setAlignment(Qt.AlignCenter)
        lbl_img.setFixedHeight(90)
        pm = pixmap_cache.get(p, target_size=(130, 90))
        if pm:
            lbl_img.setPixmap(pm.scaled(130, 90, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        b_layout.addWidget(lbl_img)

        lbl_name = QLabel(fn)
        lbl_name.setStyleSheet("font-size: 11px; font-weight: 600;")
        lbl_name.setToolTip(p)
        b_layout.addWidget(lbl_name)

        lbl_meta = QLabel(f"{w}×{h} • {format_bytes(size)}")
        lbl_meta.setStyleSheet(f"font-size: 10px; color: {THEME_COLORS['text_muted']};")
        b_layout.addWidget(lbl_meta)

        return box

    def _resolve(self):
        db.set_filter_user_override(self.pair["orig_id"], "KEEP", "Master kept in duplicate review")
        db.set_filter_user_override(self.pair["dup_id"], "REJECT", f"Duplicate of master #{self.pair['orig_id']}")
        self.resolved.emit()


class DuplicateInspectorDialog(QDialog):
    """Modal dialog displaying all detected duplicate pairs side-by-side."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("👯 Duplicate Assets Inspector")
        self.resize(750, 550)
        self.setStyleSheet(f"background-color: {THEME_COLORS['bg_main']}; color: {THEME_COLORS['text_primary']};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        header = QLabel("Detected Duplicate Groups (Exact SHA-256 & Visual Perceptual dHash)")
        header.setStyleSheet("font-size: 13px; font-weight: 700;")
        layout.addWidget(header)

        # Scroll area for pairs
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        self.container = QWidget()
        self.pairs_layout = QVBoxLayout(self.container)
        self.pairs_layout.setContentsMargins(0, 0, 0, 0)
        self.pairs_layout.setSpacing(10)

        scroll.setWidget(self.container)
        layout.addWidget(scroll, stretch=1)

        # Bottom buttons
        btn_box = QHBoxLayout()
        self.lbl_status = QLabel("")
        btn_box.addWidget(self.lbl_status)
        btn_box.addStretch()

        btn_close = QPushButton("Close")
        btn_close.setProperty("class", "btn_secondary")
        btn_close.clicked.connect(self.accept)
        btn_box.addWidget(btn_close)
        layout.addLayout(btn_box)

        self.reload_pairs()

    def reload_pairs(self):
        """Fetch and populate duplicate pairs."""
        while self.pairs_layout.count():
            item = self.pairs_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        pairs = db.get_duplicate_pairs()
        if not pairs:
            lbl_empty = QLabel("✨ No duplicate asset pairs found in current collection.")
            lbl_empty.setAlignment(Qt.AlignCenter)
            lbl_empty.setStyleSheet(f"font-size: 13px; color: {THEME_COLORS['text_muted']}; padding: 30px;")
            self.pairs_layout.addWidget(lbl_empty)
            self.lbl_status.setText("0 duplicates")
            return

        self.lbl_status.setText(f"{len(pairs)} duplicate pair(s) detected")
        for pair in pairs:
            w = DuplicatePairWidget(pair, self)
            w.resolved.connect(self.reload_pairs)
            self.pairs_layout.addWidget(w)
        self.pairs_layout.addStretch()
