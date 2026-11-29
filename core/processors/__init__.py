"""
Processor Registry Package (Step 1 Architecture)
Registers all shared processors for Mode A (Auto Pipeline) and Mode B (Separate Tools).
"""

from core.processors.base import BaseProcessor, ProcessorRegistry, ProcessorResult, processor_registry
from core.processors.dedupe_processor import DedupeProcessor
from core.processors.classification_processor import ClassificationProcessor
from core.processors.text_processor import TextProcessor
from core.processors.watermark_processor import WatermarkProcessor
from core.processors.splitter_processor import SplitterProcessor
from core.processors.background_processor import BackgroundProcessor
from core.processors.edge_cleanup_processor import EdgeCleanupProcessor
from core.processors.validation_processor import ValidationProcessor
from core.processors.renaming_processor import RenamingProcessor
from core.processors.export_processor import ExportProcessor

PIPELINE_STEP_ORDER = [
    "dedupe",
    "classification",
    "text_cleanup",
    "watermark_cleanup",
    "splitter",
    "background_removal",
    "edge_cleanup",
    "validate",
    "renaming",
]

# Instantiate and register all core processors
_processors = [
    DedupeProcessor(),
    ClassificationProcessor(),
    TextProcessor(),
    WatermarkProcessor(),
    SplitterProcessor(),
    BackgroundProcessor(),
    EdgeCleanupProcessor(),
    ValidationProcessor(),
    RenamingProcessor(),
    ExportProcessor(),
]

for p in _processors:
    processor_registry.register(p)

__all__ = [
    "BaseProcessor",
    "ProcessorResult",
    "ProcessorRegistry",
    "processor_registry",
    "DedupeProcessor",
    "ClassificationProcessor",
    "TextProcessor",
    "WatermarkProcessor",
    "SplitterProcessor",
    "BackgroundProcessor",
    "EdgeCleanupProcessor",
    "ValidationProcessor",
    "RenamingProcessor",
    "ExportProcessor",
]
