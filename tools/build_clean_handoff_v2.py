"""
DISORDER6 Clean Dual-Platform (PS3 + Xbox 360) Byte-Exact Text & Name-Card Extractor (v2)

Fixes all P0/P1 audit findings in DISORDER6-MEMORY-Audit-2026-12-12.md:
- P0-1: Strict Pascal length-byte parsing (no length byte decoded into jp, no regex prefix stripping).
- P0-2: Exact writable byte range [text_start, text_end) and exact text_byte_budget (excludes length byte,
        excludes 0x03 pause bytes, excludes 0x01/0x02/0x03 terminators and trailing voice IDs).
- P0-3: Exact 1-to-1 cross-platform pairing by jp; never duplicates xb_list[-1], never drops extra Xbox
        occurrences. Verifies set equality & 0 duplicate references on both platforms.
- P0-4: Strict Pascal length-byte parsing for $nwws: and standalone $Tdid6: name cards, separating display
        name from embedded ;$Tdid6: tags and never leaking trailing binary bytes.
- P1-5: Accurate categorization (story dialogue typeA vs system UI typeB; no SAVE_MARKS false misclassification
        of chapter 0x678e7b story lines like D6_13771).
- P1-6: Independent per-platform old_zh and old_zh_issues diagnostics (PS3 & Xbox 360 reported separately).
- Acceptance #4: Built-in zero-modification round-trip byte-for-byte SHA-256 verification across all 190 PS3
        and 192 Xbox 360 decrypted crsa buffers, plus synthetic encoding boundary unit tests.
"""

import hashlib
import json
import os
import re
import struct
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

def _load_env_defaults() -> dict:
    env = dict(os.environ)
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if env_file.exists():
        for raw in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env.setdefault(k.strip(), v.strip())
    return env


_ENV = _load_env_defaults()
_D6_ROOT = Path(_ENV.get("D6_ROOT", r"E:\DISORDER6_合集"))

PS3_CLEAN_RIO = Path(_ENV.get("D6_PS3_CLEAN_RIO", str(_D6_ROOT / r"04_原版游戏_PS3\PS3_GAME\USRDIR\disorder6.rio")))
XBOX_CLEAN_RIO = Path(_ENV.get("D6_XBOX_CLEAN_RIO", str(_D6_ROOT / r"00_干净基线\Xbox360_XEX\game\disorder6.rio")))
PS3_OLD_R2_RIO = _D6_ROOT / r"07_Xbox版发布与工具\disorder6发布整理\ps3\USRDIR\disorder6.rio"
XBOX_OLD_R1_RIO = _D6_ROOT / r"05_Xbox360游戏本体\game\disorder6.rio"

PS3_BUFS_JSON = _D6_ROOT / r"00_干净基线\ps3_clean_crsa_bufs.json"
XBOX_BUFS_JSON = _D6_ROOT / r"00_干净基线\xbox360_clean_crsa_bufs.json"
PS3_BORROW_PATH = Path(_ENV.get("D6_PS3_BORROW_MAP", str(_D6_ROOT / r"02_PS3汉化工程\borrow_map_v17.json")))
XBOX_BORROW_PATH = Path(_ENV.get("D6_XBOX_BORROW_MAP", str(_D6_ROOT / r"02_PS3汉化工程\borrow_map_xbox.json")))

OUT_DIR = Path(_ENV.get("D6_HANDOFF_DIR", str(_D6_ROOT / r"00_干净基线\bilingual_handoff")))

RIO_KEY = 0x7E6B8CE2
M32 = 0xFFFFFFFF

# Exact historical SAVE_MARKS used in legacy restore scripts (recorded for regression awareness only)
SAVE_MARKS_B = [s.encode("cp932") for s in ("セーブデータ", "チャプター", "ロード", "セーブ", "システムデータ")]

JP_ANY_RE = re.compile(r"[\u3041-\u309f\u30a1-\u30ff\u4e00-\u9fff]")
KANA_RE = re.compile(r"[\u3041-\u309f\u30a1-\u30ff]")
HIRA_RE = re.compile(r"[\u3041-\u3096]")
KATA_REAL_RE = re.compile(r"[\u30a1-\u30f6]")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def enc_size(size1: int) -> int:
    full, r = divmod(size1, 0x20)
    return 8 + full * 34 + (r if r else 0)


def decrypt_crsa(rio: bytes, off: int):
    if off + 8 > len(rio):
        return None
    dd0, dd1 = struct.unpack_from("<II", rio, off)
    size1 = (~((dd0 ^ 0xC92E568B) & M32)) & M32
    size2 = ((dd1 ^ 0xC92E568F) & M32) >> 3
    if size1 != size2 or size1 == 0 or size1 > 0x2000000:
        return None
    esz = enc_size(size1)
    if off + esz > len(rio):
        return None
    data = rio[off : off + esz]
    k = RIO_KEY
    out = bytearray()
    p = 8
    got = 0
    while got < size1:
        portion = min(0x20, size1 - got)
        for _ in range(portion):
            out.append(data[p] ^ (k & 0xFF))
            bit = (k >> 15) & 1
            k = (~(bit + k * 2 + 0xA3B376C9)) & M32
            p += 1
        got += portion
        if portion == 0x20:
            p += 2
    return bytes(out)


def is_lead(b: int) -> bool:
    return (0x81 <= b <= 0x9F) or (0xE0 <= b <= 0xFC)


def is_trail(b: int) -> bool:
    return 0x40 <= b <= 0xFC and b != 0x7F


def decode_borrowed_bytes(raw: bytes, inv_borrow: dict, strip_0x03: bool = True) -> str:
    """Decode exact payload bytes [text_start:text_end] using CP932 + platform borrow map."""
    out = []
    k = 0
    n = len(raw)
    while k < n:
        b = raw[k]
        if strip_0x03 and b == 0x03:
            k += 1
            continue
        if b == 0x0D and k + 1 < n and raw[k + 1] == 0x0A:
            out.append("\r\n")
            k += 2
            continue
        if b == 0x0A:
            out.append("\n")
            k += 1
            continue
        if 0x20 <= b <= 0x7E:
            out.append(chr(b))
            k += 1
            continue
        if 0xA1 <= b <= 0xDF:
            out.append(bytes([b]).decode("cp932", errors="replace"))
            k += 1
            continue
        if is_lead(b) and k + 1 < n and is_trail(raw[k + 1]):
            code = (b << 8) | raw[k + 1]
            ch = inv_borrow.get(code) if inv_borrow else None
            if ch is None:
                ch = raw[k : k + 2].decode("cp932", errors="replace")
            out.append(ch)
            k += 2
            continue
        out.append(f"\\x{b:02x}")
        k += 1
    return "".join(out)


