# -*- coding: utf-8 -*-
"""SRT / ASS 字幕解析与写回。

设计约束 (路线图 8.4):
- 时间戳、序号、事件顺序、样式区、非对白事件一律不动。
- 翻译单位是 Cue(id, text); 写回时按 id 精确替换文本字段。
- 不覆盖原文件: 写回一律生成新文件名 (由调用方决定目标路径)。
- 换行风格 (CRLF/LF) 与 BOM 按原样保留。
"""

import re
from dataclasses import dataclass


@dataclass
class Cue:
    id: int
    text: str


class ParseError(Exception):
    pass


def detect_newline(text):
    return "\r\n" if "\r\n" in text else "\n"


def strip_bom(text):
    return text[1:] if text.startswith("\ufeff") else text


# ---------------------------------------------------------------- SRT

_SRT_TIME = re.compile(
    r"^\s*(\d{1,3}:\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*(\d{1,3}:\d{2}:\d{2}[,.]\d{1,3})"
)


class SrtDocument:
    """SRT 块列表: 每块 = 序号行 + 时间轴行 + 文本行。文本行可安全替换。

    blocks 由 parse_srt 构造 (含 _join_text); cues 只收含文本的块。
    """

    blocks = ()
    newline = "\n"
    cues = ()

    def render(self, translated=None):
        by_id = {c.id: c.text for c in (translated or [])}
        out = []
        for b in self.blocks:
            out.append(b["index_line"])
            out.append(b["timing_line"])
            if b["has_text"]:
                text = by_id.get(b["id"], b["_join_text"])
                out.extend(text.split("\n"))
            out.append("")  # SRT 块间空行分隔
        return self.newline.join(out) + self.newline


def parse_srt(text):
    """按空行分块的经典 SRT 解析 (容错: 无序号行 / 无结尾空行)。"""
    text = strip_bom(text)
    newline = detect_newline(text)
    lines = text.split(newline)
    blocks = []
    current = None
    next_id = 1
    for line in lines:
        if current is None:
            if line.strip() == "":
                continue
            if _SRT_TIME.match(line):
                current = {"index_line": "", "timing_line": line, "text_lines": [],
                           "id": next_id, "has_text": False}
            else:
                current = {"index_line": line, "timing_line": "", "text_lines": [],
                           "id": next_id, "has_text": False}
            next_id += 1  # 块创建即分配 id, 两种开头分支一致
            continue
        if line.strip() == "":
            if current["timing_line"]:
                blocks.append(_finish_block(current))
            current = None
            continue
        if _SRT_TIME.match(line) and not current["timing_line"]:
            current["timing_line"] = line
            continue
        if current["timing_line"]:
            current["text_lines"].append(line)
            current["has_text"] = True
        else:
            current["index_line"] = current["index_line"] or line
    if current is not None and current["timing_line"]:
        blocks.append(_finish_block(current))
    if not blocks:
        raise ParseError("SRT 解析失败: 未找到任何时间轴块")
    doc = SrtDocument.__new__(SrtDocument)
    doc.blocks = blocks
    doc.newline = newline
    doc.cues = [Cue(b["id"], "\n".join(b["text_lines"])) for b in blocks if b["has_text"]]
    return doc


def _finish_block(current):
    current["_join_text"] = "\n".join(current["text_lines"])
    return current


# ---------------------------------------------------------------- ASS

_ASS_EVENT_RE = re.compile(r"^Dialogue:\s?(.*)$")
_ASS_TAGS_RE = re.compile(r"\{[^}]*\}")
_ASS_BR_RE = re.compile(r"\\[Nn]")
_DRAW_RE = re.compile(r"\{\\p[^}]*\}")


class AssDocument:
    """ASS 文档: 只改写 Dialogue 行的第 10 字段 (text), 其余逐字保留。

    cues 只收结构完好且值得翻译的行; 结构异常 / 纯标签 / 绘图行原样保留。
    """

    def __init__(self, lines, dialogue_indexes, valid_indexes, field_texts,
                 prefixes, newline, has_events):
        self.lines = lines
        self.dialogue_indexes = dialogue_indexes
        self.valid_indexes = valid_indexes
        self.field_texts = field_texts  # {line_index: text_field}
        self.prefixes = prefixes        # {line_index: '0,0:00:01.00,...,' 前 9 字段串}
        self.newline = newline
        self.has_events = has_events
        self.cues = [Cue(i, field_texts[i]) for i in dialogue_indexes
                     if i in valid_indexes
                     and _translateable(field_texts[i])
                     and not _is_drawing(field_texts[i])]

    def render(self, translated=None):
        by_id = {c.id: c.text for c in (translated or [])}
        out = list(self.lines)
        for idx in self.dialogue_indexes:
            if idx in by_id:
                out[idx] = "Dialogue: " + self.prefixes[idx] + by_id[idx]
        return self.newline.join(out) + self.newline


def _translateable(text_field):
    """空白行 / 纯标签行 / 纯硬空格行不进入翻译队列。"""
    stripped = _ASS_TAGS_RE.sub("", text_field)
    stripped = _ASS_BR_RE.sub("", stripped)
    stripped = stripped.replace("\\h", "")
    return stripped.strip() != ""


