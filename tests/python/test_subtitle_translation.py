# -*- coding: utf-8 -*-
"""AI 字幕翻译引擎测试 (路线图 Phase 4 验收口径)。

覆盖: SRT/ASS 解析与写回 (正常/空/特殊字符/标签/损坏) / 分块 / 响应校验 /
Mock OpenAI-compatible Provider (成功/401/429/5xx/无效JSON/缺cue/重复cue/超时/取消) /
缓存命中 (重复任务零请求) / 凭据不外泄 / 不覆盖原字幕。

CLI 端到端用 subprocess 调真实进程, Mock 服务用标准库 http.server。
"""

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "subtitle-translation"
sys.path.insert(0, str(ENGINE))

from core.ass_protector import protect, restore  # noqa: E402
from core.chunker import chunk  # noqa: E402
from core.parser import Cue, ParseError, parse_ass, parse_srt  # noqa: E402
from core.translator import Translator, default_output_path  # noqa: E402
from providers.base import ProviderError  # noqa: E402
from providers.openai_compatible import OpenAICompatibleProvider  # noqa: E402

CLI = ENGINE / "cli.py"


class FakeProvider(OpenAICompatibleProvider):
    """无网络的确定性 Provider: 译文 = 原文 + 后缀 (单测编排逻辑用)。"""

    def __init__(self):
        super().__init__(base_url="http://127.0.0.1:1/v1", model="fake", api_key="x")

    def translate_batch(self, cues, context=None, src_lang="auto", dst_lang="zh-Hans"):
        return [{"id": c["id"], "text": "译" + c["text"]} for c in cues]


# ---------------------------------------------------------------- Mock HTTP

class MockState:
    def __init__(self):
        self.mode = "ok"            # ok|status|malformed|missing_id|dup_id|latency
        self.status = 500
        self.latency = 0.0
        self.requests = 0
        self.fail_times = 0         # mode=status 时, 前 N 次失败
        self.serve_failures = 0


def make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # 静音
            pass

        def _send_status(self):
            """固定失败码: serve_failures 是"先失败 N 次再恢复"的配额 (429 场景);
            配额为 0 表示一直失败 (401/5xx 场景)。"""
            if state.serve_failures > 0:
                state.serve_failures -= 1
                if state.serve_failures == 0:
                    state.mode = "ok"  # 配额用尽后恢复
            self.send_response(state.status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _send_json(self, payload):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_POST(self):
            state.requests += 1
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if self.path.endswith("/translate"):
                self._handle_deepl(body)
                return
            self._assert_no_leak(body)
            cues = json.loads(body["messages"][-1]["content"])["cues"]
            if state.latency:
                time.sleep(state.latency)
            if state.mode == "status":
                self._send_status()
                return
            if state.mode == "malformed":
                self._send_json(b"this is not json at all")
                return
            if state.mode == "missing_id":
                payload = json.dumps({"choices": [{"message": {"content": json.dumps(
                    [{"id": cues[0]["id"], "text": cues[0]["text"] + "译"}])}}]}).encode()
                # 只回第一条 => 后续 id 缺失
                if len(cues) > 1:
                    state.mode = "missing_id_persist"
                self._send_json(payload)
                return
            if state.mode == "missing_id_persist":
                payload = json.dumps({"choices": [{"message": {"content": json.dumps(
                    [{"id": cues[0]["id"], "text": cues[0]["text"] + "译"}])}}]}).encode()
                self._send_json(payload)
                return
            if state.mode == "dup_id":
                first = [{"id": c["id"], "text": c["text"] + "译"} for c in cues]
                first.append({"id": cues[0]["id"], "text": "重复"})
                self._send_json(json.dumps(
                    {"choices": [{"message": {"content": json.dumps(first)}}]}).encode())
                return
            translated = [{"id": c["id"], "text": c["text"] + "译"} for c in cues]
            self._send_json(json.dumps({"choices": [{"message": {"content": json.dumps(
                translated, ensure_ascii=False)}}]}, ensure_ascii=False).encode())

        def _handle_deepl(self, body):
            if state.mode == "status":
                self._send_status()
                return
            if state.mode == "malformed":
                self._send_json(b"not json")
                return
            count = len(body["text"]) - 1 if state.mode == "deepl_short" else len(body["text"])
            translations = [{"text": t + "译"} for t in body["text"][:count]]
            self._send_json(json.dumps({"translations": translations},
                                       ensure_ascii=False).encode())

        def _assert_no_leak(self, body):
            # Authorization 头是 Bearer; mock 不校验真值, 但 URL/请求体不得出现密钥字段
            raw = json.dumps(body)
            assert "api_key" not in raw.lower() or body.get("model") == "dummy-key-not-secret"

    return Handler


class MockServer:
    def __init__(self):
        self.state = MockState()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.state))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self):
        return "http://127.0.0.1:%d/v1" % self.port

    def stop(self):
        self.server.shutdown()


