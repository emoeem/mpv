# 更新记录

## 2026-11-18（第十一轮）· 暂停大标志改为短暂闪烁

用户反馈：暂停时中央一直驻留大暂停标志（uosc `pause_indicator=static`），不需要。

- `script-opts/uosc.conf` `pause_indicator` 由 `static` 改为 `flash`：暂停/恢复瞬间
  大图标闪现 0.3s 即淡出，不驻留。想完全不显示可在同文件改 `pause_indicator=no`。
- 截图门控、下载器、向导配置均不受影响。

## 2026-11-18（第十轮）· 截图门控终极版：estimated-vf-fps 帧展示信号（零日志）

用户 4K AV1 实机仍见 1~3 条 `No frames`：定位到 `vo-configured`/`video-params`/
`osd-dimensions` 全部**先于首帧展示**翻转，任何基于它们的门控都会漏过
configure→首帧子间隙。

- 真正与首帧展示同步的信号：**`estimated-vf-fps > 0`**（VO 实测帧率，仅帧被展示后
  非零）。三处截图门控（screenshot-smart / startup-format-logos 两采样器 /
  screenshot-to-clipboard）全部切换为：
  `vo-configured 且 (estimated-vf-fps > 0 或 (暂停 且 time-pos 非空))`
  —— 播放中等帧流动，暂停时 seek 完成即安全（time-pos 已就绪）。
- 实测（AV1 1080p60）：**播放起播窗口 0 条日志且自动截图成功落盘；暂停起播 0 条
  日志且截图成功**。此前实测证明 time-pos 单独门控更糟（已回退），中途试过的
  vo-configured 单门控（残留 1~2 条）也被本版取代。
- 已知非问题：日志里 `[ffmpeg/demuxer] partial file / error reading packet` 为
  B 站 CDN 瞬时读错误，mpv 自动恢复，与配置无关。

## 2026-11-18（第九轮）· 新功能产品化收口：向导配置 + 登录流 + 翻译完善

用户要求 WebDAV/Jellyfin/翻译与下载器同等完善（菜单内配置、不手改文件）。

### 翻译（AI 字幕）菜单完善

- 目标语言子菜单：简中/繁中/EN/JA/KO 一键切换，经 yaozhi-persistence 写回
  `script-opts/subtitle_translation.conf`（保留注释与其它键）。
- 「完成后自动挂载字幕轨」开关（默认开）：完成后 `sub-add <译文> auto` 追加为可用
  轨道（不覆盖用户当前主/次字幕选择），j/k 即切；开关状态同样持久化。

### WebDAV 登录向导（菜单内配置）

- 未配置指引菜单新增「添加服务器（向导）」：`mp.input.get` 逐项输入 服务器地址/用户名/
  密码 → server_url 经 yaozhi-persistence 写回 conf、凭据写入
  `files/webdav-credentials.txt`（已 gitignore）→ 自动进入浏览。
- 修复向导两处隐患：`open_browse`/`open_config_guide` 前向声明（载入顺序竞态）、
  URL 合法性校验（无效地址取消向导并提示）。

### Jellyfin 登录流（用户名/密码直达）

- `resolve_jellyfin.py` 新增 `login` 子命令：POST `/Users/AuthenticateByName`，
  用户名/密码仅经请求体；401 映射为「用户名或密码错误」（不再误报 Token 无效）。
- `jellyfin.lua` 新增登录向导：服务器/用户名/密码逐项输入 → 登录 → 令牌写入
  `files/jellyfin-credentials.txt`（密码不留任何持久化痕迹）→ 服务器地址持久化 →
  直接进入媒体库菜单。Mock 测试新增登录成功/失败两路径（密码不回显断言）。

### 截图残余降噪 + SponsorBlock 网络韧性

- `startup-format-logos.lua` 采样门控升级为 `vo-configured + has_video_geometry()`
  双条件（视频参数与 OSD 尺寸已知才采样）。
- `sponsorblock_minimal.lua` curl 加 `--retry 2 --retry-all-errors`
  （实机 curl(35) TLS 瞬时故障自动重试，属网络侧瞬时问题）。

### 验证

108 项测试 OK（新增 Jellyfin 登录两路径）· 三审计 PASS · luac5.1 全量 OK ·
宿主冒烟 PASS。残余说明：起播 configure→首帧子间隙仍可能出现 1~2 条 vo 层
`No frames` 瞬态日志（mpv 内核打印，Lua 无法屏蔽；截图/徽标功能均自愈不受影响）。

## 2026-11-18（第八轮）· 截图问题终极定位：起播自动采样才是元凶 + 全入口接管

用户再次实机反馈：B 站 4K AV1 起播时仍出现 3 条 `No frames available`。

### 终极定位（二分法实机确认）

- 禁用 `startup-format-logos.lua` 后错误归零 → **元凶不是用户按键，而是该脚本的
  「片头 encoded-bar 检测」**：它在文件加载时用 `screenshot-raw` 采样 3 次找黑边
  锚点，4K 网络流首帧窗口内必失败（紧跟硬解启用行、先于 `VO:` 行，与用户日志逐行吻合）。
- 此前所有轮次的用户日志（3 条报错）都是它，用户按键截图反而已被上轮修复覆盖。

### 修复

- `startup-format-logos.lua` 两处采样器加首帧门控（`vo-configured` 检查，未就绪推迟
  采样不消耗预算）+ 失败补偿重试（configure→首帧子间隙失败不烧采样次数，各带 40 次
  上限防死循环）。实测：AV1 1080p60 15s 播放 `No frames` = **0 条**。
- `screenshot-smart.lua` 升级：固定 3s 重试窗口不够（4K 流首帧窗口更长）→ 改为
  **20s 截止时间 + vo-configured 门控**；实机验证 file-loaded 后 0.2s 触发
  （首帧前）→ 自动重试 → 成功落盘。
- 截图入口全量接管：uosc 设置菜单 Screenshot 项、CTRL+s（window 截图）改走
  screenshot-smart；`screenshot-to-clipboard.lua` 的 screenshot-to-file 内嵌
  同款等待重试（重排函数定义顺序修调用时序）。

### 残余（如实说明）

configure→首帧的极短子间隙内仍可能出现 1~2 条 vo 层日志：只要发出截图命令 mpv 就会
打印，Lua 层无法屏蔽；功能不受影响（自动重试后成功）。实测同场景从「3 条报错且截图
失败」变为「0~2 条瞬态日志且截图自动完成」。

### 验证

107 项测试 OK · 三审计 PASS · luac5.1 全量 OK · 宿主冒烟 PASS · 宿主端到端
（起播窗口触发 → 自动重试 → 落盘成功）。

## 2026-11-18（第七轮）· 下载器产品化：一键下载当前流 + 画质菜单 + 孤儿防护

用户反馈：下载功能应该像真正的下载器，能直接下载当前播放的流媒体，而不是只显示面板。

### 下载面板 v2（下载器优先的菜单结构）

- **首项 = 「下载当前播放的流媒体」**，一键即下。URL 决策链（关键：B 站等签名 CDN
  直链不能直接喂 yt-dlp，必须让它重新解析页面）：
  1. online-media 播放中 → `user-data/online-media/source-url`（原始页面 URL）
  2. 非在线播放 → 当前 path（http/https 直链）
  3. 都没有 → 剪贴板
  菜单首项 hint 显示实际命中的来源与 URL。
- **按画质下载子菜单**：最高画质 / 1080p / 720p / 480p 限制（标准 yt-dlp 格式选择串
  原样传给下载器）；**仅音频**快捷项（`ba/b`）。
- 任务队列区块保留（逐项进度/点击取消），全部取消/打开输出目录/刷新。
- 修生产 task_id 碰撞隐患：秒级时间戳+随机数在连点时可互覆，改 微秒+序列号。

### 孤儿 manager 防护（宿主实测出现过）

- 实机验证时观察到 mpv 被杀后 manager 孤儿残留、与新实例竞争同一 spool
  （status.json 互相覆盖）。manager 新增 `--mpv-pid`：主循环检测父 mpv 存活，
  消亡即收尾退出（Windows 上 os.kill(pid,0) 不可靠，交由 mpv 侧 abort 收尾）。
- 修复 manager 缺 `import os`（补 pid 检测时单测立即抓到 NameError）。
- 新增 2 项单测：死 pid 快速退出 / 活 pid 持续运行。

### 真机链路验证

桩 yt-dlp 临时接管 conf 走完整链（面板消息 → spool → manager → 产物落盘 →
status/history 更新）实测 done；已还原 conf（yt-dlp / ~/Downloads）。
页面 URL 优先路径依赖的 `user-data/online-media/matched|source-url` 即用户会话中
清晰度菜单正在读取的同一批属性（实机已在工作）。

### 验证

107 项测试 OK · 三审计 PASS · luac5.1 全量 OK · 宿主冒烟 PASS。

## 2026-11-18（第六轮）· 实机反馈：按钮菜单化 + uosc 探测修复 + 图标缩小

用户实机反馈三件事：① 点下载按钮报「下载面板需要 uosc 界面（当前不可用）」；② 图标太大；
③ 想要每颗按钮点开是菜单式交互。

### ① uosc 探测误报修复（真 bug）

- 根因：四颗新按钮的脚本用 `user-data/uosc/version` 判 uosc 存在，而 uosc **从不发布**
  该属性 → 判定恒 false。uosc 真正的存在信号是其载入时广播一次 `uosc-version`
  （main.lua:4）+ 载入时无条件写入 `user-data/uosc/dock-animation-mode`（main.lua:1400）。
- 首版修复尝试 `mp.get_script_names()`，实机探针立即抓到 **该 API 在 mpv 0.41 Lua 中
  不存在**（`attempt to call field 'get_script_names' (a nil value)`），弃用。
- 最终方案（双信号，载入顺序无关）：载入即注册 `uosc-version` 广播监听 + 点击时回退
  查询 `user-data/uosc/dock-animation-mode`。四个脚本统一。
- 实机验证（IPC 驱动四条按钮消息路径）：`user-data/uosc/menu/type` 逐一命中
  online_download / sub_translate / webdav_guide / jellyfin_guide，回退分支 0 次触发。

### ② 图标缩小

`script-opts/uosc.conf` `controls_size=40` → `32`（全底栏统一缩小，保持一致性）。

### ③ 按钮全面菜单化

- **AI 翻译**按钮改为开菜单：开始翻译 / 取消任务（含状态）/ 目标语言与模型 / 密钥状态 /
  配置说明（新增 `menu` 与 `cancel` 消息）。
- **WebDAV / Jellyfin** 未配置 server_url 时，点击弹出「配置指引菜单」（分步说明 +
  打开配置目录 + 重新检查并浏览），不再是裸 OSD 一闪而过。
- **下载任务面板**保持菜单（本就是）。

### 验证

105 项测试 OK · 三审计 PASS · luac5.1 全量 OK · 宿主冒烟 PASS。

## 2026-11-18（第五轮）· uosc 底栏功能按钮 + 性能基准与测量结论

### uosc 底栏新增四颗功能按钮（用户要求的功能入口前置）

controls 视频行在相机按钮后新增（Material Icons Rounded 标准图标，语法与既有
「去黑边」按钮同构）：

| 按钮 | 图标 | 动作 |
|---|---|---|
| 下载任务面板 | download | `script-message-to online_download menu`（点列表项取消任务） |
| AI 翻译当前字幕 | translate | `script-message-to sub_translate translate-current` |
| WebDAV 目录浏览 | cloud | `script-message-to webdav_browser browse` |
| Jellyfin 媒体库 | video_library | `script-message-to jellyfin browse` |

未配置 server_url/密钥时点击给出 OSD 配置指引（不静默失败）。uosc 解析 0 错误；
四个目标脚本消息均已注册且冒烟加载通过。

### 性能基准（docs/testing/PERF-BASELINE.md + tests/integration/perf-check.sh）

新增可复跑基准脚本（启动到首帧 / 播放丢帧 / 截图耗时 / 脚本加载分解，宿主机执行）。
实测结论（RTX 4050 / Wayland 144Hz / mpv 0.41）：

1. **播放 AV1 1080p60：零丢帧、满帧 60fps、GPU 12%**，无优化必要；
   4K 高负载由 content-adaptive 掉帧/热降档自动覆盖。
2. **截图 webp 压缩 6 → 16ms、4 → ~0ms**：均为异步离播放路径，不构成瓶颈，
   保持 6（质量优先），不做无意义降级。
3. **启动到首帧：完整配置比空配置慢约 1.0~1.5s**；mpv.conf 解析仅 75ms，
   其余为 100 个功能脚本初始化（均摊 9.5ms/个，与 demux 并行，无单点大头）。
   懒加载化属架构改造（收益 1s 级、回归风险高），记录为 ADR 可选项不盲改。
4. 基准脚本自身缺陷修复：测试片无音轨时 `--frames` 不受音频时钟约束（数秒放完
   导致读数竞态），测试片混入静音轨钉住实时节奏；截图段加超时护栏。

## 2026-11-18（第四轮）· 实机反馈修复：截图等待首帧重试 + webui 监听显示

实机反馈：B 站 4K AV1 流（vulkan-copy 硬解）按截图键报
`[vo/gpu-next] No frames available to take screenshot of, is a file loaded?`。

### 诊断（宿主 mpv 0.41 实机复现）

- 根因不是硬解/编解码组合：vulkan-copy + AV1 + 全配置下播放中截图正常。
- 可稳定复现的失败窗口 = **起播首帧渲染前**（约 2s，配置加载/硬解协商/VO 重建期间）
  与在线流清晰度切换重建 VO 的窗口：此时 VO 无帧可取，`screenshot` 命令直接报错，
  mpv 无重试机制。用户报错的 3 次连按全部落在这个窗口（报错紧跟硬解启用行）。
- 附带澄清：日志里 `Using hardware decoding (vulkan-copy)` 在 `--hwdec=no` 下也出现，
  是 thumbfast 缩略图子进程（自身 hwdec=auto）的日志混入主实例 stdout，属预期。

### 修复

- 新增 `scripts/screenshot-smart.lua`：截图等待首帧 + 有界重试（默认 6 次 × 0.5s，
  `script-opts/screenshot_smart.conf` 可调），重试期间 OSD 提示；耗尽后明确告知
  「视频尚未出帧」而不是裸报错；换文件/停止自动放弃等待。
- 接管入口：input.conf `s`（有字幕）/ `S`（无字幕）、uosc 控制栏相机按钮
  （`command:photo_camera:script-message-to screenshot_smart take`）。
  逐帧连拍（ALT+s/S）与 window 延迟截图（CTRL+s/S）保持原生行为。
- 实机验证：起播 0.5s 内触发，第 1 次失败 → 自动重试 → 帧就绪后成功落盘。

### webui 监听提示串修正

上一轮把绑定地址改为 127.0.0.1 后，启动提示仍显示 `192.168.x.x:8060`（上游用
getsockname 出口 IP 拼 listen 串），误导为局域网监听。改为显示实际绑定地址。

## 2026-11-18（第三轮）· 缺失内容补全：Phase 7 WebDAV/SMB + Phase 8 Jellyfin + 翻译扩展 + uosc 面板 + guard 热输入

### Phase 7 · 网络媒体源（docs/features/NETWORK-SOURCES.md）

- 新增 `network-browser/webdav_client.py`（纯标准库只读 WebDAV 客户端）：PROPFIND/HEAD、
  Basic 认证、TLS 校验默认开启（`--no-verify-tls` 显式才跳过）、**跨主机重定向一律拒绝**
  （Authorization 头不得外泄）、中文/空格路径完整编码、207 multistatus 解析
  （命名空间无关 + displayname 回退）。10 项 Mock 服务器测试。
- 新增 `scripts/webdav-browser.lua` + `script-opts/webdav_browser.conf`：
  `CTRL+ALT+e` uosc 菜单浏览（上级目录/目录导航/媒体后缀白名单置灰）；
  播放用 `loadfile <url> options=http-header-fields=Authorization:…` 按文件传凭据，
  URL/播放历史/path 属性不含密码（测试断言）。
- **SMB 能力探测入 deploy.py**：`ffmpeg -protocols` 毫秒级探测 smb 协议（不发起真实
  连接），宿主实测「FFmpeg smb 协议在列」→ mpv `smb://` 可直连播放；目录枚举
  （smbclient）与 WebDAV 同模式留作后续 provider。

### Phase 8 · Jellyfin v1（docs/features/MEDIA-SERVICES.md）

- 新增 `online-media/resolve_jellyfin.py`（纯标准库只读 resolver）：媒体库列表/条目
  检索/搜索/Series 分集展开（S01E01 前缀）/Direct Play stream URL/进度回报子命令。
  **Token 经 X-Emby-Token 头，绝不进 URL/日志/stdout**（测试断言含 401 不回显）。
  服务器离线/Token 失效/条目缺失结构化报错。10 项 Mock 测试。
