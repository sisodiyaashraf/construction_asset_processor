"""
Auto Pipeline Engine for Construction Asset Processor (Mode A).
Executes the fixed 9-step processing pipeline non-destructively:
  1. Dedupe & Integrity
  2. Classification
  3. Text Cleanup
  4. Watermark Cleanup
  5. Split Collections
  6. Background Removal
  7. Edge Cleanup & Trim
  8. Quality Validation
  9. Smart Renaming

Supports pause, resume, cancel, SQLite checkpoints, and confidence-based verdict gating:
  - GAME_READY: Clean, confidence >= 85
  - NEEDS_REVIEW: Significant edits or confidence 60-84
  - NEEDS_REGENERATE: Excessive text, stubborn watermark, unfixable artifacts
  - REJECTED: Duplicate, corrupt, unusable
"""

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QObject, QThread, Signal

from app.config import OUTPUT_DIR
from core.database import db
from core.processors import processor_registry

logger = logging.getLogger("AssetProcessor.PipelineEngine")

# Standard fixed sequence of 9 steps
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


@dataclass
class PipelineProfile:
    """Configuration profile for pipeline execution."""
    name: str = "Balanced"  # Safe, Balanced, Fast
    step_toggles: Dict[str, bool] = field(default_factory=lambda: {
        "dedupe": True,
        "classification": True,
        "text_cleanup": True,
        "watermark_cleanup": True,
        "splitter": True,
        "background_removal": True,
        "edge_cleanup": True,
        "validate": True,
        "renaming": True,
    })
    step_settings: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    category_rules: Dict[str, Dict[str, Any]] = field(default_factory=lambda: {
        "environment": {"skip_background_removal": True, "skip_splitter": True},
        "background_scene": {"skip_background_removal": True, "skip_splitter": True},
        "vehicle": {"target_padding": 8},
        "tool": {"target_padding": 8},
    })

    def is_step_enabled(self, step_name: str, category: str = "") -> bool:
        """Check if a step is enabled globally and for the specific category."""
        if not self.step_toggles.get(step_name, True):
            return False
        cat_lower = category.lower() if category else ""
        if step_name == "background_removal":
            if "environment" in cat_lower or "scene" in cat_lower or "background" in cat_lower:
                return False
        if step_name == "splitter":
            if "environment" in cat_lower or "scene" in cat_lower:
                return False
        return True

    @classmethod
    def get_preset(cls, preset_name: str) -> "PipelineProfile":
        """Factory for preset profiles: Safe, Balanced, Fast."""
        p = cls(name=preset_name)
        if preset_name.lower() == "safe":
            p.step_settings = {
                "text_cleanup": {"max_inpaint_area_ratio": 0.10},
                "watermark_cleanup": {"max_inpaint_area_ratio": 0.10},
                "background_removal": {"refine_iterations": 3},
                "edge_cleanup": {"padding": 12, "suppress_halo": True},
            }
        elif preset_name.lower() == "fast":
            p.step_settings = {
                "text_cleanup": {"max_inpaint_area_ratio": 0.30},
                "watermark_cleanup": {"max_inpaint_area_ratio": 0.25},
                "background_removal": {"refine_iterations": 2},
                "edge_cleanup": {"padding": 8, "suppress_halo": True},
            }
        else:  # Balanced
            p.step_settings = {
                "text_cleanup": {"max_inpaint_area_ratio": 0.20},
                "watermark_cleanup": {"max_inpaint_area_ratio": 0.15},
                "background_removal": {"refine_iterations": 3},
                "edge_cleanup": {"padding": 8, "suppress_halo": True},
            }
        return p