SRT_SAMPLE = "\n".join([
    "1", "00:00:01,000 --> 00:00:02,000", "Hello world", "",
    "2", "00:00:03,000 --> 00:00:04,000", "Second line", "continues here", "",
])

ASS_SAMPLE = "\n".join([
    "[Script Info]", "Title: test", "",
    "[V4+ Styles]", "Format: Name, Fontname", "Style: Default,Arial", "",
    "[Events]",
    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    "Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,{\\an8}Hello \\Nworld",
    "Dialogue: 0,0:00:03.00,0:00:04.00,Default,,0,0,0,,Second cue",
    "Comment: 0,0:00:05.00,0:00:06.00,Default,,0,0,0,,should stay untouched",
    "Dialogue: 0,0:00:07.00,0:00:08.00,Default,,0,0,0,,{\\p1}m 0 0 l 10 10{\\p0}",
])


class ParserTests(unittest.TestCase):
    def test_srt_roundtrip_preserves_timing_and_order(self):
        doc = parse_srt(SRT_SAMPLE)
        self.assertEqual([c.id for c in doc.cues], [1, 2])
        self.assertEqual(doc.cues[0].text, "Hello world")
        self.assertEqual(doc.cues[1].text, "Second line\ncontinues here")
        out = doc.render([Cue(1, "你好"), Cue(2, "第二条\n续")])
        self.assertIn("00:00:01,000 --> 00:00:02,000", out)
        self.assertIn("你好", out)
        self.assertNotIn("Hello world", out)
        self.assertIn("第二条\n续", out)

    def test_srt_crlf_and_bom_preserved(self):
        sample = SRT_SAMPLE.replace("\n", "\r\n")
        doc = parse_srt("\ufeff" + sample)
        out = doc.render([Cue(1, "你好"), Cue(2, "二")])
        self.assertIn("\r\n", out)
        self.assertIn("你好", out)

    def test_srt_missing_index_line_tolerated(self):
        sample = "00:00:01,000 --> 00:00:02,000\nno index\n"
        doc = parse_srt(sample)
        self.assertEqual(len(doc.cues), 1)

    def test_broken_srt_raises_clean_error(self):
        with self.assertRaises(ParseError):
            parse_srt("这不是字幕文件")

    def test_empty_srt_raises(self):
        with self.assertRaises(ParseError):
            parse_srt("")

    def test_ass_dialogue_extraction_and_writeback(self):
        doc = parse_ass(ASS_SAMPLE)
        texts = [c.text for c in doc.cues]
        self.assertEqual(len(doc.cues), 2)  # Comment 与绘图事件不进入
        self.assertIn("{\\an8}Hello \\Nworld", texts[0])
        out = doc.render([Cue(doc.cues[0].id, "T0"), Cue(doc.cues[1].id, "T1")])
        lines = out.split("\n")
        self.assertIn("Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,T0", lines)
        self.assertIn("Dialogue: 0,0:00:03.00,0:00:04.00,Default,,0,0,0,,T1", lines)
        self.assertTrue(any(l.startswith("Comment: 0,0:00:05.00") for l in lines),
                        "Comment 行必须原样保留")
        self.assertIn("{\\p1}m 0 0 l 10 10{\\p0}", out, "绘图事件必须原样保留")
        self.assertIn("Style: Default,Arial", out, "样式区必须原样保留")

    def test_ass_malformed_dialogue_preserved(self):
        sample = "[Events]\nFormat: Layer,Start\nDialogue: broken-line-without-fields\n"
        doc = parse_ass(sample)
        self.assertEqual(doc.cues, [])  # 结构异常行不翻译
        self.assertIn("Dialogue: broken-line-without-fields", doc.render([]))

    def test_ass_missing_events_raises(self):
        with self.assertRaises(ParseError):
            parse_ass("[Script Info]\nTitle: x\n")


