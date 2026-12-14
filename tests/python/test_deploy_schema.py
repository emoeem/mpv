# -*- coding: utf-8 -*-
"""deploy.py 自身质量测试: 解析函数单测 + --json schema 契约 + --check 只读性。

单测部分跨平台可跑; schema 部分在无 mpv 环境下预期退出码 2 (mpv 为关键缺失)。
"""

import importlib.util
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path, PurePosixPath, PureWindowsPath

REPO = Path(__file__).resolve().parents[2]
DEPLOY = REPO / "deploy.py"

spec = importlib.util.spec_from_file_location("deploy", str(DEPLOY))
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)


class ParseHelpers(unittest.TestCase):
    def test_parse_hwdec_help(self):
        text = """
Valid values:
  no
  auto
  auto-safe
  auto-copy
  nvdec
  nvdec-copy
  vaapi
  vaapi-copy
  vulkan
"""
        base, copies = deploy.parse_hwdec_help(text)
        self.assertIn("nvdec", base)
        self.assertIn("vaapi", base)
        self.assertIn("vulkan", base)
        self.assertNotIn("auto", base)
        self.assertNotIn("auto-safe", base)
        self.assertNotIn("nvdec-copy", base)
        self.assertEqual(copies, ["nvdec-copy", "vaapi-copy"])

    def test_parse_option_help(self):
        text = """
Available video outputs:
  gpu            GPU rendering (--vo=gpu)
  gpu-next       GPU rendering (libplacebo backend)
  null           Null video output
"""
        names = deploy.parse_option_help(text)
        self.assertEqual(names, ["gpu", "gpu-next", "null"])

    def test_detect_session_env_matrix(self):
        cases = (
            ({"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0"}, "wayland"),
            ({"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"}, "x11"),
            ({"WAYLAND_DISPLAY": "wayland-1"}, "wayland"),
            ({"DISPLAY": ":1"}, "x11"),
            ({}, "unknown"),
        )
        for env, expected in cases:
            saved = {k: os.environ.get(k) for k in
                     ("XDG_SESSION_TYPE", "WAYLAND_DISPLAY", "DISPLAY",
                      "XDG_CURRENT_DESKTOP", "DESKTOP_SESSION")}
            try:
                for k in ("XDG_SESSION_TYPE", "WAYLAND_DISPLAY", "DISPLAY"):
                    os.environ.pop(k, None)
                os.environ.update(env)
                self.assertEqual(deploy.detect_session("Linux")["kind"], expected, str(env))
            finally:
                for k, v in saved.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

    def test_summarize_exit_code_mapping(self):
        items = [deploy.item("a", "a", "available", "x"),
                 deploy.item("mpv", "mpv", "unavailable", "x", critical=True)]
        summary = deploy.summarize(items)
        self.assertEqual(summary["exit_code"], deploy.EXIT_CRITICAL)
        self.assertIn("mpv", summary["critical_missing"])
        items_ok = [deploy.item("a", "a", "degraded", "x")]
        self.assertEqual(deploy.summarize(items_ok)["exit_code"], deploy.EXIT_OK)


class VenvPathContract(unittest.TestCase):
    """venv 解释器路径必须按平台分叉 (路线图 6.2-4)。"""

    def test_venv_python_windows(self):
        # venv_python 按运行平台分支, 用 monkeypatch 验证 Windows 布局。
        # WindowsPath 不能在 POSIX 实例化, 用 PureWindowsPath 断言拼接结果。
        saved_system = deploy.platform.system
        saved_os_name = deploy.os.name
        try:
            deploy.platform.system = lambda: "Windows"
            deploy.os.name = "nt"
            got = str(deploy.venv_python(PureWindowsPath("D:/mpv/runtime")))
        finally:
            deploy.platform.system = saved_system
            deploy.os.name = saved_os_name
        self.assertEqual(
            got.replace("\\", "/"), PureWindowsPath("D:/mpv/runtime/Scripts/python.exe").as_posix()
        )

    def test_venv_python_posix(self):
        # 对称地用 PurePosixPath：Windows runner 上 Path() 是 WindowsPath
        saved_system = deploy.platform.system
        saved_os_name = deploy.os.name
        try:
            deploy.platform.system = lambda: "Linux"
            deploy.os.name = "posix"
            got = deploy.venv_python(PurePosixPath("/home/u/mpv/runtime"))
        finally:
            deploy.platform.system = saved_system
            deploy.os.name = saved_os_name
        self.assertEqual(str(got), "/home/u/mpv/runtime/bin/python3")


class JsonSchemaContract(unittest.TestCase):
    """--check --json 输出必须是稳定、可机器解析的 schema (路线图 6.2-3)。"""

    def test_check_json_schema(self):
        proc = subprocess.run(
            [sys.executable, str(DEPLOY), "--check", "--json", "--skip-fonts"],
            capture_output=True, text=True, timeout=120,
        )
        self.assertIn(proc.returncode, (0, 2), proc.stdout[-2000:])
        payload = json.loads(proc.stdout)  # stdout 必须只有 JSON

        self.assertEqual(payload["schemaVersion"], 1)
        self.assertIn("generatedAt", payload)
        self.assertTrue(payload["mode"]["check"])
        self.assertFalse(payload["mode"]["prepare"])
        self.assertIsNone(payload["prepare"], "--check 模式不得执行准备动作")

        self.assertIsInstance(payload["items"], list)
        self.assertGreater(len(payload["items"]), 8)
        for entry in payload["items"]:
            self.assertIn(entry["status"], deploy.STATUSES)
            for field in ("id", "label", "status", "detail", "evidence"):
                self.assertIn(field, entry)

        self.assertIn(payload["summary"]["exit_code"], (0, 2))
        mpv_entries = [e for e in payload["items"] if e["id"] == "mpv"]
        self.assertEqual(len(mpv_entries), 1)
        # 关键依赖判定一致性: exit==2 当且仅当 critical_missing 非空
        self.assertEqual(
            (payload["summary"]["exit_code"] == 2),
            bool(payload["summary"]["critical_missing"]),
        )

    def test_check_is_read_only(self):
        """--check 不得改写仓库任何既有文件 (对比 check 前后 mtime/大小)。"""
        watched = [REPO / "mpv.conf", REPO / "input.conf", REPO / "fonts" / "MFGA"]
        before = [(p, p.stat().st_mtime_ns, p.stat().st_size) for p in watched if p.exists()]
        subprocess.run(
            [sys.executable, str(DEPLOY), "--check", "--skip-fonts"],
            capture_output=True, text=True, timeout=120,
        )
        after = [(p, p.stat().st_mtime_ns, p.stat().st_size) for p in watched if p.exists()]
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