def _is_drawing(text_field):
    return bool(_DRAW_RE.search(text_field))


def parse_ass(text):
    text = strip_bom(text)
    newline = detect_newline(text)
    lines = text.split(newline)
    dialogue_indexes, valid_indexes, field_texts, prefixes = [], set(), {}, {}
    has_events = any(line.strip().lower() == "[events]" for line in lines)
    if not has_events:
        raise ParseError("ASS 解析失败: 缺少 [Events] 段")
    for i, line in enumerate(lines):
        m = _ASS_EVENT_RE.match(line)
        if not m:
            continue
        field_text = m.group(1)
        dialogue_indexes.append(i)
        # text 字段 = 第 10 字段起 (前面 9 个逗号分隔字段)
        parts = field_text.split(",", 9)
        if len(parts) < 10:
            field_texts[i] = field_text  # 结构异常的行原样保留, 不翻译
            prefixes[i] = ""
            continue
        field_texts[i] = parts[9]
        prefixes[i] = ",".join(parts[:9]) + ","
        valid_indexes.add(i)
    if not dialogue_indexes:
        raise ParseError("ASS 解析失败: 无 Dialogue 行")
    return AssDocument(lines, dialogue_indexes, valid_indexes, field_texts,
                       prefixes, newline, has_events)


# ---------------------------------------------------------------- VTT

_VTT_TIME = re.compile(
    r"^\s*(?:(\d{1,3}):)?(\d{1,2}):(\d{2})[.,](\d{3})\s*-->\s*"
    r"(?:(\d{1,3}):)?(\d{1,2}):(\d{2})[.,](\d{3})([^\S\n].*)?$"
)
_VTT_CUE_TEXT_RE = re.compile(r"<[^>]+>")


class VttDocument:
    """WebVTT: 按空行分块, WEBVTT 头/NOTE/STYLE/REGION 块逐字保留, 只替换 cue 文本。

    cue 块 = {'kind':'cue', 'pre':[id 行...], 'timing': 时序行, 'text_lines':[...], 'id': int}
    其余块 = {'kind': 'raw', 'lines': [...]}
    """

    blocks = ()
    newline = "\n"
    cues = ()

    def render(self, translated=None):
        by_id = {c.id: c.text for c in (translated or [])}
        out = []
        for b in self.blocks:
            if b.get("kind") == "cue":
                out.extend(b.get("pre", []))
                out.append(b["timing"])
                text = by_id.get(b["id"], "\n".join(b["text_lines"]))
                out.extend(text.split("\n"))
            else:
                out.extend(b["lines"])
            out.append("")  # 块间空行
        return self.newline.join(out) + self.newline


def _vtt_is_timestamp(line):
    return bool(_VTT_TIME.match(line))


def parse_vtt(text):
    text = strip_bom(text)
    newline = detect_newline(text)
    lines = text.split(newline)
    if not text.lstrip().lower().startswith("webvtt"):
        raise ParseError("VTT 解析失败: 缺少 WEBVTT 头")
    # 按空行分块
    raw_blocks, current = [], []
    for line in lines:
        if line.strip() == "":
            if current:
                raw_blocks.append(current)
                current = []
            continue
        current.append(line)
    if current:
        raw_blocks.append(current)

    blocks, next_id = [], 1
    for block_lines in raw_blocks:
        first = block_lines[0].strip().lower()
        timing_index = None
        for i, line in enumerate(block_lines):
            if _vtt_is_timestamp(line):
                timing_index = i
                break
        if timing_index is None:
            blocks.append({"kind": "raw", "lines": block_lines})
            continue
        pre = block_lines[:timing_index]
        timing = block_lines[timing_index]
        text_lines = block_lines[timing_index + 1:]
        if not text_lines:
            blocks.append({"kind": "raw", "lines": block_lines})
            continue
        blocks.append({"kind": "cue", "pre": pre, "timing": timing,
                       "text_lines": text_lines, "id": next_id})
        next_id += 1
    if not any(b.get("kind") == "cue" for b in blocks):
        raise ParseError("VTT 解析失败: 未找到任何带文本的 cue")
    doc = VttDocument.__new__(VttDocument)
    doc.blocks = blocks
    doc.newline = newline
    doc.cues = [Cue(b["id"], "\n".join(b["text_lines"]))
                for b in blocks if b.get("kind") == "cue"]
    return doc


def parse_file(path):
    """按内容识别格式。encoding: utf-8(-sig) 优先, 失败回退 utf-16 再 latin-1。"""
    with open(path, "rb") as handle:
        raw = handle.read()
    for enc in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except (UnicodeDecodeError, UnicodeError):
            continue
    else:
        raise ParseError("无法解码字幕文件: %s" % path)
    head = text.lstrip("\ufeff").lstrip()[:2048].lower()
    if head.startswith("webvtt"):
        return parse_vtt(text)
    if "[script info]" in head or "[events]" in head or "dialogue:" in head:
        return parse_ass(text)
    return parse_srt(text)


def suffix_for(path):
    return path.suffix.lower().lstrip(".") or "srt"
