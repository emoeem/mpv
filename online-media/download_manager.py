#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""yt-dlp 下载任务队列执行器 (路线图 Phase 6)。

由 scripts/online-download.lua 以 argv 数组启动, 通过 spool 目录通信:
    task-<id>.json   新任务 {url, output_dir, format?, cookies_file?, archive?,
                     no_playlist?, extra_args?: [..]}
    cancel-<id>      取消指定任务 (存在即生效)
    cancel-all       取消全部未完成任务
    status.json      状态快照 {updated, tasks: [{id,url,status,percent,filepath,error}]}

设计约束 (路线图 10.2):
- 仅 http/https URL (默认白名单, 不开扩展);
- 子进程 argv 数组, 不经 shell; URL/凭据不进日志 (stdout 协议不含 argv);
- 顺序执行 (默认并发 1, 上限 2), 不自动展开播放列表 (--no-playlist 默认);
- 进度解析兼容版本差异: 解析不出就是 unknown (percent=None), 不假装精确;
- 取消即时生效: 主循环 0.3s 轮询 spool + 子进程, 读 stdout 的线程只负责进度,
  永不阻塞取消路径; SIGTERM 立即终止子进程并落盘;
- 同 URL 已在队列/执行中时判 duplicate (完成后允许再次提交);
- 完成的任务保留在 status 快照里 (上限 32 条), Lua 侧才能看到终态。

