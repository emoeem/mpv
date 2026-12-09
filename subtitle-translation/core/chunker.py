# -*- coding: utf-8 -*-
"""分块器: 按 cue 数与字符预算切批, 携带少量前后文。"""

MAX_CUES_DEFAULT = 60
CHAR_BUDGET_DEFAULT = 3000


def chunk(cues, max_cues=MAX_CUES_DEFAULT, char_budget=CHAR_BUDGET_DEFAULT):
    """把 cue 列表切成批次。

    - 每批不超过 max_cues 条, 总字符 (含换行) 不超过 char_budget。
    - 单条超预算的 cue 独立成批 (不截断文本)。
    返回 [(batch_cues, context_dict)]: context 只有 before/after 各 1 条文本 (不进返回结果)。
    """
    if max_cues <= 0 or char_budget <= 0:
        raise ValueError("max_cues 与 char_budget 必须为正数")
    batches = []
    current, size = [], 0
    for cue in cues:
        text_len = len(cue.text)
        fits = (not current) or (len(current) < max_cues and size + text_len <= char_budget)
        if fits:
            current.append(cue)
            size += text_len
            continue
        batches.append(current)
        current, size = [cue], text_len
    if current:
        batches.append(current)

    result = []
    for i, batch in enumerate(batches):
        context = {}
        if i > 0:
            context["before"] = batches[i - 1][-1].text
        if i < len(batches) - 1:
            context["after"] = batches[i + 1][0].text
        result.append((batch, context))
    return result
