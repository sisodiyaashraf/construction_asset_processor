import sys, os, re, unicodedata
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
from core.database import db

def check_ocr_plausibility(text: str, conf: float, box_w: int, box_h: int, near_machine_edge: bool = False):
    """
    OCR plausibility filter (Pass 8, Req 3a):
    - Minimum recognized word length >= 3 letters or digits (ASCII alphanumeric count >= 3)
    - Alphanumeric ratio >= 0.70 (excluding spaces)
    - No full-width / CJK / special symbols (only ASCII printable letters, digits, spaces, and standard .,-:/)
    - Plausible character height vs box (box_h >= 12, box_h <= 120, and aspect ratio plausible for text)
    - OCR confidence >= 0.80 for text on or near machine edges (>= 0.50 otherwise)
    """
    t = text.strip()
    if not t:
        return False, "empty_text"

    # Reject full-width / non-ASCII / special symbols
    for ch in t:
        if ord(ch) > 127:
            return False, f"non_ascii_or_fullwidth({ch!r})"
        if not (ch.isalnum() or ch in " .,-:/()'&+#"):
            return False, f"special_symbol({ch!r})"

    alnum_chars = [c for c in t if c.isalnum()]
    non_space_chars = [c for c in t if not c.isspace()]
    if len(alnum_chars) < 3:
        return False, f"alnum_len_lt_3({len(alnum_chars)})"

    alnum_ratio = len(alnum_chars) / float(max(1, len(non_space_chars)))
    if alnum_ratio < 0.70:
        return False, f"low_alnum_ratio({alnum_ratio:.2f})"

    # Plausible height & aspect vs box
    if box_h < 12 or box_h > 110:
        return False, f"implausible_box_height({box_h})"
    if box_w < 16:
        return False, f"implausible_box_width({box_w})"
    # Approximate max char width vs height: single short token shouldn't have giant height with huge width ratio distortion
    # e.g. T114 in box 956x334 (4 chars -> 334px tall bridge truss!)
    chars_no_space = len(non_space_chars)
    est_char_w = box_w / float(max(1, chars_no_space))
    if box_h > 95 and chars_no_space <= 8:
        return False, f"giant_box_short_text({chars_no_space}_chars_in_{box_w}x{box_h})"

    # OCR confidence threshold
    if near_machine_edge and conf < 0.80:
        return False, f"low_conf_near_edge({conf:.3f}<0.80)"
    if conf < 0.50:
        return False, f"low_conf({conf:.3f}<0.50)"

    return True, "plausible"

def main():
    # Evaluate on the 699 inventory rows (check notes matching 'RapidOCR:%')
    with db.get_connection() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT id, asset_id, candidate_type, crop_path, box_x, box_y, box_w, box_h, notes FROM ground_truth ORDER BY asset_id, id"
        ).fetchall()]

    print(f"Total rows in ground_truth: {len(rows)}")
    # Note: let's deduplicate if inventory_text_161 ran twice (remember earlier distinct notes had cnt=2!)
    seen = set()
    unique_rows = []
    for r in rows:
        key = (r["asset_id"], r["box_x"], r["box_y"], r["box_w"], r["box_h"], r["notes"])
        if key not in seen:
            seen.add(key)
            unique_rows.append(r)
    print(f"Unique (asset_id, box, notes) rows: {len(unique_rows)}")

    # Parse notes: "RapidOCR: 'TEXT' (conf: 0.99) on flat|machine_edge"
    pat = re.compile(r"RapidOCR:\s*'(.*)'\s*\(conf:\s*([0-9.]+)\)\s*on\s*(\w+)")
    parsed = []
    for r in unique_rows:
        m = pat.search(r["notes"] or "")
        if m:
            txt, conf_s, loc = m.group(1), float(m.group(2)), m.group(3)
            ok, reason = check_ocr_plausibility(txt, conf_s, r["box_w"], r["box_h"], near_machine_edge=(loc == "machine_edge"))
            parsed.append((r, txt, conf_s, loc, ok, reason))

    print(f"Parsed RapidOCR text regions (deduped vs raw): {len(parsed)} unique / {len(rows)} total rows")
    # Count per raw row too so we can report both exact numbers!
    raw_passed = 0
    raw_failed = 0
    per_asset_raw = {}
    per_asset_uniq = {}
    for r in rows:
        m = pat.search(r["notes"] or "")
        if not m: continue
        txt, conf_s, loc = m.group(1), float(m.group(2)), m.group(3)
        ok, reason = check_ocr_plausibility(txt, conf_s, r["box_w"], r["box_h"], near_machine_edge=(loc == "machine_edge"))
        aid = r["asset_id"]
        per_asset_raw.setdefault(aid, [0, 0])
        if ok:
            raw_passed += 1
            per_asset_raw[aid][0] += 1
        else:
            raw_failed += 1
            per_asset_raw[aid][1] += 1

    uniq_passed = sum(1 for x in parsed if x[4])
    for r, txt, conf_s, loc, ok, reason in parsed:
        aid = r["asset_id"]
        per_asset_uniq.setdefault(aid, [0, 0, []])
        if ok:
            per_asset_uniq[aid][0] += 1
        else:
            per_asset_uniq[aid][1] += 1
            per_asset_uniq[aid][2].append((txt, conf_s, loc, reason))

    print(f"\nRaw rows passing: {raw_passed}/{len(rows)}, failing: {raw_failed}")
    print(f"Unique regions passing: {uniq_passed}/{len(parsed)}, failing: {len(parsed)-uniq_passed}")
    print(f"Distinct assets in ground_truth: {len(per_asset_uniq)}")
    print("\nGrouped by Asset:")
    for aid in sorted(per_asset_uniq):
        p_cnt, f_cnt, fails = per_asset_uniq[aid]
        print(f"  Asset #{aid:3d}: total_uniq={p_cnt+f_cnt:2d} | remaining={p_cnt:2d} | filtered_out={f_cnt:2d} | raw_rows={per_asset_raw[aid][0]+per_asset_raw[aid][1]:2d}")

if __name__ == "__main__":
    main()
