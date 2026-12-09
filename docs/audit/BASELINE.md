# BASELINE.md: 只读审计基线冻结

> 生成: 2026-11-18 (Phase 0, 实施代理只读审计)
> 基线分支 `main` · HEAD `00856993f232dfa94c86c594843b0f5922c0695e` · 工作区干净 (无用户未提交修改)
> 远程: <https://github.com/emoeem/mpv.git>

## 1. 审计环境

| 项 | 值 | 证据 |
|---|---|---|
| 审计执行位置 | distrobox Ubuntu 容器 (文件直写宿主 `~/.config/mpv`) | 容器内 luac5.1 / node 校验 |
| 真实播放环境 | 宿主 CachyOS, 经 `distrobox-host-exec` 探测 | 见 §2 |
| mpv | v0.41.0 · libplacebo v7.387.0 · FFmpeg n9.0.2 | `mpv --version` |
| 会话 | Wayland (niri), gpu-context=waylandvk 在 mpv 列表 | `mpv --gpu-context=help` |
| GPU | NVIDIA GeForce RTX 4050 Laptop 6 GB · 驱动 620.70.06 | nvidia-smi |
| 硬解编译项 | nvdec / cuda / vaapi / vulkan / vdpau / qsv / amf / rkmpp / v4l2m2m + copy 变体 | `mpv --hwdec=help` |
| 音频 | PipeWire 1.6.11 (pactl info 确认) | deploy.py |
| Python | 宿主 3.14.10 / 容器 3.14.4 | deploy.py |
| VapourSynth | 宿主可导入; **vsmlrt 缺失**; k7sfunc 缺失 | 宿主 `find_spec` |
| yt-dlp | 2026.10.26 | deploy.py |
| Deno | 2.9.8 | deploy.py |
| 剪贴板 | wl-copy + wl-paste + xclip | deploy.py |

mpv 冒烟测试约束: mpv 只存在于宿主机, 容器内只能做静态检查 (luac5.1, node --check, python 编译); 任何 mpv 启动类验证必须经 `distrobox-host-exec` 在宿主执行。

## 2. deploy.py 基线输出 (宿主实跑, 2026-11-18)

```text
汇总: available 15 · degraded 1 · unavailable 0 · unverified 1   退出码 0
唯一 degraded: RIFE 补帧 (rife.lua 在, vapoursynth 可导入, 但 vsmlrt 缺失)
唯一 unverified: 硬解运行时 (编译列表不等于驱动实解, 需带窗口按片源实测)
```

## 3. 仓库规模快照

| 目录 | 文件数 | 大小 | 说明 |
|---|---:|---:|---|
| scripts/ | 86 顶层 + 6 目录脚本 | 约 9 MB | 222 个 .lua (含子目录) + 4 个 .js |
| script-modules/ | 26 | 186 KiB | 21 个公共 Lua 模块 + file-browser-addons 目录 |
| script-opts/ | 74 | 150 KiB | |
| shaders/ | 444 | 54.9 MiB | 仅 Anime4K, hdr-toys 带授权文件 |
| script-assets/ | 675 | 65.2 MiB | startup-format-logos 占 64 MiB |
| fonts/ | 11 | 212.1 MiB | MFGA 125 MiB (gitignore); LXGW 双字重 41 MiB 已弃用仍保留 |
| icc/ | 4 | 2.5 KiB | 4 个标准色域 ICC |
| archive/ | 252 | 114.1 MiB | unused-shaders-20260927 占 108.5 MiB |
| vs/ | 15 | 14 KiB | RIFE/SVP/MVT/DRBA/UAI 等 .vpy 模板 |
| online-media/ | 9 个 .py | 含 runtime venv | bilibili-cookies.txt 为凭据文件, 须确认 gitignore |
| cache/ files/ | 1888 | 42 MiB | 运行时数据, gitignore |

## 4. 已确认的核心能力 (文件依据)

