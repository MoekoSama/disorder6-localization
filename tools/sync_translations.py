"""
Bidirectional sync and validation tool for DISORDER6 chunked Git translations.

Commands:
  split     Split local bilingual_handoff/disorder6_unique_jp_cn_handoff.json into 500-entry chunks
            under translations/chunks/, plus name_cards.json, glossary.json, and platform diff.
  validate  Validate chunk integrity (counts, unique uid/jp, U+2014 check, and strict CP932+borrow
            byte-budget check for any populated new_zh).
  merge     Merge new_zh and review_status from translations/chunks/ + name_cards.json back into
            local D6_HANDOFF_DIR JSONs (disorder6_unique_jp_cn_handoff.json & full handoff JSON).
  status    Print overall and per-chunk translation progress.
"""

import hashlib
import json
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parent.parent
TRANS_DIR = REPO_ROOT / "translations"
CHUNKS_DIR = TRANS_DIR / "chunks"
CHUNK_SIZE = 500


def load_env() -> dict[str, str]:
    env = dict(os.environ)
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        for raw in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env.setdefault(k.strip(), v.strip())
    return env


def get_handoff_dir(env: dict[str, str]) -> Path:
    if "D6_HANDOFF_DIR" in env:
        return Path(env["D6_HANDOFF_DIR"])
    root = Path(env.get("D6_ROOT", r"E:\DISORDER6_合集"))
    return root / "00_干净基线" / "bilingual_handoff"


def load_borrow_maps(env: dict[str, str]) -> dict[str, dict[str, int]]:
    root = Path(env.get("D6_ROOT", r"E:\DISORDER6_合集"))
    paths = {
        "ps3": Path(env.get("D6_PS3_BORROW_MAP", str(root / r"02_PS3汉化工程\borrow_map_v17.json"))),
        "xbox360": Path(env.get("D6_XBOX_BORROW_MAP", str(root / r"02_PS3汉化工程\borrow_map_xbox.json"))),
    }
    maps = {}
    for plat, p in paths.items():
        if p.exists():
            raw = json.loads(p.read_text(encoding="utf-8-sig"))
            maps[plat] = {k: int(v) for k, v in raw.items()}
    return maps


def encoded_byte_len(text: str, borrow_map: dict[str, int] | None = None) -> tuple[int, list[str]]:
    """Return (byte_len, unencodable_chars) using strict CP932 + optional platform borrow map."""
    total = 0
    bad = []
    for ch in text:
        if ch == "\r" or ch == "\n":
            total += 1
        elif borrow_map and ch in borrow_map:
            total += 2
        else:
            try:
                total += len(ch.encode("cp932", errors="strict"))
            except UnicodeEncodeError:
                bad.append(f"{ch}(U+{ord(ch):04X})")
                total += 2
    return total, bad


