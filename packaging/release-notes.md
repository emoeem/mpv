## mpv-Emo 懒人包 {{VERSION}}

开箱即用的 mpv 深度定制配置（Linux / Windows / macOS 共用同一份配置）。本版起由 GitHub Actions 自动打包，每种设备拿到的是对应形态的分发包。

### 先选对包

| 设备 | 下载文件 | 形态 | 怎么用 |
| --- | --- | --- | --- |
| Windows | `mpv-emo-windows-{{VERSION}}.zip` | 完整便携包（自带 mpv.exe / mpv.com / d3dcompiler_43.dll / vulkan-1.dll + `portable_config/`） | 解压后双击 `mpv.exe` 即用 |
| Linux | `mpv-emo-config-unix-{{VERSION}}.zip` | 纯配置 + `install.sh` | 解压后 `bash install.sh` 交互安装 |
| macOS | `mpv-emo-config-unix-{{VERSION}}.zip` | 纯配置 + `install.sh` | 解压后 `bash install.sh` 交互安装（需先 `brew install mpv`） |

### Windows 使用说明

1. 下载 `mpv-emo-windows-{{VERSION}}.zip`，解压到任意目录（路径可含中文和空格）。
2. 双击目录里的 `mpv.exe` 即可播放，mpv 便携模式会自动加载同目录 `portable_config/` 下的全部配置。
3. **文件关联（可选）**：双击包根的 `associate.bat`，把 `mpv-Emo` 登记到“打开方式”和“默认应用”（默认接入 mkv / mp4 / mp3 / flac 等 46 个音视频与播放列表扩展名）。Windows 10/11 的 UserChoice 保护不允许脚本静默改默认程序，脚本会自动打开“默认应用”设置页，在 `mpv-Emo` 条目里点选一次即可；也可对媒体文件右键 -> 打开方式 -> 选择其他应用 -> mpv-Emo -> 始终使用。撤销：`associate.bat -Uninstall`。
4. 想把配置装进 `%APPDATA%\mpv`（而不是用便携模式）：运行 `portable_config\install.bat`，按提示操作；它会备份旧配置、补建运行时目录，并询问是否重建在线媒体 venv 和文件关联。
5. 移动了便携包目录后，重新双击一次 `associate.bat` 即可让关联指向新位置。

### Linux 使用说明

```bash
# 1. 依赖（Arch 示例，Debian/Ubuntu 换成 apt 包名）
sudo pacman -S mpv yt-dlp git deno python wl-clipboard xclip zenity

# 2. 解压 unix 包后交互安装（复制配置到 ~/.config/mpv，备份旧文件，补建运行时目录，可选重建 venv）
unzip mpv-emo-config-unix-{{VERSION}}.zip
cd mpv-emo-config-unix-{{VERSION}}
bash install.sh

# 3. 起播
mpv --force-window=yes
```

- 不想交互：`bash install.sh --all`；只检测不安装：`bash install.sh --check`；跳过 venv：`--skip-venv`。
- `gpu-context` 已改为 `auto`：Wayland 自动选 `waylandvk`，X11 自动选 `x11vk`，无需再手改配置。

### macOS 使用说明

```bash
# 1. 依赖
brew install mpv yt-dlp git deno python

# 2. 解压后交互安装
unzip mpv-emo-config-unix-{{VERSION}}.zip
cd mpv-emo-config-unix-{{VERSION}}
bash install.sh

# 3. 起播
mpv --force-window=yes
```

若系统提示脚本来自未验证开发者（Gatekeeper），可执行 `xattr -d com.apple.quarantine install.sh` 或右键打开一次后再运行。

### 校验下载

每个 Release 都附 `SHA256SUMS.txt`：

```bash
# Linux
sha256sum -c SHA256SUMS.txt
# macOS
shasum -a 256 -c SHA256SUMS.txt
```

```powershell
# Windows PowerShell
Get-Content SHA256SUMS.txt | ForEach-Object {
  $h, $f = $_ -split '\s+', 2
  if ((Get-FileHash $f -Algorithm SHA256).Hash.ToLower() -ne $h) { throw "校验失败: $f" }
}
Write-Host "SHA256 校验通过"
```

### 本版更新

- **三平台自动打包**：GitHub Actions `Release` 工作流按 tag 构建并发布两种包；Windows 便携包内置上游 shinchiro 构建的 `mpv.exe` / `mpv.com` / `d3dcompiler_43.dll`，并附带 `vulkan-1.dll`（Khronos Vulkan 加载器，修复无 Vulkan 运行时的机器启动报「找不到 vulkan-1.dll」）与 `mpv-icon.ico`，解压即用。
- **交互式安装器**：`install.sh`（Linux / macOS）与 `install.bat` / `install.ps1`（Windows），支持备份旧配置、`deploy.py --prepare`、在线媒体 venv 重建。
- **Windows 文件关联**：新增 `associate.bat` / `associate.ps1`，登记 46 个音视频与播放列表扩展名到打开方式 / 默认应用，支持 `-Extensions`、`-MpvExe`、`-DryRun`、`-Uninstall`、`-Machine`。
- **`deploy.py`**：新增 `--rebuild-venv`（按平台重建 `online-media/runtime` 并回写 manifest 架构）；Windows `AMD64` 归一化为 `x86_64`；补上 `online-media/requirements.txt`；便携包旁 `mpv.exe` 自动识别。
- **配置兼容修复**：`platform.conf` 的 `gpu-context` 改为 `auto`，修复 Windows / macOS 解析 `waylandvk` 时报 `Option gpu-context: 'waylandvk' isn't supported`；`[platform-windows]` 新增 `title-bar=no`，去掉 Windows 原生标题栏，最小化/最大化/关闭由 uosc 顶栏按钮提供。
- **WebUI 降级**：`simple-mpv-webui` 在缺少 LuaSocket 的 mpv 构建上禁用并告警，不再抛 `Lua error: module 'socket' not found`。
- **功能与文档**：在线媒体与字幕翻译、六页展示文档、Python 测试层（108+ 用例）。

### 包内说明

- **不含** UI 字体 `MFGA YouHei`（授权未定），按包内 `FIRST-RUN.md` / `UI-FONTS.md` 自备，放到 `fonts/MFGA/`。
- **不含** 任何个人凭据（`online-media/bilibili-cookies.txt`、`script-opts/trakt_scrobble.conf`、字幕翻译 API 密钥）。
- 在线媒体 venv 不能跨平台复用，用 `deploy.py --rebuild-venv` 或安装器按平台重建。
- 已知未真机验证项：Windows / macOS 的硬解、音频输出、剪贴板脚本分支（CI 已覆盖打包结构、`deploy.py` schema、Ubuntu mpv 冒烟）。完整说明见仓库 `README.md` 与 `PORTABILITY-AUDIT.md`。
