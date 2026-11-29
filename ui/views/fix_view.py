"""
Step 4: Fix Screen View
Only displays assets requiring fixes, organized by required action:
- Background Removal (white / solid background cutout with before/after compare)
- Collection Splitter (multi-object extraction into individual components)
- Regenerate List (export CSV/Markdown prompt fix list for AI image regenerator)
After a fix, the output copy is evaluated automatically and receives a clean KEEP verdict.
"""

from pathlib import Path
from typing import Any, Dict, List
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QClipboard, QGuiApplication
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel,
    QMessageBox, QPushButton, QTabWidget, QTextEdit,
    QVBoxLayout, QWidget
)

from app.config import THEME_COLORS
from core.auto_check_engine import AutoCheckEngine
from core.database import db
from ui.views.background_removal_view import BackgroundRemovalView
from ui.views.collection_splitter_view import CollectionSplitterView


class RegenerateListTab(QWidget):
    """Generates and exports AI image prompt fixes for text/watermarked assets."""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        header = QFrame()
        header.setProperty("class", "card")
        h_layout = QVBoxLayout(header)
        h_layout.setContentsMargins(16, 12, 16, 12)
        h_layout.setSpacing(6)

        title = QLabel("📋 AI Image Generator Fix List")
        title.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {THEME_COLORS['accent_primary']};")
        h_layout.addWidget(title)

        desc = QLabel(
            "Assets flagged with embedded text, numbers, or intrusive watermarks are best regenerated.\n"
            "Generate structured prompt fixes to feed directly into your AI generator (Midjourney, DALL-E, SD, FLUX)."
        )
        desc.setStyleSheet(f"font-size: 11px; color: {THEME_COLORS['text_secondary']};")
        h_layout.addWidget(desc)

        btn_row = QHBoxLayout()
        self.btn_generate = QPushButton("🔄 Refresh List")
        self.btn_generate.setCursor(Qt.PointingHandCursor)
        self.btn_generate.setStyleSheet(f"background-color: {THEME_COLORS['accent_primary']}; color: #0D1117; font-weight: 700; padding: 6px 14px; border-radius: 4px; border: none;")
        self.btn_generate.clicked.connect(self.populate_list)
        btn_row.addWidget(self.btn_generate)

        self.btn_copy = QPushButton("📋 Copy All")
        self.btn_copy.setCursor(Qt.PointingHandCursor)
        self.btn_copy.setProperty("class", "btn_secondary")
        self.btn_copy.clicked.connect(self._copy_to_clipboard)
        btn_row.addWidget(self.btn_copy)

        self.btn_export_md = QPushButton("📥 Export Markdown")
        self.btn_export_md.setCursor(Qt.PointingHandCursor)
        self.btn_export_md.setProperty("class", "btn_secondary")
        self.btn_export_md.clicked.connect(self._export_markdown)
        btn_row.addWidget(self.btn_export_md)

        self.btn_export_csv = QPushButton("📊 Export CSV")
        self.btn_export_csv.setCursor(Qt.PointingHandCursor)
        self.btn_export_csv.setProperty("class", "btn_secondary")
        self.btn_export_csv.clicked.connect(self._export_csv)
        btn_row.addWidget(self.btn_export_csv)
        btn_row.addStretch()
        h_layout.addLayout(btn_row)

        layout.addWidget(header)

        self.text_preview = QTextEdit()
        self.text_preview.setReadOnly(True)
        self.text_preview.setStyleSheet(f"""
            QTextEdit {{
                background-color: {THEME_COLORS['bg_input']};
                border: 1px solid {THEME_COLORS['border_subtle']};
                font-family: monospace;
                font-size: 11px;
                color: {THEME_COLORS['text_primary']};
                padding: 10px;
                border-radius: 4px;
            }}
        """)
        layout.addWidget(self.text_preview, stretch=1)

        self.populate_list()

    def populate_list(self):
        """Query assets flagged with text or watermark issues."""
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, filename, main_category, filter_reasons, filter_suggested_fix
                FROM assets
                WHERE filter_suggested_fix = 'regenerate_prompt'
                   OR filter_reasons LIKE '%text%'
                   OR filter_reasons LIKE '%watermark%'
                ORDER BY filename ASC;
            """)
            assets = [dict(r) for r in cursor.fetchall()]

        if not assets:
            self.text_preview.setPlainText("✨ No assets currently require AI regeneration. All inspected assets are clean of text and watermarks.")
            return

        lines = [
            "# AI Image Generator Prompt Corrections",
            f"Total flagged assets: {len(assets)}\n",
            "| Filename | Problem | Suggested Prompt Fix |",
            "|---|---|---|",
        ]

        for a in assets:
            fn = a["filename"]
            cat = a.get("main_category") or "construction equipment"
            prob = a.get("filter_reasons") or "Text/Watermark detected"
            prompt_fix = f"clean 2D side-view {cat} sprite, solid white background, NO text, NO labels, NO watermark, isolated single asset"
            lines.append(f"| `{fn}` | {prob} | `{prompt_fix}` |")

        self.text_preview.setPlainText("\n".join(lines))

    def _copy_to_clipboard(self):
        content = self.text_preview.toPlainText()
        if content:
            QGuiApplication.clipboard().setText(content)
            QMessageBox.information(self, "Copied", "Prompt regeneration list copied to clipboard.")

    def _export_markdown(self):
        content = self.text_preview.toPlainText()
        if not content:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export Prompt List (Markdown)", "ai_regenerate_list.md", "Markdown (*.md)")
        if path:
            Path(path).write_text(content, encoding="utf-8")
            QMessageBox.information(self, "Exported", f"Saved list to {path}")

    def _export_csv(self):
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT filename, main_category, filter_reasons
                FROM assets
                WHERE filter_suggested_fix = 'regenerate_prompt'
                   OR filter_reasons LIKE '%text%'
                   OR filter_reasons LIKE '%watermark%'
                ORDER BY filename ASC;
            """)
            rows = [dict(r) for r in cursor.fetchall()]

        if not rows:
            return

        csv_lines = ["Filename,Problem,Suggested_Prompt"]
        for r in rows:
            fn = r["filename"]
            cat = r.get("main_category") or "construction equipment"
            prob = r.get("filter_reasons", "").replace('"', '""')
            prompt = f"clean 2D side-view {cat} sprite, solid white background, NO text, NO labels, NO watermark, isolated single asset"
            csv_lines.append(f'"{fn}","{prob}","{prompt}"')

        path, _ = QFileDialog.getSaveFileName(self, "Export Prompt List (CSV)", "ai_regenerate_list.csv", "CSV (*.csv)")
        if path:
            Path(path).write_text("\n".join(csv_lines), encoding="utf-8")
            QMessageBox.information(self, "Exported", f"Saved CSV to {path}")


