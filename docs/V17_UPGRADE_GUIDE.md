# V17 升级与运维指南（Phase A + Phase B + Phase C）

本文档面向工程研发、运维部署与日常维护，汇总小智电子宠物（Waveshare ESP32-S3 ePaper 3.97 寸）V17 全系列三个阶段的架构演进、数据库迁移、硬件 Flash 安全红线、家长面板 2.0 使用方式、离线降级机制以及自动化验证命令。

---

## 1. 版本总览（Phase A -> Phase B -> Phase C）

| 阶段 | PR | 核心交付 | 关键文件与迁移 |
| :--- | :--- | :--- | :--- |
| **V17 Phase A** | #185 | 汉字/古诗专属视觉框架与直达语音指令、语音结束即时留言同步、开机 TLS/AEC3 SRAM 竞态修复、AI 绘本工坊 EdgeTTS + 6 场景 Pillow 插画 | `english_cards.*`, `freertos_server_sync_worker.*`, `voice_command.*`, `intent.py`, `story_studio.py` |
| **V17 Phase B** | #186 | 无线 `KEP1` 学习包云端分发、跟读星星徽章与多学科统一进度同步、`10W` 单元卡片视觉精修、家长面板 2.0 纯 SVG 7 天成长趋势图与日常习惯提醒 | `010_kep_content_kind.sql`, `011_habit_reminders.sql`, `content.py`, `sync.py`, `mailbox.py`, `panel/*` |
| **V17 Phase C** | #187 | 安全 Wi-Fi OTA 发布通道（`ota_1` 专属保护与多重校验）、空闲 Wi-Fi 省电滞回策略（`RecommendWifiPowerMode`）、离线容错兜底与升级运维手册 | `012_ota_releases.sql`, `power_manager.h/.cc`, `test_power_manager.cc`, `test_v17_phase_c_offline_and_power.py`, `V17_UPGRADE_GUIDE.md` |

---

## 2. 分阶段核心特性说明

### 2.1 V17 Phase A（PR #185）：多学科语音直达、即时同步与真实绘本音画

1. **汉字/古诗专属视觉框架与直达语音指令**
   - 固件词卡模块为汉字（`hanzi` 前缀）与古诗（`poetry` 前缀）提供专属标题栏与卡片样式，保持与英语词卡一致的墨水屏清晰度。
   - 新增 `OPEN_HANZI` 与 `OPEN_POETRY` 固定语音指令及受控工具调用，支持自然儿童表达（如“我想学象形识字”、“背一首古诗”）及真实板载 FunASR 同音词别名（如“我想学校行识字”）。
2. **语音结束即时留言箱同步（`TriggerSyncNow`）**
   - `FreertosServerSyncWorker` 新增 `TriggerSyncNow()` 原子触发接口（内置 `kTriggerSyncMinMs = 5000` 节流防抖）。
   - 语音会话刚结束且首页存在未读家长留言时立即触发状态上传与拉取（串口日志 `PET_MAILBOX_SYNC_TRIGGER`），将留言已读状态刷新延迟从最长 60 秒缩短至数秒内。
3. **开机 TLS / AEC3 SRAM 竞态修复（`kBootSyncDelayMs = 19000`）**
   - 启动阶段等待 `kBootSyncDelayMs = 19000` ms（19 秒），确保 AFE / AEC3 / MultiNet7 声学前端完成内部 SRAM 分配峰值后，再发起首次 HTTPS/TLS 同步握手，避免冷启动内存不足或 TLS 失败。
4. **AI 绘本工坊（Story Studio）真实 EdgeTTS + 6 套 Pillow 插画**
   - 旁白合成支持 Microsoft EdgeTTS（默认声线 `zh-CN-XiaoyiNeural`，自动读取设备 `device_voice_prefs.tts_voice`），解码为 24 kHz 单声道 PCM16 并执行柔和峰值归一化（`EDGE_TTS_TARGET_PEAK = 0.88`）。
   - 每页内置 6 种主题鲜明的 800x480 四灰阶（`0..3`）Pillow 矢量绘本插画；当网络不可用、超时、缺少依赖或设置了 `KID_PET_STUDIO_OFFLINE_TTS=1` 时，自动逐页降级为 C 大调五声音阶八音盒和弦，确保 6 页 `KPB2` 始终完整可打包。

### 2.2 V17 Phase B（PR #186）：无线 KEP1 分发、激励星星与家长面板 2.0

1. **无线 `KEP1` 学习包云端分发（`010_kep_content_kind.sql`）**
   - 迁移 `010_kep_content_kind.sql` 重建内容包约束，在保留既有绘本与课程数据及外键完整性的前提下，正式支持 `english` / 汉字 / 古诗 `KEP1` 词卡包的入库、审核清单校验、SHA-256 + 目录 CRC 校验及 `SYNC_CONTENT` 无线下发。
