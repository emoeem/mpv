# -*- coding: utf-8 -*-
r"""ASS 标签保护: 把不应翻译的内容替换为稳定占位符, 译文回来后精确还原。

保护对象 (路线图 8.4):
- {\...} 覆盖标签 (样式/位置/颜色/动画/特效)
- \N \n 硬换行
- \h 硬空格 (不占花括号, 属文本字符, 模型容易弄丢)
- 绘图事件 ({\p1}...\p0) 整段不翻译

占位符形如 ⟦GT0⟧ / ⟦BR⟧: 使用全角括号 + 大写标记, 提示词中明确要求原样保留。
还原时按 token 表精确替换; 若译文弄丢占位符, 丢失的标签按原序追加到行尾, 不丢弃。
"""

import re

_TAG_RE = re.compile(r"\{[^}]*\}")
_BR_RE = re.compile(r"\\[Nn]")
_H_RE = re.compile(r"\\h")
_DRAW_RE = re.compile(r"\{\\p[^}]*\}")


def is_drawing(text):
    return bool(_DRAW_RE.search(text))


def protect(text):
    """返回 (safe_text, token_map)。token_map 把占位符映射回原文片段。"""
    tokens = {}
    counter = [0]

    def stash(match, key):
        token = "⟦%s%d⟧" % (key, counter[0])
        tokens[token] = match.group(0)
        counter[0] += 1
        return token

    safe = _TAG_RE.sub(lambda m: stash(m, "GT"), text)
    safe = _BR_RE.sub(lambda m: stash(m, "BR"), safe)
    safe = _H_RE.sub(lambda m: stash(m, "HS"), safe)
    return safe, tokens


def restore(translated, tokens):
    """把占位符还原为原始标签。丢失的占位符按原序追加到行尾。"""
    out = translated
    missing = []
    for token, original in tokens.items():
        if token in out:
            out = out.replace(token, original)
        else:
            missing.append(original)
    if missing:
        # 行尾追加 (保持标签语义), 并去掉可能悬空的换行占位符顺序错乱
        out = out.rstrip() + "".join(missing)
    return out


def strip_all(text):
    """去掉全部标签、换行符与硬空格, 返回纯文本 (用于判定是否需要翻译)。"""
    stripped = _TAG_RE.sub("", text)
    stripped = _BR_RE.sub("", stripped)
    stripped = _H_RE.sub("", stripped)
    return stripped.strip()