def cmd_split(env: dict[str, str]) -> None:
    handoff_dir = get_handoff_dir(env)
    uniq_path = handoff_dir / "disorder6_unique_jp_cn_handoff.json"
    diff_path = handoff_dir / "ps3_vs_xbox360_text_diff.json"
    if not uniq_path.exists():
        raise FileNotFoundError(f"Missing unique handoff JSON: {uniq_path}")

    doc = json.loads(uniq_path.read_text(encoding="utf-8-sig"))
    entries = doc["entries"]
    name_cards = doc["name_cards"]
    meta = doc.get("handoff_for_next_agent", {})

    CHUNKS_DIR.mkdir(parents=True, exist_ok=True)
    for old in CHUNKS_DIR.glob("chunk_*.json"):
        old.unlink()

    chunk_records = []
    total_chunks = (len(entries) + CHUNK_SIZE - 1) // CHUNK_SIZE
    for ci in range(total_chunks):
        start = ci * CHUNK_SIZE
        part = entries[start : start + CHUNK_SIZE]
        fn = f"chunk_{ci + 1:03d}.json"
        chunk_obj = {
            "chunk_id": f"{ci + 1:03d}",
            "schema_version": doc.get("schema_version", "3.0-byte-exact-pascal-verified"),
            "range": {"start_index": start, "count": len(part), "first_uid": part[0]["uid"], "last_uid": part[-1]["uid"]},
            "old_zh_trusted": False,
            "entries": part,
        }
        payload = json.dumps(chunk_obj, ensure_ascii=False, indent=2) + "\n"
        out_p = CHUNKS_DIR / fn
        out_p.write_text(payload, encoding="utf-8")
        chunk_records.append({
            "file": fn,
            "count": len(part),
            "first_uid": part[0]["uid"],
            "last_uid": part[-1]["uid"],
            "translated": sum(1 for e in part if (e.get("new_zh") or "").strip()),
            "reviewed": sum(1 for e in part if e.get("review_status") == "reviewed"),
            "sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        })

    manifest = {
        "project": "DISORDER6",
        "schema_version": doc.get("schema_version", "3.0-byte-exact-pascal-verified"),
        "chunk_size": CHUNK_SIZE,
        "total_entries": len(entries),
        "total_chunks": len(chunk_records),
        "chunks": chunk_records,
    }
    (CHUNKS_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Write name_cards.json, glossary.json, and platform diff
    nc_doc = {
        "project": "DISORDER6",
        "schema_version": doc.get("schema_version", "3.0-byte-exact-pascal-verified"),
        "old_zh_trusted": False,
        "total_unique_name_cards": len(name_cards),
        "name_cards": name_cards,
    }
    (TRANS_DIR / "name_cards.json").write_text(json.dumps(nc_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    glossary_doc = {
        "project": "DISORDER6",
        "encoding_rules": meta.get("encoding_rules", []),
        "terms": meta.get("recommended_glossary", {}),
    }
    (TRANS_DIR / "glossary.json").write_text(json.dumps(glossary_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if diff_path.exists():
        diff_obj = json.loads(diff_path.read_text(encoding="utf-8-sig"))
        (TRANS_DIR / "ps3_vs_xbox360_text_diff.json").write_text(
            json.dumps(diff_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    print(
        f"[split] Wrote {len(chunk_records)} chunks ({len(entries)} entries), "
        f"name_cards.json ({len(name_cards)} keys), glossary.json, and platform diff into {TRANS_DIR}"
    )


def load_all_chunks() -> tuple[dict, list[dict]]:
    manifest_p = CHUNKS_DIR / "manifest.json"
    manifest = json.loads(manifest_p.read_text(encoding="utf-8-sig"))
    all_entries = []
    for c in manifest["chunks"]:
        cp = CHUNKS_DIR / c["file"]
        cobj = json.loads(cp.read_text(encoding="utf-8-sig"))
        all_entries.extend(cobj["entries"])
    return manifest, all_entries


def cmd_validate(env: dict[str, str]) -> None:
    manifest, entries = load_all_chunks()
    nc_doc = json.loads((TRANS_DIR / "name_cards.json").read_text(encoding="utf-8-sig"))
    borrow_maps = load_borrow_maps(env)

    errors = []
    if len(entries) != manifest["total_entries"]:
        errors.append(f"Total entries mismatch: loaded {len(entries)} != manifest {manifest['total_entries']}")

    seen_uid = set()
    seen_jp = set()
    translated = 0
    for e in entries:
        uid = e["uid"]
        jp = e["jp"]
        if uid in seen_uid:
            errors.append(f"Duplicate uid: {uid}")
        seen_uid.add(uid)
        if jp in seen_jp:
            errors.append(f"Duplicate jp at {uid}")
        seen_jp.add(jp)

        zh = e.get("new_zh") or ""
        if zh:
            translated += 1
            if "\u2014" in zh:
                errors.append(f"{uid}: contains U+2014 em-dash; replace with U+2015 '―'")
            budget = e["min_byte_budget"]
            if borrow_maps:
                plats = ["ps3", "xbox360"] if e["platform"] == "both" else [e["platform"].replace("_only", "")]
                for plat in plats:
                    bm = borrow_maps.get(plat)
                    blen, bad = encoded_byte_len(zh, bm)
                    if blen > budget:
                        errors.append(f"{uid} ({plat}): {blen}B > budget {budget}B (+{blen - budget}B)")
                    if bad:
                        errors.append(f"{uid} ({plat}): unencodable chars {bad[:5]}")

    for nc in nc_doc["name_cards"]:
        zh = nc.get("new_zh_display_name") or ""
        if zh:
            if "\u2014" in zh:
                errors.append(f"name_card {nc['display_name_jp']}: contains U+2014")
            for plat, bm in borrow_maps.items():
                blen, _ = encoded_byte_len(zh, bm)
                if blen > nc["display_max_bytes"]:
                    errors.append(f"name_card {nc['display_name_jp']} ({plat}): {blen}B > {nc['display_max_bytes']}B")

    if errors:
        print(f"[validate] FAILED with {len(errors)} error(s):")
        for err in errors[:30]:
            print("  -", err)
        sys.exit(1)

    print(
        f"[validate] PASS: {len(entries)} unique entries across {manifest['total_chunks']} chunks "
        f"(0 dup uid, 0 dup jp, {translated} translated), {len(nc_doc['name_cards'])} name cards OK."
    )


def cmd_merge(env: dict[str, str]) -> None:
    cmd_validate(env)
    handoff_dir = get_handoff_dir(env)
    uniq_path = handoff_dir / "disorder6_unique_jp_cn_handoff.json"
    full_path = handoff_dir / "disorder6_full_jp_cn_handoff.json"

    _, chunk_entries = load_all_chunks()
    nc_doc = json.loads((TRANS_DIR / "name_cards.json").read_text(encoding="utf-8-sig"))
    by_jp = {e["jp"]: e for e in chunk_entries}

    uniq_doc = json.loads(uniq_path.read_text(encoding="utf-8-sig"))
    assert len(uniq_doc["entries"]) == len(chunk_entries), "Entry count mismatch between chunks and local unique JSON"
    for e in uniq_doc["entries"]:
        src = by_jp[e["jp"]]
        assert src["uid"] == e["uid"] and src["min_byte_budget"] == e["min_byte_budget"]
        e["new_zh"] = src["new_zh"]
        e["review_status"] = src["review_status"]
    uniq_doc["name_cards"] = nc_doc["name_cards"]
    uniq_path.write_text(json.dumps(uniq_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    full_doc = json.loads(full_path.read_text(encoding="utf-8-sig"))
    updated_full = 0
    for e in full_doc["entries"]:
        src = by_jp[e["jp"]]
        e["new_zh"] = src["new_zh"]
        e["review_status"] = src["review_status"]
        if src["new_zh"]:
            updated_full += 1
    full_doc["name_cards"] = nc_doc["name_cards"]
    full_path.write_text(json.dumps(full_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[merge] Synced {len(chunk_entries)} unique entries -> {len(full_doc['entries'])} full entries ({updated_full} populated).")


def cmd_status() -> None:
    manifest, entries = load_all_chunks()
    total = len(entries)
    trans = sum(1 for e in entries if (e.get("new_zh") or "").strip())
    rev = sum(1 for e in entries if e.get("review_status") == "reviewed")
    print(f"DISORDER6 Translation Progress: translated={trans}/{total} ({trans*100/total:.2f}%), reviewed={rev}/{total} ({rev*100/total:.2f}%)")


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in ("split", "validate", "merge", "status"):
        print("Usage: python tools/sync_translations.py <split|validate|merge|status>")
        sys.exit(2)
    env = load_env()
    cmd = sys.argv[1]
    if cmd == "split":
        cmd_split(env)
    elif cmd == "validate":
        cmd_validate(env)
    elif cmd == "merge":
        cmd_merge(env)
    elif cmd == "status":
        cmd_status()


if __name__ == "__main__":
    main()
