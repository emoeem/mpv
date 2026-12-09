# CI 说明

工作流: `.github/workflows/ci.yml` (单文件, 三个 job, 避免为形式拆分)。

## Job 与判定

| Job | 环境 | 内容 | 失败语义 |
|---|---|---|---|
| static-and-tests | ubuntu-latest | luac5.1 全量语法 / node --check / compileall / 三件套审计 / unittest | 阻断 |
| linux-integration | ubuntu-latest + apt mpv | mpv-smoke.sh: 全配置脚本加载 + 测试片解码 (vo=null, 无 GPU) | 阻断 |
| windows-static | windows-latest | 同一套 unittest (deploy schema / 契约 / 安全), 无硬件 | 阻断 |

## 必须通过 vs 手动测试的边界

- CI 能证明: 语法可解析、配置契约未被破坏、无新 TLS 规避/硬编码凭据、deploy.py JSON schema 稳定、mpv 能加载全部脚本并解码测试片。
- CI 不能证明 (不许用无 GPU 的 runner 假装): NVDEC/Vulkan 硬解真实解码、RIFE 插帧吞吐量、HDR 色彩链路、Wayland 渲染正确性。这些走宿主机手动: `tests/integration/mpv-smoke.sh` + `distrobox-host-exec python3 deploy.py --check`。

## CI 环境的已知差异

- ubuntu-latest 的 apt mpv 版本低于仓库基线 0.41: 冒烟只判"脚本加载/Lua 错误/崩溃", 不判版本差异警告 (mpv.conf 新旧选项差异表现为 warning, 不影响加载)。
- 宿主机 (真实基线) 冒烟口径与 CI 相同, 但跑在 mpv 0.41 + 完整驱动上, 结果记录在阶段报告中。

## 凭据与日志

- 全部测试零第三方依赖、零网络访问、零真实凭据; 上游公开客户端凭据在 `tests/python/test_network_security.py` 顶部按文件白名单登记。
- 失败时仅上传 /tmp 冒烟日志 (路径与 mpv 输出, 无用户媒体/凭据)。

## 首次运行前置

工作流随仓库推送后自动生效 (需用户授权 push)。推送前可用本地等价命令验证 (见 `tests/README.md`)。
