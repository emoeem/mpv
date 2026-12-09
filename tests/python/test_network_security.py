# -*- coding: utf-8 -*-
"""网络安全静态测试: TLS 规避 / 硬编码凭据 / shell 注入面 / WebUI 绑定。

口径: 上游公开客户端凭据 (demo/public client) 按文件级白名单放行并记录;
除此之外任何新出现的硬编码密钥式赋值都必须失败。
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

SCAN_DIRS = ("scripts", "script-modules", "online-media")

# curl -k / --insecure 白名单: 上游样例 addon, 实际启用的 addon 目录是
# script-modules/file-browser-addons/ (见 script-opts/file_browser.conf:170),
# 该文件属 manager.json mode=replace 上游管控, 本仓库不修改, 仅隔离与警示。
CURL_INSECURE_ALLOWLIST = (
    "scripts/file-browser/addons/ftp-browser.lua",
)

# 已知上游分发渠道自带的公开客户端凭据 (非用户私密; 各自上游仓库公开可见)。
# 文件 -> 允许出现的键名集合; 其他文件出现同模式键一律失败。
PUBLIC_CREDENTIAL_ALLOWLIST = {
    "scripts/sub-assrt.lua": {"api_token"},                      # dyphire/mpv-sub-assrt 上游默认 token
    "scripts/trakt-scrobble/main.lua": {"client_secret"},        # dyphire/trakt-scrobble 公开 client
    "scripts/uosc_danmaku/modules/options.lua": {"tmdb_api_key"},  # Yaozhi 分发内置
    "scripts/uosc/main.lua": {"open_subtitles_api_key"},         # tomasklaen/uosc 公开 demo key
}

SECRET_PATTERN = re.compile(
    r"(?i)\b(api[_-]?key|token|secret|password|passwd|client[_-]?secret)\b\s*[=:]\s*"
    r"[\"'][A-Za-z0-9_\-+/=]{16,}[\"']"
)


def iter_sources():
    # online-media/runtime/ 是 venv 环境目录 (gitignored), 属第三方 site-packages, 不扫描
    SKIP_PARTS = ("online-media/runtime", "__pycache__", ".mimosa")
    for d in SCAN_DIRS:
        base = REPO / d
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix not in (".lua", ".js", ".py"):
                continue
            rel_parts = "/".join(path.relative_to(REPO).parts)
            if any(skip in rel_parts for skip in SKIP_PARTS):
                continue
            yield path


class TlsPolicy(unittest.TestCase):
    def test_no_curl_insecure_outside_allowlist(self):
        violations = []
        patterns = (r"curl[^|;\n]*\s-k[\s\"']", r"--insecure", r"--no-check-certificate")
        for path in iter_sources():
            rel = str(path.relative_to(REPO)).replace("\\", "/")
            if rel in CURL_INSECURE_ALLOWLIST:
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            for pat in patterns:
                if re.search(pat, src):
                    violations.append(rel)
        self.assertEqual(violations, [])

    def test_ftp_insecure_addon_is_not_enabled(self):
        """-k 白名单文件必须是未启用的上游样例: 启用 addon 目录不能指向它。"""
        conf = (REPO / "script-opts" / "file_browser.conf").read_text(encoding="utf-8", errors="replace")
        m = re.search(r"(?m)^addon_directory=(.*)$", conf)
        self.assertIsNotNone(m, "file_browser.conf 缺少 addon_directory 行")
        addon_dir = m.group(1).strip()
        self.assertIn("script-modules/file-browser-addons", addon_dir,
                      "启用的 addon 目录被改回上游样例目录, -k 风险随之启用")


class HardcodedCredentials(unittest.TestCase):
    def test_no_new_hardcoded_secrets(self):
        violations = []
        for path in iter_sources():
            rel = str(path.relative_to(REPO)).replace("\\", "/")
            src = path.read_text(encoding="utf-8", errors="replace")
            for m in SECRET_PATTERN.finditer(src):
                key = m.group(1).lower()
                allowed = PUBLIC_CREDENTIAL_ALLOWLIST.get(rel, set())
                if key not in allowed:
                    line = src[: m.start()].count("\n") + 1
                    violations.append("%s:%d (%s)" % (rel, line, key))
        self.assertEqual(violations, [], "发现非白名单硬编码凭据:\n" + "\n".join(violations))

    def test_no_credentials_in_url(self):
        violations = []
        url_with_cred = re.compile(r"https?://[^/\s:@\"]+:[^/\s@\"']{6,}@")
        for path in iter_sources():
            rel = str(path.relative_to(REPO)).replace("\\", "/")
            src = path.read_text(encoding="utf-8", errors="replace")
            if url_with_cred.search(src):
                violations.append(rel)
        self.assertEqual(violations, [])


class ProcessExecution(unittest.TestCase):
    def test_python_subprocess_uses_arg_arrays(self):
        violations = []
        for path in iter_sources():
            if path.suffix != ".py":
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            if "shell=True" in src:
                violations.append(str(path.relative_to(REPO)))
        self.assertEqual(violations, [])


class WebUiBindPolicy(unittest.TestCase):
    """路线图 14.3: 本地 WebUI 默认只监听 loopback。"""

    def test_default_bind_is_loopback(self):
        src = (REPO / "scripts" / "simple-mpv-webui" / "main.lua").read_text(
            encoding="utf-8", errors="replace")
        self.assertIn('bind_address = "127.0.0.1"', src)
        self.assertNotIn('local address = "0.0.0.0"', src)

    def test_conf_not_lan_without_auth(self):
        conf = (REPO / "script-opts" / "webui.conf").read_text(encoding="utf-8", errors="replace")
        if re.search(r"(?m)^bind_address\s*=\s*0\.0\.0\.0", conf):
            # 局域网监听必须伴随未注释的 htpasswd_path
            self.assertRegex(conf, r"(?m)^htpasswd_path\s*=\s*\S+",
                             "bind_address=0.0.0.0 必须同时配置 htpasswd_path 认证")


if __name__ == "__main__":
    unittest.main()
