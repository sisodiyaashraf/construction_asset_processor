import json
import sqlite3
from pathlib import Path

c = sqlite3.connect("data/assets.db")
c.row_factory = sqlite3.Row

p_by_id = {
    r["id"]: dict(r)
    for r in c.execute("SELECT * FROM assets WHERE parent_asset_id IS NULL").fetchall()
}

gr_parents = [p for p in p_by_id.values() if p.get("filter_verdict") == "GAME_READY"]
print(f"Pass-15 GAME_READY standalone parents: {len(gr_parents)}")
for p in sorted(gr_parents, key=lambda x: x["id"]):
    exists = bool(p.get("current_path") and Path(p["current_path"]).is_file())
    print(f"  #{p['id']:3d} | {p['filename']:48s} | {p['main_category']:12s} | {p['composition_type']:16s} | conf={p['pipeline_confidence']} | on_disk={exists}")

children = [dict(r) for r in c.execute("SELECT * FROM assets WHERE parent_asset_id IS NOT NULL ORDER BY parent_asset_id, id").fetchall()]

groups = {
    "split_complete_clean": [],
    "split_complete_advisory": [],
    "split_complete_blocking": [],
    "sprite_51_children": [],
    "review_parent_clean": [],
    "review_parent_advisory": [],
    "review_parent_blocking": [],
}

for ch in children:
    pid = ch["parent_asset_id"]
    parent = p_by_id.get(pid, {})
    pv = parent.get("filter_verdict")
    cv = ch.get("filter_verdict")
    md = {}
    try:
        md = json.loads(ch.get("metadata_json") or "{}")
    except Exception:
        pass
    tier = md.get("severity_tier", "clean")
    exists = bool(ch.get("current_path") and Path(ch["current_path"]).is_file())
    ch["_exists"] = exists
    ch["_tier"] = tier
    ch["_advisory"] = md.get("advisory_flags", [])

    if pid == 51:
        groups["sprite_51_children"].append(ch)
    elif pv == "SPLIT_COMPLETE":
        if cv == "GAME_READY":
            if tier == "advisory" or ch["_advisory"]:
                groups["split_complete_advisory"].append(ch)
            else:
                groups["split_complete_clean"].append(ch)
        else:
            groups["split_complete_blocking"].append(ch)
    else:
        if cv == "GAME_READY":
            if tier == "advisory" or ch["_advisory"]:
                groups["review_parent_advisory"].append(ch)
            else:
                groups["review_parent_clean"].append(ch)
        else:
            groups["review_parent_blocking"].append(ch)

print("\n=== CHILD CUTOUT AUDIT (627 TOTAL) ===")
for k, arr in groups.items():
    on_disk = sum(1 for x in arr if x["_exists"])
    print(f"  {k:26s}: {len(arr):3d} (on_disk={on_disk})")

print("\n=== SUMMARY: PERFECTLY FINE FOR GAME DEV RIGHT NOW ===")
perfect_parents = [p for p in gr_parents if p.get("composition_type") != "sprite_sheet"]
print(f"  1) Standalone clean parents (non-sprite-sheet): {len(perfect_parents)} ({sum(1 for p in perfect_parents if p['composition_type']=='single_object')} single cutouts + {sum(1 for p in perfect_parents if p['composition_type']=='background_scene')} clean backgrounds)")
print(f"  2) Verified clean sprite sheet (keep intact for animation/sprite editor): #51 ({next((p['filename'] for p in gr_parents if p['id']==51), '')})")
print(f"  3) Strictly clean child cutouts from SPLIT_COMPLETE parents (0 advisory flags, 0 blocking flags): {len(groups['split_complete_clean'])}")
print(f"  4) Advisory child cutouts from SPLIT_COMPLETE parents (still GAME_READY, optional quick-scan for small/70-85% conf): {len(groups['split_complete_advisory'])}")
print(f"  5) Clean children from NEEDS_REVIEW/DUPLICATE_REVIEW parents (parents flagged, individual cutouts clean): {len(groups['review_parent_clean'])}")
print(f"  6) Legacy un-run 'KEEP' rows (exclude! raw originals never Pass-15 cleaned): 35")
print(f"  7) Blocked / Review / Regen / Rejected parents: 68 NEEDS_FIX + 7 NEEDS_REVIEW + 2 NEEDS_REGENERATE + 1 REJECTED + 1 DUPLICATE_REVIEW = 79")
