# V22 全面升级与运维指南（3 岁宝宝极简交互 + 全栈加固）

本文档汇总小智电子宠物（Waveshare ESP32-S3 ePaper 3.97 寸）V22 全面升级四个阶段（Phase A -> Phase B -> Phase C -> Phase D）的核心改动、实测性能收益、3 岁低龄交互设计、Flash 安全红线及自动化验收方式。

---

## 1. 四阶段交付总览

| 阶段 | PR | 核心交付 | 关键文件 |
| :--- | :--- | :--- | :--- |
| **Phase A** | #197 | `TheBanks()` 迁入 8 MB PSRAM（内部 DIRAM `.bss` 降低 99%）、墨水屏刷新期间 HTTPS 同步退避、精简公共 CA 证书包回收 50 KiB Flash、3 岁防手抖 `650 ms` 冷却器、Flash/BSS 预算审计脚本 | `play_content.cc`, `mini_game.cc`, `toddler_guard.h`, `freertos_pet_display_worker.*`, `freertos_server_sync_worker.*`, `tools/audit_flash_budget.py` |
| **Phase B** | #198 | 3 岁启蒙模式默认开启（前 2 关 5 题/关、首关 2 选 1、6 秒空闲温柔语音提示）、一句话语音直达思维课 `OPEN_THINKING`、思维课云端同步（`013_thinking_progress.sql`）与家长面板 2.0 内联 SVG 掌握度卡片 | `thinking_course.*`, `voice_command.*`, `server_sync.*`, `intent.py`, `sync.py`, `persona.py`, `panel/render.py`, `013_thinking_progress.sql` |
| **Phase C** | #199 | 跨学科自适应「今日成长计划」（思维课 + 英语/识字/古诗 + 睡前绘本，约 4 分钟轻松完成）、家长面板计划卡片、AI 绘本工坊读后 2 题趣味亲子问答 | `growth_plan.py`, `story_studio.py`, `panel/render.py`, `persona.py` |
| **Phase D** | #200 | `scripts/p1_integrate.py` 无损模块化拆出 3 个独立子模块（净减少 2,482 行 / 26%）、`tools/hw_e2e_qa.py` 升级适配 V21/V22 思维课与 `OPEN_THINKING` 语音验收、V22 升级手册 | `scripts/p1_care_sound_patch.py`, `scripts/p1_audio_cards_patch.py`, `scripts/p1_selftest_patch.py`, `tools/hw_e2e_qa.py`, `docs/V22_UPGRADE_GUIDE.md` |

---

## 2. 实机测量收益对比（ESP32-S3 `COM10`）

| 指标 | V21 升级前 | V22 升级后 | 变化 |
| :--- | :--- | :--- | :--- |
| `libkid_app.a` 内部 DIRAM `.bss` | `23,985 B` | **`237 B`** | **-99.0%（净回收 23.2 KiB 永久内部 SRAM）** |
| 真机全程 `minimal sram`（含开机 MultiNet7 峰值） | `1,580 B` | **`28,012 - 33,468 B`** | **+17x 至 +21x 安全余量** |
| `ota_1` 固件体积（上限 `0x3EF000`） | `3,825,392 B`（剩 `296 KiB` / 7%） | **`3,777,008 B`（剩 `348 KiB` / 9%）** | **净回收 ~50 KiB Flash** |
| 3 岁宝宝首关题量与选项难度 | 8 题 / 3 选 1 | **5 题 / 2 选 1 + `650 ms` 防误触 + 6 秒轻提示** | 约 1 分钟通关拿星星，零认字门槛 |
| `scripts/p1_integrate.py` 单文件行数 | `9,553` 行 | **`7,071` 行**（+3 个职责清晰子模块） | **-2,482 行（-26%），生成代码逐字节一致** |

---

## 3. 硬件 Flash 安全红线（严格不变）

- 仅允许写入 app-only 镜像至 `ota_1`（`0x410000`，大小严格 `<= 0x3EF000`），严禁写入 `0x0`、`0x8000`、`0x9000`、`0xd000`、`0x20000`。
- 自检剧本仅写入 `0x7FF000`（4 KiB），运行完毕后必须擦除 `0x7FF000`（长度 `0x1000`）恢复正常启动。

---

## 4. 自动化验收命令

```bash
# 1. Flash 与内部 DIRAM .bss 预算门禁
python -m tools.audit_flash_budget --map <xiaozhi.map> --bin <xiaozhi-pet-esp32s3-app.bin>

# 2. V22 Python 单元测试（Phase A + B + C + 集成契约）
python -m unittest tests/test_audit_flash_budget.py tests/test_v22_phase_b_thinking_sync.py \
  tests/test_v22_phase_c_growth_and_studio.py tests/test_v4_mic_games.py \
  tests/test_p1_integration_contract.py -q

# 3. 真机多套件硬件 E2E 自动化验收（结束时自动擦除 0x7FF000）
python tools/hw_e2e_qa.py --port COM10 --suites B_games_courses D_voice_cmds
```
