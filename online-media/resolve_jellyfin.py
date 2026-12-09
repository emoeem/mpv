#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Jellyfin 只读 resolver (路线图 Phase 8 第一/二阶段: 连接检索 + 播放接入)。

设计约束 (路线图 12.1):
- Token 经 X-Emby-Token 请求头发送, 绝不进 URL/日志/stdout 明文
  (stream 子命令输出 auth 头仅供 mpv 按文件 options 传递);
- Direct Play 优先: /Videos/{id}/stream?static=true 原样直出, 转码交由服务器
  决策不在客户端发起 (路线图 12.1 第二阶段);
- 只访问用户配置的服务器; 只读 (进度回报单独子命令, 由 Lua 显式调用);
- 服务器离线/Token 失效/条目缺失 → 结构化错误, 不崩溃。

stdout: JSON (libraries/items/episodes/stream) 或 ERROR <原因> (exit 1)。
"""

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MEDIA_ITEM_TYPES = "Movie,Series,Episode,MusicVideo,MusicAlbum,Audio,Video"
AUDIENCE_RATING_FIELDS = "ProductionYear,Container,MediaSources"


class JellyfinError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def read_token(path):
    p = Path(path)
    if not p.is_file():
        raise JellyfinError("Token 文件不存在: %s (第一行粘贴 Jellyfin 访问令牌)" % p)
    token = p.read_text(encoding="utf-8-sig").strip().splitlines()
    token = token[0].strip() if token else ""
    if not token:
        raise JellyfinError("Token 文件为空: %s" % p)
    return token


def validate_server(url):
    url = (url or "").rstrip("/")
    if not url.lower().startswith(("http://", "https://")):
        raise JellyfinError("服务器地址仅支持 http/https")
    return url


class JellyfinClient:
    def __init__(self, base_url, token, timeout=15.0):
        self.base_url = validate_server(base_url)
        self.token = token
        self.timeout = float(timeout)

    def request(self, api_path, params=None, method="GET", body=None):
        query = ""
        if params:
            query = "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v})
        url = self.base_url + api_path + query
        req = urllib.request.Request(url, method=method)
        req.add_header("X-Emby-Token", self.token)
        req.add_header("Accept", "application/json")
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, data=data, timeout=self.timeout) as resp:
                payload = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            try:
                exc.read()
                exc.close()
            except OSError:
                pass
            if exc.code == 401:
                raise JellyfinError("Token 无效或已过期 (HTTP 401)", status=401) from exc
            raise JellyfinError("HTTP %d %s" % (exc.code, exc.reason), status=exc.code) from exc
        except urllib.error.URLError as exc:
            raise JellyfinError("服务器连接失败: %s" % exc.reason) from exc
        except OSError as exc:
            raise JellyfinError("网络错误: %s" % exc) from exc
        if not payload:
            return None
        try:
            return json.loads(payload)
        except ValueError as exc:
            raise JellyfinError("响应不是合法 JSON") from exc

    def user_id(self):
        me = self.request("/Users/Me")
        if not isinstance(me, dict) or not me.get("Id"):
            raise JellyfinError("无法确认用户 (Token 有效但响应异常)")
        return me["Id"]

    def libraries(self):
        uid = self.user_id()
        views = self.request("/Users/%s/Views" % uid)
        out = []
        for item in (views or {}).get("Items") or []:
            out.append({
                "id": item.get("Id", ""),
                "name": item.get("Name", ""),
                "type": item.get("CollectionType") or item.get("Type", ""),
            })
        return out

    def items(self, library_id, search=None, limit=100):
        uid = self.user_id()
        params = {
            "ParentId": library_id,
            "Recursive": "true",
            "IncludeItemTypes": MEDIA_ITEM_TYPES,
            "SortBy": "SortName",
            "Fields": AUDIENCE_RATING_FIELDS,
            "Limit": str(max(1, min(int(limit), 500))),
        }
        if search:
            params["SearchTerm"] = search
        payload = self.request("/Users/%s/Items" % uid, params=params)
        out = []
        for item in (payload or {}).get("Items") or []:
            out.append({
                "id": item.get("Id", ""),
                "name": item.get("Name", ""),
                "type": item.get("Type", ""),
                "year": item.get("ProductionYear"),
                "is_folder": item.get("IsFolder", False),
                "container": self._container(item),
            })
        return out

    def _container(self, item):
        sources = item.get("MediaSources") or []
        if sources and sources[0].get("Container"):
            return sources[0]["Container"]
        return item.get("Container") or ""

    def episodes(self, series_id):
        uid = self.user_id()
        params = {
            "Fields": AUDIENCE_RATING_FIELDS,
            "SortBy": "ParentIndexNumber,IndexNumber",
        }
        payload = self.request("/Shows/%s/Episodes" % series_id, params=params)
        out = []
        for item in (payload or {}).get("Items") or []:
            label = item.get("Name", "")
            season = item.get("ParentIndexNumber")
            index = item.get("IndexNumber")
            prefix = ""
            if season is not None and index is not None:
                prefix = "S%02dE%02d · " % (season, index)
            out.append({
                "id": item.get("Id", ""),
                "name": prefix + label,
                "type": item.get("Type", ""),
                "year": item.get("ProductionYear"),
                "is_folder": False,
                "container": self._container(item),
            })
        return out

    def stream(self, item_id):
        item = self.request("/Users/%s/Items/%s" % (self.user_id(), item_id),
                            params={"Fields": AUDIENCE_RATING_FIELDS})
        if not isinstance(item, dict) or not item.get("Id"):
            raise JellyfinError("条目不存在或无权访问")
        kind = "audio" if item.get("Type") in ("Audio", "MusicAlbum") else "video"
        api = "/Audio/%s/stream" % item_id if kind == "audio" else "/Videos/%s/stream" % item_id
        stream_url = self.base_url + api + "?static=true"
        return {
            "url": stream_url,
            "auth_header": "X-Emby-Token: " + self.token,
            "name": item.get("Name", ""),
            "container": self._container(item),
            "kind": kind,
        }

    def report_progress(self, item_id, position_seconds, event="timeupdate"):
        ticks = max(0, int(position_seconds * 10_000_000))
        self.request("/Sessions/Playing/Progress", method="POST", body={
            "ItemId": item_id, "PositionTicks": ticks, "EventName": event,
        })

    def login(self, username, password):
        """用户名/密码换 AccessToken (POST /Users/AuthenticateByName)。

        密码只经 POST body 发送 (https 下加密), 绝不进 URL/日志/stdout;
        返回的 AccessToken 供 Lua 写入凭据文件 (files/ 已 gitignore)。
        """
        if not username:
            raise JellyfinError("用户名不能为空")
        try:
            payload = self.request("/Users/AuthenticateByName", method="POST", body={
                "Username": username, "Psw": password,
            })
        except JellyfinError as exc:
            if getattr(exc, "status", None) == 401:
                raise JellyfinError("用户名或密码错误") from exc
            raise
        token = (payload or {}).get("AccessToken") or ""
        user = (payload or {}).get("User") or {}
        if not token:
            raise JellyfinError("登录成功但服务器未返回令牌")
        return {
            "token": token,
            "user_id": user.get("Id", ""),
            "user_name": user.get("Name", username),
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Jellyfin 只读 resolver")
    parser.add_argument("command",
                        choices=["libraries", "items", "episodes", "stream", "progress", "login"])
    parser.add_argument("--username", default="", help="用户名 (login)")
    parser.add_argument("--password", default="", help="密码 (login; 只经 POST body, 不回显)")
    parser.add_argument("--url", required=True, help="Jellyfin 服务器 Base URL")
    parser.add_argument("--token-file", required=True,
                        help="Token 文件 (第一行, 绝不回显)")
    parser.add_argument("--library", default="", help="媒体库 Id (items)")
    parser.add_argument("--series", default="", help="剧集 Id (episodes)")
    parser.add_argument("--item", default="", help="条目 Id (stream/progress)")
    parser.add_argument("--search", default="", help="搜索词 (items)")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--position", type=float, default=0.0, help="进度秒 (progress)")
    args = parser.parse_args(argv)

    out = sys.stdout
    def emit(line):
        out.write(line + "\n")
        out.flush()

    try:
        if args.command == "login":
            # 登录流不需要已有 token; 用户名/密码仅经 POST body 发送
            client = JellyfinClient(args.url, "pre-login")
            emit(json.dumps(client.login(args.username, args.password), ensure_ascii=False))
            return 0
        client = JellyfinClient(args.url, read_token(args.token_file))
        if args.command == "libraries":
            emit(json.dumps({"libraries": client.libraries()}, ensure_ascii=False))
        elif args.command == "items":
            emit(json.dumps({"items": client.items(args.library, search=args.search,
                                                   limit=args.limit)},
                            ensure_ascii=False))
        elif args.command == "episodes":
            emit(json.dumps({"items": client.episodes(args.series)}, ensure_ascii=False))
        elif args.command == "stream":
            emit(json.dumps(client.stream(args.item), ensure_ascii=False))
        elif args.command == "progress":
            client.report_progress(args.item, args.position)
            emit(json.dumps({"ok": True}))
        return 0
    except JellyfinError as exc:
        emit("ERROR %s" % exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
