"""Phase 17.1.2 Strict Read-Only Visual & Integrity Audit Helper.

Reads cement_mixer_truck_v1/ and cement_mixer_truck_v1_1/ strictly read-only;
saves audit contact sheets and V1 vs V1.1 comparisons strictly into scratch/phase17_1_2_audit/.
"""

import hashlib
import json
import math
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1"
V2_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_1"
FLUTTER_ROOT = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator")
AUDIT_DIR = ROOT / "scratch" / "phase17_1_2_audit"
AUDIT_DIR.mkdir(parents=True, exist_ok=True)


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def fit_to_bg(rgba: np.ndarray, bg=(30, 35, 44)) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    return np.clip(a * rgba[:, :, :3].astype(np.float32) + (1.0 - a) * np.array(bg, np.float32), 0, 255).astype(np.uint8)


def main():
    m1 = json.loads((V1_ROOT / "metadata" / "cement_mixer_component_manifest.json").read_text(encoding="utf-8"))
    m2 = json.loads((V2_ROOT / "metadata" / "cement_mixer_component_manifest.json").read_text(encoding="utf-8"))
    p1 = json.loads((V1_ROOT / "manifests" / "cement_mixer_package_manifest.json").read_text(encoding="utf-8"))
    p2 = json.loads((V2_ROOT / "manifests" / "cement_mixer_package_manifest.json").read_text(encoding="utf-8"))

    # 1. Verify every component & master hash on disk
    v1_comp_ok = sum(1 for c in m1["components"] if sha256_file(V1_ROOT / "components" / c["filename"]) == c["sha256"])
    v2_comp_ok = sum(1 for c in m2["components"] if sha256_file(V2_ROOT / "components" / c["filename"]) == c["sha256"])
    v1_m_sha = sha256_file(V1_ROOT / "master" / "cement_mixer_truck_master.png")
    v2_m_sha = sha256_file(V2_ROOT / "master" / "cement_mixer_truck_master.png")

    fl_git = subprocess.run(["git", "-C", str(FLUTTER_ROOT), "status", "--porcelain"], capture_output=True, text=True, check=False).stdout.strip()

    # Check any alpha holes (interior completely alpha==0 inside solid-ish components? Report cc + min alpha diagnostics)
    # 2. Render 39-component V1.1 contact sheet (high legibility)
    entries = m2["components"]
    cols = 5
    rows = math.ceil(len(entries) / cols)
    cw_cell, ch_cell = 380, 280
    sheet = np.full((56 + rows * ch_cell, cols * cw_cell, 3), (24, 28, 36), dtype=np.uint8)
    ims = Image.fromarray(sheet)
    ds = ImageDraw.Draw(ims)
    ds.text((16, 14), f"V1.1 COMPLETE 39-COMPONENT SHEET | ANY_CLIPPED={p2['any_clipped']} | MAX_HALO={p2['max_white_halo_pct']}% | TINY_CC={p2['total_tiny_stray_cc']}", fill=(255, 220, 120))
    for idx, e in enumerate(entries):
        sp = np.array(Image.open(V2_ROOT / "components" / e["filename"]).convert("RGBA"))
        r_i, c_i = divmod(idx, cols)
        x0, y0 = c_i * cw_cell, 56 + r_i * ch_cell
        aw, ah = cw_cell - 20, ch_cell - 52
        fac = min(aw / max(1, sp.shape[1]), ah / max(1, sp.shape[0]), 2.0)
        nw, nh = max(1, int(round(sp.shape[1] * fac))), max(1, int(round(sp.shape[0] * fac)))
        sp_r = np.array(Image.fromarray(sp).resize((nw, nh), Image.Resampling.NEAREST if fac > 1.2 else Image.Resampling.LANCZOS))
        vis = fit_to_bg(sp_r, (34, 40, 50))
        ims.paste(Image.fromarray(vis), (x0 + (cw_cell - nw) // 2, y0 + 8 + (ah - nh) // 2))
        col_bd = (90, 200, 130) if not e.get("v1_preserved_unchanged") else (70, 82, 100)
        ds.rectangle([x0 + 2, y0 + 2, x0 + cw_cell - 3, y0 + ch_cell - 3], outline=col_bd, width=2 if not e.get("v1_preserved_unchanged") else 1)
        tag = "REPAIRED" if not e.get("v1_preserved_unchanged") else "V1-EXACT"
        ds.text((x0 + 8, y0 + ch_cell - 36), f"{idx+1:02d}. {e['component_id']} [{tag}]", fill=(150, 255, 170) if tag == "REPAIRED" else (210, 225, 245))
        ds.text((x0 + 8, y0 + ch_cell - 20), f"{e['width']}x{e['height']} | cc={e['cc_count']} tiny={e['tiny_stray_cc']} | halo={e['white_halo_pct']}%", fill=(180, 195, 215))
    ims.save(str(AUDIT_DIR / "audit_39_components_v1_1.png"))

    # 3. Section 5: V1 vs V1.1 Side-by-Side Comparison Sheet (Master+Assembled, Chute Extended, Chute Retracted, Drum Collar/Support, Hopper/Ladder)
    pairs = [
        ("Master vs Assembled (V1)", V1_ROOT / "previews/12_master_vs_assembled_comparison.png", "Master vs Assembled (V1.1)", V2_ROOT / "previews/12_master_vs_assembled_comparison.png"),
        ("Chute Extended Pose (V1)", V1_ROOT / "previews/07_discharge_chute_extended.png", "Chute Extended Pose (V1.1)", V2_ROOT / "previews/07_discharge_chute_extended.png"),
        ("Chute Retracted Pose (V1)", V1_ROOT / "previews/06_discharge_chute_retracted.png", "Chute Retracted Pose (V1.1)", V2_ROOT / "previews/06_discharge_chute_retracted.png"),
        ("Drum & Rear Support (V1)", V1_ROOT / "previews/04_mixing_drum_and_support_structure.png", "Drum & Rear Support (V1.1)", V2_ROOT / "previews/04_mixing_drum_and_support_structure.png"),
        ("Rear Hopper & Ladder (V1)", V1_ROOT / "previews/05_rear_loading_hopper_and_ladder.png", "Rear Hopper & Ladder (V1.1)", V2_ROOT / "previews/05_rear_loading_hopper_and_ladder.png"),
    ]
    cw_p, ch_p = 760, 560
    comp = np.full((50 + len(pairs) * (ch_p + 44), cw_p * 2 + 60, 3), (20, 24, 32), dtype=np.uint8)
    imc = Image.fromarray(comp)
    dc = ImageDraw.Draw(imc)
    dc.text((20, 14), "PHASE 17.1.2 - V1 (LEFT) VS V1.1 (RIGHT) DIRECT VISUAL COMPARISON", fill=(255, 220, 120))
    for i, (t1, p1_img, t2, p2_img) in enumerate(pairs):
        y0 = 50 + i * (ch_p + 44)
        for j, (t_str, path_i) in enumerate([(t1, p1_img), (t2, p2_img)]):
            x0 = 20 + j * (cw_p + 20)
            arr_i = Image.open(path_i).convert("RGB")
            fac = min((cw_p - 12) / arr_i.width, (ch_p - 36) / arr_i.height)
            nw, nh = max(1, int(arr_i.width * fac)), max(1, int(arr_i.height * fac))
            sm = arr_i.resize((nw, nh), Image.Resampling.LANCZOS)
            imc.paste(sm, (x0 + (cw_p - nw) // 2, y0 + 28 + (ch_p - 36 - nh) // 2))
            dc.rectangle([x0, y0, x0 + cw_p, y0 + ch_p], outline=(240, 110, 110) if j == 0 else (110, 235, 145), width=2)
            dc.text((x0 + 10, y0 + 6), t_str, fill=(255, 165, 165) if j == 0 else (150, 255, 175))
    imc.save(str(AUDIT_DIR / "audit_v1_vs_v1_1_side_by_side.png"))

    # 4. Ultra-close zoom of Chute Articulation (06, 07b, 07) focused right on chute mouth + swivel + piston!
    z_imgs = []
    for lbl_z, fname_z in [("06 RETRACTED (0 deg)", "06_discharge_chute_retracted.png"), ("07b INTERMEDIATE (90 deg / +1.5 deg)", "07b_discharge_chute_intermediate.png"), ("07 EXTENDED (180 deg / +3.0 deg)", "07_discharge_chute_extended.png")]:
        im_z = Image.open(V2_ROOT / "previews" / fname_z).convert("RGB").crop((40, 360, 560, 740))
        z_imgs.append((lbl_z, im_z.resize((780, 570), Image.Resampling.NEAREST)))
    zp = Image.new("RGB", (780 * 3 + 40, 620), (20, 24, 32))
    dz = ImageDraw.Draw(zp)
    for k, (lz, iz) in enumerate(z_imgs):
        zp.paste(iz, (10 + k * 790, 42))
        dz.text((14 + k * 790, 14), lz, fill=(255, 225, 140))
    zp.save(str(AUDIT_DIR / "audit_chute_3_poses_zoom.png"))

    summary = {
        "v1_components_verified": f"{v1_comp_ok}/{len(m1['components'])}",
        "v1_1_components_verified": f"{v2_comp_ok}/{len(m2['components'])}",
        "master_sha256_match": v1_m_sha == v2_m_sha,
        "master_sha256": v2_m_sha,
        "v1_pkg_manifest": p1,
        "v1_1_pkg_manifest": p2,
        "flutter_git_status": fl_git,
        "audit_files": [
            str(AUDIT_DIR / "audit_39_components_v1_1.png"),
            str(AUDIT_DIR / "audit_v1_vs_v1_1_side_by_side.png"),
            str(AUDIT_DIR / "audit_chute_3_poses_zoom.png"),
        ],
    }
    (AUDIT_DIR / "audit_integrity_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
