# -*- coding: utf-8 -*-
"""WebDAV 只读客户端测试 (路线图 Phase 7 验收口径)。

Mock 服务器 (标准库 http.server) 覆盖: 认证 401/成功 / 中文与空格路径 /
跨主机重定向拒绝 / TLS 校验默认开启语义 / 404 head / 目录与文件区分 / XML 解析容错。
"""

import base64
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CLIENT = REPO / "network-browser" / "webdav_client.py"

import sys as _sys  # noqa: E402
_sys.path.insert(0, str(REPO / "network-browser"))
from webdav_client import WebDAVClient, WebDAVError, parse_propfind  # noqa: E402

BASIC_USER_PASS = base64.b64encode(b"user:pass").decode("ascii")

PROPFIND_XML = """<?xml version="1.0" encoding="utf-8"?>
<D:multistatus xmlns:D="DAV:">
 <D:response>
  <D:href>/webdav/%E4%B8%AD%E6%96%87%20dir/</D:href>
  <D:propstat><D:prop>
   <D:displayname>中文 dir</D:displayname>
   <D:resourcetype><D:collection/></D:resourcetype>
  </D:prop></D:propstat>
 </D:response>
 <D:response>
  <D:href>/webdav/%E4%B8%AD%E6%96%87%20dir/movie%20file.mkv</D:href>
  <D:propstat><D:prop>
   <D:displayname>movie file.mkv</D:displayname>
   <D:resourcetype/>
   <D:getcontentlength>1048576</D:getcontentlength>
   <D:getlastmodified>Mon, 17 Nov 2026 12:00:00 GMT</D:getlastmodified>
  </D:prop></D:propstat>
 </D:response>
 <D:response>
  <D:href>/webdav/%E4%B8%AD%E6%96%87%20dir/sub/</D:href>
  <D:propstat><D:prop>
   <D:displayname>sub</D:displayname>
   <D:resourcetype><D:collection/></D:resourcetype>
  </D:prop></D:propstat>
 </D:response>
</D:multistatus>
"""


def make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _deny(self, code, reason=""):
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _check_auth(self):
            got = self.headers.get("Authorization", "")
            if got != "Basic " + BASIC_USER_PASS:
                state.last_auth = got
                self._deny(401)
                return False
            return True

        def do_PROPFIND(self):
            state.requests += 1
            state.last_path = self.path
            state.last_method = "PROPFIND"
            state.last_depth = self.headers.get("Depth", "")
            if not self._check_auth():
                return
            if self.path == "/webdav/redirect":
                self.send_response(302)
                self.send_header("Location", "http://evil.example.com/webdav/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if self.path == "/webdav/broken":
                self.send_response(207)
                body = b"<not-xml"
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(207)
            body = PROPFIND_XML.encode("utf-8")
            self.send_header("Content-Type", "application/xml")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_HEAD(self):
            state.requests += 1
            if not self._check_auth():
                return
            if self.path == "/webdav/%E4%B8%AD%E6%96%87%20dir/movie%20file.mkv":
                self.send_response(200)
            else:
                self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    return Handler


class MockDAVServer:
    def __init__(self):
        self.state = type("S", (), {"requests": 0, "last_path": "", "last_depth": "",
                                    "last_auth": ""})()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.state))
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def base_url(self):
        return "http://127.0.0.1:%d" % self.port

    def stop(self):
        self.server.shutdown()


