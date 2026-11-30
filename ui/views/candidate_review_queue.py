"""
Candidate Review Queue Widget (Step 4 UI Component)
Displays small candidate crop tiles with context.
Accepts user feedback: Real (Y), Not real (N), Skip (S).
Stores choices in ground_truth table.
Marking "Not real" removes the flag; if no other flags remain, moves asset to GAME_READY.
"""

from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QImage, QKeyEvent, QPixmap
from PySide6.QtWidgets import (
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
    Sub-pane for Candidate Review Queue.
    Supports keyboard controls: Y (Real), N (Not Real), S (Skip).
    """

    candidate_reviewed = Signal(dict, str)  # candidate, user_choice

    def __init__(self, parent=None):
        super().__init__(parent)
        self.candidates: List[Dict[str, Any]] = []
        self.current_idx = 0
        self.setFocusPolicy(Qt.StrongFocus)
        self._init_ui()
        self.load_candidates()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(12)

        # Header Title
        title = QLabel("Candidate Review Queue")
        title_font = QFont()
        title_font.setPointSize(14)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setStyleSheet("color: #ffffff;")
        main_layout.addWidget(title)

        # Instructions
        instr = QLabel("Inspect candidate detections. Press [Y] for Real, [N] for Not Real, [S] for Skip.")
        instr.setStyleSheet("color: #bbbbbb; font-size: 12px;")
        main_layout.addWidget(instr)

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

        self.btn_real = QPushButton("Real Mark (Y)")
        self.btn_real.setStyleSheet("background-color: #dc2626; color: white; padding: 10px; font-weight: bold; border-radius: 6px;")
        self.btn_real.clicked.connect(self.mark_real)

        self.btn_flag_wm = QPushButton("🛡️ Flag Watermark (W)")
        self.btn_flag_wm.setStyleSheet("background-color: #f59e0b; color: #111827; padding: 10px; font-weight: bold; border-radius: 6px;")
        self.btn_flag_wm.clicked.connect(self.manual_flag_watermark)

        self.btn_not_real = QPushButton("Not Real / FP (N)")
        self.btn_not_real.setStyleSheet("background-color: #16a34a; color: white; padding: 10px; font-weight: bold; border-radius: 6px;")
        self.btn_not_real.clicked.connect(self.mark_not_real)

        self.btn_skip = QPushButton("Skip (S)")
        self.btn_skip.setStyleSheet("background-color: #4b5563; color: white; padding: 10px; font-weight: bold; border-radius: 6px;")
        self.btn_skip.clicked.connect(self.skip_candidate)

        btn_layout.addWidget(self.btn_real)
        btn_layout.addWidget(self.btn_flag_wm)
        btn_layout.addWidget(self.btn_not_real)
        btn_layout.addWidget(self.btn_skip)

        main_layout.addLayout(btn_layout)

    def load_candidates(self, candidate_list: Optional[List[Dict[str, Any]]] = None):
        """Populate review queue with candidate detection records."""
        if candidate_list is not None:
            self.candidates = candidate_list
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
            self.candidates = discovered

        self.current_idx = 0
        self._show_current_candidate()

    def _show_current_candidate(self):
        # Clear existing tile
        while self.tile_layout.count():
            item = self.tile_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        total = len(self.candidates)
        if total == 0 or self.current_idx >= total:
            self.prog_bar.setValue(100)
            done_lbl = QLabel("No pending candidates in review queue.")
            done_lbl.setAlignment(Qt.AlignCenter)
            done_lbl.setStyleSheet("color: #10b981; font-size: 14px;")
            self.tile_layout.addWidget(done_lbl)
            self.btn_real.setEnabled(False)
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
        self.btn_not_real.setEnabled(True)
        self.btn_skip.setEnabled(True)

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key_Y:
            self.mark_real()
        elif event.key() == Qt.Key_W:
            self.manual_flag_watermark()
        elif event.key() == Qt.Key_N:
            self.mark_not_real()
        elif event.key() == Qt.Key_S:
            self.skip_candidate()
        else:
            super().keyPressEvent(event)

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
        )
        self.status_lbl.setText(f"Asset #{aid} manually FLAGGED with watermark mark.")
        self.status_lbl.setStyleSheet("color: #f59e0b;")
        self.candidate_reviewed.emit(cand, "flag_watermark")
        self.current_idx += 1
        self._show_current_candidate()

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
        )
        self.status_lbl.setText("Marked as REAL mark. Preserved flag for review.")
        self.status_lbl.setStyleSheet("color: #ef4444;")
        self.candidate_reviewed.emit(cand, "real")
        self.current_idx += 1
        self._show_current_candidate()

    def mark_not_real(self):
        if self.current_idx >= len(self.candidates):
            return
        cand = self.candidates[self.current_idx]
        res = db.record_candidate_review(
            asset_id=cand.get("asset_id", 0),
            candidate_type=cand.get("candidate_type", "candidate"),
            crop_path=cand.get("crop_path", ""),
            user_label="not_real",
            box=(cand.get("box_x", 0), cand.get("box_y", 0), cand.get("box_w", 0), cand.get("box_h", 0)),
        )
        if res.get("promoted_to_game_ready"):
            self.status_lbl.setText(f"Flag removed. 0 remaining flags -> Asset #{cand.get('asset_id')} promoted to GAME_READY!")
            self.status_lbl.setStyleSheet("color: #10b981;")
        else:
            self.status_lbl.setText("Flag removed (marked false positive).")
            self.status_lbl.setStyleSheet("color: #3b82f6;")

        self.candidate_reviewed.emit(cand, "not_real")
        self.current_idx += 1
        self._show_current_candidate()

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
        )
        self.status_lbl.setText("Skipped candidate.")
        self.status_lbl.setStyleSheet("color: #9ca3af;")
        self.candidate_reviewed.emit(cand, "skip")
        self.current_idx += 1
        self._show_current_candidate()
