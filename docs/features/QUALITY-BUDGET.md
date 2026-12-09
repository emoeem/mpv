# 画质预算与热降档功能说明

> 更新: 2026-11-18 (路线图 Phase 5 增量)。现有引擎: `content-adaptive.lua` (内容自适应超分+掉帧降档) / `adaptive-quality.lua` (分层 guard) / `system-monitor.lua` (温度采样)。

## 1. 本轮新增 (Phase 5 最小增量, ADR-0001 路线)

### 1.1 system-monitor 采样快照发布

`system-monitor.lua` 在覆盖层可见采样期间, 把读数发布到:

```text
user-data/system-monitor = {
    gpu_temp, gpu_util, gpu_power, gpu_limit,   -- 数值或 nil
    gpu_source = 'nvidia' | 'amdgpu' | 'none',
    cpu_temp, updated
}
```

消费者必须自带兜底采样 (system-monitor 只在覆盖层开启时采样, 不做常驻后台)。

### 1.2 content-adaptive 热降档 (thermal degrade)

与掉帧降档同模式的双向档位控制, 共用既有 `state.degrade` 档位:

```text
升温: GPU 温度连续 thermal_bad_samples 次 >= thermal_ceiling
      且距上次档位变化 >= thermal_cooldown_s → 降一档 (OSD: GPU 高温，已自动降档)
回落: 温度 <= ceiling - thermal_hysteresis 连续 thermal_good_samples 次
      且冷却满足 → 恢复一档 (OSD: GPU 温度回落，已恢复一档)
滞回带内: 不计好坏样本 (防边界抖动)
```

配置 (`script-opts/content_adaptive.conf` 可覆盖, 默认偏保守):

| 选项 | 默认 | 说明 |
|---|---|---|
| `thermal_degrade` | yes | 总开关 |
| `thermal_ceiling` | 90 | 降档阈值°C; **没有通用安全温度, 请按机型调整** (笔记本 N 卡常见 87-93) |
| `thermal_hysteresis` | 6 | 恢复滞回 °C |
| `thermal_bad_samples` | 3 | 连续超阈值次数 (采样间隔 10s → 约 30s 确认) |
| `thermal_good_samples` | 15 | 连续回落次数 (约 150s 确认) |
| `thermal_cooldown_s` | 120 | 档位变化最小间隔 |
| `thermal_sample_interval_s` | 10 | 自采样间隔 (仅在增强会话激活期间) |

### 1.3 采样策略 (路线图 9.3: 不频繁启动外部传感器)

- 温度优先读 `user-data/system-monitor/gpu-temp` (监控覆盖层开着时零额外开销);
- 缺失时: AMD/核显走 sysfs hwmon 直读 (io.open, 微秒级); N 卡走异步
  `nvidia-smi --query-gpu=temperature.gpu` (10s 一次, 仅在文件激活+自动/性能模式+未让位时);
- 传感器缺失/读数失败: 保持现有播放策略, 计数清零防陈旧数据 (不猜, 路线图 9.1)。

## 2. 边界与既有语义

- 手动让位优先: 用户手动改着色器 (`state.paused`) 或显式选档时, 热降档与掉帧降档同样停手;
  显式选档会清零降档档位 (既有 `set_mode` 行为不变)。
- 直播/HDR 源不参与 (与掉帧降档同口径)。
- 不做 GPU 超频/功率/风扇控制 (路线图 7.3-10)。

## 3. 未做与原因 (ADR-0001 后续)

- adaptive-quality.lua (1714 行) 的分层 guard FSM 未接入热输入: 该文件管理 RIFE 时钟
  guard/shader guard/smooth 变体的属性所有权, 自动改动回归风险高、且其手动让位语义已完整。
  若要做, 先在带桩环境下对 guard 降档函数做 A/B 实测 (路线图 9.4 验收项), 单独立项。
- 统计页预算面板 (当前预算/触发原因/上次切换) 未加: content-adaptive 的
  `user-data/content-adaptive/degrade-level` 已可读, UI 展示属增量。
