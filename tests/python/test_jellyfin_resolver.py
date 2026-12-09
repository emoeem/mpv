# -*- coding: utf-8 -*-
"""Jellyfin resolver 测试 (路线图 Phase 8 验收口径)。

Mock 服务器覆盖: Token 头传递 / 401 干净报错 / 媒体库列表 / 条目列表与搜索 /
剧集展开 / stream URL + 头 / 进度回报 / 服务器离线 / Token 文件缺失 / URL 白名单。
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RESOLVER = REPO / "online-media" / "resolve_jellyfin.py"
sys.path.insert(0, str(REPO / "online-media"))

TOKEN = "test-jellyfin-token-abcdef0123456789"


def make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _json(self, payload):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _deny_401(self):
            self.send_response(401)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _check_token(self):
            got = self.headers.get("X-Emby-Token", "")
            state.last_token_header = got
            if got != TOKEN:
                self._deny_401()
                return False
            return True

        def do_GET(self):
            state.requests += 1
            state.last_path = self.path
            if not self._check_token():
                return
            if self.path.startswith("/Users/Me"):
                self._json({"Id": "user-1", "Name": "emo"})
            elif self.path.startswith("/Users/user-1/Views"):
                self._json({"Items": [
                    {"Id": "lib-movies", "Name": "电影", "CollectionType": "movies"},
                    {"Id": "lib-tv", "Name": "剧集", "CollectionType": "tvshows"},
                ]})
            elif self.path.startswith("/Users/user-1/Items/it-1"):
                self._json({"Id": "it-1", "Name": "电影甲", "Type": "Movie",
                            "Container": "mkv"})
            elif self.path.startswith("/Users/user-1/Items/it-audio"):
                self._json({"Id": "it-audio", "Name": "歌曲", "Type": "Audio"})
            elif self.path.startswith("/Users/user-1/Items/missing"):
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif self.path.startswith("/Shows/it-2/Episodes"):
                self._json({"Items": [
                    {"Id": "ep-1", "Name": "第一集", "Type": "Episode",
                     "ParentIndexNumber": 1, "IndexNumber": 1,
                     "MediaSources": [{"Container": "mkv"}]},
                    {"Id": "ep-2", "Name": "第二集", "Type": "Episode",
                     "ParentIndexNumber": 1, "IndexNumber": 2},
                ]})
            elif self.path.startswith("/Users/user-1/Items"):
                state.last_query = self.path
                if "SearchTerm" in self.path:
                    self._json({"Items": [
                        {"Id": "it-9", "Name": "搜索结果", "Type": "Movie",
                         "ProductionYear": 2024, "IsFolder": False},
                    ], "TotalRecordCount": 1})
                else:
                    self._json({"Items": [
                        {"Id": "it-1", "Name": "电影甲", "Type": "Movie",
                         "ProductionYear": 2023, "IsFolder": False,
                         "MediaSources": [{"Container": "mkv"}]},
                        {"Id": "it-2", "Name": "剧集乙", "Type": "Series",
                         "ProductionYear": 2022, "IsFolder": True},
                    ]})
            else:
                self._json({})

        def do_POST(self):
            state.requests += 1
            if self.path.startswith("/Users/AuthenticateByName"):
                state.last_login = self.headers.get("X-Emby-Token", "")
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                state.last_login_body = body
                if body.get("Username") == "emo" and body.get("Psw") == "pw-test":
                    self._json({"AccessToken": "new-token-123", "User": {"Id": "u9", "Name": "emo"}})
                else:
                    self._deny_401()
                return
            if not self._check_token():
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            state.last_progress = body
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()

    return Handler


class MockJellyfin:
    def __init__(self):
        self.state = type("S", (), {"requests": 0, "last_path": "", "last_query": "",
                                    "last_token_header": "", "last_progress": None})()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.state))
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def base_url(self):
        return "http://127.0.0.1:%d" % self.port

    def stop(self):
        self.server.shutdown()


class JellyfinResolverTests(unittest.TestCase):
    def setUp(self):
        self.server = MockJellyfin()
        self.addCleanup(self.server.stop)
        self.tmp = tempfile.mkdtemp(prefix="jf-test-")
        self.token_file = Path(self.tmp) / "token.txt"
        self.token_file.write_text(TOKEN + "\n", encoding="utf-8")

    def run_cli(self, command, *extra):
        env = dict(__import__("os").environ)
        return subprocess.run(
            [sys.executable, str(RESOLVER), command,
             "--url", self.server.base_url,
             "--token-file", str(self.token_file)] + list(extra),
            capture_output=True, text=True, timeout=30, env=env,
        )

    def test_token_sent_via_header_not_url(self):
        proc = self.run_cli("libraries")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.server.state.last_token_header, TOKEN)
        self.assertNotIn(TOKEN, self.server.state.last_path, "Token 不得进 URL")

    def test_libraries_parse(self):
        proc = self.run_cli("libraries")
        payload = json.loads(proc.stdout)
        self.assertEqual([l["id"] for l in payload["libraries"]],
                         ["lib-movies", "lib-tv"])

    def test_items_and_search(self):
        proc = self.run_cli("items", "--library", "lib-movies")
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload["items"]), 2)
        self.assertEqual(payload["items"][0]["container"], "mkv")
        proc = self.run_cli("items", "--library", "lib-movies", "--search", "关键词")
        self.assertIn("SearchTerm=", self.server.state.last_query)
        self.assertEqual(len(json.loads(proc.stdout)["items"]), 1)

    def test_series_episodes_labeled(self):
        proc = self.run_cli("episodes", "--series", "it-2")
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["items"][0]["name"], "S01E01 · 第一集")

    def test_stream_url_and_auth(self):
        proc = self.run_cli("stream", "--item", "it-1")
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["url"], self.server.base_url + "/Videos/it-1/stream?static=true")
        self.assertEqual(payload["auth_header"], "X-Emby-Token: " + TOKEN)
        self.assertNotIn(TOKEN, proc.stdout.split("auth_header")[0], "URL 部分不含 Token")
        proc = self.run_cli("stream", "--item", "it-audio")
        self.assertIn("/Audio/it-audio/stream", json.loads(proc.stdout)["url"])

    def test_progress_report(self):
        proc = self.run_cli("progress", "--item", "it-1", "--position", "12.5")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(self.server.state.last_progress["ItemId"], "it-1")
        self.assertEqual(self.server.state.last_progress["PositionTicks"], 125_000_000)

    def test_401_clean_error(self):
        bad_token = Path(self.tmp) / "bad.txt"
        bad_token.write_text("wrong-token\n", encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(RESOLVER), "libraries",
             "--url", self.server.base_url, "--token-file", str(bad_token)],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Token 无效", proc.stdout)
        self.assertNotIn("wrong-token", proc.stdout, "Token 值不得回显")

    def test_missing_token_file(self):
        proc = subprocess.run(
            [sys.executable, str(RESOLVER), "libraries",
             "--url", self.server.base_url,
             "--token-file", str(Path(self.tmp) / "nope.txt")],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Token 文件不存在", proc.stdout)

    def test_server_offline_clean_error(self):
        proc = subprocess.run(
            [sys.executable, str(RESOLVER), "libraries",
             "--url", "http://127.0.0.1:1", "--token-file", str(self.token_file)],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("ERROR", proc.stdout)

    def test_url_scheme_whitelist(self):
        proc = subprocess.run(
            [sys.executable, str(RESOLVER), "libraries",
             "--url", "ftp://example.com", "--token-file", str(self.token_file)],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("http/https", proc.stdout)

    def test_login_success_and_failure(self):
        env = dict(os.environ)
        # 无 token-file 也要能登录 (login 前不需要凭据) — 传一个占位文件避免参数缺失
        missing = Path(self.tmp) / "unused.txt"
        proc = subprocess.run(
            [sys.executable, str(RESOLVER), "login",
             "--url", self.server.base_url,
             "--token-file", str(missing),
             "--username", "emo", "--password", "pw-test"],
            capture_output=True, text=True, timeout=30, env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["token"], "new-token-123")
        self.assertEqual(payload["user_name"], "emo")
        self.assertEqual(self.server.state.last_login_body["Psw"], "pw-test")
        self.assertNotIn("pw-test", proc.stdout, "密码不得回显")
        # 错误密码 → 401 干净报错
        proc2 = subprocess.run(
            [sys.executable, str(RESOLVER), "login",
             "--url", self.server.base_url,
             "--token-file", str(missing),
             "--username", "emo", "--password", "wrong"],
            capture_output=True, text=True, timeout=30, env=env,
        )
        self.assertEqual(proc2.returncode, 1)
        self.assertIn("用户名或密码错误", proc2.stdout)


if __name__ == "__main__":
    unittest.main()
