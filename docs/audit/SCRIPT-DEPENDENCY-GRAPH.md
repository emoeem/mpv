# SCRIPT-DEPENDENCY-GRAPH.md: 脚本依赖与消息接口图

> 生成: 2026-11-18 Phase 0 静态扫描。mpv 将脚本名中 `-` 归一化为 `_` (uosc-subtitle-lines -> uosc_subtitle_lines)。

## 一、脚本清单分类

- scripts/ 顶层: 83 个 .lua + 3 个 .js
- 目录型: autosubsync/, file-browser/, simple-mpv-webui/, trakt-scrobble/, uosc/, uosc_danmaku/
- script-modules/: 21 个公共模块 + file-browser-addons/ (favourites, filter-paths, iso-loader, sort, url-decode, winsort)

第三方来源 (manager.json 管控 7 个 + 文件头判定):
- check 管控: uosc (5.13.0), uosc_danmaku (Yaozhi 血统), trakt-scrobble, simple-mpv-webui, mpv360.lua, equalizer-gui.lua, hdr-toys(shaders)
- replace 管控: file-browser, anime4k
- 文件头判定第三方: autoload/stats (mpv 官方系), thumbfast/evafast/sponsorblock_minimal (po5 系), simplehistory/simplebookmark (Eisa AlAwadhi), chapter-make-read/chapterskip/fix-avsync/open_dialog/hdr-mode (dyphire), chapter-list/cycle-commands/sub-select (CogentRedTester), command_palette/delete-current-file (stax76), drcbox, dyn_menu, inputevent, mpv-animated, mpv-cropscreen, persist_properties, sub_export, trackselect, pip, copy-paste-URL-optimized, slicing_copy, playlistmanager, autosubsync
- Yaozhi 自研/重写 (无上游头注释, 约 40 个): adaptive-quality, ai-interpolation, audio-passthrough, auto-fullscreen, auto-save-state, bilibili-account, blacklist-extensions, bluray-titles-menu, conditional-rightclick, content-adaptive, danmaku-blocklist, danmaku-diagnostics, dynamic-crop, episode-preferences, external-player, hdr-peak-percentile-guard, hdr-pipeline, history-bookmark, idle-branding-image, linux-video-policy, live-adaptive-quality, manager.lua, memo, music-mode, network-speed-badge, online-media, rife, screenshot-to-clipboard, seek-feedback, skip-segments, sleep-timer, startup-format-logos, stats-indicator, strm-loader, sub-fastwhisper, sub-wyzie, system-monitor, undoredo, uosc-subtitle-lines 等

## 二、input.conf 消息目标 (27 个, 全部可解析, 无死目标)

uosc(20 处), chapter_make_read(5), uosc_danmaku(4), simplehistory(4), undoredo(3), simplebookmark(3), chapterskip(3), trakt_scrobble(2), file_browser(2), 以及 danmaku-blocklist, danmaku_diagnostics, delete_current_file, dynamic_crop, hdr_pipeline, open_dialog, playlistmanager, screenshot_to_clipboard, sleep_timer, sponsorblock_minimal, sub_assrt, sub_export, sub_fastwhisper, sub_wyzie, system_monitor, command_palette, autosubsync, uosc_subtitle_lines

script-binding 目标: console/*, select/* (mpv 内置), stats/display-stats, uosc/keybinds|stream-quality|toggle-ui, mpv_chapters/tab, pip/toggle-pip, recentmenu/open, rife/toggle

注释遗留 (非活跃): quality_menu (input.conf:22), startup_format_logos (input.conf:338)

## 三、脚本间接口 (跨脚本消息 + 模块加载)

| 发起方 | 接口 | 接收方 |
|---|---|---|
| uosc | open-menu/close-menu/disable-elements/flash-* (约 20 文件) | 各脚本 |
| adaptive-quality.lua:637 / idle-branding-image.lua:102 | startup_window | startup_window.lua |
| adaptive-quality.lua:1591 <-> ai-interpolation.lua:978,2526 | 刷新 (双向) | 互为对端 |
| danmaku-blocklist.lua:78, online-media.lua:483,545 | uosc_danmaku | uosc_danmaku |
| memo.lua:1382 | dyn_menu | dyn_menu.lua |
| live-adaptive-quality.lua:108 | online-media | online-media.lua |
| hdr-mode.lua:300,393,529,627 | codex-open-black-level-menu / toggle-hdr-display | hdr-pipeline 链 |
| dyn_menu.lua:601,701 | menu-ready / menu-get-reply | 菜单协议 |

模块加载 (require/dofile/package.path):
- package.path 注入 `~~/script-modules/?.lua`: chapter-list.lua:56, command_palette.lua:155, edition-list.lua:58, sub-wyzie.lua:17, audio-passthrough.lua:13
- require: scroll-list (chapter-list:57, edition-list:59), extended-menu (command_palette:157), http-async (sub-wyzie:18), audio-switch-guard (audio-passthrough:14)
- dofile: yaozhi-i18n (20+ 脚本首行), yaozhi-persistence (persist_properties:5, simplehistory:322, simplebookmark:350, ai-interpolation:12), ai-background (ai-interpolation:130), startup-logo-bounds (startup-format-logos:8), online-media-router (online-media:7), subtitle-* 六件套 (sub-assrt:16-22), audio-stats-info (stats:41)

## 四、悬空引用 (静态扫描发现)

| 引用 | 位置 | 性质 |
|---|---|---|
| script-modules/stats-system.lua 不存在 | scripts/stats.lua:3900 | pcall 兜底, 运行时静默降级, 非崩溃; 建议清理引用或补模块 (Phase 1 审计用例覆盖) |

## 五、外部进程依赖 (29 个脚本)

- python3/venv: online-media.lua:39-130, bilibili-account.lua:13, linux-video-policy.lua:52-54, ai-interpolation.lua:602-637, rife.lua:51
- yt-dlp: online-media.lua:154
- curl: sponsorblock_minimal.lua:47-48, skip-segments.lua:369-371 (均未用 -k, 无 TLS 问题)
- ffmpeg: mpv-animated.lua:21,209, mpv-cropscreen.lua:20,619, sub_export.lua:26, command_palette.lua:1023-1025
- nvidia-smi: content-adaptive.lua:354, stats.lua:4244, system-monitor.lua:109
- 剪贴板: wl-copy (open_dialog:387, screenshot-to-clipboard:86), wl-paste/xclip/xsel (copy-paste-URL-optimized:184-185), pbcopy (open_dialog:460)
- powershell (Windows 分支): adaptive-quality:569, chapter-make-read:130,295, delete-current-file:75, history-bookmark:101,276, idle-branding-image:257, mpv-animated:66, rife.lua:51, manager.lua:192, open_dialog:226
- git: manager.lua:316-347 (mirror clone/fetch)
- hdr-mode 专用 exe: hdr-mode.lua:564-566 (script-assets/hdr-mode/hdr-shutdown-restore.exe, Windows)

## 六、file-browser addons 与 ftp-browser 现状

- 实际启用: script-modules/file-browser-addons/ 6 个 (script-opts/file_browser.conf:170 `addon_directory=~~/script-modules/file-browser-addons`)
- scripts/file-browser/addons/ 为上游自带样例, 未启用; ftp-browser.lua:59,61 含 `curl -k` (跳过 TLS 证书校验)
- 风险评估: 未启用, 不构成当前攻击面; 因 file-browser 属 manager.json mode=replace 上游管控, 本任务不修改该文件, Phase 7 以文档警示 + 启用目录隔离为处置