- 新增 `scripts/jellyfin.lua` + `script-opts/jellyfin.conf`：`CTRL+ALT+j` 三级 uosc
  菜单（媒体库 → 条目/剧集 → 播放）；Direct Play 原样直出不发起客户端转码；
  进度回报 conf 默认关（开启后每 30s POST /Sessions/Playing/Progress）；
  `search <词>` 消息预留外部集成。

### 翻译引擎扩展

- **WebVTT 支持**：VTT 解析/写回（WEBVTT 头/NOTE/STYLE/REGION 逐字保留、cue 设置
  逐字保留、小时可选时序、逗号毫秒容错），`parse_file` 按内容自动识别；4 项测试。
- **DeepL Provider**（官方 `/v2/translate`，免费层默认）：text 数组顺序对齐（API 契约，
  区别于 LLM 顺序不可信）、条数不匹配判失败、403/456 不重试、429/5xx 退避重试；
  CLI `--provider deepl`（base_url/model 对 deepl 可省略）；Mock 5 项测试。

### UI 与联动补全

- **uosc 下载任务面板**：`下载任务面板` 菜单（右键 打开 > 流媒体），逐任务状态/进度
  点击取消、全部取消/刷新/打开输出目录；无 uosc 回退 OSD。
- 流质量菜单联动：`打开 > 流媒体` 菜单体系在 input.conf `#menu:` 注释中已含下载入口。

### adaptive-quality guard 热输入（Phase 5 收尾）

- `content-adaptive.lua` 发布采样温度到 `user-data/content-adaptive/gpu-temp`；
- `adaptive-quality.lua` guard 接入热输入：读 system-monitor / content-adaptive 两处
  快照（**不自采样**，无新增子进程），连续 `thermal_guard_bad_samples` 次超阈值按
  性能压力同路径降档（reason=thermal），恢复仍走 guard 既有 good-sample 路径且要求
  温度回落（防抖动）；传感器缺失不猜。契约测试锁定三处数据源。

### 开发中由测试抓出并修复的真缺陷

1. **下载队列去重顺序竞态**：task 文件按 uuid 文件名排序使后提交者先处理、先提交者
   反被判 duplicate；改为按落盘 mtime 排序（先到先得，路线图 10.4 行为明确）。
2. DeepLProvider 缺 `model` 属性导致缓存键构造崩溃。
3. Mock WebDAV 夹具双重闭合标签 / redirect 与 broken 路径未含 base 子路径前缀。

### 验证

单测 105 项全绿（75→105：WebDAV 10 + Jellyfin 10 + DeepL 5 + VTT 4 + 契约 1）；
三审计 PASS；luac5.1 全量 OK；宿主 deploy 探测生效（FFmpeg smb 在列）；
宿主 mpv 0.41 冒烟 PASS（含 webdav-browser/jellyfin/online-download 全部新脚本加载）。

## 2026-11-18（第二轮）· 全库审阅修复 + Phase 5 热降档 + Phase 6 下载管理器

### 审阅修复（上轮交付的 9 处缺陷）

1. **sub-translate.lua 键位提示错误**：三处 `CTRL+ALT+t` 应为 `CTRL+ALT+n`（t 已被「复制当前时间」占用）。
2. **sub-translate.lua 漏传 `--status-file`**：CLI 从未被告知进度落点，Lua 轮询永远空转（真 bug）。
3. **sub-translate.lua Lua 作用域陷阱**：`status_file` 在 `start()` 之后才 `local` 声明，
   函数内读到全局 nil（argv 构造会崩）；`credentials_path` 一并改为先声明。
4. **mpv-smoke.sh 阶段 1 日志未检查**：idle 阶段的脚本加载错误之前不参与判定，已纳入。
5. **deploy.py 模型目录枚举**：`iterdir()` 权限异常会炸掉整个自检，已兜底。
6. **翻译 Provider 重试判定**：从解析消息字符串改为 `ProviderError.retryable` 属性
   （消息含 "HTTP" 时字符串判定会误伤）；补 `--json-mode` 选项（默认关，部分兼容端点
   对 response_format 返回 400）。
7. **ASS `\h` 硬空格未保护**：进占位符保护表；纯 `\h` 行不再进入翻译队列。
8. **翻译缓存无上限**：SQLite 缓存加 LRU 式淘汰（默认 20 万条，`max_entries` 可调），
   路线图 14.2「缓存必须有容量上限」。
9. **sub-fastwhisper `os.execute` 字符串拼接**：改为 subprocess argv 数组（路径含空格/
   引号断裂 + 注入面）；模型路径/语言/可执行文件改 conf 可配；顺带发现
   `script-opts/sub_fastwhisper.conf` 是写给从未存在的 faster-whisper/GPT 变体的死配置
   （api_key 为空无泄露），按实际实现重建。input.conf 里指向 `sub_fastwhisper
   sub-translate` 的死注释行（历史死键）移除。

### Phase 5 增量（ADR-0001 路线，docs/features/QUALITY-BUDGET.md）

- `system-monitor.lua` 采样期间发布 `user-data/system-monitor` 快照（GPU 温度/利用率/
  功耗 + CPU 温度 + 来源），消费方需自带兜底采样。
- `content-adaptive.lua` 新增热降档：温度连续超阈值 → 与掉帧降档共用档位降一档；
  滞回 + 冷却双向控制；传感器缺失保持现状不猜；采样优先读 system-monitor 快照，
  缺失时 AMD 走 sysfs、N 卡 10s 异步 nvidia-smi（仅在增强会话激活期间采样）。
- adaptive-quality 的 guard FSM 未接入热输入（属性所有权复杂，回归风险高），
  留待带桩 A/B 实测后单独立项（QUALITY-BUDGET.md §3）。

### Phase 6 下载任务管理器（docs/features/DOWNLOAD-MANAGER.md）

- 新增 `online-media/download_manager.py`（纯标准库队列执行器）：spool 信箱通信
  （task-*.json / cancel-* / status.json）、顺序执行（并发上限 2）、协议白名单
  （http/https）、argv 数组无 shell、进度解析失败即"未知"、完成任务保留在状态快照、
  SIGTERM 兜底终止子进程、历史 JSONL、同 URL 队列内去重（含同批连发）。
- 新增 `scripts/online-download.lua` + `script-opts/online_download.conf`：
  `CTRL+ALT+w` 抓当前网络流 URL（本地文件读剪贴板）/ `download` 消息接口 /
  cancel-all / status OSD；shutdown 事件收尾不留孤儿。
- 测试 10 项（伪造 yt-dlp bash 桩端到端）：开发中修复 3 个设计缺陷
  （stdout 读阻塞使取消失灵 → 读线程与主轮询分离；spool 只在任务间隙扫描 →
  主循环轮询；完成任务被提前清出状态 → 保留快照）。

### 验证

单测 75 项全绿（58+10 下载+7 新增）；三审计 PASS；luac5.1 全量语法 OK；
宿主 mpv 0.41 冒烟 PASS（含本轮全部新脚本加载）。

## 2026-11-18 · 实施路线图落地：CI 测试体系 + 插帧预检状态机 + AI 字幕翻译引擎 + WebUI 回环加固

按《mpv-Emo 完整能力补强与产品化实施计划》完成 Phase 0（只读审计）至 Phase 4（AI 字幕翻译），
Phase 5-9 输出 ADR 评估（`docs/architecture/ADR-0001-p1p2-模块实施策略.md`）。

### Phase 0 · 审计基线（docs/audit/ 六份报告）

- 新增 `docs/audit/`：BASELINE / FEATURE-MATRIX / DEPENDENCY-MATRIX / RESOURCE-INVENTORY /
  SCRIPT-DEPENDENCY-GRAPH / TEST-BASELINE。关键结论：shaders/ 36 个顶层条目仅 11 个被引用；
  archive/ 114 MiB 中 unused-shaders 占 108 MiB；fonts/ 内 LXGW 双字重 41 MiB 已弃用未删
  （均为资源治理候选，删除需用户授权，本次未动）。
- `script-modules/stats-system.lua` 悬空引用确认为 Windows 专属可选 provider（stats.lua
  内 pcall + 平台守卫），不是死代码。

### Phase 1 · CI 与测试体系

- 新增 `.github/workflows/ci.yml`（static-and-tests / linux-integration / windows-static 三 job，
  最小权限 `contents: read`，说明见 `docs/testing/CI.md`）：luac5.1 全量语法、node --check、
  compileall、三个 audit/ 脚本、unittest。首次运行需随仓库推送生效。
- 新增 `tests/`：config 契约（跨脚本 user-data 属性、script-modules 引用、include 目标）、
  网络安全（curl -k 白名单扫描、硬编码凭据扫描[上游公开客户端凭据按文件白名单]、URL 凭据、
  shell=True、WebUI 回环绑定）、deploy.py schema 与只读性、mpv 冒烟脚本
  `tests/integration/mpv-smoke.sh`。共 58 项，全绿；故障注入（植入假密钥）验证门禁会红。
- 冒烟在宿主 mpv 0.41 实机跑通（idle 加载 + ffmpeg 生成测试片解码 60 帧）。
- **实机冒烟抓到并修复真 bug**：`uosc_danmaku/modules/render.lua:466` 对
  `mp.get_property_number('display-fps')`（vo=null 等场景返回 nil）再包一层 `tonumber`
  导致 Lua error 崩溃循环；修复为直接判 nil。

### Phase 2 · deploy.py 扩展

- 新增探测项：文件选择（zenity/kdialog/PowerShell/osascript 分支）、网络客户端
  （curl TLS 后端解析、smbclient、gvfs 挂载）、RIFE 证据扩展（k7sfunc、模型目录落点、
  onnxruntime 可导入性）。
- 宿主实测：available 17 · degraded 2 · unverified 1（RIFE 缺 vsmlrt、翻译缺密钥，均为
  用户自配项）。

### Phase 3 · RIFE 插帧真实可用性

- `scripts/rife.lua` 新增启用前运行时预检（`python3 -c "import importlib.util ..."` argv 数组
  子进程，Windows 回退 `py`）：确定缺失 → `degraded` 状态 + 明确原因 OSD，不再往滤镜链塞
  必死的滤镜；无法判定（如无 python）→ `preparing` 走原流程，最终以 mpv 初始化为准。
- `user-data/rife` 状态机扩为 `off / preparing / active / degraded / failed`（新增 `state` /
  `reason` 字段）；`active/model/multi` 原字段保持不变（uosc Timeline 胶囊契约，有测试锁定）。
- 宿主 IPC 实测（vsmlrt 缺失场景）：toggle 后 `state=degraded` + 精确原因，vf 链干净无假启用。
- 新增 `docs/features/INTERPOLATION.md`：三链路职责、状态机、安装清单（用户自装）、
  装包后复验步骤。

### Phase 4 · AI 字幕翻译引擎

- 新增 `subtitle-translation/`（纯标准库 3.9+）：providers（openai-compatible，429/5xx 指数
  退避）/ core（parser、ass_protector、chunker、cache、translator）/ cli.py。
- 保护与写回：时间轴/序号/样式区/Comment 逐字保留；`{\...}` 标签与 `\N` 占位符保护还原
  （丢失标签按原序回填行尾）；绘图事件不翻译；结构异常行原样保留；CRLF/BOM/编码自动识别；
  输出 `<名字>.<语言>.<后缀>`，原字幕逐字节不动，输出已存在需 `--force`。
- 校验与缓存：响应 id 精确对齐（禁顺序对齐，重复/缺失/多余 id 均判失败）；SQLite 逐 cue
  缓存（键含 provider/model/语言/prompt 版本），重复任务零 API 请求（有测试）；
  SIGTERM 取消 exit 130 不写半成品。
- 新增 `scripts/sub-translate.lua` + `script-opts/subtitle_translation.conf`（**不含密钥**；
  密钥在 `files/subtitle-translation/credentials.txt` 或环境变量
  `MPV_SUBTITLE_TRANSLATION_API_KEY`）+ `CTRL+ALT+n` 绑定（进行中再按取消）+ OSD 进度轮询
  （`cache/subtitle-translation/status.json`）+ `user-data/sub-translate` 状态。
- 测试 36 项（含 Mock HTTP 服务器端到端：成功/401 不重试/429 恢复/5xx 耗尽/无效 JSON/
  缺 cue/重复 cue/超时/取消/缓存复用/Unicode/损坏输入）。测试驱动修复引擎 4 个真 bug
  （SRT 块 id 冲突、ASS 前置字段丢失、malformed/drawing 行处理、响应 JSON 包装异常）。
- 文档：`subtitle-translation/README.md` + `docs/features/SUBTITLE-TRANSLATION.md`。

### 安全修复（Phase 7 专项提前）

- **simple-mpv-webui 默认绑定 0.0.0.0 全网卡且无认证**（局域网任何设备可全权控制播放器）。
  本地补丁：新增 `bind_address` 选项默认 `127.0.0.1`（`script-opts/webui.conf` 显式声明），
  非回环且无 htpasswd 时启动打安全警告；需要局域网访问时显式改回并配认证。
  上游为 manager.json check 管控，补丁以注释标记。
- ftp-browser.lua 的 `curl -k`：确认为未启用的上游样例 addon（实际启用目录是
  `script-modules/file-browser-addons/`），不改上游文件，以测试锁定「启用目录不得指回样例目录」。

### 已知限制

- 插帧吞吐量 benchmark 仅 Windows 便携包链路实现；Linux 手动链路无预基准（依赖初始化失败回退）。
- 翻译进度为批次粒度；真实 Provider 端点连通性待用户配置密钥后按文档 §7 复验。
- GitHub Actions 首跑需随仓库推送生效（本次未获推送授权）。

## 2026-11-17（第三轮）· libass emoji 回退修复（fontconfig 侧）

实机冒烟发现：视频标题含 emoji（🐋，U+1F40B）时 libass 反复告警
「fontselect: failed to find any fallback with glyph 0x1F40B」且 OSD 里 emoji 空白。
根因（读 libass 0.17.5 `ass_fontconfig.c` 确认）：回退列表 = `FcFontSort(sans-serif +
outline=true, trim=true)`，按顺序取第一个含该字形的字体；纯位图的 Noto Color Emoji
被拿到后轮廓渲染失败即告警（装不装 noto-fonts-emoji 都一样，mpv.conf 原注释
「libass 不做 emoji 回退」说的就是这个）。fontconfig 的 `emoji` 通用族链也是
Color 优先（/etc/fonts/conf.d/60-generic.conf），单色矢量字体永远轮不到。

修复（均在仓库外字体环境，仓库内仅改一行过时注释）：
- 下载 google/fonts 单色 Noto Emoji（矢量轮廓；VF 经宿主 fontTools 实例化
  wght=400 为静态，规避 VF 命名实例的族名匹配异常）至
  `~/.local/share/fonts/NotoEmoji/NotoEmoji-Regular.ttf`。
- 新增 `~/.config/fontconfig/conf.d/96-mfga-emoji-outline.conf`：把 Noto Emoji 以
  `append_last + binding=strong` 挂进 sans-serif 链尾。实测约束：`binding=weak`
  会被 FcFontSort 的 trim 剔除（其字符集被排位更前的 Color 覆盖），必须 strong/same；
  strong 后 Noto Emoji 升至排序第 4 位，成为回退扫描里第一个含 emoji 的轮廓字体。
- 实测：mpv 渲染含 🐋 字幕，回退告警 23 → 0；回归检查 `fc-match sans-serif`
  仍 MFGA、CJK 缺字回退仍 MFGA、显式请求 Noto Color Emoji 不受影响（桌面彩色
  emoji 保持原样，仅 libass 场景改用单色轮廓版）。
- `mpv.conf:99` 过时注释（「libass 不做 emoji 字体回退」）同步改写。

### 回修（宿主机实测抓到）

- **统计页第 2 页（渲染步骤与耗时）打开即崩**：卡片化改造时 `append_perfdata(nil,
  nil, true, sections)` 传入空 header，而函数循环前的表头 prelude 无条件对 `h` 取
  长度（`attempt to get length of local 'h' (a nil value)`）。修复：`sections_out`
  模式跳过 prelude（表头/说明行已并入各 section）。带桩单测覆盖三种调用模式
  （卡片化/常驻页/overview 回退路径）与卡片行内容（说明行并入、紧凑数字、合计行）。

## 2026-11-17（第二轮）· 统计页可读性 + 死键修复 + 四项新功能

实机截图暴露统计页可读性问题（轨道页打印原始 CDN URL、快捷键页原样输出 `#menu:`/`#@state=`
注释、页眉左缘裁切），顺带全库体检后批量修复死键与隐患，并落地四项新功能。

