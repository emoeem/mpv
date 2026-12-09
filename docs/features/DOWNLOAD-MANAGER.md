# yt-dlp 下载任务管理功能说明

> 更新: 2026-11-18 (v2 下载器化)。实现: `scripts/online-download.lua` (mpv 交互层) + `online-media/download_manager.py` (队列执行器, 纯标准库)。
> 路线图 Phase 6: 下载与在线播放是两条独立流程。

## 1. 功能入口

| 入口 | 说明 |
|---|---|
| uosc 底栏 ⬇ 按钮 | 打开下载器菜单 (下表全部动作的入口) |
| 菜单首项「下载当前播放的流媒体」 | 一键下载当前流: URL 决策链 = online-media 页面 URL → 当前 path → 剪贴板 |
| 菜单「按画质下载」子菜单 | 最高 / 1080p / 720p / 480p 限制 (yt-dlp 格式选择串) |
| 菜单「仅音频」 | `ba/b` 最佳音轨 |
| `CTRL+ALT+w` | 等价于菜单首项 (快捷键) |
| `script-message-to online_download download <url>` | 程序化加任务 |
| `script-message-to online_download cancel-all` | 取消全部未完成任务 |
| 配置 | `script-opts/online_download.conf` (输出目录/格式/并发/cookies/归档) |

### URL 决策链 (为什么不能直接下载"正在播的地址")

B 站等站点播放用的是解析后的签名 CDN 直链, 直接交给 yt-dlp 会失败; 因此面板优先取
online-media 发布的原始页面 URL (`user-data/online-media/source-url`) 让 yt-dlp
重新解析页面, 与在线播放共用同一份页面来源。非在线播放时才用当前 path / 剪贴板。

### 孤儿防护

manager 带 `--mpv-pid`: 主循环检测父 mpv 存活, mpv 消亡 (含异常退出) 即收尾退出,
避免与新实例竞争同一 spool 的 status.json。

## 2. 行为 (路线图 10.1/10.2)

- **队列**: 顺序执行 (默认并发 1, 上限 2); manager 常驻直到 mpv 退出或队列空闲完成。
- **协议白名单**: 仅 http/https, URL 上限 2KB; Lua 与 Python 双层校验。
- **argv 数组**: 全链路无 shell; 测试断言含分号/引号/管道的 URL 原样作为单个参数传递。
- **凭据**: cookies 文件路径仅出现在 argv, 内容不进仓库/日志/状态文件。
- **播放列表**: 默认 `--no-playlist`, 不意外展开整季; 需要时 conf 改 `allow_playlist=yes`。
- **进度**: 解析 yt-dlp `--newline` 输出的百分比; 解析不出显示"进度未知", 不假装精确。
- **取消**: `cancel-<id>` 信箱文件 + SIGTERM; 0.3s 内生效, 子进程被 terminate/kill 收尾。
- **退出清理**: mpv shutdown 事件终止 manager, manager 兜底终止全部子进程 (不留孤儿)。
- **产物定位**: 优先信任 yt-dlp 行为; 兜底取任务期间新增的最新非 .part 文件。
- **状态**: `cache/online-download/spool/status.json` (完成任务保留最近 32 条) +
  `user-data/online-download` {running, active, done, failed, percent} + OSD 轮询。
- **历史**: `cache/online-download/history.jsonl` (逐任务追加, 含 URL/终态/产物路径)。
- **归档**: 可选 `--download-archive` 防重复下载; 同 URL 在队列/执行中重复提交判
  duplicate (测试锁定, 含同批连发场景)。

## 3. 测试 (tests/python/test_download_jobs.py, 10 项)

伪造 yt-dlp bash 桩端到端: 成功流/进度解析/进度未知/协议拒绝/同 URL 去重(含同批)/
运行中取消/SIGTERM 及时退出/argv 无注入/顺序执行/失败记录。运行:
`python3 -m unittest discover -s tests/python -v`。

## 4. 已验证与未验证

- 已验证: 队列/取消/进度/协议/去重/顺序/历史/退出收尾 (Mock 下载器)。
- 未验证: 真实站点下载 (依赖网络与目标站点, 由 yt-dlp 自身维护); Windows 侧
  PowerShell 剪贴板分支; 与 online-media 清晰度菜单的联动 (后续把
  `download-quiet <url>` 接入流质量菜单即可, 接口已预留)。

## 5. 已知限制

- 下载目录默认 `~/Downloads`, conf 可改; 不做磁盘空间预检 (yt-dlp 自身报错路径)。
- 暂无 uosc 任务列表面板 (OSD + user-data 已可读; 面板属 UI 增强)。
- 暂停任务未实现 (yt-dlp 断点续传依赖 .part 文件, 取消后重下即续传场景)。
