import time
import sys
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir))

from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)

from ui.views.workflow_view import AssetWorkflowView
from ui.views.import_view import AssetImportView
from ui.views.gallery_view import GalleryView
from ui.views.classification_view import ClassificationView
from ui.views.renaming_view import RenamingView
from ui.views.background_removal_view import BackgroundRemovalView
from ui.views.text_detection_view import TextDetectionView
from ui.views.watermark_review_view import WatermarkReviewView
from ui.views.collection_splitter_view import CollectionSplitterView
from ui.views.sprite_sheet_editor_view import SpriteSheetEditorView
from ui.views.asset_optimization_view import AssetOptimizationView
from ui.views.game_integration_view import GameIntegrationView
from ui.views.stage13_sprite_prep_view import Stage13SpritePrepView

views = [
    ("0: workflow", AssetWorkflowView),
    ("1: import", AssetImportView),
    ("2: gallery", GalleryView),
    ("3: classification", ClassificationView),
    ("4: renaming", RenamingView),
    ("5: bg_removal", BackgroundRemovalView),
    ("6: text_detect", TextDetectionView),
    ("7: watermark", WatermarkReviewView),
    ("8: splitter", CollectionSplitterView),
    ("9: spritesheet", SpriteSheetEditorView),
    ("10: optimization", AssetOptimizationView),
    ("11: game_integration", GameIntegrationView),
    ("12: stage13", Stage13SpritePrepView),
]

print("Profiling View Instantiations:")
for name, cls in views:
    t0 = time.time()
    v = cls()
    t1 = time.time()
    print(f"  {name:25s}: {t1-t0:.3f}s")