stdout 协议: MANAGER READY / TASK START <id> / TASK DONE <id> / EXIT (供调试)。
"""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ALLOWED_SCHEMES = ("http://", "https://")
PROGRESS_RE = re.compile(r"\[download\]\s+([\d.]+)%")
STATUS_KEEP = 32
EXIT_OK = 0
EXIT_ARGS = 2


class Task:
    def __init__(self, task_id, spec):
        self.id = task_id
        self.url = str(spec.get("url", "")).strip()
        self.output_dir = Path(str(spec.get("output_dir", "") or "")).expanduser()
        self.format = str(spec.get("format", "") or "bv*+ba/b")
        self.cookies_file = str(spec.get("cookies_file", "") or "")
        self.archive = str(spec.get("archive", "") or "")
        self.no_playlist = spec.get("no_playlist", True) is not False
        self.extra_args = [str(a) for a in (spec.get("extra_args") or [])]
        self.status = "queued"      # queued|running|done|failed|canceled|duplicate|invalid
        self.percent = None         # None = 未知
        self.filepath = ""
        self.error = ""
        self.proc = None
        self.before = set()

    def validate(self):
        """返回 None 表示通过, 否则为拒绝原因。"""
        low = self.url.lower()
        if not self.url or len(self.url) > 2048:
            return "URL 为空或超长"
        if not any(low.startswith(s) for s in ALLOWED_SCHEMES):
            return "仅支持 http/https (协议不在白名单)"
        if not self.output_dir.is_absolute():
            return "输出目录必须为绝对路径"
        return None


class Manager:
    def __init__(self, spool, ytdl, max_concurrent, history_path, mpv_pid=None):
        self.spool = Path(spool)
        self.ytdl = ytdl
        self.max_concurrent = max(1, min(2, int(max_concurrent)))
        self.history_path = Path(history_path) if history_path else None
        self.mpv_pid = int(mpv_pid) if mpv_pid else None
        self.status_path = self.spool / "status.json"
        self.tasks = []
        self.cancel_all = False
        self.running = True

    def mpv_alive(self):
        """父 mpv 消亡检测: 防止 mpv 异常退出后 manager 孤儿残留,
        与后续启动的新 manager 竞争同一 spool (status.json 互相覆盖)。"""
        if not self.mpv_pid:
            return True
        try:
            os.kill(self.mpv_pid, 0)
            return True
        except ProcessLookupError:
            return False
        except OSError:
            # Windows 上 os.kill(pid, 0) 不可靠, 交由 mpv 侧 abort 收尾
            return True

    # ---------------- spool ----------------

    def scan_spool(self):
        if (self.spool / "cancel-all").exists():
            self.cancel_all = True
        queued_urls = {t.url for t in self.tasks if t.status in ("queued", "running")}
        # 按落盘时间排序: 先提交先处理 (uuid 文件名排序与提交序无关, 会让先提交的
        # 任务被判 duplicate, 路线图 10.4 要求行为明确)
        def mtime(path):
            try:
                return path.stat().st_mtime_ns
            except OSError:
                return 0
        for path in sorted(self.spool.glob("task-*.json"), key=mtime):
            task_id = path.stem[len("task-"):]
            try:
                spec = json.loads(path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                spec = {}
            path.unlink(missing_ok=True)
            task = Task(task_id, spec)
            # 同 URL 去重: 已排队/执行中, 或本批先到的未决任务, 都判 duplicate
            # (防止用户连点/剪贴板重试造成重复下载, 路线图 10.4)
            if task.validate() is None and task.url in queued_urls:
                task.status = "duplicate"
                self.tasks.append(task)
                continue
            self.tasks.append(task)
            queued_urls.add(task.url)   # 本批内后续同 URL 也走 duplicate
            if (self.spool / ("cancel-" + task_id)).exists():
                (self.spool / ("cancel-" + task_id)).unlink(missing_ok=True)
                task.status = "canceled"

    def _apply_cancel_flags(self):
        for t in self.tasks:
            flag = self.spool / ("cancel-" + t.id)
            if t.status in ("queued", "running") and flag.exists():
                flag.unlink(missing_ok=True)
                t.status = "canceled"
                if t.status == "canceled" and t.proc and t.proc.poll() is None:
                    self._terminate(t.proc)

    # ---------------- 执行 ----------------

    def run(self):
        self.spool.mkdir(parents=True, exist_ok=True)
        print("MANAGER READY", flush=True)
        while self.running:
            if not self.mpv_alive():
                break   # 父 mpv 已消失: 收尾退出, 避免孤儿与新实例竞争
            self.scan_spool()
            self._apply_cancel_flags()
            if self.cancel_all:
                for t in self.tasks:
                    if t.status == "queued":
                        t.status = "canceled"
                self.cancel_all = False
            active = sum(1 for t in self.tasks if t.status == "running")
            if active < self.max_concurrent:
                nxt = next((t for t in self.tasks if t.status == "queued"), None)
                if nxt:
                    self._launch_task(nxt)
            self._poll_running()
            self._prune_finished()
            self.write_status()
            time.sleep(0.3)
        # 收尾: 终止仍在跑的子进程并标记取消
        for t in self.tasks:
            if t.status == "running":
                t.status = "canceled"
                if t.proc and t.proc.poll() is None:
                    self._terminate(t.proc)
                self._record_history(t)
        self.write_status()

    def _launch_task(self, task):
        reason = task.validate()
        if reason:
            task.status = "invalid"
            task.error = reason
            return
        try:
            task.output_dir.mkdir(parents=True, exist_ok=True)
            task.before = {p.name for p in task.output_dir.iterdir()}
        except OSError as exc:
            task.status = "failed"
            task.error = "输出目录不可用: %s" % exc
            return
        argv = [
            self.ytdl,
            "--newline",
            "--progress",
            "-P", str(task.output_dir),
            "-o", "%(title)s [%(id)s].%(ext)s",
            "-f", task.format,
        ]
        if task.no_playlist:
            argv.append("--no-playlist")
        if task.cookies_file:
            argv += ["--cookies", task.cookies_file]
        if task.archive:
            argv += ["--download-archive", task.archive]
        argv += task.extra_args
        argv.append(task.url)
        try:
            task.proc = subprocess.Popen(
                argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, errors="replace",
            )
        except OSError as exc:
            task.status = "failed"
            task.error = "启动 %s 失败: %s" % (self.ytdl, exc)
            return
        task.status = "running"
        print("TASK START %s" % task.id, flush=True)
        thread = threading.Thread(target=self._reader, args=(task,), daemon=True)
        thread.start()

    def _reader(self, task):
        """只负责进度解析, 永不阻塞取消路径 (取消在主循环轮询)。"""
        try:
            for line in task.proc.stdout:
                m = PROGRESS_RE.search(line)
                if m:
                    task.percent = float(m.group(1))
        except (OSError, ValueError):
            pass

    def _poll_running(self):
        for t in self.tasks:
            if t.status != "running" or t.proc is None:
                continue
            rc = t.proc.poll()
            if rc is None:
                continue   # 仍在下载; 取消由 _apply_cancel_flags 处理
            t.proc.stdout.close()
            if rc == 0:
                t.status = "done"
                t.filepath = self._locate_output(t)
            else:
                t.status = "failed"
                t.error = "yt-dlp 退出码 %d" % rc
            self._record_history(t)
            print("TASK DONE %s" % t.id, flush=True)

    def _terminate(self, proc):
        try:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        except OSError:
            pass

    def _locate_output(self, task):
        """兜底定位产物: 任务期间新增的、修改时间最新的非 .part 文件。"""
        try:
            candidates = [
                p for p in task.output_dir.iterdir()
                if p.is_file() and p.name not in task.before
                and not p.name.endswith(".part")
            ]
        except OSError:
            return ""
        if not candidates:
            return ""
        return str(max(candidates, key=lambda p: p.stat().st_mtime))

    # ---------------- 状态与历史 ----------------

    def _prune_finished(self):
        finished = [t for t in self.tasks
                    if t.status in ("done", "failed", "canceled", "invalid", "duplicate")]
        if len(finished) > STATUS_KEEP:
            drop_ids = {t.id for t in finished[:-STATUS_KEEP]}
            self.tasks = [t for t in self.tasks if t.id not in drop_ids]

    def write_status(self):
        payload = {
            "updated": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "tasks": [
                {"id": t.id, "url": t.url, "status": t.status,
                 "percent": t.percent, "filepath": t.filepath, "error": t.error}
                for t in self.tasks[-STATUS_KEEP:]
            ],
        }
        try:
            self.status_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    def _record_history(self, task):
        if not self.history_path:
            return
        entry = {
            "ts": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "url": task.url, "status": task.status,
            "filepath": task.filepath, "error": task.error,
        }
        try:
            self.history_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.history_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def stop(self, *_):
        self.running = False


def main(argv=None):
    parser = argparse.ArgumentParser(description="yt-dlp 下载任务队列执行器")
    parser.add_argument("command", nargs="?", default="run", choices=["run"])
    parser.add_argument("--spool", required=True, help="任务信箱目录 (绝对路径)")
    parser.add_argument("--ytdl", default="yt-dlp", help="下载器可执行文件 (默认 yt-dlp)")
    parser.add_argument("--max-concurrent", type=int, default=1, help="并发上限 (1-2)")
    parser.add_argument("--history", default="", help="历史 JSONL 落点")
    parser.add_argument("--mpv-pid", default="", help="父 mpv 进程号 (消亡即退出, 防孤儿)")
    args = parser.parse_args(argv)

    spool = Path(args.spool).expanduser()
    if not spool.is_absolute():
        print("ERROR spool 必须为绝对路径", file=sys.stderr)
        return EXIT_ARGS
    spool.mkdir(parents=True, exist_ok=True)

    manager = Manager(spool, args.ytdl, args.max_concurrent, args.history,
                      mpv_pid=args.mpv_pid or None)
    signal.signal(signal.SIGTERM, manager.stop)
    signal.signal(signal.SIGINT, manager.stop)
    try:
        manager.run()
    finally:
        # 兜底: 无论以何种路径退出, 都不留活着的下载子进程
        for t in manager.tasks:
            if t.proc and t.proc.poll() is None:
                manager._terminate(t.proc)
        manager.write_status()
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
