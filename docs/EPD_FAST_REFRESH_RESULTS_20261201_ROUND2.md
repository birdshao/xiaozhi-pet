# 2026-12-01 SSD1677 快刷 Round 2 实测报告

对象：Waveshare ESP32-S3、3.97 英寸 SSD1677、800×480 单色屏。拍摄设备：LG V50 物理超广角镜头（`CameraId=2`、`2.18 mm`）、FHD 16:9 60 fps（`HDR 关`、`稳定记录关`）。本轮重点验证 [2026-11-19 实测报告](EPD_FAST_REFRESH_RESULTS_20261119.md) 之后入库的 Round 2 三项扩展目标：

1. **活跃扫描中途强制退出与恢复**（`epd_matrix_midscan_exit.pettest`）；
2. **动态黑度候选短波形对比**（工况 18 / 19 / 20 vs Round 1 基线工况 7）；
3. **16 / 32 / 48 / 64 帧连续无全刷累积衰减曲线**（工况 8、21、22、23、17）。

归档证据见 [docs/evidence/epd-fast-refresh/20261201/README.md](evidence/epd-fast-refresh/20261201/README.md)。

---

## 1. 活跃扫描中途退出（`epd_matrix_midscan_exit.pettest`）— 通过

- **报告**：[midscan-exit-report.json](evidence/epd-fast-refresh/20261201/midscan-exit-report.json)
- **结果**：`pass = true`、`mid_scan_abort = true`、`abort_phase = "mid_scan"`、`restored = true`、`selftest_done = true`。
- 在工况 5（中央黑白交替）活跃扫描第 **4 / 8 帧**中途注入真实 `DialPress` 长按，InputHub 识别 `DialLong` 后在当前帧结束后立即停止突发、断开模拟电源、执行全刷恢复并完成恢复后 32 字节双平面 RAM 校验（全程 38 次检查、1,168 个采样字节全部匹配；小窗刷新中位耗时 `69.78 ms`，BUSY 中位 `65.23 ms`，最大调度迟到 `97 us`）。

---

## 2. Round 2 动态黑度候选对比（工况 7 vs 18 / 19 / 20）

测试条件：SSD1677 面板温度 `27.5°C`（`raw=1b80`），100 ms 小窗预算内完成，统一采用 LABEL 后 `0.5–1.5 s` 与 OFF 后 `0.2–0.7 s` 的原始相机亮度窗口（[optical-report.json](evidence/epd-fast-refresh/20261201/optical-report.json)）。

| 工况 | 短波形参数（主驱动 / 保黑 / 写黑增强 / 预清白 / 总扫描） | 固定参考对比度保持率 | 动态新写块对比度（占全刷固定基线） | 对比图 |
| --- | --- | --- | --- | --- |
| **Case 7**（Round 1 基线） | 12 / 2 / 0 / 0（15 次） | `99.09%`（Pass 2: `94.69%`） | `68.18%`（Pass 2: `63.72%`） | [case-07](evidence/epd-fast-refresh/20261201/matrix-round2-case-07-burst-01.jpg) |
| **Case 18**（候选 A） | 12 / 2 / 2 / 0（15 次） | `97.32%` | **`83.04%`**（+14.86 pp） | [case-18](evidence/epd-fast-refresh/20261201/matrix-round2-case-18-burst-01.jpg) |
| **Case 19**（候选 B，胜出） | **14 / 2 / 2 / 0（17 次）** | **`97.32%`** | **`85.71%`**（**+17.53 pp**） | [case-19](evidence/epd-fast-refresh/20261201/matrix-round2-case-19-burst-01.jpg) |
| **Case 20**（候选 C） | 12 / 2 / 2 / 2（17 次，两阶段 LUT） | `94.69%` | `76.99%`（+8.81 pp） | [case-20](evidence/epd-fast-refresh/20261201/matrix-round2-case-20-burst-01.jpg) |

**结论**：**Case 19（14 次主驱动 + 2 次保黑期同步写黑，总计 17 次扫描）** 在 100 ms 预算内表现最优，将动态新写黑块对比度从基线的 `68.18%` 提升至 **`85.71%`**，同时静态黑保持率仍稳定在 `97.32%`。对应推荐常量已固化在 `epd_bench_matrix.h`（`kSsd1677RecommendedDriveScans = 14`、`kSsd1677RecommendedHoldScans = 2`、`kSsd1677RecommendedBlackBoostScans = 2`）。

---

## 3. 连续无全刷累积衰减曲线（8 / 16 / 32 / 48 / 64 帧）

| 连续帧数（对应工况） | 固定参考对比度保持率 | 外侧动态块对比度占比 | 对比图 |
| --- | --- | --- | --- |
| 8 帧（Case 8） | `100.91%`（Pass 2: `100.00%`） | `69.09%` | [case-08](evidence/epd-fast-refresh/20261201/matrix-round2-case-08-burst-01.jpg) |
| 16 帧（Case 21 b2） | `97.32%` | `66.07%` | [case-21](evidence/epd-fast-refresh/20261201/matrix-round2-case-21-burst-02.jpg) |
| 32 帧（Case 22 b4） | `95.54%` | `70.54%` | [case-22](evidence/epd-fast-refresh/20261201/matrix-round2-case-22-burst-04.jpg) |
| 48 帧（Case 23 b6） | `95.54%` | `74.11%` | [case-23](evidence/epd-fast-refresh/20261201/matrix-round2-case-23-burst-06.jpg) |
| 64 帧（Case 17 b8） | `94.59%` | `74.77%` | [case-17](evidence/epd-fast-refresh/20261201/matrix-round2-case-17-burst-08.jpg) |

**结论**：32 帧连续小窗刷新内静态对比度保持率维持在 `>= 95.5%`，且 32→48 帧趋于平缓，支持将保守清屏预算定为 **32 帧**（`kSsd1677RecommendedWindowRefreshBudget = 32`）。

---

## 4. 板上电气统计与 Pass 2 温控中止说明

- 已完成 **61 个执行组**（Pass 1 全部 **23/23 档** + Pass 2 **1–16 档**及 17 档前 6 组 48 帧）、**424 个更新帧**、**520 次 / 16,560 字节 RAM 采样 100% 匹配**；无掉帧、无显存错位。
- 电气耗时：总耗时最小/中位/最大 `69.43 / 79.68 / 140.48 ms`（140.48 ms 来自 250 ms 预算的四角全屏工况 16）；BUSY `65.15 / 75.26 / 85.39 ms`；小窗节拍中位 `100.007 ms`；最大调度迟到 `0.104 ms`（`104 us`）。
- **未宣称完整两遍通过**：开测时面板初始温度已达 `27.50°C`（`raw=1b80`），连续 7.8 分钟高频驱动后在 `(cycle=2, case=17, burst=7)` 处升温至 `28.50°C`（`raw=1c80`），触发固件 `20–28°C` 光学温控保护（`PET_EPD_SHORT_BENCH_SKIPPED reason=temperature`）并自动全刷恢复。严格报告器记为 `pass=false`；后续在 `22–25°C` 室温下补跑完整两遍即可完成 Round 2 两遍复现归档。
