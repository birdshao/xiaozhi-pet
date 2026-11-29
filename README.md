# xiaozhi-pet — 儿童 AI 宠物与互动学习终端

> 项目状态：**宠物工程持续开发 / main 已合入 V8–V9 第 1 批、S0–S7（含 S6 开放问答）、语音自动测试、团团内容试点，以及 2026-11-19 SSD1677 快刷两遍真机矩阵验证（画质与整机真机验收仍在进行）**  
> 文档基线：2026-11-29（含 2026-11-19 快刷实测归档）  
> 目标用户：**3–5 岁儿童（家长参与与控制）**  
> 硬件：**Waveshare ESP32-S3-ePaper-3.97**（800×480 墨水屏，三向拨轮，姿态/时钟/温湿度传感器，锂电管理，ESP32-S3）

## 最新显示实测进展（2026-11-19）

本轮完成 SSD1677 快刷的 **17 类工况、两遍实机测试**，并使用手机原生约 60 fps 视频复核。48 个执行组、320 帧图案更新、16 次空更新均完成；410 次 RAM 检查累计 13,040 个采样字节匹配，44 组扫描突发未记录掉帧。

- **已验证**：小窗口实际激活间隔 97.984–100.651 ms；四角同时更新采用 250 ms 节拍。长按退出在工况间观察等待阶段完成，并核对原画面恢复。
- **画质仍待开发**：两次保持补偿后，交替工况固定参考对比度保持率为 95.80%–97.46%，但新写黑白块对比度仅为全刷固定参考的约 58%–60%；连续 64 帧后固定参考保持率为 92.44%、93.22%。
- **验证边界**：细线、棋盘格和窄保护位的光学像素完整性受拍摄分辨率限制；当前数据不能证明全屏 10 Hz 或每帧 100 ms 内达到稳定黑度。
- **下一步**：改善动态黑度；补测 16／32／48 帧累积，确定清屏预算；补充扫描中途退出和更清晰的细节拍摄。上述均为待办。
- **交付**：[测试矩阵](docs/EPD_FAST_REFRESH_TEST_MATRIX.md)、[逐项实测报告](docs/EPD_FAST_REFRESH_RESULTS_20261119.md)、[仓库内证据与复核方法](docs/evidence/epd-fast-refresh/20261119/README.md)。证据包含日志、机器报告和 34 张对比图；大体积原始视频保留本机，SHA256 见证据清单。

本节只代表显示快刷验证进度，其余功能不因快刷测试通过而自动视为验收完成。

## 项目定位

将“小智 AI”开源语音终端扩展为一只**能聊天、能互动、有持续状态、能陪孩子读绘本和学习**的墨水屏虚拟宠物。

不做“提示词 + 几张表情”的玩具；宠物行为、成长、画面、绘本进度、离线音效、家长控制由自己掌握，大模型负责适龄的语言能力，不决定底层关键操作。

### 技术路线