### A. 统计页可读性（`scripts/stats.lua` + `script-opts/stats.conf`）

1. **翻译器加固**：`auto_translate_text` 模糊循环原先 `text:gsub(en, zh, 1)` 把英文键当
   Lua 模式使用（未闭合 `(` 的键靠替换串不含 `%1` 侥幸通过，`[" sec)"]` 这类带孤立 `)`
   的键命中即抛 `invalid pattern capture`，属潜在渲染炸点）。改为 plain `find` + 子串拼接。
2. **轨道页 URL 缩短**：新增 `shorten_remote_name()`（剥 query、深层路径折叠为
   `主机/…/文件名`、仍超长首尾省略），应用于轨道 title/external-filename 与文件名展示；
   新选项 `track_url_max_length=96`。
3. **快捷键页重构**（`get_kbinfo_lines`）：`#menu: A > B > C` 顶层段作分组标题、末段作
   显示名（替代英文命令名分组），`#@state=` 等注解剥除；原始命令降级为标签色并截断
   96 字节（`truncate_utf8` 保证多字节安全）。行不再超宽，解决页眉页脚左缘裁切的
   主因（快捷键页是唯一全 `\q2` 不换行页面，超宽事件 bbox 会把整块内容撑出画布）。
   键列每行重置正文字色，降色说明不泄漏。`/` 搜索仍按原始 key/cmd/comment 匹配。
4. **轨道页卡片化**：`track_info` 改走概览页 `fit_overview` 管线（文件信息一节 + 每条
   选中轨道一节，节标题按类型命名、多条同类型带序号；`add_track` 加 `no_header` 参数
   避免类型头重复）；`fit_overview` 双栏分配推广为奇偶交替（对概览页 4 节行为完全等价）；
   `print_page`/徽标的 `key_page_1` 门控改为按 `overview_panels`（每次渲染重建，天然按页
   隔离），轨道页同样获得卡片底板与胶囊徽标。旧版外观路径保持原排版。
5. **观影统计页（第 7 页）**：见功能段。页脚 entries 改显式键名映射（观影=7 插在轨道与
   帮助之间），帮助页键位清单同步。
6. **渲染/缓存/帮助页卡片化**（第二轮补齐，实机截图暴露这三页仍是一整块大卡片）：
   `vo_stats` 新帧/重绘各一张卡（`append_perfdata` 增加 `sections_out` 卡片化输出分支；
   数字列改紧凑 `241/277/296` 分隔并弃用 `%5d` 等宽补位：它依赖 font_mono，而本配置的
   font_mono 是比例字体根本补不齐；单位说明行并入首卡）、`cache_stats` 缓存信息/范围
   两张卡（顺带解决单面板回退把图表 bbox 一起框进去导致的"卡片比文字宽"）、
   `troubleshooting_stats` 每个帮助主题一张卡；无数据/终端/旧版外观路径保持原排版。
   stats.conf 图表配色从 Catppuccin（青填充紫描边）换成 Dracula（紫填充 #BD93F9、
   描边 #44475A、底 #21222C）。第 0 页（内部性能信息）保留专用多栏布局未动。

### B. 死键与隐患修复

1. **`CTRL+ALT+b` SponsorBlock 开关复活**：`sponsorblock_minimal.lua` 此前全文无任何
   message/binding 注册（静默死键）。补 `toggle-sponsorblock` 消息处理器（会话级开关 +
   OSD 提示 + 重新武装当前文件），发布 `user-data/sponsorblock/enabled` 供右键菜单
   `#@state=` 勾选；input.conf 去掉误导的「(默认已启用)」。
2. **`ALT+f` 生成 AI 字幕复活**：`sub-fastwhisper.lua` 只注册了 `fastwhisper-gen` 键位，
   input.conf 发的 `sub-fastwhisper` 消息无接收者。补 `register_script_message`。
3. **getenv nil 防卫**：`simplehistory.lua`/`simplebookmark.lua` 的 `/:var%...%` 分支
   （env 缺失时 `gsub(nil)` 崩溃，与 2026-11-13 修的 history-bookmark 同模式，兜底配置
   目录）、`command_palette.lua` 的 Windows TEMP 分支（兜底 `/tmp`）。
4. **README/FIRST-RUN 键位勘误**：TAB 实由 inputevent 接管为 uosc 播放菜单（保持现状）；
   `CTRL+F` 已是 uosc 流质量菜单（quality-menu 从未分发），删除 `ALT+F` 音频格式菜单
   残留行；删除已随死键清理移除的 `ALT+_` 检查更新行；删除已移除的 `pause` profile 行；
   FIRST-RUN 的弹幕键（`CTRL+d` 开关/`CTRL+D` 综合）、`CTRL+f`（ASSRT）、`Ctrl+p`
   （命令面板）大小写修正。

### C. 新功能（3 项）

1. **弹幕屏蔽词管理**（新 `scripts/danmaku-blocklist.lua` + `CTRL+SHIFT+L`）：读写
   uosc_danmaku 的 `blacklist_path`（未配置时默认 `~~/files/danmaku-blacklist.txt`，
   `uosc_danmaku.conf` 已激活该路径）；uosc 菜单列出词条（点击删除）+ 添加入口
   （`mp.input` 输入，无该模块时提示手编）；`uosc_danmaku/modules/parse.lua` 新增
   `reload-blacklist` 消息（本地改动记档），改词即时生效免重启。右键菜单
   「工具 > 弹幕功能 > 弹幕屏蔽词管理」。
2. **网速徽标**（新 `scripts/network-speed-badge.lua` + `script-opts/network_speed.conf`）：
   `demuxer-via-network` 且 `demuxer-cache-speed` 达到阈值（默认 10 KB/s）时经 uosc
   底栏显示 `↓ 速率`，本地文件/无流量自动隐藏（补齐 alist_speed_indicator 只覆盖
   AList 的空缺）。
3. **观影时长统计**（`stats.lua` 第 7 页 + 常驻采集器）：播放中每 30s 计入
   `~~/files/watch-time.json`（dates 日累计 + titles 标题明细，明细只保留 30 天），
   60s 节流落盘、shutdown/end-file 兜底；页面展示今日/昨日/本周（周一起）/本月/
   最近 7 天 + 7 天明细 + 今日 TOP 标题。

### 验证

- `luac5.1 -p` 通过全部改动/新增 lua（stats.lua、sponsorblock_minimal.lua、
  sub-fastwhisper.lua、simplehistory.lua、simplebookmark.lua、command_palette.lua、
  network-speed-badge.lua、danmaku-blocklist.lua、parse.lua）；
  en.json 合法且全表 2033 键严格码点排序（含修正上一轮「展开哔哩哔哩短链失败」词条的
  错位：展 U+5C55 应在 峰 U+5CF0 之前）；stats.lua 主块局部变量 191/200。
- 宿主机冒烟清单见对话（统计页 4/5/7、屏蔽词菜单、网速徽标、SponsorBlock
  开关、ALT+f）。
- 待机时钟功能（idle-clock.lua）曾在本轮实现并实机验证，随后按用户要求整体移除
  （脚本与 conf 已删，无残留引用）。

## 2026-11-17 · 统计页 Dracula 主题对齐 + B 站短链弹幕直连

两个用户需求：统计信息页配色与全局 uosc Dracula 主题不搭；解析 B 站视频（b23.tv 短链为主）
看不到对应弹幕。

### A. 统计页外观（`scripts/stats.lua` + `script-opts/stats.conf`）

- 新增主题配色选项（ASS/BGR 顺序，与本文件 `font_color`/`plot_*` 既有约定一致）：
  `accent_color=F993BD`（Dracula 紫 #BD93F9）、`label_color=A47262`（#6272A4）、
  `panel_color=2C2212`（#21222C）、`panel_alpha=33`、`panel_border_color=5A4744`（#44475A），
  全部写入 stats.conf 文档；`read_options` 回调里 `theme_refresh()` 刷新快照，运行期改配置跟随。
- 替换全部 4 处硬编码青色 `&HFFF070&`（页脚活动页/面板标题/版本徽标/滚动计数器）与卡片底
  `&H3A2410&`；卡片底板加 1 逻辑像素 `#44475A` 描边、圆角 8→10，并抽出共用的
  `round_rect_path()`（主块局部变量已达 Lua 5.1 的 200 上限，按本文件 `fit_overview` 等的
  既有手法用全局赋值）。
- 概览卡片标题下沿新增强调色短线（`fit_overview` 建面板时记录 `panel.divider_y`，
  `show_stats_background` 绘制）；版本徽标在概览页包上强调色胶囊（复用既有 stats_measure
  宽度测量，缓存进 `overview_layout.badge.width`，无法测量时退化为纯文字）。
- 旧版外观开关 `panel_background=no` / `accent_colors=no` 语义不变，回归路径保持。

### B. B 站弹幕（`scripts/uosc_danmaku/`，本地改动记档）

- **b23.tv / bili2233 短链直连**（核心修复）：`main.lua load_danmaku_for_url` 原先只认
  `bilibili.com`/`bilivideo.*`，短链掉进 dandanplay 按标题匹配基本失败。新增分支：优先读
  `online-media.lua publish()` 已发布的 `user-data/online-media/canonical-url`（yt-dlp 解析
  后即完整视频页；publish 同步新增 `source-url` 发布，弹幕侧仅在 `source-url == path` 时
  信任 canonical，防止上一条视频的残留值挂错弹幕），否则 `sites/bilibili.lua` 新增的
  `resolve_bilibili_short_link()` 用 `curl -sIL -o /dev/null -w '%{url_effective}' -m 12`
  展开重定向（沿用 UA/cookie/proxy 约定），之后与普通页面链接共用
  BV/av/ep/分P → cid → comment.bilibili.com 弹幕链路。
- **开关入口**（默认关，按用户要求保持）：弹幕综合菜单（CTRL+D）顶部新增「开/关 弹幕显示」
  项（复用 `show_danmaku_keyboard` 消息），uosc 菜单实时附「已开启/已关闭」状态 hint；
  input.conf 右键菜单「字幕 > 字幕/弹幕 > 开/关 弹幕显示」补
  `#@state=(p['user-data/uosc_danmaku/danmaku-switch-on'] and 'checked')` 勾选态（该属性
  已由 persist_properties.conf 持久化）。
- i18n：en.json 补「展开哔哩哔哩短链失败，无法获取对应弹幕」；「开/关 弹幕显示」「已开启」
  「已关闭」词条已存在，直接复用。

### 验证

- `luac5.1 -p` 通过（stats.lua / uosc_danmaku main.lua / sites/bilibili.lua / modules/menu.lua
  / online-media.lua）；HEAD 基线对比确认未顶爆 200 局部变量上限。
- 宿主机冒烟待执行：b23.tv 短链 + www 链接各验一次弹幕自动加载；`i` 看统计页新外观；
  CTRL+D 综合菜单与右键菜单验证开关状态。

## 2026-11-13（第三轮）· 优化收口：场景菜单着色器互斥与孤儿清理

第二轮实机探测后的三个小收口，全部为低风险改动：

1. **`#@profiles` 场景菜单着色器互斥**（`scripts/dyn_menu.lua update_profiles_menu`）：
   菜单项从裸 `apply-profile` 改为与 input.conf ALT 键/CTRL+P 完全一致的
   `change-list glsl-shaders clr ""; apply-profile` 流程，消除 2026-10-31 引擎文档记录的
   「菜单直连 apply-profile 与手动着色器/自适应引擎叠加」隐患。
2. **删除孤儿 `scripts/uosc_danmaku/modules/update.lua`**：check-update 键位已移除，
   该模块全库零引用（同步时确认过加载链断裂，属死代码）。
3. **补帧链核对结论（无需改代码）**：`rife.lua` 的 `build_vpy()` 已全自动生成 rife.vpy
   （场景检测/倍数/scale/模型映射/后端参数/32 对齐补边/像素格式回转全齐），
   `script-opts/rife.conf` 已注明依赖包（emoeem 仓库的 mlrt-ort/trt runtime）。
   点亮步骤只剩：安装 vs-mlrt 插件与 RIFE 模型（系统包，自行安装）→ `rife.conf
   enabled=yes` 或直接 CTRL+ALT+r。当前 vapoursynth 已在、缺 vs-mlrt 插件。

同步确认项：窗口尺寸记忆已由 `save-position-on-quit=yes` 覆盖（公告八的 Linux 等价）；
Linux 系统监控由本地 `system-monitor.lua` 提供（无需 stats-system）。

### 验证

- `luac5.1 -p` 通过；宿主机 `mpv --idle` 冒烟无 error/Lua 输出。
- 菜单 cmd 字符串引号配对与 `;` 拆分结构静态校验通过。

## 2026-11-13（第二轮）· 同步收尾：紧急回退、实机冒烟修复与上游修复移植

同步提交 `d850ecf` 之后的实机验证轮。宿主机实测：mpv v0.41.0，yt-dlp 2026.10.26、deno 2.9.8、
wl-clipboard 2.3.0、vapoursynth 可导入、在线媒体 venv 健康（详见文末环境结论）。

### 紧急修复（实机冒烟抓到）

1. **`mpv.conf [hdr-2390]` 回退**：`tone-mapping-knee-offset` 是 mpv 0.42 选项，宿主机
   0.41.0 报 `option not found` 且配置解析失败会阻止启动。回退为 `tone-mapping-param=2.0`
   （Yaozhi 0.42 守卫一并撤下，注释说明 0.42 后可换回）。同轮把 `[SDR-target]` 等保留。
2. **`history-bookmark.lua` 加载即崩修复**：上游 1.0.9-2 把旧的 getenv nil 防卫弄丢了，
   Linux 无 APPDATA → `gsub(nil)` 崩溃。该问题 9.7 版就存在（脚本崩溃不影响 mpv，一直
   未察觉）。双修：`history_bookmark.conf` 的 `history_dir` 改为 `~~/files/historybookmarks`
   （走 expand-path 分支），脚本 var 分支补 `or mp.find_config_file('.')` 防卫。

### 上游修复移植（Tony15246/uosc_danmaku 10.30 五提交核对）

| 上游提交 | 处理 |
| --- | --- |
| #436 iqiyi 临时文件清理 + message_alignment 拼写 | **移植**：`sites/iqiyi.lua` 增 `cleanup_iqiyi_temp`（on_unload 清本进程、新下载前清 1h 前他人残留，readdir 用 ipairs）；`options.lua`/`render.lua` 三处 `message_anlignment` → `message_alignment`（两侧一致所以此前「带病自洽」，conf 无该键无影响） |
| #435 mgtv 早期退出 callback(false) | **已包含**：Yaozhi 版错误路径均有 callback(false) |
| #434 FALLBACK_TRIGGER 大小写 | **已于同步时修复**（与上游同一 bug 各自发现） |
| #433 搜索完成菜单位移 | **不移植**：Yaozhi 架构已有 `ctx.finalized` 单渲染守卫 + 生成号时效检查，等价覆盖；其摘要行是另一种 UX 方案。仅补进 `input.terminate` 0.1s 超时回调的 `request_is_current` 复查（上游同类守卫） |
| iqiyi curl 参数顺序 | **已包含**：Yaozhi 1.0.8-3 的修法不同但等价（table.insert 尾插 --output） |

### 插件升级与环境收尾

- **file-browser 整体更新到上游 721ee1c（2026-10-22）**：本地经核对无手工定制（纯旧版
  上游），按 manager replace 语义先备份 `archive/2026-11-13-file-browser-pre-update.tar.gz`
  再整体替换；conf 与 Yaozhi addon 均不踩上游 `directory_mappings → path_substitutions`
  重构（deprecated 兼容层仍在）。
- **manager.json**：uosc_danmaku 源新增 `note` 字段说明 baseline d8c1cd8 自本日起仅为漂移
  参考（弹幕主体已是 Yaozhi V1.0.9-2 血统），上游修复按公告核对后手工移植。
- **online-media/runtime-manifest.json 改写**：旧 manifest 描述的是 Yaozhi Windows 便携
  运行时（windows-x86_64），与本地宿主机建的 Linux venv 错配导致 deploy 永远报「须按平台
  重建」。实测 venv 本身健康（Python 3.14.9 / streamlink 8.5.0 / yt-dlp 2026.10.26），
  manifest 改写为 linux-x86_64 真实描述后 deploy 转绿，**无需重建**。
- **`uosc_danmaku.conf` 启用 `auto_fallback_search=yes`**：自动匹配失败自动弹搜索框
  （FALLBACK_TRIGGER 命名 bug 已修，该特性首次实际可用）。
- **`stats.conf`** 注释四个旧版 position 键（现行 mpv 不识别，仅产生警告噪音）。

### 宿主机环境结论（distrobox-host-exec 实测）