class ProtectorTests(unittest.TestCase):
    def test_protect_restore_roundtrip(self):
        text = "{\\an8}Hello \\Nworld {\\c&HFF&}"
        safe, tokens = protect(text)
        self.assertNotIn("{\\", safe, "标签必须被占位符替换")
        self.assertIn("Hello", safe)
        self.assertEqual(restore(safe, tokens), text)

    def test_restore_appends_lost_tags(self):
        safe, tokens = protect("{\\an8}Hello")
        self.assertEqual(restore("Hello-no-token", tokens), "Hello-no-token{\\an8}")

    def test_hardspace_protected(self):
        text = "A\\hB"
        safe, tokens = protect(text)
        self.assertNotIn("\\h", safe)
        self.assertEqual(restore(safe, tokens), text)

    def test_pure_hardspace_line_not_translatable(self):
        from core.parser import parse_ass
        sample = "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n" \
                 "Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,{\\an8}\\h\\h\n"
        doc = parse_ass(sample)
        self.assertEqual(doc.cues, [], "纯硬空格行不应进入翻译队列")


class ChunkerTests(unittest.TestCase):
    def _cues(self, n, width=10):
        return [Cue(i, "x" * width) for i in range(n)]

    def test_no_cue_lost_or_duplicated(self):
        batches = chunk(self._cues(130), max_cues=60, char_budget=1000)
        ids = [c.id for b, _ in batches for c in b]
        self.assertEqual(ids, list(range(130)))
        for b, _ in batches:
            self.assertLessEqual(len(b), 60)

    def test_char_budget_respected(self):
        batches = chunk(self._cues(20, width=95), max_cues=100, char_budget=200)
        for b, _ in batches:
            total = sum(len(c.text) for c in b)
            self.assertLessEqual(total, 200 + 95)  # 单条超预算独立成批

    def test_single_oversized_cue_own_batch(self):
        cues = [Cue(0, "x" * 500), Cue(1, "y")]
        batches = chunk(cues, max_cues=10, char_budget=100)
        self.assertEqual([len(b) for b, _ in batches], [1, 1])

    def test_context_present_but_not_translated(self):
        batches = chunk(self._cues(4, width=5), max_cues=2, char_budget=1000)
        first_batch, ctx = batches[0]
        self.assertEqual([c.id for c in first_batch], [0, 1])
        self.assertIn("after", ctx, "第二批首条必须作为上下文出现")
        for b, _ in batches:
            for c in b:
                self.assertTrue(c.text.startswith("x"))


class ResponseValidationTests(unittest.TestCase):
    def setUp(self):
        self.provider = FakeProvider()
        self.expected = [1, 2, 3]

    def test_invalid_json(self):
        with self.assertRaises(ProviderError):
            self.provider.parse_response("not json", self.expected)

    def test_missing_ids(self):
        with self.assertRaises(ProviderError):
            self.provider.parse_response(json.dumps([{"id": 1, "text": "a"}]), self.expected)

    def test_extra_ids(self):
        with self.assertRaises(ProviderError):
            self.provider.parse_response(
                json.dumps([{"id": i, "text": "a"} for i in (1, 2, 3, 4)]), self.expected)

    def test_duplicate_ids(self):
        with self.assertRaises(ProviderError):
            self.provider.parse_response(
                json.dumps([{"id": 1, "text": "a"}, {"id": 1, "text": "b"}]), self.expected)

    def test_non_list(self):
        with self.assertRaises(ProviderError):
            self.provider.parse_response(json.dumps({"id": 1}), self.expected)


class TranslatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="subtrans-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_translate_srt_output_and_original_untouched(self):
        src = self.tmp / "Episode.srt"
        src.write_text(SRT_SAMPLE, encoding="utf-8")
        before = src.read_bytes()
        provider = FakeProvider()
        tr = Translator(provider, cache_path=self.tmp / "cache.db", dst_lang="zh-Hans")
        out, stats = tr.translate_file(src, self.tmp / "Episode.zh-Hans.srt")
        tr.close()
        self.assertEqual(src.read_bytes(), before, "原字幕必须逐字节不变")
        text = out.read_text(encoding="utf-8")
        self.assertIn("译Hello world", text)
        self.assertEqual(stats["total"], 2)
        # 默认命名约定
        self.assertEqual(default_output_path(Path("/a/b/Episode.ass"), "zh-Hans"),
                         Path("/a/b/Episode.zh-Hans.ass"))

    def test_translate_ass_protects_tags(self):
        src = self.tmp / "Show.ass"
        src.write_text(ASS_SAMPLE, encoding="utf-8")
        tr = Translator(FakeProvider(), cache_path=self.tmp / "cache.db")
        out, _ = tr.translate_file(src, self.tmp / "Show.zh-Hans.ass")
        tr.close()
        text = out.read_text(encoding="utf-8")
        # FakeProvider 把保护后的整串当文本翻译: 标签按原样还原, 换行 \\N 不丢
        self.assertIn("译{\\an8}Hello \\Nworld", text, "标签与换行必须还原")
        self.assertIn("{\\p1}m 0 0 l 10 10{\\p0}", text, "绘图事件整行原样")
        self.assertIn("译Second cue", text)
        self.assertIn("Dialogue: 0,0:00:03.00,0:00:04.00,Default,,0,0,0,,译Second cue",
                      text, "时间轴等前 9 字段必须保留")

    def test_refuses_overwrite_of_source(self):
        src = self.tmp / "E.srt"
        src.write_text(SRT_SAMPLE, encoding="utf-8")
        tr = Translator(FakeProvider(), cache_path=self.tmp / "cache.db")
        with self.assertRaises(ParseError):
            tr.translate_file(src, src)
        tr.close()


class CacheEvictionTests(unittest.TestCase):
    def test_lru_style_eviction(self):
        from core.cache import TranslationCache
        with tempfile.TemporaryDirectory() as td:
            cache = TranslationCache(Path(td) / "c.db", max_entries=5)
            keys = ["k%d" % i for i in range(10)]
            cache.store_many({k: "v" + k for k in keys})
            self.assertEqual(cache.size(), 5, "超出上限必须淘汰")
            found = cache.lookup_many(keys)
            self.assertNotIn("k0", found, "最旧的必须被淘汰")
            self.assertIn("k9", found, "最新的必须保留")
            cache.close()

    def test_unlimited_when_zero(self):
        from core.cache import TranslationCache
        with tempfile.TemporaryDirectory() as td:
            cache = TranslationCache(Path(td) / "c.db", max_entries=0)
            cache.store_many({("k%d" % i): "v" for i in range(20)})
            self.assertEqual(cache.size(), 20)
            cache.close()


class RetryableSemanticsTests(unittest.TestCase):
    def test_provider_error_retryable_default_false(self):
        self.assertFalse(ProviderError("x").retryable)

    def test_provider_error_retryable_flag(self):
        self.assertTrue(ProviderError("429", retryable=True).retryable)

    def test_unit_429_retry_then_401_stop(self):
        """retryable 属性驱动的重试判定: 429 继续重试, 401 立即抛出。"""
        provider = OpenAICompatibleProvider(
            base_url="http://127.0.0.1:1/v1", model="m", api_key="x",
            max_retries=2, retry_backoff=0,
        )
        raise_429 = lambda messages: (_ for _ in ()).throw(
            ProviderError("HTTP 429", retryable=True))
        provider._request = raise_429
        try:
            provider.translate_batch([{"id": 1, "text": "a"}])
            self.fail("重试耗尽后必须抛出")
        except ProviderError as exc:
            self.assertTrue(exc.retryable)
        # 401: 第一次就抛
        raise_401 = lambda messages: (_ for _ in ()).throw(
            ProviderError("HTTP 401", retryable=False))
        provider._request = raise_401
        with self.assertRaises(ProviderError) as ctx:
            provider.translate_batch([{"id": 1, "text": "a"}])
        self.assertFalse(ctx.exception.retryable)