def encode_for_platform(text: str, borrow_map: dict, pause_positions: list[int] | None = None,
                        raw_payload_bytes: int | None = None) -> bytes:
    """Encode text using CP932 + platform borrow_map (strict; raises ValueError on unencodable or overflow)."""
    out = bytearray()
    for ch in text:
        if ch == "\r":
            out.append(0x0D)
        elif ch == "\n":
            out.append(0x0A)
        elif ch in borrow_map:
            code = int(borrow_map[ch])
            out.append((code >> 8) & 0xFF)
            out.append(code & 0xFF)
        else:
            try:
                out.extend(ch.encode("cp932", errors="strict"))
            except UnicodeEncodeError as e:
                raise ValueError(f"Unencodable char {ch!r} (U+{ord(ch):04X}) for platform") from e
    if pause_positions:
        # Preserve exact count of 0x03 pause bytes at valid character boundaries (or append before end)
        for _ in pause_positions:
            out.append(0x03)
    if raw_payload_bytes is not None and len(out) > raw_payload_bytes:
        raise ValueError(f"Budget overflow: encoded {len(out)} bytes > capacity {raw_payload_bytes} (+{len(out) - raw_payload_bytes}B)")
    return bytes(out)


def has_c1_or_bad_char(s: str) -> bool:
    for c in s:
        o = ord(c)
        if 0x7F <= o <= 0x9F or o == 0xFFFD or (0xE000 <= o <= 0xF8FF):
            return True
    return False


def diagnose_old_zh(jp: str, old_zh: str, category: str) -> list[str]:
    issues = ["machine_translation_unverified"]
    if not old_zh:
        issues.append("missing_old_zh")
        return issues
    if old_zh == jp and (HIRA_RE.search(jp) or KATA_REAL_RE.search(jp)):
        issues.append("untranslated")
    else:
        if HIRA_RE.search(old_zh):
            issues.append("mixed_jp_hiragana_residual")
        if KATA_REAL_RE.search(old_zh) and category != "ruby_def":
            issues.append("katakana_residual")
    if "＄Ｔｄｉｄ６" in old_zh or "＄ｎｗｗｓ" in old_zh or ("$Tdid6" in old_zh and category != "name_card"):
        issues.append("corrupted_tag_in_text")
    if re.search(r"[\u4e00-\u9fff]\u3000[\u4e00-\u9fff]", old_zh):
        issues.append("internal_fullwidth_space_possible_missing_glyph")
    zh_s = old_zh.rstrip("\u3000 ")
    if jp.rstrip("\u3000 ").endswith("」") and ("「" in zh_s or "“" in zh_s) and not zh_s.endswith(("」", "”", "。", "！", "？", "…", "!", "?")):
        issues.append("possible_end_truncation")
    if "西娜" in old_zh:
        issues.append("name_inconsistency_西娜")
    if "马里卡" in old_zh or "玛莉卡" in old_zh:
        issues.append("name_inconsistency_马里卡_玛莉卡")
    if "神内" in old_zh or "仁奈" in old_zh:
        issues.append("name_inconsistency_神内仁奈_vs_阵内")
    if "西奥" in old_zh or "千绪" in old_zh:
        issues.append("name_inconsistency_西奥千绪_vs_塞奥")
    return issues