1. **设备固件**：基于 [78/xiaozhi-esp32](https://github.com/78/xiaozhi-esp32)，保留网络/音频/设备基础设施；增加隔离的 C++ 儿童应用组件（`firmware/`）。
2. **语音服务**：自建 [xinnan-tech/xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server)，ASR/LLM/TTS 采用可替换的本地或云端提供商，并叠加儿童守卫 overlay。**自建不等于全部模型本地部署**。
3. **儿童业务服务**：`services/pet_learning/`（Python），负责宠物长期状态、内容库、学习进度、配对、家长设置、审计和家长面板；语音服务通过边界明确的适配器调用。
4. **本地离线优先**：基础宠物交互和缓存故事不能依赖服务器在线；网络断开时降级，不丢失成长数据（原子账本）。
5. **维护策略**：固定上游版本（`version-lock.json`）、少量适配层、兼容性测试和自控 OTA。

**官方小智云的定位**：硬件/语音排障的参考基线，不是本项目的正式业务依赖。

## 任务看板（GitHub Issues）

按里程碑推进，详细子任务及验收勾选在各 Issue 内：

- [#1 P0：硬件及上游基线](https://github.com/birdshao/xiaozhi-pet/issues/1)
- [#2 P1：宠物 UI 与墨水屏刷新验证](https://github.com/birdshao/xiaozhi-pet/issues/2)
- [#3 P2：离线宠物 MVP](https://github.com/birdshao/xiaozhi-pet/issues/3)
- [#4 P3：自建 AI 语音与宠物联动](https://github.com/birdshao/xiaozhi-pet/issues/4)
- [#5 P4：绘本、学习与养成](https://github.com/birdshao/xiaozhi-pet/issues/5)
- [#6 P5：家长管理、OTA、安全与长期维护](https://github.com/birdshao/xiaozhi-pet/issues/6)

Issue 与新阶段（V 系列）的对应关系见 [开发计划 §4](docs/DEVELOPMENT_PLAN.md#4-旧阶段与新阶段对照)。

## 快速入口：部署、刷机、配对

| 要做什么 | 先看这里 |
|---|---|
| **部署服务端**（pet-learning + 语音服务 + 公网入口） | [部署记录](docs/DEPLOY_PET_SERVER.md)（PVE 实际部署）· [S7 运维手册与验收清单](docs/SERVER_S7.md) · [公网入口](deploy/ingress/README.md) |
| **刷机 / 升级固件** | [首次刷写与恢复门禁](docs/hardware/FIRST_FLASH_PLAN.md) · [OTA1 试验记录](docs/hardware/OTA1_BOOT_TRIAL_2026-11-02.md) · [BIRDSHAO Runner 联调](docs/hardware/BIRDSHAO_RUNNER.md) · [官方基线](docs/hardware/OFFICIAL_BASELINE_20261025.md) |
| **设备配对**（设备 6 位码 ↔ 家长账号） | [服务端 S1：配对与设备凭证](docs/SERVER_S1.md)（家长在 `/parent/` 面板或 JSON API 兑换码） · [家长 Web 面板](docs/PARENT_PANEL.md) |
| **内容试点与 USB 更新 TF 卡** | [团团内容试点](docs/TUANTUAN_CONTENT_PILOT.md) · [USB 串口更新内容包](docs/TUANTUAN_USB_UPDATE.md) |

> 刷写、OTA 写入和任何改动 Flash 的操作，都需要先按文档确认备份与恢复步骤，并获得用户授权。

## 当前进度（2026-11-29）

以下按 `main` 上已合并的 PR 归纳，详细验收状态见 [开发计划](docs/DEVELOPMENT_PLAN.md)。

### 已合并到 main

- **固件基线**：纯官方 v2.5.2 固件已在真机 OTA0 启动（[记录](docs/hardware/OFFICIAL_BASELINE_20261025.md)）；默认 OTA 指向自建 pet server（#97、#98、#112）。
- **宠物固件与硬件驱动**：板上启动直接进入宠物模式（#79）；拨轮、姿态、时钟、温湿度、电源管理（#57、#62、#63）；首页状态栏（#56）、性格与记忆（#55）、记忆驱动话术（#76）；原子账本（#64）。
- **电子纸快刷验证**：SSD1677 17 类快刷矩阵两遍真机实测与光学归档（#128）；画质优化与累积预算待下一轮。
- **V8 养成与玩法**：共享活动列表（#102）、声音与作息计时（#105）、绘本升级（#106）、迷你游戏（#107）、照顾与成长（#108）。
- **V9 菜单深化（第 1 批 + 3A）**：内置旋律合成器（#118）、鹦鹉学舌变声（#119）、绘本书架（#121）、游戏开局口头规则（#122）、两层游戏菜单与今天推荐（#123）、照顾深化（#124）；完整方案归档于 [V9 菜单深化方案](docs/V9_MENU_DEEPENING_PROPOSAL.md)（#116，第 2 批与 3B–3D 待拍板）。
- **服务端与语音**：S0–S5 与 S7 部署包、公网 HTTPS 入口（#78、#91–#95、#99、#101）、家长 Web 面板（#104）、固定命令 `self.pet.request`（#77、#114）、**S6 开放问答**（#117）、唤醒词切换「你好团团」与语音唤醒/守卫四项修复（#120、#125–#127）、`voice_probe` 语音自动测试工具（#113）。
- **学习内容流水线与团团试点**：LCIR1 导入、KPB2 审核、三门数学课程 KPG1、真实中文配音与板端选课（#80–#90），以及团团内容试点、USB 串口安装 TF 内容包与课程完成反馈（#128）。
- **自测**：真机自测修复与 V8/V9 场景（#109–#111、#128）。

### 待做（需要下一轮开发、真机或用户决策）

- **SSD1677 快刷下一轮**：改善动态黑度；补测 16／32／48 帧累积预算；补充扫描中途退出、细节清晰拍摄与不同供电/温度条件。
- **V9 第 2 批拍板**：确认 [V9 菜单深化方案 §8](docs/V9_MENU_DEEPENING_PROPOSAL.md#8-需要用户拍板的事) 中的 `CareStore` 存储方案（a/b/c）后再实施 2A–2E。
- **真机与运维验收**：
  - 电池供电下实体 PWR 键、定时开机 USB 复测、4 灰度刷新与残影（[V1 验收](docs/hardware/V1_HARDWARE_ACCEPTANCE.md)）。
  - 喇叭实际声音确认与家长录音替换占位旋律（[V2 验收](docs/hardware/V2_HARDWARE_TRIALS.md)）；`voice_probe` 真机基线记录。
  - Lucky DDNS 与外网连通验证、光猫端口转发（[S7](docs/SERVER_S7.md)）。
  - 长稳、外壳装配、儿童安全红队（V7）。

## 开发阶段

板上实际有三向拨轮、QMI8658 姿态、PCF85063 时钟、SHTC3 温湿度、TG28 电源管理和 4 灰度电子纸（[完整配置](docs/hardware/BOARD_BASELINE.md#9-官方资料核对的完整硬件配置2026-11-02)）。

| 阶段 | 交付成果 | 状态 |
|---|---|---|
| V1 硬件能力验收 | 自检页 + 拨轮/传感器/时钟/电源/刷新实测 | 🔄 17 类快刷已实测，动态黑度/电源/4 灰度待续测 |
| V2 交互骨架 | 拨轮导航、首页动作条、选项语音播报、哄睡关机 | 🔄 代码与自动化试验完成，真机值守待做 |
| V3 作息与电源 | RTC 作息、定时开机问好、浅睡眠、低电量 | 🔄 代码已合并，3 天真机记录待做 |
| V4 体感、环境与内容 | 拿起/轻摇/倾斜、温湿度话术、灰度绘本、规则/体感游戏、内容试点 | 🔄 代码与试点包已合并，整本绘本与误报真机测试待做 |
| V5 个性与记忆 | 三种性格、记忆、记忆驱动话术、服务端同步 | 🔄 代码已合并，真机与清空验收待做 |
| V6 语音与家长 | BOOT 说话联动、固定命令、S6 开放问答、家长面板、`voice_probe` | 🔄 核心代码已合并，真机基线与开放问答安全验收待做 |
| V7 稳定与安全 | OTA 回滚、长稳、外壳、红队 | ⬜ 未开始 |

方案文档：[产品需求](docs/PRODUCT_REQUIREMENTS.md) · [技术架构](docs/ARCHITECTURE.md) · [开发计划](docs/DEVELOPMENT_PLAN.md)（逐项状态）· [决策 ADR](docs/DECISIONS.md)。

## 文档导航

- [产品需求（PRD）](docs/PRODUCT_REQUIREMENTS.md)：年龄、功能边界、安全与 MVP。
- [技术架构](docs/ARCHITECTURE.md)：模块职责、控制流、显示与音频、数据一致性。
- [详细开发计划](docs/DEVELOPMENT_PLAN.md)：阶段、任务编号、依赖、验收、风险和交付物，以及逐项状态。
- [接口与数据模型](docs/INTERFACES_AND_DATA.md)：设备事件、业务 API、状态迁移、资源包规范。
- [服务端方案](docs/V5_V6_SERVER_PLAN.md) 与各阶段文档：`SERVER_S0`–`SERVER_S7`。
- [测试及上游更新策略](docs/TEST_AND_UPSTREAM.md)：硬件测试、升级兼容、性能测量和 OTA。
- [架构决策记录](docs/DECISIONS.md)：为什么选择自建服务、如何减少与小智版本耦合。
- 显示实测：[SSD1677 测试矩阵](docs/EPD_FAST_REFRESH_TEST_MATRIX.md) · [2026-11-19 实测报告](docs/EPD_FAST_REFRESH_RESULTS_20261119.md) · [归档证据](docs/evidence/epd-fast-refresh/20261119/README.md)。
- 玩法与内容：[V8 养成](docs/V8_CARE_AND_GROWTH.md) · [V8 绘本](docs/V8_BOOKS.md) · [V8 小游戏](docs/V8_MINI_GAMES.md) · [V8 声音与作息](docs/V8_SOUND_AND_ROUTINES.md) · [V9 菜单深化方案](docs/V9_MENU_DEEPENING_PROPOSAL.md) · [学习内容流水线](docs/LEARNING_CONTENT_PIPELINE_QUICKSTART.md) · [团团内容试点](docs/TUANTUAN_CONTENT_PILOT.md)。
- 语音：[V6 语音固定命令](docs/V6_VOICE_COMMANDS.md) · [S6 开放问答](docs/SERVER_S6.md)。

## 仓库结构

```text
xiaozhi-pet/
├── README.md
├── CLAUDE.md                # 项目协作规则
├── docs/                    # 产品/设计/计划/协议/测试/硬件与快刷证据
├── firmware/                # 宠物应用组件与固件集成
├── services/pet_learning/   # 独立 Python 业务服务（API、配对、同步、面板）
├── deploy/                  # 服务端 compose、公网入口（ingress）等部署资料
├── content_pipeline/        # 学习内容导入与审核流水线
├── curriculum/              # 课程与团团试点内容索引
├── hardware/                # 硬件与外壳 CAD
├── integrations/            # 上游集成
├── tools/ · scripts/        # 内容、自测、快刷分析、语音探针与运维工具
├── tests/                   # 自动化测试
└── version-lock.json        # 上游版本锁定
```

## 上游与声明

- [ESP32 固件](https://github.com/78/xiaozhi-esp32)
- [Python 语音服务端](https://github.com/xinnan-tech/xiaozhi-esp32-server)
- [微雪开发板文档](https://docs.waveshare.net/ESP32-S3-ePaper-3.97/)

本仓库已有通过 CI 的 C++ 组件、服务端测试及真实 ESP32-S3 固件刷写/启动与快刷实测记录，但并不代表通过儿童产品安全审核、墨水屏最终画质体验或完整语音/硬件功能验收。儿童开放式 AI 对话须在家长参与下测试；上线前必须执行家长控制、隐私、输入/输出审核及失败降级验收。
