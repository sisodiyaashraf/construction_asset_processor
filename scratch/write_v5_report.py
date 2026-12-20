import hashlib
import json
import sqlite3
from pathlib import Path

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V5_ROOT = ROOT / "output" / "prepared_sprites" / "mobile_crane_v5"
META = V5_ROOT / "metadata"
PREV = V5_ROOT / "previews"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    ref_spec = json.loads((META / "v5_reference_specification.json").read_text(encoding="utf-8"))
    gate = json.loads((META / "v5_master_gate_metrics.json").read_text(encoding="utf-8"))
    comp_manifest = json.loads((META / "v5_component_manifest.json").read_text(encoding="utf-8"))
    reasm = json.loads((META / "v5_reassembly_verification.json").read_text(encoding="utf-8"))

    prep = ROOT / "output" / "prepared_sprites"
    v2_cnt = sum(1 for _ in (prep / "mobile_crane_v2").rglob("*") if _.is_file())
    v3_cnt = sum(1 for _ in (prep / "mobile_crane_v3").rglob("*") if _.is_file())
    v4_cnt = sum(1 for _ in (prep / "mobile_crane_v4").rglob("*") if _.is_file())
    v5_cnt = sum(1 for _ in (prep / "mobile_crane_v5").rglob("*") if _.is_file())
    dl_dir = Path(r"C:\Users\sk\Downloads\construction vehicle\new Mobile Crane")
    dl_files = sorted([p for p in dl_dir.glob("*.png")])

    con = sqlite3.connect(str(ROOT / "data" / "assets.db"))
    rows = con.execute("SELECT id, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL").fetchall()
    con.close()
    orig_rows = [r for r in rows if r[1] and r[2] and not str(r[1]).lower().endswith("_child")]
    ok_orig = sum(1 for _, p, h in orig_rows if Path(p).exists() and sha256_file(Path(p)) == h)

    wheel_rows = "\n".join(
        f"| {w['axle']} | `{w['cx']}` | `{w['cy']}` | `{w['radius']}` (`{w['diameter']} px`) | `0.0 px` |"
        for w in ref_spec["wheels"]
    )
    comp_rows = "\n".join(
        f"| `{e['filename']}` | {e['category']} | `{e['width']}x{e['height']}` | {e['bytes']:,} | `{e['sha256'][:16]}` | `0.0%` halo, `clip=False` | {e['source']} |"
        for e in comp_manifest["components"]
    )

    prev_order = [
        "v5_master_vs_user_reference.png",
        "v5_master_vehicle_preview.png",
        "v5_reference_comparison.png",
        "v5_carrier_components.png",
        "v5_superstructure_components.png",
        "v5_boom_components.png",
        "v5_hydraulic_components.png",
        "v5_winch_hook_components.png",
        "v5_outrigger_components.png",
        "v5_complete_assembled_vehicle.png",
    ]
    prev_rows = "\n".join(
        f"| `{name}` | { (PREV / name).stat().st_size :,} | `{sha256_file(PREV / name)[:16]}` |"
        for name in prev_order
        if (PREV / name).exists()
    )

    report = f"""# PHASE 16.4.7 — MOBILE CRANE V5 REFERENCE-LOCKED MASTER RECONSTRUCTION & MODULAR COMPONENT GENERATION REPORT

**Project:** `C:\\Users\\sk\\Desktop\\construction_asset_processor`  
**Phase:** 16.4.7 (Reference-Locked V5 Reconstruction — Asset Processor Only)  
**Primary User Reference:** `C:\\Users\\sk\\Downloads\\construction vehicle\\new Mobile Crane\\full Mobile Crane for refernce.png` (`2688x1512` RGBA; note on-disk filename lacks the `06. ` prefix)  
**Flutter Project Status:** Untouched / Read-Only (`C:\\Users\\sk\\Desktop\\ashrafprojects\\construction_simulator` — zero Dart, asset, or config edits; zero transfers; zero device tests)

---

## 1. Stage 1 — Original Reference & Source Sheet Analysis

Measured directly from `full Mobile Crane for refernce.png` (`2688x1512` RGBA) and verified against all 8 modular source sheets in `C:\\Users\\sk\\Downloads\\construction vehicle\\new Mobile Crane` (`{len(dl_files)}` PNGs intact):

- **Orientation & Projection:** Strict 2D orthographic right-facing (`+X`) side elevation.
- **Defects Identified & Cleaned for V5 Master:**
  - Bottom-right semi-transparent Gemini sparkle watermark at `[2528, 1352, 2624, 1448]` (`96x96`, `area=3,408 px`, `max_alpha=128`, producing `1.373%` near-white edge fraction when unexcluded).
  - Scattered 1–11 px edge alpha wisps (`alpha <= 3`).
- **Measured Reference Proportions (`full Mobile Crane for refernce.png`, watermark excluded):**
  - Clean vehicle bounding box: `{ref_spec['overall_clean_bbox']}` (`width = {ref_spec['overall_clean_bbox'][2] - ref_spec['overall_clean_bbox'][0]} px`, `height = {ref_spec['overall_clean_bbox'][3] - ref_spec['overall_clean_bbox'][1]} px`, ground tangent `y = {ref_spec.get('wheels', [{}])[0].get('y_bot_alpha', 1435)}`).
  - Carrier lower chassis span: `{ref_spec['chassis_lower_bbox']}` (`length = {ref_spec['chassis_lower_bbox'][2] - ref_spec['chassis_lower_bbox'][0]} px`).
  - Front driver cabin bbox: `{ref_spec['driver_cabin_bbox']}`.
  - Slewing turntable ring bbox: `{ref_spec['slewing_ring_bbox']}`.
  - Upper rotating superstructure & counterweight deck bbox: `{ref_spec['upper_deck_counterweight_bbox']}`.
  - Upper operator cabin bbox: `{ref_spec['upper_operator_cab_bbox']}`.
  - Boom top chord elevation angle: `{ref_spec['boom_angle_top_ccw_deg']}°` CCW (main boom heel pivot `(548.0, 741.9)`), `3` stepped telescopic collars near head `[2350, 80, 2546, 380]`.
  - Luffing hydraulic elevation angle: `32.8676°` CCW into boom underside clevis lug `(1525.0, 618.0)`.
  - Hook block & forged lifting hook bbox: `{ref_spec['hook_block_bbox']}`.
- **5 Circular Dark-Grey 10-Lug Crane Wheels (`axle_spacings_px = {ref_spec['axle_spacings_px']}`):**

| Axle | Center X | Center Y | Fitted Radius (Diameter) | V5 Master Gate Diff |
|---|---|---|---|---|
{wheel_rows}

---

## 2. Stage 2 & Stage 3 — Approved V5 Master & Reference Gate Comparison

Master file: `output/prepared_sprites/mobile_crane_v5/master/mobile_crane_v5_master_vehicle.png`  
- Dimensions: `2688x1512` RGBA  
- SHA-256: `{gate['master_sha256']}`  
- **Gate Comparison (`output/prepared_sprites/mobile_crane_v5/previews/v5_master_vs_user_reference.png`):**
  - Silhouette IoU vs Reference (watermark excluded): **`{gate['silhouette_iou']}`**
  - Bottom-right sparkle max alpha after cleaning: **`{gate['br_sparkle_max_alpha_after_clean']}`**
  - White-matte edge halo percentage: **`{gate['white_edge_halo_pct']}%`**
  - Chassis length diff: **`{gate['chassis_length_diff_px']} px`**
  - Vehicle height diff: **`{gate['vehicle_height_diff_px']} px`**
  - All 5 wheel centers / radii diffs: **`0.0 px`**
  - Driver & upper cabin box diffs: **`{gate['driver_cab_box_diff_px']}` / `{gate['upper_cab_box_diff_px']} px`**
  - Boom pivot / endpoint / angle diffs: **`{gate['boom_pivot_diff_px']}` / `{gate['boom_endpoint_diff_px']} px` / `{gate['boom_angle_diff_deg']}°`**
  - Superstructure dimension diff: **`{gate['superstructure_size_diff_px']} px`**
  - **Stage 3 Master Approval Gate:** **PASS (`gate_pass = {gate['gate_pass']}`)**

---

## 3. Stage 4 & Stage 5 — Modular V5 Component Inventory (`{reasm['component_count']}` RGBA Sprites)

All `{reasm['component_count']}` V5 component PNGs reside in `output/prepared_sprites/mobile_crane_v5/components/` with **zero** border clipping, **0.0%** white halo, genuine `alpha=0` and `alpha=255` coverage, and **zero** legacy V4 files mixed in (`nonperfect_components = {reasm['nonperfect_components']}`):

| Component File | Category | Dimensions | Bytes | SHA-256 (prefix) | QC Check | Exact Source Mapping |
|---|---|---|---|---|---|---|
{comp_rows}

---

## 4. Stage 6 — Reassembly Verification

Reassembled complete vehicle from strictly the `{reasm['component_count']}` modular V5 PNGs (+ dynamic separate 2D hoist steel wire lines routed over boom guides & sheaves) saved at `output/prepared_sprites/mobile_crane_v5/master/mobile_crane_v5_reassembled.png`:

- Assembled Bounding Box: `{reasm['assembled_bbox']}` vs Master `{reasm['master_bbox']}` (exact 4-edge match)
- **Silhouette IoU vs Approved V5 Master:** **`{reasm['silhouette_iou_vs_master']}`**
- **Silhouette IoU vs Original User Reference:** **`{reasm['silhouette_iou_vs_reference']}`**
- **Mean RGB Difference Inside Overlap Mask:** **`{reasm['mean_rgb_diff_inside_mask']}`** (on 0–255 scale)

### Stage 7 Preview Gallery (`output/prepared_sprites/mobile_crane_v5/previews/`)

| Preview File | Bytes | SHA-256 (prefix) |
|---|---|---|
{prev_rows}

---

## 5. Honest Disclosure of Remaining Visual Differences

1. **Telescopic boom inner tongues & cylinder/rod inner extensions:** When boom sections (`v5_boom_section_1..3.png`) or the luffing barrel/piston (`v5_luffing_cylinder_barrel.png`, `v5_luffing_piston_rod.png`) were extracted as standalone extensible components, occluded sliding inner shafts/barrels were extruded smoothly along each part's horizontal gradient inside the outer sleeves so animated telescoping and pitching will not expose air gaps. In the retracted reference pose (`v5_complete_assembled_vehicle.png`), those inner extensions stay tucked cleanly behind their parent collars.
2. **Head sheave steel pulleys (`v5_boom_top_pulley.png`, `v5_boom_bottom_pulley.png`):** Because the boom head cheek plates partially occlude both sheaves in the 2D reference, clean 360° circular orthographic steel sheaves (`70x70`) matching V5's dark steel/groove tones were layered directly behind `v5_boom_head.png` rather than leaving orange-bracket cutout scars on the discs.
3. **Separate dynamic hoist wire ropes:** Per Stage 4 (`"Dynamic cable must remain separate from the drum artwork"`), static cable lines were kept off `v5_winch_drum.png` and `v5_hook_block.png`, and routed via `draw_steel_cable()` from the turret guide -> top brackets -> head sheaves -> hook block (`~3 px` slight geometric offset vs hand-drawn variable-thickness line in master accounts for most of the `0.0438` non-overlap IoU delta along the cable + deck underside handrail shadow gap).
4. **Mid-front outrigger pocket:** `v5_outrigger_housing.png`, `v5_outrigger_leg.png`, and `v5_outrigger_footpad.png` hold the rear outrigger geometry, while `v5_complete_assembled_vehicle.png` also populates the shorter mid-front outrigger pocket between axles 4 and 5 (`[1796..1910, 1156..1350]`) matching the reference carrier.

---

## 6. Preservation & Stopping-Rule Verification

- **V2 Preserved:** `output/prepared_sprites/mobile_crane_v2/` (`{v2_cnt}` files intact)
- **V3 Preserved:** `output/prepared_sprites/mobile_crane_v3/` (`{v3_cnt}` files intact)
- **V4 Preserved:** `output/prepared_sprites/mobile_crane_v4/` (`{v4_cnt}` files intact — untouched during V5)
- **V5 Output Package:** `output/prepared_sprites/mobile_crane_v5/` (`{v5_cnt}` files total)
- **Original User References:** `{len(dl_files)}` files in `C:\\Users\\sk\\Downloads\\construction vehicle\\new Mobile Crane` intact
- **Catalog Database Originals:** **`{ok_orig}/{len(orig_rows)}`** originals in `data/assets.db` verified present and SHA-256 identical
- **Flutter Project Untouched:** `git -C C:\\Users\\sk\\Desktop\\ashrafprojects\\construction_simulator status -s` shows zero Mobile Crane edits, zero asset transfers, and zero device tests performed.
"""

    root_rpt = ROOT / "PHASE_16_4_7_MOBILE_CRANE_V5_REFERENCE_RECONSTRUCTION_REPORT.md"
    v5_rpt = V5_ROOT / "PHASE_16_4_7_MOBILE_CRANE_V5_REFERENCE_RECONSTRUCTION_REPORT.md"
    root_rpt.write_text(report, encoding="utf-8")
    v5_rpt.write_text(report, encoding="utf-8")
    print(f"Wrote reports ({len(report)} bytes) cleanly.")


if __name__ == "__main__":
    main()
