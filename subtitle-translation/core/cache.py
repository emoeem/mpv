# -*- coding: utf-8 -*-
"""SQLite 逐 cue 缓存。

缓存键: sha256(provider|model|src_lang|dst_lang|prompt_version|source_text)。
命中即不产生 API 请求 (路线图 8.5/8.7: 重复任务不重复扣费)。
"""

import hashlib
import sqlite3
from pathlib import Path

_SCHEMA_VERSION = 1


class TranslationCache:
    """逐 cue 翻译缓存, 带 LRU 式容量上限 (路线图 14.2: 缓存必须有容量上限)。

    淘汰按 created_at 最旧优先, 上限默认 200_000 条 (约 60MB 文本量级);
    可用 max_entries=0 表示不限制。
    """

    DEFAULT_MAX_ENTRIES = 200_000

    def __init__(self, path, max_entries=None):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.max_entries = (
            self.DEFAULT_MAX_ENTRIES if max_entries is None else int(max_entries)
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS cache ("
            " key TEXT PRIMARY KEY,"
            " text TEXT NOT NULL,"
            " created_at TEXT DEFAULT (datetime('now')))"
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)"
        )
        self.conn.execute(
            "INSERT OR IGNORE INTO meta (k, v) VALUES ('schema_version', ?)",
            (str(_SCHEMA_VERSION),),
        )
        self.conn.commit()

    def make_key(self, provider, model, src_lang, dst_lang, prompt_version, source_text):
        raw = "|".join((
            str(provider), str(model), str(src_lang), str(dst_lang),
            str(prompt_version), source_text,
        ))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def lookup_many(self, keys):
        """返回 {key: text}; 只命中存在的键。"""
        found = {}
        keys = list(keys)
        for i in range(0, len(keys), 500):
            part = keys[i:i + 500]
            placeholders = ",".join("?" * len(part))
            rows = self.conn.execute(
                "SELECT key, text FROM cache WHERE key IN (%s)" % placeholders, part
            ).fetchall()
            found.update(dict(rows))
        return found

    def store_many(self, pairs):
        self.conn.executemany(
            "INSERT OR REPLACE INTO cache (key, text) VALUES (?, ?)",
            list(pairs.items()),
        )
        self.conn.commit()
        self._prune()

    def _prune(self):
        """超出容量上限时按 created_at 最旧优先淘汰 (同批写入视为同龄)。"""
        if self.max_entries <= 0:
            return
        count = self.conn.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
        overflow = count - self.max_entries
        if overflow <= 0:
            return
        self.conn.execute(
            "DELETE FROM cache WHERE key IN ("
            " SELECT key FROM cache ORDER BY created_at ASC, key ASC LIMIT ?)",
            (overflow,),
        )
        self.conn.commit()

    def size(self):
        return self.conn.execute("SELECT COUNT(*) FROM cache").fetchone()[0]

    def close(self):
        self.conn.close()
