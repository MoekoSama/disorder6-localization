import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_clean_handoff_v2 as v2

OUT = v2.OUT_DIR
full_doc = json.loads((OUT / "disorder6_full_jp_cn_handoff.json").read_text(encoding="utf-8"))
uniq_doc = json.loads((OUT / "disorder6_unique_jp_cn_handoff.json").read_text(encoding="utf-8"))
diff_doc = json.loads((OUT / "ps3_vs_xbox360_text_diff.json").read_text(encoding="utf-8"))

# 1. Run EXACT audit report §1 & §2 independent check on BOTH PS3 and Xbox 360
for plat, rio_p, loc_key in [
    ("PS3", v2.PS3_CLEAN_RIO, "ps3_loc"),
    ("Xbox360", v2.XBOX_CLEAN_RIO, "xbox360_loc"),
]:
    rio = rio_p.read_bytes()
    cache = {}
    matched_rule = 0
    text_mismatch = 0
    budget_overrun = 0
    budget_under = 0
    locs_seen = []

    for e in full_doc["entries"]:
        loc = e.get(loc_key)
        if not loc:
            continue
        bo = int(loc["buf_off"], 16)
        so = int(loc["seg_off"], 16)
        locs_seen.append((loc["buf_off"], loc["text_start"], loc["text_end"]))
        if bo not in cache:
            cache[bo] = v2.decrypt_crsa(rio, bo)
        plain = cache[bo]
        seg = plain[so:].split(b"\x00", 1)[0]
        prefix, term, tail = seg.partition(b"\x01")
        if not term or not prefix or prefix[0] != len(prefix):
            continue
        payload = prefix[1:].replace(b"\x03", b"")
        if any(b < 0x20 and b != 0x0A for b in payload):
            continue
        try:
            source = payload.decode("cp932", errors="strict")
        except UnicodeDecodeError:
            continue
        matched_rule += 1
        if e["jp"] != source:
            text_mismatch += 1
        if loc["max_bytes"] > len(payload):
            budget_overrun += 1
        elif loc["max_bytes"] < len(payload):
            budget_under += 1

    print(
        f"[AUDIT CHECK {plat}] total_locs={len(locs_seen)}, unique_locs={len(set(locs_seen))}, "
        f"strict_len1_checked={matched_rule}, text_mismatch={text_mismatch}, "
        f"budget_overrun={budget_overrun}, budget_under={budget_under}"
    )

# 2. Print all 14 PS3-only and 10 Xbox360-only unique JP strings
print("\nPS3-only unique JP:", len(diff_doc["ps3_only"]))
for x in diff_doc["ps3_only"]:
    print("  PS3:", repr(x["jp"][:65]))
print("\nXbox360-only unique JP:", len(diff_doc["xbox360_only"]))
for x in diff_doc["xbox360_only"]:
    print("  XB :", repr(x["jp"][:65]))

# 3. Check Name Cards PUA/FFFD count
ncs = full_doc["name_cards"]
bad_nc = [x for x in ncs if v2.has_c1_or_bad_char(x["display_name_jp"])]
print(f"\nName cards: total_unique={len(ncs)}, pua_or_fffd_in_display_name={len(bad_nc)}, non_strict_cp932={sum(1 for x in ncs if not x['cp932_strict_ok'])}")
for x in ncs:
    if not x["cp932_strict_ok"]:
        print("  orig-disc typo name card:", x["display_name_jp"], x["embedded_sub_tag"], x["sample_locs"])

# 4. Verify CAC7Ti manifests exact 16-bit word accounting
for plat in ["ps3", "xbox360"]:
    cm = json.loads(Path(rf"E:\DISORDER6_合集\00_干净基线\media_export\{plat}\images\cac7ti_manifest.json").read_text(encoding="utf-8"))
    rem_dist = sorted(Counter(x["rem_bytes"] for x in cm).items())
    w_exact = sum(1 for x in cm if x.get("word16_exact"))
    print(f"\n[CAC7Ti {plat}] frames={len(cm)}, word16_exact={w_exact}, rem_bytes_dist={rem_dist}")
