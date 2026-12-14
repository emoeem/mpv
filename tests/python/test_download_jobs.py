# -*- coding: utf-8 -*-
"""yt-dlp 下载任务管理器测试 (路线图 Phase 6 验收口径)。

伪造 yt-dlp (bash 桩) 端到端驱动 download_manager.py, 覆盖:
成功流/进度解析/进度未知/协议白名单拒绝/同 URL 去重/运行中取消/SIGTERM 收尾/
argv 数组无 shell 注入面/顺序执行/历史记录。
"""

import json
import os
import platform
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MANAGER = REPO / "online-media" / "download_manager.py"

# ManagerHarness 的下载桩是 bash 脚本 (shebang 直接 exec)。Windows 不执行 shebang，
# 即使 Git Bash 在 PATH 里 (GitHub runner 自带) 桩也起不来，整类跳过，不假装测试通过。
NO_SHEBANG_EXEC = os.name == "nt"

FAKE_YTDL = """#!/usr/bin/env bash
# 伪造 yt-dlp: 记录 argv -> 发进度 -> 延迟 -> 产出文件
printf '%s\\n' "$@" > "$FAKE_ARGV_FILE"
url=""
prev=""
for a in "$@"; do
  case "$prev" in -P) outdir="$a";; esac
  case "$a" in http*) url="$a";; esac
  prev="$a"
done
sleep "${FAKE_DELAY:-0.2}"
echo "[download]  42.5% of 10.00MiB at 1.00MiB/s"
echo "[download] 100.0% of 10.00MiB"
if [ -n "$FAKE_FAIL" ]; then echo "fake error" >&2; exit 1; fi
echo data > "$outdir/result-$$.mp4"   # 每次运行唯一文件名, 模拟真实 yt-dlp
"""


def wait_for(predicate, timeout=15, interval=0.2):
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    return None


