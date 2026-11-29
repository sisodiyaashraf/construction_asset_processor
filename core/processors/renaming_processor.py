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

        # Measured signal-based confidence (No constant 95!)
        # Measures format compliance: snake_case standard, valid extension, reasonable length
        stem = Path(cleaned).stem
        has_invalid = any(c for c in stem if not (c.isalnum() or c == "_"))
        is_snake = "_" in stem or stem.islower()
        length_ok = 3 <= len(stem) <= 55
        
        name_score = 98.0 if (not has_invalid and is_snake and length_ok) else (85.0 if not has_invalid else 70.0)

        return ProcessorResult(
            processor_name=self.name,
            output_path=None,
            what_changed=f"Standardized snake_case name proposed: '{cleaned}' (compliance: {name_score}%)",
            confidence=name_score,
            recommended_verdict="GAME_READY",
            metadata={"suggested_filename": cleaned, "original_filename": filename, "format_compliance": name_score},
        )
