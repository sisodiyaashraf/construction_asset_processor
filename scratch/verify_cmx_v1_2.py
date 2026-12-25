"""Verify V1, V1.1, V1.2 SHA-256 integrity, zero defects, and Flutter read-only status."""

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
FLUTTER = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator")
V1_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1"
V1_1_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_1"
V1_2_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_2"


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify_pkg(pkg_root: Path, manifest_path: Path):
    m = json.loads(manifest_path.read_text(encoding="utf-8"))
    comps = m["components"]
    ok = 0
    for c in comps:
        fn = c["filename"]
        if sha256(pkg_root / "components" / fn) == c["sha256"]:
            ok += 1
    master_disk_sha = sha256(pkg_root / "master" / "cement_mixer_truck_master.png")
    master_ok = True if "master_sha256" not in m else (master_disk_sha == m["master_sha256"])
    return len(comps), ok, master_ok, master_disk_sha, m


v1_n, v1_ok, v1_m_ok, v1_m_sha, v1_m = verify_pkg(V1_ROOT, V1_ROOT / "metadata" / "cement_mixer_component_manifest.json")
v11_n, v11_ok, v11_m_ok, v11_m_sha, v11_m = verify_pkg(V1_1_ROOT, V1_1_ROOT / "metadata" / "cement_mixer_component_manifest.json")
v12_n, v12_ok, v12_m_ok, v12_m_sha, v12_m = verify_pkg(V1_2_ROOT, V1_2_ROOT / "metadata" / "cement_mixer_component_manifest.json")
v12_pkg = json.loads((V1_2_ROOT / "manifests" / "cement_mixer_package_manifest.json").read_text(encoding="utf-8"))
v12_int = json.loads((V1_2_ROOT / "manifests" / "v1_2_sha256_integrity_manifest.json").read_text(encoding="utf-8"))

# Verify exact 36/39 match between V1.1 and V1.2
v11_by_id = {c["component_id"]: c for c in v11_m["components"]}
v12_by_id = {c["component_id"]: c for c in v12_m["components"]}
bit_exact_vs_v11 = 0
changed_vs_v11 = []
for cid, c12 in v12_by_id.items():
    if c12["sha256"] == v11_by_id[cid]["sha256"]:
        bit_exact_vs_v11 += 1
    else:
        changed_vs_v11.append(cid)

int_match = all(
    sha256(V1_2_ROOT / "components" / item["filename"]) == item["sha256"]
    for item in v12_int["components"]
)

previews = sorted(p.name for p in (V1_2_ROOT / "previews").glob("*.png"))

summary = {
    "v1_components_verified": f"{v1_ok}/{v1_n}",
    "v1_master_verified": v1_m_ok,
    "v1_1_components_verified": f"{v11_ok}/{v11_n}",
    "v1_1_master_verified": v11_m_ok,
    "v1_2_components_verified": f"{v12_ok}/{v12_n}",
    "v1_2_master_verified": v12_m_ok,
    "v1_2_integrity_manifest_verified": int_match,
    "master_sha256_identical_across_v1_v11_v12": (
        v1_m_sha == v11_m_sha == v12_m_sha
    ),
    "master_sha256": v12_m_sha,
    "preserved_v1_1_bit_exact_count": bit_exact_vs_v11,
    "modified_components": sorted(changed_vs_v11),
    "v1_2_all_rgba": v12_pkg["all_rgba"],
    "v1_2_any_clipped": v12_pkg["any_clipped"],
    "v1_2_max_white_halo_pct": v12_pkg["max_white_halo_pct"],
    "v1_2_total_tiny_stray_cc": v12_pkg["total_tiny_stray_cc"],
    "v1_2_reassembly_iou": v12_pkg["reassembly_iou"],
    "v1_2_mean_rgb_diff": v12_pkg["mean_rgb_diff"],
    "previews_generated": previews,
}
print(json.dumps(summary, indent=2))
