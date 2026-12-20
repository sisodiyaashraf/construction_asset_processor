"""
Dump Truck Asset Identification & Short Naming View (Phase 9)
Construction Asset Processor

Provides full PySide6 interface for:
- Vehicle selector (Dump Truck active)
- Source image gallery & full image preview
- Short, consistent snake_case component naming editor
- Category & identification status controls (Confirmed, Needs Review, Duplicate, Rejected)
- Dual-background extraction preview (Dark vs Light canvas)
- Manifest generation & folder organization validation
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFrame, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar,
    QPushButton, QScrollArea, QSplitter, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget
)

from app.config import THEME_COLORS
from core.database import db
from core.dump_truck_organizer_engine import (
    CANONICAL_MAIN_COMPONENTS, CANONICAL_OTHER_COMPONENTS,
    DUMP_TRUCK_ORGANIZED_DIR, REVIEW_STATUSES,
    DumpTruckOrganizerEngine
)
from ui.components.stat_card import StatCard


class DumpTruckOrganizerView(QWidget):
    """Primary View for Dump Truck Identification, Short Naming & Organization (Phase 9)."""

    manifest_updated = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = DumpTruckOrganizerEngine()
        self.manifest_data: Dict[str, Any] = {}
        self.filtered_components: List[Dict[str, Any]] = []
        self.selected_component: Optional[Dict[str, Any]] = None

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(12)

        # 1. Header & Vehicle Selector Bar
        self._build_header_bar(main_layout)

        # 2. Statistics Metric Cards Bar
        self._build_stats_section(main_layout)

        # 3. Main Workspace Splitter (Left Table/Gallery, Right Inspector)
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setStyleSheet(f"""
            QSplitter::handle {{
                background-color: {THEME_COLORS['border_subtle']};
                width: 2px;
            }}
        """)

        # Left Container (Filters + Component Table)
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 10, 0)
        left_layout.setSpacing(8)

        self._build_filter_bar(left_layout)
        self._build_component_table(left_layout)

        # Right Container (Dual Preview & Inspector)
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(10, 0, 0, 0)
        right_layout.setSpacing(10)

        self._build_inspector_panel(right_layout)

        self.splitter.addWidget(left_widget)
        self.splitter.addWidget(right_widget)
        self.splitter.setSizes([750, 450])

        main_layout.addWidget(self.splitter, 1)

        # Load initial manifest dataset
        self.reload_manifest()

    def _build_header_bar(self, parent_layout: QVBoxLayout):
        header_card = QFrame()
        header_card.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME_COLORS['bg_card']};
                border: 1px solid {THEME_COLORS['border_subtle']};
                border-radius: 8px;
                padding: 10px;
            }}
        """)
        h_layout = QHBoxLayout(header_card)
        h_layout.setContentsMargins(12, 6, 12, 6)

        title_box = QVBoxLayout()
        title_lbl = QLabel("🚚 Dump Truck Identification & Component Naming System")
        title_lbl.setStyleSheet(f"color: {THEME_COLORS['text_primary']}; font-size: 16px; font-weight: bold;")
        sub_lbl = QLabel("Short, consistent snake_case taxonomy, dual-background QA preview & manifest manager")
        sub_lbl.setStyleSheet(f"color: {THEME_COLORS['text_secondary']}; font-size: 11px;")
        title_box.addWidget(title_lbl)
        title_box.addWidget(sub_lbl)

        h_layout.addLayout(title_box)
        h_layout.addStretch()

        # Vehicle Selector Dropdown
        veh_lbl = QLabel("Active Vehicle:")
        veh_lbl.setStyleSheet(f"color: {THEME_COLORS['text_secondary']}; font-weight: bold;")
        self.veh_combo = QComboBox()
        self.veh_combo.addItems([
            "🚚 Dump Truck (Active Stage)",
            "🏗️ Mobile Crane (Pending Approval)",
            "🚜 Backhoe Loader (Pending Approval)",
            "🚛 Lowboy Heavy Haul (Pending Approval)",
        ])
        self.veh_combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {THEME_COLORS['bg_input']};
                color: {THEME_COLORS['text_primary']};
                border: 1px solid {THEME_COLORS['border_medium']};
                border-radius: 4px;
                padding: 5px 10px;
                font-weight: bold;
            }}
        """)
        h_layout.addWidget(veh_lbl)
        h_layout.addWidget(self.veh_combo)

        # Action Buttons
        self.btn_run_audit = QPushButton("🔄 Re-Audit Source")
        self.btn_run_audit.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME_COLORS['bg_card_hover']};
                color: {THEME_COLORS['text_primary']};
                border: 1px solid {THEME_COLORS['border_medium']};
                border-radius: 4px;
                padding: 6px 12px;
                font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {THEME_COLORS['border_medium']}; }}
        """)
        self.btn_run_audit.clicked.connect(self.on_re_audit)

        self.btn_extract = QPushButton("⚡ Extract Components")
        self.btn_extract.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME_COLORS['accent_primary']};
                color: {THEME_COLORS['text_inverse']};
                border-radius: 4px;
                padding: 6px 14px;
                font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {THEME_COLORS['accent_hover']}; }}
        """)
        self.btn_extract.clicked.connect(self.on_extract_components)

        h_layout.addWidget(self.btn_run_audit)
        h_layout.addWidget(self.btn_extract)

        parent_layout.addWidget(header_card)

    def _build_stats_section(self, parent_layout: QVBoxLayout):
        stats_container = QWidget()
        s_layout = QHBoxLayout(stats_container)
        s_layout.setContentsMargins(0, 0, 0, 0)
        s_layout.setSpacing(10)

        self.card_sources = StatCard("Source Images", "24", "Original imported", THEME_COLORS['accent_secondary'])
        self.card_cutouts = StatCard("Total Cutouts", "459", "Parsed regions", THEME_COLORS['text_primary'])
        self.card_confirmed = StatCard("Confirmed", "64", "Main/Other parts", THEME_COLORS['status_success'])
        self.card_review = StatCard("Needs Review", "82", "Uncertain hit", THEME_COLORS['status_warning'])
        self.card_duplicates = StatCard("Duplicates", "313", "Alt/Redundant", THEME_COLORS['status_info'])
        self.card_rejected = StatCard("Rejected", "0", "Noise/Unusable", THEME_COLORS['status_error'])

        for c in [self.card_sources, self.card_cutouts, self.card_confirmed, self.card_review, self.card_duplicates, self.card_rejected]:
            s_layout.addWidget(c)

        parent_layout.addWidget(stats_container)

    def _build_filter_bar(self, parent_layout: QVBoxLayout):
        f_card = QFrame()
        f_card.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME_COLORS['bg_card']};
                border: 1px solid {THEME_COLORS['border_subtle']};
                border-radius: 6px;
                padding: 4px;
            }}
        """)
        f_layout = QHBoxLayout(f_card)
        f_layout.setContentsMargins(8, 4, 8, 4)

        lbl_cat = QLabel("Category:")
        lbl_cat.setStyleSheet(f"color: {THEME_COLORS['text_secondary']};")
        self.filter_category = QComboBox()
        self.filter_category.addItems(["All Categories", "Main Components", "Other Components", "Rejected"])
        self.filter_category.currentTextChanged.connect(self.apply_filters)

        lbl_status = QLabel("Status:")
        lbl_status.setStyleSheet(f"color: {THEME_COLORS['text_secondary']};")
        self.filter_status = QComboBox()
        self.filter_status.addItems(["All Statuses", "Confirmed", "Needs Review", "Duplicate", "Rejected"])
        self.filter_status.currentTextChanged.connect(self.apply_filters)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search component name (e.g., dump_bed, chassis)...")
        self.search_input.textChanged.connect(self.apply_filters)

        f_layout.addWidget(lbl_cat)
        f_layout.addWidget(self.filter_category)
        f_layout.addWidget(lbl_status)
        f_layout.addWidget(self.filter_status)
        f_layout.addWidget(self.search_input, 1)

        parent_layout.addWidget(f_card)

    def _build_component_table(self, parent_layout: QVBoxLayout):
        self.table = QTableWidget()
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels([
            "#", "Short Name", "Category", "Status", "Relationship", "Folder", "Source Image"
        ])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {THEME_COLORS['bg_card']};
                color: {THEME_COLORS['text_primary']};
                gridline-color: {THEME_COLORS['border_subtle']};
                border: 1px solid {THEME_COLORS['border_subtle']};
                border-radius: 6px;
            }}
            QHeaderView::section {{
                background-color: {THEME_COLORS['bg_input']};
                color: {THEME_COLORS['text_secondary']};
                border: 1px solid {THEME_COLORS['border_subtle']};
                padding: 6px;
                font-weight: bold;
            }}
            QTableWidget::item:selected {{
                background-color: {THEME_COLORS['bg_card_hover']};
                color: {THEME_COLORS['accent_primary']};
            }}
        """)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 45)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.Stretch)

        self.table.itemSelectionChanged.connect(self.on_table_selection_changed)
        parent_layout.addWidget(self.table, 1)

    def _build_inspector_panel(self, parent_layout: QVBoxLayout):
        insp_card = QFrame()
        insp_card.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME_COLORS['bg_card']};
                border: 1px solid {THEME_COLORS['border_subtle']};
                border-radius: 8px;
                padding: 10px;
            }}
        """)
        insp_layout = QVBoxLayout(insp_card)
        insp_layout.setContentsMargins(12, 12, 12, 12)
        insp_layout.setSpacing(10)

        insp_title = QLabel("🔍 Component Inspection & Dual-Background QA")
        insp_title.setStyleSheet(f"color: {THEME_COLORS['accent_primary']}; font-size: 14px; font-weight: bold;")
        insp_layout.addWidget(insp_title)

        # Dual-Background Preview Display (Dark vs Light)
        self.lbl_preview_canvas = QLabel()
        self.lbl_preview_canvas.setAlignment(Qt.AlignCenter)
        self.lbl_preview_canvas.setFixedHeight(230)
        self.lbl_preview_canvas.setStyleSheet(f"""
            QLabel {{
                background-color: {THEME_COLORS['bg_input']};
                border: 1px dashed {THEME_COLORS['border_medium']};
                border-radius: 6px;
            }}
        """)
        self.lbl_preview_canvas.setText("Select a component to inspect dual-background preview")
        insp_layout.addWidget(self.lbl_preview_canvas)

        # Editable Form Fields
        form_layout = QGridLayout()
        form_layout.setSpacing(8)

        lbl_name = QLabel("Short Name:")
        lbl_name.setStyleSheet(f"color: {THEME_COLORS['text_secondary']}; font-weight: bold;")
        self.input_short_name = QLineEdit()
        self.input_short_name.setStyleSheet(f"background-color: {THEME_COLORS['bg_input']}; color: {THEME_COLORS['text_primary']}; border: 1px solid {THEME_COLORS['border_medium']}; padding: 4px;")

        lbl_cat = QLabel("Category:")
        lbl_cat.setStyleSheet(f"color: {THEME_COLORS['text_secondary']}; font-weight: bold;")
        self.combo_category = QComboBox()
        self.combo_category.addItems(["main_component", "other_component", "rejected"])

        lbl_st = QLabel("Status:")
        lbl_st.setStyleSheet(f"color: {THEME_COLORS['text_secondary']}; font-weight: bold;")
        self.combo_status = QComboBox()
        self.combo_status.addItems(REVIEW_STATUSES)

        lbl_rel = QLabel("Relationship:")
        lbl_rel.setStyleSheet(f"color: {THEME_COLORS['text_secondary']}; font-weight: bold;")
        self.combo_relationship = QComboBox()
        self.combo_relationship.addItems(["unique", "alternate_version", "duplicate_of"])

        form_layout.addWidget(lbl_name, 0, 0)
        form_layout.addWidget(self.input_short_name, 0, 1)
        form_layout.addWidget(lbl_cat, 1, 0)
        form_layout.addWidget(self.combo_category, 1, 1)
        form_layout.addWidget(lbl_st, 2, 0)
        form_layout.addWidget(self.combo_status, 2, 1)
        form_layout.addWidget(lbl_rel, 3, 0)
        form_layout.addWidget(self.combo_relationship, 3, 1)

        insp_layout.addLayout(form_layout)

        # Rejection Reason / Notes Input
        lbl_rej = QLabel("Rejection Reason / Notes:")
        lbl_rej.setStyleSheet(f"color: {THEME_COLORS['text_secondary']}; font-weight: bold;")
        self.input_notes = QTextEdit()
        self.input_notes.setFixedHeight(60)
        self.input_notes.setStyleSheet(f"background-color: {THEME_COLORS['bg_input']}; color: {THEME_COLORS['text_primary']}; border: 1px solid {THEME_COLORS['border_medium']};")
        insp_layout.addWidget(lbl_rej)
        insp_layout.addWidget(self.input_notes)

        # Save Entry Action Button
        self.btn_save_entry = QPushButton("💾 Save Component Details")
        self.btn_save_entry.setStyleSheet(f"""
            QPushButton {{
                background-color: {THEME_COLORS['accent_primary']};
                color: {THEME_COLORS['text_inverse']};
                border-radius: 4px;
                padding: 8px;
                font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {THEME_COLORS['accent_hover']}; }}
        """)
        self.btn_save_entry.clicked.connect(self.on_save_component_details)
        insp_layout.addWidget(self.btn_save_entry)

        insp_layout.addStretch()
        parent_layout.addWidget(insp_card)

    def reload_manifest(self):
        """Reload manifest data and refresh table display."""
        self.manifest_data = self.engine.load_manifest()

        # Update metric cards
        self.card_sources.set_value(str(self.manifest_data.get("total_source_images", 0)))
        self.card_cutouts.set_value(str(self.manifest_data.get("total_components", 0)))
        self.card_confirmed.set_value(str(self.manifest_data.get("confirmed_count", 0)))
        self.card_review.set_value(str(self.manifest_data.get("needs_review_count", 0)))
        self.card_duplicates.set_value(str(self.manifest_data.get("duplicate_count", 0)))
        self.card_rejected.set_value(str(self.manifest_data.get("rejected_count", 0)))

        self.apply_filters()

    def apply_filters(self):
        """Filter manifest components based on category, status, and search terms."""
        all_comps = self.manifest_data.get("components", [])

        cat_filter = self.filter_category.currentText()
        st_filter = self.filter_status.currentText()
        search_q = self.search_input.text().strip().lower()

        filtered = []
        for c in all_comps:
            # Category match
            if cat_filter == "Main Components" and c.get("component_category") != "main_component":
                continue
            if cat_filter == "Other Components" and c.get("component_category") != "other_component":
                continue
            if cat_filter == "Rejected" and c.get("component_category") != "rejected":
                continue

            # Status match
            if st_filter != "All Statuses" and c.get("review_status") != st_filter:
                continue

            # Search match
            if search_q:
                c_name = c.get("component_name", "").lower()
                src_name = c.get("source_filename", "").lower()
                if search_q not in c_name and search_q not in src_name:
                    continue

            filtered.append(c)

        self.filtered_components = filtered
        self.populate_table()

    def populate_table(self):
        """Populate the table widget with filtered component records."""
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.filtered_components))

        for row, c in enumerate(self.filtered_components):
            c_name = c.get("component_name", "")
            cat = c.get("component_category", "")
            st = c.get("review_status", "")
            rel = c.get("duplicate_relationship", "")
            folder = c.get("folder", "")
            src_fn = c.get("source_filename", "")

            item_id = QTableWidgetItem(str(row + 1))
            item_id.setTextAlignment(Qt.AlignCenter)

            item_name = QTableWidgetItem(c_name)
            item_name.setFont(QFont("Consolas", 10, QFont.Bold))

            item_cat = QTableWidgetItem(cat)
            item_st = QTableWidgetItem(st)

            # Color code status
            if st == "Confirmed":
                item_st.setForeground(QColor(THEME_COLORS['status_success']))
            elif st == "Needs Review":
                item_st.setForeground(QColor(THEME_COLORS['status_warning']))
            elif st == "Duplicate":
                item_st.setForeground(QColor(THEME_COLORS['status_info']))
            elif st == "Rejected":
                item_st.setForeground(QColor(THEME_COLORS['status_error']))

            item_rel = QTableWidgetItem(rel)
            item_folder = QTableWidgetItem(folder)
            item_src = QTableWidgetItem(src_fn[:40] + "..." if len(src_fn) > 40 else src_fn)

            self.table.setItem(row, 0, item_id)
            self.table.setItem(row, 1, item_name)
            self.table.setItem(row, 2, item_cat)
            self.table.setItem(row, 3, item_st)
            self.table.setItem(row, 4, item_rel)
            self.table.setItem(row, 5, item_folder)
            self.table.setItem(row, 6, item_src)

        if self.filtered_components:
            self.table.selectRow(0)

    def on_table_selection_changed(self):
        """Handle component selection change in the table."""
        selected_rows = self.table.selectedItems()
        if not selected_rows:
            return

        row = selected_rows[0].row()
        if 0 <= row < len(self.filtered_components):
            comp = self.filtered_components[row]
            self.selected_component = comp

            # Populate inspector form
            self.input_short_name.setText(comp.get("component_name", ""))
            self.combo_category.setCurrentText(comp.get("component_category", "main_component"))
            self.combo_status.setCurrentText(comp.get("review_status", "Confirmed"))
            self.combo_relationship.setCurrentText(comp.get("duplicate_relationship", "unique"))
            self.input_notes.setText(comp.get("rejection_reason") or comp.get("notes") or "")

            # Load dual-background preview card if generated
            c_name = comp.get("component_name", "")
            preview_p = DUMP_TRUCK_ORGANIZED_DIR / "previews" / f"preview_{c_name}.png"
            if preview_p.exists():
                pix = QPixmap(str(preview_p))
                self.lbl_preview_canvas.setPixmap(pix.scaled(440, 220, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                self.lbl_preview_canvas.setText(f"Preview pending extraction for {c_name}")

    def on_save_component_details(self):
        """Save edited component details back to manifest data."""
        if not self.selected_component:
            return

        old_name = self.selected_component.get("component_name")
        new_name = sanitize_name(self.input_short_name.text().strip())
        new_cat = self.combo_category.currentText()
        new_st = self.combo_status.currentText()
        new_rel = self.combo_relationship.currentText()
        notes = self.input_notes.toPlainText().strip()

        self.selected_component["component_name"] = new_name
        self.selected_component["component_category"] = new_cat
        self.selected_component["review_status"] = new_st
        self.selected_component["duplicate_relationship"] = new_rel

        if new_st == "Rejected" or new_cat == "rejected":
            self.selected_component["rejection_reason"] = notes
            self.selected_component["folder"] = "rejected"
        else:
            self.selected_component["notes"] = notes
            self.selected_component["folder"] = "components" if new_cat == "main_component" else "other_components"

        self.engine.save_manifest(self.manifest_data)
        self.reload_manifest()
        QMessageBox.information(self, "Saved", f"Component details updated for '{new_name}'.")

    def on_re_audit(self):
        """Re-runs complete source import and audit."""
        self.manifest_data = self.engine.import_and_audit_source_images()
        self.reload_manifest()
        QMessageBox.information(self, "Audit Complete", "Dump Truck source images re-audited successfully.")

    def on_extract_components(self):
        """Triggers component background removal, PNG extraction & dual-background preview card rendering."""
        QMessageBox.information(self, "Extraction Started", "Extracting transparent PNG components into components/, other_components/ and rejected/...")
        mdata = self.engine.execute_component_extraction(self.manifest_data)
        self.reload_manifest()
        QMessageBox.information(self, "Extraction Complete", f"Successfully extracted {mdata.get('total_components', 0)} Dump Truck components!")
