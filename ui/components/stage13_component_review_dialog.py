"""
Stage 13.3 Excavator Component Review & Side-View Assembly Preview Dialog
Construction Asset Processor

Provides:
1. Per-component side-by-side Original vs Extracted Transparent PNG inspection on checkerboard.
2. Pivot crosshair display, click-on-canvas repositioning, and normalized/pixel sync.
3. 12-point Quality Validator checklist display (Pass / Warning / Fail / Manual Review Required / Unavailable).
4. Explicit approval controls (Approve / Reject / Mark Unavailable / Save Pivot) — never auto-approves.
5. Side-view pivot-based Component Assembly Preview with joint angle sliders
   (Cabin Rotation, Boom Angle, Stick Angle, Bucket Angle).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.config import THEME_COLORS
from core.database import db
from core.excavator_component_extractor import (
    CANONICAL_COMPONENT_FILENAMES,
    EXCAVATOR_TARGET_COMPONENTS,
    ExcavatorComponentExtractor,
    build_component_availability_table,
    render_excavator_assembly_preview,
)
from core.stage13_quality_validator import Stage13QualityValidator


def _numpy_rgba_to_qpixmap(rgba: np.ndarray, draw_checkerboard: bool = True) -> QPixmap:
    """Convert an RGBA numpy array cleanly to a Qt QPixmap with optional checkerboard backdrop."""
    h, w = rgba.shape[:2]
    if draw_checkerboard:
        y_idx, x_idx = np.indices((h, w))
        cell = max(8, min(20, max(w, h) // 48))
        checker = (((x_idx // cell) + (y_idx // cell)) % 2) * 28 + 185
        bg = np.stack([checker, checker, checker], axis=-1).astype(np.float32)
        alpha = rgba[:, :, 3:4].astype(np.float32) / 255.0
        comp = np.clip(rgba[:, :, :3].astype(np.float32) * alpha + bg * (1.0 - alpha), 0, 255).astype(np.uint8)
        rgb_cont = np.ascontiguousarray(comp)
        qimg = QImage(rgb_cont.data, w, h, w * 3, QImage.Format_RGB888).copy()
        return QPixmap.fromImage(qimg)
    rgba_cont = np.ascontiguousarray(rgba)
    qimg = QImage(rgba_cont.data, w, h, w * 4, QImage.Format_RGBA8888).copy()
    return QPixmap.fromImage(qimg)


class _PivotPreviewLabel(QLabel):
    """Clickable scaled image preview that renders a kinematic pivot crosshair."""

    pivot_clicked = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._base_pixmap: Optional[QPixmap] = None
        self._pivot_norm: Tuple[float, float] = (0.5, 0.5)
        self._zoom: float = 1.0
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(260, 220)
        self.setCursor(Qt.CrossCursor)

    def set_sprite_pixmap(self, pixmap: Optional[QPixmap], pivot_norm: Tuple[float, float]):
        self._base_pixmap = pixmap
        self._pivot_norm = pivot_norm
        self._redraw()

    def set_pivot_norm(self, pivot_norm: Tuple[float, float]):
        self._pivot_norm = pivot_norm
        self._redraw()

    def set_zoom(self, zoom: float):
        self._zoom = max(0.25, min(4.0, zoom))
        self._redraw()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._redraw()

    def _redraw(self):
        if not self._base_pixmap or self._base_pixmap.isNull():
            self.clear()
            self.setText("No Sprite Preview Available")
            return
        target_w = max(80, int(max(240, self.width() - 16) * self._zoom))
        target_h = max(80, int(max(200, self.height() - 16) * self._zoom))
        scaled = self._base_pixmap.scaled(
            target_w, target_h, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        canvas = scaled.copy()
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.Antialiasing)
        px = int(round(self._pivot_norm[0] * canvas.width()))
        py = int(round(self._pivot_norm[1] * canvas.height()))
        pen = QPen(QColor("#F43F5E"), 2)
        painter.setPen(pen)
        painter.drawEllipse(px - 7, py - 7, 14, 14)
        painter.drawLine(px - 12, py, px + 12, py)
        painter.drawLine(px, py - 12, px, py + 12)
        painter.end()
        self.setPixmap(canvas)

    def mousePressEvent(self, event):
        pm = self.pixmap()
        if not pm or pm.isNull() or event.button() != Qt.LeftButton:
            return
        ox = (self.width() - pm.width()) / 2.0
        oy = (self.height() - pm.height()) / 2.0
        lx = event.position().x() - ox
        ly = event.position().y() - oy
        if 0 <= lx <= pm.width() and 0 <= ly <= pm.height():
            nx = round(max(0.0, min(1.0, lx / pm.width())), 4)
            ny = round(max(0.0, min(1.0, ly / pm.height())), 4)
            self._pivot_norm = (nx, ny)
            self._redraw()
            self.pivot_clicked.emit(nx, ny)


class Stage13ComponentReviewDialog(QDialog):
    """Modal workspace for Stage 13.3 component review, QA validation, approval & assembly preview."""

    components_updated = Signal()

    def __init__(self, components: Optional[List[Dict[str, Any]]] = None, parent=None):
        super().__init__(parent)
        self.extractor = ExcavatorComponentExtractor()
        self.validator = Stage13QualityValidator()
        self._components: List[Dict[str, Any]] = (
            list(components) if components is not None else db.list_extracted_components()
        )
        self._selected_comp: Optional[Dict[str, Any]] = None

        self.setWindowTitle("Excavator Component Review & Side-View Assembly Preview (Stage 13.3)")
        self.resize(1240, 780)
        self.setMinimumSize(980, 640)
        self.setStyleSheet(f"background-color: {THEME_COLORS['bg_main']}; color: {THEME_COLORS['text_primary']};")

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        header = QLabel("Modular Excavator Component Review, QA Inspection & Side-View Assembly")
        header.setStyleSheet("font-size: 16px; font-weight: 700; color: #F3F4F6;")
        root.addWidget(header)

        splitter = QSplitter(Qt.Horizontal)
        root.addWidget(splitter, stretch=1)

        # Left panel: Component List + Availability Status
        left_panel = QFrame()
        left_panel.setFixedWidth(310)
        left_panel.setStyleSheet(f"background-color: {THEME_COLORS['bg_card']}; border: 1px solid {THEME_COLORS['border_subtle']}; border-radius: 6px;")
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(10, 10, 10, 10)
        left_layout.setSpacing(8)

        lbl_list = QLabel("EXTRACTED & TARGET COMPONENTS")
        lbl_list.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {THEME_COLORS['accent_primary']};")
        left_layout.addWidget(lbl_list)

        self.list_components = QListWidget()
        self.list_components.setStyleSheet(f"background-color: {THEME_COLORS['bg_input']}; border: 1px solid {THEME_COLORS['border_subtle']};")
        self.list_components.currentRowChanged.connect(self._on_select_component)
        left_layout.addWidget(self.list_components, stretch=1)

        self.lbl_avail_summary = QLabel("")
        self.lbl_avail_summary.setWordWrap(True)
        self.lbl_avail_summary.setStyleSheet(f"font-size: 11px; color: {THEME_COLORS['text_secondary']};")
        left_layout.addWidget(self.lbl_avail_summary)

        splitter.addWidget(left_panel)

        # Right panel: Tabs (Review & Pivot | Assembly Preview | Availability Matrix)
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(f"background-color: {THEME_COLORS['bg_card']}; border: 1px solid {THEME_COLORS['border_subtle']};")
        self.tabs.addTab(self._build_review_tab(), "Component Review & Pivot")
        self.tabs.addTab(self._build_assembly_tab(), "Assembly Preview (Side-View)")
        self.tabs.addTab(self._build_availability_tab(), "Availability Matrix (8 Parts)")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        splitter.addWidget(self.tabs)

        # Bottom Close Row
        bottom = QHBoxLayout()
        bottom.addStretch()
        btn_close = QPushButton("Close Review Studio")
        btn_close.setStyleSheet(f"background-color: {THEME_COLORS['bg_card']}; border: 1px solid {THEME_COLORS['border_medium']}; padding: 8px 18px; border-radius: 4px;")
        btn_close.clicked.connect(self.accept)
        bottom.addWidget(btn_close)
        root.addLayout(bottom)

        self._populate_list()
        self._refresh_availability_table()
        if self.list_components.count() > 0:
            self.list_components.setCurrentRow(0)

    def _build_review_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Side-by-side Original vs Extracted checkerboard preview
        preview_row = QHBoxLayout()
        preview_row.setSpacing(12)

        orig_box = QVBoxLayout()
        orig_hdr = QLabel("Source Asset Reference")
        orig_hdr.setStyleSheet("font-weight: 600; font-size: 12px;")
        orig_box.addWidget(orig_hdr)
        self.lbl_source_preview = QLabel("No source selected")
        self.lbl_source_preview.setAlignment(Qt.AlignCenter)
        self.lbl_source_preview.setMinimumSize(240, 220)
        self.lbl_source_preview.setStyleSheet("background-color: #111827; border: 1px solid #374151; border-radius: 4px;")
        orig_box.addWidget(self.lbl_source_preview, stretch=1)
        preview_row.addLayout(orig_box, stretch=1)

        ext_box = QVBoxLayout()
        ext_hdr = QHBoxLayout()
        ext_hdr.addWidget(QLabel("Extracted Transparent Sprite (Click to Set Pivot)"))
        btn_zoom_out = QPushButton("-")
        btn_zoom_out.setFixedWidth(28)
        btn_zoom_out.clicked.connect(lambda: self.pivot_preview.set_zoom(self.pivot_preview._zoom / 1.25))
        btn_zoom_in = QPushButton("+")
        btn_zoom_in.setFixedWidth(28)
        btn_zoom_in.clicked.connect(lambda: self.pivot_preview.set_zoom(self.pivot_preview._zoom * 1.25))
        ext_hdr.addStretch()
        ext_hdr.addWidget(btn_zoom_out)
        ext_hdr.addWidget(btn_zoom_in)
        ext_box.addLayout(ext_hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.pivot_preview = _PivotPreviewLabel()
        self.pivot_preview.pivot_clicked.connect(self._on_canvas_pivot_clicked)
        scroll.setWidget(self.pivot_preview)
        ext_box.addWidget(scroll, stretch=1)
        preview_row.addLayout(ext_box, stretch=2)

        layout.addLayout(preview_row, stretch=3)

        # Metadata + Pivot Controls row
        ctrl_row = QHBoxLayout()
        self.lbl_comp_info = QLabel("Select a component from the left panel.")
        self.lbl_comp_info.setWordWrap(True)
        self.lbl_comp_info.setStyleSheet(f"font-size: 12px; color: {THEME_COLORS['text_secondary']};")
        ctrl_row.addWidget(self.lbl_comp_info, stretch=2)

        pivot_grid = QGridLayout()
        pivot_grid.addWidget(QLabel("Pivot X:"), 0, 0)
        self.spin_rev_px = QDoubleSpinBox()
        self.spin_rev_px.setRange(0.0, 1.0)
        self.spin_rev_px.setSingleStep(0.01)
        self.spin_rev_px.setDecimals(4)
        self.spin_rev_px.valueChanged.connect(self._on_spin_pivot_changed)
        pivot_grid.addWidget(self.spin_rev_px, 0, 1)

        pivot_grid.addWidget(QLabel("Pivot Y:"), 1, 0)
        self.spin_rev_py = QDoubleSpinBox()
        self.spin_rev_py.setRange(0.0, 1.0)
        self.spin_rev_py.setSingleStep(0.01)
        self.spin_rev_py.setDecimals(4)
        self.spin_rev_py.valueChanged.connect(self._on_spin_pivot_changed)
        pivot_grid.addWidget(self.spin_rev_py, 1, 1)

        btn_save_pivot = QPushButton("Save Pivot & Working Copy")
        btn_save_pivot.clicked.connect(self._save_pivot_changes)
        pivot_grid.addWidget(btn_save_pivot, 2, 0, 1, 2)
        ctrl_row.addLayout(pivot_grid, stretch=1)
        layout.addLayout(ctrl_row)

        # 12-point QA Checklist Table
        self.table_qa = QTableWidget()
        self.table_qa.setColumnCount(3)
        self.table_qa.setHorizontalHeaderLabels(["QA Check", "Status", "Message"])
        self.table_qa.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table_qa.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_qa.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table_qa.setMaximumHeight(165)
        layout.addWidget(self.table_qa)

        # Explicit Approval Buttons (Approve / Reject / Mark Unavailable / Re-run QA)
        action_row = QHBoxLayout()
        btn_rerun_qa = QPushButton("Run 12-Point QA")
        btn_rerun_qa.clicked.connect(self._run_selected_qa)
        action_row.addWidget(btn_rerun_qa)

        action_row.addStretch()

        btn_mark_unavail = QPushButton("Mark Unavailable")
        btn_mark_unavail.setStyleSheet(f"background-color: {THEME_COLORS['bg_input']}; color: {THEME_COLORS['status_warning']}; padding: 8px 14px; border-radius: 4px;")
        btn_mark_unavail.clicked.connect(self._mark_selected_unavailable)
        action_row.addWidget(btn_mark_unavail)

        btn_reject = QPushButton("Reject Component")
        btn_reject.setStyleSheet("background-color: #7F1D1D; color: #FEE2E2; padding: 8px 14px; border-radius: 4px; font-weight: 600;")
        btn_reject.clicked.connect(lambda: self._set_approval("Rejected"))
        action_row.addWidget(btn_reject)

        btn_approve = QPushButton("Approve Component")
        btn_approve.setStyleSheet(f"background-color: {THEME_COLORS['status_success']}; color: #111827; padding: 8px 18px; border-radius: 4px; font-weight: 700;")
        btn_approve.clicked.connect(lambda: self._set_approval("Approved"))
        action_row.addWidget(btn_approve)

        layout.addLayout(action_row)
        return w

    def _build_assembly_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        self.lbl_assembly_canvas = QLabel("Assembly preview not rendered yet.")
        self.lbl_assembly_canvas.setAlignment(Qt.AlignCenter)
        self.lbl_assembly_canvas.setMinimumSize(640, 380)
        self.lbl_assembly_canvas.setStyleSheet("background-color: #111827; border: 1px solid #374151; border-radius: 6px;")
        layout.addWidget(self.lbl_assembly_canvas, stretch=1)

        sliders_grid = QGridLayout()
        self._pose_sliders: Dict[str, Tuple[QSlider, QLabel]] = {}
        pose_specs = [
            ("cabin_angle_deg", "Cabin Angle (-15° to +15°):", -15, 15, 0),
            ("boom_angle_deg", "Boom Angle (-75° to +15°):", -75, 15, -32),
            ("stick_angle_deg", "Stick Angle (+10° to +145°):", 10, 145, 108),
            ("bucket_angle_deg", "Bucket Angle (-60° to +120°):", -60, 120, 45),
        ]
        for row_idx, (key, title, mn, mx, default_val) in enumerate(pose_specs):
            sliders_grid.addWidget(QLabel(title), row_idx, 0)
            sl = QSlider(Qt.Horizontal)
            sl.setRange(mn, mx)
            sl.setValue(default_val)
            val_lbl = QLabel(f"{default_val}°")
            val_lbl.setFixedWidth(48)
            sl.valueChanged.connect(lambda v, l=val_lbl: (l.setText(f"{v}°"), self._update_assembly_preview()))
            sliders_grid.addWidget(sl, row_idx, 1)
            sliders_grid.addWidget(val_lbl, row_idx, 2)
            self._pose_sliders[key] = (sl, val_lbl)

        opts_row = QHBoxLayout()
        self.chk_show_pivots = QCheckBox("Show Joint Pivot Markers")
        self.chk_show_pivots.setChecked(True)
        self.chk_show_pivots.toggled.connect(self._update_assembly_preview)
        opts_row.addWidget(self.chk_show_pivots)

        self.chk_approved_only = QCheckBox("Approved Components Only")
        self.chk_approved_only.setChecked(False)
        self.chk_approved_only.toggled.connect(self._update_assembly_preview)
        opts_row.addWidget(self.chk_approved_only)

        btn_reset_pose = QPushButton("Reset Neutral Pose")
        btn_reset_pose.clicked.connect(self._reset_assembly_pose)
        opts_row.addWidget(btn_reset_pose)
        opts_row.addStretch()

        self.lbl_assembly_status = QLabel("")
        self.lbl_assembly_status.setStyleSheet(f"font-size: 11px; color: {THEME_COLORS['text_secondary']};")

        layout.addLayout(sliders_grid)
        layout.addLayout(opts_row)
        layout.addWidget(self.lbl_assembly_status)
        return w

    def _build_availability_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(12, 12, 12, 12)
        self.table_availability = QTableWidget()
        self.table_availability.setColumnCount(7)
        self.table_availability.setHorizontalHeaderLabels([
            "Component Type", "Canonical Filename", "Availability", "Source Asset", "Dimensions", "QA Status", "Approval"
        ])
        self.table_availability.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table_availability)
        return w

    def _populate_list(self):
        self.list_components.clear()
        for comp in self._components:
            ctype = comp.get("component_type", "other")
            status = "Unavailable" if comp.get("is_unavailable") else comp.get("approval_status", "Pending")
            name = comp.get("component_name") or CANONICAL_COMPONENT_FILENAMES.get(ctype, ctype)
            item = QListWidgetItem(f"[{status}] {ctype}: {name}")
            item.setData(Qt.UserRole, comp)
            self.list_components.addItem(item)

        table = build_component_availability_table(self._components)
        avail_count = sum(1 for r in table if r["availability"] != "Unavailable")
        appr_count = sum(1 for r in table if r["approval_status"] == "Approved")
        self.lbl_avail_summary.setText(
            f"Target Coverage: {avail_count}/{len(EXCAVATOR_TARGET_COMPONENTS)} available | {appr_count} approved"
        )

    def _refresh_availability_table(self):
        rows = build_component_availability_table(self._components)
        self.table_availability.setRowCount(len(rows))
        for r_idx, row in enumerate(rows):
            dims = f"{row['dimensions'][0]}x{row['dimensions'][1]}" if row["dimensions"][0] else "-"
            vals = [
                row["component_type"],
                row["canonical_filename"],
                row["availability"],
                row["source_filename"] or "-",
                dims,
                row["qa_status"],
                row["approval_status"],
            ]
            for c_idx, val in enumerate(vals):
                self.table_availability.setItem(r_idx, c_idx, QTableWidgetItem(str(val)))

    def _on_select_component(self, row: int):
        if row < 0 or row >= self.list_components.count():
            self._selected_comp = None
            return
        comp = self.list_components.item(row).data(Qt.UserRole)
        self._selected_comp = comp

        src_p = Path(comp.get("source_path") or "")
        if src_p.is_file():
            with Image.open(src_p) as im:
                pm = _numpy_rgba_to_qpixmap(np.array(im.convert("RGBA")), draw_checkerboard=True)
                self.lbl_source_preview.setPixmap(
                    pm.scaled(self.lbl_source_preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
        else:
            self.lbl_source_preview.setText("Source missing")

        exp_p = Path(comp.get("export_path") or "")
        nx = float(comp.get("pivot_norm_x", 0.5))
        ny = float(comp.get("pivot_norm_y", 0.5))
        self.spin_rev_px.blockSignals(True)
        self.spin_rev_py.blockSignals(True)
        self.spin_rev_px.setValue(nx)
        self.spin_rev_py.setValue(ny)
        self.spin_rev_px.blockSignals(False)
        self.spin_rev_py.blockSignals(False)

        if exp_p.is_file() and not comp.get("is_unavailable"):
            with Image.open(exp_p) as im:
                pm_ext = _numpy_rgba_to_qpixmap(np.array(im.convert("RGBA")), draw_checkerboard=True)
            self.pivot_preview.set_sprite_pixmap(pm_ext, (nx, ny))
        else:
            self.pivot_preview.set_sprite_pixmap(None, (nx, ny))

        self.lbl_comp_info.setText(
            f"Type: {comp.get('component_type')} | BBox: ({comp.get('bbox_x')}, {comp.get('bbox_y')}, "
            f"{comp.get('bbox_w')}x{comp.get('bbox_h')}) | Size: {comp.get('export_width')}x{comp.get('export_height')} | "
            f"Approval: {comp.get('approval_status', 'Pending')}"
        )
        self._run_selected_qa()

    def _on_canvas_pivot_clicked(self, nx: float, ny: float):
        self.spin_rev_px.blockSignals(True)
        self.spin_rev_py.blockSignals(True)
        self.spin_rev_px.setValue(nx)
        self.spin_rev_py.setValue(ny)
        self.spin_rev_px.blockSignals(False)
        self.spin_rev_py.blockSignals(False)

    def _on_spin_pivot_changed(self):
        self.pivot_preview.set_pivot_norm((self.spin_rev_px.value(), self.spin_rev_py.value()))

    def _save_pivot_changes(self):
        if not self._selected_comp:
            return
        comp = self._selected_comp
        nx = self.spin_rev_px.value()
        ny = self.spin_rev_py.value()
        w = int(comp.get("export_width", 0))
        h = int(comp.get("export_height", 0))
        px, py = self.extractor.calculate_pivot_coordinates(w, h, nx, ny)
        comp["pivot_norm_x"] = nx
        comp["pivot_norm_y"] = ny
        comp["pivot_pixel_x"] = px
        comp["pivot_pixel_y"] = py
        comp["pivot_status"] = "Verified"
        if comp.get("id"):
            db.update_extracted_component(comp["id"], {
                "pivot_norm_x": nx,
                "pivot_norm_y": ny,
                "pivot_pixel_x": px,
                "pivot_pixel_y": py,
                "pivot_status": "Verified",
            })
        self._run_selected_qa()
        self.components_updated.emit()

    def _run_selected_qa(self):
        if not self._selected_comp:
            self.table_qa.setRowCount(0)
            return
        comp = self._selected_comp
        report = self.validator.validate_asset(
            image_path=comp.get("export_path") or "",
            component_type=comp.get("component_type", "other"),
            pivot_coords=(self.spin_rev_px.value(), self.spin_rev_py.value()),
            source_path=comp.get("source_path"),
            expected_source_hash=comp.get("source_hash") or None,
            is_unavailable=bool(comp.get("is_unavailable")),
        )
        comp["qa_status"] = report.overall_status
        self.table_qa.setRowCount(len(report.checks))
        for idx, chk in enumerate(report.checks):
            self.table_qa.setItem(idx, 0, QTableWidgetItem(chk.category))
            self.table_qa.setItem(idx, 1, QTableWidgetItem(chk.status))
            self.table_qa.setItem(idx, 2, QTableWidgetItem(chk.message))

    def _set_approval(self, new_status: str):
        if not self._selected_comp:
            return
        comp = self._selected_comp
        if new_status == "Approved" and (comp.get("is_unavailable") or comp.get("qa_status") == "Fail"):
            QMessageBox.warning(self, "Cannot Approve", "Unavailable or QA-Failed components cannot be approved.")
            return
        comp["approval_status"] = new_status
        comp["manual_review_status"] = "Reviewed"
        if comp.get("id"):
            db.update_extracted_component(comp["id"], {
                "approval_status": new_status,
                "manual_review_status": "Reviewed",
                "is_unavailable": 0,
            })
        cur_row = self.list_components.currentRow()
        self._populate_list()
        self._refresh_availability_table()
        if 0 <= cur_row < self.list_components.count():
            self.list_components.setCurrentRow(cur_row)
        self.components_updated.emit()

    def _mark_selected_unavailable(self):
        if not self._selected_comp:
            return
        comp = self._selected_comp
        comp["is_unavailable"] = 1
        comp["approval_status"] = "Rejected"
        if comp.get("id"):
            db.update_extracted_component(comp["id"], {
                "is_unavailable": 1,
                "approval_status": "Rejected",
                "manual_review_status": "Reviewed",
            })
        cur_row = self.list_components.currentRow()
        self._populate_list()
        self._refresh_availability_table()
        if 0 <= cur_row < self.list_components.count():
            self.list_components.setCurrentRow(cur_row)
        self.components_updated.emit()

    def _on_tab_changed(self, idx: int):
        if idx == 1:
            self._update_assembly_preview()
        elif idx == 2:
            self._refresh_availability_table()

    def _reset_assembly_pose(self):
        defaults = {"cabin_angle_deg": 0, "boom_angle_deg": -32, "stick_angle_deg": 108, "bucket_angle_deg": 45}
        for key, val in defaults.items():
            sl, lbl = self._pose_sliders[key]
            sl.blockSignals(True)
            sl.setValue(val)
            lbl.setText(f"{val}°")
            sl.blockSignals(False)
        self._update_assembly_preview()

    def _update_assembly_preview(self):
        approved_only = self.chk_approved_only.isChecked()
        by_type: Dict[str, Dict[str, Any]] = {}
        for comp in self._components:
            if comp.get("is_unavailable"):
                continue
            if approved_only and comp.get("approval_status") != "Approved":
                continue
            ctype = comp.get("component_type", "")
            if ctype in EXCAVATOR_TARGET_COMPONENTS and ctype not in by_type:
                by_type[ctype] = comp

        pose = {k: float(sl.value()) for k, (sl, _) in self._pose_sliders.items()}
        res = render_excavator_assembly_preview(
            by_type,
            pose=pose,
            canvas_size=(960, 540),
            show_pivots=self.chk_show_pivots.isChecked(),
        )
        pm = _numpy_rgba_to_qpixmap(res["image_rgba"], draw_checkerboard=True)
        self.lbl_assembly_canvas.setPixmap(
            pm.scaled(self.lbl_assembly_canvas.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
        rendered_txt = ", ".join(res["rendered_components"]) or "None"
        missing_txt = ", ".join(res["missing_components"]) or "None"
        self.lbl_assembly_status.setText(f"Rendered: [{rendered_txt}]  |  Missing / Unavailable: [{missing_txt}]")
