# -*- coding: utf-8 -*-
"""翻译编排: 解析 → 保护 → 缓存 → 分批调用 → 校验合并 → 写回新文件。

原则:
- 原文件永不覆盖; 输出为 <stem>.<target_lang>.<ext>, 已存在时默认报错。
- 逐 cue 缓存先行, 命中部分不发请求; 失败批次可重试且不重复提交已成功批次。
- 进度经 progress_callback(done, total) 上报; 中断 (KeyboardInterrupt) 时已完成部分留在缓存。
"""

import sys
from pathlib import Path

from .ass_protector import is_drawing, protect, restore, strip_all
from .cache import TranslationCache
from .chunker import CHAR_BUDGET_DEFAULT, MAX_CUES_DEFAULT, chunk
from .parser import ParseError, parse_file


class TranslateAbort(Exception):
    """用户取消。"""


class Translator:
    def __init__(self, provider, cache_path, src_lang="auto", dst_lang="zh-Hans",
                 max_cues=MAX_CUES_DEFAULT, char_budget=CHAR_BUDGET_DEFAULT,
                 progress_callback=None, log=None):
        self.provider = provider
        self.src_lang = src_lang
        self.dst_lang = dst_lang
        self.max_cues = max_cues
        self.char_budget = char_budget
        self.progress_callback = progress_callback or (lambda done, total: None)
        self.log = log or (lambda message: None)
        self.cache = TranslationCache(cache_path)

    def _is_translatable(self, text):
        return strip_all(text) != "" and not is_drawing(text)

    def translate_file(self, input_path, output_path):
        input_path = Path(input_path)
        output_path = Path(output_path)
        if output_path.resolve() == input_path.resolve():
            raise ParseError("输出路径与原字幕相同, 禁止覆盖原文件 (路线图 8.4)")
        doc = parse_file(input_path)
        translatable = [c for c in doc.cues if self._is_translatable(c.text)]
        total = len(translatable)
        if total == 0:
            raise ParseError("字幕中没有可翻译的文本行")

        # 1. 保护 ASS 标签 (SRT 无标签, protect 是恒等变换)
        protected = {}
        tokens_by_id = {}
        for cue in translatable:
            safe, tokens = protect(cue.text)
            protected[cue.id] = safe
            tokens_by_id[cue.id] = tokens

        # 2. 缓存先行
        keys = {
            cid: self.cache.make_key(
                self.provider.name, self.provider.model, self.src_lang,
                self.dst_lang, self.provider.prompt_version, safe)
            for cid, safe in protected.items()
        }
        cached = self.cache.lookup_many(keys.values())
        results = {}
        for cid, key in keys.items():
            if key in cached:
                results[cid] = cached[key]
        done = len(results)
        self.progress_callback(done, total)

        # 3. 未命中部分分批请求
        pending = [c for c in translatable if c.id not in results]
        batches = chunk(pending, max_cues=self.max_cues, char_budget=self.char_budget)
        for batch, context in batches:
            cues_payload = [{"id": c.id, "text": protected[c.id]} for c in batch]
            translated = self.provider.translate_batch(
                cues_payload, context, src_lang=self.src_lang, dst_lang=self.dst_lang)
            pairs = {}
            for item in translated:
                cid = item["id"]
                results[cid] = item["text"]
                pairs[keys[cid]] = item["text"]
            self.cache.store_many(pairs)
            done += len(batch)
            self.progress_callback(done, total)

        # 4. 还原标签并写回新文件
        final_texts = {}
        for cid, text in results.items():
            final_texts[cid] = restore(text, tokens_by_id[cid])
        # 不可翻译 cue (空行/绘图) 保持原文本
        translated_cues = [
            _CueLike(c.id, final_texts.get(c.id, c.text)) for c in doc.cues
        ]
        # newline="" 保持文档原有换行风格 (Path.write_text 的 newline 参数需 3.10)
        with open(output_path, "w", encoding="utf-8", newline="") as handle:
            handle.write(doc.render(translated_cues))
        self.cache.close()
        return output_path, {"total": total, "from_cache": total - len(pending)}

    def close(self):
        try:
            self.cache.close()
        except Exception:
            pass


class _CueLike:
    def __init__(self, cid, text):
        self.id = cid
        self.text = text


def default_output_path(input_path, target_lang):
    input_path = Path(input_path)
    return input_path.with_name("%s.%s%s" % (
        input_path.stem, target_lang, input_path.suffix))


def abort_from_signal(signum, frame):
    raise TranslateAbort()


if __name__ == "__main__":  # pragma: no cover
    print("请使用 cli.py", file=sys.stderr)
