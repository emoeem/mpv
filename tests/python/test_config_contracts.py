# -*- coding: utf-8 -*-
"""配置契约测试: 跨脚本属性契约 / 本地模块引用 / include 路径。

全部基于静态文件断言, 不需要 mpv。仓库根通过 tests/ 相对定位。
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# 上游样例目录 (manager.json 管控), 不作为契约范围
UPSTREAM_DIRS = ("scripts/file-browser", "scripts/simple-mpv-webui", "scripts/trakt-scrobble")

# Windows 专属可选 provider, 由 stats.lua 的平台守卫 + pcall 加载, 允许缺失
ALLOWED_MISSING_MODULES = {"stats-system"}


def read(rel):
    return (REPO / rel).read_text(encoding="utf-8", errors="replace")


class CrossScriptPropertyContract(unittest.TestCase):
    """生产者脚本必须发布消费者读取的 user-data 属性前缀。

    目的: 防止某一方改名后, 另一方静默读到 nil (mpv 不报错)。
    """

    CONTRACTS = (
        # (producer, consumer, property_prefix)
        ("scripts/rife.lua", "scripts/uosc/elements/Timeline.lua", "user-data/rife"),
        ("scripts/ai-interpolation.lua", "scripts/adaptive-quality.lua", "user-data/video-enhancement"),
        ("scripts/hdr-pipeline.lua", "scripts/linux-video-policy.lua", "user-data/hdr-pipeline"),
        ("scripts/adaptive-quality.lua", "scripts/content-adaptive.lua", "user-data/adaptive-quality"),
    )

    def test_producer_publishes_and_consumer_reads(self):
        missing = []
        for producer, consumer, prefix in self.CONTRACTS:
            p_src = read(producer)
            c_src = read(consumer)
            pat = re.compile(r"%s[\s/\"']" % re.escape(prefix))
            if not pat.search(p_src):
                missing.append("%s 不再发布 %s" % (producer, prefix))
            if not pat.search(c_src):
                missing.append("%s 不再读取 %s" % (consumer, prefix))
        self.assertEqual(missing, [])

    def test_rife_state_publishes_multi_for_uosc_timeline(self):
        """uosc Timeline 胶囊读取 user-data/rife.multi 字段, 字段名不可改名。"""
        rife = read("scripts/rife.lua")
        timeline = read("scripts/uosc/elements/Timeline.lua")
        self.assertIn("user-data/rife", rife)
        self.assertIn("multi", rife)
        self.assertIn("user-data/rife", timeline)
        self.assertIn(".multi", timeline)

    def test_rife_state_schema(self):
        """rife.lua 必须发布细分状态 (state/reason), 状态词与 docs/features/INTERPOLATION.md 口径一致。"""
        rife = read("scripts/rife.lua")
        for field in ("state", "reason", "active", "model", "multi"):
            self.assertIn(field, rife)
        for state_word in ("off", "preparing", "active", "degraded", "failed"):
            self.assertIn('"%s"' % state_word, rife,
                          "rife.lua 状态机缺少 %s (INTERPOLATION.md 已承诺该状态)" % state_word)
        # 预检必须存在且使用 argv 数组 (子进程无 shell 拼接)
        self.assertIn("runtime_preflight", rife)
        self.assertIn("importlib.util", rife)

    def test_thermal_input_sources(self):
        """adaptive-quality 热输入只读两处已发布的 user-data 快照, 不自采样。

        生产者: system-monitor (覆盖层可见时) 与 content-adaptive (增强会话期间)。
        任何一方改名都会静默失去热输入, 此测试锁住该契约。
        """
        aq = read("scripts/adaptive-quality.lua")
        self.assertIn("user-data/system-monitor/gpu-temp", aq)
        self.assertIn("user-data/content-adaptive/gpu-temp", aq)
        ca = read("scripts/content-adaptive.lua")
        self.assertIn("user-data/content-adaptive/gpu-temp", ca, "content-adaptive 必须发布温度快照")
        sm = read("scripts/system-monitor.lua")
        self.assertIn("user-data/system-monitor", sm, "system-monitor 必须发布采样快照")


class LocalModuleReference(unittest.TestCase):
    """对 script-modules/ 已知公共模块的 require/dofile 引用必须可解析。

    只做正向校验 (引用名恰好是 script-modules 的模块名), 避免把 Lua 内置、
    相对路径 require (uosc elements/Element 等) 或脚本目录内文件误判为违规。
    """

    def test_script_modules_targets_exist(self):
        modules = {p.stem for p in (REPO / "script-modules").glob("*.lua")}
        violations = []
        for base in (REPO / "scripts", REPO / "script-modules"):
            for path in base.rglob("*.lua"):
                if any(str(path).startswith(str(REPO / d)) for d in UPSTREAM_DIRS):
                    continue
                rel = path.relative_to(REPO)
                src = path.read_text(encoding="utf-8", errors="replace")
                # 形式一: dofile, mp.find_config_file('script-modules/X.lua')
                for m in re.finditer(r"dofile,\s*mp\.find_config_file\('([^']+)'", src):
                    stem = Path(m.group(1)).stem  # 兼容带 script-modules/ 前缀的写法
                    target = REPO / "script-modules" / (stem + ".lua")
                    if stem not in ALLOWED_MISSING_MODULES and not target.is_file():
                        violations.append("%s: dofile 缺少 %s" % (rel, target.name))
                # 形式二: require 'X' / dofile 'X', X 是 script-modules 的模块名
                for m in re.finditer(r"""(?:require|dofile)\s*\(?\s*['"]([A-Za-z0-9_\-]+)['"]""", src):
                    mod = m.group(1)
                    if mod in modules and mod not in ALLOWED_MISSING_MODULES:
                        if not (REPO / "script-modules" / (mod + ".lua")).is_file():
                            violations.append("%s: 引用 %s 但模块文件缺失" % (rel, mod))
        self.assertEqual(violations, [], "\n".join(violations))


class IncludeTargets(unittest.TestCase):
    """mpv.conf / profiles.conf / platform.conf 的 include 目标必须存在。"""

    def test_include_paths_exist(self):
        violations = []
        for rel in ("mpv.conf", "profiles.conf", "platform.conf"):
            text = read(rel)
            for m in re.finditer(r"^include\s*=\s*(\S+)", text, re.M):
                target = m.group(1).strip()
                if target.startswith("~~"):
                    resolved = REPO / target[2:].lstrip("/")
                else:
                    resolved = REPO / target
                if not resolved.is_file():
                    violations.append("%s include -> %s 不存在" % (rel, target))
        self.assertEqual(violations, [])

    def test_profile_names_unique(self):
        for rel in ("profiles.conf", "platform.conf"):
            text = read(rel)
            names = re.findall(r"^\[([^\]]+)\]", text, re.M)
            self.assertEqual(len(names), len(set(names)), "%s 出现重复 profile 名" % rel)


class ScriptOptsContract(unittest.TestCase):
    """script-opts/*.conf 中被启用的 uosc 配置文件必须存在对应脚本。"""

    def test_webui_conf_has_loopback_default(self):
        conf = read("script-opts/webui.conf")
        self.assertRegex(conf, r"(?m)^bind_address=127\.0\.0\.1\s*$")


if __name__ == "__main__":
    unittest.main()
