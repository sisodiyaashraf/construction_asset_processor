"""
Common Processor Base Architecture (Step 1)
Foundational interface shared by both:
- Mode A: Auto Pipeline ("Process Everything")
- Mode B: Separate Tools (Individual manual executions)

Defines:
- ProcessorResult: Standard result payload (output copy, what changed, confidence, warnings, verdict)
- BaseProcessor: Abstract base contract (name, applies_to, run)
- ProcessorRegistry: Central lookup and lifecycle registry
"""

import hashlib
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Type

from app.config import OUTPUT_DIR

logger = logging.getLogger("AssetProcessor.Processors")


@dataclass
class ProcessorResult:
    """Standardized output result returned by every processor."""
    processor_name: str
    output_path: Optional[str] = None           # Path to generated copy, or None if inspection only
    what_changed: str = "No changes applied"     # Human-readable summary of operation
    confidence: float = 100.0                   # Confidence score (0.0 to 100.0)
    warnings: List[str] = field(default_factory=list)
    recommended_verdict: str = "GAME_READY"     # GAME_READY, NEEDS_REVIEW, NEEDS_REGENERATE, REJECTED
    metadata: Dict[str, Any] = field(default_factory=dict)
    success: bool = True
    error_message: str = ""

    @property
    def changed(self) -> bool:
        return bool(self.output_path)

    def to_dict(self) -> Dict[str, Any]:
        """Convert result to serializable dictionary."""
        return {
            "processor_name": self.processor_name,
            "output_path": str(self.output_path) if self.output_path else None,
            "what_changed": self.what_changed,
            "confidence": round(self.confidence, 1),
            "warnings": self.warnings,
            "recommended_verdict": self.recommended_verdict,
            "metadata": self.metadata,
            "success": self.success,
            "error_message": self.error_message,
        }


def get_current_input(asset: Any) -> Path:
    """
    Single source of truth resolver for the active input file of an asset.
    Strictly prioritizes 'current_path' (active pipeline working copy),
    then 'original_path' (pristine original asset), and only falls back
    to 'processed_path' if neither is set.
    """
    if isinstance(asset, (str, Path)):
        return Path(asset)
    if isinstance(asset, dict):
        p = asset.get("current_path") or asset.get("original_path") or asset.get("processed_path") or ""
        return Path(p)
    return Path("")


def resolve_non_destructive_path(dest_dir: Path, base_filename: str, tag: str = "") -> Path:
    """
    Ensure destination file path is strictly non-destructive.
    Never overwrites existing files; automatically appends _01, _02 on collisions.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(base_filename).stem
    suffix = Path(base_filename).suffix or ".png"

    tag_part = f"_{tag}" if tag else ""
    target_path = dest_dir / f"{stem}{tag_part}{suffix}"

    counter = 1
    while target_path.exists():
        target_path = dest_dir / f"{stem}{tag_part}_{counter:02d}{suffix}"
        counter += 1

    return target_path


def compute_file_sha256(file_path: Path) -> str:
    """Compute exact SHA-256 hash for byte integrity verification."""
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


class BaseProcessor:
    """Abstract contract required for all pipeline and tool processors."""

    name: str = "base_processor"
    display_name: str = "Base Processor"
    description: str = ""
    default_settings: Dict[str, Any] = {}

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """
        Evaluate whether this processor should execute on the given asset.
        Used by the pipeline to skip irrelevant operations safely.
        """
        raise NotImplementedError

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        """
        Execute the processing step on a non-destructive copy.
        Returns a standardized ProcessorResult.
        """
        raise NotImplementedError


class ProcessorRegistry:
    """Registry coordinating available processors across pipeline and tools."""

    def __init__(self):
        self._processors: Dict[str, BaseProcessor] = {}

    def register(self, processor: BaseProcessor):
        """Register a processor instance."""
        self._processors[processor.name] = processor
        logger.debug("Registered processor: %s (%s)", processor.name, processor.display_name)

    def get(self, name: str) -> Optional[BaseProcessor]:
        """Retrieve a registered processor by name."""
        return self._processors.get(name)

    def list_all(self) -> List[BaseProcessor]:
        """Return list of all registered processors."""
        return list(self._processors.values())

    def list_names(self) -> List[str]:
        """Return list of registered processor names."""
        return list(self._processors.keys())

    def list_processors(self) -> List[str]:
        """Alias for list_names."""
        return self.list_names()


# Global singleton registry
processor_registry = ProcessorRegistry()
