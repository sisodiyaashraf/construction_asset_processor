"""
Game Ready Export View (Step 6) for Construction Asset Processor.
Exports approved GAME_READY assets into output/game_ready/<category>/ subfolders.
Generates:
  - manifest.csv (filename, original_filename, category, resolution, md5, date)
  - regenerate_list.md (failed assets + prompt fixes for AI generator)
  - rejected_report.md (rejected assets + reasons)
Non-destructive copy only, collision safety (_01, _02), and MD5 readback verification.
"""

import csv
import hashlib
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.config import OUTPUT_DIR, THEME_COLORS
from core.database import db
from core.processors.base import resolve_non_destructive_path
from ui.components.stat_card import StatCard


def compute_md5(file_path: Path) -> str:
    """Compute MD5 checksum of a file."""
    hasher = hashlib.md5()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


class ExportView(QWidget):
    """Step 6 View: Game Ready Asset Exporter with verification & reports."""

    status_updated = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.default_out_dir = Path(OUTPUT_DIR) / "game_ready"
        self._build_ui()
        self.refresh_preview()

    def _build_ui(self):
        c = THEME_COLORS
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)

        # Header card
        header = QFrame()
        header.setProperty("class", "card")
        h_layout = QVBoxLayout(header)
        h_layout.setContentsMargins(16, 14, 16, 14)
        h_layout.setSpacing(8)

        title = QLabel("📦 Game Ready Asset Export (Step 6)")
        title.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {c['accent_primary']};")
        h_layout.addWidget(title)

        desc = QLabel(
            "Exports approved game-ready assets non-destructively:\n"
            "• Clean folder structure: output/game_ready/<category>/\n"
            "• manifest.csv with MD5 hashes, dimensions, and timestamps\n"
            "• regenerate_list.md with AI generator prompt recommendations for damaged assets\n"
            "• rejected_report.md for unusable files\n"
            "• Readback verification: confirms MD5 integrity of every written file."
        )
        desc.setStyleSheet(f"font-size: 11px; color: {c['text_secondary']};")
        h_layout.addWidget(desc)

        # Destination Directory Selector
        dest_row = QHBoxLayout()
        dest_row.addWidget(QLabel("Target Directory:"))
        self.target_input = QLineEdit(str(self.default_out_dir))
        dest_row.addWidget(self.target_input, stretch=1)

        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(self._browse_target)
        dest_row.addWidget(btn_browse)
        h_layout.addLayout(dest_row)

        # Action Buttons
        btn_row = QHBoxLayout()
        self.btn_preview = QPushButton("🔍 Refresh Preview")
        self.btn_preview.setCursor(Qt.PointingHandCursor)
        self.btn_preview.clicked.connect(self.refresh_preview)
        btn_row.addWidget(self.btn_preview)

        self.btn_export = QPushButton("🚀 Export Game-Ready Assets Now")
        self.btn_export.setCursor(Qt.PointingHandCursor)
        self.btn_export.setStyleSheet(f"background-color: {c['status_success']}; color: #0D1117; font-weight: 700; padding: 7px 20px; border-radius: 4px; font-size: 12px;")
        self.btn_export.clicked.connect(self.execute_export)
        btn_row.addWidget(self.btn_export)
        btn_row.addStretch()
        h_layout.addLayout(btn_row)

        layout.addWidget(header)

        # Metrics Row
        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(10)
        self.card_approved = StatCard("Game Ready", "0", "Approved for export", "✅", accent_color=c["status_success"])
        self.card_review = StatCard("Needs Review", "0", "Awaiting review", "⚠️", accent_color=c["status_warning"])
        self.card_regen = StatCard("Regenerate", "0", "Needs AI re-run", "🔄", accent_color="#A855F7")
        self.card_rejected = StatCard("Rejected", "0", "Excluded", "❌", accent_color=c["status_error"])
        for card in [self.card_approved, self.card_review, self.card_regen, self.card_rejected]:
            metrics_row.addWidget(card)
        layout.addLayout(metrics_row)

        # Preview Table
        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["ID", "Target Filename", "Category", "Resolution", "Confidence"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setAlternatingRowColors(True)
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
        layout.addWidget(self.table, stretch=1)

    def _browse_target(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Select Export Target Directory", self.target_input.text())
        if dir_path:
            self.target_input.setText(dir_path)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_preview()

    def refresh_preview(self):
        """Query database and populate preview table."""
        stats = db.get_filter_stats()
        self.card_approved.set_value(str(stats["game_ready"]))
        self.card_review.set_value(str(stats["needs_review"]))
        self.card_regen.set_value(str(stats["needs_regenerate"]))
        self.card_rejected.set_value(str(stats["rejected"]))

        ready_assets = db.get_filtered_assets(tab_filter="game_ready", limit=500)
        self.table.setRowCount(len(ready_assets))
        for row, a in enumerate(ready_assets):
            fn = a.get("approved_filename") or a.get("suggested_filename") or a["filename"]
            cat = a.get("main_category") or "other"
            dims = f"{a.get('width', 0)} × {a.get('height', 0)}"
            conf = f"{float(a.get('pipeline_confidence') or a.get('confidence_score') or 95.0):.0f}%"

            self.table.setItem(row, 0, QTableWidgetItem(str(a["id"])))
            self.table.setItem(row, 1, QTableWidgetItem(fn))
            self.table.setItem(row, 2, QTableWidgetItem(cat))
            self.table.setItem(row, 3, QTableWidgetItem(dims))
            self.table.setItem(row, 4, QTableWidgetItem(conf))

    def execute_export(self):
        """Execute verified non-destructive export of game-ready assets."""
        ready_assets = db.get_filtered_assets(tab_filter="game_ready", limit=5000)
        if not ready_assets:
            QMessageBox.information(self, "No Assets Ready", "No assets are currently marked as GAME READY.")
            return

        out_root = Path(self.target_input.text().strip() or str(self.default_out_dir))
        out_root.mkdir(parents=True, exist_ok=True)

        exported_count = 0
        verified_count = 0
        now_str = datetime.now().isoformat()
        manifest_rows = [["filename", "original_filename", "category", "width", "height", "md5", "export_date"]]

        for a in ready_assets:
            cat = (a.get("main_category") or "other").lower().replace(" ", "_")
            cat_dir = out_root / cat
            cat_dir.mkdir(parents=True, exist_ok=True)

            # Choose cleanest source copy
            src_path = None
            for key in ["current_path", "processed_path", "original_path"]:
                val = a.get(key)
                if val and Path(val).exists():
                    src_path = Path(val)
                    break

            if not src_path or not src_path.exists():
                continue

            base_name = a.get("approved_filename") or a.get("suggested_filename") or src_path.name
            dst_path = resolve_non_destructive_path(cat_dir, base_name)

            # Compute source MD5
            src_md5 = compute_md5(src_path)

            # Copy file
            shutil.copy2(src_path, dst_path)
            exported_count += 1

            # Verification pass: read back written file and confirm MD5
            written_md5 = compute_md5(dst_path)
            if written_md5 == src_md5:
                verified_count += 1
            else:
                logger.warning("MD5 mismatch for exported file %s", dst_path.name)

            manifest_rows.append([
                dst_path.name,
                a.get("filename", src_path.name),
                cat,
                str(a.get("width", 0)),
                str(a.get("height", 0)),
                written_md5,
                now_str,
            ])

        # Write manifest.csv
        manifest_path = out_root / "manifest.csv"
        with open(manifest_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerows(manifest_rows)

        # Write regenerate_list.md
        regen_assets = db.get_filtered_assets(tab_filter="needs_regenerate", limit=5000)
        regen_lines = [
            "# AI Image Generator Prompt Fix List",
            f"Generated: {now_str}",
            f"Total Assets Needing AI Regeneration: {len(regen_assets)}",
            "",
            "| Filename | Detected Issues | Suggested AI Prompt Fix |",
            "|---|---|---|",
        ]
        for ra in regen_assets:
            fn = ra.get("filename", "")
            issues = ra.get("filter_reasons") or ra.get("quality_issues") or "Text/Watermark detected"
            prompt = ra.get("pipeline_prompt_fix") or f"2D side-view {ra.get('main_category', 'asset')}, vector art, isolated on white background, no text, no watermark"
            regen_lines.append(f"| `{fn}` | {issues} | `{prompt}` |")

        regen_path = out_root / "regenerate_list.md"
        regen_path.write_text("\n".join(regen_lines), encoding="utf-8")

        # Write rejected_report.md
        rej_assets = db.get_filtered_assets(tab_filter="rejected", limit=5000)
        rej_lines = [
            "# Rejected Assets Report",
            f"Generated: {now_str}",
            f"Total Rejected Assets: {len(rej_assets)}",
            "",
            "| Filename | Reason Rejected | Category |",
            "|---|---|---|",
        ]
        for r in rej_assets:
            fn = r.get("filename", "")
            reason = r.get("filter_reasons") or "Duplicate, corrupt or off-topic"
            cat = r.get("main_category") or "unclassified"
            rej_lines.append(f"| `{fn}` | {reason} | {cat} |")

        rej_path = out_root / "rejected_report.md"
        rej_path.write_text("\n".join(rej_lines), encoding="utf-8")

        QMessageBox.information(
            self, "Export Complete & Verified",
            f"Exported: {exported_count} assets\n"
            f"Verified Integrity: {verified_count}/{exported_count} MD5 matches\n"
            f"Output Folder: {out_root}\n\n"
            f"Generated Files:\n"
            f"• {manifest_path.name}\n"
            f"• {regen_path.name}\n"
            f"• {rej_path.name}"
        )
        self.status_updated.emit()