yt-dlp 2026.10.26 ✓、deno 2.9.8 ✓、wl-clipboard 2.3.0 ✓、vapoursynth 可导入 ✓、
在线媒体 venv 健康 ✓。此前规划的「安装 deno / yt-dlp / vapoursynth / 重建 venv」全部
不再需要；无剩余系统包待装项。

### 验证

- 本轮改动 Lua 全过 `luac5.1 -p`；宿主机 `mpv --idle` 5s 冒烟无任何 error/Lua 输出
  （修复前有 history-bookmark.lua:88 崩溃）。
- `deploy.py --check` 在线媒体 venv 项转绿。

## 2026-11-13 · 同步 Yaozhi V1.0.9-2（含 1.0.8-3 / 1.0.9 / 1.0.9-1 / 1.0.9-2 四个公告）

来源：`~/Downloads/Yaoplayer-1.0.9-2/portable_config`（2026.11.06 版便携包，mpv 0.42.0 核心）。
同步前快照：tag `pre-sync-yaozhi-1.0.9-2`（工作树干净，等价既往快照提交）。三方合并基点：`2d9f1dd`（Yaozhi 9.7 同步）。

### 架构决策（本次新增）：引入 Yaozhi i18n 双语支撑层

1.0.9-1 起几乎所有 Yaozhi 脚本第 1 行 `dofile(yaozhi-i18n.lua)`，本地 8.29 时刻意的去 i18n
化与上游再也对不上。经确认引入支撑层，默认 `zh-CN` 时 `t()` 原样返回中文文本，界面零变化：

- `script-modules/yaozhi-i18n.lua`、`yaozhi-channel.lua`（占位）、`script-assets/i18n/en.json`、`script-opts/yaozhi-language.conf`
- `yaozhi-persistence.lua` 打 **Linux 回退补丁**：非 Windows FFI 环境不再返回 `unsupported`，
  改走「同目录临时文件 + `os.rename` 原子替换 + 提交前重读冲突检测」，语义与 Windows 路径
  对齐（无建议锁，单实例安全）。lua5.1 实测通过：update_options 注释/行尾保留、read、
  atomic_write、竞态冲突四项。

### 公告条目 → 本地落地

| 公告条目 | 落地方式 |
| --- | --- |
| 弹幕时间精度（保留小数秒） | `uosc_danmaku/modules/parse.lua` 整取：去掉 type 1 的 `math.floor(+0.5)` 取整 |
| 兼容 Overlay 暂停/恢复丢时间 | `render.lua` 整取：hold/resume overlay clock + paused-for-cache 挂接 + 自适应刷新保护 |
| 弹幕菜单加载状态区分 / 动漫弹幕搜索152468 / 来源识别与重置修复 | `menu.lua`/`main.lua`/`options.lua`/`color.lua` 整取（force_white 智能补色演进版），新模块 `source_cache`/`blackbar`/`title_display`/`remote`；`uosc_danmaku.conf` 整取（保本地 MFGA 字体），`render_mode=auto`、`overlay_fps=0`、`overlay_adaptive_fps=yes` |
| 爱奇艺弹幕分段下载修复（1.0.8-3） | `sites/iqiyi.lua` 整取 |
| 近期播放菜单适配（字体测量/小窗口） | `recentmenu.lua` + `recentmenu.conf` 整取；uosc 本地 5.13 上手工移植 `lib/text.lua` per-font 测量（font→bold→italic 三级缓存，菜单字体=测量字体）与 `elements/Menu.lua` recent_menu 三处精修（专属响应式边界 0.82/0.70/1000、窄窗可用宽按删除按钮预留、producer min_width 不得绕过视口上限） |
| mpv 0.42 HDR BT.2390 参数适配 | `mpv.conf [hdr-2390]`：`tone-mapping-param` → `tone-mapping-knee-offset=2.0`，cond 加 `option-info/.../set-from-commandline` 守卫（命令行手动设置优先），`profile-restore=copy-equal`；`[SDR-target]` 收紧为仅 `bt.1886` |
| 历史/书签/设置保存可靠性（1.0.8-3） | `simplehistory.lua` 三方合并：包侧 `mutate_log` 事务写入 + 本地 1e4ded5 实时进度回退合成；`simplebookmark.lua`/`persist_properties.lua`/`history-bookmark.lua` 走包版事务（落在打过补丁的 yaozhi-persistence 上） |
| 网络片源切轨稳定性（1.0.9 公告六） | `audio-passthrough.lua` 整取 + 新模块 `audio-switch-guard.lua`（纯 Lua，网络切轨 EOF 有界恢复） |
| 弹幕现场诊断 | 新增 `danmaku-diagnostics.lua`（零依赖、默认关闭），input.conf 新键 `CTRL+SHIFT+D`（120s 自动停止） |
| mpv 0.42 双核心 / HLS 分段恢复 / 夸克播放器路径 / 窗口尺寸记忆 | Yaozhi 私有 exe 侧，不移植 |

### PURE 整取（本地自 9.7 未动，跟随上游）

scripts：auto-fullscreen、auto-save-state、dynamic-crop、episode-preferences、hdr-mode、
history-bookmark、keybinding-manager、media-format-metadata、minimize-pause-resume、
ontop_mode、persist_properties、recentmenu、slicing_copy、startup-format-logos、sub-assrt
（连带字幕链 subtitle-request/output/remote/cat/search-query/search-session 共 6 个新模块）、
uosc-subtitle-lines、uosc_danmaku/{modules/utils,sites/6 站}。
script-modules：audio-stats-info、media-format-info、online-media-router（纯 URL 识别增强：
bilibili ss/ep 大写入口、douyin live_web_rid 等，接口不变）。
script-opts：auto_iso_loader、dynamic_crop、history_bookmark、recentmenu、sub_assrt、hdr_mode
（加 output_mode/output_range/hdr_wait，**保本地** `hdr_mode=noth`、`target_peak=203`：
Linux 无 Windows HDR 开关与 display-info.dll）。
`inputevent_key.conf` 整取。

### 本地保留差异（未整取/未合并）

| 文件 | 原因 |
| --- | --- |
| `mpv.conf` / `input.conf` | 纪律：保本地 `ytdl=yes` 架构、键位体系、content-adaptive 着色器重置策略；只 cherry-pick 上述 Windows 无关项 |
| `uosc`（5.13.0 定制） | 包内是 5.12 基线，整取=降级；只移植 text.lua/Menu.lua 修复 |
| `autoload/trackselect/playlistmanager/music-mode/evafast/sub-fastwhisper/adaptive-quality` | 纪律：本地变体维持（adaptive-quality 已被 content-adaptive 引擎替代且 enabled=no） |
| `thumbfast.lua` | 包侧修复是 Windows 缩略图进程残留，Linux 不适用 |
| `online-media.lua` | 包侧深度耦合 Windows Python runtime（online-media-link 等 5 个新模块不引入）；57 处冲突全部为双方向演化，保本地系统 python3 路径 |
| `copy-paste-URL-optimized.lua` | 包侧把跨平台剪贴板换成 PowerShell；保本地 wl-paste/xclip/pbpaste 版本（未同步 i18n 包装，OSD 仍为硬编码中文） |
| `seek-feedback.lua` / `mpv-cropscreen.lua` | 包侧差异为 Yaoplayer.exe 调用/字体名，保本地 |
| `hdr-peak-percentile-guard.lua` | 本地版是超集（带 options 与 percentile 写入）；包侧新 `[peak-percentile]` profile 是为包内简化版 guard 设计，本地脚本已直接管理 `hdr-peak-percentile`，**不引入该 profile 以避免争抢** |
| `sort.lua` / `winsort.lua`（file-browser addon） | 包版新依赖 Yaozhi file-browser fork 的 `modules/ui-language`，本地 file-browser 为 OSS replace 管辖不混入 fork，回退本地版（放弃 winsort 的 ffi pcall 加固） |
| `file-browser-alist` 全链（alist-http.lua、addons/alist.lua、network.lua、file_browser_alist.conf） | 纪律：file-browser 域走上游；本地未使用 AList 浏览 |
| av3a-\*、cache-maintenance、disc-menu、douyu-account、etlp-startup、file-browser-new-window、network-connections、online-media-link/maintenance、stats-system（`assert(ffi.os=='Windows')`）、native-clock-compat | Windows 专属/私有补丁/Windows runtime |

### 顺带修复的本地遗留问题

1. **`fallback_triggered` 命名笔误**：8295653 引入的 auto_load_fallback 处理器检查小写
   `fallback_triggered`，而 main.lua 初始化与 render.lua on_unload 复位用的都是大写
   `FALLBACK_TRIGGER` → 武装标志从未生效。合并时统一为大写并保留该特性（开关
   `auto_fallback_search` 默认 false）。
2. **`ALT+_` 检查更新死键**：`check-update` 指向 `modules/update.lua` 的全局
   `check_for_update`，但该模块从未被任何文件加载，按下即 nil 全局报错；Yaozhi 1.0.9-2
   已移除更新器，删除该键位（`modules/update.lua` 仍为无引用孤儿，未删）。

### 验证

- 66 个改动/新增 Lua 全部通过 `luac5.1 -p` 语法解析（LuaJIT 5.1 同源语法）。
- 模块引用完整性扫描：215 个 require/dofile 目标全部本地存在（sort/winsort 回退后）。
- `python3 deploy.py --check`：配置结构无异常；mpv/yt-dlp/deno 为容器内 PATH 缺失，
  属预期降级。
- input.conf → uosc_danmaku 消息闭环：4 个发送方（immediately_save_danmaku /
  open_add_total_menu / show_danmaku_keyboard / toggle-smart-color）均有注册接收器。
- yaozhi-persistence Linux 回退分支 lua5.1 行为测试通过（见上）。
- **宿主机冒烟待办**（容器内无 mpv）：`mpv --config-dir=~/.config/mpv --idle` 确认无脚本
  加载错误；实播一个 HDR 片源看 `[hdr-2390]` 生效日志；实播带弹幕片源确认 overlay
  暂停/恢复后位置不跳变。

## 2026-10-31 · 内容自适应自动化引擎（content-adaptive）

对照调研结论：此前自动化只有「HDR 条件组 / 平台分流 / 网络缓存」三层，内容类型维度
（动画/真人/SD/4K）全靠手动 ALT 键；功能完整的 adaptive-quality.lua 是 Windows 专用
且被 `enabled=no` 封存。本次新增 Linux 原生引擎补上内容维度，并修复调研发现的手动
体系缺陷（跨文件残留 / 配置组叠加 / 直播误用 VOD 缓冲 / 8K 名不副实 / uosc 超分菜单断线）。

### 改了什么

| 项 | 改动 |
| --- | --- |
| 新增引擎 | `scripts/content-adaptive.lua` + `script-opts/content_adaptive.conf`：file-loaded 与 video-params 变化时按 内容类型(动画/真人) × 分辨率(SD/HD/4K) × 帧率 挂载着色器组（`glsl-shaders` 整列表替换）；HDR 源与直播流不挂载；词库/阈值/预设全部可配 |
| 动画判定 | 文件名/路径关键词（VCB-Studio、LoliHouse、Baha、AT-X、anime…，conf 可扩）+ `CTRL+ALT+c` 手动三态覆盖（动画/真人/自动），状态存 `user-data/content-adaptive/*` |
| 预设映射 | 动画 SD=FSRCNNX_distort+Krig；动画 HD=Ani4K ArtCNN+Krig；真人 SD=FSRCNNX_x2_8+Krig；真人 HD=SSimSuperRes+Krig；4K=仅 Krig；>47fps 源跳过 FSRCNNX 类 |
| 性能降档 | 30s 窗口内 VO 掉帧 >60 → 动画 Ani4K→Anime4K 轻量→仅 Krig，真人→仅 Krig；冷却 60s、每文件限 2 次（阈值可配） |
| 手动让位 | 用户改动 glsl-shaders（CTRL+0~9 / ALT+1~8）→ 本文件内暂停自动、OSD 提示，下个文件恢复；菜单显式选档 = 重新接管 |
| uosc 菜单接线 | `menus.lua` 三处：超分/补帧条目与档位预设改发 `script-message-to content_adaptive`；引擎实现 set-superres/set-smooth/set-profile 消息与 `user-data/video-enhancement/*` 状态，此前不可达的「超分与补帧」菜单复活；input.conf 补 `codex-open-video-enhancement-menu` 入口 |
| 跨文件残留 | `mpv.conf` reset-on-next-file 追加 `glsl-shaders`、`glsl-shader-opts`：切文件清手动着色器，由引擎按新文件重新决策 |
| 配置组叠加 | `input.conf` ALT+1~8 与 CTRL+P 循环全部改为「先 `change-list glsl-shaders clr` 再 apply-profile」，互斥切换；CTRL+P 循环补「关闭」档 |
| 直播缓冲 | `profiles.conf` [网络流] cond 排除无时长流、[直播] 加 cond（网络且无时长）自动启用低延迟档——修复直播被套 300s VOD 缓冲 |
| 8K 修复 | [8k-fix] 补 `scale=bilinear`/`dscale=bilinear`（此前 desc 说关重处理实际只重置 hwdec/video-sync；着色器由引擎 4K 档保证不挂） |
| AnimeJaNai 修复 | [AnimeJaNai] 原为 `;` 分隔单值写法，mpv 列表不认 `;`，实际只挂成一个非法路径——拆成两条 append |
| 场景菜单 | input.conf 加 `#@profiles` 动态占位（`菜单 > 场景配置组`），激活 dyn_menu 休眠的 profile 右键菜单 |

### 实施中发现并修正的三个坑

1. **profile 内 `glsl-shaders="a,b,c"` 不按逗号拆分**（带引号/不带引号均整串成单条目，
   实测确认）——「清空+追加」的替换语义无法在 profile 内表达，改为绑定层先 clr 再
   apply-profile；[8k-fix] 的空赋值 `glsl-shaders=` 会留下 `""` 非法条目，一并撤掉。
2. **self_write 标志悬空**：apply() 目标列表与当前值相同时 `set_property_native` 不触发
   observer，标志残留会吞掉下一次手动让位判定——加同值短路 + 0.5s 超时回收。
3. **让位期间参数事件清空用户着色器**：apply() 加 paused 守卫，让位期间绝不改写。

### 边界与互斥

- 引擎只管 `glsl-shaders`；`vf` 滤镜、插帧（ALT+i / RIFE）、HDR 链均不受影响。
- AI 补帧运行时（vs-mlrt）未安装：菜单 smooth 档位仅记录意图并如实提示，播放保持原生。
- `#@profiles` 菜单直连 apply-profile（无 clr 前缀），与着色器组混用仍可能叠加——
  高级用法，常规路径（ALT 键/CTRL+P/引擎）均已互斥。

### 验证

真实配置 IPC 实测（测试片按场景命名副本 + ffmpeg 生成真 640×360 SD 片）：

| 场景 | 期望 | 结果 |
| --- | --- | --- |
| HD 动画命名（VCB-Studio） | [Ani4K ArtCNN, Krig] | ✅ |
| SD 动画（640×360 + Anime 关键词） | [FSRCNNX_distort, Krig] | ✅ |
| 真人 HD | [SSimSuperRes, Krig] | ✅ |
| 真人文件手动覆盖动画模式 | 变为 [Ani4K, Krig] | ✅ |
| 手动挂着色器 | paused=yes（让位） | ✅ |
| 下个文件 | paused 复位、预设重算 | ✅ |
| performance / quality 档 | 轻量 / HD 重组升档 | ✅ |
| 重启 | mode 持久化恢复（state json） | ✅ |
| ALT 序列模拟（clr+FSRCNNX → clr+Ani4K） | 互斥不叠加 | ✅（2 项 → 1 项） |
| 切文件清手动着色器 | reset-on-next-file 生效 | ✅（3 项手动 → 引擎重算） |
| 本地文件触发 网络流/直播 | 不误触发 | ✅ |
| 键位唯一性 / deploy --check | 无重复 / 退出码 0 | ✅ |
| 掉帧降档路径 | 真实掉帧难以离线复现，阈值逻辑经代码审查，OSD 路径与降档序列已人工触发验证 | ⚠️ 如实标注 |

## 2026-10-31 · 借鉴 akFace/mpv.config 整合包：接入均衡器 / 360°VR / CuNNy 三项

对照调研 `akFace/mpv.config` 整合包（本地克隆 `~/code/mpv.config`）后确认：字幕/弹幕/
插帧/右键菜单/主题等能力本仓库已全面覆盖或更强（同上游且深度定制），仅三项缺失，
经确认全部采纳。文件取自整合包 `src/common/`，GitHub 直连被墙不影响。

### 改了什么