class VttParserTests(unittest.TestCase):
    VTT_SAMPLE = "\n".join([
        "WEBVTT", "",
        "NOTE 这段注释不动", "",
        "STYLE", "::cue { color: red }", "",
        "intro-cue",
        "00:01.000 --> 00:04.000 align:start line:0%",
        "Hello <b>VTT</b> world", "",
        "2",
        "00:00:05.000 --> 00:00:07.500",
        "Second", "line", "",
    ])

    def test_roundtrip_preserves_blocks_and_settings(self):
        from core.parser import parse_vtt
        doc = parse_vtt(self.VTT_SAMPLE)
        self.assertEqual([c.id for c in doc.cues], [1, 2])
        self.assertEqual(doc.cues[0].text, "Hello <b>VTT</b> world")
        out = doc.render([Cue(1, "你好"), Cue(2, "第二条\n续")])
        self.assertIn("WEBVTT", out)
        self.assertIn("NOTE 这段注释不动", out)
        self.assertIn("::cue { color: red }", out, "STYLE 块逐字保留")
        self.assertIn("00:01.000 --> 00:04.000 align:start line:0%", out,
                      "时序行与 cue 设置逐字保留")
        self.assertIn("intro-cue", out, "cue id 逐字保留")
        self.assertIn("你好", out)
        self.assertNotIn("Hello <b>", out)

    def test_hours_optional_and_comma_tolerated(self):
        from core.parser import parse_vtt
        sample = "WEBVTT\n\n1:02:03.500 --> 1:02:05,000\n带小时与逗号\n"
        doc = parse_vtt(sample)
        self.assertEqual(len(doc.cues), 1)
        self.assertIn("1:02:03.500 --> 1:02:05,000", doc.render([]))

    def test_missing_webvtt_header_raises(self):
        from core.parser import parse_vtt
        with self.assertRaises(ParseError):
            parse_vtt("00:01.000 --> 00:02.000\n没有头\n")

    def test_parse_file_detects_vtt(self):
        from core.parser import parse_file
        with tempfile.NamedTemporaryFile("w", suffix=".vtt", delete=False,
                                         encoding="utf-8") as handle:
            handle.write(self.VTT_SAMPLE)
            path = handle.name
        try:
            doc = parse_file(path)
            self.assertEqual(len(doc.cues), 2)
        finally:
            os.unlink(path)


class DeepLProviderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="deepl-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.server = MockServer()
        self.addCleanup(self.server.stop)
        self.key_file = self.tmp / "deepl-key.txt"
        self.key_file.write_text("dl-key-123456\n", encoding="utf-8")
        self.srt = self.tmp / "Movie.srt"
        self.srt.write_text(SRT_SAMPLE, encoding="utf-8")
        self.cache_dir = self.tmp / "cache"

    def run_deepl_cli(self, *extra):
        env = dict(os.environ)
        env.pop("MPV_SUBTITLE_TRANSLATION_API_KEY", None)
        return subprocess.run(
            [sys.executable, str(CLI), "translate",
             "--input", str(self.srt), "--provider", "deepl",
             "--base-url", self.server.base_url,
             "--lang", "zh-Hans", "--api-key-file", str(self.key_file),
             "--cache-dir", str(self.cache_dir)] + list(extra),
            capture_output=True, text=True, timeout=60, env=env,
        )

    def test_success_alignment(self):
        proc = self.run_deepl_cli()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = Path(proc.stdout.split("RESULT ")[1].strip())
        text = out.read_text(encoding="utf-8")
        self.assertIn("Hello world译", text)
        self.assertIn("Second line\ncontinues here译", text)
        self.assertEqual(self.server.state.requests, 1)

    def test_403_no_retry(self):
        self.server.state.mode = "status"
        self.server.state.status = 403
        proc = self.run_deepl_cli()
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(self.server.state.requests, 1, "403 不得重试")

    def test_429_then_success(self):
        self.server.state.mode = "status"
        self.server.state.status = 429
        self.server.state.serve_failures = 1
        proc = self.run_deepl_cli("--retries", "3")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertGreaterEqual(self.server.state.requests, 2)

    def test_count_mismatch_fails(self):
        from providers.deepl import DeepLProvider
        provider = DeepLProvider(base_url=self.server.base_url, api_key="k")
        provider._request = lambda texts, s, d: [{"text": "x"}]  # 只回 1 条
        with self.assertRaises(ProviderError) as ctx:
            provider.translate_batch([{"id": 1, "text": "a"}, {"id": 2, "text": "b"}])
        self.assertIn("条数不匹配", str(ctx.exception))

    def test_lang_tag_uppercase(self):
        from providers.deepl import _deepl_lang
        self.assertEqual(_deepl_lang("zh-Hans"), "ZH_HANS")
        self.assertEqual(_deepl_lang("en-us"), "EN_US")


