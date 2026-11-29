"""
Pipeline Orchestration Engine (Step 1 Processor Architecture)
Executes the unified 9-step pipeline across assets with checkpointing and state tracking.
"""

import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QObject, QThread, Signal

from app.config import OUTPUT_DIR
from core.database import db
from core.processors.base import BaseProcessor, ProcessorResult
from core.processors import PIPELINE_STEP_ORDER, processor_registry

logger = logging.getLogger("AssetProcessor.PipelineEngine")


class PipelineProfile:
    """User-configurable settings and profile definitions for the pipeline."""

    def __init__(self, name: str = "Balanced"):
        self.name = name
        self.step_settings: Dict[str, Dict[str, Any]] = {}
        self.disabled_steps: List[str] = []

    def is_step_enabled(self, step_name: str, category: str = "") -> bool:
        if step_name in self.disabled_steps:
            return False
        cat_lower = (category or "").lower()
        if step_name == "background_removal":
            if "environment" in cat_lower or "scene" in cat_lower:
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
                "text_cleanup": {"max_inpaint_area_ratio": 0.05},
                "watermark_cleanup": {"max_inpaint_area_ratio": 0.05},
                "background_removal": {"refine_iterations": 3},
                "edge_cleanup": {"padding": 8, "suppress_halo": True},
            }
        elif preset_name.lower() == "fast":
            p.step_settings = {
                "text_cleanup": {"max_inpaint_area_ratio": 0.05},
                "watermark_cleanup": {"max_inpaint_area_ratio": 0.05},
                "background_removal": {"refine_iterations": 2},
                "edge_cleanup": {"padding": 8, "suppress_halo": True},
            }
        else:  # Balanced
            p.step_settings = {
                "text_cleanup": {"max_inpaint_area_ratio": 0.05},
                "watermark_cleanup": {"max_inpaint_area_ratio": 0.05},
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
        working_asset.pop("processed_path", None)
        current_path = working_asset.get("current_path") or working_asset.get("original_path")
        working_asset["current_path"] = current_path
        working_asset["original_path"] = working_asset.get("original_path") or current_path

        step_results: Dict[str, Any] = checkpoint.get("step_results", {}) if (checkpoint and not force) else {}
        all_warnings: List[str] = list(checkpoint.get("warnings", [])) if (checkpoint and not force) else []
        step_confidences: Dict[str, float] = {}
        final_verdict = "GAME_READY"
        prompt_fix = ""

        # Determine resume point if resuming
        last_step = checkpoint.get("last_completed_step") if (checkpoint and not force) else None
        resume_index = 0
        if last_step and last_step in PIPELINE_STEP_ORDER:
            resume_index = PIPELINE_STEP_ORDER.index(last_step) + 1

        category = working_asset.get("main_category", "")

        # Step weights for meaningful confidence aggregation
        step_weights = {
            "dedupe": 1.5,
            "classification": 1.0,
            "text_cleanup": 1.0,
            "watermark_cleanup": 1.0,
            "splitter": 1.0,
            "background_removal": 1.5,
            "edge_cleanup": 1.0,
            "validate": 2.5,
            "renaming": 0.5,
        }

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
            step_confidences[step_name] = res.confidence
            if res.warnings:
                all_warnings.extend(res.warnings)

            # Record inpainting metadata for validation re-check
            if step_name == "text_cleanup" and res.output_path and res.metadata.get("regions"):
                working_asset["text_regions_inpainted"] = res.metadata["regions"]
                working_asset["text_inpaint_path"] = str(res.output_path)
            elif step_name == "text_cleanup":
                working_asset["text_regions_inpainted"] = []

            if step_name == "watermark_cleanup" and res.output_path and res.metadata.get("candidates"):
                working_asset["watermark_candidates_inpainted"] = res.metadata["candidates"]
                working_asset["wm_inpaint_path"] = str(res.output_path)
            elif step_name == "watermark_cleanup":
                working_asset["watermark_candidates_inpainted"] = []

            # Advance current_path if processor created a new non-destructive image file
            if res.output_path and Path(res.output_path).is_file() and Path(res.output_path).exists():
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

            # Compute weighted running confidence directly from measured step signals
            total_weight = sum(step_weights.get(s, 1.0) for s in step_confidences)
            weighted_conf = sum(conf * step_weights.get(s, 1.0) for s, conf in step_confidences.items())
            cur_confidence = round(weighted_conf / max(1.0, total_weight), 1)

            # Save checkpoint after each step for crash-resilience
            db.save_pipeline_checkpoint(
                asset_id=asset_id,
                current_path=current_path,
                last_completed_step=step_name,
                verdict=final_verdict,
                confidence=cur_confidence,
                status="running",
                step_results=step_results,
                warnings=all_warnings,
                prompt_fix=prompt_fix,
            )

            if step_callback:
                step_callback(step_name, {"status": "done", "result": res.to_dict()})

        # Calculate final aggregated weighted confidence strictly from measured signals
        total_weight = sum(step_weights.get(s, 1.0) for s in step_confidences)
        weighted_conf = sum(conf * step_weights.get(s, 1.0) for s, conf in step_confidences.items())
        final_confidence = round(weighted_conf / max(1.0, total_weight), 1) if step_confidences else 100.0

        # Verdict derived from checks plus confidence, and confidence reflects unresolved flags
        if final_verdict == "GAME_READY" and final_confidence < 85.0:
            final_verdict = "NEEDS_REVIEW"
        elif final_verdict == "NEEDS_REVIEW":
            final_confidence = min(final_confidence, 74.0)
        elif final_verdict == "NEEDS_REGENERATE":
            final_confidence = min(final_confidence, 55.0)
        elif final_verdict == "REJECTED":
            final_confidence = min(final_confidence, 35.0)

        # Final checkpoint save with completed status
        db.save_pipeline_checkpoint(
            asset_id=asset_id,
            current_path=current_path,
            last_completed_step=PIPELINE_STEP_ORDER[-1],
            verdict=final_verdict,
            confidence=final_confidence,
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
            "confidence": final_confidence,
            "warnings": all_warnings,
            "prompt_fix": prompt_fix,
            "step_results": step_results,
            "confidence_breakdown": {s: round(c, 1) for s, c in step_confidences.items()},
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

    def __init__(self, asset_ids: List[int], profile: Optional[PipelineProfile] = None):
        super().__init__()
        self.asset_ids = asset_ids
        self.profile = profile or PipelineProfile.get_preset("Balanced")
        self.engine = PipelineEngine(profile=self.profile)
        self._is_paused = False
        self._is_cancelled = False

    def pause(self):
        self._is_paused = True

    def resume(self):
        self._is_paused = False

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        total = len(self.asset_ids)
        summary = {"processed": 0, "verdicts": {"GAME_READY": 0, "NEEDS_REVIEW": 0, "NEEDS_REGENERATE": 0, "REJECTED": 0}}

        for idx, aid in enumerate(self.asset_ids, start=1):
            if self._is_cancelled:
                logger.info("Pipeline cancelled by user at asset %d of %d", idx, total)
                break

            while self._is_paused:
                self.msleep(100)
                if self._is_cancelled:
                    break

            asset = db.get_asset(aid)
            if not asset:
                continue

            fname = asset.get("filename", "")

            def on_step(sname, data):
                self.progress.emit(idx, total, fname, sname)

            try:
                res = self.engine.run_asset(asset, force=False, step_callback=on_step)
                v = res.get("verdict", "NEEDS_REVIEW")
                summary["verdicts"][v] = summary["verdicts"].get(v, 0) + 1
                summary["processed"] += 1
                self.asset_completed.emit(aid, v, res.get("confidence", 0.0), res)
            except Exception as e:
                logger.error("Error processing asset %d: %s", aid, e)
                self.pipeline_error.emit(f"Asset #{aid} ({fname}): {e}")

        self.pipeline_finished.emit(summary)
