"""
Separate Tools Workspace (Mode B) for Construction Asset Processor.
Enables running each individual processor standalone on selected images with live
before/after comparison, parameter tuning, and database synchronization.
Strictly non-destructive, sharing the exact same core processor registry.
"""

from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.config import THEME_COLORS
from core.database import db
from core.processors import processor_registry


def get_checker_pixmap(size: int = 20) -> QPixmap:
    pix = QPixmap(size, size)
    painter = QPainter(pix)
    c1, c2 = QColor("#1C2128"), QColor("#2D333B")
    half = size // 2
    painter.fillRect(0, 0, half, half, c1)
    painter.fillRect(half, 0, half, half, c2)
    painter.fillRect(0, half, half, half, c2)
    painter.fillRect(half, half, half, half, c1)
    painter.end()
    return pix


class ImageCompareWidget(QWidget):
    """Side-by-side or preview widget with checkerboard background support."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)

        header = QLabel(title)
        header.setStyleSheet("font-weight: bold; font-size: 12px; color: #E6EDF3;")
        layout.addWidget(header)

        self.scroll = QScrollArea()
        self.scroll.setAlignment(Qt.AlignCenter)
        self.scroll.setStyleSheet("background-color: #161B22; border: 1px solid #30363D; border-radius: 6px;")

        self.img_lbl = QLabel()
        self.img_lbl.setAlignment(Qt.AlignCenter)
        self.scroll.setWidget(self.img_lbl)
        self.scroll.setWidgetResizable(True)
        layout.addWidget(self.scroll)

        self.info_lbl = QLabel("No image loaded")
        self.info_lbl.setStyleSheet("color: #8B949E; font-size: 11px;")
        layout.addWidget(self.info_lbl)

    def set_image(self, file_path: Optional[str]):
        if not file_path or not Path(file_path).exists():
            self.img_lbl.setText("No Image")
            self.img_lbl.setPixmap(QPixmap())
            self.info_lbl.setText("No image")
            return

        p = Path(file_path)
        pix = QPixmap(str(p))
        if pix.isNull():
            self.img_lbl.setText("Failed to load")
            return

        # Scaled thumbnail for preview
        scaled = pix.scaled(320, 260, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.img_lbl.setPixmap(scaled)
        self.info_lbl.setText(f"{p.name} ({pix.width()}x{pix.height()})")


class ToolsView(QWidget):
    """Mode B — Standalone Separate Tools workspace."""

    asset_updated = Signal(int)

    AVAILABLE_TOOLS = [
        ("background_removal", "Background Removal Tool"),
        ("text_cleanup", "Text & Label Cleanup Tool"),
        ("watermark_cleanup", "Watermark & Attribution Tool"),
        ("splitter", "Collection Splitter Tool"),
        ("edge_cleanup", "Edge Cleanup & Margin Trim Tool"),
        ("dedupe", "Duplicate Finder & Grouping"),
        ("classification", "AI Classifier & Tagger"),
        ("validate", "Quality Validation Inspector"),
        ("renaming", "Smart Snake_case Renamer"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.selected_asset: Optional[Dict[str, Any]] = None
        self.last_result_path: Optional[str] = None
        self.all_assets: List[Dict[str, Any]] = []
        self._build_ui()

    def _build_ui(self):
        c = THEME_COLORS
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(12)

        splitter = QSplitter(Qt.Horizontal)

        # Left Column: Asset Selection List
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(8)

        lbl = QLabel("Select Asset to Process:")
        lbl.setStyleSheet(f"font-weight: bold; color: {c['text_primary']};")
        left_layout.addWidget(lbl)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter assets...")
        self.search_input.textChanged.connect(self._filter_assets)
        left_layout.addWidget(self.search_input)

        self.asset_list = QListWidget()
        self.asset_list.setStyleSheet(f"background-color: {c['bg_card']}; border: 1px solid {c['border_subtle']}; border-radius: 6px;")
        self.asset_list.itemSelectionChanged.connect(self._on_asset_selected)
        left_layout.addWidget(self.asset_list)

        left_panel.setMaximumWidth(280)
        splitter.addWidget(left_panel)

        # Right Column: Tool Controls and Live Before/After Compare
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(10)

        # Tool Selector Bar
        top_bar = QHBoxLayout()
        top_bar.addWidget(QLabel("Active Tool:"))
        self.tool_combo = QComboBox()
        for tool_id, tool_name in self.AVAILABLE_TOOLS:
            self.tool_combo.addItem(tool_name, tool_id)
        self.tool_combo.currentIndexChanged.connect(self._on_tool_changed)
        top_bar.addWidget(self.tool_combo)
        top_bar.addStretch()

        self.run_btn = QPushButton("Run Tool on Selected")
        self.run_btn.setStyleSheet(f"background-color: {c['accent_primary']}; color: {c['text_inverse']}; font-weight: bold; padding: 6px 16px; border-radius: 4px;")
        self.run_btn.clicked.connect(self._run_tool_selected)
        top_bar.addWidget(self.run_btn)
        right_layout.addLayout(top_bar)

        # Tool Specific Parameters Box
        self.param_box = QGroupBox("Tool Parameters")
        self.param_layout = QHBoxLayout(self.param_box)
        self._setup_param_controls()
        right_layout.addWidget(self.param_box)

        # Comparison Area (Before vs After)
        cmp_layout = QHBoxLayout()
        self.before_view = ImageCompareWidget("Before (Current Version)")
        self.after_view = ImageCompareWidget("After (Tool Output Copy)")
        cmp_layout.addWidget(self.before_view)
        cmp_layout.addWidget(self.after_view)
        right_layout.addLayout(cmp_layout)

        # Results & Actions Panel
        bottom_bar = QHBoxLayout()
        self.status_lbl = QLabel("Ready")
        self.status_lbl.setStyleSheet(f"color: {c['text_muted']}; font-size: 12px;")
        bottom_bar.addWidget(self.status_lbl)
        bottom_bar.addStretch()

        self.accept_btn = QPushButton("Accept & Save As Current")
        self.accept_btn.setEnabled(False)
        self.accept_btn.setStyleSheet("background-color: #238636; color: white; font-weight: bold; padding: 6px 14px; border-radius: 4px;")
        self.accept_btn.clicked.connect(self._accept_result)
        bottom_bar.addWidget(self.accept_btn)

        self.revert_btn = QPushButton("Revert to Raw Original")
        self.revert_btn.clicked.connect(self._revert_to_original)
        bottom_bar.addWidget(self.revert_btn)
        right_layout.addLayout(bottom_bar)

        splitter.addWidget(right_panel)
        main_layout.addWidget(splitter)

    def _setup_param_controls(self):
        """Setup interactive slider / options based on active tool."""
        # Clear existing
        while self.param_layout.count():
            item = self.param_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        tool_id = self.tool_combo.currentData()
        if tool_id in ("edge_cleanup", "splitter"):
            self.param_layout.addWidget(QLabel("Padding Margin:"))
            self.tool_slider = QSlider(Qt.Horizontal)
            self.tool_slider.setRange(0, 32)
            self.tool_slider.setValue(8)
            self.slider_val = QLabel("8 px")
            self.tool_slider.valueChanged.connect(lambda v: self.slider_val.setText(f"{v} px"))
            self.param_layout.addWidget(self.tool_slider)
            self.param_layout.addWidget(self.slider_val)
        elif tool_id in ("text_cleanup", "watermark_cleanup"):
            self.param_layout.addWidget(QLabel("Inpainting Strength / Radius:"))
            self.tool_slider = QSlider(Qt.Horizontal)
            self.tool_slider.setRange(1, 10)
            self.tool_slider.setValue(3)
            self.slider_val = QLabel("3 px")
            self.tool_slider.valueChanged.connect(lambda v: self.slider_val.setText(f"{v} px"))
            self.param_layout.addWidget(self.tool_slider)
            self.param_layout.addWidget(self.slider_val)
        else:
            self.param_layout.addWidget(QLabel("Default sensible parameters active."))

    def _on_tool_changed(self):
        self._setup_param_controls()

    def refresh_assets(self):
        self.all_assets = db.get_all_assets()
        self._filter_assets(self.search_input.text())

    def _filter_assets(self, query: str):
        self.asset_list.clear()
        q = query.strip().lower()
        for a in self.all_assets:
            fn = a.get("filename", "")
            if not q or q in fn.lower() or q in a.get("main_category", "").lower():
                item = QListWidgetItem(f"{fn}  [{a.get('filter_verdict', 'UNREVIEWED')}]")
                item.setData(Qt.UserRole, a)
                self.asset_list.addItem(item)

        if self.asset_list.count() > 0:
            self.asset_list.setCurrentRow(0)

    def _on_asset_selected(self):
        cur = self.asset_list.currentItem()
        if not cur:
            return
        self.selected_asset = cur.data(Qt.UserRole)
        curr_p = self.selected_asset.get("current_path") or self.selected_asset.get("original_path")
        self.before_view.set_image(curr_p)
        self.after_view.set_image(None)
        self.accept_btn.setEnabled(False)
        self.status_lbl.setText(f"Ready: {self.selected_asset.get('filename')}")

    def _run_tool_selected(self):
        if not self.selected_asset:
            return
        tool_id = self.tool_combo.currentData()
        processor = processor_registry.get(tool_id)
        if not processor:
            QMessageBox.warning(self, "Error", f"Processor [{tool_id}] not found.")
            return

        settings = {}
        if hasattr(self, "tool_slider"):
            if tool_id in ("edge_cleanup", "splitter"):
                settings["padding"] = self.tool_slider.value()
            elif tool_id in ("text_cleanup", "watermark_cleanup"):
                settings["inpaint_radius"] = self.tool_slider.value()

        self.status_lbl.setText(f"Running {processor.display_name}...")
        res = processor.run(self.selected_asset, settings=settings)

        if res.output_path and Path(res.output_path).exists():
            self.last_result_path = res.output_path
            self.after_view.set_image(res.output_path)
            self.accept_btn.setEnabled(True)
            self.status_lbl.setText(f"Result: {res.what_changed} (Confidence: {res.confidence:.1f}%)")
        else:
            self.after_view.set_image(self.selected_asset.get("current_path"))
            self.accept_btn.setEnabled(False)
            self.status_lbl.setText(f"Inspection complete: {res.what_changed}")

    def _accept_result(self):
        if not self.selected_asset or not self.last_result_path:
            return
        asset_id = self.selected_asset["id"]
        db.save_pipeline_checkpoint(
            asset_id=asset_id,
            current_path=self.last_result_path,
            last_completed_step=self.tool_combo.currentData(),
            verdict="GAME_READY",
            confidence=95.0,
            status="completed",
        )
        self.selected_asset["current_path"] = self.last_result_path
        self.before_view.set_image(self.last_result_path)
        self.accept_btn.setEnabled(False)
        self.status_lbl.setText("Result accepted and saved into asset database record.")
        self.asset_updated.emit(asset_id)

    def _revert_to_original(self):
        if not self.selected_asset:
            return
        orig = self.selected_asset.get("original_path")
        asset_id = self.selected_asset["id"]
        db.save_pipeline_checkpoint(
            asset_id=asset_id,
            current_path=orig,
            last_completed_step="",
            verdict="NEEDS_REVIEW",
            confidence=50.0,
            status="pending",
        )
        self.selected_asset["current_path"] = orig
        self.before_view.set_image(orig)
        self.after_view.set_image(None)
        self.accept_btn.setEnabled(False)
        self.status_lbl.setText("Reverted back to raw original.")
        self.asset_updated.emit(asset_id)