| 项 | 改动 |
| --- | --- |
| Equalizer-GUI | 新增 `scripts/equalizer-gui.lua`（上游 akFace/equalizer-gui「全功能持久化版」）；`input.conf` 音频区加 `e` → `script-message toggle-equalizer-gui`（`音频 > 开/关 可视化均衡器`）；配置自动写入 `script-opts/equalizer-gui.json` |
| mpv360 | 新增三件套：`scripts/mpv360.lua`（kasper93/mpv360 v1.3）+ `shaders/mpv360.glsl` + `script-opts/mpv360.conf`；`input.conf` 视频区加 `视频 > 360°VR` 子菜单（全部免键条目） |
| CuNNy 超分 | 新增 `shaders/CuNNy/`（9 个标准版 + `dp4a/` 7 个量化版，来自整合包）；`input.conf` 着色器区加 `着色器 > CuNNy` 子菜单，全部免键条目，格式沿用 `change-list glsl-shaders toggle` |
| manager.json | 以 `check` 模式注册三个上游：`cunny_shaders`（pifroggi/CuNNy）、`mpv360`（kasper93/mpv360）、`equalizer_gui`（akFace/equalizer-gui）；未设 `baseline`，首次按 `M` 时自动初始化 |
| README.md | 音频脚本表补 `equalizer-gui.lua`/`mpv360.lua`；manager 来源表补三行；着色器一节补 CuNNy 菜单入口与 `mpv360.glsl` 说明 |

### 键位冲突处理（mpv360.conf 改动）

整合包默认键位与本地有两处硬冲突（均在小写 `Alt+` 拼写下漏检、大写 `ALT+` 复查时抓出）：

- `fisheye-fov-increase=Ctrl+f` 会与 `CTRL+f`（ASSRT 在线字幕搜索）、`CTRL+F`（流质量
  菜单）互劫——mpv360 的键位在 VR 激活期间是 `add_forced_key_binding` 强制级。已改：
  鱼眼 FOV → `Ctrl+Alt+Shift+←/→`。
- `reset-view=Alt+g` / `show-help=Alt+h` 与本地 `ALT+g`（章节制作 ogm）、`ALT+h`
  （HDR 动态映射）冲突。已清空这两项默认键，重置视角/帮助仅留菜单入口
  （`script-binding` 调用不受空键位影响，已实测）。

另外为 `cycle-projection`/`cycle-sampling`/`switch-eye` 三个空键位填上
`Ctrl+Alt+↑/↓/→`（经 input.conf 核对无冲突）。`Ctrl+方向键` 视角、`Ctrl+左键`
鼠标视角保持默认；`e`（均衡器）经查空闲。

### 已知互斥与边界

- **均衡器 vs 比特流直通**：EQ 通过 `af @eq_gui:lavfi=[equalizer=…]` 工作，与
  `audio-passthrough` 的 SPDIF/HDMI 直通互斥；EQ 默认关闭，直通用户勿开。脚本切换
  Left/Right/Stereo 声道模式时会改写 `audio-channels`，与 `ALT+y` 循环、直通模式的
  声道管理并存时以最后一次选择为准。
- **mpv360 键位作用域**：所有 mpv360 键位仅在 VR 模式激活期间注册，退出即解除，
  不影响日常键位。
- **CuNNy 免键**：`CTRL+0~9` 已占用，CuNNy 16 个条目均为右键菜单免键项（`#` 行惯例）。

### 验证

真实配置下 IPC 实测（`--vo=null --ao=null`，测试片 `写给姐姐_带字幕.mp4`）：

| 场景 | 操作 | 结果 |
| --- | --- | --- |
| 脚本加载 | `script-message-to` 定向探测 | `mpv360`、`equalizer_gui` 客户端均在 |
| EQ 持久化链路 | 预置 `enabled=true` + 人声预设 → 加载文件 | `af` 出现 `@eq_gui` 完整 10 段链（含 `-11dB` headroom 预衰减） |
| EQ GUI | `toggle-equalizer-gui` 开/关 | 成功，无报错；`audio-channels` 保持 `auto-safe` 未被改写 |
| VR 启停 | `mpv360/toggle` 开→查→关 | `glsl-shaders` 正确 append/remove `mpv360.glsl` |
| VR 操作 | `reset-view` / `cycle-projection` / `cycle-sampling` | 全部成功 |
| 菜单路径 | grep input.conf 提取 16 个 CuNNy 路径逐一 `test -f` | 全部存在 |
| 部署自检 | `deploy.py --check` | available 14 · degraded 2（RIFE 缺 vsmlrt、online-media venv 平台不符，均为既有状态）· 退出码 0 |

> 备注：测试中发现的「客户端名连字符转下划线」现象（`equalizer-gui` → 客户端名
> `equalizer_gui`）仅影响 `script-message-to` 定向调用，菜单使用的广播消息不受影响。

## 2026-10-28 · TheIntroDB 迁移到 API v4（v2/v3 已被上游标记废弃）

上游维护者在 issue 里点名本仓库的 `skip_segments.conf` 仍在打 `/v3/media`。v1 已移除，
v2/v3 只保留一个 `GET /media` 且不再修复，v4 是唯一还在开发的面。

### 改了什么

| 项 | 改动 |
| --- | --- |
| 端点 | `introdb_url` 与脚本内默认值都改为 `https://api.theintrodb.org/v4/media` |
| 请求形状 | `season` 与 `episode` 现在**必须成对发送**；电影两个都不发 |
| 电影 | 顺带修好了一个 v3 时代就存在的 bug（详见下） |
| 响应形状 | 只认片段数组；v4 的「剧集清单回退」与错误体都按无数据处理，并写明原因 |
| 新选项 | `introdb_mapping=`，留空即 default；别名自动归一，填错则本次不发送 |

### 为什么电影这一条是必须改的

`parse_episode()` 对缺失的季号返回 `1`（`tonumber(season) or 1`），而电影没有集号。
旧代码 `if resolved_info.season then 拼 season end` 于是对**每一部电影**都发
`?tmdb_id=550&season=1`。实测 v3 与 v4 对这个形状的回应都是：

```
400 {"error":"season and episode must be provided together"}
```

也就是说**电影从来没有取到过片头片尾**，与 v4 无关。现在改成「只有 episode 存在才拼
season+episode」，同一请求变成 `?tmdb_id=550&duration_ms=…`，返回
`intro 0–119s` 与 `credits 8177–8348s`（后者超出测试片长，被 `valid_range` 正常丢弃）。

### 响应三种形态

`/v4/media` 的 200 有三种 body：片段（默认）、版本清单（`list_versions=true`）、
剧集清单回退（该媒体无已采纳提交且请求方未带 TMDb key）。后两种没有片段数组，
现在按无数据处理并打 `verbose` 日志，不再静默返回空。

### 验证

本地起捕获服务记录脚本真实发出的 URL，再叠加真实 v4 端点与新旧脚本 A/B：

脚本真实发出的 URL（本地捕获服务记录，90 s 测试片）：

| 场景 | 实际 URL | 结果 |
| --- | --- | --- |
| TV | `…/v4/media?tmdb_id=550&season=1&episode=2&duration_ms=90000` | 2 个片段 |
| 电影 | `…/v4/media?tmdb_id=550&duration_ms=90000` | 2 个片段 |
| `introdb_mapping=altdvd` | `…&season=1&episode=2&mapping=dvd&…` | 别名归一 |
| `introdb_mapping=Aired Order` | `…&mapping=official&…` | 空格/大小写忽略 |
| `introdb_mapping=bogus_order` | 不带 `mapping` | 一条告警，不发送 |

真实 v4 端点的三种回应（curl 直取，`tmdb_id` 取已知有数据的媒体）：

| 请求 | 回应 |
| --- | --- |
| `?tmdb_id=1399&season=1&episode=1` | `200`，`intro 483–581 s` |
| `?tmdb_id=550`（电影） | `200`，`intro 0–119 s`（`start_ms` 为 `null`，按 0 处理） |
| `?tmdb_id=1399&season=1`（旧脚本对电影的请求形状） | `400 season and episode must be provided together` |

剧集清单回退与 404 错误体均按无数据处理，打 `verbose` 日志，不产生 Lua 异常。

`luajit -bl` 通过；`audit_bindings` / `audit_readme_keys` / `audit_theme_colors` 全 PASS；
`git diff --check` 无输出。

---

## 2026-10-28 · 仓库同步：本轮全部改进入库并推送，文档补齐

前几天的工作一直只在工作区（10 个本地提交 + 40 个未提交文件），本次一次性收口。

### 提交拆分

| 提交 | 内容 |
| --- | --- |
| `feat(deploy)` | `platform.conf`、`deploy.py`、`fonts/MFGA/` 忽略规则首次入库 |
| `feat(uosc)` | 时间轴坐标修复、信息去重、控件自动隐藏、统计按钮状态化 |
| `chore(config)` | 配置审阅修复：Dracula 配色统一、`hwdec`/`ao` 交给平台层、脚本可移植性 |
| `docs` | README / CHANGELOG / PORTABILITY-AUDIT 对齐当前配置 |

### 一个容易误读的 diff

`scripts/uosc/elements/Timeline.lua` 的全量 diff 是 **939 增 / 722 删**，看着像整体重写，
但 `git diff -w` 只有 **228 增 / 11 删**——差额来自 HEAD 里那份文件是 **CRLF/LF 混排**，
本次被归一为纯 LF。审这份 diff 时**必须加 `-w`**，否则会把行尾变化误判成逻辑改动。

### 文档补齐

| 位置 | 补充 |
| --- | --- |
| 目录结构 | `platform.conf`、`deploy.py` |
| 主要文件 | 同上两行的职责说明 |
| OSD、字体与 Dracula | `osd-margin-y=84` 的由来（顶栏 48 高胶囊栏压住左上 OSD） |
| 脚本功能 · 界面 | `stats-indicator.lua` 与 `stats-visible` 属性的映射关系 |

### 验证

`python3 audit/audit_bindings.py`、`audit_readme_keys.py`、`audit_theme_colors.py` 三个脚本
全部 exit 0；`luajit loadfile` 覆盖本次改动的全部 Lua 文件；`git diff --check` 无空白错误。

## 2026-10-28 · 统计信息按钮改成带状态的开关（点击开 / 再点关 / 高亮提示）

用户反馈：底栏「统计信息」按钮点一下会显示面板，但按钮没有状态反馈，也关不掉。

**根因**：`controls` 串里这一项是
`command:analytics:script-binding stats/display-stats:script-binding stats/display-stats-toggle`。
左键调的是 `display-stats`，它走 `process_key_binding(oneshot=true)`——只闪现
`duration`（4s）就自动清屏，**永远不进入「常驻」状态**，所以"再点一下"只会重新闪现。
只有右键才是 toggle，而他点的是左键。

### 改动

| 文件 | 改动 |
| --- | --- |
| `scripts/stats.lua` | `clear_screen()` 写 `user-data/mpv-emo/stats-visible=false`；显示分支末尾写 `true`。`clear_screen()` 是唯一关闭出口（toggle 关闭 / oneshot 到期），所以覆盖所有关闭路径 |
| `scripts/stats-indicator.lua`（新增） | 观察该属性，通过 uosc 官方 `set-button` 消息更新 `stats_toggle` 按钮：`active` 高低、tooltip 文案、左键 toggle、右键 oneshot |
| `script-opts/uosc.conf` | 两处 `command:analytics:...?统计信息` → `button:stats_toggle`（idle 排 + video/audio 排） |
| `scripts/uosc/elements/Controls.lua` | `button:` 分支补回 `stats_toggle → narrow_role='stats'` |

### 一个自己引入又修掉的回归

换成 `button:` 之后，`narrow_role='stats'` 丢了——原来只有 `command:` 分支在
`params[1]=='analytics'` 且命令含 `script-binding stats/` 时才设置它。
`Controls.lua` 里 `portrait_transport`（高 > 宽）会隐藏**所有没有 `narrow_role` 的控件**，
于是 948×1010 这类高窄窗口下统计按钮直接消失。已在 `kind == 'button'` 分支按名字补回。

### 验证（真实 mpv / grim 截图 + IPC 读属性）

| 场景 | `user-data/mpv-emo/stats-visible` | 按钮区 `#BD93F9` 像素 |
| --- | --- | --- |
| 全屏 1920×1080 初始 | property not found（未写过） | 0 |
| toggle #1 | `true` | 1566（区域 1500,994–1551,1045） |
| toggle #2 | `false` | 0 |
| `i`（oneshot）显示中 | `true` | — |
| oneshot 4s 到期后 | `false`（`clear_screen` 自动复位） | — |
| 高窄窗 948×1010 开启 | `true` | 1536（区域 1008,994–1058,1045） |
| 同窗口关闭 | `false` | 0 |

idle 排（不加载文件）同样验过开关与高亮，日志 0 error。

**未实测**：tooltip 文案只在截图里没抓到（合成 `mouse` 事件在 niri 下不产生
uosc 的 hover tooltip 序列），文案本身已写入按钮数据。

## 2026-10-28 · 修复：分段时间轴点哪不跳哪（坐标系错位）

用户实测反馈「点击时间轴不播放到鼠标位置」。用真实运行几何定位，不是视觉误差：

```
[render] bax=91.0 bbx=846.3 segs=10 usable=674.30 gap=9.00 x0=91.04
         t=92.00 ph=497.5  back=70.99  dPH=-21.009
```

圆点画在 92s（x=497.5）的位置，同一坐标反算回来却是 **71s**，整片 171.6s 上偏差 12%。

**根因**：`Timeline:get_time_at_x()` 里两套坐标系混用。`lx` 先减掉 `self.ax + inset_l`
变成相对轴起点的坐标，`cursor` 却从绝对坐标 `layout.x0`（= `bax`）开始累加，
两边各扣了一次轴起点偏移，结果整体多走了约 8 个段宽。

**修复**：`lx = x - layout.x0`、`cursor = 0`，与渲染、与圆点绘制共用同一份几何。

验证（真实 mpv 0.41 / 948×1010 窗口 / 171.6s 片源，7 点全轴采样）：

| x | 期望 | 实际 | 误差 |
| --- | --- | --- | --- |
| 120 | 7.37s | 7.38s | +0.00 |
| 250 | 35.88s | 35.88s | -0.00 |
| 420 | 74.57s | 74.58s | +0.02 |
| 600 | 115.80s | 115.83s | +0.04 |
| 700 | 137.30s | 137.33s | +0.03 |
| 780 | 154.74s | 154.75s | +0.01 |
| 840 | 170.01s | 170.04s | +0.03 |

### 同时统一了段模式下的「时间 → x」

`t2x()` 是线性换算，而分段绘制里 gap 占掉了真实像素，两者不一致。
新增 `time2x()`：`seg_active` 时走与绘制/点击完全相同的分段几何，否则回落 `t2x()`。
替换了四处仍在用线性映射的调用点——章节 range 刻度、缓存纹理、intro/outro 手柄。

### 修正：中文数字章节编号未去重

上一版的去重正则只认阿拉伯数字，`第二章 相遇` 会被拼成「第 2 章 · 第二章 相遇」。
改为 `第[0-9一二三四五六七八九十百千零两]+[章话集幕回节]`，并允许编号出现在标题中间。

## 2026-10-28 · UI 第三轮：信息去重、控件自动隐藏、时间轴为核心

设计原则：**顶栏说「在看什么」，时间轴说「看到哪里」，技术信息默认收起。**

### 1. 时间语义收口到时间轴（消除三处重复）

- 顶栏章节胶囊不再显示播放时间，只显示「第 N 章 · 标题」；时间未知/无章节时整颗隐藏。
- 底栏 `TimeDisplay`（`当前 / -剩余`）从 `controls` 串里移除，连带删掉它两侧的一处 `space`。
- 时间轴左端=当前播放位置、右端=总时长，成为唯一完整的进度信息源。
- 同一屏里不再同时出现「总时长」与「剩余」两种算法。

### 2. 章节编号去重

`TopBar:get_now_playing_chapter_text()` 现在输出「第 N 章 · 标题」，
但标题自己已含编号（`第 N 章/话/集/幕/回`、`Chapter N`、`EP N`）时原样保留，不拼第二次。
标题为空时退回「第 N 章」，`[autoskip]` 内部章节仍视为无章节。

### 3. 顶栏跟随控制区显隐（`autohide=yes`）

- 根因不是 `top_bar=always`：该值只控制「是否允许渲染」，可见性仍走 proximity。
  真正让顶栏常驻的是 `script-opts/uosc.conf` 的 `autohide=no`。
- 改为 `autohide=yes`：播放中鼠标静止 1s 后，顶栏/底栏/时间轴一起淡出。
- 新增 `TopBar:get_visibility()` 覆写：**取自身与控制区的较大可见度**，
  避免「底栏已经展开、顶栏还藏着」的分两次给信息；幕布/菜单打开时不把顶栏拽出来。
