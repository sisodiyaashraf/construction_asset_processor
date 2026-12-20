"""
Export Processor (Step 5 / Game-Ready Export & Direct Project Transfer)
Queries strictly verified Pass-15 GAME_READY assets, supports one-click ZIP download,
and transfers assets directly into a connected game project (e.g. Flutter + Flame).
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from app.config import DATA_DIR, OUTPUT_DIR
from core.database import db
from core.processors.base import (
    BaseProcessor,
    ProcessorResult,
    get_current_input,
    resolve_non_destructive_path,
)

DEFAULT_CONNECTED_PROJECT = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator")
CONNECTION_CONFIG_PATH = DATA_DIR / "game_project_connection.json"


def compute_md5(file_path: Path) -> str:
    """Compute MD5 checksum for integrity verification."""
    hasher = hashlib.md5()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def load_game_project_connection() -> Dict[str, Any]:
    """Load saved game project connection settings, defaulting to construction_simulator if present."""
    if CONNECTION_CONFIG_PATH.is_file():
        try:
            data = json.loads(CONNECTION_CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("project_path"):
                return data
        except Exception:
            pass
    default_path = str(DEFAULT_CONNECTED_PROJECT) if DEFAULT_CONNECTED_PROJECT.is_dir() else str(Path(OUTPUT_DIR) / "game_ready")
    default_layout = "flutter_flame" if DEFAULT_CONNECTED_PROJECT.is_dir() else "flat_categories"
    return {
        "project_path": default_path,
        "layout_mode": default_layout,
        "connected": DEFAULT_CONNECTED_PROJECT.is_dir(),
    }


def save_game_project_connection(project_path: str, layout_mode: str) -> Dict[str, Any]:
    """Persist the user's connected game project directory and layout mode."""
    p = Path(project_path).expanduser()
    payload = {
        "project_path": str(p),
        "layout_mode": layout_mode,
        "connected": p.is_dir(),
        "updated_at": datetime.now().isoformat(),
    }
    CONNECTION_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONNECTION_CONFIG_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def resolve_asset_source_path(asset: Dict[str, Any]) -> Optional[Path]:
    """Return the cleaned, processed file path on disk if present."""
    for key in ("current_path", "processed_path", "original_path"):
        val = asset.get(key)
        if val:
            p = Path(val)
            if p.is_file():
                return p
    return None


def resolve_game_project_subfolder(asset: Dict[str, Any], layout_mode: str = "flutter_flame") -> str:
    """Map an asset to a clean target relative subfolder for Flutter/Flame or category folders."""
    cat = str(asset.get("main_category") or "other").strip().lower().replace(" ", "_")
    comp = str(asset.get("composition_type") or "").strip().lower()
    fn_low = str(asset.get("approved_filename") or asset.get("suggested_filename") or asset.get("filename") or "").lower()

    if layout_mode != "flutter_flame":
        return cat or "other"

    if comp == "sprite_sheet" or "sprite_sheet" in fn_low:
        return "assets/spritesheets"
    if cat in ("environment", "background_scene") or comp == "background_scene" or "background" in fn_low or "scene" in fn_low:
        return "assets/images/environment"
    if "excavator" in fn_low or cat in ("excavator", "excavator_components"):
        return "assets/images/excavator"
    if cat in ("vehicle", "vehicles", "construction_vehicles"):
        return "assets/images/vehicles"
    return "assets/images/objects"


def _parse_metadata(raw_meta: Any) -> Dict[str, Any]:
    if isinstance(raw_meta, dict):
        return raw_meta
    if isinstance(raw_meta, str) and raw_meta.strip():
        try:
            data = json.loads(raw_meta)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


