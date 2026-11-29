import json

with open("reports/validation/child_assets_audit.json") as f:
    data = json.load(f)

for aid, info in data.items():
    fname = info["filename"]
    tot = info["actual_count"]
    ready_cnt = sum(1 for c in info["children"] if c["verdict"] == "GAME_READY")
    review_cnt = sum(1 for c in info["children"] if c["verdict"] == "NEEDS_REVIEW")
    halo_cnt = sum(1 for c in info["children"] if c["white_halo"])
    cutoff_cnt = sum(1 for c in info["children"] if c["cut_off_edges"])
    print(f"\n================ PARENT ASSET #{aid}: {fname} ================")
    print(f"Total Children: {tot} | Expected: {info['expected_count']}")
    print(f"Summary: GAME_READY={ready_cnt}, NEEDS_REVIEW={review_cnt}, White Halo={halo_cnt}, Cut-off Edges={cutoff_cnt}")
    print(f"{'Item':<8} | {'Size':<12} | {'Alpha':<6} | {'White Halo':<12} | {'Cut-off':<8} | {'Verdict':<12} | {'Conf':<6}")
    print("-" * 75)
    for c in info["children"]:
        print(f"Item {c['index']:<3} | {c['size']:<12} | {str(c['has_alpha']):<6} | {str(c['white_halo']):<12} | {str(c['cut_off_edges']):<8} | {c['verdict']:<12} | {c['confidence']:.1f}%")
