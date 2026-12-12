# DISORDER6 项目任务记忆（PS3 + Xbox 360 双平台）

最后更新：2026-12-12（已按 `DISORDER6-MEMORY-Audit-2026-12-12.md` 全量修订并完成文本重导与核验）  
项目范围：**仅限 DISORDER6（PS3 `BLJM61067` + Xbox 360）**；不涉及 Nintendo Switch 移植与其他游戏。

---

## 1. 铁律与只读红线

1. **原始光盘与干净基线全程只读，禁止原地修改**：
   - PS3 原盘 ISO：`E:\DISORDER6_合集\原版游戏_PS3\Disorder 6 (Japan).iso`（SHA-256: `1b0c7b7efbcb211a22cd6b6f1593b245ebba65aa59f66b38fc2459948f49db15`）
   - PS3 纯净目录基线：`E:\DISORDER6_合集\04_原版游戏_PS3\`（与原盘 ISO 逐文件 SHA-256 核验 **69/69 游戏文件 100% 一致**，仅 ISO 多出系统升级包 `PS3_UPDATE/PS3UPDAT.PUP`）
   - Xbox 360 原盘 ISO：`E:\DISORDER6_合集\原版游戏_Xbox360\Disorder 6 (Japan).iso`（XGD2，XDVDFS 基址 `0x0FD90000`，SHA-256: `15318aa9525f39234b496a66a33e71d0c1a0f14a3972fc17a9d76c79c56d95d5`）
   - Xbox 360 纯净 XEX 基线：`E:\DISORDER6_合集\00_干净基线\Xbox360_XEX\`（19/19 文件与 ISO 分区 SHA-256 一致）
   - 历史工具参考库 `E:\Codex\` 全程只读，复用前先复制到 `E:\Gemini\`。
2. **核心基线校验值**：
   - PS3 干净 `disorder6.rio`（990,576,236 B）：MD5 `c7be1ac528975bd249909d598ddb1fcf`，`crsa` 帧 **190 个**
   - Xbox 360 干净 `game\disorder6.rio`（990,631,244 B）：MD5 `b149fe9feb82f75569f6260b65878533`，SHA-256 `c4b91e148611d425b040f797ad826c6e45ded90072b00ce4ba2eca1ad2ef54ca`，`crsa` 帧 **192 个**
   - Xbox 360 干净 `default.xex`（6,692,864 B）：MD5 `7c4547fd0e4208842fc37d495f26275d`
   - 干净 `.rfr` 字库：PS3 与 Xbox 360 逐字节一致（`DF_KAKOUMINCHOW5...rfr` MD5 `462711080a2004317f436b632ca3df7a`；`DF_CHYUMARUGOTHIC...rfr` MD5 `eb98e38b6bcde1cbf602a9875c7a4bd1`）

---

## 2. 本机工具与环境备忘

- **Python 3.12.12**（标准库，无 `PIL`/`numpy`）：`C:\Users\Dell\.qwenworkcn\bin\python\python.exe`（PATH 中 `python` 为 Store 占位符，必须写绝对路径）
- **C# 编译器（.NET 4.0，带 `System.Drawing.dll`）**：`C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe`
- **Capstone 5.0.7（PPC Big-Endian）**：`E:\Codex\2026-09-26\q\work\re_tools`（只读导入）
- **xextool（已复制到工作区）**：`E:\Gemini\disorder6_baseline\xextool.exe`（已解出 `default_base.bin`，Load Address `0x82000000`，Entry `0x821003B8`）
- **ffmpeg / ffprobe**：`E:\汉化工程\_shared_ffmpeg\`
- **本单工程脚本目录**：`E:\Gemini\disorder6_baseline\`

---

## 3. 全程发现的问题、审计复核与修复方案

### A. 文本与名字卡提取器（v2 → v3，已清理旧导出并完成字节级重建）
经 `DISORDER6-MEMORY-Audit-2026-12-12.md` 复核，初版 `build_full_handoff_json.py` 存在 4 项 P0 缺陷与 2 项 P1 口径缺陷，现已用严格字节级解析器 [build_clean_handoff_v2.py](file:///E:/Gemini/disorder6_baseline/build_clean_handoff_v2.py) 全部修复并清理重建 `bilingual_handoff/`（Schema `3.0-byte-exact-pascal-verified`）：

1. **P0-1（段首长度字节混入正文）→ 已修复**：
   - **根因**：旧版对整段执行 `decode_seg` + 正则清前缀，将首字节长度（如 `0x24`=`$`、`0x8e` 等）误解码进 `jp`，导致两平台各 673 条原文损坏（含 495 条开头 `「` 异常）。
   - **修复**：严格按 rUGP 二进制 Pascal 长度字节切分可写区间 `[text_start, text_end)` 再做 `cp932(errors="strict")` 解码，覆盖全部 4 种实测结构：
     - `typeA_dialogue`（18,861/平台）：`[u8 L][正文(含 0x03 停顿与 0x0a 换行)，共 L-1 字节][0x01][语音尾]`
     - `typeA_dialogue_0x03term`（1/平台）：`[u8 L][正文][0x03][语音尾]`（`0x330bc3/0x5b2`、`0x33259b/0x63f`）
     - `typeB_4B_0x02` / `typeB_2B_0x02` / `typeB_4B_inline`（PS3 99 / X360 99）：`[2–4B 前缀][u8 L][正文 L 字节][0x02 或紧邻指令]`（选项与系统存档弹窗，含 4B 前缀内嵌 `0x00` 拆成 2B 的 2 条选项）
     - `typeB_nul`（38/平台）：`[u8 L][正文 L 字节][\x00]`（菜单按钮与 `%m月%d日 %H時%M分` 时间戳格式）
   - **验证**：独立审计校验脚本 [verify_audit_fixes.py](file:///E:/Gemini/disorder6_baseline/verify_audit_fixes.py) 复跑 `18,861` 条标准对话：`text_mismatch = 0`（双平台）；`D6_00104` / `D6_01763` / `D6_09255` / `D6_13527` 全部 100% 还原正确开头。
2. **P0-2（预算多算 1 字节）→ 已修复**：
   - **根因**：旧版将 1 字节长度头计入 `max_bytes`，致两平台各 11,546 处预算虚高 1 字节。
   - **修复**：精确记录 `len_byte_off`、`text_start`、`text_end`、`raw_payload_bytes`、`pause_0x03_count` 与 `max_bytes = raw_payload_bytes - pause_0x03_count`（`D6_00006` 准确为 28 字节）。独立校验：`budget_overrun = 0`、`budget_under = 0`。
   - **编码与回封红线**：必须按平台实际 `cp932 + borrow_map` 编码结果核验字节数 `<= max_bytes`（ASCII/半角片假名为 1 字节，禁止用字符数×2 代替校验）；禁止静默截断；破折号必须使用 `―`（U+2015，`0x815C`），禁止使用 `—`（U+2014，cp932 不可编码）。
3. **P0-3（跨平台合并漏 Xbox 9 处、重复引用 5 次）→ 已修复**：
   - **根因**：旧版配对超限时复用 `xb_list[-1]`，且追加逻辑只收 Xbox 独有日文，漏掉共有日文的额外 Xbox 出现位置。
   - **修复**：严格 1-to-1 配对，余项各自单侧独立输出；并剔除了旧版误收的二进制字节码噪声（如 `ム@ﾀ`、`ぉ:ｾ`、`ゐ`、`低精度実数`）。
   - **验证**：合并后 PS3 位置 **18,999（0 漏、0 重）**、Xbox 360 位置 **18,999（0 漏、0 重）**；原报告全部 9 个遗漏 Xbox 位置均已收录；合并总表 **19,013 条**，去重表 **16,757 条**（双平台共有 16,735、PS3 独有 12、Xbox 360 独有 10，均已逐条目视确认全为真实日文）。
4. **P0-4（名字卡候选越界混入二进制字节）→ 已修复**：
   - **根因**：旧版忽略 `$nwws:` 前的 1 字节长度而用正则截取，导致 424/1,825 键含 PUA/替换字符。
   - **修复**：严格按 `[u8 L]["$nwws:" + body]` 与独立 `[u8 L]["$Tdid6:" + body]` 切分，拆出 `display_name_jp` 与内嵌 `embedded_sub_tag`（如 `;$Tdid6:粃`），导出完整位置表 [disorder6_name_cards_locations.json](file:///E:/DISORDER6_%E5%90%88%E9%9B%86/00_%E5%B9%B2%E5%87%80%E5%9F%BA%E7%BA%BF/bilingual_handoff/disorder6_name_cards_locations.json)。
   - **验证**：两平台各 **14,877 次出现 / 114 个唯一键**，`display_name_jp` 含 PUA/FFFD 为 **0**；PS3 `0x37db83` 的 `0x52d6`/`0x5867`/`0x6905` 全部精确解析为 `マリヲ` 且后续 4 字节（`2680e05b`/`0c808460`/`26809472`）原样保留。（注：原盘自带 1 组 2 处官方错字节 `82 7d 83 8a 83 4a` 位于 `$Tdid6:` 内，已标记 `cp932_strict_ok: false` 供核查，其显示名 `シーナ` 完好。）
5. **P1-5（`0x678e7b` 存档保护归因修正）**：
   - PS3 缓冲 `0x678e7b`（Xbox `0x67fd53`）内 `0x9660` 处 `添付ファイルのダウンロード` 中的 `ロード` 命中了历史 `SAVE_MARKS` 子串。历史脚本（`restore_v178.py` / `restore_xbox.py`）在判断存档标记前已执行首轮替换，命中后仅限制了部分后续替换通道，并非整章跳过。
   - 新版 v3 表已将 `0x678e7b / 0x963d` 正确归类为 `dialogue`（不再误标 `system_save_ui`）。后续构建应保留真实存读档保护，并分别回归下载剧情、存读档与章节菜单。
6. **P1-6（两平台旧译告警独立统计）**：
   - 新版在每条记录与 `stats` 中分别输出 PS3 与 Xbox 360 独立 `old_zh` 及告警（不再以 PS3 覆盖 Xbox），可见：
     - PS3 独立告警（18,999 处）：未译 126、平假名残留 220、片假名残留 65、疑似截断 171、内部全角空格疑似缺字 **34**、标签异常 9
     - Xbox 360 独立告警（18,999 处）：未译 135、平假名残留 221、片假名残留 64、疑似截断 168、内部全角空格疑似缺字 **118**、标签异常 9
   - 所有 `old_zh` 仍严格标记 `old_zh_trusted: false`，仅作参考，不可直接信任。
7. **无修改往返与边界单测（全部通过）**：
   - PS3 全部 **190/190** 与 Xbox 360 全部 **192/192** 解密 `crsa` 缓冲完成“解析 → 原文重组写回 → 全缓冲 SHA-256 逐字节比对 + 写入区零重叠校验” **100% 通过**。
   - 合成编码单测覆盖满预算、+1 字节溢出报错、半角/全角混排、`0x03` 停顿、`U+2014` 拒收/`U+2015` 通过及双平台借码表，全部通过。

### B. 图像导出核验结论（已验证像素无损，无需重导 PNG）
1. **`Cr6Ti`（`Texture6;r6Ti`）**：
   - 已修复 `RugpObject.cs` `_Interleave()` R/B 通道反置，按 BGRA 顺序导出 PS3 **648 张**（Opaque 381 + Transparent 267）、Xbox 360 **649 张**（Opaque 381 + Transparent 268），实图验证色彩正常。
   - 旧 `objlist.tsv`（4,119 项）与标准 648 个 `Cr6Ti` 起点无交集，证实旧表偏移不匹配。
   - 已知非标残项：两平台各有 3 个内联 `40 c0 45 00 00 00` 候选头（`1200×1200` 两张、`1024×768` 一张），其中 `0x12cf8647`（1024×768）已实测按 `dsz=2018` 精确解码为纯红色图 `RGB(254,0,0)`；另两张 `1200×1200` 为非标短头，暂未并入标准 `Cr6Ti` 导出。
2. **`Cr8CT`（`8bit圧縮テクスチャ;8ctSD/`）**：
   - 11B 头 `[00 01 02][u16 W][u16 H][u32 W*H]` + 原始 8bpp 灰度图，PS3 与 Xbox 360 各 **16 张**（1280×720）。
3. **`CAC7Ti`（`CoTexture7Image;ac7ti;naked/`）与 P1-7 精确度核验**：
   - 从 `default.xex` 反汇编还原完整解码器（`Serialize` `0x8235d428`、跨度 `0x82379ec8`、扫描线 `0x82379270`、4 张 LUT `0x823744c8`–`0x82374778`），并修复多帧 `allocSize = (((dsz + 1) >> 1) + 2) << 1` 步进（每帧尾含 4 字节零填充）。
   - **P1-7 根因查明与修正**：原清单显示 `data_size - consumed = 2..4` 字节并非像素漏读，而是初版 `BitReader.Refill()` 在到达 `End` 时向 `Bits` 虚加了 16 位（2 字节），导致 `(Pos - streamOff) - Bits/8` 少算 2 字节。改用真实 `TotalBitsRead` 计数核验后，双平台全部 **2,149 / 2,149 帧** 满足 `ceil(TotalBitsRead / 16) * 2 == data_size`（**100% 精确对齐到 16-bit 字边界**；按字节余数分布为：`0 字节` 1,063 帧、`1 字节` 1,086 帧，均因 16-bit 字写入偶数字节对齐所致）。
   - 已用 `--manifest-only` 刷新两平台 `cac7ti_manifest.json`（保留 `bits_read`、`consumed_bytes`、`rem_bytes`、`word16_exact`），**现有 4,298 张 PNG 像素本身已完全正确，无需删除重导**。
4. **Xbox 360 `XPR2`**：
   - `resource.xpr` 确认为空容器（`num_res=0, data_sz=0`）；`Arial_16.xpr` 按 `+28/+32/+36` 解码为 `512×84` `D3DFMT_A4R4G4B4`（`endian=1`, `tiled=0`），已输出合成图、RGBA 4 通道单色分离图与 `Arial_16_FontData.bin`。
5. **图像覆盖与回封边界声明（对应审计 #8）**：
   - 上述导出验证仅覆盖**解包导出可读性**（三种已识别压缩格式 + 明文扫描 + 外置/XPR/奖杯）。尚未构建或验证 `Cr6Ti` / `CAC7Ti` 的**反向编码重封**与游戏实机加载往返；图像导出与图像回封须分开验收。
   - 历史记录说明：早期会话曾清理 NS 移植与重复归档释放约 21.10 GB（仅作历史操作记录，当前不再依据该数值重复清理）。

---

## 4. 关键产物地图

- **基线核验清单**：`E:\DISORDER6_合集\00_干净基线\baseline_sha256_manifest.json`
- **双平台交接说明**：`E:\DISORDER6_合集\00_干净基线\README_基线与交接说明.md`
- **双平台字节级验证文本交接表（v3）**：`E:\DISORDER6_合集\00_干净基线\bilingual_handoff\`
  - `disorder6_full_jp_cn_handoff.json`（19,013 条合并表：PS3 18,999 + Xbox 360 18,999，含精确可写偏移与分平台独立告警）
  - `disorder6_unique_jp_cn_handoff.json`（16,757 去重原文：共有 16,735 / PS3 独有 12 / Xbox 360 独有 10）
  - `ps3_vs_xbox360_text_diff.json`（平台差异纯日文表）
  - `disorder6_name_cards_locations.json`（双平台各 14,877 处 `$nwws:`/`$Tdid6:` 精确位置与 114 个唯一键）
- **双平台全量媒体导出与总清单**：`E:\DISORDER6_合集\00_干净基线\media_export\media_manifest.json`
  - PS3：视频 3 + 外置 PNG 3 + `TROPHY.TRP` 26 + 明文扫描 31 + `Cr6Ti` 648 + `Cr8CT` 16 + `CAC7Ti` 2,149 帧
  - Xbox 360：视频 3 + 外置 `nxeart` PNG 2 + `XPR2` 解码 5 PNG & 1 `.bin` + 明文扫描 31 + `Cr6Ti` 649 + `Cr8CT` 16 + `CAC7Ti` 2,149 帧
- **工程脚本与验证工具**：`E:\Gemini\disorder6_baseline\`（核心：`build_clean_handoff_v2.py`、`verify_audit_fixes.py`、`Cr6TiExporter.cs`、`CAC7TiExporter.cs`、`Xpr2Decoder.cs`、`SplitXprChannels.cs`、`update_media_manifest.py`）

---

## 5. 下一步待办

1. **文本重译与审校**：基于 v3 [disorder6_unique_jp_cn_handoff.json](file:///E:/DISORDER6_%E5%90%88%E9%9B%86/00_%E5%B9%B2%E5%87%80%E5%9F%BA%E7%BA%BF/bilingual_handoff/disorder6_unique_jp_cn_handoff.json) 从干净 `jp` 填写 `new_zh`，并同步审校 114 项名字卡显示名；编码校验按平台实测字节长度不得超过 `max_bytes`。
2. **图片汉化与回封（如需要）**：筛选含日文 UI/标题图片后，单独设计并做单张/多帧 `Cr6Ti`/`CAC7Ti` 编码往返实测。
3. **双平台补丁构建与实机/模拟器回归**：从 `00_干净基线` 注入重建，专项回归正常剧情、`0x678e7b` 下载附件剧情、存读档、章节菜单与名字卡。
