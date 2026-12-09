# V14 - V16 升级与运维指南（P0 + P1 + P2）

本文档面向工程研发与日常维护，汇总小智电子宠物（Waveshare ESP32-S3 ePaper 3.97 寸）V14 至 V16 三阶段升级的核心架构、TF 卡目录规范、家长面板 2.0 与 AI 绘本工坊流程、固件安全刷写红线，以及自动化质量验证命令。

---

## 1. 架构总览（P0 -> P1 -> P2）

| 阶段 | 版本 | 核心目标与交付 |
| :--- | :--- | :--- |
| Phase 1 (P0) | V14 | **性能、SRAM 加固与流式语音**：新增 TF 卡二进制索引缓存（`english.idx` / `books.idx` / `courses.idx`）；消除 FreeRTOS 栈溢出与 EPD DMA 内存抖动；实现 0ms 本地唤醒提示音、首页实况天气徽章、流式 LLM + TTS 管道及 Opus 音频缓存。 |
| Phase 2 (P1) | V15 | **亲子互动与家长控制面 2.0**：新增家长留言箱（Mailbox）与设备首页未读信封徽章；升级家长面板 Panel 2.0；支持按设备配置所在城市与语音播报偏好；新增 AI 绘本伴读助手。 |
| Phase 3 (P2) | V16 | **多学科内容扩容、AI 创作与编译期门禁**：扩容汉字自然（`16_hanzi_nature.kep`）与古诗经典（`17_poetry_classics.kep`）学习包；上线 AI 定制绘本工坊（Studio -> `KPB2` -> `SYNC_CONTENT`）；将跨平台 Xtensa 栈帧静态审计脚本接入 GitHub Actions CI。 |

---

## 2. TF 卡内容目录布局

设备运行期通过 SDMMC 挂载 TF 卡至 `/sdcard`，核心内容与二进制索引缓存布局如下：

```text
/sdcard/
|-- english/
|   |-- 01_*.kep ... 15_*.kep     # 500 词分级英语闪卡包（KEP1 格式）
|   |-- 16_hanzi_nature.kep       # V16 汉字与自然识字主题包（KEP1 格式）
|   |-- 17_poetry_classics.kep    # V16 经典古诗朗读主题包（KEP1 格式）
|   `-- english.idx               # 二进制索引缓存（加速冷启动与列表渲染）
|-- books/
|   |-- *.kpb                     # 离线绘本与 AI 定制绘本包（KPB2 格式）
|   `-- books.idx                 # 绘本架二进制索引缓存
`-- courses/
    |-- *.kpg                     # 互动学习课程包（KPG 格式）
    `-- courses.idx               # 课程列表二进制索引缓存
```

### 索引缓存工作机制
- **零扫描秒开**：启动或进入对应书架/词卡/课程界面时，优先读取 `english.idx`、`books.idx` 或 `courses.idx`，直接加载已验证的目录摘要，避免重复逐文件解析头部与 CRC。
- **自动校验与原子更新**：当检测到目录内目标文件数量、文件大小或时间戳发生变化（例如 USB 更新或 `SYNC_CONTENT` 同步新绘本）时，固件自动重扫目录，写入 `*.idx.tmp` 后原子重命名为正式 `*.idx`。
- **故障自愈**：若索引文件损坏或版本魔数不匹配，固件会静默丢弃旧缓存并回退全量扫描，不影响正常使用。

---

## 3. 家长面板 2.0 与 AI 定制绘本工坊工作流

家长登录面板后，可通过以下核心入口远程管理设备与内容：

1. **家长留言箱（`/parent/devices/{id}/mailbox`）**
   - 家长在网页端提交给孩子的文字或语音留言，也可删除或管理历史留言。
   - 设备通过周期状态同步拉取未读计数，在首页状态栏展示信封未读徽章；孩子可通过语音指令或按键收听团团朗读的留言。
2. **档案、城市与音色偏好（`/parent/devices/{id}/profile` 与 `/parent/devices/{id}/prefs`）**
   - 配置孩子昵称、作息规则、所在城市（同步驱动首页天气徽章与语音实况/预报天气查询）及播报偏好。