- `timeline_persistency=paused`（原有配置）继续生效：暂停时整个控制区保持展开。
  实测 `--pause=yes` 会被 uosc 的 `keep-open-pause=no` 复位，验证必须用 IPC `set pause true`。

### 4. 媒体信息胶囊改为按需显示

新增 `timeline_media_info`（`auto` 默认 / `always` / `never`）：
- `auto`：仅在时间轴真正展开（visibility > 0.5）时绘制，鼠标离开即随底栏淡出；
- 悬停时间轴出现 thumbfast 缩略图卡片时让位，避免两层信息互相遮挡；
- `never` 时不画，技术信息仍可用 stats 面板查看（能力未删）。

### 5. 顶栏胶囊背景与窄窗优先级

- `opacity.title` 0.5 → 0.62，胶囊底衬在亮画面上可辨，仍保持半透明不变成色块。
- 章节胶囊先给文件名预留约 8 字的最小可读宽度：565px 窗口下章节胶囊自动消失、
  标题保留「天气之子.Weatherin…」，不再出现「天汽…」把标题压没的情况。

### 6. 验证（全部实机，Linux/Wayland/niri/mpv 0.41）

| 场景 | 结果 |
| --- | --- |
| 播放中鼠标静止 3.5s | 顶栏+底栏+媒体信息全部淡出 |
| 暂停时鼠标静止 4s | 顶栏+底栏+时间轴保持（`timeline_persistency=paused`） |
| 鼠标靠近底栏 | 顶栏同时出现，章节胶囊 + 引擎胶囊 + 文件名截断正常 |
| 悬停时间轴 | 章节 tooltip「第 1 章 序幕」+ 缩略图，媒体胶囊让位 |
| 无章节文件 | 章节胶囊消失，时间轴退化为装饰分段 |
| 565 / 948 / 1904 px 三档 | 无重叠；窄窗优先保标题 |
| 经典 `bar` 样式 | 细线 + 菱形标记照旧，无报错 |

## 2026-10-28 · UI 打磨第二轮：拖动映射修正、分段缝隙、播放圆点、OSD 让位

这一轮的四个问题都是**实机截图 + 像素测量**发现的，不是看代码猜的。

### 1. 拖动/点击的时间映射与画出来的分段不一致（真 bug）

- 现象：分段模式拖动时间轴时，白色播放圆点会**离开光标**，越到后段偏得越多。
- 根因：`Timeline:get_time_at_x()` 只扣了两端时间标签的留白，没有扣段间 `gap`；
  而绘制走的是 `usable = bar_width - gap*(n-1)`。两套坐标，越到后面差得越多。
- 数值（`/tmp/rt.py` 往返校验，复刻同一份公式）：
  | 场景 | 旧反向最大误差 | 新反向最大误差 |
  | --- | --- | --- |
  | 4 章 / 112s / 670px | 0.84s | 0.000000s |
  | 24 装饰段 / 2h / 1400px | 37.85s | 0.000000s |
- 修法：渲染时把分段几何缓存进 `self.seg_layout`（`segments/usable/gap/x0`），
  点击按同一份几何反算；落在缝隙里收口到该段起点；收起态（细线）与经典样式仍走线性换算，
  并把缓存置空，避免用过期分段。
- 实机验证：t=62.5s 时圆点画在 x=1001.5，按旧公式反算该坐标得出 70.6s（偏 8.1s）；
  新公式反算得 62.5s。

### 2. 段间缝隙里出现亮色小菱形

- 根因：分段条上又叠了一层 uosc 原生"章节菱形标记"（`\bord` 描边 + `fg` 填充），
  正好落在段间缝隙里，看起来像脏点。
- 修法：`seg_active` 时不画章节菱形（段本身已经表达章节边界），A-B 循环标记保留，
  经典 `bar`/`line` 样式照旧。

### 3. 播放位置圆点

- 半径从 `bar_height*0.85` 收到 `0.62`，并夹在轴内（0%/100% 时不再探到两端时间文字上）；
- 颜色改前景色 + 不再叠"底色大圆"——底色大圆会在已播段里挖出一圈黑环。

### 4. 装饰段数量自适应 + 间距跟条高走

- 固定 24 段 → `clamp(6, round(bar_width / (56*scale)), 24)`：窄窗少段、宽窗多段，
  段宽稳定在 ~56px，间距占比恒定（670px 轴上从 24 段降到 ~10 段，不再糊成一条）。
- `gap = max(3, round(bar_height*0.5))`，且 `radius` 受 `gap` 与条高共同约束，
  缝隙读作"槽"而不是"菱形孔"。

### 5. OSD 文本被顶栏压住

- 现象：跳转反馈、`show-text` 一律画在左上，正好压在文件标题胶囊上。
- 根因：`osd-align-x=left` / `osd-align-y=top` + `osd-margin=16`，而顶栏改成 48 高的胶囊栏。
- 修法：`mpv.conf` 加 `osd-margin-y=84`（≈ `top_bar_size 48 × scale 1.3` + 原边距 16），
  实机 `show-text HELLO-OSD` 已落在顶栏下方。

### 6. 标题截断尾巴

- `fit_text_to_width()` 在截断点吃掉尾部 `. : · - _ , 空格` 再接「…」，
  不再出现 `2019....` 这种四个点。

### 校验

- `luajit -e loadfile` 两个改动文件通过；`git diff --check` 干净；
  `audit_bindings.py` / `audit_readme_keys.py` / `audit_theme_colors.py` 三个 exit 0 PASS。
- 实机画面：1080p / ~840px 窗 / 有章节 / 无章节 / 经典 bar 回退，日志 0 error、0 traceback。

## 2026-10-28 · 三平台适配：顶栏/分段进度条收口、platform.conf、Lua 跨平台、deploy.py

本轮把「界面像 Mpv∞」和「能在 Windows/macOS 跑起来」拆成可验收的两条线，
所有结论都有实机命令或截图证据；本机只能验证 Linux，Windows/macOS 一律写「待实测」。

### Phase A · 顶栏与进度条

- 顶栏改为右侧胶囊排：`文件标题 → 「章节 · 当前时间」→ 引擎状态 → 圆形窗口控制`，
  全部从窗口控制左边缘向左排，标题最后拿剩余宽度，互不重叠。
  - 新增 `TopBar:get_now_playing_chapter_text()` / `get_now_playing_time_text()`：
    有章节显示「章节名 · HH:MM:SS」，无章节只显示时间，`[autoskip]` 内部章节视为无章节，
    时间未知（待机/直播未起播）整颗胶囊隐藏，不画空占位。
  - 文件名过长用 UTF-8 安全的 `fit_text_to_width()` 加「…」，不再硬裁半个字符；
    空间不足时先丢章节名、再整颗隐藏，绝不压到右侧胶囊或窗口按钮。
  - 引擎胶囊读 `user-data/hdr-pipeline/mode`（`get_property_native`，`native→原生`、
    `toys→Toys`），点击发 `script-message-to hdr_pipeline toggle`；脚本未加载则隐藏。
    `toys` 切换已实机截图验证，胶囊同步更新。
  - 旧版「标题下方第二行章节 + 剩余时间」删除（同一信息不再出现两次）；
    `top_bar_now_playing=no` 可回退旧布局的行为开关。
- 新增配置 `top_bar_capsule`（默认 yes）：标题/进度/引擎胶囊与窗口按钮用全圆角，
  关掉回退 `border_radius` 经典圆角。`top_bar_size=48`，与 `controls_size=40`、
  `scale=1.3` 协调（实机 1080p 与 948px 窄窗均无重叠）。
- 进度条 `timeline_style=segments` 重做：
  - **有真实章节时 1 段 = 1 章**（2~40 章），无章节时才用 24 个等宽装饰段；
    装饰段只服务视觉节奏，不当虚假章节。
  - 段内分别画未播轨道、已缓冲（淡）、已播放（强调色部分填充），段间距按条高收窄，
    极窄窗口自动压缩间距；播放位置用圆点表示，不单靠颜色。
  - 两端新增当前时间 / 总时长文字（`state.time_human` 与 `format_time(duration)`），
    先量宽再从两端预留空间；放不下整对隐藏。`Timeline:get_time_at_x()` 同步扣除这段
    留白，点击/拖动坐标不会因为标签而偏移。
  - 收起态（只剩底部细线）仍走原经典细线，分段块只在真正展开时绘制。
- 未新增投屏 / Cast / 纯音频聆听 / 移动端传输入口（全仓库 grep 复核：`投屏|Cast|DLNA|纯音频`
  只命中注释与文档）。字幕、音轨、章节、截图、缩放、去黑边、补帧、键盘映射全部保留。

### Phase B · 平台分流

- 新增 `platform.conf`，由 `mpv.conf` 以 `include=~~/platform.conf` 引入：
  `[platform-linux]` → `gpu-context=waylandvk` + `ao=pipewire` +
  `hwdec=nvdec-copy,vaapi-copy,auto-copy-safe`；`[platform-windows]` → `ao=wasapi` +
  `hwdec=nvdec-copy,d3d11va-copy,auto-copy-safe`；`[platform-macos]` →
  `ao=coreaudio` + `hwdec=videotoolbox,auto-copy-safe`。
  macOS 条件写 `get("platform") == "darwin" or ... == "macos"`——mpv 在 macOS 报的是
  `darwin`，只写 `macos` 会让整条 profile 永不生效。
- `mpv.conf`：删除硬编码 `gpu-context=waylandvk` 与 `ao=pipewire`；全局
  `hwdec=nvdec-copy,auto-copy-safe` 移到 `include` **之前**。原因不是风格：
  实测 mpv 按配置出现顺序取值，全局项写在 include 之后会反向覆盖 profile
  （复现：profile 设 `ao=pipewire/hwdec=nvdec-copy`，之后写 `ao=null/hwdec=no`，
  运行值就是 `null/no`）。
- `profiles.conf` 的 `[游戏]` 移除 `gpu-api=vulkan` / `gpu-context=waylandvk`
  强制项，避免无 Vulkan 的 Windows 机器初始化失败；Linux 仍由 platform profile
  注入 waylandvk。`--profile=游戏` 实机复核：`gpu-context=waylandvk`、
  `video-sync=display-resample`、`vo-configured=True`。
- 实机运行值（IPC）：`platform=linux`、`gpu-context=[waylandvk]`、
  `ao=[pipewire]`、`current-ao=pipewire`、`hwdec=[nvdec-copy,vaapi-copy,auto-copy-safe]`。

### Phase C · Lua 跨平台

- `linux-video-policy.lua`：`require 'mp'` 之后、其它 require 之前加平台守卫，
  非 Linux 直接 `msg.verbose` + `return`，不注册观察者/定时器、不写色彩管理属性。
- `screenshot-to-clipboard.lua`：Wayland `wl-copy` / X11 `xclip -t image/png -i` /
  Windows PowerShell `Clipboard::SetImage`（STA + 单引号转义）/ macOS
  `osascript … «class PNGf»`；复制的是**图像数据**，成败都清理临时文件，三类失败
  都给出可读 OSD。mpv 0.41 的 `stdin_data` 拒绝含 NUL 的二进制（PNG 必含 0x00），
  Wayland 走常量 `sh -c … < "$1"`，路径只经位置参数，不做字符串拼接。
- `open_dialog.lua`：平台判断改用 `mp.get_property('platform')`；macOS 新增
  `choose folder` / `choose file … multiple selections` + `POSIX path of`；
  取消（zenity/osascript 非零退出）静默返回，不再当错误；顺带修掉 Linux 也会调
  powershell 的剪贴板兜底。
- `online-media.lua` + `script-opts/online_media.conf`：Python 解析顺序
  `~~/online-media/runtime/bin/python3` → Windows `Scripts/python.exe` → PATH
  `python3`/`python`；`youtube_js_runtime` / `youtube_ytdl` 默认留空并走 PATH
  （Windows 试 `.exe/.cmd/.bat`），非空配置原样尊重；纯 Lua PATH 扫描，无 shell。
  实机日志：`python=…/runtime/bin/python3 (bundled)`、`deno=/usr/bin/deno (PATH)`、
  `yt-dlp=/usr/bin/yt-dlp (PATH)`；PATH 清空时三项 missing + 可读告警，脚本不报错。
- `copy-paste-URL-optimized.lua`：读取剪贴板加 `pbpaste`（darwin）与
  `Get-Clipboard -Raw`（windows），Linux 的 `wl-paste`/`xclip`/`xsel` 顺序不变。
- `manager.lua`：Windows 下 `replace` 在 `ensure_mirror` 之前拦下 → warn + `skipped`，
  不进 staging、不执行 `git`/`env`/`cp -a`/`rm -rf`；`mkdir -p` 换 `make_directories()`；
  Windows 不创建 staging/worktrees 目录；`check` 模式完全不变。
- `rife.lua`：缓存候选 `~~cache` → `XDG_CACHE_HOME` → `HOME/.cache` →
  Windows `TEMP`/`TMP` → `%LOCALAPPDATA%\mpv\cache` → 系统临时目录；删除全部
  `os.execute("mkdir -p")`，分平台建目录；Linux 缓存路径不变。

### Phase D · 部署工具与文档

- 新增 `deploy.py`（仅标准库，Python 3.9+）：`--check` / `--prepare` /
  `--fonts-dir` / `--skip-fonts` / `--json` / `--timeout`；四态
  `available / degraded / unavailable / unverified`，退出码 0/2。
  区分「检测到可执行文件」与「验证了后端」：硬解运行时在无窗口环境无法验证，
  一律 `unverified`。
- `--prepare` 幂等：运行时目录已存在则跳过；用户字体四字重齐全才复制到
  `fonts/MFGA/`，缺字重整体跳过并报缺哪几个。`.gitignore` 新增 `fonts/MFGA/`，
  126 MiB 字体不进 git（复制后 `git status fonts/` 为空，已实测）。
- README 新增「三平台部署」章节；PORTABILITY-AUDIT 追加实现位置 / 能力矩阵 /
  待验证清单与本轮运行时证据。

### Phase E · 验证

- Lua：`git diff --name-only | grep .lua` 共 20 个文件，`luajit -e "assert(loadfile(...))"`
  全部通过（mpv 运行时是 LuaJIT）。`luac -p`（Lua 5.4）对
  `scripts/uosc/lib/menus.lua` 报 `attempt to assign to const variable 'directory'`
  ——HEAD 版本同样报，属 Lua 5.4 把 for 控制变量当常量的版本差异，不是回归。
- 实机 UI（mpv 0.41 / Wayland / niri）：1080p 与 948px 窄窗截图确认顶栏胶囊排、
  章节·时间、原生/Toys 切换、分段进度条两端时间、无章节 24 段、待机隐藏时间胶囊；
  全程无 Lua 报错（`fresh.log` 只有 pipewire 状态日志）。
- 剪贴板端到端：清空后触发 `script-message-to screenshot_to_clipboard screenshot-to-clipboard`，
  `wl-paste -t image/png` 读回 960×540 PNG（测试片源分辨率），证明写的是图像而非路径。
- 配置：`mpv --config-dir=~/.config/mpv` 实机启动 + IPC 读取 `platform/gpu-context/ao/
  current-ao/hwdec/chapter-list`；`--profile=游戏` 复核无初始化失败。
- 仓库：`git diff --check` 无输出（exit 0）；`audit/audit_bindings.py`、
  `audit_readme_keys.py`、`audit_theme_colors.py` 三个脚本 exit 0 且结论 PASS；
  `python3 deploy.py --check`、`--prepare`（连跑两次验证幂等）均 exit 0。
- 未实测（明确列出，不冒充通过）：鼠标拖动/点击时间轴的自动化（mpv IPC 的合成
  mouse 事件在本机不触发 uosc 的 zone，需桌面手动点一次）、悬停态视觉、
  Windows/macOS 的 wasapi/coreaudio/videotoolbox/PowerShell 剪贴板/osascript 弹窗。

## 2026-10-28 · 审计脚本入库与配置卫生

- 新增 `audit/` 目录：三个可复跑的一致性检查脚本（`audit_bindings.py` 按键
  重复/死目标、`audit_readme_keys.py` README 键位表核对、
  `audit_theme_colors.py` 主题色残留扫描），路径改为仓库相对、退出码可判，
  用法与历史战果见 `audit/README.md`。此前它们只在会话的 /tmp 里，换主题或
  改键位时无法复跑。
- `.gitignore` 补 `.mimosa/` 与 `.zcode/`（会话工具生成的本地状态）。
- README 目录清单删除已不存在的 `osc-style/`，新增 `audit/`；
  孤儿配置 `script-opts/select.conf`（全仓库无读取者）归档至
  `archive/select.conf-orphaned-20261028`。
