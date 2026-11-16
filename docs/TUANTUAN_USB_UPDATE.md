# 团团 USB 免拔 TF 卡更新

适用于微雪 ESP32-S3-ePaper-3.97。首次需要安装带 USB 内容更新功能的 Pet 固件。后续把 FAT32 TF 卡留在板子里，通过原来的 USB 数据线传输已经生成的 `.kpg` 题包和 `.kpb` 绘本。

## 电脑端操作

运行以下命令时先关闭占用同一串口的监视器。`COM10` 是 Windows 端口示例，以设备管理器显示为准。

```powershell
python -m pip install pyserial
python -m tools.tuantuan_usb_update --port COM10 probe
python -m tools.tuantuan_usb_update --port COM10 upload card/games/animal_listen.kpg --activate
python -m tools.tuantuan_usb_update --port COM10 upload card/books/rainy_post_office.kpb
```

示例是台架包。真实内容走各自已有的审核和打包流程。`probe` 可确认固件支持上传且 TF 卡已挂载。绘本上传成功后可重新打开书架检查。`--activate` 将游戏设为下次启动使用，正常重启后在串口检查 `PET_GAME_PACK`。如果同名文件已存在，可用 `--id animal_v2` 或其他新版本名安装，已有文件继续保留。可用 `select animal_listen` 恢复选用仍保存在卡里的旧题包。

## 批量安装三套试点课程

用当前候选的成人审核文件分别构建 `post_office.kpg`、`animal_listen.kpg` 和 `picture_count.kpg`。每份 KPG 旁保留构建时生成的同名 `.manifest.json`。在仓库根目录执行以下命令。

```powershell
python -m tools.tuantuan_usb_update batch --dry-run releases/post_office.kpg releases/animal_listen.kpg releases/picture_count.kpg
python -m tools.tuantuan_usb_update --port COM10 batch releases/post_office.kpg releases/animal_listen.kpg releases/picture_count.kpg
```

本地预检核对 KPG1、内容 ID、SHA-256 和审核清单，可以离线运行。批量安装需要支持 `TUP1 CHECK` 的固件。电脑会先核对 TF 卡上的三个目标。已有同名文件的尺寸和 CRC32 相符时跳过，发现冲突会在写入前停止。遇到断线可以在重新连接后再执行同一命令，板端会清理未完成的暂存，已发布的包会重新核对。安装完成后正常重启，在游戏的双卡片入口选择课程。常规问答的启动设置仍由 `select` 管理。

## 写入与恢复

- 电脑按块发送，板子检查偏移、总长度和整包 CRC32。收到完整数据后先同步至 TF 卡，再回读校验 CRC32 并用固件原有的 KPG1 或 KPB 读取器验证格式。
- 板子只接受固定目录下的安全文件名。传输中的文件留在 `_tupstage`，超时或取消会清理当前临时文件。重新上传会覆盖对应格式的暂存文件。验证成功才发布到 `games` 或 `books`。
- 选择题包时先同步新的 `games/active.tmp`，再更新 `games/active.txt`。如果断电时只剩 `games/active.bak`，下次启动恢复读取上一份选择。已有音频读取器继续使用当前开机时选中的题包。
- 串口使用 Espressif 的 USB Serial/JTAG 驱动。设备保持现有串口接口和日志，不要求 TF 卡盘符或网络。CRC32 用于传输与文件完整性检查。

## 验收

仓库的学习内容 CI 运行 Python 上传端和 C++ 接收端的联调，覆盖两种包、非法路径、错位数据、校验失败、取消、原文件保护和选包断电恢复。真机验收时用测试音调包，记录 `probe`、安装结果、重启后的 `PET_GAME_PACK ... id=20022`，以及拨轮、屏幕和音频响应。
