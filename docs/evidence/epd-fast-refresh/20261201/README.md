# SSD1677 快刷 Round 2 实测证据（2026-12-01）

对象：Waveshare ESP32-S3、3.97 英寸 SSD1677、800×480 单色屏。测试日期按 Asia/Shanghai 记录。方案见 [测试矩阵](../../../EPD_FAST_REFRESH_TEST_MATRIX.md)，完整结论见 [Round 2 实测报告](../../../EPD_FAST_REFRESH_RESULTS_20261201_ROUND2.md)。

原始大体积 60 fps 录像保留在测试电脑，不纳入 Git；串口日志仅保留参与报告校验的 `PET_EPD_*`、`PET_DIAG_EPD_PHASE`、`PET_SELFTEST_*` 与 `PET_INPUT` 标记，不包含 Wi-Fi、配对地址或传感器隐私信息。

## 文件与结论

| 文件 | 内容 |
| --- | --- |
| [midscan-exit-report.json](midscan-exit-report.json) | 活跃扫描中途退出检查：**`pass=true`**、`mid_scan_abort=true`、`abort_phase="mid_scan"`（第 5 档第 4/8 帧中途长按退出并恢复，38 次 / 1,168 字节显存核对通过） |
| [midscan-exit-serial.log](midscan-exit-serial.log) | 扫描中途退出所需的有序标记日志 |
| [round2-pass1-and-temp-stop-code-report.json](round2-pass1-and-temp-stop-code-report.json) | Round 2 23 档运行板上报告：完成 61 组（第 1 遍 23/23 档 + 第 2 遍 1–16 档及 17 档前 6 组）、424 帧、520 次 / 16,560 字节 RAM 采样全部匹配；第 2 遍 17 档第 7 组因面板升温至 `28.5°C`（`raw=1c80`）触发温控保护中止，因此严格版 2 遍 `pass=false` |
| [round2-matrix-serial.log](round2-matrix-serial.log) | Round 2 23 档运行的有序标记日志（含 `PET_EPD_SHORT_BENCH_SKIPPED reason=temperature`） |
| [optical-report.json](optical-report.json) | LG V50 广角 60 fps 光学测量：第 1 遍全部 23/23 档 + 第 2 遍 16/23 档；含动态黑候选对比（工况 7 vs 18/19/20）与 8/16/32/48/64 帧累积曲线 |
| `matrix-round2-case-*.jpg` | 代表性前后对比标注图（工况 07、08、17、18、19、20、21、22、23） |

## 从仓库复核

```powershell
python -X utf8 -m tools.epd_matrix_report docs/evidence/epd-fast-refresh/20261201/midscan-exit-serial.log --interrupted --require-mid-scan-abort
```

该命令应返回退出码 `0`、`pass=true`、`mid_scan_abort=true`。

`round2-matrix-serial.log` 因第 2 遍触及 `28.0°C` 光学温控上限而在 `(2, 17, 7)` 提前恢复退出，严格报告器应拒绝将其判为完整两遍通过（退出码 `1`）。
