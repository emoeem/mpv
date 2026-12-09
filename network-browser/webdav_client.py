#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WebDAV 只读客户端 (路线图 Phase 7)。

设计约束 (路线图 11.4):
- TLS 证书校验默认开启 (--no-verify-tls 必须显式给出, 对应上游 ftp-browser -k 的反面);
- 凭据经 Authorization: Basic 头发送, 绝不进 URL/日志/stdout 明文
  (CLI 输出 auth 头仅供 mpv 按文件 options 传递, 不打印密码本体);
- 跨主机重定向一律拒绝 (防止 Authorization 头泄露到其他域);
- 路径 URL 编码完整处理 (中文/空格/特殊字符);
- 只读: PROPFIND/HEAD/GET, 不写服务器; 只访问用户配置的服务器, 不扫描。

stdout 协议: {entries:[{name,path,is_dir,size,mtime}], auth:"Basic ..."} 或
{exists: bool, auth:...}; 错误 ERROR <原因> (exit 1)。
"""

import argparse
import base64
import json
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import PurePosixPath
from urllib.parse import quote, unquote, urlsplit

PROPFIND_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<d:propfind xmlns:d="DAV:"><d:prop>'
    '<d:displayname/><d:resourcetype/><d:getcontentlength/>'
    '<d:getlastmodified/>'
    '</d:prop></d:propfind>'
)


class WebDAVError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class _NoCrossHostRedirect(urllib.request.HTTPRedirectHandler):
    """携带凭据的请求拒绝跨主机重定向 (路线图 11.4)。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old_host = urlsplit(req.full_url).hostname
        new_host = urlsplit(newurl).hostname
        if old_host != new_host:
            raise WebDAVError(
                "拒绝跨主机重定向 (%s -> %s): Authorization 头不得发往其他域"
                % (old_host, new_host))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def local_path(base_url, href):
    """把响应里的 href (可能是绝对 URL 或相对路径) 归一为服务器上的逻辑路径。"""
    if href.lower().startswith(("http://", "https://")):
        base_parts = urlsplit(base_url)
        href_parts = urlsplit(href)
        if (href_parts.hostname, href_parts.port) != (base_parts.hostname, base_parts.port):
            raise WebDAVError("响应 href 与请求主机不一致: %s" % href)
        path = href_parts.path
    else:
        path = href
    return unquote(path)


def parse_propfind(xml_text, base_url, self_path):
    """解析 207 multistatus; 返回除 self 以外的条目列表。"""
    entries = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise WebDAVError("PROPFIND 响应不是合法 XML: %s" % exc) from exc
    self_norm = "/" + PurePosixPath(self_path.lstrip("/")).as_posix().rstrip("/")
    for response in root.iter():
        if not response.tag.endswith("}response") and response.tag != "response":
            continue
        href = None
        is_dir = False
        size = None
        mtime = None
        displayname = None
        for child in response.iter():
            tag = child.tag.split("}")[-1].lower()
            if tag == "href" and href is None:
                href = (child.text or "").strip()
            elif tag == "resourcetype":
                is_dir = any(g.tag.endswith("}collection") or g.tag == "collection"
                             for g in child.iter())
            elif tag == "getcontentlength" and child.text:
                try:
                    size = int(child.text)
                except ValueError:
                    size = None
            elif tag == "getlastmodified" and child.text:
                mtime = child.text.strip()
            elif tag == "displayname" and child.text:
                displayname = child.text.strip()
        if not href:
            continue
        path = local_path(base_url, href)
        norm = "/" + PurePosixPath(path.lstrip("/")).as_posix().rstrip("/")
        if norm == self_norm or norm.rstrip("/") == self_norm.rstrip("/"):
            continue  # 自身条目
        name = displayname or PurePosixPath(path.rstrip("/")).name or "/"
        if mtime:
            try:
                mtime = parsedate_to_datetime(mtime).isoformat(timespec="seconds")
            except (ValueError, TypeError):
                pass
        entries.append({"name": name, "path": norm, "is_dir": is_dir,
                        "size": size, "mtime": mtime})
    entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))
    return entries


