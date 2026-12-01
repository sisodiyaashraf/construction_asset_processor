"""
Pipeline Orchestration Engine (Step 1 Processor Architecture)
Executes the unified 9-step pipeline across assets with checkpointing and state tracking.
"""

import logging
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, QThread, Signal

from app.config import OUTPUT_DIR
from core.database import db
from core.processors.base import BaseProcessor, ProcessorResult
from core.processors import PIPELINE_STEP_ORDER, processor_registry

logger = logging.getLogger("AssetProcessor.PipelineEngine")


class PipelineProfile:
    """User-configurable settings and profile definitions for the pipeline."""

    def __init__(
        self,
        name: str = "Balanced",
        scene_text_policy: str = "needs_review",
        step_toggles: Optional[Dict[str, bool]] = None,
        step_settings: Optional[Dict[str, Dict[str, Any]]] = None,
        category_rules: Optional[Dict[str, Dict[str, Any]]] = None,
    ):
        self.name = name
        self.scene_text_policy = scene_text_policy if scene_text_policy in ("needs_review", "log_only") else "needs_review"
        self.step_toggles: Dict[str, bool] = dict(step_toggles or {s: True for s in PIPELINE_STEP_ORDER})
        self.category_rules: Dict[str, Dict[str, Any]] = dict(category_rules or {})
        self.step_settings: Dict[str, Dict[str, Any]] = dict(step_settings or {})
        self.step_settings.setdefault("text_cleanup", {})
        self.step_settings["text_cleanup"]["scene_text_policy"] = self.scene_text_policy
        # Gemini sparkle detector is ON by default; generic watermark detector stays opt-in inside WatermarkProcessor
        self.disabled_steps: List[str] = [s for s, enabled in self.step_toggles.items() if not enabled]

    def is_step_enabled(self, step_name: str, category: str = "") -> bool:
        if step_name in self.disabled_steps or not self.step_toggles.get(step_name, True):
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
    def get_preset(cls, preset_name: str, scene_text_policy: str = "needs_review") -> "PipelineProfile":
        """Factory for preset profiles: Safe, Balanced, Fast."""
        p = cls(name=preset_name, scene_text_policy=scene_text_policy)
        if preset_name.lower() == "safe":
            p.step_settings = {
                "text_cleanup": {"max_inpaint_area_ratio": 0.05, "scene_text_policy": p.scene_text_policy},
                "watermark_cleanup": {"max_inpaint_area_ratio": 0.05},
                "background_removal": {"refine_iterations": 3},
                "edge_cleanup": {"padding": 8, "suppress_halo": True},
            }
        elif preset_name.lower() == "fast":
            p.step_settings = {
                "text_cleanup": {"max_inpaint_area_ratio": 0.05, "scene_text_policy": p.scene_text_policy},
                "watermark_cleanup": {"max_inpaint_area_ratio": 0.05},
                "background_removal": {"refine_iterations": 2},
                "edge_cleanup": {"padding": 8, "suppress_halo": True},
            }
        else:  # Balanced
            p.step_settings = {
                "text_cleanup": {"max_inpaint_area_ratio": 0.05, "scene_text_policy": p.scene_text_policy},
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

        # Determine resume point if resuming
        last_step = checkpoint.get("last_completed_step") if (checkpoint and not force) else None
        resume_index = 0
        if last_step and last_step in PIPELINE_STEP_ORDER:
            resume_index = PIPELINE_STEP_ORDER.index(last_step) + 1

        # Set up working state: start cleanly from original_path unless resuming mid-pipeline
        working_asset = dict(asset)
        working_asset.pop("processed_path", None)
        orig_path = working_asset.get("original_path") or working_asset.get("current_path")
        if resume_index > 0 and checkpoint:
            current_path = checkpoint.get("current_path") or working_asset.get("current_path") or orig_path
        else:
            current_path = orig_path
        working_asset["current_path"] = current_path
        working_asset["original_path"] = orig_path

        step_results: Dict[str, Any] = checkpoint.get("step_results", {}) if (checkpoint and not force) else {}
        all_warnings: List[str] = list(checkpoint.get("warnings", [])) if (checkpoint and not force) else []
        step_confidences: Dict[str, float] = {}
        step_timings: Dict[str, float] = {}
        t_asset_start = time.perf_counter()
        final_verdict = "GAME_READY"
        prompt_fix = ""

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

        # Execute remaining steps (reordering background_removal before text_cleanup/splitter if fake checkerboard detected)
        remaining_steps = list(PIPELINE_STEP_ORDER[resume_index:])
        reordered_for_checkerboard = False
        while remaining_steps:
            step_name = remaining_steps.pop(0)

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
            t_step0 = time.perf_counter()
            try:
                res = processor.run(working_asset, settings=settings)
            except Exception as step_err:
                step_timings[step_name] = round(time.perf_counter() - t_step0, 4)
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

            step_elapsed = round(time.perf_counter() - t_step0, 4)
            step_timings[step_name] = step_elapsed
            if step_name == "text_cleanup":
                step_timings["ocr"] = round(float(getattr(processor, "_last_ocr_sec", step_elapsed)), 4)
                step_timings["text_inpaint"] = round(float(getattr(processor, "_last_inpaint_sec", 0.0)), 4)
            elif step_name == "splitter" and isinstance(res.metadata, dict):
                if "splitter_detect_sec" in res.metadata:
                    step_timings["splitter_detect"] = round(float(res.metadata["splitter_detect_sec"]), 4)
                if "children_processing_sec" in res.metadata:
                    step_timings["children_processing"] = round(float(res.metadata["children_processing_sec"]), 4)

            if isinstance(res.metadata, dict):
                res.metadata["duration_sec"] = step_elapsed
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

            # Check for classification update & checkerboard background step ordering
            if step_name == "classification":
                cls_cat = res.metadata.get("main_category") or res.metadata.get("category")
                if cls_cat:
                    category = cls_cat
                    working_asset["main_category"] = category
                if res.metadata.get("composition_type"):
                    working_asset["composition_type"] = res.metadata["composition_type"]
                if res.metadata.get("is_checkerboard_background") and not reordered_for_checkerboard:
                    working_asset["is_checkerboard_background"] = True
                    reordered_for_checkerboard = True
                    priority = ["watermark_cleanup", "background_removal", "text_cleanup", "splitter"]
                    tail = [s for s in remaining_steps if s not in priority]
                    remaining_steps = [s for s in priority if s in remaining_steps] + tail

            # Update verdict logic
            if res.recommended_verdict == "REJECTED":
                final_verdict = "REJECTED"
            elif res.recommended_verdict == "NEEDS_REGENERATE" and final_verdict != "REJECTED":
                final_verdict = "NEEDS_REGENERATE"
                prompt_fix = self._generate_prompt_fix(working_asset, all_warnings)
            elif res.recommended_verdict == "DUPLICATE_REVIEW" and final_verdict != "REJECTED":
                final_verdict = "DUPLICATE_REVIEW"
            elif res.recommended_verdict == "SPLIT_COMPLETE" and final_verdict in ("GAME_READY", "SPLIT_COMPLETE"):
                final_verdict = "SPLIT_COMPLETE"
            elif res.recommended_verdict == "NEEDS_REVIEW" and final_verdict in ("GAME_READY", "SPLIT_COMPLETE"):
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

        # Hard Rule (Pass 12): Multi-object collection sheets can NEVER be GAME_READY as one unsplit asset
        if working_asset.get("composition_type") in ("multiple_objects", "overlapping_objects") and final_verdict == "GAME_READY":
            sp_count = int(step_results.get("splitter", {}).get("metadata", {}).get("components_count", 0))
            if sp_count < 2:
                final_verdict = "NEEDS_REVIEW"
                all_warnings.append("Multi-object sheet cannot be GAME_READY as one unsplit asset; routed to NEEDS_REVIEW")
                step_results.setdefault("splitter", {"processor_name": "splitter", "metadata": {}})
                step_results["splitter"].setdefault("metadata", {})["active_risk_flag"] = "unsplit_multi_object"

        # Compute physical quality score, active risk flags, and metric-driven confidence
        final_confidence, quality_score, active_risk_flags = self._compute_confidence_and_quality(
            current_path=current_path,
            step_confidences=step_confidences,
            step_results=step_results,
            all_warnings=all_warnings,
            final_verdict=final_verdict,
        )

        # Verdict derived from checks plus confidence strictly from physical signals
        if final_verdict in ("GAME_READY", "SPLIT_COMPLETE") and final_confidence < 85.0:
            final_verdict = "NEEDS_REVIEW"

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

        total_elapsed = round(time.perf_counter() - t_asset_start, 4)
        step_timings["total_sec"] = total_elapsed

        return {
            "asset_id": asset_id,
            "filename": filename,
            "current_path": current_path,
            "verdict": final_verdict,
            "confidence": final_confidence,
            "quality_score": quality_score,
            "active_risk_flags": active_risk_flags,
            "warnings": all_warnings,
            "prompt_fix": prompt_fix,
            "step_results": step_results,
            "timings": step_timings,
            "confidence_breakdown": {s: round(c, 1) for s, c in step_confidences.items()},
            "status": "completed",
        }

    def _compute_confidence_and_quality(
        self,
        current_path: str,
        step_confidences: Dict[str, float],
        step_results: Dict[str, Any],
        all_warnings: List[str],
        final_verdict: str,
    ) -> Tuple[float, float, List[str]]:
        """
        Calculates confidence from actual physical metrics and active risk flags.
        Separates 'quality score' (physical image measurements) from 'risk flags'.
        Hard Rule: Any image with an active risk flag cannot exceed 85.0% confidence.
        """
        quality_score = 88.0
        p = Path(current_path)
        if p.exists() and p.is_file():
            try:
                import cv2
                import numpy as np
                img = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
                if img is not None:
                    gray = cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2GRAY) if len(img.shape) >= 3 else img
                    # 1. Shannon entropy
                    hist = cv2.calcHist([gray], [0], None, [256], [0, 256]).ravel()
                    hist_norm = hist / max(1.0, float(hist.sum()))
                    hist_nz = hist_norm[hist_norm > 0]
                    entropy = -float(np.sum(hist_nz * np.log2(hist_nz)))
                    # 2. Tenengrad gradient energy
                    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0)
                    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1)
                    tenengrad = float(np.mean(gx**2 + gy**2))
                    # 3. Noise level via high-frequency residual
                    blur = cv2.GaussianBlur(gray, (5, 5), 1.0)
                    noise_sigma = float(np.std(gray.astype(np.float32) - blur.astype(np.float32)))

                    s_ent = 65.0 + 4.5 * entropy
                    s_shp = 60.0 + 3.2 * np.log(max(10.0, tenengrad))
                    s_cln = 100.0 - 1.5 * min(20.0, noise_sigma)
                    quality_score = round(0.35 * s_ent + 0.35 * s_shp + 0.30 * s_cln, 1)
            except Exception:
                pass

        risk_flags = []
        for step_name, s_res in step_results.items():
            meta = s_res.get("metadata", {})
            if meta.get("active_risk_flag"):
                risk_flags.append(str(meta["active_risk_flag"]))
            if s_res.get("recommended_verdict") in ("NEEDS_REVIEW", "DUPLICATE_REVIEW", "NEEDS_REGENERATE", "REJECTED"):
                risk_flags.append(f"{step_name}_{s_res['recommended_verdict'].lower()}")

        if final_verdict in ("NEEDS_REVIEW", "DUPLICATE_REVIEW", "NEEDS_REGENERATE", "REJECTED"):
            risk_flags.append(f"verdict_{final_verdict.lower()}")

        # Measured risk penalties based on specific flags
        total_risk_penalty = 0.0
        for rf in risk_flags:
            if "duplicate" in rf:
                total_risk_penalty += 16.0
            elif "text" in rf:
                total_risk_penalty += 13.0
            elif "watermark" in rf:
                total_risk_penalty += 11.0
            elif "rejected" in rf:
                total_risk_penalty += 45.0
            elif "regenerate" in rf:
                total_risk_penalty += 28.0
            else:
                total_risk_penalty += 6.0

        if risk_flags:
            # Continuous: Quality Score minus measured risk penalties (no hard 80% ceiling)
            final_conf = round(max(30.0, min(84.5, quality_score - total_risk_penalty)), 1)
        else:
            # Clean asset: weighted combination of physical quality score and step confidences
            import numpy as np
            step_avg = float(np.mean(list(step_confidences.values()))) if step_confidences else 95.0
            final_conf = round(min(99.4, max(85.0, 0.45 * quality_score + 0.55 * step_avg)), 1)

        return final_conf, quality_score, risk_flags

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