- `uosc_danmaku` 源说明修正：经镜像核实，origin 确为
  `Tony15246/uosc_danmaku`（与 baseline `d8c1cd8` 一致），上游未前进；
  本地含 `resolver_affinity.lua` 重构。URL 正确、无需更换——原备注
  "check 结果仅供参考，不能作为更新依据"改为准确语义：check 永不覆盖本地、
  只回答上游是否前进，合并需人工三方合并，该目录禁用 `replace`。
- 安全核查确认：`online-media/bilibili-cookies.txt`（含登录态）与
  `online-media/runtime/` 均在 `.gitignore` 内，不会入库。

## 2026-10-28 · 按键全面核验、Dracula 主题、分段式时间轴

### 按键全面核验

- 静态审计：`input.conf` 241 条生效绑定，**0 重复键位、0 死脚本目标**
  （审计脚本按 mpv 语义区分大小写键名，`a` 与 `A` 是不同绑定；早先报告的
  42 个"重复"全部是审计脚本自身的折叠误报，已修正口径）。
- 运行时验证：`input-bindings` 属性共 487 条（含脚本内部绑定），无一空命令；
  `Ctrl+Alt+m → sleep_timer open-menu` 确认在列。
- 脚本裸键注册（`add_key_binding` 带显式键名）与 input.conf 的同键关系均为
  有意遮蔽：mpv 中用户绑定优先，脚本绑定只在用户未占用时生效（如
  dynamic-crop 的 `C` 与 input.conf 指向同一功能、simplebookmark 的 1-9/0
  仅在其 UI 打开时用 forced binding 抢占）。无需改动。

### Dracula 主题（Catppuccin Mocha → Dracula）

官方色板：bg `282A36`、current-line `44475A`、fg `F8F8F2`、comment `6272A4`、
purple `BD93F9`、pink `FF79C6`、green `50FA7B`、red `FF5555`、orange `FFB86C`、
cyan `8BE9FD`、yellow `F1FA8C`。视频贴近层用派生深色 `191A21` / `21222C` /
`343746` 保持背景 → 菜单 → 选中的层次；主强调色取 Dracula 紫。

覆盖文件：`mpv.conf`（OSD/字幕 5 处）、`uosc.conf`（`color=` 26 个键 +
`chapter_ranges` 8 处）、`console.conf`、`context_menu.conf`、
`file_browser.conf`、`simplehistory.conf`、`simplebookmark.conf`、
`chapterskip.conf`、`stats.conf`，以及脚本内硬编码色：`skip-segments.lua`、
`manager.lua`、`music-mode.lua`、`autosubsync/autosubsync.lua`、
`system-monitor.lua`、`simplehistory.lua`、`simplebookmark.lua`、
`playlistmanager.lua`、`memo.lua`、`mpv_chapters.js`、
`script-modules/extended-menu.lua`。上游 `check` 管理的
simple-mpv-webui 与 trakt-scrobble 不动。全库扫描零 Catppuccin 残留。

### 分段式时间轴（timeline_style=segments）

- `Timeline.lua` 的 `draw_progress()` 新增 `segments` 分支：固定 24 段圆角块，
  段间距约为条高的 22%；未播段 `timeline_track` 暗色、已播段 `match` 强调色、
  当前段部分填充；保留定位圆点。segments 样式下展开条高提升到约 13px
  （默认仅约 6px，是时间轴"细"的根因）。
- `uosc.conf`：`timeline_style=bar → segments`。章节标记、skip-segments
  自定义区间、缓存纹理画在分段之上，不受影响。

### 底栏补回「打开文件 / 最近播放」

上一轮把这两项只留在空闲排是误判：播放中无法一键打开文件。现已在
`<video,audio>` 排最前加回，左排变为：打开、最近播放、CC、音轨、弹幕、
片尾跳过、标记、去黑边。

## 2026-10-28 · 界面风格对齐 Mpv∞：顶栏常驻、胶囊控件、中央暂停指示器

按 Mpv∞（Android 播放器）的界面风格调整 uosc，全部为配置层改动，无结构性
代码修改：

- `top_bar=no-border` → `always`：播放时始终显示顶栏标题排（对齐其顶部胶囊排）。
- `opacity.controls=0.08 → 0.5`：uosc 按钮本就自带圆角底衬，此前透明度接近隐形
  造成"扁平图标"观感；调到 0.5 后形成可见胶囊。`opacity.speed=0.5`、
  `opacity.title=0.5` 同理（顶栏标题获得胶囊底衬）。
- `pause_indicator=none → static`：暂停时中央常驻圆形指示器。
- 底部控件重排为「左排功能开关 · 中央播放 · 右排工具」：左排 CC / 音轨 / 弹幕 /
  片尾跳过 / 标记 / 去黑边；右排截图（新增 `command:photo_camera`）/ 睡眠定时器 /
  统计 / 播放列表 / 速度胶囊 / 更多。`stop` 从底栏移除（菜单与 SHIFT+F11 保留），
  打开文件与最近播放保留在空闲排。
- `input.conf` 的 SPACE / MBTN_LEFT / PLAY / PAUSE / PLAYPAUSE 绑定移除
  `flash-pause-indicator` 后缀：该 flash 会把指示器透明度在 300ms 内动画到 0，
  覆盖 static 模式的常驻显示，导致暂停指示器一闪即逝。

### 第二轮打磨（空闲态一致性 + 时间轴）

- 空闲态底栏：原本 4 个按钮挤在左下角、与播放态不协调；改为前后 `space` 居中，
  并补上统计入口（打开 / 最近播放 / 播放列表 / 统计 / 更多，共 5 个）。
- 时间轴：`timeline_size=12 → 18` 更饱满；`timeline_persistency=paused` 暂停时
  保持展开方便找位置；最小化细线 `progress_size=1.2 → 2.4`。
- 强调色：`time_current=CDD6F4 → 89B4FA`。已播放进度条本来就用 `match`
  （89B4FA 蓝），时钟与时间轴文字改蓝后形成贯穿的强调色。

验证：空闲态（niri 窗口截图）5 个按钮居中；播放态实渲染确认 18px 时间轴 +
蓝色进度与手柄；全套功能冒烟无 Lua 错误。

验证：1600px 窗口实渲染截图——顶栏标题胶囊、左排 6 个功能圆片、右排 6 个工具
胶囊、速度胶囊全部正确；960px 窄窗下 uosc 按 narrow 角色自动收编低优先级按钮，
属响应式行为。中央暂停指示器经 `decide-pause-indicator` 实渲染确认（双竖条居中）；
无头截图在暂停后不合成后续 OSD 更新，属测试环境限制，真实桌面会话不受影响。

## 2026-10-28 · uosc 集成补全、系统监控、滤镜预设与配置健康清理

对照 Mpv∞ 的剩余可移植项做完收尾，并清理了一轮配置健康扫描发现的问题。

### 新增

- `scripts/system-monitor.lua` + `script-opts/system_monitor.conf`：系统监控 OSD
  （`CTRL+ALT+y`），读 sysfs 与 `nvidia-smi`，显示 CPU 包温度、NVIDIA/AMD GPU
  温度与功耗、内存、电池。sysfs 同步读、nvidia-smi 异步 + 结果缓存；osd_overlay
  画布必须显式同步实际 OSD 尺寸，否则 `\pos` 会被按 1280x720 基准缩放画错位置。
  电池状态用文字（充电中/电池）而不是 emoji——libass 无 emoji 回退是本配置的
  既有约束。本机无 k10temp/coretemp，CPU 温度回退到 `acpitz`。
- 风格化滤镜预设（`CTRL+ALT+f` 循环 + 「视频滤镜 > 风格预设」菜单直达）：鲜艳 /
  电影 / 夜览暖色 / 冷峻 / 深黑 / 关闭。用 `set vf` 的单活跃语义，应用预设会
  清掉 `vf toggle` 的个别滤镜；实测 dynamic-crop 自管理的标签滤镜被清后会自动
  补回，共存正常。
- `uosc` 菜单状态提示（`update_menu_state_hints`）：睡眠定时器（剩余时间）、
  hdr-pipeline（原生/toys）、环境光晕（开/关）共 6 个分支，沿用既有硬编码模式。

### 修复

- `skip-segments` 的两个底栏按钮此前只发 `set-button` 数据、未在 `controls=`
  注册 `button:` 控件项，从未显示过。已在 `button:danmaku_menu` 后注册两个按钮；
  `skip-segments.lua` 在脚本顶层即发数据，无占位图标风险。
- README 死引用清理：`playback-info.lua`、`playlist-view.lua`、
  `quality-menu.lua`（3 个文件不存在）、`CTRL+ALT+i`、`CTRL+ALT+SHIFT+t`、
  `CTRL+ALT+c`、`CTRL+v`、`CTRL+ALT+v`（已归档的 smartcopypaste/占位脚本残留）。
  新增核对脚本口径：快捷键章节的每一行都必须能在 `input.conf` 找到绑定，
  现已归零。
- `UI-FONTS.md` 补「外部依赖」警告：MFGA 字体模块（约 237 MB）不在仓库内，
  fresh clone 会静默回退，需自行安装 `~/.local/share/fonts/MFGA/` 的
  200/300/400/700.ttf 四个字重。
- `scripts/undoredo.lua:45`：`file-loaded` 时 `time-pos` 可能尚无值（idle 起播、
  网络流缓冲），`math.floor(nil)` 在冒烟测试中稳定抛错；补默认值 0。

### 验证

- 滤镜预设 6 档 `keypress` 实测，`vf` 值逐步正确切换并复位。
- 系统监控实渲染截图核对：数据与本机传感器一致（acpitz/nvidia-smi/amdgpu
  hwmon/`/proc/meminfo`/BAT1），修复了画布缩放、emoji 丢失与 `3/0W` 三处问题。
- `luac -p`（uosc 文件按 LuaJIT 编译验证，`luac` 5.4 对其 `<const>` 语法有
  存量误报，与本次改动无关）；`git diff --check` 通过；README 键位核对归零。

### 提交拆分

- `chore(font)`：MFGA YouHei 迁移（2026-10-04 遗留的未提交改动）
- `feat`：本轮全部功能与修复，含 `linux_video_policy.conf` 的 `hdr_mode=hdr2sdr`
- `chore(archive)`：`.bak-mfga-*` 与 `audit-backups-20260924/` 移入 `archive/`

## 2026-10-28 · hdr-toys 双模式：原生直通链与替换链可切换

上一轮评估认为 hdr-toys 与常驻的 `HDR2SDR` 是替代关系、无法叠加，因此没有实施。
本次按「两条链路都保留、运行时切换」的方案补齐：原生链仍是默认，toys 是可选模式。

### 新增

- `shaders/hdr-toys/`：上游 83 个着色器（MIT）。安装为 `manager.json` 的 `check`
  来源，`baseline` 记录为 `b43e457`，不整体覆盖，便于保留本地补丁。
- `scripts/hdr-pipeline.lua` + `script-opts/hdr_pipeline.conf`：模式所有者。
  进入 toys 时快照 `tone-mapping`、`gamut-mapping-mode`、`target-*`、`icc-*`、
  `inverse-tone-mapping` 并接管，退出时按快照还原；运行期间观察这些属性，把
  其他写入方改回的值纠正过来。片源是 BT.2020 的 PQ / HLG / BT.1886 时分别套用
  上游三条链，其他片源回退原生并提示一次。
- `ALT+H` 切换模式；「画面 > HDR 处理链」提供直接用原生链、直接用 toys、
  查看当前链路三个菜单项。

### 冲突处理

计划里列的四类写入方全部处理：

- `linux-video-policy.lua`：`apply_color_policy()` 检测
  `user-data/hdr-pipeline/active` 后直接返回，不再写 `target-*`。RIFE 准入不变。
  已确认没有其他脚本消费它的 user-data。
- `input.conf` 的 HDR 热键：不做改绑，靠属性观察在 `guard_delay`（默认 80 ms）
  后纠正，并提示一次。原生模式下这些键行为完全不变。
- uosc 的 `target-peak` 菜单：同上，`target-peak` / `target-contrast` 在 toys 下
  固定为 `auto` 并纳入守护。
- `[HDR画质]` / `[电影]` / `[动画]` 与着色器配置组：实测应用后属性会被纠正，
  `glsl-shaders=` 整体替换的 toys 链也会被补回。

回退分支不使用快照里的目标参数，而是用固定的原生基线（`auto`），因为快照是进入
toys 那一刻取的，切换片源后可能残留上一支片子的值；`inverse-tone-mapping` 与
ICC 两项例外，仍从快照继承，避免抹掉用户手动启用的方案。

### 上游补丁

`shaders/hdr-toys/tone-mapping/astra.glsl` 在 baseline `b43e457` 中把 GLSL 保留字
`packed` 用作变量名（histogram fusion 那段 compute pass）。libplacebo 7.360.1 /
GLSL 460 下编译报 `unexpected PACKED_TOK`，整个 pass 失败。本地改名为
`packed_bits` 并加注释标明。升级上游前需确认是否已修，否则重新应用。

### 验证

- `luac -p` 通过；`manager.json` 仍是合法 JSON。
- 属性级：PQ / HLG / BT.2020-SDR 三种片源分别得到正确的 `target-trc` 与
  5 / 5 / 3 个 toys 着色器；bt.709 SDR 回退原生且不带 toys 着色器。
- 守护：手动写入 `tone-mapping=auto`、`target-peak=300` 后均被纠正；
  应用 `[HDR画质]`、`[Anime4K]`、`[电影]` 后属性与着色器链均被恢复。
- 还原：`set-mode native` 后所有托管属性回到 `auto`，toys 着色器清零。
- 渲染：用 zscale 造不出的真 HDR10 片源（`libplacebo` 滤镜转 PQ/BT.2020/10bit）
  实测，原生与 toys 都无过曝死黑（均值 145.6 vs 118.7），HLG 同样正常，
  无 libplacebo 编译错误。
- 已知限制：本机 `--gpu-context=waylandvk` 在无头环境无法完成初始化，渲染验证
  使用 `wayland`（EGL）完成；shader 编译与画面结果与上下文无关，但 Vulkan 下的
  实际表现仍建议在本机正常播放时确认一次。

## 2026-10-27 · 移植 Mpv∞ 可移植功能：睡眠定时器、Wyzie 字幕、环境光晕

对照 `ZHINFINITY/Mpv-infinity`（Android 播放器，非开源许可）做功能层面对比，
只移植桌面端可行的部分。绝大多数特性属于 App 层（毛玻璃 UI、手势、Cast、
Jellyfin、Media3 双引擎、热管理），不进配置。

### 新增

- `scripts/sleep-timer.lua` + `script-opts/sleep_timer.conf`：睡眠定时器。
  一次性 timeout 承载真正的截止时间，1 秒周期 timer 只刷新 OSD 和徽标，
  避免周期回调累积漂移；支持 quit / quit-watch-later / pause 三种到点动作，
  以及可选的暂停感知。入口 `CTRL+ALT+m`。自定义分钟数走 uosc 可搜索菜单，
  因为本构建的 `mp.input` 为 nil（它依赖 console，实测取不到）。
- `script-modules/http-async.lua`：curl + `mp.command_native_async` 的共享异步请求
  模块，返回可取消句柄，HTTP 状态码与响应体分开解析。只允许 http/https，并拒绝
  环回、私有与保留地址；本地代理经 `--proxy` 传递，不受该限制影响。
- `scripts/sub-wyzie.lua` + `script-opts/sub_wyzie.conf`：Wyzie 在线字幕搜索。
  Wyzie 的 `/search` 只接受 TMDb / IMDb ID，因此流程是 文件名 → 标题清洗 →
  TMDb 解析 → Wyzie 搜索 → 下载挂载。季集识别与标题清洗覆盖 `SxxExx`、`1x04`、
  `第N季第N集`、`[05]` 和中文组名格式。需自行申请免费 API key，未配置时只提示
  申请地址、不发请求。
- `shaders/ambient/ambient_glow.glsl`：环境光晕，单个文件 6 个 pass（亮部提取 +
  两级可分离高斯 + 加性合成）。用 `ALT+a` 以 `change-list glsl-shaders toggle`
  开关，不写成 profile，因为着色器配置组会用 `glsl-shaders=` 整体替换列表。

### 修复

- `input.conf` 中 3 处 `script-message-to` 目标带连字符，而 mpv 会把脚本文件名里的
  `-` 归一化成 `_`（实测 `test-name.lua` → `test_name`），配合「目标不存在不报错」
  的语义，这些命令一直静默不执行：`uosc-subtitle-lines`、`trakt-scrobble`（2 处）、
  `screenshot-to-clipboard`。
