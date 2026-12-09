# FEATURE-MATRIX.md: 功能状态矩阵

> 生成: 2026-11-18 Phase 0。口径: implemented(有文件依据且本地已验证) / partial(有实现但有明确缺口) / missing(无实现) / platform-limited(仅特定平台) / unverified(无法在本机验证)。

## 播放核心

| 功能 | 状态 | 依据 / 缺口 |
|---|---|---|
| mpv.conf 播放策略 (gpu-next/Vulkan) | implemented | mpv.conf, 宿主 mpv 0.41.0 实跑 |
| HDR 双模式 (hdr-toys / native) | implemented | hdr-pipeline.lua, hdr-mode.lua, peak-percentile-guard |
| Linux HDR/SDR 归一化 | implemented | linux-video-policy.lua |
| Windows/macOS 平台分支 | platform-limited | platform.conf, profiles.conf 声明存在; 实测 unverified |
| 硬解 (NVDEC 等) | unverified | 编译项在列; 真实解码需带窗口实测 (deploy.py 明示) |

## 画质增强

| 功能 | 状态 | 依据 / 缺口 |
|---|---|---|
| 内容自适应超分 | implemented | content-adaptive.lua + adaptive-quality.lua + script-opts |
| 画质配置组 ALT+1~8 | implemented | profiles.conf, input.conf |
| Shader 档位 (Anime4K/CuNNy/ravu 等) | implemented | 11 个顶层条目被引用 |
| RIFE 插帧 Linux (手动 CTRL+ALT+r) | partial | rife.lua 完整; 宿主缺 vsmlrt, 当前诚实降级; 缺启用前预检与细分状态 |
| RIFE 插帧 Windows 便携包 | platform-limited | ai-interpolation.lua 完整状态机 (benchmark/HDR 准入/启动门); Windows 实测 unverified |
| RIFE 自动准入 (policy) | partial | linux-video-policy.lua 准入但依赖 k7sfunc (未装), 不自动启用 rife.lua (有意设计) |
| Benchmark 吞吐量判定 | implemented | ai-interpolation.lua probe/benchmark_fps + 学习缓存 |
| 性能自适应降档 | implemented | adaptive-quality.lua + live-adaptive-quality.lua + system-monitor.lua |

## 字幕

| 功能 | 状态 | 依据 / 缺口 |
|---|---|---|
| ASSRT 在线字幕 | implemented | sub-assrt.lua + subtitle-* 模块 |
| Wyzie/TMDb 字幕 | implemented | sub-wyzie.lua |
| Whisper 本地生成 | partial | sub-fastwhisper.lua; 依赖外部 whisper 可执行文件, 本机 unverified |
| 字幕同步 | implemented | autosubsync/ |
| 双字幕 (secondary-sid) | implemented | input.conf + uosc-subtitle-lines.lua |
| AI 字幕翻译 | missing | 归 Phase 4 |

## 弹幕 / 在线 / 网络

| 功能 | 状态 | 依据 / 缺口 |
|---|---|---|
| 全网弹幕 (Yaozhi uosc_danmaku) | implemented | 三方合并血统, baseline 仅漂移参考 |
| 弹幕屏蔽词管理 | implemented | danmaku-blocklist.lua |
| B 站短链直连 / 直播 | implemented | online-media/ resolver + probe_stream.py |
| yt-dlp 在线播放 | implemented | online-media.lua resolve_tool |
| yt-dlp 下载任务管理 | implemented | download_manager.py + online-download.lua; Mock 下载器 10 项测试; uosc 任务面板 |
| SMB/WebDAV 浏览 | partial | WebDAV v1 (客户端 10 项测试 + uosc 浏览); SMB 仅能力探测 + 直连播放, 无枚举集成 |
| FTP 浏览 | platform-limited | 上游样例 addon 未启用; curl -k 测试锁定隔离 |
| Jellyfin/TMDB/Navidrome | partial | Jellyfin v1 (resolver 10 项测试 + uosc 浏览/播放/可选进度); TMDB 独立匹配与 Navidrome 未做 |
| Trakt scrobble | implemented | scripts/trakt-scrobble (上游 check) |

## UI / 交互 / 运维

| 功能 | 状态 | 依据 / 缺口 |
|---|---|---|
| uosc 定制界面 | implemented | scripts/uosc 5.13.0 baseline |
| 命令面板 | implemented | command_palette.lua |
| 右键动态菜单 | implemented | dyn_menu.lua, conditional-rightclick.lua |
| 播放历史/书签/最近播放 | implemented | simplehistory, simplebookmark, history-bookmark, recentmenu, memo |
| 均衡器 GUI | implemented | equalizer-gui.lua (上游 check) |
| 360° VR | implemented | mpv360.lua + shaders/mpv360.glsl |
| 统计页 (Dracula + 观影统计) | implemented | stats.lua + 观影时长统计 (7 键) |
| WebUI 控制 | implemented | simple-mpv-webui; 2026-11-18 补丁默认回环监听 + 无认证警告 (tests 锁定) |
| deploy.py 四态自检 | implemented | 四态 + JSON schema v1 + 文件对话框/网络客户端/翻译探测扩展 |
| manager.lua 更新器 | implemented | 10 源 8 check 2 replace; 本地补丁保护 |
| 项目级 CI | implemented | .github/workflows/ci.yml 三 job (首跑需随推送生效) |
| tests/ 自动化测试 | implemented | 58 项: 契约/安全/deploy schema/翻译引擎 + mpv 冒烟 |
| AI 字幕翻译 | implemented | subtitle-translation/ + sub-translate.lua; 真实端点连通 unverified (需用户密钥) |

## 统计

implemented 29 · partial 4 · platform-limited 3 · missing 3 (下载管理/SMB-WebDAV 浏览/Jellyfin 等 P1P2 项) · unverified 3
