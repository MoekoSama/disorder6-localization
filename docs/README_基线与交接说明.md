# DISORDER6 双平台（PS3 + Xbox 360）干净基线与交接说明

生成日期：2026-12-12。本目录全部输入源（`原版游戏_PS3`、`原版游戏_Xbox360`、`04_原版游戏_PS3`）均全程只读未修改。

## 1. 干净基线与 SHA-256 核验结论

- **PS3 原盘（`BLJM61067`）**：
  - 原盘 ISO：`E:\DISORDER6_合集\原版游戏_PS3\Disorder 6 (Japan).iso`（未加密明文 ISO，SHA-256: `1b0c7b7efbcb211a22cd6b6f1593b245ebba65aa59f66b38fc2459948f49db15`）
  - 文件夹基线：`E:\DISORDER6_合集\04_原版游戏_PS3\`（与原盘 ISO 逐文件 SHA-256 比对：**69/69 游戏文件 100% 一致，0 不匹配**；仅 ISO 多出 1 个系统固件文件 `PS3_UPDATE/PS3UPDAT.PUP`）
  - 干净 `disorder6.rio` MD5：`c7be1ac528975bd249909d598ddb1fcf`（全档 `crsa` 帧 **190 个**，见 `ps3_clean_crsa_bufs.json`）
- **Xbox 360 原盘（XEX 基线）**：
  - 原盘 ISO：`E:\DISORDER6_合集\原版游戏_Xbox360\Disorder 6 (Japan).iso`（XGD2，XDVDFS 分区偏移 `0x0FD90000`，SHA-256: `15318aa9525f39234b496a66a33e71d0c1a0f14a3972fc17a9d76c79c56d95d5`）
  - 已解包纯净 XEX 基线：`E:\DISORDER6_合集\00_干净基线\Xbox360_XEX\`（共 19 个文件，`default.xex` MD5 `7c4547fd0e`）
  - 干净 `game\disorder6.rio` MD5：`b149fe9feb...`（全档 `crsa` 帧 **192 个**，见 `xbox360_clean_crsa_bufs.json`）
  - 干净 `.rfr` 字库（`DF_KAKOUMINCHOW5...rfr` MD5 `462711080a...`）与 PS3 原盘逐字节一致
- 完整逐文件 SHA-256 清单：`baseline_sha256_manifest.json`

## 2. 给下个 Agent 的全量中日对照 JSON（`bilingual_handoff/`，Schema v3 字节级验证）

> **重要警告：`old_zh` 字段全部标注 `old_zh_trusted: false`（不可信）**。旧译文来自历史机翻 + 多通道二进制补丁，且 PS3 与 Xbox 360 存在各自独立的残日/缺字/截断问题（已分别列于 `ps3_old_zh_issues` 与 `xbox360_old_zh_issues`）。请务必以干净原盘 `jp` 为准，将审校/重译后的简体中文填入 `new_zh`，并按平台实际 `cp932 + borrow_map` 编码字节数核验不超过 `max_bytes`（禁止静默截断，破折号用 `―` U+2015）。

| 文件 | 条目数 | 用途 |
| --- | ---: | --- |
| `bilingual_handoff\disorder6_full_jp_cn_handoff.json` | 19,013 条 + 114 唯一名字卡 | 严格 Pascal 长度解析与 1-to-1 跨平台对齐主表（PS3 18,999 处 / Xbox 360 18,999 处，0 漏 0 重，190/192 缓冲无修改往返 SHA-256 100% 一致；含精确可写范围 `[text_start, text_end)`、精确 `max_bytes` 与分平台独立旧译告警） |
| `bilingual_handoff\disorder6_unique_jp_cn_handoff.json` | 16,757 条去重原文 | 批量翻译工作表（共有 16,735 / PS3 独有 12 / Xbox 360 独有 10，含 `min_byte_budget` 与全部映射 `stable_ids`） |
| `bilingual_handoff\ps3_vs_xbox360_text_diff.json` | PS3 独有 12 / X360 独有 10 | 平台差异纯日文清单（奖杯/成就/存储设备提示及 1 处原盘错字差异 `もどしかい` vs `もどかしい`） |
| `bilingual_handoff\disorder6_name_cards_locations.json` | PS3 14,877 / X360 14,877 处 | 严格 Pascal 长度提取的 `$nwws:` / 独立 `$Tdid6:` 全部位置与显示名表（0 尾部二进制越界） |

## 3. 媒体全量导出（`media_export/`）

- **视频**：PS3 原盘 `OP01/END01/END02.avi` + Xbox 360 原盘 `OP01/END01/END02.wmv`（均已 `ffprobe` 校验，见 `media_export\media_manifest.json`）
- **外置与容器图片**：
  - PS3：`ICON0.PNG`、`PIC1.PNG`、`SAVEICON_ICON0.PNG` + `TROPHY.TRP` 全量解包（26 文件，含全部奖杯 PNG 与 `TROPCONF.SFM`）
  - Xbox 360：`nxeart` 提取的 2 张内嵌 PNG + `Media\resource.xpr`（经 XPR2 头解析确认空包：`num_res=0, data_sz=0`）与 `Media\Fonts\Arial_16.xpr` 全量解码（`512x84` `D3DFMT_A4R4G4B4` 线性 8in16，含合成图 `Arial_16_FontTexture.png`、RGBA 四通道单色分离图 `Arial_16_chR/G/B/A.png` 及原始字形表 `Arial_16_FontData.bin`，位于 `media_export\xbox360\images\xpr_decoded\`）
- **`disorder6.rio` 内部图片（全量解码，均已实图抽检验证）**：
  - **`Cr6Ti`（`Texture6;r6Ti`，BGRA 校准）**：PS3 导出 **648 张**（Opaque 381 + Transparent 267，fail=0），Xbox 360 导出 **649 张**（Opaque 381 + Transparent 268，fail=0），见 `cr6ti\` 与 `cr6ti_cr8ct_manifest.json`
  - **`Cr8CT`（`8bit圧縮テクスチャ;8ctSD/`，1280×720 过场遮罩）**：PS3 **16 张**、Xbox 360 **16 张**，见 `cr8ct\`
  - **`CAC7Ti`（`CoTexture7Image;ac7ti;naked/`，由 `default.xex` PPC 反汇编完整还原解码器）**：PS3 与 Xbox 360 各 **617 个对象 / 2,149 帧 PNG**（159 单帧立绘/CG/UI + 150 三帧 + 308 五帧表情差分，**2,149/2,149 帧 100% 精确对齐到 16-bit 字边界**，`rem_bytes` 分布为 0B×1,063 / 1B×1,086，fail=0），见 `cac7ti\` 与 `cac7ti_manifest.json`
  - **明文行周期扫描**：PS3 与 Xbox 360 各保留 **31 张**（19 灰度 + 12 BGRA），见 `rio_uncompressed\`
  - **已知边界**：`disorder6.rio` 另有 3 个内联 `40c0` 候选头（`1200×1200` 两张、`1024×768` 一张，其中 `0x12cf8647` 已实测解码为纯红图 `RGB(254,0,0)`），暂未并入标准 `Cr6Ti` 导出；本阶段仅验证图像解包导出，尚未实现或实机验证图像重编码回封。