class WebDAVClient:
    def __init__(self, base_url, user="", password="", verify_tls=True, timeout=20.0):
        self.base_url = base_url.rstrip("/")
        if not self.base_url.lower().startswith(("http://", "https://")):
            raise WebDAVError("服务器地址仅支持 http/https")
        self.user = user or ""
        self.password = password or ""
        self.timeout = float(timeout)
        handlers = [_NoCrossHostRedirect()]
        if not verify_tls:
            import ssl
            ctx = ssl._create_unverified_context()  # noqa: SLF001 显式 opt-out
            handlers.append(urllib.request.HTTPSHandler(context=ctx))
        self.opener = urllib.request.build_opener(*handlers)
        self.auth_header = ""
        if self.user or self.password:
            raw = ("%s:%s" % (self.user, self.password)).encode("utf-8")
            self.auth_header = "Basic " + base64.b64encode(raw).decode("ascii")

    def _url(self, path):
        # 逻辑路径 -> 合法 URL (保留 /, 其余编码)
        return self.base_url + quote(path, safe="/")

    def request(self, method, path, body=None, depth=None):
        req = urllib.request.Request(self._url(path), data=body, method=method)
        if self.auth_header:
            req.add_header("Authorization", self.auth_header)
        if depth is not None:
            req.add_header("Depth", depth)
        req.add_header("User-Agent", "mpv-emo-webdav/1")
        try:
            resp = self.opener.open(req, timeout=self.timeout)
            data = resp.read()
            resp.close()
            return data
        except urllib.error.HTTPError as exc:
            try:
                exc.read()
                exc.close()
            except OSError:
                pass
            raise WebDAVError("HTTP %d %s" % (exc.code, exc.reason), status=exc.code) from exc
        except urllib.error.URLError as exc:
            raise WebDAVError("连接失败/超时: %s" % exc.reason) from exc
        except OSError as exc:
            raise WebDAVError("网络错误: %s" % exc) from exc

    def list(self, path="/"):
        data = self.request("PROPFIND", path, body=PROPFIND_BODY.encode("utf-8"),
                            depth="1")
        # self 条目比对必须用完整请求路径 (base_url 可能带子路径), 且与 href 同为
        # 解码后的逻辑路径 (self._url 里做过 quote)
        from urllib.parse import urlsplit as _urlsplit, unquote as _unquote
        full_path = _unquote(_urlsplit(self._url(path)).path)
        return parse_propfind(data.decode("utf-8", "replace"), self.base_url, full_path)

    def exists(self, path):
        try:
            self.request("HEAD", path)
            return True
        except WebDAVError as exc:
            if exc.status == 404:
                return False
            raise


def read_credentials(path):
    """凭据文件: 第一行 user:password (files/ 下, 已 gitignore)。返回 (user, pass)。"""
    from pathlib import Path as _P
    p = _P(path)
    if not p.is_file():
        return "", ""
    first = p.read_text(encoding="utf-8-sig").strip().splitlines()
    if not first or not first[0].strip():
        return "", ""
    user, _, password = first[0].partition(":")
    return user.strip(), password.strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description="WebDAV 只读客户端")
    parser.add_argument("command", choices=["list", "head"])
    parser.add_argument("--url", required=True, help="服务器 Base URL (http/https)")
    parser.add_argument("--path", default="/", help="服务器上的逻辑路径")
    parser.add_argument("--credentials-file", default="",
                        help="凭据文件 (第一行 user:password, 绝不回显)")
    parser.add_argument("--no-verify-tls", action="store_true",
                        help="跳过 TLS 校验 (默认开启校验; 仅显式诊断时使用)")
    args = parser.parse_args(argv)

    out = sys.stdout
    def emit(line):
        out.write(line + "\n")
        out.flush()

    user, password = read_credentials(args.credentials_file) if args.credentials_file else ("", "")
    try:
        client = WebDAVClient(args.url, user=user, password=password,
                              verify_tls=not args.no_verify_tls)
        if args.command == "list":
            entries = client.list(args.path)
            emit(json.dumps({"entries": entries, "auth": client.auth_header,
                             "count": len(entries)}, ensure_ascii=False))
        else:
            emit(json.dumps({"exists": client.exists(args.path),
                             "auth": client.auth_header}, ensure_ascii=False))
        return 0
    except WebDAVError as exc:
        emit("ERROR %s" % exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