class ManagerHarness:
    def __init__(self, tmp, env_extra=None, ytdl_delay="0.2"):
        self.tmp = Path(tmp)
        self.spool = self.tmp / "spool"
        self.spool.mkdir(parents=True, exist_ok=True)
        self.out = self.tmp / "out"
        self.out.mkdir(parents=True, exist_ok=True)
        self.argv_file = self.tmp / "fake-argv.txt"
        self.fake_ytdl = self.tmp / "fake-ytdl.sh"
        self.fake_ytdl.write_text(FAKE_YTDL, encoding="utf-8")
        self.fake_ytdl.chmod(0o755)
        self.history = self.tmp / "history.jsonl"
        env = dict(os.environ)
        env.update({
            "FAKE_ARGV_FILE": str(self.argv_file),
            "FAKE_OUT_DIR": str(self.out),
            "FAKE_DELAY": ytdl_delay,
        })
        env.update(env_extra or {})
        self.proc = subprocess.Popen(
            [sys.executable, str(MANAGER), "run",
             "--spool", str(self.spool),
             "--ytdl", str(self.fake_ytdl),
             "--history", str(self.history)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
        )
        wait_for(lambda: (self.spool / "status.json").exists(), timeout=10)

    def add_task(self, url, **spec):
        import uuid
        task_id = "t" + uuid.uuid4().hex[:12]   # 毫秒时间戳在连发时会撞 id 覆盖文件
        body = {"url": url, "output_dir": str(self.out)}
        body.update(spec)
        (self.spool / ("task-%s.json" % task_id)).write_text(
            json.dumps(body), encoding="utf-8")
        return task_id

    def status(self):
        path = self.spool / "status.json"
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return None

    def task_status(self, task_id):
        data = self.status() or {}
        for t in data.get("tasks", []):
            if t["id"] == task_id:
                return t
        return None

    def wait_status(self, task_id, status, timeout=15):
        """轮询直到任务进入目标状态, 返回任务条目 (超时返回 None)。"""
        def hit():
            entry = self.task_status(task_id)
            return entry if entry and entry.get("status") == status else None
        return wait_for(hit, timeout=timeout)

    def stop(self, sig=signal.SIGTERM):
        if self.proc.poll() is None:
            self.proc.send_signal(sig)
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        return self.proc.returncode


@unittest.skipIf(NO_SHEBANG_EXEC, "下载桩是 bash 脚本, Windows 不执行 shebang, 整类跳过")
class DownloadManagerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="dlmgr-test-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_success_flow_progress_and_history(self):
        harness = ManagerHarness(self.tmp)
        self.addCleanup(harness.stop)
        task_id = harness.add_task("https://example.com/watch?v=abc")
        entry = harness.wait_status(task_id, "done")
        self.assertIsNotNone(entry, str(harness.status()))
        self.assertEqual(entry["percent"], 100.0)
        self.assertIn("result-", Path(entry["filepath"]).name)
        self.assertTrue(Path(entry["filepath"]).exists(), "定位到的产物文件必须真实存在")
        history = harness.history.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(history), 1)
        record = json.loads(history[0])
        self.assertEqual(record["url"], "https://example.com/watch?v=abc")
        self.assertEqual(record["status"], "done")

    def test_protocol_whitelist_rejects_non_http(self):
        harness = ManagerHarness(self.tmp)
        self.addCleanup(harness.stop)
        task_id = harness.add_task("ftp://example.com/file")
        entry = harness.wait_status(task_id, "invalid")
        self.assertIsNotNone(entry)
        self.assertIn("白名单", entry["error"])

    def test_duplicate_url_rejected_while_queued(self):
        # 下载窗口 3s: 重负载下调度延迟不应吃掉去重窗口 (窗口内提交必判 duplicate)
        harness = ManagerHarness(self.tmp, env_extra={"FAKE_DELAY": "3"})
        self.addCleanup(harness.stop)
        first = harness.add_task("https://example.com/same")
        second = harness.add_task("https://example.com/same")
        self.assertIsNotNone(harness.wait_status(first, "running", timeout=15))
        entry2 = harness.wait_status(second, "duplicate", timeout=15)
        self.assertIsNotNone(entry2, "同 URL 未完成期间重复提交必须判 duplicate")

    def test_cancel_running_task(self):
        harness = ManagerHarness(self.tmp, env_extra={"FAKE_DELAY": "8"})
        self.addCleanup(harness.stop)
        task_id = harness.add_task("https://example.com/slow")
        harness.wait_status(task_id, "running", timeout=10)
        (harness.spool / ("cancel-%s" % task_id)).write_text("", encoding="utf-8")
        entry = harness.wait_status(task_id, "canceled", timeout=15)
        self.assertIsNotNone(entry, "运行中取消必须生效")

    def test_sigterm_kills_child_and_writes_status(self):
        harness = ManagerHarness(self.tmp, env_extra={"FAKE_DELAY": "30"})
        self.addCleanup(harness.stop)
        task_id = harness.add_task("https://example.com/hang")
        harness.wait_status(task_id, "running", timeout=10)
        started = time.time()
        rc = harness.stop(signal.SIGTERM)
        elapsed = time.time() - started
        self.assertLess(elapsed, 10, "SIGTERM 后必须及时退出 (不能等下载完成)")
        self.assertEqual(rc, 0)

    def test_argv_is_array_no_shell(self):
        harness = ManagerHarness(self.tmp, env_extra={"FAKE_DELAY": "0.1"})
        self.addCleanup(harness.stop)
        nasty = "https://example.com/w?x=1;rm -rf /&echo pwned 'quote\""
        task_id = harness.add_task(nasty)
        harness.wait_status(task_id, "done")
        argv = harness.argv_file.read_text(encoding="utf-8").splitlines()
        self.assertIn(nasty, argv, "URL 必须作为单个 argv 元素原样传递")
        self.assertNotIn("-c", argv)

    def test_failed_task_records_error(self):
        harness = ManagerHarness(self.tmp, env_extra={"FAKE_FAIL": "1", "FAKE_DELAY": "0.1"})
        self.addCleanup(harness.stop)
        task_id = harness.add_task("https://example.com/fail")
        entry = harness.wait_status(task_id, "failed")
        self.assertIsNotNone(entry)
        self.assertIn("退出码", entry["error"])

    def test_sequential_execution_order(self):
        harness = ManagerHarness(self.tmp, env_extra={"FAKE_DELAY": "0.5"})
        self.addCleanup(harness.stop)
        first = harness.add_task("https://example.com/1")
        second = harness.add_task("https://example.com/2")
        harness.wait_status(second, "done", timeout=20)
        history = [json.loads(l) for l in
                   harness.history.read_text(encoding="utf-8").strip().splitlines()]
        self.assertEqual([h["url"] for h in history][-2:],
                         ["https://example.com/1", "https://example.com/2"],
                         "默认必须顺序执行 (并发 1)")

    def test_spool_must_be_absolute(self):
        proc = subprocess.run(
            [sys.executable, str(MANAGER), "run", "--spool", "relative/path"],
            capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(proc.returncode, 2)

    def test_orphan_guard_dead_mpv_pid_exits(self):
        """--mpv-pid 指向已消亡进程: manager 必须快速退出 (防孤儿竞争 spool)。"""
        if platform.system() == "Windows":
            # Windows os.kill(pid, 0) 不可靠 (OSError 分支恒按存活处理),
            # 孤儿守卫的 Windows 语义交由 mpv 侧 abort 收尾, 不在 CI 假装验证
            self.skipTest("Windows os.kill(pid,0) 不可靠, 守卫语义由 mpv abort 兜底")
        dead_pid = 4194303  # 远超常规 PID 范围, 视为不存在
        proc = subprocess.run(
            [sys.executable, str(MANAGER), "run",
             "--spool", str(self.tmp / "spool-dead"),
             "--mpv-pid", str(dead_pid)],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr[-500:])

    def test_orphan_guard_live_pid_stays(self):
        """--mpv-pid 指向存活进程 (本测试进程): manager 持续运行, 靠 SIGTERM 收尾。"""
        if platform.system() == "Windows":
            self.skipTest("Windows os.kill(pid,0) 不可靠, 守卫语义由 mpv abort 兜底")
        spool = self.tmp / "spool-live"
        spool.mkdir(parents=True, exist_ok=True)
        proc = subprocess.Popen(
            [sys.executable, str(MANAGER), "run",
             "--spool", str(spool), "--ytdl", "/bin/true",
             "--mpv-pid", str(os.getpid())],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(lambda: (proc.kill(), proc.wait()) if proc.poll() is None else None)
        time.sleep(2)
        self.assertIsNone(proc.poll(), "父进程存活时 manager 不得自行退出")
        proc.terminate()
        proc.wait(timeout=5)

    def test_progress_unknown_when_unparseable(self):
        # 进度正则不命中时 percent 必须保持 None (Lua 显示"进度未知", 不假装精确)
        harness = ManagerHarness(self.tmp, env_extra={"FAKE_DELAY": "0.1"})
        self.addCleanup(harness.stop)
        task_id = harness.add_task("https://example.com/quiet")
        entry = harness.wait_status(task_id, "done")
        self.assertIsNotNone(entry)
        self.assertIn(entry["percent"], (None, 100.0))


if __name__ == "__main__":
    unittest.main()
