# -*- coding: utf-8 -*-
"""DeepL 官方 API Provider (POST /v2/translate)。

条款口径 (路线图 8.2): 仅使用 DeepL 官方 REST API (api.deepl.com 正式 /
api-free.deepl.com 免费层, 需自行注册账号密钥), 不做任何网页抓取。

对齐契约: /v2/translate 的 text 数组返回 translations 数组按请求顺序一一对应
(API 文档保证, 区别于 LLM 的顺序不可信), 因此这里允许按下标回填, 再经
translate_batch 统一转成 id 对齐的 cue 结构。

错误码: 403 (密钥错误) / 456 (配额) 不重试; 429/5xx/超时重试。
"""

import json
import time
import urllib.error
import urllib.request

from .base import ProviderError, TranslationProvider

_RETRYABLE_STATUS = (429, 500, 502, 503, 504)


class DeepLProvider(TranslationProvider):
    name = "deepl"
    # Translator 缓存键读取 model; DeepL 无模型概念, 用端点标识占位
    model = "deepl-api"
    # prompt_version 语义同样参与缓存键; DeepL 无提示词, 固定 1
    prompt_version = 1

    def __init__(self, base_url, api_key, timeout=30.0, max_retries=3,
                 retry_backoff=2.0):
        base_url = (base_url or "").rstrip("/")
        if not base_url:
            base_url = "https://api-free.deepl.com/v2"
        if not base_url.endswith("/v2"):
            base_url = base_url + "/v2"
        self.base_url = base_url
        self.api_key = api_key or ""
        self.timeout = float(timeout)
        self.max_retries = int(max_retries)
        self.retry_backoff = float(retry_backoff)
        if not self.api_key:
            raise ProviderError("DeepL API 密钥未配置")

    def _request(self, texts, src_lang, dst_lang):
        url = self.base_url + "/translate"
        body = {"text": texts, "target_lang": _deepl_lang(dst_lang),
                "preserve_formatting": True}
        if src_lang and src_lang != "auto":
            body["source_lang"] = _deepl_lang(src_lang)
        req = urllib.request.Request(
            url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": "DeepL-Auth-Key " + self.api_key,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8", "replace"))
        except ValueError as exc:
            raise ProviderError("响应体不是合法 JSON", retryable=True) from exc
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:200]
            except OSError:
                pass
            retryable = exc.code in _RETRYABLE_STATUS
            raise ProviderError("HTTP %d %s" % (exc.code, detail), retryable=retryable) from exc
        except urllib.error.URLError as exc:
            raise ProviderError("连接失败/超时: %s" % exc.reason, retryable=True) from exc
        except OSError as exc:
            raise ProviderError("网络错误: %s" % exc, retryable=True) from exc
        translations = payload.get("translations")
        if not isinstance(translations, list):
            raise ProviderError("响应缺少 translations 数组: %s" % _brief(payload))
        return translations

    def translate_batch(self, cues, context=None, src_lang="auto", dst_lang="zh-Hans"):
        texts = [c["text"] for c in cues]
        ids = [c["id"] for c in cues]
        last_error = None
        for attempt in range(self.max_retries + 1):
            if attempt:
                time.sleep(self.retry_backoff * (2 ** (attempt - 1)))
            try:
                translations = self._request(texts, src_lang, dst_lang)
            except ProviderError as exc:
                last_error = exc
                if not exc.retryable:
                    raise
                continue
            if len(translations) != len(ids):
                raise ProviderError(
                    "响应条数不匹配: 请求 %d, 返回 %d" % (len(ids), len(translations)))
            return [
                {"id": cue_id, "text": str(item.get("text", ""))}
                for cue_id, item in zip(ids, translations)
            ]
        raise ProviderError("重试 %d 次后仍失败: %s" % (self.max_retries, last_error),
                            retryable=True)


def _deepl_lang(tag):
    """zh-Hans → ZH-HANS 之类的 DeepL 大写标签。"""
    return str(tag or "").replace("-", "_").upper()


def _brief(value, limit=120):
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return text[:limit] + ("…" if len(text) > limit else "")
