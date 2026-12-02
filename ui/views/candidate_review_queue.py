"""
Candidate Review Queue Widget (Step 4 UI Component)
Displays small candidate crop tiles with context.
Accepts user feedback: Real (Y), Not real (N), Skip (S).
Stores choices in ground_truth table.
Marking "Not real" removes the flag; if no other flags remain, moves asset to GAME_READY.
"""

import csv
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QImage, QKeyEvent, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.database import db


class CandidateTileWidget(QFrame):
    """Tile presenting a candidate crop with surrounding context and details."""

    def __init__(self, candidate: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.candidate = candidate
        self.setFrameShape(QFrame.StyledPanel)
        self.setStyleSheet("""
            CandidateTileWidget {
                background-color: #2b2b2b;
                border: 2px solid #3c3f41;
                border-radius: 8px;
                padding: 10px;
            }
        """)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # Header: Asset ID and Candidate Type
        hdr = QHBoxLayout()
        aid = self.candidate.get("asset_id", 0)
        ctype = self.candidate.get("candidate_type", "Text Candidate").title()
        title_lbl = QLabel(f"Asset #{aid} — {ctype}")
        title_font = QFont()
        title_font.setBold(True)
        title_font.setPointSize(11)
        title_lbl.setFont(title_font)
        title_lbl.setStyleSheet("color: #ffffff;")
        hdr.addWidget(title_lbl)
        hdr.addStretch()
        layout.addLayout(hdr)

        # Filename
        fn = self.candidate.get("filename", "")
        fn_lbl = QLabel(f"File: {fn}")
        fn_lbl.setStyleSheet("color: #aaaaaa; font-size: 11px;")
        layout.addWidget(fn_lbl)

        # Crop Image Display
        crop_path = self.candidate.get("crop_path", "")
        self.img_lbl = QLabel()
        self.img_lbl.setAlignment(Qt.AlignCenter)
        self.img_lbl.setStyleSheet("background-color: #1e1e1e; border: 1px solid #444; border-radius: 4px;")
        self.img_lbl.setMinimumHeight(140)

        if crop_path and Path(crop_path).exists():
            pix = QPixmap(str(crop_path))
            if not pix.isNull():
                self.img_lbl.setPixmap(pix.scaled(320, 140, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                self.img_lbl.setText("[Failed to load image]")
        else:
            self.img_lbl.setText("[Crop image not found]")

        layout.addWidget(self.img_lbl)

        # Coordinates & details
        bx = self.candidate.get("box_x", 0)
        by = self.candidate.get("box_y", 0)
        bw = self.candidate.get("box_w", 0)
        bh = self.candidate.get("box_h", 0)
        coord_lbl = QLabel(f"ROI: ({bx}, {by}, {bw}x{bh}) | Score: {self.candidate.get('score', 'N/A')}")
        coord_lbl.setStyleSheet("color: #888888; font-size: 11px;")
        layout.addWidget(coord_lbl)


class CandidateReviewQueueWidget(QWidget):
    """
    Sub-pane for Candidate & Fast One-Key Tile Review Queue.
    Supports rapid single-key auto-advance flow:
      - [Space] / [1] / [N]: Clear / Not Real / Approve Clean -> Next
      - [2] / [Y]: Confirm Real Issue -> Next
      - [3] / [W]: Flag Watermark -> Next
      - [4] / [X]: Reject Tile -> Next
      - [S]: Skip -> Next
      - [Z] / [Backspace]: Step Back / Undo
    """

    candidate_reviewed = Signal(dict, str)  # candidate, user_choice

    def __init__(self, parent=None):
        super().__init__(parent)
        self._all_candidates: List[Dict[str, Any]] = []
        self.candidates: List[Dict[str, Any]] = []
        self.current_idx = 0
        self.history: List[int] = []
        self.setFocusPolicy(Qt.StrongFocus)
        self._init_ui()
        self.load_candidates()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(12)

        # Header Title + Mode Toggle
        hdr_row = QHBoxLayout()
        title = QLabel("One-Key Tile Review Queue")
        title_font = QFont()
        title_font.setPointSize(14)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setStyleSheet("color: #ffffff;")
        hdr_row.addWidget(title)
        hdr_row.addStretch()

        self.btn_load_sparkles = QPushButton("Load Unverified Sparkles")
        self.btn_load_sparkles.setStyleSheet("background-color: #7c3aed; color: white; padding: 6px 10px; border-radius: 4px; font-size: 11px;")
        self.btn_load_sparkles.clicked.connect(self.load_unverified_sparkles)
        hdr_row.addWidget(self.btn_load_sparkles)

        self.btn_load_text_inpaints = QPushButton("Load Text Inpaints")
        self.btn_load_text_inpaints.setStyleSheet("background-color: #0d9488; color: white; padding: 6px 10px; border-radius: 4px; font-size: 11px;")
        self.btn_load_text_inpaints.clicked.connect(self.load_text_inpaints)
        hdr_row.addWidget(self.btn_load_text_inpaints)

        self.btn_load_scene_text = QPushButton("Load Scene Text Tiles")
        self.btn_load_scene_text.setStyleSheet("background-color: #d97706; color: white; padding: 6px 10px; border-radius: 4px; font-size: 11px;")
        self.btn_load_scene_text.clicked.connect(self.load_scene_text_flags)
        hdr_row.addWidget(self.btn_load_scene_text)

        self.btn_load_children = QPushButton("Load Blocking Children")
        self.btn_load_children.setStyleSheet("background-color: #2563eb; color: white; padding: 6px 10px; border-radius: 4px; font-size: 11px;")
        self.btn_load_children.clicked.connect(self.load_non_ready_children)
        hdr_row.addWidget(self.btn_load_children)

        self.btn_load_stratified = QPushButton("Load Stratified Children")
        self.btn_load_stratified.setStyleSheet("background-color: #4f46e5; color: white; padding: 6px 10px; border-radius: 4px; font-size: 11px;")
        self.btn_load_stratified.clicked.connect(self.load_stratified_children)
        hdr_row.addWidget(self.btn_load_stratified)

        self.btn_load_artifacts = QPushButton("Load Leftover Artifacts")
        self.btn_load_artifacts.setStyleSheet("background-color: #dc2626; color: white; padding: 6px 10px; border-radius: 4px; font-size: 11px;")
        self.btn_load_artifacts.clicked.connect(self.load_leftover_artifacts)
        hdr_row.addWidget(self.btn_load_artifacts)

        self.btn_load_quickscan = QPushButton("Load Quick-Scan Sheets")
        self.btn_load_quickscan.setStyleSheet("background-color: #059669; color: white; padding: 6px 10px; border-radius: 4px; font-size: 11px;")
        self.btn_load_quickscan.clicked.connect(self.load_advisory_quickscan)
        hdr_row.addWidget(self.btn_load_quickscan)

        self.btn_load_all = QPushButton("Load Candidate Flags")
        self.btn_load_all.setStyleSheet("background-color: #374151; color: white; padding: 6px 10px; border-radius: 4px; font-size: 11px;")
        self.btn_load_all.clicked.connect(lambda: self.load_candidates(None))
        hdr_row.addWidget(self.btn_load_all)

        self.btn_export_csv = QPushButton("Export Labels CSV")
        self.btn_export_csv.setStyleSheet("background-color: #0284c7; color: white; padding: 6px 10px; border-radius: 4px; font-size: 11px;")
        self.btn_export_csv.clicked.connect(self._on_export_csv_clicked)
        hdr_row.addWidget(self.btn_export_csv)
        main_layout.addLayout(hdr_row)

        # Instructions + Detector Filter Row
        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Detector Filter:"))
        self.detector_filter_combo = QComboBox()
        self.detector_filter_combo.addItems([
            "All Detectors",
            "Gemini Sparkle Mark",
            "text_inpaint_review",
            "scene_text_review",
            "text_edge_review",
            "child_cutout_tile",
        ])
        self.detector_filter_combo.currentTextChanged.connect(self._apply_detector_filter)
        filter_row.addWidget(self.detector_filter_combo)
        filter_row.addStretch()
        main_layout.addLayout(filter_row)

        instr = QLabel(
            "One-Key Flow (auto-advances): [Space / 1 / N] Clean / Approve • "
            "[2 / Y] Real Issue • [3 / W] Flag Watermark • [4 / X] Reject • [S] Skip • [Z] Undo"
        )
        instr.setStyleSheet("color: #bbbbbb; font-size: 12px;")
        main_layout.addWidget(instr)

        self.counter_lbl = QLabel("Labeled: 0 / 0 | Remaining Tiles: 0")
        self.counter_lbl.setStyleSheet("color: #93c5fd; font-weight: bold; font-size: 12px;")
        main_layout.addWidget(self.counter_lbl)

        # Progress bar
        self.prog_bar = QProgressBar()
        self.prog_bar.setRange(0, 100)
        self.prog_bar.setValue(0)
        self.prog_bar.setStyleSheet("""
            QProgressBar {
                border: 1px solid #444;
                border-radius: 4px;
                text-align: center;
                background-color: #222;
                color: white;
            }
            QProgressBar::chunk {
                background-color: #3b82f6;
            }
        """)
        main_layout.addWidget(self.prog_bar)

        # Tile Container Area
        self.tile_container = QWidget()
        self.tile_layout = QVBoxLayout(self.tile_container)
        self.tile_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self.tile_container, stretch=1)

        # Feedback / Status Label
        self.status_lbl = QLabel("")
        self.status_lbl.setAlignment(Qt.AlignCenter)
        self.status_lbl.setStyleSheet("font-weight: bold; font-size: 12px; color: #10b981;")
        main_layout.addWidget(self.status_lbl)

        # Action Buttons Layout
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)

        self.btn_not_real = QPushButton("Clean / Approve (Space / 1 / N)")
        self.btn_not_real.setStyleSheet("background-color: #16a34a; color: white; padding: 10px; font-weight: bold; border-radius: 6px;")
        self.btn_not_real.clicked.connect(self.mark_not_real)

        self.btn_real = QPushButton("Real Issue (2 / Y)")
        self.btn_real.setStyleSheet("background-color: #dc2626; color: white; padding: 10px; font-weight: bold; border-radius: 6px;")
        self.btn_real.clicked.connect(self.mark_real)

        self.btn_flag_wm = QPushButton("Flag Watermark (3 / W)")
        self.btn_flag_wm.setStyleSheet("background-color: #f59e0b; color: #111827; padding: 10px; font-weight: bold; border-radius: 6px;")
        self.btn_flag_wm.clicked.connect(self.manual_flag_watermark)

        self.btn_reject = QPushButton("Reject Tile (4 / X)")
        self.btn_reject.setStyleSheet("background-color: #991b1b; color: white; padding: 10px; font-weight: bold; border-radius: 6px;")
        self.btn_reject.clicked.connect(self.mark_rejected)

        self.btn_skip = QPushButton("Skip (S)")
        self.btn_skip.setStyleSheet("background-color: #4b5563; color: white; padding: 10px; font-weight: bold; border-radius: 6px;")
        self.btn_skip.clicked.connect(self.skip_candidate)

        btn_layout.addWidget(self.btn_not_real)
        btn_layout.addWidget(self.btn_real)
        btn_layout.addWidget(self.btn_flag_wm)
        btn_layout.addWidget(self.btn_reject)
        btn_layout.addWidget(self.btn_skip)

        main_layout.addLayout(btn_layout)

    def load_candidates(self, candidate_list: Optional[List[Dict[str, Any]]] = None):
        """Populate review queue with candidate detection records."""
        if candidate_list is not None:
            self._all_candidates = list(candidate_list)
        else:
            # Discover candidate crops on disk
            discovered = []
            val_root = Path("reports") / "validation"
            if val_root.exists():
                for sub in ["text_edge_review", "wm_flags", "wm_check_only", "glyph_only"]:
                    sub_dir = val_root / sub
                    if sub_dir.exists():
                        for f in sub_dir.glob("*.png"):
                            parts = f.stem.split("_")
                            aid = 1
                            for p in parts:
                                if p.isdigit():
                                    aid = int(p)
                                    break
                            discovered.append({
                                "asset_id": aid,
                                "candidate_type": sub,
                                "filename": f.name,
                                "crop_path": str(f),
                                "box_x": 0, "box_y": 0, "box_w": 0, "box_h": 0,
                                "score": "0.75",
                            })
            self._all_candidates = discovered

        self._apply_detector_filter()

    def _apply_detector_filter(self):
        det = self.detector_filter_combo.currentText() if hasattr(self, "detector_filter_combo") else "All Detectors"
        if det == "All Detectors":
            self.candidates = list(self._all_candidates)
        else:
            det_low = det.lower()
            self.candidates = [c for c in self._all_candidates if det_low in str(c.get("candidate_type", "")).lower()]
        self.current_idx = 0
        self.history.clear()
        self._show_current_candidate()

    def _get_human_labeled_count(self) -> int:
        try:
            with db.get_connection() as conn:
                return int(
                    conn.execute(
                        "SELECT COUNT(*) FROM ground_truth WHERE labeled_by = 'human' AND user_label NOT IN ('pending', 'unlabeled')"
                    ).fetchone()[0]
                )
        except Exception:
            return 0

    def export_labels_csv(self, out_path: Optional[Path] = None) -> Path:
        """Export human ground_truth labels (labeled_by='human') to CSV."""
        dest = Path(out_path) if out_path else (Path("reports") / "validation" / "human_labels_export.csv")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT g.id, g.asset_id, a.filename, g.candidate_type, g.user_label,
                       g.box_x, g.box_y, g.box_w, g.box_h, g.crop_path, g.source, g.labeled_at, g.notes
                FROM ground_truth g
                LEFT JOIN assets a ON a.id = g.asset_id
                WHERE g.labeled_by = 'human' AND g.user_label NOT IN ('pending', 'unlabeled')
                ORDER BY g.id ASC
                """
            ).fetchall()
        with open(dest, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "id", "asset_id", "filename", "candidate_type", "user_label",
                "box_x", "box_y", "box_w", "box_h", "crop_path", "source", "labeled_at", "notes",
            ])
            for r in rows:
                writer.writerow([
                    r["id"], r["asset_id"], r["filename"] or "", r["candidate_type"] or "",
                    r["user_label"] or "", r["box_x"], r["box_y"], r["box_w"], r["box_h"],
                    r["crop_path"] or "", r["source"] or "", r["labeled_at"] or "", r["notes"] or "",
                ])
        return dest

    def _on_export_csv_clicked(self):
        path_str, _ = QFileDialog.getSaveFileName(
            self, "Export Human Labels CSV", str(Path("reports") / "validation" / "human_labels_export.csv"), "CSV Files (*.csv)"
        )
        if not path_str:
            return
        dest = self.export_labels_csv(Path(path_str))
        self.status_lbl.setText(f"Exported human labels to {dest}")
        self.status_lbl.setStyleSheet("color: #38bdf8;")

    def load_non_ready_children(self, group_filter: Optional[str] = None):
        """Populate tile review queue with non-GAME_READY child cutouts (optionally filtered by review_group)."""
        import json
        tiles = []
        with db.get_connection() as conn:
            rows = conn.execute("""
                SELECT id, parent_asset_id, filename, current_path, original_path,
                       width, height, filter_verdict, pipeline_confidence, metadata_json
                FROM assets
                WHERE parent_asset_id IS NOT NULL
                  AND COALESCE(filter_verdict, 'NEEDS_REVIEW') != 'GAME_READY'
                ORDER BY parent_asset_id ASC, id ASC
            """).fetchall()
            for r in rows:
                meta = {}
                if r["metadata_json"]:
                    try:
                        meta = json.loads(r["metadata_json"])
                    except Exception:
                        meta = {}
                rgroup = str(meta.get("review_group") or "")
                if group_filter and rgroup != group_filter:
                    continue
                label_tag = rgroup or (r["filter_verdict"] or "NEEDS_REVIEW")
                tiles.append({
                    "asset_id": r["id"],
                    "parent_asset_id": r["parent_asset_id"],
                    "candidate_type": f"child_{label_tag}",
                    "review_group": rgroup,
                    "filename": r["filename"],
                    "crop_path": meta.get("artifact_crop") or r["current_path"] or r["original_path"],
                    "box_x": 0, "box_y": 0, "box_w": r["width"], "box_h": r["height"],
                    "score": f"{r['pipeline_confidence'] or 0:.1f}% ({label_tag})",
                })
        self.history.clear()
        self.load_candidates(tiles)

    def load_small_items(self):
        """Load the 'small_items' advisory child cutout review group."""
        import json
        tiles = []
        with db.get_connection() as conn:
            rows = conn.execute("""
                SELECT id, parent_asset_id, filename, current_path, original_path,
                       width, height, filter_verdict, pipeline_confidence, metadata_json
                FROM assets
                WHERE parent_asset_id IS NOT NULL
                ORDER BY parent_asset_id ASC, id ASC
            """).fetchall()
            for r in rows:
                meta = {}
                if r["metadata_json"]:
                    try:
                        meta = json.loads(r["metadata_json"])
                    except Exception:
                        meta = {}
                if meta.get("small_item") or meta.get("review_group") == "small_items" or "small_items" in (meta.get("advisory_flags") or []):
                    tiles.append({
                        "asset_id": r["id"],
                        "parent_asset_id": r["parent_asset_id"],
                        "candidate_type": "child_small_items",
                        "review_group": "small_items",
                        "advisory": True,
                        "filename": r["filename"],
                        "crop_path": r["current_path"] or r["original_path"],
                        "box_x": 0, "box_y": 0, "box_w": r["width"], "box_h": r["height"],
                        "score": f"advisory: small_item ({r['pipeline_confidence'] or 0:.1f}%)",
                    })
        self.status_lbl.setText(f"Loaded {len(tiles)} advisory small-item quick-scan tile(s).")
        self.status_lbl.setStyleSheet("color: #34d399;")
        self.history.clear()
        self.load_candidates(tiles)

    def load_leftover_artifacts(self):
        """Load blocking leftover-artifact child cutout tiles."""
        self.load_non_ready_children(group_filter="leftover_artifact")

    def load_stratified_children(self):
        """Load the stratified 5-band child calibration tiles (manifest JSON if present, else live DB sample)."""
        import json
        manifest_p = Path("reports") / "validation" / "pass15_audits" / "stratified_child_tiles.json"
        tiles = []
        if manifest_p.exists():
            try:
                tiles = json.loads(manifest_p.read_text(encoding="utf-8"))
            except Exception:
                tiles = []
        if not tiles:
            with db.get_connection() as conn:
                rows = conn.execute("""
                    SELECT id, parent_asset_id, filename, current_path, original_path,
                           width, height, pipeline_confidence
                    FROM assets
                    WHERE parent_asset_id IS NOT NULL
                    ORDER BY id ASC
                """).fetchall()
            for r in rows[:60]:
                tiles.append({
                    "asset_id": r["id"],
                    "parent_asset_id": r["parent_asset_id"],
                    "candidate_type": "child_cutout_tile",
                    "filename": r["filename"],
                    "crop_path": r["current_path"] or r["original_path"],
                    "box_x": 0, "box_y": 0, "box_w": r["width"], "box_h": r["height"],
                    "score": f"conf={r['pipeline_confidence'] or 0:.2f}%",
                })
        self.status_lbl.setText(f"Loaded {len(tiles)} stratified child calibration tile(s).")
        self.status_lbl.setStyleSheet("color: #818cf8;")
        self.history.clear()
        self.load_candidates(tiles)

    def load_advisory_quickscan(self):
        """Load advisory child tiles (small_items + advisory: low confidence >=70%) and quick-scan sheet summaries."""
        import json
        tiles = []
        audit_dir = Path("reports") / "validation" / "pass15_audits"
        for sheet_name, label in [
            ("small_items_dev55_108_quickscan.png", "Quick-Scan Sheet: Small Items"),
            ("advisory_low_conf_quickscan.png", "Quick-Scan Sheet: Advisory Low Confidence (>=70%)"),
        ]:
            sp = audit_dir / sheet_name
            if sp.exists():
                tiles.append({
                    "asset_id": 0,
                    "candidate_type": "quick_scan_sheet",
                    "filename": sheet_name,
                    "crop_path": str(sp),
                    "box_x": 0, "box_y": 0, "box_w": 0, "box_h": 0,
                    "score": label,
                })
        with db.get_connection() as conn:
            rows = conn.execute("""
                SELECT id, parent_asset_id, filename, current_path, original_path,
                       width, height, filter_verdict, pipeline_confidence, metadata_json
                FROM assets
                WHERE parent_asset_id IS NOT NULL
                  AND COALESCE(filter_verdict, 'GAME_READY') = 'GAME_READY'
                ORDER BY parent_asset_id ASC, id ASC
            """).fetchall()
            for r in rows:
                meta = {}
                if r["metadata_json"]:
                    try:
                        meta = json.loads(r["metadata_json"])
                    except Exception:
                        meta = {}
                adv = meta.get("advisory_flags") or []
                if adv:
                    tiles.append({
                        "asset_id": r["id"],
                        "parent_asset_id": r["parent_asset_id"],
                        "candidate_type": f"advisory_{'_'.join(adv)}",
                        "advisory": True,
                        "filename": r["filename"],
                        "crop_path": r["current_path"] or r["original_path"],
                        "box_x": 0, "box_y": 0, "box_w": r["width"], "box_h": r["height"],
                        "score": f"advisory: {', '.join(adv)} ({r['pipeline_confidence'] or 0:.1f}%)",
                    })
        self.status_lbl.setText(f"Loaded {len(tiles)} advisory quick-scan item(s)/sheet(s).")
        self.status_lbl.setStyleSheet("color: #34d399;")
        self.history.clear()
        self.load_candidates(tiles)

    def load_unverified_sparkles(self):
        """Populate tile review queue with unverified sparkle sweep candidates (human-labeled only on clicks)."""
        rows = db.get_unverified_sparkle_queue()
        tiles = []
        for r in rows:
            tiles.append({
                "asset_id": r["asset_id"],
                "candidate_type": r.get("candidate_type", "Gemini Sparkle Mark"),
                "filename": r.get("filename", f"asset_{r['asset_id']}.png"),
                "crop_path": r.get("crop_path", ""),
                "box_x": r.get("box_x", 0),
                "box_y": r.get("box_y", 0),
                "box_w": r.get("box_w", 0),
                "box_h": r.get("box_h", 0),
                "score": r.get("notes", "unverified"),
            })
        p_stats = db.get_sparkle_precision_stats()
        prec_txt = f"Precision: {p_stats['precision']*100:.1f}%" if p_stats.get("precision") is not None else "Precision: not measured"
        self.status_lbl.setText(f"Loaded {len(tiles)} unverified sparkle tile(s) ({prec_txt}).")
        self.status_lbl.setStyleSheet("color: #c4b5fd;")
        self.history.clear()
        self.load_candidates(tiles)

    def _lookup_stem_asset_map(self) -> Dict[str, int]:
        with db.get_connection() as conn:
            rows = conn.execute("SELECT id, filename FROM assets WHERE parent_asset_id IS NULL").fetchall()
        return {Path(r["filename"]).stem: int(r["id"]) for r in rows}

    def load_text_inpaints(self):
        """Populate tile review queue with before/after crops of active executed text inpaints from latest checkpoints."""
        import json as _json
        tiles = []
        seen_paths = set()
        val_dir = Path("reports") / "validation"
        with db.get_connection() as conn:
            rows = conn.execute("""
                SELECT c.asset_id, a.filename, c.step_results_json
                FROM pipeline_checkpoints c
                JOIN assets a ON a.id = c.asset_id
                ORDER BY c.asset_id ASC
            """).fetchall()
        for r in rows:
            try:
                sr = _json.loads(r["step_results_json"] or "{}")
            except Exception:
                continue
            tc = sr.get("text_cleanup", {})
            if not tc.get("output_path"):
                continue
            regs = tc.get("metadata", {}).get("regions", [])
            stem = Path(r["filename"]).stem
            for idx, reg in enumerate(regs, start=1):
                cpath = val_dir / f"{stem}_text_region_{idx}.png"
                if cpath.exists() and str(cpath) not in seen_paths:
                    seen_paths.add(str(cpath))
                    tiles.append({
                        "asset_id": int(r["asset_id"]),
                        "candidate_type": "text_inpaint_review",
                        "filename": r["filename"],
                        "crop_path": str(cpath),
                        "box_x": int(reg.get("box_x", 0)),
                        "box_y": int(reg.get("box_y", 0)),
                        "box_w": int(reg.get("box_w", 0)),
                        "box_h": int(reg.get("box_h", 0)),
                        "score": f"OCR: {reg.get('raw_ocr_text') or reg.get('recognized_text','')} ({reg.get('confidence',0):.2f})",
                    })
        self.status_lbl.setText(f"Loaded {len(tiles)} executed text inpaint before/after tile(s).")
        self.status_lbl.setStyleSheet("color: #5eead4;")
        self.history.clear()
        self.load_candidates(tiles)

    def load_scene_text_flags(self):
        """Populate tile review queue with active scene/environment text flag crops from latest checkpoints."""
        import json as _json
        tiles = []
        seen_paths = set()
        with db.get_connection() as conn:
            rows = conn.execute("""
                SELECT c.asset_id, a.filename, c.step_results_json
                FROM pipeline_checkpoints c
                JOIN assets a ON a.id = c.asset_id
                ORDER BY c.asset_id ASC
            """).fetchall()
        for r in rows:
            try:
                sr = _json.loads(r["step_results_json"] or "{}")
            except Exception:
                continue
            tc = sr.get("text_cleanup", {})
            tmeta = tc.get("metadata", {})
            if not tmeta.get("is_protected"):
                continue
            for cpath_str in tmeta.get("crops", []):
                cp = Path(cpath_str)
                if cp.exists() and str(cp) not in seen_paths:
                    seen_paths.add(str(cp))
                    tiles.append({
                        "asset_id": int(r["asset_id"]),
                        "candidate_type": "scene_text_review",
                        "filename": r["filename"],
                        "crop_path": str(cp),
                        "score": f"scene_text ({tmeta.get('scene_text_policy', 'needs_review')})",
                    })
        self.status_lbl.setText(f"Loaded {len(tiles)} active scene text flag tile(s).")
        self.status_lbl.setStyleSheet("color: #fcd34d;")
        self.history.clear()
        self.load_candidates(tiles)

    def _show_current_candidate(self):
        # Clear existing tile
        while self.tile_layout.count():
            item = self.tile_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        total = len(self.candidates)
        remaining = max(0, total - self.current_idx)
        labeled_in_session = min(total, self.current_idx)
        human_total = self._get_human_labeled_count()
        self.counter_lbl.setText(
            f"Session Labeled: {labeled_in_session} / {total} | DB Human Labels: {human_total} | Remaining: {remaining}"
        )
        if total == 0 or self.current_idx >= total:
            self.prog_bar.setValue(100)
            done_lbl = QLabel("All tiles cleared! No pending items in review queue.")
            done_lbl.setAlignment(Qt.AlignCenter)
            done_lbl.setStyleSheet("color: #10b981; font-size: 14px;")
            self.tile_layout.addWidget(done_lbl)
            self.btn_real.setEnabled(False)
            self.btn_flag_wm.setEnabled(False)
            self.btn_reject.setEnabled(False)
            self.btn_not_real.setEnabled(False)
            self.btn_skip.setEnabled(False)
            return

        pct = int((self.current_idx / float(total)) * 100)
        self.prog_bar.setValue(pct)

        cand = self.candidates[self.current_idx]
        tile = CandidateTileWidget(cand, self)
        self.tile_layout.addWidget(tile)

        self.btn_real.setEnabled(True)
        self.btn_flag_wm.setEnabled(True)
        self.btn_reject.setEnabled(True)
        self.btn_not_real.setEnabled(True)
        self.btn_skip.setEnabled(True)

    def keyPressEvent(self, event: QKeyEvent):
        key = event.key()
        if key in (Qt.Key_Space, Qt.Key_1, Qt.Key_N):
            self.mark_not_real()
        elif key in (Qt.Key_2, Qt.Key_Y):
            self.mark_real()
        elif key in (Qt.Key_3, Qt.Key_W):
            self.manual_flag_watermark()
        elif key in (Qt.Key_4, Qt.Key_X):
            self.mark_rejected()
        elif key == Qt.Key_S:
            self.skip_candidate()
        elif key in (Qt.Key_Z, Qt.Key_Backspace):
            self.step_back()
        else:
            super().keyPressEvent(event)

    def step_back(self):
        if self.history:
            self.current_idx = self.history.pop()
            self.status_lbl.setText("Stepped back to previous tile.")
            self.status_lbl.setStyleSheet("color: #93c5fd;")
            self._show_current_candidate()

    def _advance(self):
        self.history.append(self.current_idx)
        self.current_idx += 1
        self._show_current_candidate()

    def mark_rejected(self):
        if self.current_idx >= len(self.candidates):
            return
        cand = self.candidates[self.current_idx]
        aid = cand.get("asset_id", 0)
        if cand.get("candidate_type") == "child_cutout_tile":
            with db.get_connection() as conn:
                conn.execute("UPDATE assets SET filter_verdict = 'REJECTED', pipeline_status = 'REJECTED' WHERE id = ?", (aid,))
        db.record_candidate_review(
            asset_id=aid,
            candidate_type=cand.get("candidate_type", "tile"),
            crop_path=cand.get("crop_path", ""),
            user_label="rejected",
            box=(cand.get("box_x", 0), cand.get("box_y", 0), cand.get("box_w", 0), cand.get("box_h", 0)),
            labeled_by="human",
            source="one_key_tile_review",
        )
        self.status_lbl.setText(f"Tile #{aid} REJECTED.")
        self.status_lbl.setStyleSheet("color: #ef4444;")
        self.candidate_reviewed.emit(cand, "rejected")
        self._advance()

    def manual_flag_watermark(self):
        if self.current_idx >= len(self.candidates):
            return
        cand = self.candidates[self.current_idx]
        aid = cand.get("asset_id", 0)
        try:
            db.update_asset_watermark_status(aid, "has_candidates", "pending", 1)
        except Exception:
            pass
        db.record_candidate_review(
            asset_id=aid,
            candidate_type="manual_watermark",
            crop_path=cand.get("crop_path", ""),
            user_label="flagged_watermark",
            box=(cand.get("box_x", 0), cand.get("box_y", 0), cand.get("box_w", 0), cand.get("box_h", 0)),
            labeled_by="human",
            source="one_key_tile_review",
        )
        self.status_lbl.setText(f"Asset #{aid} manually FLAGGED with watermark mark.")
        self.status_lbl.setStyleSheet("color: #f59e0b;")
        self.candidate_reviewed.emit(cand, "flag_watermark")
        self._advance()

    def mark_real(self):
        if self.current_idx >= len(self.candidates):
            return
        cand = self.candidates[self.current_idx]
        db.record_candidate_review(
            asset_id=cand.get("asset_id", 0),
            candidate_type=cand.get("candidate_type", "candidate"),
            crop_path=cand.get("crop_path", ""),
            user_label="real",
            box=(cand.get("box_x", 0), cand.get("box_y", 0), cand.get("box_w", 0), cand.get("box_h", 0)),
            labeled_by="human",
            source="one_key_tile_review",
        )
        self.status_lbl.setText("Marked as REAL mark. Preserved flag for review.")
        self.status_lbl.setStyleSheet("color: #ef4444;")
        self.candidate_reviewed.emit(cand, "real")
        self._advance()

    def mark_not_real(self):
        if self.current_idx >= len(self.candidates):
            return
        cand = self.candidates[self.current_idx]
        aid = cand.get("asset_id", 0)
        if cand.get("candidate_type") == "child_cutout_tile":
            with db.get_connection() as conn:
                conn.execute("UPDATE assets SET filter_verdict = 'GAME_READY', pipeline_status = 'GAME_READY' WHERE id = ?", (aid,))
        res = db.record_candidate_review(
            asset_id=aid,
            candidate_type=cand.get("candidate_type", "candidate"),
            crop_path=cand.get("crop_path", ""),
            user_label="not_real",
            box=(cand.get("box_x", 0), cand.get("box_y", 0), cand.get("box_w", 0), cand.get("box_h", 0)),
            labeled_by="human",
            source="one_key_tile_review",
        )
        if cand.get("candidate_type") == "child_cutout_tile":
            self.status_lbl.setText(f"Child tile #{aid} approved -> GAME_READY!")
            self.status_lbl.setStyleSheet("color: #10b981;")
        elif res and res.get("promoted_to_game_ready"):
            self.status_lbl.setText(f"Flag removed. 0 remaining flags -> Asset #{aid} promoted to GAME_READY!")
            self.status_lbl.setStyleSheet("color: #10b981;")
        else:
            self.status_lbl.setText("Flag removed (marked false positive).")
            self.status_lbl.setStyleSheet("color: #3b82f6;")

        self.candidate_reviewed.emit(cand, "not_real")
        self._advance()

    def skip_candidate(self):
        if self.current_idx >= len(self.candidates):
            return
        cand = self.candidates[self.current_idx]
        db.record_candidate_review(
            asset_id=cand.get("asset_id", 0),
            candidate_type=cand.get("candidate_type", "candidate"),
            crop_path=cand.get("crop_path", ""),
            user_label="skip",
            box=(cand.get("box_x", 0), cand.get("box_y", 0), cand.get("box_w", 0), cand.get("box_h", 0)),
            labeled_by="human",
            source="one_key_tile_review",
        )
        self.status_lbl.setText("Skipped candidate.")
        self.status_lbl.setStyleSheet("color: #9ca3af;")
        self.candidate_reviewed.emit(cand, "skip")
        self._advance()