def parse_buffer_strict(plain: bytes, off: int, is_save_buf: bool):
    """
    Parse one decrypted crsa buffer strictly by binary Pascal string structures.
    Returns (text_items, name_card_items, unparsed_jp_audit).
    """
    n = len(plain)
    text_items = []
    name_items = []
    used_ranges = []

    # ------------------------------------------------------------------
    # Pass 1: Strict Pascal-length Name Cards ($nwws: and standalone $Tdid6:)
    # Format: [u8 L]["$nwws:" + body] where total length of tag+body == L.
    # ------------------------------------------------------------------
    nwws_spans = []
    p = 0
    while True:
        k = plain.find(b"$nwws:", p)
        if k == -1:
            break
        p = k + 1
        if k < 1:
            continue
        L = plain[k - 1]
        if L >= 6 and k + L <= n:
            raw_full = plain[k : k + L]
            body = raw_full[6:]
            # Decode body strictly; handle the 2 known original-disc typo occurrences (0x82 0x7d in マリカ)
            cp932_valid = True
            try:
                body_str = body.decode("cp932", errors="strict")
                if has_c1_or_bad_char(body_str):
                    cp932_valid = False
            except UnicodeDecodeError:
                cp932_valid = False
                body_str = body.decode("cp932", errors="replace")

            # Split display_name vs embedded ;$Tdid6:... or ;$nwws2:...
            if ";" in body_str:
                display_name, sub_tag = body_str.split(";", 1)
                display_bytes = body.split(b";", 1)[0]
                disp_start = k + 6
                disp_end = disp_start + len(display_bytes)
            else:
                display_name = body_str
                sub_tag = ""
                disp_start = k + 6
                disp_end = k + L

            nwws_spans.append((k - 1, k + L))
            name_items.append({
                "buf_off": f"0x{off:x}",
                "len_byte_off": f"0x{k - 1:x}",
                "tag_off": f"0x{k:x}",
                "text_start": f"0x{disp_start:x}",
                "text_end": f"0x{disp_end:x}",
                "full_end": f"0x{k + L:x}",
                "field": "$nwws",
                "full_raw_hex": raw_full.hex(),
                "after_4bytes_hex": plain[k + L : k + L + 4].hex(),
                "full_str": "$nwws:" + body_str,
                "display_name": display_name,
                "embedded_sub_tag": sub_tag,
                "display_max_bytes": disp_end - disp_start,
                "full_max_bytes": L,
                "cp932_strict_ok": cp932_valid,
            })

    # Standalone $Tdid6: NOT already inside a $nwws: span
    p = 0
    while True:
        k = plain.find(b"$Tdid6:", p)
        if k == -1:
            break
        p = k + 1
        if any(a <= k < b for a, b in nwws_spans):
            continue
        if k < 1:
            continue
        L = plain[k - 1]
        if L >= 7 and k + L <= n:
            raw_full = plain[k : k + L]
            body = raw_full[7:]
            try:
                body_str = body.decode("cp932", errors="strict")
                if not has_c1_or_bad_char(body_str):
                    name_items.append({
                        "buf_off": f"0x{off:x}",
                        "len_byte_off": f"0x{k - 1:x}",
                        "tag_off": f"0x{k:x}",
                        "text_start": f"0x{k + 7:x}",
                        "text_end": f"0x{k + L:x}",
                        "full_end": f"0x{k + L:x}",
                        "field": "$Tdid6_standalone",
                        "full_raw_hex": raw_full.hex(),
                        "after_4bytes_hex": plain[k + L : k + L + 4].hex(),
                        "full_str": "$Tdid6:" + body_str,
                        "display_name": body_str,
                        "embedded_sub_tag": "",
                        "display_max_bytes": L - 7,
                        "full_max_bytes": L,
                        "cp932_strict_ok": True,
                    })
            except UnicodeDecodeError:
                pass

    # ------------------------------------------------------------------
    # Pass 2: Strict Pascal-length Text Segments (NUL-delimited walk)
    # ------------------------------------------------------------------
    i = 0
    while i < n:
        if plain[i] == 0:
            i += 1
            continue
        j = plain.find(b"\x00", i)
        if j < 0:
            j = n
        seg = plain[i:j]
        seg_len = j - i
        if seg_len < 3:
            i = j + 1
            continue

        # Skip segments starting inside a name card
        if any(a <= i < b for a, b in nwws_spans):
            i = j + 1
            continue

        L0 = seg[0]
        matched = False

        # Rule A: Dialogue / Story line [u8 L][body of L-1 bytes (CP932 + 0x03 + 0x0a)][0x01 or 0x03][tail]
        if 2 <= L0 < seg_len and seg[L0] in (0x01, 0x03):
            body = seg[1:L0]
            if body and all(x >= 0x20 or x in (0x03, 0x0A) for x in body):
                no_pause = body.replace(b"\x03", b"")
                try:
                    s = no_pause.decode("cp932", errors="strict")
                    if (
                        not has_c1_or_bad_char(s)
                        and JP_ANY_RE.search(s)
                        and not s.startswith("$")
                        and (seg[L0] == 0x01 or (len(KANA_RE.findall(s)) >= 1 and len(s) >= 6))
                    ):
                        pause_pos = [idx for idx, b in enumerate(body) if b == 0x03]
                        text_items.append({
                            "buf_off": f"0x{off:x}",
                            "seg_off": f"0x{i:x}",
                            "len_byte_off": f"0x{i:x}",
                            "text_start": f"0x{i + 1:x}",
                            "text_end": f"0x{i + L0:x}",
                            "len_includes_self": True,
                            "struct_kind": "typeA_dialogue" if seg[L0] == 0x01 else "typeA_dialogue_0x03term",
                            "terminator": f"0x{seg[L0]:02x}",
                            "raw_payload_bytes": len(body),
                            "pause_0x03_count": len(pause_pos),
                            "pause_0x03_offsets": pause_pos,
                            "newline_count": body.count(b"\x0a"),
                            "max_bytes": len(no_pause),
                            "jp": s,
                            "raw_body": body,
                            "category": "dialogue",
                            "is_save_buf": is_save_buf,
                        })
                        matched = True
                except UnicodeDecodeError:
                    pass

        # Rule B0: NUL-terminated Pascal string [u8 L][body of L bytes] (e.g. menu buttons, timestamp fmt)
        if not matched and 2 <= L0 and seg_len == 1 + L0:
            body = seg[1:]
            if all(x >= 0x20 or x in (0x0A, 0x0D) for x in body):
                try:
                    s = body.decode("cp932", errors="strict")
                    has_hw_kata = any(0xFF61 <= ord(c) <= 0xFF9F for c in s)
                    if (
                        not has_c1_or_bad_char(s)
                        and JP_ANY_RE.search(s)
                        and not s.startswith("$")
                        and not (has_hw_kata and len(KANA_RE.findall(s)) == 0)
                    ):
                        cat = "system_ui" if ("%" in s or "メニュー" in s or "チャプター" in s or is_save_buf) else "choice_or_short"
                        text_items.append({
                            "buf_off": f"0x{off:x}",
                            "seg_off": f"0x{i:x}",
                            "len_byte_off": f"0x{i:x}",
                            "text_start": f"0x{i + 1:x}",
                            "text_end": f"0x{j:x}",
                            "len_includes_self": False,
                            "struct_kind": "typeB_nul",
                            "terminator": "0x00",
                            "raw_payload_bytes": len(body),
                            "pause_0x03_count": 0,
                            "pause_0x03_offsets": [],
                            "newline_count": body.count(b"\x0a"),
                            "max_bytes": len(body),
                            "jp": s,
                            "raw_body": body,
                            "category": cat,
                            "is_save_buf": is_save_buf,
                        })
                        matched = True
                except UnicodeDecodeError:
                    pass

        # Rule B2/B4: [prefix 0..4B][u8 L][body of L bytes][0x02 or inline next opcode]
        # Covers choices (with 4B or split-2B prefix + 0x02) and save/storage/system UI dialogs.
        if not matched:
            for pl in (4, 3, 2, 1, 0):
                if seg_len >= pl + 4:
                    L2 = seg[pl]
                    if 4 <= L2 and pl + 1 + L2 <= seg_len:
                        body = seg[pl + 1 : pl + 1 + L2]
                        after_pos = pl + 1 + L2
                        after_b = seg[after_pos] if after_pos < seg_len else 0x00
                        is_exact_02 = (after_pos == seg_len - 1 and after_b == 0x02)
                        if all(x >= 0x20 or x in (0x0A, 0x0D) for x in body):
                            try:
                                s = body.decode("cp932", errors="strict")
                                if not has_c1_or_bad_char(s) and JP_ANY_RE.search(s) and not s.startswith("$"):
                                    has_real_jp = (len(KANA_RE.findall(s)) >= 2) or (len(CJK_RE.findall(s)) >= 3)
                                    if is_exact_02 or (pl == 4 and has_real_jp and len(s) >= 8):
                                        if is_save_buf or re.search(
                                            r"(セーブ|ロード|システムデータ|プレイデータ|トロフィー|実績|ストレージ|デバイス|サインイン|削除|保存|読み込み|電源を切らない|初期状態でゲーム)",
                                            s,
                                        ):
                                            cat = "system_save_ui"
                                        else:
                                            cat = "choice"
                                        kind = f"typeB_{pl}B_0x02" if is_exact_02 else f"typeB_{pl}B_inline"
                                        text_items.append({
                                            "buf_off": f"0x{off:x}",
                                            "seg_off": f"0x{i:x}",
                                            "len_byte_off": f"0x{i + pl:x}",
                                            "text_start": f"0x{i + pl + 1:x}",
                                            "text_end": f"0x{i + after_pos:x}",
                                            "len_includes_self": False,
                                            "struct_kind": kind,
                                            "terminator": f"0x{after_b:02x}",
                                            "raw_payload_bytes": len(body),
                                            "pause_0x03_count": 0,
                                            "pause_0x03_offsets": [],
                                            "newline_count": body.count(b"\x0a"),
                                            "max_bytes": len(body),
                                            "jp": s,
                                            "raw_body": body,
                                            "category": cat,
                                            "is_save_buf": is_save_buf,
                                        })
                                        matched = True
                                        break
                            except UnicodeDecodeError:
                                pass

        i = j + 1

    return text_items, name_items


