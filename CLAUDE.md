# 项目规则

- 本工程中对用户的所有回复一律使用中文（简体）。代码、标识符、命令和日志原文保持原样，不必翻译。
- 子会话（start_session 启动的会话）同样遵守本规则，汇报也用中文。

## 开发与联调提速规范

1. **Swarm 单集成分支合入（消除多 PR 串行 Rebase / CI 级联）**
   - 同轮 2 条以上并行分支不要逐个合入 `main` 触发 N 轮串行 Rebase 重跑 CI。
   - 先用 `python -m tools.swarm_integrate check-overlap --base origin/main <branch...>` 检查热点文件冲突（Display/EPD 补丁已独立拆分至 `scripts/p1_epd_bench_patch.py`，尽量避免多分支同时改动 `scripts/p1_integrate.py`）。
   - 由 `integrator` / `shepherd` 使用 `python -m tools.swarm_integrate merge --base origin/main --target integrate/<round> <branch...>` 合并至**单个集成分支**，跑一次全量 CI 后统一合入 `main`。
2. **媒体与语音包增量刷新（避免全量重跑 `edge-tts`）**
   - 仅修改排版、字号、构图或门户页面时，务必传入 `--images-only`（或 `--reuse-existing-wavs`）复用输出目录中已有的合法 WAV，跳过全部 TTS 合成。
   - 全量或增量合成语音时使用持久缓存目录（`--cache-dir`，默认 `edge`/`sapi` 已持久化到临时缓存目录，并发默认 `12`）。
3. **本地并行验证与 Worker 批量工具**
   - 批量跑仓库 Python 单测优先使用 `python -m tools.fast_check`（多核并发，自动规避 Windows `site-packages/tests` 遮蔽）。
   - 给 Swarm 编码 Worker 发 Brief 时，默认附上批量检索/编辑 CLI 用法（`node "C:/Users/bird/.gemini/config/plugins/agy-fast/dist/mcp-server.mjs" --cli ...`）以减少串行往返轮次。
4. **真机 + 手机联调标准化、本地增量编译与上下文卫生**
   - 本机 ESP-IDF `v6.1` 增量编译优先使用 `python -m tools.local_idf_build`（支持 `--epd-window` 启用 `CONFIG_KID_PET_EPD_WINDOW=y`、`--source-repo <path>` 指定工作树、`--watch` 保存即防抖热编译），仅按内容哈希同步变更文件并直跑 Ninja + `ccache`，改单文件编译验证约 10-30 秒；仓库已内置 `.agents/hooks.json`（`Stop` 自动编译门禁）与 `.githooks/pre-push`（通过 `git config core.hooksPath .githooks` 启用，自动拦截含固件报错的推送，可加 `SKIP_LOCAL_IDF=1` 紧急跳过）。
   - 手机相机切换（`epd-wide-60fps` / `v10-normal-30fps` / `restore-default`）、`adb` 后台常驻、MP4 `tkhd` 姿态修补、Media Foundation 音轨提取与 `dtr=False` 串口预检统一调用 `python -m tools.hw_phone_rig`，禁止现场反复手写内联 PowerShell 探测脚本。
   - 长周期软件开发切入真机联调前（或上下文超过 `200k tokens`），先执行 `/compact`；Plan-Execute 交接计划保持在 `500 tokens` 以内，避免超长流式输出拖慢切换节奏。
