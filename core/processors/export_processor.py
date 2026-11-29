"""
Export Processor (Step 1 Processor Architecture)
Copies GAME READY assets into output/game_ready/<category>/ and generates traceable manifests.
"""

import hashlib
import shutil
from pathlib import Path
from typing import Any, Dict, Optional

from app.config import OUTPUT_DIR
from core.processors.base import BaseProcessor, ProcessorResult, resolve_non_destructive_path


def compute_md5(file_path: Path) -> str:
    """Compute MD5 checksum for manifest."""
    hasher = hashlib.md5()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


class ExportProcessor(BaseProcessor):
    """Deploys approved game assets to clean directory structure with manifest."""

    name = "export"
    display_name = "Game Ready Export"
    description = "Exports verified clean copies into output/game_ready/<category>/ with manifest.csv."
    default_settings = {
        "output_base_dir": "output/game_ready",
        "generate_manifest": True,
    }

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Applies to assets with approved or clean status."""
        v = str(asset.get("filter_user_override") or asset.get("filter_verdict") or "").upper()
        return v in ("GAME_READY", "KEEP", "APPROVED")

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        file_path = Path(asset.get("processed_path") or asset.get("current_path") or asset.get("original_path") or "")
        filename = asset.get("approved_filename") or asset.get("suggested_filename") or asset.get("filename", "")

        if not file_path.exists():
            return ProcessorResult(
                processor_name=self.name,
                what_changed="Source file missing from disk",
                confidence=0.0,
                recommended_verdict="REJECTED",
                success=False,
            )

        cat = (asset.get("main_category") or "other").lower().replace(" ", "_")
        dest_dir = Path(cfg["output_base_dir"]) / cat
        dest_dir.mkdir(parents=True, exist_ok=True)

        target_path = resolve_non_destructive_path(dest_dir, filename)
        shutil.copy2(str(file_path), str(target_path))

        md5_hash = compute_md5(target_path)

        return ProcessorResult(
            processor_name=self.name,
            output_path=str(target_path),
            what_changed=f"Exported clean game asset to {cat}/{target_path.name}",
            confidence=100.0,
            recommended_verdict="GAME_READY",
            metadata={"exported_path": str(target_path), "category": cat, "md5": md5_hash},
        )
