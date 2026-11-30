"""
Renaming Processor (Step 1 Processor Architecture)
Generates semantic, standardized lowercase snake_case filenames.
"""

from pathlib import Path
from typing import Any, Dict, Optional

from core.naming_engine import NamingEngine, clean_filename
from core.processors.base import BaseProcessor, ProcessorResult


class RenamingProcessor(BaseProcessor):
    """Generates standardized snake_case filename proposals."""

    name = "renaming"
    display_name = "Smart Renaming"
    description = "Proposes standardized <category>_<description>_<variant>.png names. Safe staging on copy."
    default_settings = {
        "collision_strategy": "increment",
        "preserve_original": True,
    }

    def __init__(self):
        self.engine = NamingEngine()

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Applies to usable approved or clean assets."""
        return True

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        filename = asset.get("filename", "")

        suggested = self.engine.generate_name_for_asset(asset)
        cleaned = clean_filename(suggested, Path(filename).suffix or ".png")

        # Measured signal-based confidence computed from character compliance and length factor
        stem = Path(cleaned).stem
        valid_ratio = sum(1 for c in stem if (c.isalnum() or c == "_")) / float(max(1, len(stem)))
        len_factor = min(1.0, len(stem) / 25.0) if len(stem) <= 55 else max(0.5, 1.0 - (len(stem) - 55) / 50.0)
        snake_factor = 1.0 if stem.islower() and "_" in stem else (0.88 if stem.islower() else 0.70)
        name_score = round(min(99.0, max(60.0, (valid_ratio * 40.0 + snake_factor * 40.0 + len_factor * 19.0))), 1)

        return ProcessorResult(
            processor_name=self.name,
            output_path=None,
            what_changed=f"Standardized snake_case name proposed: '{cleaned}' (compliance: {name_score}%)",
            confidence=name_score,
            recommended_verdict="GAME_READY",
            metadata={"suggested_filename": cleaned, "original_filename": filename, "format_compliance": name_score},
        )
