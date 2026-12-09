#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""字幕翻译 CLI: 供 mpv Lua 层 (scripts/sub-translate.lua) 以 argv 数组调用。

stdout 协议 (UTF-8):
    PROGRESS <done>/<total>      逐批进度
    RESULT <输出文件路径>         成功 (exit 0)
    ERROR <原因>                 失败 (exit 1); 不含密钥
    CANCELED                     用户取消 (exit 130)

凭据优先级: --api-key > MPV_SUBTITLE_TRANSLATION_API_KEY 环境变量 > --api-key-file
(文件第一行)。密钥绝不打印。
"""

import argparse
import json
import signal
import sys
from pathlib import Path

REPO_SIDE = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_SIDE))

from core.translator import Translator, TranslateAbort, default_output_path  # noqa: E402
from providers.openai_compatible import OpenAICompatibleProvider  # noqa: E402
from providers.deepl import DeepLProvider  # noqa: E402
from providers.base import ProviderError  # noqa: E402
from core.parser import ParseError  # noqa: E402


def read_api_key(args):
    import os
    if args.api_key:
        return args.api_key
    env_key = os.environ.get("MPV_SUBTITLE_TRANSLATION_API_KEY", "")
    if env_key:
        return env_key
    if args.api_key_file:
        path = Path(args.api_key_file)
        if not path.is_file():
            raise ProviderError("凭据文件不存在: %s" % path)
        first = path.read_text(encoding="utf-8-sig").strip().splitlines()
        if not first or not first[0].strip():
            raise ProviderError("凭据文件为空: %s" % path)
        return first[0].strip()
    return ""


def make_status_writer(path):
    if not path:
        return lambda done, total: None
    status_path = Path(path)

    def write(done, total):
        try:
            status_path.write_text(
                json.dumps({"done": done, "total": total}, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            pass
    return write


def main(argv=None):
    parser = argparse.ArgumentParser(description="AI 字幕翻译 (SRT/ASS, 原文件不动)")
    parser.add_argument("command", nargs="?", default="translate", choices=["translate"],
                        help="子命令 (默认 translate, 供调用方显式书写)")
    parser.add_argument("--input", required=True, help="源字幕文件 (SRT/ASS)")
    parser.add_argument("--provider", default="openai", choices=["openai", "deepl"],
                        help="Provider 类型 (openai-compatible / DeepL 官方 API)")
    parser.add_argument("--base-url", default="",
                        help="API Base URL (openai 必填; deepl 留空用官方免费层)")
    parser.add_argument("--model", default="", help="模型名 (仅 openai 需要)")
    parser.add_argument("--src-lang", default="auto")
    parser.add_argument("--lang", required=True, help="目标语言标签, 如 zh-Hans")
    parser.add_argument("--api-key", default="", help="直接传密钥 (不推荐, 优先环境变量/凭据文件)")
    parser.add_argument("--api-key-file", default="", help="凭据文件路径 (第一行为密钥)")
    parser.add_argument("--cache-dir", default=str(Path.home() / ".cache" / "mpv-subtitle-translation"))
    parser.add_argument("--status-file", default="", help="进度 JSON 落点 (Lua 轮询)")
    parser.add_argument("--output", default="", help="输出路径 (默认 <stem>.<lang>.<ext>)")
    parser.add_argument("--force", action="store_true", help="覆盖已存在的输出文件")
    parser.add_argument("--max-cues", type=int, default=60)
    parser.add_argument("--char-budget", type=int, default=3000)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--json-mode", action="store_true",
                        help="发送 response_format=json_object (仅 OpenAI 正式端点开启;"
                             " 部分兼容端点会拒绝该参数)")
    args = parser.parse_args(argv)

    out = sys.stdout
    def emit(line):
        out.write(line + "\n")
        out.flush()

    input_path = Path(args.input)
    if not input_path.is_file():
        emit("ERROR 源字幕不存在: %s" % input_path)
        return 1
    output_path = Path(args.output) if args.output else default_output_path(input_path, args.lang)
    if output_path.exists() and not args.force:
        emit("ERROR 输出文件已存在: %s (用 --force 覆盖)" % output_path)
        return 1
    output_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        api_key = read_api_key(args)
    except ProviderError as exc:
        emit("ERROR %s" % exc)
        return 1
    if not api_key:
        emit("ERROR 未提供 API 密钥 (环境变量 MPV_SUBTITLE_TRANSLATION_API_KEY 或 --api-key-file)")
        return 1

    if args.provider == "deepl":
        provider = DeepLProvider(
            base_url=args.base_url, api_key=api_key,
            timeout=args.timeout, max_retries=args.retries,
        )
    else:
        if not args.base_url:
            emit("ERROR openai provider 需要显式 --base-url")
            return 1
        if not args.model:
            emit("ERROR openai provider 需要 --model")
            return 1
        provider = OpenAICompatibleProvider(
            base_url=args.base_url, model=args.model, api_key=api_key,
            timeout=args.timeout, max_retries=args.retries, json_mode=args.json_mode,
        )

    def progress(done, total):
        emit("PROGRESS %d/%d" % (done, total))
        make_status_writer(args.status_file)(done, total)

    translator = Translator(
        provider, cache_path=Path(args.cache_dir) / "cache.sqlite3",
        src_lang=args.src_lang, dst_lang=args.lang,
        max_cues=args.max_cues, char_budget=args.char_budget,
        progress_callback=progress,
    )

    def on_signal(signum, frame):
        raise TranslateAbort()

    try:
        signal.signal(signal.SIGTERM, on_signal)
    except (ValueError, OSError):
        pass

    try:
        path, stats = translator.translate_file(input_path, output_path)
        emit("RESULT %s" % path)
        return 0
    except TranslateAbort:
        translator.close()
        emit("CANCELED")
        return 130
    except (ParseError, ProviderError) as exc:
        translator.close()
        emit("ERROR %s" % exc)
        return 1
    except KeyboardInterrupt:
        translator.close()
        emit("CANCELED")
        return 130


def _stdout_progress(emit):
    def write(done, total):
        emit("PROGRESS %d/%d" % (done, total))
    return write


if __name__ == "__main__":
    sys.exit(main())
