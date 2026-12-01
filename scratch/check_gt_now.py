import sys
sys.path.insert(0, ".")
from core.database import db
print("GT_HYGIENE:", db.get_ground_truth_hygiene_summary())
