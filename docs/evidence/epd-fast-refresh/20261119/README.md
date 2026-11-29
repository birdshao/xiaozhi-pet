# SSD1677 快刷实测证据（2026-11-19）

对象：Waveshare ESP32-S3、3.97 英寸 SSD1677、800×480 单色屏。测试日期按 Asia/Shanghai 记录。方案见 [17 类测试矩阵](../../../EPD_FAST_REFRESH_TEST_MATRIX.md)，结论见 [完整实测报告](../../../EPD_FAST_REFRESH_RESULTS_20261119.md)。

本目录将可复核数据收进仓库，避免报告只指向测试电脑上的临时目录。原始大体积录像保留在测试电脑，没有纳入 Git；文件名、字节数和 SHA256 见 [artifact-manifest.json](artifact-manifest.json)。

## 文件与结论

| 文件 | 内容 |
| --- | --- |
| [matrix-code-report.json](matrix-code-report.json) | 两遍板上检查，`pass=true`；48 组、320 更新帧、410 次 RAM 检查／13,040 个采样字节 |
| [matrix-serial.log](matrix-serial.log) | 生成上述报告所需的有序 EPD、自测、输入标记 |
| [matrix-exit-report.json](matrix-exit-report.json) | 独立退出检查，`pass=true`；观察等待期间长按、停止和恢复 |
| [matrix-exit-serial.log](matrix-exit-serial.log) | 退出检查的输入、停止、恢复和 RAM 标记 |
| [optical-report.json](optical-report.json) | 17 档各两遍固定参考测量，共 34 项；另列无法判断的中间累积窗口与未映射的退出录像 |
| [camera-matrix-timing.json](camera-matrix-timing.json) | 视频启停及工况标记的宿主时间，用于离线窗口定位 |
| [environment-restoration.json](environment-restoration.json) | 板外测试环境恢复结果，不含调试密钥 |
| [restored-loop-check.log](restored-loop-check.log) | 恢复原循环后再次观察到其运行标记 |
| [attempt-1-failed-serial.log](attempt-1-failed-serial.log) | 第一次运行在第 7 档因预算中止的标记 |
| [attempt-2-failed-serial.log](attempt-2-failed-serial.log) | 第二次运行在第 17 档第五组因预算中止的标记 |
| [attempt-2-partial-optical-report.json](attempt-2-partial-optical-report.json) | 第二次运行已完成工况的历史光学数据，不替代正式两遍结果 |
| `matrix-pass-*-case-*-burst-*.jpg` | 正式结果对应的 34 张标注前后对比图 |

串口归档保留相关标记的原始顺序、时间戳和数值，省略不参与这些检查的启动／传感器输出。光学报告只把绝对视频、图片路径换成文件名，测量值没有更改。历史部分报告的对比图未复制，其数值与限制说明保留在 JSON 中。完整原始文件继续保留在本机工作目录 `tuantuan-epd-bench`。

## 从仓库复核板上结果

在仓库根目录运行，报告器只读归档日志，不访问开发板：

```powershell
python -X utf8 -m tools.epd_matrix_report docs/evidence/epd-fast-refresh/20261119/matrix-serial.log
python -X utf8 -m tools.epd_matrix_report docs/evidence/epd-fast-refresh/20261119/matrix-exit-serial.log --interrupted
```

两条命令均应返回退出码 0 和 `pass=true`。两个历史失败日志应被报告器拒绝；不能把失败片段当作完整矩阵通过。

## 复核图像测量

光学分析需要 `opencv-python`、`numpy` 和清单中两段完整原生视频。将视频放在本机指定目录后，从仓库根目录运行，例如：

```powershell
python -X utf8 -m tools.epd_matrix_optical --timing docs/evidence/epd-fast-refresh/20261119/camera-matrix-timing.json --video matrix-pass-1=C:/captures/native-20261119_213558.mp4 --video matrix-pass-2=C:/captures/native-20261119_213919.mp4 --output C:/captures/epd-reanalysis
```

正式结果统一使用 LABEL 后 0.5–1.5 秒、OFF 后 0.2–0.7 秒的窗口，并记录 0.9 秒时间对齐不确定性。测量原始相机亮度，不对每帧分别拉伸黑白范围。

`measured` 表示取得可用采样，不代表整项画质通过。细线、棋盘格和窄保护位的光学完整性受分辨率限制；观察到 8 次黑白变化也不能单独证明每帧在 100 ms 内达到稳定黑度。退出测试发生在观察等待阶段，不是扫描过程中强制中止。

## 代表性图像

- [无补偿的固定画面](matrix-pass-2-case-03-burst-01.jpg)
- [固定画面保持两次](matrix-pass-2-case-04-burst-01.jpg)
- [交替更新保持两次](matrix-pass-2-case-07-burst-01.jpg)
- [连续 64 帧后的最终状态](matrix-pass-2-case-17-burst-08.jpg)

![连续 64 帧：全刷基线与最终停稳画面对比](matrix-pass-2-case-17-burst-08.jpg)