def query_game_ready_assets(scope: str = "clean_only") -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """
    Query database for game-ready assets with strict Pass-15 tier separation.
    scope:
      - 'clean_only': Pass-15 GAME_READY parents + severity_tier='clean' cutouts on disk (excludes #51 child clones & legacy KEEP).
      - 'clean_and_advisory': Clean + advisory Pass-15 GAME_READY cutouts (excludes #51 child clones & legacy KEEP).
      - 'all_legacy': Includes legacy KEEP records too.
    """
    with db.get_connection() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM assets ORDER BY COALESCE(parent_asset_id, id), id").fetchall()]

    parents_by_id = {r["id"]: r for r in rows if not r.get("parent_asset_id")}
    counts = {
        "clean_parents": 0,
        "clean_cutouts": 0,
        "advisory_cutouts": 0,
        "legacy_keep": 0,
        "blocking_children": 0,
        "total_selected": 0,
    }

    selected: List[Dict[str, Any]] = []
    for r in rows:
        pid = r.get("parent_asset_id")
        raw_v = str(r.get("filter_verdict") or "").upper()
        ovr_v = str(r.get("filter_user_override") or "").upper()
        eff_v = ovr_v or raw_v
        src_p = resolve_asset_source_path(r)
        if src_p is None:
            continue

        md = _parse_metadata(r.get("metadata_json"))
        tier = str(md.get("severity_tier") or "clean").lower()
        advisory_flags = md.get("advisory_flags") or []
        is_advisory = (tier == "advisory") or bool(advisory_flags)

        if pid is None:
            # Treat Pass-15 GAME_READY parents (even if an earlier user KEEP override exists, like #51) as clean,
            # while keeping raw uncleaned legacy KEEP rows separate.
            is_pass15_ready = (raw_v == "GAME_READY" and eff_v in ("GAME_READY", "KEEP", "APPROVED")) or (
                eff_v == "GAME_READY"
            )
            if is_pass15_ready:
                counts["clean_parents"] += 1
                item = dict(r)
                item["_resolved_src"] = str(src_p)
                item["_qa_tier"] = "clean"
                item["_parent_verdict"] = raw_v or eff_v
                item["_export_name"] = r.get("approved_filename") or r.get("suggested_filename") or src_p.name
                selected.append(item)
            elif eff_v == "KEEP":
                counts["legacy_keep"] += 1
                if scope == "all_legacy":
                    item = dict(r)
                    item["_resolved_src"] = str(src_p)
                    item["_qa_tier"] = "legacy_keep"
                    item["_parent_verdict"] = eff_v
                    item["_export_name"] = r.get("approved_filename") or r.get("suggested_filename") or src_p.name
                    selected.append(item)
        else:
            # Skip internal frames ONLY for preserved sprite_sheet parents (GAME_READY, not SPLIT_COMPLETE)
            parent = parents_by_id.get(pid, {})
            parent_v = str(parent.get("filter_verdict") or "").upper()
            if str(parent.get("composition_type") or "").lower() == "sprite_sheet" and parent_v != "SPLIT_COMPLETE":
                continue
            if eff_v != "GAME_READY":
                counts["blocking_children"] += 1
                continue

            if is_advisory:
                counts["advisory_cutouts"] += 1
                if scope not in ("clean_and_advisory", "all_legacy"):
                    continue
            else:
                counts["clean_cutouts"] += 1

            item = dict(r)
            item["_resolved_src"] = str(src_p)
            item["_qa_tier"] = "advisory" if is_advisory else "clean"
            item["_parent_verdict"] = str(parent.get("filter_user_override") or parent.get("filter_verdict") or "")
            item["_export_name"] = r.get("approved_filename") or r.get("suggested_filename") or src_p.name
            selected.append(item)

    counts["total_selected"] = len(selected)
    return selected, counts


def export_zip_bundle(
    assets: List[Dict[str, Any]],
    zip_path: Path,
    layout_mode: str = "flutter_flame",
) -> Dict[str, Any]:
    """Package selected game-ready assets and manifest files into a downloadable ZIP archive."""
    zip_path = Path(zip_path)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    now_str = datetime.now().isoformat()

    manifest_rows: List[List[str]] = [["zip_entry", "original_filename", "category", "qa_tier", "width", "height", "md5", "export_date"]]
    manifest_json: List[Dict[str, Any]] = []
    used_entries = set()
    written = 0

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for a in assets:
            src_p = Path(a.get("_resolved_src") or resolve_asset_source_path(a) or "")
            if not src_p.is_file():
                continue

            rel_dir = resolve_game_project_subfolder(a, layout_mode=layout_mode).strip("/")
            base_name = Path(a.get("_export_name") or src_p.name).name
            stem, ext = Path(base_name).stem, Path(base_name).suffix or ".png"
            entry = f"{rel_dir}/{stem}{ext}"
            idx = 1
            while entry.lower() in used_entries:
                entry = f"{rel_dir}/{stem}_{idx:02d}{ext}"
                idx += 1
            used_entries.add(entry.lower())

            md5_val = compute_md5(src_p)
            zf.write(src_p, arcname=entry)
            written += 1

            w = int(a.get("width") or 0)
            h = int(a.get("height") or 0)
            cat = str(a.get("main_category") or "other")
            tier = str(a.get("_qa_tier") or "clean")
            manifest_rows.append([entry, a.get("filename", src_p.name), cat, tier, str(w), str(h), md5_val, now_str])
            manifest_json.append({
                "asset_id": a.get("id"),
                "path": entry,
                "original_filename": a.get("filename", src_p.name),
                "category": cat,
                "qa_tier": tier,
                "width": w,
                "height": h,
                "md5": md5_val,
            })

        import io
        csv_buf = io.StringIO()
        csv.writer(csv_buf).writerows(manifest_rows)
        zf.writestr("manifest.csv", csv_buf.getvalue().encode("utf-8"))
        zf.writestr(
            "assets/metadata/game_assets_manifest.json" if layout_mode == "flutter_flame" else "game_assets_manifest.json",
            json.dumps({"generated_at": now_str, "count": written, "assets": manifest_json}, indent=2).encode("utf-8"),
        )

    return {"zip_path": str(zip_path), "exported_count": written, "zip_bytes": zip_path.stat().st_size}