- `README.md`：uosc 版本标识 `5.12.0` → `5.13.0`；删除已不存在的 `peak-percentile`
  auto profile，改为说明由 `hdr-peak-percentile-guard.lua` 在运行时管理；
  `CTRL+ALT+m` 原有记载与实际绑定不符，改为睡眠定时器入口。

### 验证

- `luac -p` 全部通过；`git diff --check` 无空白错误。
- 睡眠定时器：设 0.05 分钟（3 秒），进程在 4.3 秒退出；取消后不再触发；
  `user-data/sleep-timer/*` 的 active / remaining / action 值正确。
- HTTP 模块：环回、内网段、`file://` 均被拒绝；公网 HTTPS 返回 200 且响应体完整。
- Wyzie：标题解析为 `The Mandalorian`、S2E8，TMDb 解析出 id `82856`；
  无效 key 返回 403 并被正确提示。
- 光晕：默认参数下仅 1.39% 像素变化，且集中在亮区周围（变化包围盒
  401–546 × 191–341）；`STR=0` 时只剩 1 个色阶的取整差异。

### 未实施

- hdr-toys：已改为「原生链与替换链双模式可切换」并在 2026-10-28 的记录中实施，
  见上方条目。
- 视频压缩转码、主题切换系统、FRAME_EXTEND 黑边外延：投入产出比低或仅全屏
  字母盒有意义，按计划暂不做。

## 2026-09-18 · Yaozhi 可移植性归一化

- 新增 `PORTABILITY-AUDIT.md`，将 Yaozhi 功能统一分为 Linux 原生、脚本、Shader/VapourSynth、需要私有 patch、Windows 专属五类。
- 明确 Linux 默认链路为 mpv 0.41.0 + FFmpeg 9.0.1 + libplacebo 7.360.1 + gpu-next/Vulkan/NVDEC/PipeWire。
- 不再把 Yaozhi Windows 自编译核心、D3D11、SMTC、Atmos 私有桥接和 Windows 便携运行时作为 Linux 依赖。
- release 模块改名为 `script-modules/emo-release.lua`，同步 stats.lua 引用，统一播放器品牌为 mpv-Emo Linux。


记录配置仓库的同步与结构调整。日常小改动见 git 提交历史；每次与
mpv-Yaozhi 便携包同步后，在此追加一条记录，写明合并范围、保留的本地
定制和跳过的内容，方便下次同步时对照。

同步流程约定：

1. 先提交本地当前状态作为还原点快照。
2. 在 git 历史中找到本地定制版首次入库的提交作为三方合并基点，对
   双方都改过的文件执行 `git merge-file` 三方合并，禁止整目录覆盖。
3. 合并后对全部改动文件做 `luajit` 语法解析，再用 `--idle` 冒烟测试
   确认无脚本加载错误。
4. 检查 `script-opts/` 键名与新脚本的选项表是否兼容。
5. 在本文件追加记录并提交。

## 2026-08-29 同步 Yaozhi 8.29 更新

来源：`~/Downloads/mpv-Yaozhi/portable_config`（2026.8.29 版便携包，
含当天发布的 uosc 菜单改版）。同步前快照提交为 `cd721b4`，本次同步
提交为 `007b86e`，如需回退可 `git revert 007b86e`。

### uosc（8 文件三方合并）

以 `ecbb57c`（本地定制版首次入库）为基点，对 `main.lua`、
`elements/Menu.lua`、`elements/Timeline.lua`、`elements/Button.lua`、
`elements/TopBar.lua`、`lib/menus.lua`、`lib/cursor.lua`、
`lib/utils.lua` 三方合并。

引入 Yaozhi 新版特性：

- 画面区域右键菜单贴近鼠标位置打开（`menu-blurred-at` 消息与 Menu 的
  `anchor_x` / `anchor_y` 锚点），配套 `conditional-rightclick.lua` 更新。
- 主菜单紧凑布局与 hint 省略号参数（`hint_max_ratio` 等）。
- 文件名自然排序浮点数修复（上游 5.13.0 的 fix）。

保留的本地定制（合并后逐项验证存在）：

- `timeline_mbtn_right` 时间轴右键章节菜单（本地 Timeline 实现 +
  `uosc.conf` 在用）。
- 按钮 `primary_click` 全点击修复，防止点击穿透（Yaozhi 仍为
  `primary_down`，保留本地）。
- cursor disablers：console 等 mpv 界面打开时挂起 uosc 光标处理。
- TopBar 关闭键 hover 使用 `config.color.error`（Yaozhi 为硬编码蓝色）。

冲突处理：`Menu.lua` 构造函数处两侧初始化都保留；`lib/utils.lua` 两处
属性读取写法差异取 Yaozhi 版，顺带修复本地曾意外退化丢失的自然排序
浮点修复（`padnum`）。

### uosc_danmaku（3 文件）

- `apis/dandanplay.lua`：集数请求竞态防护（防止旧请求覆盖新结果）。
- `sites/bilibili.lua`：响应 XML 合法性校验 + `--compressed`。
- `main.lua`：历史记录关联（`association`）修正。

本地 `modules/menu.lua`、`modules/render.lua` 的粉紫配色是本地定制，
未同步。

### 共享脚本（同步 6 个，跳过 3 个）

| 文件 | 说明 |
| --- | --- |
| `thumbfast.lua` | 新版含两阶段预览（先关键帧后精确画面）、`alist` / `fast_seek` 新选项；本地 `max_height=200` 等个人设置保留 |
| `stats.lua` | 新版；补齐硬依赖模块（见下） |
| `conditional-rightclick.lua` | 改用 `menu-blurred-at`，右键菜单开在鼠标处 |
| `startup-format-logos.lua` | 新增 DRA 音频编码识别，重构 APE 识别 |
| `dynamic-crop.lua` | 起播时视频尺寸未就绪会自动重试（适配 VapourSynth / RIFE 首帧窗口）；Yaozhi 侧静音了一条裁剪 OSD 提示 |
| `simplehistory.lua` | 新版修复；补回本地 2 处 `F4D6CD` 粉色 OSD 定制 |

跳过及理由：

- `music-mode.lua`：差异仅为"音乐模式→音乐播放模式"措辞与配色，
  无功能修复。
- `hdr-mode.lua`：Windows 专属（依赖 `display-info.dll`），本地版本
  开头即非 Windows 直接 `return`，属死代码。
- `autoload.lua`：两边是同一血统的不同定制变体（本地有
  `MAX_ENTRIES` / `MAX_DIR_STACK` / `directory_mode` 等自己的改动），
  整取会丢失本地逻辑，留待有实际需求时再做人工合并。

另外确认 `episode-preferences`、`open_dialog`、`playlistmanager`、
`skip-segments`、`evafast`、`history-bookmark` 为本地更新，不需要反向
同步。

### 配套调整

- `script-modules/audio-stats-info.lua`：新 stats.lua 的硬依赖，从
  Yaozhi 补齐；`startup-logo-bounds.lua` 两边一致，无需变动。
- `script-opts/startup_format_logos.conf`：`audio_priority` 补上
  `dra`，与新脚本默认值对齐。

### 验证

- 全部改动 Lua 文件通过 `luajit` 语法解析。
- `--idle` 冒烟测试：`uosc-version`、`uosc_danmaku-version` 正常广播，
  全部脚本零加载错误；新 stats.lua 的模块加载无报错。
- `script-opts/` 全部相关 conf 键名与新脚本选项表比对，无失效键；
  `thumbfast.conf` 新键 `alist`（默认关）、`fast_seek`（默认开）走
  合理默认值。

### 遗留事项

- `manager.json` 的 `uosc_danmaku` 源指向 `Tony15246/uosc_danmaku`，
  但本地实际血统（含 `modules/resolver_affinity.lua`，Yaozhi 系）在该
  仓库 main / dev 分支均不存在，其 `check` 结果仅供参考，不能作为
  更新依据。
- uosc `baseline` 仍为 `5.12.0`：合并后的本地内容相当于"5.13.0 开发
  快照 + Yaozhi 8.29 定制 + 本地增强"，`main.lua` 的版本字符串未改。

## 2026-09-07 同步 Yaozhi 9.7（V1.0.0）更新

来源：`~/Downloads/mpv-Yaozhi/portable_config`（2026.9.7 版便携包，
V1.0.0）。同步前快照提交为 `52cccab`。仍以 `ecbb57c` 为三方合并基点，
只同步可移植到 Linux 的脚本与配置，Windows 播放核心 / Atmos / 系统媒体
控制等二进制功能不涉及。


### 2026-09-18 · 播放自动化与 Linux 策略增强

- 新增 `live-adaptive-quality.lua`：依据实际直播 demuxer 缓存水位与缓存暂停状态，在 resolver 提供的真实画质档位之间自动降级；缓存长期稳定后逐级恢复，带切换冷却与单文件切换上限，避免网络抖动造成画质来回跳变。
- 现有 `online-media.lua` 的备用 candidate、直播断流重连与画质重解析继续作为底层恢复链，自动画质控制只通过其公开 `online-media-select-quality` 消息切换，不绕过 resolver。
- `autoload.conf` 开启 `same_series=yes`：同目录按自然排序自动识别相似系列；现有 autoload playlist-next 负责自动下一集。
- `auto-save-state.conf` 保存周期调整为 15 秒；仍保持“播放中延迟写入、暂停/卸载安全落盘”，配合 mpv `watch-later` 的逐文件 key 保存播放位置。
- `simplehistory.conf` 改为 `resume_option=notification`、2% 阈值：重新打开有进度的视频时先询问恢复，不强制覆盖用户选择。
- 新增 `linux-video-policy.lua`：在 Linux 上按 PQ/HLG/BT.2020 自动维持 gpu-next 的 HDR/SDR 原生色彩管理；同时检查本机 RIFE/VapourSynth/k7sfunc 依赖与分辨率/FPS 安全范围。当前机器缺少 `k7sfunc`，因此不会偷偷启动失效 RIFE，而是保持原生播放。
- 视频处理继续由现有 `adaptive-quality.lua`/`rife.lua`/HDR 条件 profile 负责已验证能力；Linux 策略层只做准入与保护，不覆盖用户手动 Shader。
- uosc 保持现有 Catppuccin Mocha / 浮动 Dock / 动画与重复“更多”按钮修复，不再为了审美引入新的第三方 UI 依赖。

### uosc 界面（6 文件 + 1 新模块）

- `elements/Menu.lua` 采用 Yaozhi 9.7 新版：多级菜单贴边自动避让、进入子
  菜单后整页展开并带返回行；新增依赖 `lib/menu-layout.lua`。
- `main.lua`、`lib/menus.lua`：清晰度回退显示（无清晰度列表时显示实际
  分辨率 / 帧率）、菜单命令参数分层校验（异常地址不再拖垮 uosc）、在线
  播放列表元数据到达后合并刷新。本地 `timeline_mbtn_right` 选项保留。
- `elements/TopBar.lua`：标题与按钮按窗口高度连续缩放（540p 0.8x 起，
  4K 约 3x），不再重复叠加系统 DPI。
- `elements/Controls.lua`：竖屏播放保留完整主操作行并居中播放 / 暂停。
- `elements/BufferingIndicator.lua`：真实缓冲约 0.7 秒后才提示，取消整幕
  暗屏与中央大图标，提示贴近控制栏。
- 本地保留：Catppuccin 配色、字体与 `uosc.conf` 全部取值（上游差异仅为
  Windows 字体 / HiDPI 文案），`Timeline.lua` 本地版已含 9.7 全部改动，
  未重复覆盖。

### uosc_danmaku（5 文件）

`main.lua`、`apis/dandanplay.lua`、`apis/extra.lua`、
`modules/render.lua`、`modules/utils.lua`：请求代际取消与旧集清理
（切集 / 重新关联不再残留旧弹幕）、来源关联重建、无效来源分层拦截、
弹幕占用布局发布（统计面板避让）。本地弹幕配色与自定义来源保留。

### 在线媒体（online-media）

- `resolve_live.py`：抖音真实分辨率 / 帧率 / 码率 / HLS 与 FLV 档位合并、
  同档最高画质别名合并。
- `online-media.lua`：按上游 9.7 重构同步（直播断流有限次自动恢复、
  YouTube 路由与失败分类、系统代理协商等），并做 Linux 适配：运行时
  路径走 `script-opts/online_media.conf`（venv Python、系统 yt-dlp /
  deno）、临时目录用 `TMPDIR`、无专用 Cookie 文件时复用 Firefox 登录、
  登录文案改为 Firefox 提示。
- 新增 `resolve_youtube.py`；`script-modules/online-media-router.lua`
  增加 YouTube 链接分类。
- `bilibili-account.lua` 保持本地版（上游差异仅 Windows 路径）。

### 共享脚本与统计

- `stats.lua`：右上角版本标识（新增本地
  `script-modules/emo-release.lua`）、长页按实际文字高度自动避让底栏
  与弹幕预留空间；配套 `script-modules/media-format-info.lua` 更新
  （Dolby Vision / 实际解码器识别）。
- `chapterskip.lua` 04-30 上游修复；`auto-save-state.lua` 播放中延迟落盘；
  `fix-avsync.lua` 网络流豁免；`history-bookmark.lua` 路径哈希与环境传递
  修复；`mpv-animated.lua`、`sub_export.lua` 改用参数数组避免 shell
  引号问题；`sub-assrt.lua` URL 解码修复；`uosc-subtitle-lines.lua`
  搜索样式更新。
- `episode-preferences.lua`：同一列表切集按字幕语言 / 简繁标记匹配，
  避免轨道编号变化选错字幕。
- `simplehistory.lua`：直播只保存可重新解析的直播间地址。
- `open_dialog.lua`：ISO 交给 `auto_iso_loader.lua` 改写，Linux 保留
  zenity 文件夹 / 多选。
- `persist_properties.conf`：弹幕开关跨文件保持。

### 新增脚本

- `strm-loader.lua`：本地 UTF-16 STRM 规范化为 UTF-8（UTF-8 / 网络流
  保持原生路径）。
- `media-format-metadata.lua`：解析 demuxer 报告的 Dolby Vision 配置，
  供统计与时间轴徽标使用。

### 跳过及理由

- 播放核心 / mpv-Atmos / orender / ASIO / SMTC / d3d11 显卡策略 /
  `hdr-mode.lua` / `mpv-cropscreen.lua` / `screenshot_desktop.lua` /
  `sdl-fallback.lua` / `webdav_shortcut.lua` / `network-backend.lua` /
  `audio-passthrough.lua` / `yaozhi-atmos-mode.lua` /
  `yaozhi-donation.lua`：Windows 专属。
- YouTube 专用 Chrome/Edge 登录窗口（`youtube-account.lua`、
  `youtube_cookie_import.py`）：Windows 路径 + CDP；Linux 沿用 Firefox
  cookies 方案。
- 蓝光标题列表与原盘菜单（`bluray-titles-menu.lua`、`disc-menu.lua`、
  相关 conf）：依赖原盘 JRE / libbluray 组件，本地未启用原盘菜单栈。
- file-browser 及其 fork 改动（`navigation/mouse.lua`、AList 插件、
  `file_browser.conf`、keybinds）：目录由 `manager.json` 的 replace 模式
  对接 OSS 上游，Yaozhi fork 不混入。
- `autoload`、`trackselect`、`playlistmanager`、`music-mode`、
  `sub-fastwhisper`、`evafast`：本地为同血统的不同定制变体，整取会丢
  本地逻辑 / 依赖缺失脚本（如 `seek_feedback`），维持本地版。
- `mpv.conf`、`input.conf`、`inputevent_key.conf`：上游改动整体面向
  Windows（`ytdl=no` + 全量 exclude 等）；本地保留 `ytdl=yes` 架构与
  既有键位，对应功能已通过脚本层同步。
- 各 `script-opts/*.conf` 仅核对键名，不覆盖本地字体 / 颜色 / 路径值。
- 删除已跟踪的 `online-media/__pycache__/*.pyc` 运行时缓存。

### 验证

- 全部改动 Lua 通过 `luajit` 语法解析。
- `mpv --idle --vo=null --ao=null` 冒烟测试通过，无脚本加载错误。
- `script-opts/` 键名与新版脚本选项表比对一致（uosc、uosc_danmaku、
  chapterskip、stats、auto_save_state、online_media 等）。

### 补充（核对后追加）

- `ai-interpolation.lua` 同步 9.7 的可移植部分：缩短预热启动等待
  （`start_delay` 0.8→0.35）、就绪轮询可配置
  （`startup_verify_interval`），并补充预热阶段 / 计时与建模缓存提示
  的 user-data 与 OSD。配置保留本地 `enabled=no` 默认不自动启用。
- `adaptive-quality.lua` 未同步：上游差异为 d3d11-adapter 手动显卡选择
  （Windows 专属），无 Linux 相关改动。