class PipelineEngine:
    """
    Orchestrates the 9-step pipeline non-destructively on single assets or collections.
    """

    def __init__(self, profile: Optional[PipelineProfile] = None):
        self.profile = profile or PipelineProfile.get_preset("Balanced")

    def run_asset(
        self,
        asset: Dict[str, Any],
        force: bool = False,
        step_callback: Optional[Callable[[str, Any], None]] = None,
    ) -> Dict[str, Any]:
        """
        Execute full pipeline on a single asset with checkpoint resumption.
        Returns final status dictionary.
        """
        asset_id = asset["id"]
        filename = asset.get("filename", "")

        # 1. Check existing checkpoint
        checkpoint = db.get_pipeline_checkpoint(asset_id)
        if checkpoint and not force:
            if checkpoint.get("status") == "completed":
                logger.info("Asset %s already processed; skipping (force=False)", filename)
                return checkpoint

        # Set up working state
        working_asset = dict(asset)
        current_path = working_asset.get("current_path") or working_asset.get("original_path")
        working_asset["current_path"] = current_path
        working_asset["original_path"] = working_asset.get("original_path") or current_path

        step_results: Dict[str, Any] = checkpoint.get("step_results", {}) if checkpoint else {}
        all_warnings: List[str] = list(checkpoint.get("warnings", [])) if checkpoint else []
        confidences: List[float] = []
        final_verdict = "GAME_READY"
        prompt_fix = ""

        # Determine resume point if resuming
        last_step = checkpoint.get("last_completed_step") if (checkpoint and not force) else None
        resume_index = 0
        if last_step and last_step in PIPELINE_STEP_ORDER:
            resume_index = PIPELINE_STEP_ORDER.index(last_step) + 1

        category = working_asset.get("main_category", "")

        # Execute remaining steps in fixed order
        for idx in range(resume_index, len(PIPELINE_STEP_ORDER)):
            step_name = PIPELINE_STEP_ORDER[idx]

            # Check if step is enabled for profile & category
            if not self.profile.is_step_enabled(step_name, category):
                continue

            processor = processor_registry.get(step_name)
            if not processor:
                continue

            if not processor.applies_to(working_asset):
                continue

            # Notify step start
            if step_callback:
                step_callback(step_name, {"status": "starting", "asset": working_asset})

            settings = self.profile.step_settings.get(step_name, {})
            try:
                res = processor.run(working_asset, settings=settings)
            except Exception as step_err:
                logger.error("Processor [%s] failed on asset %s: %s", step_name, filename, step_err)
                res_dict = {
                    "processor_name": step_name,
                    "success": False,
                    "error_message": str(step_err),
                    "confidence": 0.0,
                    "recommended_verdict": "NEEDS_REVIEW",
                    "what_changed": f"Step error: {step_err}",
                }
                step_results[step_name] = res_dict
                all_warnings.append(f"Step {step_name} error: {step_err}")
                continue

            step_results[step_name] = res.to_dict()
            confidences.append(res.confidence)
            if res.warnings:
                all_warnings.extend(res.warnings)

            # Advance current_path if processor created a new non-destructive copy
            if res.output_path and Path(res.output_path).exists():
                working_asset["current_path"] = str(res.output_path)
                current_path = str(res.output_path)

            # Check for classification update
            if step_name == "classification" and res.metadata.get("category"):
                category = res.metadata["category"]
                working_asset["main_category"] = category

            # Update verdict logic
            if res.recommended_verdict == "REJECTED":
                final_verdict = "REJECTED"
            elif res.recommended_verdict == "NEEDS_REGENERATE" and final_verdict != "REJECTED":
                final_verdict = "NEEDS_REGENERATE"
                prompt_fix = self._generate_prompt_fix(working_asset, all_warnings)
            elif res.recommended_verdict == "NEEDS_REVIEW" and final_verdict == "GAME_READY":
                final_verdict = "NEEDS_REVIEW"

            # Save checkpoint after each step for crash-resilience
            db.save_pipeline_checkpoint(
                asset_id=asset_id,
                current_path=current_path,
                last_completed_step=step_name,
                verdict=final_verdict,
                confidence=round(sum(confidences) / max(1, len(confidences)), 1),
                status="running",
                step_results=step_results,
                warnings=all_warnings,
                prompt_fix=prompt_fix,
            )

            if step_callback:
                step_callback(step_name, {"status": "done", "result": res.to_dict()})

        # Calculate final aggregated confidence
        avg_confidence = round(sum(confidences) / max(1, len(confidences)), 1) if confidences else 100.0

        # High confidence gating
        if final_verdict == "GAME_READY" and avg_confidence < 85.0:
            final_verdict = "NEEDS_REVIEW"

        # Final checkpoint save with completed status
        db.save_pipeline_checkpoint(
            asset_id=asset_id,
            current_path=current_path,
            last_completed_step=PIPELINE_STEP_ORDER[-1],
            verdict=final_verdict,
            confidence=avg_confidence,
            status="completed",
            step_results=step_results,
            warnings=all_warnings,
            prompt_fix=prompt_fix,
        )

        return {
            "asset_id": asset_id,
            "filename": filename,
            "current_path": current_path,
            "verdict": final_verdict,
            "confidence": avg_confidence,
            "warnings": all_warnings,
            "prompt_fix": prompt_fix,
            "step_results": step_results,
            "status": "completed",
        }

    def _generate_prompt_fix(self, asset: Dict[str, Any], warnings: List[str]) -> str:
        """Formulate a suggested AI prompt fix based on issues detected."""
        cat = asset.get("main_category", "construction asset")
        name = asset.get("object_name") or Path(asset.get("filename", "")).stem
        base_prompt = f"2D side-view game sprite of {name} ({cat}), flat vector art style, isolated object"
        modifiers = []

        warn_str = " ".join(warnings).lower()
        if "text" in warn_str or "label" in warn_str:
            modifiers.append("no text, no letters, no numbers, no brand names, clean surface")
        if "watermark" in warn_str:
            modifiers.append("no watermark, no logo, no stamp, clean border")
        if "transparency" in warn_str or "background" in warn_str:
            modifiers.append("solid neutral white background, easily removable, sharp defined edges")
        if "blurry" in warn_str or "resolution" in warn_str:
            modifiers.append("high resolution, razor sharp lines, clean vector rendering")

        if modifiers:
            return f"{base_prompt}, {', '.join(modifiers)}"
        return f"{base_prompt}, clean game ready sprite, no background"


