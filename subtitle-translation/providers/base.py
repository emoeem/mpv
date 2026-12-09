# -*- coding: utf-8 -*-
"""Provider 抽象基类与统一异常。"""

import json
from abc import ABC, abstractmethod


class ProviderError(Exception):
    """Provider 调用失败。msg 不应包含密钥 (调用方负责脱敏 URL/日志)。

    retryable: True = 429/5xx/超时等值得重试; False = 401/404/400 等重试无意义。
    重试判定靠属性而不是解析消息字符串 (消息含 'HTTP' 时字符串判定会误伤)。
    """

    def __init__(self, message, retryable=False):
        super().__init__(message)
        self.retryable = retryable


class TranslationProvider(ABC):
    """批量翻译 Provider 接口。

    契约: translate_batch 收到 cue 列表 [{"id": int, "text": str}] 与少量上下文,
    必须返回同 id 的 [{"id": int, "text": str}]; id 对不上视为失败, 禁止按数组顺序对齐。
    """

    name = "base"
    # prompt 版本号参与缓存键, 提示词变更时必须递增
    prompt_version = 1

    @abstractmethod
    def translate_batch(self, cues, context=None):
        """翻译一批 cue。失败时抛 ProviderError。"""

    def build_messages(self, cues, context=None, src_lang="auto", dst_lang="zh-Hans"):
        """构造 OpenAI-compatible chat 消息。子类可覆写。"""
        system = (
            "你是字幕翻译引擎。把用户消息 JSON 数组中的字幕文本从 %s 翻译成 %s。\n"
            "规则:\n"
            "1. 只翻译每项的 text 字段, 保留专有名词与占位符 (形如 ⟦GT0⟧ ⟦BR⟧) 原样输出。\n"
            "2. 输出严格为 JSON 数组: [{\"id\": <原 id>, \"text\": \"<译文>\"}, ...], 不输出任何其他文字。\n"
            "3. 数组必须包含输入的全部 id, 一个不多一个不少, 顺序可以打乱。\n"
            "4. 保持口语、简短, 不添加解释、引号或标点修饰。"
        ) % (src_lang, dst_lang)
        payload = [{"id": c["id"], "text": c["text"]} for c in cues]
        user = {"cues": payload}
        if context:
            if context.get("before"):
                user["context_before"] = context["before"]
            if context.get("after"):
                user["context_after"] = context["after"]
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
        ]

    def parse_response(self, raw, expected_ids):
        """解析并校验响应。校验: JSON 合法 / 是数组 / 每项有 id+text / id 与请求一致。"""
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise ProviderError("响应不是合法 JSON: %s" % _brief(raw)) from exc
        if not isinstance(data, list):
            raise ProviderError("响应应为 JSON 数组, 实际 %s" % type(data).__name__)
        by_id = {}
        for entry in data:
            if not isinstance(entry, dict) or "id" not in entry or "text" not in entry:
                raise ProviderError("响应项缺少 id/text 字段: %s" % _brief(entry))
            key = entry["id"]
            if key in by_id:
                raise ProviderError("响应出现重复 id: %r" % (key,))
            by_id[key] = str(entry["text"])
        missing = [i for i in expected_ids if i not in by_id]
        if missing:
            raise ProviderError("响应缺少 cue id: %s" % missing[:8])
        extra = [k for k in by_id if k not in expected_ids]
        if extra:
            raise ProviderError("响应包含未知 id: %s" % extra[:8])
        return [{"id": i, "text": by_id[i]} for i in expected_ids]


def _brief(value, limit=120):
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return text[:limit] + ("…" if len(text) > limit else "")