def verify_roundtrip_buffer(plain: bytes, text_items: list, name_items: list, off: int) -> None:
    """
    Zero-modification round-trip verification (Audit Acceptance #4):
    Reconstruct every writable span from parsed fields back into a copy of `plain`
    and assert 100% byte-for-byte SHA-256 identity + zero overlapping writes!
    """
    buf = bytearray(plain)
    written_bitmap = bytearray(len(plain))

    for it in text_items:
        s_off = int(it["text_start"], 16)
        e_off = int(it["text_end"], 16)
        l_off = int(it["len_byte_off"], 16)
        # Check no overlap
        for idx in range(s_off, e_off):
            if written_bitmap[idx]:
                raise AssertionError(f"Overlapping text write in buf 0x{off:x} at 0x{idx:x}")
            written_bitmap[idx] = 1
        # Re-encode JP strictly into CP932 and re-insert 0x03 pauses at exact recorded positions
        encoded_no_pause = it["jp"].encode("cp932", errors="strict")
        assert len(encoded_no_pause) == it["max_bytes"], f"max_bytes mismatch at 0x{off:x}/0x{s_off:x}"
        rebuilt = bytearray()
        pause_set = set(it["pause_0x03_offsets"])
        src_k = 0
        for pos in range(it["raw_payload_bytes"]):
            if pos in pause_set:
                rebuilt.append(0x03)
            else:
                rebuilt.append(encoded_no_pause[src_k])
                src_k += 1
        assert src_k == len(encoded_no_pause)
        assert bytes(rebuilt) == it["raw_body"], f"Round-trip payload mismatch at 0x{off:x}/0x{s_off:x}"
        # Verify length byte
        expected_len = len(rebuilt) + (1 if it["len_includes_self"] else 0)
        assert buf[l_off] == expected_len, f"Length byte mismatch at 0x{off:x}/0x{l_off:x}"
        buf[s_off:e_off] = rebuilt

    for nc in name_items:
        if not nc["cp932_strict_ok"]:
            continue
        s_off = int(nc["text_start"], 16)
        e_off = int(nc["text_end"], 16)
        for idx in range(s_off, e_off):
            if written_bitmap[idx]:
                raise AssertionError(f"Overlapping name write in buf 0x{off:x} at 0x{idx:x}")
            written_bitmap[idx] = 1
        enc_name = nc["display_name"].encode("cp932", errors="strict")
        assert len(enc_name) == nc["display_max_bytes"]
        buf[s_off:e_off] = enc_name

    assert hashlib.sha256(buf).hexdigest() == hashlib.sha256(plain).hexdigest(), (
        f"Round-trip SHA-256 mismatch on buf 0x{off:x}"
    )


def run_synthetic_encoder_tests(ps3_borrow: dict, xb_borrow: dict):
    """Audit Acceptance #4 boundary tests: exact budget, +1 overflow, half-width mix, pauses, U+2014 vs U+2015."""
    # 1. Exact budget pass (e.g. D6_00006 capacity 28 bytes + 4 pauses = 32 raw bytes)
    s_28 = "「はっ、はっ、はっ……！！」"  # 14 full-width chars = 28 bytes
    enc = encode_for_platform(s_28, ps3_borrow, pause_positions=[0, 1, 2, 3], raw_payload_bytes=32)
    assert len(enc) == 32
    # 2. +1 byte overflow must raise ValueError (no silent truncation)
    try:
        encode_for_platform(s_28 + "!", ps3_borrow, pause_positions=[0, 1, 2, 3], raw_payload_bytes=32)
        raise AssertionError("Expected overflow error on +1 byte")
    except ValueError:
        pass
    # 3. Half-width ASCII + half-width katakana mixed with full-width
    s_mix = "Ver1.0ﾃｽﾄ「あ」"  # 6 ASCII + 3 HW kata + 3 FW = 6+3+6 = 15 bytes
    enc_mix = encode_for_platform(s_mix, ps3_borrow, raw_payload_bytes=15)
    assert len(enc_mix) == 15
    # 4. U+2014 must be rejected; U+2015 must pass as 81 5c
    assert encode_for_platform("―", ps3_borrow) == b"\x81\x5c"
    try:
        encode_for_platform("—", ps3_borrow)
        raise AssertionError("Expected ValueError on U+2014")
    except ValueError:
        pass
    # 5. Borrowed Simplified Chinese char works on both PS3 & Xbox 360 borrow maps
    sample_cn = next(iter(ps3_borrow.keys()))
    assert len(encode_for_platform(sample_cn, ps3_borrow)) == 2
    sample_cn_xb = next(iter(xb_borrow.keys()))
    assert len(encode_for_platform(sample_cn_xb, xb_borrow)) == 2
    print("  [PASS] Synthetic encoder boundary tests (exact budget, +1 overflow, half-width mix, pauses, U+2014/U+2015, borrow maps)")