class WebDAVClientTests(unittest.TestCase):
    def setUp(self):
        self.server = MockDAVServer()
        self.addCleanup(self.server.stop)
        self.client = WebDAVClient(self.server.base_url + "/webdav",
                                   user="user", password="pass")
        self.dir_path = "/中文 dir"

    def test_list_auth_and_entries(self):
        entries = self.client.list("/中文 dir")
        self.assertEqual(self.server.state.last_depth, "1")
        self.assertEqual(self.server.state.last_method, "PROPFIND")
        self.assertIn("/webdav/%E4%B8%AD%E6%96%87%20dir", self.server.state.last_path)
        self.assertEqual(len(entries), 2)  # 自身条目被剔除
        dirs = [e for e in entries if e["is_dir"]]
        files = [e for e in entries if not e["is_dir"]]
        self.assertEqual(len(dirs), 1)
        self.assertEqual(dirs[0]["name"], "sub")
        self.assertEqual(files[0]["name"], "movie file.mkv")
        self.assertEqual(files[0]["size"], 1048576)
        self.assertIn("2026-11-17", files[0]["mtime"])

    def test_wrong_credentials_get_401(self):
        bad = WebDAVClient(self.server.base_url + "/webdav", user="x", password="y")
        with self.assertRaises(WebDAVError) as ctx:
            bad.list("/中文 dir")
        self.assertEqual(ctx.exception.status, 401)

    def test_unauthenticated_request_rejected(self):
        anon = WebDAVClient(self.server.base_url + "/webdav")
        with self.assertRaises(WebDAVError):
            anon.list("/中文 dir")

    def test_url_encoding(self):
        self.client.list("/中文 dir")
        self.assertIn("/%E4%B8%AD%E6%96%87%20dir", self.server.state.last_path)

    def test_cross_host_redirect_rejected(self):
        with self.assertRaises(WebDAVError) as ctx:
            self.client.list("/redirect")
        self.assertIn("跨主机重定向", str(ctx.exception))

    def test_broken_xml_raises_clean(self):
        with self.assertRaises(WebDAVError) as ctx:
            self.client.list("/broken")
        self.assertIn("XML", str(ctx.exception))

    def test_exists_true_and_false(self):
        self.assertTrue(self.client.exists("/中文 dir/movie file.mkv"))
        self.assertFalse(self.client.exists("/中文 dir/missing.mkv"))

    def test_verify_tls_default_on(self):
        """默认不调 ssl._create_unverified_context; 仅显式 opt-out 才调。"""
        import ssl
        import webdav_client as davmod
        calls = {"n": 0}
        orig = ssl._create_unverified_context
        def spy(*a, **k):
            calls["n"] += 1
            return orig(*a, **k)
        ssl._create_unverified_context = spy
        try:
            WebDAVClient("https://example.com/dav", user="u", password="p")
            self.assertEqual(calls["n"], 0, "默认必须保持 TLS 校验")
            WebDAVClient("https://example.com/dav", user="u", password="p",
                         verify_tls=False)
            self.assertEqual(calls["n"], 1, "只有显式 opt-out 才跳过校验")
        finally:
            ssl._create_unverified_context = orig


class WebDavCliTests(unittest.TestCase):
    def setUp(self):
        self.server = MockDAVServer()
        self.addCleanup(self.server.stop)
        self.tmp = tempfile.mkdtemp(prefix="webdav-cli-")
        self.cred = Path(self.tmp) / "credentials.txt"
        self.cred.write_text("user:pass\n", encoding="utf-8")

    def run_cli(self, *extra):
        env = dict(__import__("os").environ)
        return subprocess.run(
            [sys.executable, str(CLIENT), "list",
             "--url", self.server.base_url + "/webdav",
             "--path", "/中文 dir",
             "--credentials-file", str(self.cred)] + list(extra),
            capture_output=True, text=True, timeout=30, env=env,
        )

    def test_cli_list_json(self):
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["count"], 2)
        self.assertTrue(payload["auth"].startswith("Basic "))
        self.assertNotIn("user:pass", proc.stdout, "密码本体不得出现在 stdout")

    def test_cli_bad_credentials_exit_1(self):
        bad_cred = Path(self.tmp) / "bad.txt"
        bad_cred.write_text("nope:wrong\n", encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(CLIENT), "list",
             "--url", self.server.base_url + "/webdav", "--path", "/x",
             "--credentials-file", str(bad_cred)],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("ERROR", proc.stdout)


if __name__ == "__main__":
    unittest.main()
