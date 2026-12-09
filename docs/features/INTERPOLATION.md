# 插帧 (RIFE / VapourSynth) 能力说明

> 更新: 2026-11-18。范围: Linux 手动插帧链路 (rife.lua)、Linux 自动准入 (linux-video-policy.lua)、Windows 便携包链路 (ai-interpolation.lua)。

## 1. 三条链路的职责

| 链路 | 入口 | 运行时 | 适用 |
|---|---|---|---|
| rife.lua (手动) | `CTRL+ALT+r` / `script-binding rife/toggle` | 系统 VapourSynth + vsmlrt (RIFE v4.6, backend ort_cuda/trt/ncnn) | Linux 桌面实机 |
| linux-video-policy.lua (自动准入) | 按片源分辨率/帧率发布 `user-data/linux-video-policy/rife-*` | k7sfunc 栈; 仅准入判定, 不自动启用 rife.lua (有意设计) | Linux 桌面实机 |
| ai-interpolation.lua (便携包) | `script-opts/ai_interpolation.conf` + uosc 菜单 | Windows 便携 runtime (VSScript 预载, TensorRT/Vulkan 双后端, benchmark + HDR 准入 + 启动门) | Windows |

## 2. rife.lua 状态机 (user-data/rife)

```text
off        未开启 (默认)
preparing  预检无法执行 (环境无 python), 跳过预检按原流程启用, 最终以 mpv 初始化为准
active     滤镜在 vf 链且未被移除
degraded   预检确定依赖缺失 (vapoursynth/vsmlrt), 不启用, 不占滤镜链
failed     已启用但滤镜初始化失败被 mpv 移除 (6 秒窗口内) 或 .vpy 写入失败
```

- 发布字段: `active / state / reason / model / multi`。`active/model/multi` 是 uosc Timeline 胶囊的读取契约 (Timeline.lua:1009), 不可改名; 有测试锁定 (tests/python/test_config_contracts.py)。
- 预检是代理检查: `python3 -c "import importlib.util ..."` (argv 数组子进程); 最终裁决权在 mpv 滤镜初始化。
- 回退路径: 滤镜被 mpv 移除 → vf 观察者同步状态为 failed/off, 不遗留半开状态; 关闭时 `vf remove @rife` 清理滤镜, .vpy 写在缓存目录且同名覆盖, 无子进程残留。

## 3. 依赖与安装 (用户自装系统包)

宿主当前状态 (2026-11-18): vapoursynth 可导入, vsmlrt / k7sfunc 缺失 → 预检 degraded, deploy.py 显示 degraded, 自动准入 unavailable。三者口径一致, 不出现"显示启用但实际原生帧率"的假状态。

```bash
# Arch 系安装 (自行选择信任的源):
#   emoeem 自建仓库提供 vapoursynth-plugin-mlrt-ncnn-runtime
#   (含 libvsncnn 插件 + vsmlrt.py + RIFE v4.6 模型)
#   注意: NCNN 后端不支持 RIFE 的 GridSample 算子, N 卡请配置 backend=ort_cuda 或 trt
#   TensorRT 后端另需本机 TensorRT; ort_cuda 需 onnxruntime + CUDA
python3 -c "import vsmlrt"                      # 装完自检
python3 deploy.py --check                        # RIFE 项应转 [可用]
```

模型文件由 vsmlrt 在首次使用时下载到 `~/.cache/vsmlrt/`; 离线机器需预先放置。

## 4. 边界准入 (已实现)

- HDR/DV/HLG、VFR、光盘/ISO、倍速播放、直播、码流音频等安全回退由 ai-interpolation.lua (Windows) 与 linux-video-policy.lua (Linux 准入) 承担; rife.lua 为手动开关, 用户自担片源适配, 滤镜失败自动回退原生帧率。
- linux-video-policy 的自动准入默认不启用 rife.lua (准入控制器), 原因注释见 linux-video-policy.lua:106-109。

## 5. 已知限制

1. benchmark/吞吐量自动判定仅 Windows 便携包链路实现; Linux 手动链路无预基准, 依赖 mpv 初始化失败回退。
2. 预检探的是 PATH 上 python3 的模块; 若 mpv 链接的 libpython 指向不同环境, 预检可能误判 (罕见; 此时表现为 preparing/failed 并附终端日志)。
3. 宿主安装 vsmlrt 后的真实吞吐量/HDR 场景实测尚未执行 (待用户装包后按 §6 复验)。

## 6. 安装后复验步骤 (手动, 宿主机)

```bash
# 1. 状态确认
distrobox-host-exec python3 /home/emo/.config/mpv/deploy.py --check
# 2. 真实开启 (IPC 驱动, 观察状态机走 preparing->active 且 vf 链出现 @rife)
mpv --config-dir=~/.config/mpv --input-ipc-server=/tmp/mpv-rife <视频文件>
# 另一终端:
echo '{ "command": ["script-binding", "rife/toggle"] }' | socat - /tmp/mpv-rife
echo '{ "command": ["get_property", "user-data/rife"] }' | socat - /tmp/mpv-rife
echo '{ "command": ["get_property", "vf"] }' | socat - /tmp/mpv-rife
# 3. 统计页 (i 键) 对比插帧前后 GPU/渲染时间; 快速切镜场景确认无跨场景插帧伪影
```
