# 网络媒体源说明 (WebDAV / SMB / FTP)

> 更新: 2026-11-18 (路线图 Phase 7)。安全基线见 README「三平台部署」与 tests/python/test_network_security.py。

## 1. 能力矩阵

| 源 | 状态 | 实现 |
|---|---|---|
| WebDAV | **implemented v1** | `scripts/webdav-browser.lua` + `network-browser/webdav_client.py`（uosc 菜单浏览 + 播放） |
| SMB | **platform-supported** | 宿主 FFmpeg 构建含 smb 协议（deploy.py 自动探测），mpv 直接 `loadfile smb://server/share/file` 播放；目录枚举可用 smbclient，未做浏览器集成 |
| FTP/FTPS | platform-limited | 上游 file-browser 样例 addon（未启用，含 `curl -k`），见 §4 |
| Web 面板暴露面 | 加固完成 | simple-mpv-webui 默认回环监听 + 无认证警告（测试锁定） |

## 2. WebDAV（v1）

### 入口与配置

| 项 | 值 |
|---|---|
| 入口 | `CTRL+ALT+e`（`打开 > 流媒体 > WebDAV 目录浏览`） |
| 服务器 | `script-opts/webdav_browser.conf` 的 `server_url`（留空 = 功能关闭） |
| 凭据 | `files/webdav-credentials.txt` 第一行 `user:password`（files/ 已 gitignore） |
| 测试 | `tests/python/test_webdav_client.py`（10 项，Mock HTTP 服务器） |

### 安全口径（路线图 11.4 逐条对应）

- **TLS 校验默认开启**：`verify_tls=no` 才跳过（conf 显式声明，注释标明与 `curl -k` 同级不安全）。
- **凭据不进 URL**：播放用 `loadfile <url> options=http-header-fields=Authorization: Basic …`
  按文件传头，URL（进播放历史/path 属性）不含凭据；密码本体不进日志/stdout（测试断言）。
- **跨主机重定向拒绝**：Python 侧自定义 redirect handler，Authorization 头不得发往其他域（测试锁定）。
- **路径编码**：中文/空格/特殊字符 URL 编码完整处理（测试覆盖）。
- **只读**：PROPFIND/HEAD，不写服务器；只访问用户配置的服务器，无扫描行为。
- **超时**：全部请求 20s 超时；失败给结构化错误（OSD 展示原因）。

### 已知限制

- 只读浏览 + 播放；无上传/删除（路线图未要求）。
- 仅 Basic 认证（Digest 待需求）；自签名证书需显式 `verify_tls=no` 或把 CA 装进系统信任。
- 媒体后缀白名单置灰非媒体文件（列表仍完整展示）。
- Windows 侧分支存在（python 路径），实测 unverified。

## 3. SMB

- mpv 经 FFmpeg/libsmbclient 支持 `smb://` 直连播放：deploy.py「网络客户端」项会报告
  `FFmpeg smb 协议在列/不可用`（毫秒级探测，不发起真实连接）。
- 目录枚举：`smbclient -L //server` 可用（deploy.py 探测），尚未做成浏览菜单；
  浏览需求出现时按 WebDAV 同模式加 provider（ADR-0001 §3）。
- 凭据：mpv 侧可用 `smb://user:pass@…`，但会进 path 属性，推荐先 `smbtree/smbclient`
  确认可达后挂载（gvfs/KDE 服务）再播放本地挂载路径，或仅内网受信环境使用带凭据 URL。

## 4. FTP（上游样例）处置结论

- `scripts/file-browser/addons/ftp-browser.lua:59,61` 的 `curl -k` 属**未启用**的上游样例
  （实际启用 addon 目录是 `script-modules/file-browser-addons/`）。
- file-browser 属 manager.json `replace` 管控：不改上游文件；测试
  `test_ftp_insecure_addon_is_not_enabled` 锁定「启用目录不得指回样例目录」。
  若未来要启用 FTPS 浏览：先去 `-k` 或做成默认关闭的显式开关。
