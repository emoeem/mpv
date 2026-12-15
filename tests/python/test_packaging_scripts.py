# -*- coding: utf-8 -*-
"""打包脚本契约测试：Windows 安装/关联脚本的编码与关键约定。

针对历史踩坑：
- .bat 必须是 ASCII + CRLF（UTF-8 中文注释在 cmd 默认代码页下会被当命令解析）
- .ps1 必须带 UTF-8 BOM（Windows PowerShell 5.1 读无 BOM 中文会乱码）
- release.yml 必须把安装器与关联脚本都打进包并验证
- associate.ps1 必须覆盖 HKCU 注册面（ProgID / OpenWithProgids / Capabilities /
  RegisteredApplications）且支持 -Uninstall / -DryRun
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PACKAGING = REPO / "packaging"
RELEASE = REPO / ".github" / "workflows" / "release.yml"


class BatEncodingContract(unittest.TestCase):
    def test_bat_files_ascii_crlf(self):
        bats = sorted(PACKAGING.glob("*.bat"))
        self.assertGreaterEqual(len(bats), 2, "至少应有 install.bat 与 associate.bat")
        for bat in bats:
            raw = bat.read_bytes()
            non_ascii = [b for b in raw if b > 0x7F]
            self.assertEqual(non_ascii, [], "%s 含非 ASCII 字节，cmd 代码页会解析错" % bat.name)
            # 不允许裸 LF（必须全部是 CRLF）
            stripped = raw.replace(b"\r\n", b"")
            self.assertNotIn(b"\n", stripped, "%s 存在裸 LF 行尾" % bat.name)


class Ps1EncodingContract(unittest.TestCase):
    def test_ps1_have_utf8_bom(self):
        ps1s = sorted(PACKAGING.glob("*.ps1"))
        self.assertGreaterEqual(len(ps1s), 2, "至少应有 install.ps1 与 associate.ps1")
        for ps1 in ps1s:
            raw = ps1.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "%s 缺少 UTF-8 BOM" % ps1.name)


class AssociateContract(unittest.TestCase):
    sv = None

    @classmethod
    def setUpClass(cls):
        cls.sv = (PACKAGING / "associate.ps1").read_text(encoding="utf-8-sig")

    def test_registry_surfaces(self):
        for needle in (
            "OpenWithProgids",
            "Applications\\mpv.exe",
            "Capabilities",
            "RegisteredApplications",
            "$Uninstall",
            "$DryRun",
            "ms-settings:defaultapps",
            "mpv-emo",
        ):
            self.assertIn(needle, self.sv, "associate.ps1 缺少: %s" % needle)

    def test_default_extensions_cover_core_media(self):
        block = self.sv.split("$DefaultTypes = @(")[1].split(")")[0]
        exts = set(re.findall(r"'(\.[a-z0-9]+)\|", block))
        for core in (".mkv", ".mp4", ".avi", ".mov", ".webm", ".mp3", ".flac", ".m4a", ".opus"):
            self.assertIn(core, exts, "默认关联缺核心扩展名 %s" % core)

    def test_commands_quote_placeholder(self):
        # 打开命令必须把 %1 用引号包住，避免带空格路径被拆参数
        self.assertIn('-- "%1"', self.sv)


class ReleaseWorkflowContract(unittest.TestCase):
    text = None

    @classmethod
    def setUpClass(cls):
        cls.text = RELEASE.read_text(encoding="utf-8")

    def test_associate_files_packaged(self):
        for name in ("associate.ps1", "associate.bat"):
            self.assertIn('cp packaging/%s' % name, self.text, "release.yml 未把 %s 拷进包" % name)

    def test_windows_package_includes_vulkan_loader(self):
        self.assertIn("vulkan-1.dll", self.text, "release.yml 未把 vulkan-1.dll 打进 Windows 包")
        self.assertIn("vulkan-loader", self.text)

    def test_windows_verify_covers_association(self):
        self.assertIn("associate.ps1 -DryRun", self.text)
        self.assertIn("associate.ps1 -Uninstall", self.text.replace("& $assocPs1 -Uninstall", "associate.ps1 -Uninstall"))
        self.assertIn("mpv-icon.ico", self.text)

    def test_release_notes_template(self):
        notes = (PACKAGING / "release-notes.md").read_text(encoding="utf-8")
        self.assertIn("vulkan-1.dll", notes)
        self.assertIn("{{VERSION}}", notes)
        for device in ("Windows 使用说明", "Linux 使用说明", "macOS 使用说明", "SHA256SUMS.txt"):
            self.assertIn(device, notes)
        self.assertIn("associate.bat", notes)
        self.assertIn("install.sh", notes)
        self.assertIn("release-notes.md", self.text, "release.yml 未使用发布说明模板")
        self.assertIn("body_path: dist/RELEASE_NOTES.md", self.text)


if __name__ == "__main__":
    unittest.main()
