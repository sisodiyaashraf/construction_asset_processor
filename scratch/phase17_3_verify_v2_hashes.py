import hashlib
import json
from pathlib import Path

r = Path(r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\environment_assets_v2")
m = json.loads((r / "metadata" / "v2_sha256_integrity_manifest.json").read_text(encoding="utf-8"))["files"]
ok = sum(hashlib.sha256((r / f["rel_path"]).read_bytes()).hexdigest() == f["sha256"] for f in m)
print(f"V2_PNG_MATCH {ok} / {len(m)}")
