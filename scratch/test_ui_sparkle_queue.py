import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import sys
from pathlib import Path
sys.path.insert(0, ".")

from PySide6.QtWidgets import QApplication
from core.database import db
from ui.views.candidate_review_queue import CandidateReviewQueueWidget

app = QApplication.instance() or QApplication(sys.argv)
w = CandidateReviewQueueWidget()
w.load_unverified_sparkles()
print("SPARKLE_QUEUE_LOADED:", len(w.candidates), "COUNTER:", w.counter_lbl.text(), "STATUS:", w.status_lbl.text())
print("PRECISION_BEFORE_HUMAN_CLICKS:", db.get_sparkle_precision_stats())
print("HYGIENE_SUMMARY:", db.get_ground_truth_hygiene_summary())
w.close()
