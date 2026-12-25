"""Verify cement_mixer_truck_v1_1 integrity, V1 preservation, source/Flutter read-only status."""

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1"
V2_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_1"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    v1_comp = json.loads((V1_ROOT / "metadata" / "cement_mixer_component_manifest.json").read_text(encoding="utf-8"))["components"]
    v2_comp = json.loads((V2_ROOT / "metadata" / "cement_mixer_component_manifest.json").read_text(encoding="utf-8"))["components"]
    v2_pkg = json.loads((V2_ROOT / "manifests" / "cement_mixer_package_manifest.json").read_text(encoding="utf-8"))

    v1_intact = all(sha256_file(V1_ROOT / "components" / c["filename"]) == c["sha256"] for c in v1_comp)
    v2_intact = all(sha256_file(V2_ROOT / "components" / c["filename"]) == c["sha256"] for c in v2_comp)
    m_sha_v1 = sha256_file(V1_ROOT / "master" / "cement_mixer_truck_master.png")
    m_sha_v2 = sha256_file(V2_ROOT / "master" / "cement_mixer_truck_master.png")

    m1 = {c["component_id"]: c for c in v1_comp}
    repaired_rows = []
    preserved_rows = []
    for c in v2_comp:
        o = m1[c["component_id"]]
        if c["sha256"] == o["sha256"]:
            preserved_rows.append(c["component_id"])
        else:
            repaired_rows.append({
                "id": c["component_id"],
                "v1_size": f"{o['width']}x{o['height']}",
                "v2_size": f"{c['width']}x{c['height']}",
                "v1_cc": o["cc_count"],
                "v1_tiny": o["tiny_stray_cc"],
                "v2_cc": c["cc_count"],
                "v2_tiny": c["tiny_stray_cc"],
                "v1_sha256": o["sha256"],
                "v2_sha256": c["sha256"],
            })

    fl_git = subprocess.run(
        ["git", "-C", r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator", "status", "--porcelain"],
        capture_output=True, text=True, check=False
    ).stdout.strip()

    out = {
        "v1_39_components_intact": v1_intact,
        "v2_39_components_intact": v2_intact,
        "master_bit_exact": m_sha_v1 == m_sha_v2,
        "master_sha256": m_sha_v2,
        "preserved_bit_exact_count": len(preserved_rows),
        "repaired_count": len(repaired_rows),
        "repaired_details": repaired_rows,
        "v2_package_manifest": v2_pkg,
        "flutter_git_status_porcelain": fl_git,
    }
    (V2_ROOT / "manifests" / "v1_1_verification_audit.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
