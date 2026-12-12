# DISORDER6 Dual-Platform Localization (PS3 BLJM61067 + Xbox 360)

Clean-baseline reverse-engineering tools, verification scripts, and chunked Simplified Chinese (`zh-CN`) translation workspace for **DISORDER6** (PS3 + Xbox 360).

> **Legal / Asset Boundary**: This repository contains **only** original localization scripts, documentation, SHA-256 verification manifests, and translation text tables. No copyrighted game discs, `.rio` archives, `.xex`/`.bin` binaries, `.rfr` fonts, or exported CG/sprite/video media are stored here.

## Repository Layout

- `translations/` — Primary Git-tracked translation workspace:
  - `chunks/chunk_001.json` .. `chunk_034.json`: 16,757 unique clean-baseline Japanese lines split into 500-entry chunks (`< 350 KB` per file for clean Git diffs and parallel translation).
  - `chunks/manifest.json`: Chunk index, UID ranges, and completion summary.
  - `name_cards.json`: 114 unique strict-Pascal `$nwws:` / `$Tdid6:` character name cards.
  - `glossary.json`: Canonical character name and term glossary.
  - `ps3_vs_xbox360_text_diff.json`: 12 PS3-only and 10 Xbox 360-only strings.
- `tools/` — Clean source code (Python 3.12 + C# .NET 4.0):
  - `build_clean_handoff_v2.py`: Byte-exact Pascal-length extractor with 100% zero-modification round-trip SHA-256 verification on all 190 PS3 & 192 Xbox 360 `crsa` buffers.
  - `verify_audit_fixes.py`: Independent regression check (`text_mismatch=0`, `budget_overrun=0`).
  - `sync_translations.py`: Bidirectional sync & validation between `translations/chunks/` and local `bilingual_handoff/` JSONs.
  - `Cr6TiExporter.cs`, `CAC7TiExporter.cs`, `Xpr2Decoder.cs`, `SplitXprChannels.cs`: Verified asset decoders for `disorder6.rio` (`Cr6Ti`, `Cr8CT`, `CAC7Ti`) and Xbox 360 `XPR2`.
- `docs/` — Project handoff docs, audit report, and SHA-256 baseline manifests.
- `MEMORY.md` — Persistent project memory, verified invariants, and known edge cases.

## Translation & Sync Workflow

1. Copy `.env.example` to `.env` and point `D6_ROOT` to your local clean-disc workspace.
2. Edit `new_zh` and `review_status` inside `translations/chunks/chunk_XXX.json` and `translations/name_cards.json`.
   - **Never trust `old_zh`** (`old_zh_trusted: false`). Always translate from `jp`.
   - Use `―` (U+2015, CP932 `0x815C`) instead of `—` (U+2014).
   - Keep encoded bytes (CP932 + platform borrow map) strictly `<= min_byte_budget` — no silent truncation.
3. Validate chunks and check progress:
   ```powershell
   python tools/sync_translations.py status
   python tools/sync_translations.py validate
   ```
4. Merge translated chunks back into your local full handoff JSONs for injection:
   ```powershell
   python tools/sync_translations.py merge
   ```
5. Re-split from local `bilingual_handoff/` after any clean-baseline extraction refresh:
   ```powershell
   python tools/sync_translations.py split
   ```
