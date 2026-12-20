import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import sys
sys.path.insert(0, ".")
from PySide6.QtWidgets import QApplication
from core.database import db
from ui.views.candidate_review_queue import CandidateReviewQueueWidget

app = QApplication.instance() or QApplication(sys.argv)
w = CandidateReviewQueueWidget()
w.load_unverified_sparkles()
n_sp = len(w.candidates)
w.load_text_inpaints()
n_tx = len(w.candidates)
w.load_scene_text_flags()
n_sc = len(w.candidates)
print(f"UI_3_QUEUES_FINAL: unverified_sparkles={n_sp} | active_text_inpaints={n_tx} | active_scene_text_flags={n_sc}")
w.close()