def format_eta(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


class PipelineWorker(QThread):
    """
    Background worker thread running the Auto Pipeline across assets.
    Provides pause, resume, cancel, live ETA telemetry, and thread-safe progress signals.
    """
    progress = Signal(int, int, str, str)                      # current, total, filename, step
    eta_updated = Signal(float, float, str)                    # elapsed_sec, eta_sec, formatted_text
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
        summary = {"processed": 0, "verdicts": {"GAME_READY": 0, "SPLIT_COMPLETE": 0, "NEEDS_REVIEW": 0, "NEEDS_REGENERATE": 0, "REJECTED": 0, "DUPLICATE_REVIEW": 0}}
        t_start = time.perf_counter()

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
                elapsed = time.perf_counter() - t_start
                done_cnt = summary["processed"]
                eta_sec = (elapsed / max(1, done_cnt)) * max(0, total - idx)
                eta_txt = f"Elapsed: {format_eta(elapsed)} | ETA: {format_eta(eta_sec)}"
                self.eta_updated.emit(round(elapsed, 2), round(eta_sec, 2), eta_txt)
                self.asset_completed.emit(aid, v, res.get("confidence", 0.0), res)
            except Exception as e:
                logger.error("Error processing asset %d: %s", aid, e)
                self.pipeline_error.emit(f"Asset #{aid} ({fname}): {e}")

        summary["elapsed_sec"] = round(time.perf_counter() - t_start, 2)
        self.pipeline_finished.emit(summary)
