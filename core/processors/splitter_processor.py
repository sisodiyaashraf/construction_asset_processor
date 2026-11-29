"""
Collection Splitter Processor (Step 1 Processor Architecture)
Splits multi-object images into individual components with transparent padding.
Never splits background scenes or sprite sheets.
"""

from pathlib import Path
from typing import Any, Dict, Optional

from app.config import OUTPUT_DIR
from core.collection_splitter_engine import CollectionSplitterEngine
from core.processors.base import BaseProcessor, ProcessorResult


class SplitterProcessor(BaseProcessor):
    """Splits collection images into separate cutout component copies."""

    name = "splitter"
    display_name = "Collection Splitter"
    description = "Extracts multiple distinct objects into individual isolated cutouts. Skips scenes & sprite sheets."
    default_settings = {
        "padding": 10,
        "min_component_area_ratio": 0.015,
        "max_components": 24,
    }

    def __init__(self):
        self.engine = CollectionSplitterEngine()

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Never split background scenes or dedicated sprite sheets."""
        comp = str(asset.get("composition_type", "")).lower()
        if comp in ("background_scene", "scene", "sprite_sheet"):
            return False
        fn = str(asset.get("filename", "")).lower()
        if any(k in fn for k in ["background", "scene", "sheet"]):
            return False
        return True

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        file_path = Path(asset.get("current_path") or asset.get("original_path") or "")
        filename = asset.get("filename", "")

        if not file_path.exists():
            return ProcessorResult(
                processor_name=self.name,
                what_changed="File not found on disk",
                confidence=0.0,
                recommended_verdict="REJECTED",
                success=False,
            )

        res = self.engine.analyze_composition(file_path)
        if isinstance(res, tuple):
            comp_type, candidates, explanation = res[0], res[1], res[2]
        else:
            comp_type = res.get("composition_type", "single_object")
            candidates = res.get("candidates", [])
            explanation = res.get("explanation", "")

        is_multi = "multiple" in str(comp_type).lower() or len(candidates) >= 2
        if not is_multi or len(candidates) < 2:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Single isolated asset or scene ({comp_type}); no split required",
                confidence=100.0,
                recommended_verdict="GAME_READY",
                metadata={"composition": comp_type},
            )

        # Extract cutouts into output/pipeline/split/<stem>/
        stem = Path(filename).stem
        out_dir = Path(OUTPUT_DIR) / "pipeline" / "split" / stem
        out_dir.mkdir(parents=True, exist_ok=True)

        extracted_files = self.engine.extract_regions(
            image_path=file_path,
            regions=candidates,
            output_dir=out_dir,
            padding=cfg["padding"],
        )

        first_output = str(extracted_files[0]) if extracted_files else None

        return ProcessorResult(
            processor_name=self.name,
            output_path=first_output,
            what_changed=f"Split collection into {len(extracted_files)} component cutouts in {out_dir.name}/",
            confidence=88.0,
            warnings=[f"Split into {len(extracted_files)} items; user review recommended"],
            recommended_verdict="NEEDS_REVIEW",
            metadata={"extracted_count": len(extracted_files), "extracted_paths": [str(p) for p in extracted_files]},
        )