class PipelineWorker(QThread):
    """
    Background worker thread running the Auto Pipeline across assets.
    Provides pause, resume, cancel, and thread-safe progress signals.
    """
    progress = Signal(int, int, str, str)                      # current, total, filename, step
    asset_completed = Signal(int, str, float, dict)             # id, verdict, confidence, result
    pipeline_finished = Signal(dict)                           # summary statistics
    pipeline_error = Signal(str)                               # error message
    status_message = Signal(str)                               # status string

    def __init__(self, asset_ids: Optional[List[int]] = None, profile: Optional[PipelineProfile] = None, force: bool = False):
        super().__init__()
        self.asset_ids = asset_ids
        self.profile = profile or PipelineProfile.get_preset("Balanced")
        self.force = force
        self._is_paused = False
        self._is_cancelled = False
        self.engine = PipelineEngine(self.profile)

    def pause(self):
        """Pause worker processing loop."""
        self._is_paused = True
        self.status_message.emit("Pipeline paused")

    def resume(self):
        """Resume worker processing loop."""
        self._is_paused = False
        self.status_message.emit("Pipeline resumed")

    def cancel(self):
        """Cancel worker processing."""
        self._is_cancelled = True
        self.status_message.emit("Cancelling pipeline...")

    def is_paused(self) -> bool:
        return self._is_paused

    def is_cancelled(self) -> bool:
        return self._is_cancelled

    def run(self):
        """Execute the pipeline across target assets."""
        try:
            # Fetch targets
            if self.asset_ids:
                all_assets = [db.get_asset_by_id(aid) for aid in self.asset_ids]
                assets = [a for a in all_assets if a is not None]
            else:
                assets = db.get_all_assets()

            total = len(assets)
            if total == 0:
                self.pipeline_finished.emit({"total": 0, "processed": 0})
                return

            self.status_message.emit(f"Starting pipeline on {total} assets...")
            summary = {
                "total": total,
                "processed": 0,
                "game_ready": 0,
                "needs_review": 0,
                "needs_regenerate": 0,
                "rejected": 0,
            }

            for idx, asset in enumerate(assets, start=1):
                # Handle cancellation
                if self._is_cancelled:
                    self.status_message.emit("Pipeline cancelled by user")
                    break

                # Handle pause
                while self._is_paused and not self._is_cancelled:
                    time.sleep(0.2)

                if self._is_cancelled:
                    break

                fn = asset.get("filename", f"Asset #{asset['id']}")
                self.progress.emit(idx, total, fn, "Starting pipeline")

                def on_step(step_name: str, data: Any):
                    self.progress.emit(idx, total, fn, step_name.replace("_", " ").title())

                res = self.engine.run_asset(asset, force=self.force, step_callback=on_step)
                verdict = res.get("verdict", "NEEDS_REVIEW")
                conf = res.get("confidence", 0.0)

                summary["processed"] += 1
                if verdict == "GAME_READY":
                    summary["game_ready"] += 1
                elif verdict == "NEEDS_REVIEW":
                    summary["needs_review"] += 1
                elif verdict == "NEEDS_REGENERATE":
                    summary["needs_regenerate"] += 1
                elif verdict == "REJECTED":
                    summary["rejected"] += 1

                self.asset_completed.emit(asset["id"], verdict, conf, res)

            self.pipeline_finished.emit(summary)
            self.status_message.emit("Pipeline processing finished")

        except Exception as e:
            logger.exception("Pipeline run encountered fatal error: %s", e)
            self.pipeline_error.emit(str(e))
