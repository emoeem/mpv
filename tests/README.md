# tests/: 项目测试体系

不引入第三方测试框架: Python 用标准库 unittest, Lua 只做 luac5.1 语法门禁, 集成层是 shell 冒烟脚本。

## 本地运行 (容器内)

```bash
# 1. 静态语法 (全部自有 Lua / JS / Python)
find scripts script-modules tools online-media audit -name '*.lua' -print0 | \
    xargs -0 -n1 luac5.1 -p
for f in scripts/*.js; do node --check "$f"; done
python3 -m compileall -q online-media/*.py audit/*.py tools/*.py deploy.py

# 2. 一致性审计三件套
python3 audit/audit_bindings.py
python3 audit/audit_readme_keys.py
python3 audit/audit_theme_colors.py

# 3. 契约 / 安全 / schema 单测
python3 -m unittest discover -s tests/python -v
```

## mpv 冒烟 (必须宿主机)

容器内没有 mpv, 冒烟经 distrobox 在宿主执行:

```bash
distrobox-host-exec sh -c 'cd ~/.config/mpv && bash tests/integration/mpv-smoke.sh'
```

- 阶段 1: 全配置 idle 加载 8 秒, 检查脚本加载错误与意外退出。
- 阶段 2: 用 ffmpeg 生成 3 秒测试片, `--vo=null --ao=null --idle=no` 解码 60 帧, 检查 Lua 错误。
- 判定口径: 只有脚本加载失败 / Lua error / 意外退出算 FAIL; 上游脚本的 benign 警告不算。

## 目录

| 路径 | 内容 |
|---|---|
| `python/test_config_contracts.py` | 跨脚本 user-data 属性契约 / script-modules 引用 / include 目标 / profile 名唯一 |
| `python/test_network_security.py` | curl -k 扫描 (白名单: 上游未启用 ftp 样例) / 硬编码凭据 (上游公开客户端凭据按文件白名单) / URL 凭据 / shell=True / WebUI 回环绑定 |
| `python/test_deploy_schema.py` | deploy.py 解析函数单测 + `--json` schema 契约 + `--check` 只读性 |
| `integration/mpv-smoke.sh` | mpv 真实加载/播放冒烟 (宿主机执行) |

## 加测试的约定

- Python 测试零第三方依赖, 放 `tests/python/test_*.py`, 从仓库根 `python3 -m unittest discover -s tests/python` 运行。
- 断言要写清"为什么存在" (防改名 / 防回归), 契约类测试的两端 (生产者/消费者) 都要在 CONTRACTS 表里登记。
- 白名单必须写注释说明来源与放行理由, 不允许无理由放行。
- 涉及凭据的测试只检查"存在性/模式", 不输出值本身。