2. **跟读星星徽章与多学科进度统一同步**
   - 词卡跟读完成后奖励星星徽章并在设备端持久化。
   - `EnglishProgress` 与固件状态同步协议扩展 `hanzi_learned`、`poetry_learned` 与 `stars` 字段（保持向后兼容，缺失字段默认归 0，服务端严格校验类型与范围上限）。
3. **`10W` 单元卡片视觉精修**
   - 针对每单元 10 词（`10W`）布局重新打磨墨水屏卡片边距、文字排版与进度指示，减少局部刷新残影，提升儿童阅读专注度。
4. **家长面板 2.0：纯 SVG 7 天成长趋势图与温柔日常习惯提醒（`011_habit_reminders.sql`）**
   - 成长总览新增纯服务端渲染的内联 SVG 7 天趋势图，严格满足 CSP 策略（零外部图表 CDN、零内联 JavaScript）。
   - 迁移 `011_habit_reminders.sql` 在 `device_voice_prefs` 新增 `habit_reminders_json` 字段，支持配置四项日常作息习惯：`brush_morning`（早起刷牙）、`brush_evening`（睡前刷牙）、`story_bedtime`（睡前绘本）与 `english_daily`（每日学词），在合适时间窗口内融入团团对话温柔提醒。

### 2.3 V17 Phase C（PR #187）：安全 Wi-Fi OTA、省电滞回与离线容错

1. **安全 Wi-Fi OTA 发布通道（`012_ota_releases.sql`）**
   - 迁移 `012_ota_releases.sql` 建立受控固件发布元数据表，管理版本号、SHA-256 摘要、固件字节长度与发布状态。
   - 端到端四重安全门禁：
     - **目标槽位锁定**：仅允许写入 `ota_1`（起始地址 `0x410000`），严禁触碰 `ota_0` 及底层引导区。
     - **体积硬上限**：固件大小严格满足 `<= 0x3F0000`（4,128,768 字节，且预留末尾 `0x7FF000` 自测扇区边界保护）。
     - **电量门禁**：设备端执行无线 OTA 前强制检查电池电量 `>= 40%`（或处于稳定 USB 供电状态），防止写入中途断电变砖。
     - **完整性与版本单调校验**：强制校验 SHA-256 哈希与 SemVer 版本递增规则，拒绝损坏镜像或非授权降级包。
2. **空闲 Wi-Fi 节能策略与 15 秒冷却滞回（`power_manager.h` / `power_manager.cc`）**
   - 新增纯 C++ 策略函数 `RecommendWifiPowerMode(uint32_t now_ms, const WifiPowerContext& ctx)` 与 `WifiPowerHintName(WifiPowerHint hint)`，零动态内存分配且栈帧 `< 256 B`，映射至 ESP-IDF `WIFI_PS_NONE` / `WIFI_PS_MIN_MODEM` / `WIFI_PS_MAX_MODEM`：
     - `voice_active || sync_active`：始终返回 `Performance`（`WIFI_PS_NONE`），确保语音交互、流式 TTS 与 HTTPS/OTA 传输零额外唤醒延迟。
     - `!online`（离线模式）：返回 `MaxModem`，在离线词卡、绘本、游戏与宠物护理场景下最大程度节省射频功耗，同时保持交互 100% 即时响应。
     - `Nap` / `Off` 或 `low_battery`（非语音/同步期间）：返回 `MaxModem`，延长待机续航。
     - `Idle` 状态：使用 uint32 回绕安全差值 `(now_ms - last_burst_end_ms) < kWifiPsCooldownMs`（`15000 ms`）提供 15 秒滞回冷却窗口，避免多轮语音对话或连续同步间隙反复切换 Wi-Fi 省电模式；超过 15 秒后平稳切换至 `MinModem`。
     - `Active` 状态（在线且电量正常）：保持 `Performance`。
3. **离线降级与容错鲁棒性**
   - **AI 绘本工坊离线兜底**：当无上游 LLM 提供商（`provider_getter=lambda: None`）或启用 `KID_PET_STUDIO_OFFLINE_TTS=1` 时，自动切换内置儿童安全故事模板与八音盒和弦，稳定生成合法 6 页 `KPB2` 绘本包。
   - **固定语音指令零网络依赖**：`services/pet_learning/intent.py` 中的 `match_fixed` / `match_goodbye` 完整覆盖 `OPEN_ENGLISH`、`OPEN_HANZI`、`OPEN_POETRY`、`GO_HOME`、`read_mailbox`、`tell_date`、`tell_weather`、`goodbye` 及已验证的实机 FunASR 同音词（`我想学校行识字`、`请妈妈留言`、`请爸爸留言` 等），全程本地确定性匹配，不发起任何网络请求。

---

## 3. 硬件 Flash 安全红线与恢复清单

### 3.1 绝对红线（严禁覆写的 Flash 地址）

