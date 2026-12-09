# DEPENDENCY-MATRIX.md: 依赖矩阵

> 生成: 2026-11-18 Phase 0。可选性: required(核心功能必需) / optional(缺则对应功能降级)。宿主实测环境: CachyOS + mpv 0.41.0 + RTX 4050。

## 运行时核心

| 依赖 | 平台 | 版本基线 | 可选性 | 缺失时降级行为 | 实测 |
|---|---|---|---|---|---|
| mpv | 全部 | 0.41+ (README) | required | 播放器不可用, deploy.py 退出码 2 | available |
| libplacebo | 全部 | v7.387.0 随 mpv | required | gpu-next 不可用 | available |
| FFmpeg | 全部 | n9.0.2 随 mpv | required | 打不开异容器 | available |
| Python | 全部 | 3.9+ (deploy.py), 宿主 3.14.10 | required | deploy.py/online-media/翻译层不可用 | available |
| git | 全部 | 2.56.1 | optional | manager.lua 更新器不可用 | available |

## 网络 / 在线媒体

| 依赖 | 平台 | 可选性 | 缺失时降级行为 | 实测 |
|---|---|---|---|---|
| yt-dlp | 全部 | optional | 在线播放/解析不可用, 本地播放不受影响 | available (2026.10.26) |
| Deno | 全部 | optional | 部分 JS 解析器降级 | available (2.9.8) |
| online-media/runtime venv | 全部 | optional | bilibili/直播 resolver 不可用, resolver 回退 yt-dlp | available (manifest 架构一致) |
| curl | 全部 | optional | sponsorblock/skip-segments 拉取段落数据降级 | available |
| wl-copy/wl-paste (Wayland) | Linux | optional | uosc 复制粘贴降级; xclip 为 X11 兜底 | available |
| xclip | Linux/X11 | optional | X11 会话剪贴板不可用 | available |
| PowerShell 剪贴板 | Windows | optional | unverified (声明分支存在) | unverified |
| pbcopy/pbpaste | macOS | optional | unverified | unverified |

## AI 画质链 (VapourSynth)

| 依赖 | 平台 | 可选性 | 缺失时降级行为 | 实测 |
|---|---|---|---|---|
| VapourSynth (系统) | Linux | optional | vf vapoursynth 不可用, 原生帧率 | available |
| vsmlrt (含 RIFE 模型) | Linux | optional | rife.lua 回退, deploy.py 显示 degraded | **缺失 (degraded)** |
| k7sfunc | Linux | optional | linux-video-policy 准入判 unavailable (诚实降级) | **缺失** |
| onnxruntime / TensorRT | Linux | optional | ort_cuda/trt 后端不可用 (ncnn 因 GridSample 算子不支持 RIFE, 代码注释已说明) | 未测 |
| vapoursynth-misc (SCDetect) | Linux | optional | rife.lua 内置 std.PlaneStats 等效回退 | 未测 |
| Windows 便携包 runtime | Windows | optional | ai-interpolation.py runtime_ready() 判不完整, ai-available-backends=none | unverified |

## 字幕 / 音频辅助

| 依赖 | 平台 | 可选性 | 缺失时降级行为 | 实测 |
|---|---|---|---|---|
| MFGA 字体四字重 | 全部 | optional | UI 回退系统字体, 功能不受影响 (FIRST-RUN.md) | available (用户字体目录) |
| PipeWire/Pulse | Linux | required (音频) | 无声 | available (PipeWire 1.6.11) |
| WASAPI / CoreAudio | Win/mac | required (音频) | platform.conf 声明, unverified | unverified |
| zenity / kdialog | Linux | optional | open_dialog.lua 文件选择降级 | 未测 (本机未验证) |
| ffmpeg CLI | 全部 | optional | mpv-animated/cropscreen/sub_export 不可用 | 宿主随 mpv 提供 |
| mediainfo | 全部 | optional | command_palette 媒体信息降级 | 未测 |

## 依赖缺口结论

1. 唯一实测缺口: vsmlrt + RIFE 模型 (+可选 k7sfunc)。安装属于用户自装系统包 (本任务只提供清单, 不代装):
   ```bash
   # Arch 系 (宿主自行决定源): vapoursynth-plugin-mlrt 系列
   # emoeem 自建仓库提供 vapoursynth-plugin-mlrt-ncnn-runtime (含 vsmlrt.py + RIFE v4.6 模型)
   # 安装后 python3 -c "import vsmlrt" 应成功; deploy.py --check 会转 available
   ```
2. 未安装时所有相关脚本均已诚实降级, 不出现"显示启用但实际未插帧"的假状态 (deploy.py degraded + policy unavailable + rife.lua 回退三处一致)。
