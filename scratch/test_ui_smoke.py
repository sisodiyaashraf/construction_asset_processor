import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication
import ui.views.candidate_review_queue as crq_mod
from ui.views.candidate_review_queue import CandidateReviewQueueWidget

calls = []
def mock_record(**kwargs):
    calls.append(kwargs)
    return {"promoted_to_game_ready": True}

crq_mod.db.record_candidate_review = mock_record

app = QApplication.instance() or QApplication(sys.argv)
w = CandidateReviewQueueWidget()
sample_tiles = [
    {"asset_id": 99901, "filename": "child_01.png", "candidate_type": "candidate", "label_hint": "NEEDS_REVIEW", "crop_path": ""},
    {"asset_id": 99902, "filename": "child_02.png", "candidate_type": "candidate", "label_hint": "NEEDS_REVIEW", "crop_path": ""},
    {"asset_id": 99903, "filename": "child_03.png", "candidate_type": "candidate", "label_hint": "NEEDS_REVIEW", "crop_path": ""},
]
w.load_candidates(sample_tiles)
print("INITIAL:", w.counter_lbl.text())

for key in (Qt.Key_Space, Qt.Key_W, Qt.Key_Z, Qt.Key_X, Qt.Key_S):
    ev = QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier)
    w.keyPressEvent(ev)
    print(f"AFTER KEY {key}: {w.counter_lbl.text()} | {w.status_lbl.text()}")

print("RECORDED_CALLS:", [(c["asset_id"], c["user_label"], c["labeled_by"]) for c in calls])
w.close()