class FixView(QWidget):
    """Step 4 container view hosting Background Removal, Collection Splitter, and Regenerate List."""

    status_updated = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Top Banner showing Fix telemetry
        self.banner = QFrame()
        self.banner.setFixedHeight(38)
        self.banner.setStyleSheet(f"""
            QFrame {{
                background-color: {THEME_COLORS['bg_toolbar']};
                border-bottom: 1px solid {THEME_COLORS['border_subtle']};
                padding: 0 12px;
            }}
        """)
        b_layout = QHBoxLayout(self.banner)
        b_layout.setContentsMargins(12, 0, 12, 0)
        b_layout.setSpacing(10)

        self.lbl_fix_info = QLabel("🛠️ Fix Workspace — Resolve fixable assets without modifying originals")
        self.lbl_fix_info.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {THEME_COLORS['accent_primary']};")
        b_layout.addWidget(self.lbl_fix_info)
        b_layout.addStretch()

        self.lbl_fix_counts = QLabel("BG Fix: 0  |  Split Fix: 0  |  Prompt Fix: 0")
        self.lbl_fix_counts.setStyleSheet(f"font-size: 10px; color: {THEME_COLORS['text_muted']};")
        b_layout.addWidget(self.lbl_fix_counts)

        layout.addWidget(self.banner)

        self.tab_widget = QTabWidget(self)
        layout.addWidget(self.tab_widget, stretch=1)

        # Tab 0: Background Removal Sub-tab
        self.bg_removal_view = BackgroundRemovalView(self)
        self.bg_removal_view.status_updated.connect(self._on_fix_status_updated)
        self.tab_widget.addTab(self.bg_removal_view, "✂️ Remove Background")

        # Tab 1: Collection Splitter Sub-tab
        self.collection_splitter_view = CollectionSplitterView(self)
        self.collection_splitter_view.status_updated.connect(self._on_fix_status_updated)
        self.tab_widget.addTab(self.collection_splitter_view, "🔀 Split Collection")

        # Tab 2: Regenerate List Sub-tab
        self.regenerate_tab = RegenerateListTab(self)
        self.tab_widget.addTab(self.regenerate_tab, "📋 Regenerate AI Prompts")

    def _on_fix_status_updated(self):
        """When an asset is fixed, update counts and trigger re-check."""
        self.refresh()
        self.status_updated.emit()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def refresh(self):
        """Refresh active sub-tab data and counts banner."""
        stats = db.get_filter_stats()
        self.lbl_fix_counts.setText(
            f"✂️ BG Fix: {stats.get('fix_bg', 0)}  |  "
            f"🔀 Split Fix: {stats.get('fix_split', 0)}  |  "
            f"📋 Prompt Fix: {stats.get('fix_ai', 0)}"
        )
        idx = self.tab_widget.currentIndex()
        if idx == 0:
            self.bg_removal_view.refresh()
        elif idx == 1:
            self.collection_splitter_view.refresh()
        elif idx == 2:
            self.regenerate_tab.populate_list()