无论通过串口 `esptool` 还是 Wi-Fi OTA，应用固件仅允许写入 **app-only 镜像**至 `ota_1` 槽位（偏移 `0x410000`，容量上限 `0x3F0000` = 4,128,768 字节）。严禁刷写 `merged-binary.bin` 或修改以下受保护地址：

| 偏移地址 | 分区/用途 | 保护原因 |
| :--- | :--- | :--- |
| `0x0` | Bootloader | 误刷或版本错配会导致板卡无法启动 |
| `0x8000` | Partition Table（分区表） | 破坏分区对齐与既有存储布局 |
| `0x9000` | NVS | 保存 Wi-Fi 凭据、设备绑定令牌、家长偏好与本地成长账本 |
| `0xd000` | `otadata` | 记录当前激活的 OTA 启动槽位与回滚标记 |
| `0x20000` | `ota_0` | 出厂/基线保底槽位，用于异常启动自动回退 |
| `0x410000` | `ota_1`（上限 `0x3F0000`） | **唯一允许的应用升级写入槽位** |

### 3.2 自测扇区清理红线（`0x7FF000`）

- 自动化硬件自测剧本（`PETSELFTEST1`）仅占用 `ota_1` 末尾保留的 4 KiB 扇区（`0x7FF000` - `0x7FFFFF`）。
- 真机自测结束后**必须擦除 `0x7FF000`（长度 `0x1000`）**，否则重启后设备会持续重放自测剧本而无法进入生产桌面。

### 3.3 升级前与故障恢复核查清单

1. **镜像核验**：确认只分发 app-only 二进制，校验大小 `<= 0x3F0000` 且与发布单 SHA-256 完全一致。
2. **电量检查**：无线 OTA 触发前确保设备电量 `>= 40%` 或已接 USB 供电。
3. **启动观察**：升级重启后确认串口输出 `Running partition: ota_1`，无 Guru Meditation、watchdog 或 stack canary 告警，且开机 19 秒后 HTTPS 同步正常完成。
4. **回溯与解困**：若设备卡在自测循环，单独擦除 `0x7FF000`（4 KiB）后复位；若出现异常崩溃，用同批次 `xiaozhi.elf` 运行 `python tools/decode_panic.py` 解析调用栈。

---

## 4. 家长面板 2.0 日常使用指引

登录家长面板后，建议按以下模块管理设备：

1. **成长总览与 7 天趋势图（`/parent/devices/{id}`）**：查看近 7 天英语、汉字、古诗学习与星星累计趋势（纯 SVG 渲染，移动端与桌面端直接可读）。
2. **亲子留言箱（`/parent/devices/{id}/mailbox`）**：发送文字或语音鼓励留言；孩子语音听完留言后设备通过 `TriggerSyncNow` 快速回传已读状态。
3. **城市、音色与日常习惯提醒（`/parent/devices/{id}/prefs`）**：配置城市天气、EdgeTTS 朗读声线及四项温柔日常习惯提醒时间（早晚刷牙、睡前绘本、每日学词）。
4. **AI 定制绘本工坊（`/parent/devices/{id}/studio`）**：输入主题、主角与寓意，一键生成带 EdgeTTS 旁白与 6 幅四灰阶插画的 `KPB2` 绘本并下发至设备书架。
5. **无线学习包与安全 OTA 管理**：通过审核后的 `KEP1` 包与满足 `ota_1` / `<= 0x3F0000` / SHA-256 / SemVer 校验的固件版本，按设备灰度下发更新。

---

## 5. 自动化验证命令清单

### 5.1 Python 单元测试（V17 全阶段回归）

```bash
# 运行 V17 Phase C 离线容错、Wi-Fi 策略契约与文档红线测试
python -m pytest -q tests/test_v17_phase_c_offline_and_power.py

# 运行 V17 全部新增测试（Phase A + Phase B + Phase C）
python -m pytest -q tests/test_v17_*.py
```

### 5.2 Linux CT 106 C++ 单元测试（含栈帧严格门禁）

```bash
# 编译并运行电源状态机与 Wi-Fi 省电滞回策略单元测试（栈帧上限 1024 B）
g++ -std=c++17 -O2 -Wall -Wextra -Werror -Wframe-larger-than=1024 \
  -Ifirmware/components/kid_app/include \
  firmware/components/kid_app/src/power_manager.cc \
  tests/cpp/test_power_manager.cc \
  -o /tmp/test_power_manager && /tmp/test_power_manager
```

### 5.3 栈帧静态审计、语音链路与硬件 E2E 验收

```bash
# Xtensa FreeRTOS 栈帧静态审计（核心模块 < 1024 B）
python tools/audit_stack_frames.py

# 服务端语音链路、实时天气与儿童安全护栏验证
python tools/voice_system_verify.py

# 真机多套件硬件 E2E 自动化验收（结束时自动擦除 0x7FF000）
python tools/hw_e2e_qa.py
```