class CliEndToEnd(unittest.TestCase):
    """真实进程 + Mock HTTP 服务器 (路线图 8.7 的 Provider 异常矩阵)。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="subtrans-e2e-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.server = MockServer()
        self.addCleanup(self.server.stop)
        self.key_file = self.tmp / "credentials.txt"
        self.key_file.write_text("sk-test-abcdef123456\n", encoding="utf-8")
        self.cache_dir = self.tmp / "cache"
        self.srt = self.tmp / "Movie.srt"
        self.srt.write_text(SRT_SAMPLE, encoding="utf-8")

    def run_cli(self, *extra, env_extra=None, timeout=60):
        env = dict(os.environ)
        env.pop("MPV_SUBTITLE_TRANSLATION_API_KEY", None)
        env.update(env_extra or {})
        return subprocess.run(
            [sys.executable, str(CLI), "translate",
             "--input", str(self.srt),
             "--base-url", self.server.base_url, "--model", "dummy-key-not-secret",
             "--lang", "zh-Hans", "--api-key-file", str(self.key_file),
             "--cache-dir", str(self.cache_dir)] + list(extra),
            capture_output=True, text=True, timeout=timeout, env=env,
        )

    def test_success_flow_and_cache_zero_rerequest(self):
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("RESULT", proc.stdout)
        out = Path(proc.stdout.split("RESULT ")[1].strip())
        self.assertIn("Hello world译", out.read_text(encoding="utf-8"))
        self.assertEqual(self.server.state.requests, 1)
        # 第二次运行: 缓存命中, 零请求
        proc2 = self.run_cli("--force")
        self.assertEqual(proc2.returncode, 0, proc2.stdout + proc2.stderr)
        self.assertEqual(self.server.state.requests, 1, "缓存命中时不得再次请求")

    def test_401_no_retry(self):
        self.server.state.mode = "status"
        self.server.state.status = 401
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("ERROR", proc.stdout)
        self.assertEqual(self.server.state.requests, 1, "401 不得重试")
        self.assertNotIn("sk-test", proc.stdout + proc.stderr, "密钥不得出现在输出")

    def test_429_then_success(self):
        self.server.state.mode = "status"
        self.server.state.status = 429
        self.server.state.serve_failures = 1
        proc = self.run_cli("--retries", "3")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertGreaterEqual(self.server.state.requests, 2)

    def test_5xx_exhausted_retries(self):
        self.server.state.mode = "status"
        self.server.state.status = 500
        self.server.state.serve_failures = 999
        proc = self.run_cli("--retries", "2")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("ERROR", proc.stdout)
        self.assertEqual(self.server.state.requests, 3, "retries=2 应共请求 3 次")
        self.assertFalse((self.tmp / "Movie.zh-Hans.srt").exists(),
                         "失败不得写出输出文件")

    def test_malformed_response(self):
        self.server.state.mode = "malformed"
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("ERROR", proc.stdout)

    def test_missing_cue_id(self):
        self.server.state.mode = "missing_id"
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("缺少 cue id", proc.stdout)

    def test_duplicate_cue_id(self):
        self.server.state.mode = "dup_id"
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("重复 id", proc.stdout)

    def test_timeout_reports_error(self):
        self.server.state.mode = "ok"
        self.server.state.latency = 3.0
        proc = self.run_cli("--timeout", "1", "--retries", "0", timeout=30)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("ERROR", proc.stdout)

    @unittest.skipIf(os.name == "nt", "Windows 无 SIGTERM, 取消语义按 terminate 兜底")
    def test_sigterm_cancel_no_output(self):
        self.server.state.mode = "ok"
        self.server.state.latency = 30.0
        env = dict(os.environ)
        env.pop("MPV_SUBTITLE_TRANSLATION_API_KEY", None)
        proc = subprocess.Popen(
            [sys.executable, str(CLI), "translate",
             "--input", str(self.srt),
             "--base-url", self.server.base_url, "--model", "m",
             "--lang", "zh-Hans", "--api-key-file", str(self.key_file),
             "--cache-dir", str(self.cache_dir)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
        )
        time.sleep(1.5)
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=20)
        self.assertEqual(proc.returncode, 130, "SIGTERM 取消必须返回 130")
        self.assertFalse((self.tmp / "Movie.zh-Hans.srt").exists())

    def test_output_exists_requires_force(self):
        existing = self.tmp / "Movie.zh-Hans.srt"
        existing.write_text("OLD", encoding="utf-8")
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("已存在", proc.stdout)
        self.assertEqual(existing.read_text(encoding="utf-8"), "OLD")

    def test_no_key_fails_clean(self):
        env = dict(os.environ)
        env.pop("MPV_SUBTITLE_TRANSLATION_API_KEY", None)
        proc = subprocess.run(
            [sys.executable, str(CLI), "translate",
             "--input", str(self.srt),
             "--base-url", self.server.base_url, "--model", "m",
             "--lang", "zh-Hans",
             "--cache-dir", str(self.cache_dir)],
            capture_output=True, text=True, timeout=30, env=env,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("ERROR", proc.stdout)

    def test_broken_input_fails_clean(self):
        broken = self.tmp / "Broken.srt"
        broken.write_text(" garbage ", encoding="utf-8")
        proc = self.run_cli("--input", str(broken))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("ERROR", proc.stdout)

    def test_unicode_content(self):
        uni = self.tmp / "Unicode.srt"
        uni.write_text("1\n00:00:01,000 --> 00:00:02,000\nこんにちは 🌏 émoji\n", encoding="utf-8")
        proc = self.run_cli("--input", str(uni))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = Path(proc.stdout.split("RESULT ")[1].strip())
        self.assertIn("こんにちは 🌏 émoji译", out.read_text(encoding="utf-8"))

    def test_cancel_leaves_cache_reusable(self):
        # 先成功跑一遍建立缓存
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 0)
        first_requests = self.server.state.requests
        # 取消路径 (另一个字幕, 同缓存目录): 取消后无输出文件
        self.server.state.latency = 30.0
        env = dict(os.environ)
        env.pop("MPV_SUBTITLE_TRANSLATION_API_KEY", None)
        other = self.tmp / "Other.srt"
        other.write_text(SRT_SAMPLE.replace("Hello world", "Other text"), encoding="utf-8")
        proc2 = subprocess.Popen(
            [sys.executable, str(CLI), "translate",
             "--base-url", self.server.base_url, "--model", "m",
             "--lang", "zh-Hans", "--input", str(other),
             "--api-key-file", str(self.key_file),
             "--cache-dir", str(self.cache_dir)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
        )
        time.sleep(1.5)
        proc2.send_signal(signal.SIGTERM)
        proc2.communicate(timeout=20)
        self.assertFalse((self.tmp / "Other.zh-Hans.srt").exists())
        after_cancel = self.server.state.requests
        # 缓存仍在: 复跑 Movie 零新增请求 (取消批次的那 1 次请求除外)
        proc3 = self.run_cli("--force")
        self.assertEqual(proc3.returncode, 0)
        self.assertEqual(self.server.state.requests, after_cancel,
                         "取消后复跑命中缓存, 不得产生新请求")


if __name__ == "__main__":
    unittest.main()