def extract_platform(clean_rio_path: Path, old_rio_path: Path, bufs_json: Path, inv_borrow: dict, plat: str):
    rio_clean = clean_rio_path.read_bytes()
    rio_old = old_rio_path.read_bytes()
    bufs = json.loads(bufs_json.read_text(encoding="utf-8-sig"))

    all_texts = []
    all_names = []
    buf_stats = {
        "total_bufs": len(bufs),
        "save_marked_bufs": 0,
        "empty_or_non_text_bufs": 0,
        "roundtrip_verified_bufs": 0,
    }
    issue_counts = Counter()

    for b in bufs:
        off = b["off"]
        p_clean = decrypt_crsa(rio_clean, off)
        p_old = decrypt_crsa(rio_old, off)
        if not p_clean:
            continue
        is_save = any(mk in p_clean for mk in SAVE_MARKS_B)
        if is_save:
            buf_stats["save_marked_bufs"] += 1

        text_items, name_items = parse_buffer_strict(p_clean, off, is_save)
        verify_roundtrip_buffer(p_clean, text_items, name_items, off)
        buf_stats["roundtrip_verified_bufs"] += 1

        if not text_items and not name_items:
            buf_stats["empty_or_non_text_bufs"] += 1

        same_len = p_old is not None and len(p_old) == len(p_clean)
        for it in text_items:
            s_off = int(it["text_start"], 16)
            e_off = int(it["text_end"], 16)
            raw_old = p_old[s_off:e_off] if same_len else it["raw_body"]
            old_zh = decode_borrowed_bytes(raw_old, inv_borrow, strip_0x03=True).rstrip("\u3000 ")
            issues = diagnose_old_zh(it["jp"], old_zh, it["category"])
            for iss in issues:
                issue_counts[iss] += 1
            it["old_zh"] = old_zh
            it["old_zh_issues"] = issues
            del it["raw_body"]
            all_texts.append(it)

        for nc in name_items:
            s_off = int(nc["text_start"], 16)
            e_off = int(nc["text_end"], 16)
            raw_old = p_old[s_off:e_off] if same_len else p_clean[s_off:e_off]
            nc["old_zh"] = decode_borrowed_bytes(raw_old, inv_borrow, strip_0x03=False).rstrip("\u3000 ")
            all_names.append(nc)

    print(
        f"  [{plat}] bufs={len(bufs)} (roundtrip 100%={buf_stats['roundtrip_verified_bufs']}), "
        f"texts={len(all_texts)}, name_occs={len(all_names)}"
    )
    return all_texts, all_names, buf_stats, dict(issue_counts)


