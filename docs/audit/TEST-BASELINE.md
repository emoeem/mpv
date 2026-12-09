# TEST-BASELINE.md: 测试基线 (Phase 0 实跑记录)

> 生成: 2026-11-18。所有命令在仓库根执行。

## 一、静态一致性检查 (现有 audit/ 三件套)

| 命令 | 结果 | 关键输出 |
|---|---|---|
| `python3 audit/audit_bindings.py` | PASS (exit 0) | 244 绑定, 0 重复键, 0 死脚本目标; 裸键遮蔽 128 处 (有意设计, 人工确认列表) |
| `python3 audit/audit_readme_keys.py` | PASS (exit 0) | 0 死键; 57 个带 #menu 键未入 README 表 (参考项) |
| `python3 audit/audit_theme_colors.py` | PASS (exit 0) | 0 旧主题残留; 55 处未知色值供人工判断 (多数为脚本自有 UI 色) |

## 二、部署自检 (宿主实跑)

```bash
distrobox-host-exec sh -c 'cd ~/.config/mpv && python3 deploy.py --check --skip-fonts'
# 汇总: available 15 · degraded 1 · unavailable 0 · unverified 1, 退出码 0
# degraded: RIFE (vsmlrt 缺失) ; unverified: 硬解运行时
```

## 三、语法检查能力 (容器内)

| 工具 | 状态 | 用途 |
|---|---|---|
| luac5.1 | /usr/bin/luac5.1 | Lua 5.1/LuaJIT 语法校验 (mpv Lua 是 LuaJIT/5.1 API) |
| node | 22.x (容器) | .js 脚本 `node --check` |
| python3 | 3.14.4 (容器) | `compileall` / 单测 |

## 四、mpv 冒烟 (宿主)

- mpv 冒烟必须在宿主机执行 (容器无 mpv): `distrobox-host-exec mpv --config-dir=<隔离目录> --idle ...`
- Phase 0 未执行带窗口冒烟 (只读约束下允许, Phase 1 起的集成测试使用隔离 CONFIG_DIR)

## 五、当前可复跑命令汇总

```bash
python3 audit/audit_bindings.py && python3 audit/audit_readme_keys.py && python3 audit/audit_theme_colors.py
find scripts script-modules tools online-media audit -name '*.lua' -print0 | xargs -0 -n1 luac5.1 -p
for f in scripts/*.js; do node --check "$f"; done
python3 -m compileall -q online-media/*.py audit/*.py tools/*.py deploy.py tests
python3 -m unittest discover -s tests/python -v                    # 2026-11-18 起: 58 项
distrobox-host-exec sh -c 'cd ~/.config/mpv && python3 deploy.py --check --skip-fonts'
distrobox-host-exec sh -c 'cd ~/.config/mpv && bash tests/integration/mpv-smoke.sh'  # 冒烟须宿主机
```

## 六、缺口（2026-11-18 更新）

- ~~无项目级 CI, 无 tests/ 目录~~ → 已建立: `.github/workflows/ci.yml` + `tests/`（58 项全绿,
  故障注入验证过门禁; GH Actions 首跑需随推送生效）
- 无 Lua 单测框架; 路线图允许对小型纯逻辑用标准 Lua 测试脚本, 不新增第三方依赖
  （Lua 侧目前以 luac5.1 语法门禁 + 契约类 Python 静态断言覆盖）
- GPU 实测类 (硬解运行时 / 插帧吞吐 / HDR) 保持手动口径, 不进 CI