3. **AI 定制绘本工坊（`/parent/devices/{id}/studio`）**
   - 端到端链路：`家长在 /studio 输入主题与角色` -> `服务端生成故事文本、1-bit 墨水屏插图与语音配音` -> `打包为标准 KPB2 绘本包` -> `向设备下发 SYNC_CONTENT 指令` -> `设备拉取或通过 USB 写入 /sdcard/books/` -> `自动重建 books.idx 并在书架立即可读`。

---

## 4. 固件安全升级（OTA / `ota_1` at `0x410000`）红线与恢复清单

### 绝对红线（严禁触碰的 Flash 地址）
所有应用升级仅允许写入 **app-only 镜像**至 `ota_1` 槽位（偏移 `0x410000`）。严禁使用整片合并镜像（如 `merged-binary.bin`）覆盖以下受保护区域：

| 偏移地址 | 分区/用途 | 禁改原因 |
| :--- | :--- | :--- |
| `0x0` | Bootloader | 误刷或版本错配会导致板卡无法启动 |
| `0x8000` | Partition Table（分区表） | 破坏既有分区布局与数据对齐 |
| `0x9000` | NVS | 保存 Wi-Fi 凭据、设备绑定密钥、家长设置与本地成长账本 |
| `0xd000` | `otadata` | 记录当前激活的 OTA 启动槽位与回滚状态 |
| `0x20000` | `ota_0` | 出厂/基线回退镜像，作为紧急保底槽位保留 |

### 自测扇区清理红线（`0x7FF000`）
- 硬件自动化自测脚本（`PETSELFTEST1`）仅写入 `ota_1` 末尾保留的 4 KiB 扇区（`0x7FF000`）。
- 每次执行完真机自测后，**必须确认已擦除 `0x7FF000`**；若未擦除，设备每次重启都会重新触发自动化脚本，无法进入正常桌面。

### 升级与异常恢复检查清单
1. **核验产物**：确认仅使用 `release/xiaozhi-pet-esp32s3-app.bin`，并对照 `release/manifest.json` 校验 SHA-256，严禁刷写 `merged-binary.bin`。
2. **确认槽位与串口日志**：刷写 `0x410000` 后观察串口启动日志，确认芯片从 `ota_1` 正常启动且无 watchdog / stack-canary 重启。
3. **异常卡在自测循环时的恢复**：使用 `esptool` 单独擦除自测扇区（起始地址 `0x7FF000`，长度 `0x1000`），再硬复位即可恢复生产模式。
4. **崩溃现场回溯**：若串口出现 Guru Meditation / Backtrace，使用同一次 CI 或本地构建产出的 `xiaozhi.elf` 运行 `python tools/decode_panic.py` 还原精确调用栈。

---

## 5. 自动化质量验证与 CI 门禁命令

在合入代码、发布固件或完成服务端部署后，按需执行以下验证命令：

### 5.1 Xtensa FreeRTOS 栈帧静态审计（本地与 CI 强门禁）
防止大结构体或变长数组（VLA）撑爆 `pet_input` / `pet_rsnd` / `english_cards` 等任务的 FreeRTOS 栈空间（核心模块严格限制 `< 1024 B`）：

```bash
# 本地 Windows/Linux（自动搜索 PATH / IDF_TOOLS_PATH / ~/.espressif 下的 xtensa-esp32s3-elf-objdump）
python tools/audit_stack_frames.py

# 指定构建目录（GitHub Actions CI 在 espressif/idf:v6.1 容器内自动执行）
python3 tools/audit_stack_frames.py --build-dir "$GITHUB_WORKSPACE/.upstream/xiaozhi-esp32/build"

# 运行栈帧审计器与 CI 接线离线单元测试
python -m unittest discover -s tests -p "test_v16_stack_frame_audit.py" -v
```

### 5.2 服务端语音链路与安全护栏端到端验证
校验实时时间/日期/天气缓存、固定指令（`OPEN_ENGLISH` / `OPEN_READER` / `OPEN_GAME` / `GO_HOME`）、多轮闲聊、儿童隐私红队拦截以及 Opus TTS 缓存命中延迟：

```bash
python tools/voice_system_verify.py
```

### 5.3 真机硬件多套件 E2E 自动化 QA
通过 `0x7FF000` 注入 `PETSELFTEST1` 剧本，自动验证 500 词英语闪卡、游戏与 9 门课程、绘本阅读与护理休眠流程，并在退出时自动擦除 `0x7FF000`：

```bash
python tools/hw_e2e_qa.py
```
