# 媒体服务接入说明 (Jellyfin)

> 更新: 2026-11-18 (路线图 Phase 8 第一/二阶段 v1)。ADR: docs/architecture/ADR-0001-p1p2-模块实施策略.md §4。

## 1. Jellyfin（v1: 连接检索 + 播放接入）

### 入口与配置

| 项 | 值 |
|---|---|
| 入口 | `CTRL+ALT+j`（`打开 > 流媒体 > Jellyfin 媒体库`） |
| 服务器 | `script-opts/jellyfin.conf` 的 `server_url`（留空 = 功能关闭） |
| Token | `files/jellyfin-credentials.txt` 第一行（控制台 > API 密钥；files/ 已 gitignore） |
| 测试 | `tests/python/test_jellyfin_resolver.py`（10 项，Mock 服务器） |

### 功能（路线图 12.1 阶段一/二）

- 媒体库列表（/Users/me/Views）→ 条目浏览（Recursive + 分页 limit）→ Series 展开
  分集（/Shows/{id}/Episodes，S01E01 前缀）→ 播放。
- 搜索：`script-message-to jellyfin search <词>`（外部集成入口，测试覆盖 SearchTerm 传递）。
- 播放：Direct Play 优先（`/Videos|Audio/{id}/stream?static=true`），不发起客户端转码；
  转码能力交由服务器决策（路线图 12.1 第二阶段口径）。
- 进度回报：conf `progress_report=yes` 后每 30s POST /Sessions/Playing/Progress
  （默认关闭，路线图"用户可关闭"）。

### 安全口径（路线图 12.1/12.8）

- **Token 不进 URL**：经 `X-Emby-Token` 头 + mpv per-file `http-header-fields` 传递；
  URL/播放历史/path 属性不含 Token（测试断言，含 401 场景不回显 Token 值）。
- 只读检索；服务器离线/Token 失效/条目缺失均结构化报错（测试覆盖）。
- URL 协议白名单 http/https；只访问用户配置的服务器。

### 已知限制与边界（路线图 12.8 对应）

- 播放进度"已看"标记（/Sessions/Playing/Stopped）未接，仅周期 Progress；
- Seerr/请求流程不在此模块（路线图 12.2: 请求成功 ≠ 可播放，需独立服务接入）；
- TMDB 独立匹配未做（sub-wyzie 已含 TMDb 检索路径；独立海报墙属 UI 增量，需 ADR）；
- Navidrome/Subsonic：Subsonic API 简单，但音乐库交互应与 music-mode 协调后单独立项；
- 媒体服务器条目 ID 与本地文件 ID 不混用（server URL 不会进本地历史书签体系）；
- Windows/macOS 侧分支存在，实测 unverified。

## 2. 后续扩展路线（按 ADR-0001）

1. Seerr 请求接入（独立 Provider，请求态与可播态分离展示）。
2. Subsonic/Navidrome 音乐浏览（与 music-mode.lua 协调，复用 EQ 既有音频链）。
3. Audiobookshelf（书籍进度独立于 watch_later，需先验证服务器 API 授权模型）。
4. 播放上报补 Stopped 事件与已看标记同步。