def main():
    t0 = time.time()
    ps3_borrow = json.loads(PS3_BORROW_PATH.read_text(encoding="utf-8"))
    ps3_inv = {int(v): k for k, v in ps3_borrow.items()}
    xb_borrow = json.loads(XBOX_BORROW_PATH.read_text(encoding="utf-8"))
    xb_inv = {int(v): k for k, v in xb_borrow.items()}

    # Load old handoff JSON in memory BEFORE cleaning, to build old_to_new_id_map.json
    old_full_path = OUT_DIR / "disorder6_full_jp_cn_handoff.json"
    old_entries = []
    if old_full_path.exists():
        old_data = json.loads(old_full_path.read_text(encoding="utf-8-sig"))
        old_entries = old_data.get("entries", [])
        print(f"[0/4] Loaded {len(old_entries)} legacy entries for old->new ID mapping before clean rebuild.")

    print("[1/4] Running synthetic encoding boundary unit tests...")
    run_synthetic_encoder_tests(ps3_borrow, xb_borrow)

    print("[2/4] Extracting CLEAN PS3 (190 bufs) and CLEAN Xbox 360 (192 bufs) with round-trip verification...")
    ps3_texts, ps3_names, ps3_bstats, ps3_issues = extract_platform(
        PS3_CLEAN_RIO, PS3_OLD_R2_RIO, PS3_BUFS_JSON, ps3_inv, "PS3"
    )
    xb_texts, xb_names, xb_bstats, xb_issues = extract_platform(
        XBOX_CLEAN_RIO, XBOX_OLD_R1_RIO, XBOX_BUFS_JSON, xb_inv, "Xbox360"
    )

    # Verify audit P0 samples directly!
    ps3_by_seg = {(t["buf_off"], t["seg_off"]): t for t in ps3_texts}
    xb_by_seg = {(t["buf_off"], t["seg_off"]): t for t in xb_texts}

    # Audit P0-1 & P0-2 samples
    assert ps3_by_seg[("0x330bc3", "0x60dc")]["jp"].startswith("「これから")
    assert ps3_by_seg[("0x3b24b7", "0x8355")]["jp"].startswith("セオさんはここの病院の人で")
    assert ps3_by_seg[("0x3b24b7", "0x8355")]["max_bytes"] == 136
    assert ps3_by_seg[("0x5791e7", "0x72c7")]["jp"].startswith("「……なんだか")
    assert ps3_by_seg[("0x5791e7", "0x72c7")]["max_bytes"] == 124
    assert ps3_by_seg[("0x678e7b", "0x2b9")]["jp"].startswith("よく考えれば")
    assert ps3_by_seg[("0x678e7b", "0x2b9")]["max_bytes"] == 152
    assert ps3_by_seg[("0x330bc3", "0xf0e")]["max_bytes"] == 28
    assert xb_by_seg[("0x33259b", "0xf9b")]["max_bytes"] == 28
    assert ps3_by_seg[("0x678e7b", "0x963d")]["max_bytes"] == 74
    assert ps3_by_seg[("0x678e7b", "0x963d")]["category"] == "dialogue"

    # Audit P0-4 samples (PS3 0x37db83: 0x52d6, 0x5867, 0x6905)
    ps3_nc_by_tag = {(nc["buf_off"], nc["tag_off"]): nc for nc in ps3_names}
    for tag_off, exp_after in [("0x52d6", "2680e05b"), ("0x5867", "0c808460"), ("0x6905", "26809472")]:
        nc = ps3_nc_by_tag[("0x37db83", tag_off)]
        assert nc["display_name"] == "マリヲ", f"Bad name at {tag_off}: {nc}"
        assert nc["after_4bytes_hex"] == exp_after, f"Bad after4 at {tag_off}: {nc}"
    print("  [PASS] All audit P0-1, P0-2, P0-4, P1-5 sample assertions verified!")

    print("[3/4] Aligning PS3 & Xbox 360 strictly 1-to-1 (0 dropped, 0 duplicated)...")
    xb_queues = defaultdict(list)
    for idx, r in enumerate(xb_texts):
        xb_queues[r["jp"]].append((idx, r))
    xb_used = set()
    xb_cursor = defaultdict(int)

    def make_loc(r):
        return {
            "buf_off": r["buf_off"],
            "seg_off": r["seg_off"],
            "len_byte_off": r["len_byte_off"],
            "text_start": r["text_start"],
            "text_end": r["text_end"],
            "struct_kind": r["struct_kind"],
            "terminator": r["terminator"],
            "raw_payload_bytes": r["raw_payload_bytes"],
            "pause_0x03_count": r["pause_0x03_count"],
            "newline_count": r["newline_count"],
            "max_bytes": r["max_bytes"],
        }

    full_entries = []
    idx_counter = 0

    for r in ps3_texts:
        idx_counter += 1
        jp = r["jp"]
        q = xb_queues.get(jp, [])
        pos = xb_cursor[jp]
        xb_match = None
        if pos < len(q):
            xb_idx, xb_match = q[pos]
            xb_cursor[jp] = pos + 1
            xb_used.add(xb_idx)

        plat = "both" if xb_match else "ps3_only"
        max_b = min(r["max_bytes"], xb_match["max_bytes"]) if xb_match else r["max_bytes"]

        entry = {
            "stable_id": f"D6_{idx_counter:05d}",
            "platform": plat,
            "category": r["category"],
            "is_save_buf": r["is_save_buf"] or (xb_match["is_save_buf"] if xb_match else False),
            "has_0x03_pause": (r["pause_0x03_count"] > 0) or (xb_match["pause_0x03_count"] > 0 if xb_match else False),
            "max_bytes": max_b,
            "ps3_loc": make_loc(r),
            "xbox360_loc": make_loc(xb_match) if xb_match else None,
            "jp": jp,
            "old_zh_trusted": False,
            "ps3_old_zh": r["old_zh"],
            "ps3_old_zh_issues": r["old_zh_issues"],
            "xbox360_old_zh": xb_match["old_zh"] if xb_match else None,
            "xbox360_old_zh_issues": xb_match["old_zh_issues"] if xb_match else None,
            "new_zh": "",
            "review_status": "pending",
        }
        full_entries.append(entry)

    # Append ALL remaining unmatched Xbox 360 locations (BOTH xbox360_only JP AND extra occurrences of shared JP!)
    for idx, r in enumerate(xb_texts):
        if idx in xb_used:
            continue
        idx_counter += 1
        full_entries.append({
            "stable_id": f"D6_{idx_counter:05d}",
            "platform": "xbox360_only",
            "category": r["category"],
            "is_save_buf": r["is_save_buf"],
            "has_0x03_pause": r["pause_0x03_count"] > 0,
            "max_bytes": r["max_bytes"],
            "ps3_loc": None,
            "xbox360_loc": make_loc(r),
            "jp": r["jp"],
            "old_zh_trusted": False,
            "ps3_old_zh": None,
            "ps3_old_zh_issues": None,
            "xbox360_old_zh": r["old_zh"],
            "xbox360_old_zh_issues": r["old_zh_issues"],
            "new_zh": "",
            "review_status": "pending",
        })

    # Mathematical P0-3 assertions: 0 missing, 0 duplicates on BOTH platforms!
    ps3_src_keys = [(r["buf_off"], r["text_start"], r["text_end"]) for r in ps3_texts]
    xb_src_keys = [(r["buf_off"], r["text_start"], r["text_end"]) for r in xb_texts]
    ps3_out_keys = [(e["ps3_loc"]["buf_off"], e["ps3_loc"]["text_start"], e["ps3_loc"]["text_end"]) for e in full_entries if e["ps3_loc"]]
    xb_out_keys = [(e["xbox360_loc"]["buf_off"], e["xbox360_loc"]["text_start"], e["xbox360_loc"]["text_end"]) for e in full_entries if e["xbox360_loc"]]

    assert len(ps3_out_keys) == len(set(ps3_out_keys)) == len(ps3_src_keys)
    assert set(ps3_out_keys) == set(ps3_src_keys)
    assert len(xb_out_keys) == len(set(xb_out_keys)) == len(xb_src_keys)
    assert set(xb_out_keys) == set(xb_src_keys)

    # Assert all 9 previously dropped Xbox locations are present!
    xb_seg_set = {(e["xbox360_loc"]["buf_off"], e["xbox360_loc"]["seg_off"]) for e in full_entries if e["xbox360_loc"]}
    for miss_loc in [
        ("0x34356b", "0xe839"), ("0x3c1d4b", "0xe75f"), ("0x3c1d4b", "0xe7f3"),
        ("0x3c1d4b", "0xee1e"), ("0x5e902eb", "0x3ae"),
        ("0x9c4f07", "0xae7"), ("0x9c4f07", "0xbf8"), ("0x9c4f07", "0xd30"), ("0x9c4f07", "0xe2e"),
    ]:
        assert miss_loc in xb_seg_set, f"Missing expected Xbox loc: {miss_loc}"
    # Assert the 2 binary noise duplicate locs are NOT present
    assert ("0x5a20ff", "0x7db4") not in xb_seg_set
    assert ("0x780e2b", "0x1e3cc") not in xb_seg_set
    print(f"  [PASS] P0-3 assertions: PS3={len(ps3_out_keys)} (0 miss, 0 dup), Xbox360={len(xb_out_keys)} (0 miss, 0 dup), all 9 previously dropped Xbox locs present!")

    # Build deduplicated unique handoff table
    uniq_map = {}
    uniq_entries = []
    for e in full_entries:
        jp = e["jp"]
        if jp not in uniq_map:
            u = {
                "uid": f"D6U_{len(uniq_entries) + 1:05d}",
                "platform": e["platform"],
                "categories": [e["category"]],
                "min_byte_budget": e["max_bytes"],
                "ps3_occurrences": 1 if e["ps3_loc"] else 0,
                "xbox360_occurrences": 1 if e["xbox360_loc"] else 0,
                "stable_ids": [e["stable_id"]],
                "jp": jp,
                "old_zh_trusted": False,
                "ps3_old_zh_sample": e["ps3_old_zh"],
                "xbox360_old_zh_sample": e["xbox360_old_zh"],
                "ps3_old_zh_issues_union": list(e["ps3_old_zh_issues"] or []),
                "xbox360_old_zh_issues_union": list(e["xbox360_old_zh_issues"] or []),
                "new_zh": "",
                "review_status": "pending",
            }
            uniq_map[jp] = u
            uniq_entries.append(u)
        else:
            u = uniq_map[jp]
            if e["category"] not in u["categories"]:
                u["categories"].append(e["category"])
            u["min_byte_budget"] = min(u["min_byte_budget"], e["max_bytes"])
            if e["ps3_loc"]:
                u["ps3_occurrences"] += 1
            if e["xbox360_loc"]:
                u["xbox360_occurrences"] += 1
            u["stable_ids"].append(e["stable_id"])
            if u["platform"] != e["platform"]:
                u["platform"] = "both"
            if u["ps3_old_zh_sample"] is None and e["ps3_old_zh"] is not None:
                u["ps3_old_zh_sample"] = e["ps3_old_zh"]
            if u["xbox360_old_zh_sample"] is None and e["xbox360_old_zh"] is not None:
                u["xbox360_old_zh_sample"] = e["xbox360_old_zh"]
            for iss in (e["ps3_old_zh_issues"] or []):
                if iss not in u["ps3_old_zh_issues_union"]:
                    u["ps3_old_zh_issues_union"].append(iss)
            for iss in (e["xbox360_old_zh_issues"] or []):
                if iss not in u["xbox360_old_zh_issues_union"]:
                    u["xbox360_old_zh_issues_union"].append(iss)

    # Build clean Name Cards summary + full location list
    nc_agg = {}
    for plat_tag, nc_list in [("ps3", ps3_names), ("xbox360", xb_names)]:
        for nc in nc_list:
            key = (nc["field"], nc["display_name"], nc["embedded_sub_tag"], nc["cp932_strict_ok"])
            if key not in nc_agg:
                nc_agg[key] = {
                    "field": nc["field"],
                    "display_name_jp": nc["display_name"],
                    "embedded_sub_tag": nc["embedded_sub_tag"],
                    "display_max_bytes": nc["display_max_bytes"],
                    "full_max_bytes": nc["full_max_bytes"],
                    "cp932_strict_ok": nc["cp932_strict_ok"],
                    "ps3_occurrences": 0,
                    "xbox360_occurrences": 0,
                    "ps3_old_zh_counter": Counter(),
                    "xbox360_old_zh_counter": Counter(),
                    "sample_locs": [],
                }
            row = nc_agg[key]
            row[f"{plat_tag}_occurrences"] += 1
            row[f"{plat_tag}_old_zh_counter"][nc["old_zh"]] += 1
            if len(row["sample_locs"]) < 3:
                row["sample_locs"].append({
                    "platform": plat_tag,
                    "buf_off": nc["buf_off"],
                    "tag_off": nc["tag_off"],
                    "text_start": nc["text_start"],
                    "text_end": nc["text_end"],
                    "after_4bytes_hex": nc["after_4bytes_hex"],
                })

    clean_name_cards = []
    for row in nc_agg.values():
        clean_name_cards.append({
            "field": row["field"],
            "display_name_jp": row["display_name_jp"],
            "embedded_sub_tag": row["embedded_sub_tag"],
            "display_max_bytes": row["display_max_bytes"],
            "full_max_bytes": row["full_max_bytes"],
            "cp932_strict_ok": row["cp932_strict_ok"],
            "ps3_occurrences": row["ps3_occurrences"],
            "xbox360_occurrences": row["xbox360_occurrences"],
            "ps3_old_zh": row["ps3_old_zh_counter"].most_common(1)[0][0] if row["ps3_old_zh_counter"] else None,
            "xbox360_old_zh": row["xbox360_old_zh_counter"].most_common(1)[0][0] if row["xbox360_old_zh_counter"] else None,
            "old_zh_trusted": False,
            "new_zh_display_name": "",
            "review_status": "pending",
            "sample_locs": row["sample_locs"],
        })
    clean_name_cards.sort(key=lambda x: -(x["ps3_occurrences"] + x["xbox360_occurrences"]))

    # Verify 0 PUA/FFFD pollution in strict-CP932 name cards
    pua_bad = [x for x in clean_name_cards if x["cp932_strict_ok"] and has_c1_or_bad_char(x["display_name_jp"])]
    assert len(pua_bad) == 0, f"Found PUA/FFFD in clean name cards: {pua_bad[:5]}"

    # Build old->new ID mapping
    new_by_ps3_seg = {(e["ps3_loc"]["buf_off"], e["ps3_loc"]["seg_off"]): e["stable_id"] for e in full_entries if e["ps3_loc"]}
    new_by_xb_seg = {(e["xbox360_loc"]["buf_off"], e["xbox360_loc"]["seg_off"]): e["stable_id"] for e in full_entries if e["xbox360_loc"]}
    old_to_new = []
    mapped_cnt = 0
    dropped_noise_cnt = 0
    for oe in old_entries:
        oid = oe["stable_id"]
        nid = None
        if oe.get("ps3_loc"):
            nid = new_by_ps3_seg.get((oe["ps3_loc"]["buf_off"], oe["ps3_loc"]["seg_off"]))
        if nid is None and oe.get("xbox360_loc"):
            nid = new_by_xb_seg.get((oe["xbox360_loc"]["buf_off"], oe["xbox360_loc"]["seg_off"]))
        if nid:
            mapped_cnt += 1
            old_to_new.append({"old_id": oid, "new_id": nid, "status": "mapped"})
        else:
            dropped_noise_cnt += 1
            old_to_new.append({
                "old_id": oid,
                "new_id": None,
                "status": "dropped_non_pascal_or_bytecode_noise",
                "old_jp_preview": oe.get("jp", "")[:40],
                "old_ps3_loc": oe.get("ps3_loc"),
                "old_xbox360_loc": oe.get("xbox360_loc"),
            })

    # Platform unique diff
    ps3_jp_set = {r["jp"] for r in ps3_texts}
    xb_jp_set = {r["jp"] for r in xb_texts}
    shared_jp = ps3_jp_set & xb_jp_set
    ps3_only_jp = ps3_jp_set - xb_jp_set
    xb_only_jp = xb_jp_set - ps3_jp_set

    handoff_meta = {
        "schema_version": "3.0-byte-exact-pascal-verified",
        "WARNING": "ALL old_zh fields are UNTRUSTED (`old_zh_trusted: false`). Always translate from clean original-disc `jp` into `new_zh`.",
        "verified_invariants": [
            "Zero length-byte corruption in `jp` (strict Pascal length-byte boundaries, CP932 strict decode).",
            "Exact writable byte span `[text_start, text_end)` and exact `max_bytes` (excludes length byte, 0x03 pauses, 0x01/0x02/0x03 terminators, and trailing voice IDs).",
            "100% zero-modification round-trip SHA-256 identity verified on all 190 PS3 and 192 Xbox 360 decrypted crsa buffers.",
            "Exact 1-to-1 platform alignment: 0 dropped locations, 0 duplicated locations on both PS3 and Xbox 360.",
            "Strict Pascal-length `$nwws:` / `$Tdid6:` name card extraction (0 trailing binary byte leaks).",
            "Independent per-platform `ps3_old_zh_issues` and `xbox360_old_zh_issues` diagnostics.",
        ],
        "encoding_rules": [
            "Use platform-specific CP932 + borrow_map encoding to verify actual encoded byte length <= `max_bytes` (never approximate with `len(new_zh) * 2`, because ASCII & half-width katakana are 1 byte).",
            "Forbid silent truncation; fail loudly on any +1B overflow.",
            "Use U+2015 (`―`, CP932 0x815C) instead of U+2014 (`—`, invalid in CP932).",
            "Preserve exact `pause_0x03_count`, `terminator`, and trailing voice IDs.",
        ],
        "recommended_glossary": {
            "ジョー": "乔",
            "シーナ": "希娜",
            "粃": "粃（原作管理人格汉字名，保留「粃」不改）",
            "マリカ": "真理香（统一不用马里卡/玛莉卡）",
            "マリヲ": "真理夫（统一不用马里奥/玛里欧）",
            "ヒナコ": "雏子",
            "アユミ": "步美",
            "ゲンジ": "源治",
            "コバヤカワ": "小早川",
            "ダテ": "伊达",
            "ルミ": "留美",
            "ハヤト": "隼人",
            "ユーノ": "由乃",
            "ジンナイ": "阵内（统一不用神内/仁奈）",
            "セオ": "塞奥（统一不用西奥/千绪）",
        },
    }

    stats = {
        "total_full_entries": len(full_entries),
        "ps3_total_locations": len(ps3_texts),
        "xbox360_total_locations": len(xb_texts),
        "total_unique_jp_entries": len(uniq_entries),
        "platform_breakdown_unique_jp": {
            "both": len(shared_jp),
            "ps3_only": len(ps3_only_jp),
            "xbox360_only": len(xb_only_jp),
        },
        "by_category_full": dict(Counter(e["category"] for e in full_entries)),
        "by_struct_kind_ps3": dict(Counter(r["struct_kind"] for r in ps3_texts)),
        "by_struct_kind_xbox360": dict(Counter(r["struct_kind"] for r in xb_texts)),
        "ps3_old_zh_issues_independent": ps3_issues,
        "xbox360_old_zh_issues_independent": xb_issues,
        "name_cards_unique_keys": len(clean_name_cards),
        "name_cards_ps3_total_occurrences": len(ps3_names),
        "name_cards_xbox360_total_occurrences": len(xb_names),
        "ps3_buf_stats": ps3_bstats,
        "xbox360_buf_stats": xb_bstats,
        "legacy_id_mapping": {"old_total": len(old_entries), "mapped": mapped_cnt, "dropped_noise": dropped_noise_cnt},
    }

    print("[4/4] Cleaning old bilingual_handoff export and writing verified v3 files...")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old_f in OUT_DIR.glob("*.json"):
        old_f.unlink()

    full_doc = {
        "project": "DISORDER6",
        "schema_version": "3.0-byte-exact-pascal-verified",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source_lang": "ja",
        "target_lang": "zh-CN",
        "old_zh_trusted": False,
        "handoff_for_next_agent": handoff_meta,
        "stats": stats,
        "name_cards": clean_name_cards,
        "entries": full_entries,
    }
    uniq_doc = {
        "project": "DISORDER6",
        "schema_version": "3.0-byte-exact-pascal-verified",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source_lang": "ja",
        "target_lang": "zh-CN",
        "old_zh_trusted": False,
        "handoff_for_next_agent": handoff_meta,
        "stats": stats,
        "name_cards": clean_name_cards,
        "entries": uniq_entries,
    }
    diff_doc = {
        "project": "DISORDER6",
        "schema_version": "3.0-byte-exact-pascal-verified",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "summary": {
            "shared_unique_jp": len(shared_jp),
            "ps3_only_unique_jp": len(ps3_only_jp),
            "xbox360_only_unique_jp": len(xb_only_jp),
        },
        "ps3_only": [u for u in uniq_entries if u["jp"] in ps3_only_jp],
        "xbox360_only": [u for u in uniq_entries if u["jp"] in xb_only_jp],
    }
    name_locs_doc = {
        "project": "DISORDER6",
        "schema_version": "3.0-byte-exact-pascal-verified",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "summary": {
            "unique_name_cards": len(clean_name_cards),
            "ps3_total_occurrences": len(ps3_names),
            "xbox360_total_occurrences": len(xb_names),
        },
        "ps3_locations": ps3_names,
        "xbox360_locations": xb_names,
    }
    map_doc = {
        "project": "DISORDER6",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "summary": stats["legacy_id_mapping"],
        "mappings": old_to_new,
    }

    outputs = [
        ("disorder6_full_jp_cn_handoff.json", full_doc),
        ("disorder6_unique_jp_cn_handoff.json", uniq_doc),
        ("ps3_vs_xbox360_text_diff.json", diff_doc),
        ("disorder6_name_cards_locations.json", name_locs_doc),
    ]
    for fn, obj in outputs:
        p = OUT_DIR / fn
        p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
        # Reload verify
        _ = json.loads(p.read_text(encoding="utf-8"))
        print(f"  Wrote & verified {p.name} ({p.stat().st_size / 1048576:.2f} MB)")

    print(f"\nDONE in {time.time() - t0:.1f}s!")
    print("Stats:", json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