def transfer_to_game_project(
    assets: List[Dict[str, Any]],
    target_dir: Path,
    layout_mode: str = "flutter_flame",
) -> Dict[str, Any]:
    """
    Directly transfer selected game-ready assets into a connected game project directory.
    Verifies MD5 checksums and PNG integrity on every written file; skips unchanged identical MD5 files.
    Zero modifications to code files or pubspec.yaml.
    """
    out_root = Path(target_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    now_str = datetime.now().isoformat()

    copied = 0
    skipped_unchanged = 0
    verified = 0
    failed: List[str] = []
    manifest_rows = [["relative_path", "original_filename", "category", "qa_tier", "width", "height", "md5", "status", "export_date"]]
    manifest_json: List[Dict[str, Any]] = []

    for a in assets:
        src_p = Path(a.get("_resolved_src") or resolve_asset_source_path(a) or "")
        if not src_p.is_file():
            failed.append(f"#{a.get('id')}: missing source")
            continue

        rel_dir = resolve_game_project_subfolder(a, layout_mode=layout_mode).strip("/")
        dest_dir = out_root / rel_dir
        dest_dir.mkdir(parents=True, exist_ok=True)

        clean_name = Path(a.get("_export_name") or src_p.name).name
        candidate_dst = dest_dir / clean_name
        src_md5 = compute_md5(src_p)

        if candidate_dst.is_file() and compute_md5(candidate_dst) == src_md5:
            dst_p = candidate_dst
            status = "already_synced"
            skipped_unchanged += 1
            verified += 1
        else:
            dst_p = resolve_non_destructive_path(dest_dir, clean_name) if candidate_dst.exists() else candidate_dst
            shutil.copy2(src_p, dst_p)
            copied += 1
            dst_md5 = compute_md5(dst_p)
            png_ok = True
            try:
                with Image.open(dst_p) as im:
                    im.verify()
            except Exception:
                png_ok = False
            if dst_md5 == src_md5 and png_ok:
                status = "copied_verified"
                verified += 1
            else:
                status = "verify_failed"
                failed.append(dst_p.name)

        rel_path = f"{rel_dir}/{dst_p.name}"
        w = int(a.get("width") or 0)
        h = int(a.get("height") or 0)
        cat = str(a.get("main_category") or "other")
        tier = str(a.get("_qa_tier") or "clean")
        manifest_rows.append([rel_path, a.get("filename", src_p.name), cat, tier, str(w), str(h), src_md5, status, now_str])
        manifest_json.append({
            "asset_id": a.get("id"),
            "path": rel_path,
            "original_filename": a.get("filename", src_p.name),
            "category": cat,
            "qa_tier": tier,
            "width": w,
            "height": h,
            "md5": src_md5,
            "status": status,
        })

    meta_dir = (out_root / "assets" / "metadata") if layout_mode == "flutter_flame" else out_root
    meta_dir.mkdir(parents=True, exist_ok=True)
    manifest_csv_path = meta_dir / "game_assets_manifest.csv"
    manifest_json_path = meta_dir / "game_assets_manifest.json"
    with open(manifest_csv_path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(manifest_rows)
    manifest_json_path.write_text(
        json.dumps({"generated_at": now_str, "target_root": str(out_root), "count": len(manifest_json), "assets": manifest_json}, indent=2),
        encoding="utf-8",
    )

    return {
        "target_root": str(out_root),
        "total_processed": copied + skipped_unchanged,
        "copied": copied,
        "skipped_unchanged": skipped_unchanged,
        "verified": verified,
        "failed": failed,
        "manifest_csv": str(manifest_csv_path),
        "manifest_json": str(manifest_json_path),
    }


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
        file_path = get_current_input(asset)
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
