# 性能基准与测量方法

> 建立: 2026-11-18。环境: 宿主 mpv 0.41.0 / RTX 4050 Laptop 6GB / Wayland(niri) 144Hz / FFmpeg 9.0.2。
> 工具: `tests/integration/perf-check.sh [startup|playback|screenshot|scripts|all]`（宿主机执行, 只测量不改配置）。

## 基线数据（2026-11-18, 多轮取中位）

### 1. 启动到首帧（`--frames=1` 完整退出耗时）

| 配置 | 中位 | 说明 |
|---|---|---|
| 空配置目录 | 1355~1625 ms | mpv 核心本身 |
| 完整配置（100 脚本） | 2442~3834 ms | 随系统负载波动 |
| **脚本+配置开销** | **约 1.0~1.5 s** | 其中 mpv.conf 解析仅约 75ms（`--load-scripts=no` 实测），其余为 100 个脚本初始化 |

- 脚本加载与 demux **并行**进行，日志剖析未发现单点大头（86 个脚本加载期静默、均摊约 9.5ms/个）。
- 结论: 开销是功能脚本数量的固有成本；懒加载化属架构改造（收益上限 1s 级、回归风险高），
  已在 ADR 记录为未来可选项，不盲改。

### 2. 播放丢帧（AV1 1080p60 900 帧, 完整配置, vulkan-copy）

| 指标 | 值 |
|---|---|
| frame-drop-count | **0** |
| decoder-frame-drop-count | **0** |
| estimated-vf-fps | 60.0（满帧） |
| display-fps | 144.06 |
| GPU 利用率（t=2s 单点采样） | 12% |

- 结论: 本机 AV1 60fps 无压力。4K 高负载场景由 content-adaptive 掉帧/热降档机制自动
  覆盖（见 docs/features/QUALITY-BUDGET.md），无需额外干预。

### 3. 截图耗时（暂停帧 IPC 往返 ×3 中位）

| screenshot-webp-compression | 中位 |
|---|---|
| 6（当前配置） | 16 ms |
| 4 | ~0-12 ms |

- 截图为异步离播放路径操作，两者都不构成瓶颈；**保持 6（质量优先），不做无意义降级**。

### 4. 已修复的性能相关缺陷

- `tests/integration/perf-check.sh` 开发过程中发现测试片无音轨时 `--frames` 计数
  不受音频时钟约束（数秒内放完导致读数竞态），测试片已混入静音轨钉住实时节奏。

## 复跑方法

```bash
# 宿主机（容器内 mpv 不可见）
distrobox-host-exec sh -c 'cd ~/.config/mpv && bash tests/integration/perf-check.sh all'
# 单项: startup / playback / screenshot / scripts
```

输出 JSON 明细落 `/tmp/perf-check-<时间戳>/`，用于开启新功能前后对比（路线图 14.2）。

## 已知测量注意点

- 宿主经 distrobox 调用时, 长驻子进程可能被会话回收; 用容器侧后台任务承载前台
  distrobox 调用（本次采用）, 或宿主终端直接跑。
- 启动项受系统负载影响大, 对比时两侧都要跑 3 次取中位。
- 日志中 thumbfast 子进程的硬解行会混入主实例输出（勿据此判断主实例 hwdec）。