| 能力 | 实现 | 状态 |
|---|---|---|
| uosc 主界面 | `scripts/uosc/` (5.13.0 baseline 定制) + `script-opts/uosc.conf` | implemented |
| 全网弹幕 | `scripts/uosc_danmaku/` (Yaozhi V1.0.9-2 血统) + blocklist/diagnostics | implemented |
| HDR 双模式 | `scripts/hdr-pipeline.lua` / `hdr-mode.lua` / `hdr-peak-percentile-guard.lua` / `linux-video-policy.lua` | implemented |
| 内容自适应超分 | `scripts/content-adaptive.lua` + `adaptive-quality.lua` (1714 行) | implemented |
| 插帧 (Linux 路径) | `scripts/rife.lua` (CTRL+ALT+r 手动开关) + `linux-video-policy.lua` 准入控制 | **degraded** (宿主缺 vsmlrt/k7sfunc, 回退原生帧率, 诚实降级已实现) |
| 插帧 (Windows 便携包) | `scripts/ai-interpolation.lua` (3114 行: TensorRT HQ 包检测, benchmark, HDR 准入, 启动门, 学习缓存) | implemented (Windows); Linux 上 `runtime_ready()` 因 Windows 路径恒 false, `ai-available-backends=none` (行为正确) |
| 双字幕 | secondary-sid 配置 + uosc-subtitle-lines | implemented |
| 在线字幕 | sub-assrt / sub-wyzie / sub-fastwhisper / autosubsync / subtitle-* 六件套模块 | implemented |
| 播放历史/书签 | simplehistory / simplebookmark / history-bookmark / recentmenu / memo | implemented |
| 文件浏览 | file-browser (mode=replace 上游) + script-modules/file-browser-addons/ 6 个 addon | implemented |
| 均衡器/音频 | equalizer-gui / drcbox / music-mode / audio-passthrough | implemented |
| 统计与监控 | stats.lua (Yaozhi i18n) + system-monitor + network-speed-badge + stats-indicator | implemented |
| Web 控制 | simple-mpv-webui (mode=check 上游) | implemented (监听地址安全性待 Phase 7 核查) |
| 部署自检 | deploy.py 四态 + FIRST-RUN.md | implemented |
| 第三方更新器 | manager.lua + manager.json (10 源, 8 check / 2 replace) | implemented |
| 在线媒体 | online-media/ Python venv resolver (bilibili/douyin/youtube/live) | implemented |
| 项目级 CI | 无 (.github/ 不存在) | **missing**, 归 Phase 1 |
| tests/ 测试目录 | 无 | **missing**, 归 Phase 1 |
| AI 字幕翻译 | 无 (仅搜索/生成/同步) | **missing**, 归 Phase 4 |

## 5. 已知限制与风险 (Phase 0 确认)

1. **vsmlrt 未安装**: Linux RIFE 链路 (rife.lua) 与 deploy.py 均诚实降级; 系统包由用户自行安装 (本任务只出清单)。
2. **rife.lua 无启用前预检**: 运行时缺失时靠 mpv 移除滤镜后回退 (vf observe 已实现), 但用户看到的是"初始化失败"而非"依赖缺失"原因, Phase 3 补预检与 reason 状态。
3. **`script-modules/stats-system.lua` 悬空引用**: `scripts/stats.lua:3900` 引用但文件不存在 (pcall 兜底静默降级, 非崩溃)。
4. **linux-video-policy 与 rife.lua 检测栈不一致**: policy 检 `k7sfunc`, rife.lua 实际用 `vsmlrt`; policy 是准入控制器, 不自动启用 rife.lua (有意设计, 注释已说明)。
5. **ftp-browser.lua `-k`**: 上游样例 addon (未启用, 实际启用目录是 script-modules/file-browser-addons/), `scripts/file-browser/addons/ftp-browser.lua:59,61` 用 `curl -k`; Phase 7 需按"默认不启用 + 文档警示"处理, 不直接改上游 replace 管控文件。
6. **Windows/macOS 未实测**: PORTABILITY-AUDIT.md 已如实标注; 本机无环境, 维持 unverified。
7. **fonts/ 内 LXGW 双字重 (41 MiB) 已弃用** (UI-FONTS.md 2026-10-04 起), 保留未删, 属资源治理候选, 删除需用户授权。
8. **shaders/ 36 个顶层条目仅 11 个被引用** (30.6%), 约 20 个小目录零引用, 属候选迁移 archive, 需用户授权。
9. **online-media/bilibili-cookies.txt 在工作区**, 是否入 .gitignore 需核查, 凭据不得入库。

## 6. Phase 0 验收

- [x] 未修改任何现有配置或资源 (本阶段仅新增 docs/audit/)
- [x] 每项能力有文件依据或标注未验证
- [x] 三个 audit/ 检查实跑全部 PASS (audit_bindings 244 键 0 重复 0 死目标; readme_keys PASS; theme_colors PASS, 未知色 55 处供人工判断)
- [x] 用户未提交修改: 无 (工作区 clean)
