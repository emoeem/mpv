# -*- coding: utf-8 -*-
"""OpenAI-compatible Provider (标准 /v1/chat/completions, 兼容本地端点)。

只用标准库 urllib。密钥经 Authorization: Bearer 头发送, 绝不写入 URL,
异常信息与日志不携带密钥。429/5xx/超时按指数退避重试 (retryable 属性判定,
不解析消息字符串), 4xx 不重试。

response_format(json_mode) 默认关闭: 部分兼容端点 (旧 vLLM / Ollama) 对未知
参数返回 400; 结构正确性由 parse_response 的 id 精确校验兜底。
"""

import json
import time
import urllib.error
import urllib.request

from .base import ProviderError, TranslationProvider

_RETRYABLE_STATUS = (429, 500, 502, 503, 504)


class OpenAICompatibleProvider(TranslationProvider):
    name = "openai"
    # prompt 版本: build_messages 的规则文案变更时递增
    prompt_version = 1

    def __init__(self, base_url, model, api_key, timeout=60.0, max_retries=3,
                 retry_backoff=2.0, extra_headers=None, json_mode=False):
        if not base_url:
            raise ProviderError("base_url 未配置")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key or ""
        self.timeout = float(timeout)
        self.max_retries = int(max_retries)
        self.retry_backoff = float(retry_backoff)
        self.extra_headers = dict(extra_headers or {})
        self.json_mode = bool(json_mode)

    def _request(self, messages):
        url = self.base_url + "/chat/completions"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
        }
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            **self.extra_headers,
        }
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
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
        # OpenAI-compatible 响应结构: choices[0].message.content
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("响应缺少 choices/message/content: %s" % _brief(payload)) from exc
        return content

    def translate_batch(self, cues, context=None, src_lang="auto", dst_lang="zh-Hans"):
        messages = self.build_messages(cues, context, src_lang=src_lang, dst_lang=dst_lang)
        expected = [c["id"] for c in cues]
        last_error = None
        for attempt in range(self.max_retries + 1):
            if attempt:
                time.sleep(self.retry_backoff * (2 ** (attempt - 1)))
            try:
                content = self._request(messages)
            except ProviderError as exc:
                last_error = exc
                if not exc.retryable:
                    raise  # 401/404/400 等重试无意义
                continue
            return self.parse_response(content, expected)
        raise ProviderError("重试 %d 次后仍失败: %s" % (self.max_retries, last_error), retryable=True)


def _brief(value, limit=120):
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return text[:limit] + ("…" if len(text) > limit else "")
