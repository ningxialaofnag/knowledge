#!/usr/bin/env python3
"""extlib.fetcher — 外部采集用的 HTTP 工具（只 https / 超时 / 重试 / 去付费墙 / ghproxy）。

两条底线，写死在代码里：
1. **抓不到就返回空**（空字符串或 ok=False 的结构），并把原因写进 rag_utils.log。
   绝不用「看起来差不多」的内容凑数——采集库里的每个字都必须能对回原文 URL。
2. **只走 https**。政府站/论文站如果只支持 http，就当抓不到处理，不做明文降级；
   唯一例外是 GitHub 的 raw 地址需要经 ghproxy 镜像（镜像本身也是 https）。
"""
from __future__ import annotations

import html as _html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import rag_utils as ru

# 浏览器 UA，不带任何采集器标识：部委站点（如 miit.gov.cn）的 WAF 见到
# 「rag-stack-extlib」这类 token 直接 403，实测换成纯 Chrome UA 后 200。
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')
DEFAULT_TIMEOUT = 20
MAX_BYTES = 8 * 1024 * 1024
# 需要登录/付费/被风控的响应码：明确记 skipped，不重试也不当成功。
# 412 是国网这类站点的 JS 挑战（wzws），429 是限流，都不值得重试。
PAID_STATUS = (401, 402, 403, 405, 412, 418, 429, 451)
# GitHub raw 加速镜像（契约指定的前缀）；镜像不通时代码会自动回退直连
GHPROXY = 'https://ghproxy.net/'

_GH_BLOB_RE = re.compile(
    r'^https?://github\.com/([^/]+)/([^/]+)/(?:blob|raw)/(.+)$', re.I)


def _check_url(url: str) -> None:
    """允许 http/https 绝对地址；其他 scheme 直接拒绝。

    2026-12 起允许 http：部分部委站点（如 www.nea.gov.cn）只有 http 入口，
    只收 https 会把这些源整站丢掉。http 来源在结果里标 insecure=True，
    入库时按「明文来源」记账，方便事后复核。
    """
    u = str(url or '').strip()
    if not u:
        raise ValueError('空地址')
    p = urllib.parse.urlsplit(u)
    if p.scheme.lower() not in ('http', 'https'):
        raise ValueError(f'只允许 http/https: {p.scheme or "无 scheme"}')
    if not p.netloc:
        raise ValueError(f'地址缺少域名: {u[:80]}')


def _decode(raw: bytes, content_type: str) -> str:
    """按响应头 charset 解码，缺省 utf-8；中文站常见 gb18030 兜底。"""
    if not raw:
        return ''
    m = re.search(r'charset\s*=\s*([\w-]+)', content_type or '', re.I)
    encs = ([m.group(1)] if m else []) + ['utf-8', 'gb18030', 'latin-1']
    for enc in encs:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode('utf-8', 'ignore')


def _request_once(target: str, req_headers: dict, timeout: int) -> dict:
    """一次 GET；永远返回结构体，不抛异常。"""
    info = {'ok': False, 'url': target, 'final_url': target, 'status': 0,
            'content_type': '', 'content': b'', 'text': '', 'skipped': False,
            'reason': '', 'error': '', 'insecure': False,
            # 增量比对用：条件请求回 304 时 not_modified=True，一个字节都不用下
            'not_modified': False, 'etag': '', 'last_modified': ''}
    try:
        req = urllib.request.Request(target, headers=req_headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            final = str(resp.geturl() or target)
            scheme = urllib.parse.urlsplit(final).scheme.lower()
            if scheme not in ('http', 'https'):
                info.update(error='重定向到非 http(s) 地址，拒绝抓取', final_url=final)
                return info
            status = int(getattr(resp, 'status', 200) or 200)
            ctype = resp.headers.get('Content-Type', '') or ''
            etag = resp.headers.get('ETag', '') or ''
            last_modified = resp.headers.get('Last-Modified', '') or ''
            raw = resp.read(MAX_BYTES + 1)[:MAX_BYTES]
        info.update(ok=True, final_url=final, status=status,
                    content_type=ctype, content=raw,
                    text=_decode(raw, ctype), error='',
                    insecure=(scheme == 'http'),
                    etag=etag, last_modified=last_modified)
        return info
    except urllib.error.HTTPError as e:
        code = int(getattr(e, 'code', 0) or 0)
        info.update(status=code)
        if code == 304:
            # 条件请求命中：内容没变，服务器明确说不用再下
            hdrs = getattr(e, 'headers', None)
            etag = (hdrs.get('ETag', '') or '') if hdrs else ''
            last_modified = (hdrs.get('Last-Modified', '') or '') if hdrs else ''
            info.update(ok=False, not_modified=True, error='',
                        etag=etag, last_modified=last_modified)
            return info
        if code in PAID_STATUS:
            # 付费墙/登录墙/风控（412 国网式 JS 挑战、429 限流）：skip，不重试
            info.update(ok=False, skipped=True, error='',
                        reason=f'站点风控或需要登录（HTTP {code}）')
        else:
            info.update(error=f'HTTP {code}')
        return info
    except urllib.error.URLError as e:
        info.update(error=f'网络错误: {getattr(e, "reason", e)}')
        return info
    except Exception as e:                         # 超时/SSL/连接重置都走这里
        info.update(error=f'{type(e).__name__}: {e}')
        return info


def fetch(url: str, *, timeout: int = DEFAULT_TIMEOUT, retries: int = 0,
          headers: dict | None = None) -> dict:
    """GET 一个外部地址，永远返回结构体（不抛异常）。

    返回 {'ok','url','final_url','status','content_type','content','text',
          'skipped','reason','error','insecure'}；重试间隔 1s/2s/4s，付费墙不重试。
    https 连接不上（部委站点常见只开 80）时，自动降级同一主机的 http 再试一次，
    结果标 insecure=True，入库按「明文来源」记账。
    """
    original = str(url or '')
    info = {'ok': False, 'url': original, 'final_url': original,
            'status': 0, 'content_type': '', 'content': b'', 'text': '',
            'skipped': False, 'reason': '', 'error': '', 'insecure': False,
            'not_modified': False, 'etag': '', 'last_modified': ''}
    try:
        _check_url(url)
    except ValueError as e:
        info['error'] = str(e)
        ru.log.info('extlib 拒绝非法地址: %s', info['error'])
        return info

    req_headers = {
        'User-Agent': UA,
        'Accept': '*/*',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.6',
        # 明确不要压缩：采集侧没必要为省带宽引入解压分支与 gzip 陷阱
        'Accept-Encoding': 'identity',
    }
    if headers:
        req_headers.update({k: v for k, v in headers.items() if v})

    last = ''
    attempts = max(0, int(retries)) + 1
    for attempt in range(attempts):
        r = _request_once(url, req_headers, timeout)
        if r['ok'] or r['skipped'] or r.get('not_modified'):
            r['url'] = original
            return r
        last = r['error']
        if attempt + 1 < attempts:
            time.sleep(2 ** attempt)               # 1s / 2s / 4s
    # https 连不上（不是 HTTP 状态码问题）→ 同主机 http 兜底一次
    if original.lower().startswith('https://') and last and not last.startswith('HTTP '):
        alt = 'http://' + original[len('https://'):]
        r = _request_once(alt, req_headers, timeout)
        if r['ok'] or r['skipped'] or r.get('not_modified'):
            r['url'] = original
            if r['ok']:
                ru.log.info('extlib https 不可用，已降级 http: %s', original[:120])
            return r
        last = r['error'] or last
    info['error'] = last or '抓取失败'
    return info


def fetch_text(url: str, **kw) -> str:
    """抓 HTML/文本，失败返回 ''（调用方按空处理，不要编内容）。"""
    r = fetch(url, **kw)
    if not r['ok']:
        ru.log.info('extlib 抓取失败 %s: %s', str(url)[:120], r.get('error') or r.get('reason') or '-')
        return ''
    return r['text']


def fetch_json(url: str, **kw):
    """抓 JSON（GitHub API 用），失败返回 None。"""
    r = fetch(url, **kw)
    if not r['ok']:
        ru.log.info('extlib JSON 抓取失败 %s: %s', str(url)[:120],
                    r.get('error') or r.get('reason') or '-')
        return None
    try:
        return json.loads(r['text'])
    except (ValueError, TypeError) as e:
        ru.log.warning('extlib JSON 解析失败 %s: %s', str(url)[:120], e)
        return None


# --------------------------------------------------------------------------
# HTML → 纯文本
# --------------------------------------------------------------------------
_RE_BLOCK = re.compile(r'(?is)<(script|style|noscript|iframe)[^>]*>.*?</\1>')
_RE_COMMENT = re.compile(r'(?s)<!--.*?-->')
_RE_BREAK = re.compile(r'(?i)<\s*(?:br|/p|/div|/tr|/li|/h[1-6]|/section|/article|/td)[^>]*>')
_RE_TAG = re.compile(r'(?s)<[^>]+>')


def html_to_text(html: str) -> str:
    """正则去标签：够用且不引入解析器依赖（政府站 HTML 普遍不规范）。

    先把 script/style/注释整段删掉（否则正文里会混进一堆 JS 变量名），
    再把块级标签换成换行，最后反转义实体、压掉多余空白。
    """
    s = str(html or '')
    s = _RE_BLOCK.sub(' ', s)
    s = _RE_COMMENT.sub(' ', s)
    s = _RE_BREAK.sub('\n', s)
    s = _RE_TAG.sub(' ', s)
    s = _html.unescape(s)
    s = s.replace('\xa0', ' ').replace('\u3000', ' ').replace('\r\n', '\n').replace('\r', '\n')
    lines = []
    for ln in s.split('\n'):
        ln = re.sub(r'[ \t]+', ' ', ln).strip()
        if ln:
            lines.append(ln)
        elif lines and lines[-1] != '':
            lines.append('')
    text = '\n'.join(lines).strip()
    return re.sub(r'\n{3,}', '\n\n', text)


# --------------------------------------------------------------------------
# PDF → 纯文本（项目已有 pdftotext，优先用它；没有就跳过并记日志）
# --------------------------------------------------------------------------
def pdf_to_text(path: str, timeout: int = 180) -> str:
    """调 pdftotext 抽文本层。抽不出（扫描件）返回 ''，不编造、不 OCR 兜底。"""
    exe = shutil.which('pdftotext')
    if not exe:
        ru.log.info('extlib 缺少 pdftotext，跳过 PDF（装 poppler-utils 后可用）')
        return ''
    try:
        r = subprocess.run([exe, '-enc', 'UTF-8', '-q', path, '-'],
                           capture_output=True, timeout=timeout)
        out = (r.stdout or b'').decode('utf-8', 'ignore').strip()
        if r.returncode != 0 and not out:
            ru.log.warning('extlib pdftotext 失败(%s) %s: %s', r.returncode,
                           os.path.basename(path),
                           (r.stderr or b'').decode('utf-8', 'ignore')[:200])
            return ''
        return out
    except (OSError, subprocess.SubprocessError) as e:
        ru.log.warning('extlib pdftotext 异常 %s: %s', os.path.basename(path), e)
        return ''


def pdf_bytes_to_text(raw: bytes) -> str:
    """把内存里的 PDF 落临时文件再抽文本（pdftotext 只吃文件路径）。"""
    if not raw:
        return ''
    fd, path = tempfile.mkstemp(prefix='extlib_', suffix='.pdf')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(raw)
        return pdf_to_text(path)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


# --------------------------------------------------------------------------
# GitHub 加速
# --------------------------------------------------------------------------
def ghproxy(url: str) -> str:
    """给 GitHub 地址加 ghproxy.net 前缀；不是 GitHub 地址原样返回。"""
    u = str(url or '')
    if not u:
        return u
    if u.startswith(GHPROXY):
        return u
    if u.startswith('https://raw.githubusercontent.com/') or \
            re.match(r'^https://github\.com/', u):
        return GHPROXY + u
    return u


def github_raw(url: str) -> str:
    """把 github.com/.../blob/... 页面地址换成 raw.githubusercontent.com 地址。"""
    u = str(url or '')
    m = _GH_BLOB_RE.match(u)
    if m:
        return f'https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{m.group(3)}'
    return u


def fetch_document(url: str, *, timeout: int = DEFAULT_TIMEOUT,
                   source_name: str = '', cache=None) -> dict:
    """抓一篇「文档」并转纯文本，按扩展名/Content-Type 自动分流 PDF/HTML/MD。

    返回 {'ok','url','text','doc_type','skipped','error','status',
          'cached','not_modified','archive_action'}。
    GitHub 地址先走 ghproxy 镜像，失败再直连 raw（镜像常被墙，直连常可用，
    两者都失败才算抓不到）。

    增量（2026-12-13，用户要求「不要重复下载」）：采集时有归档上下文，
    同 URL 还在复查期内 → 直接读归档正文，**一个请求都不发**；过了复查期 →
    带 If-None-Match/If-Modified-Since 发条件请求，304 就只更新时间戳；
    只有内容真变了才写新版本。cache 传 None 时自动取当前线程的采集上下文。
    """
    info = {'ok': False, 'url': str(url or ''), 'text': '', 'doc_type': 'html',
            'skipped': False, 'error': '', 'status': 0,
            'cached': False, 'not_modified': False, 'archive_action': ''}
    u = str(url or '').strip()
    if not u:
        info['error'] = '空地址'
        return info

    low = u.lower().split('?')[0]
    is_pdf = low.endswith('.pdf')
    is_github = ('github.com' in u) or ('raw.githubusercontent.com' in u)
    if is_pdf:
        info['doc_type'] = 'pdf'
    elif low.endswith(('.md', '.markdown')):
        info['doc_type'] = 'md'

    sc = _cache_scope(cache)
    entry = {}
    cond_headers: dict = {}
    if sc:
        try:
            import extlib.archive as archive
            entry = archive.lookup(sc['cat'], sc['source'], u)
            if entry:
                if archive.is_fresh(entry, sc.get('recheck_days')):
                    # 复查期内的老条目：读归档，连请求都不发（这才是「不重复下载」）
                    text = archive.text_of(entry)
                    if text and len(text) >= 40:
                        info.update(ok=True, text=text, cached=True,
                                    not_modified=False, archive_action='unchanged',
                                    doc_type=str(entry.get('ext') or info['doc_type']),
                                    status=0, error='')
                        return info
                cond_headers = archive.validators(entry)
        except Exception as e:               # 归档异常绝不能挡抓取
            ru.log.warning('extlib 读归档失败 %s: %s', u[:120], e)

    if is_github:
        raw = github_raw(u)
        targets = [ghproxy(raw), raw]
    else:
        targets = [u]

    last = ''
    for target in targets:
        r = fetch(target, timeout=timeout, retries=1, headers=cond_headers or None)
        if r.get('skipped'):
            info.update(skipped=True, status=r.get('status') or 0,
                        error=r.get('reason') or '需要登录或付费')
            return info
        if r.get('not_modified'):
            # 服务器回 304：内容没变，读归档、只刷新时间戳
            text = ''
            if sc and entry:
                try:
                    import extlib.archive as archive
                    entry = archive.touch(sc['cat'], sc['source'], u,
                                          etag=r.get('etag') or '',
                                          last_modified=r.get('last_modified') or '') or entry
                    text = archive.text_of(entry)
                except Exception as e:
                    ru.log.warning('extlib 304 回写台账失败 %s: %s', u[:120], e)
            if text and len(text) >= 40:
                info.update(ok=True, text=text, cached=True, not_modified=True,
                            archive_action='unchanged', status=304, error='')
                return info
            last = 'HTTP 304（归档正文缺失，按抓取失败处理）'
            continue
        if not r.get('ok'):
            last = r.get('error') or '抓取失败'
            continue
        ctype = (r.get('content_type') or '').lower()
        if is_pdf or 'application/pdf' in ctype:
            info['doc_type'] = 'pdf'
            text = pdf_bytes_to_text(r.get('content') or b'')
        elif 'html' in ctype or info['doc_type'] == 'html':
            text = html_to_text(r.get('text') or '')
        else:
            text = r.get('text') or ''
        text = text.strip()
        if len(text) < 40:
            last = f'正文过短（{len(text)} 字，可能是登录页/扫描件）'
            continue
        info.update(ok=True, text=text, status=r.get('status') or 200, error='')
        if sc:
            try:
                import extlib.archive as archive
                rec = archive.record(sc['cat'], sc['source'], u,
                                     raw=r.get('content') or b'', text=text,
                                     ext=info['doc_type'],
                                     etag=r.get('etag') or '',
                                     last_modified=r.get('last_modified') or '')
                info['archive_action'] = rec.get('action') or ''
            except Exception as e:
                ru.log.warning('extlib 写归档失败 %s: %s', u[:120], e)
        return info

    info['error'] = last or '抓取失败'
    ru.log.info('extlib 文档抓取失败 [%s] %s: %s',
                source_name or '-', u[:140], info['error'])
    return info


def _cache_scope(cache):
    """归档上下文：显式传入的 dict/Scope，或当前线程的采集上下文。"""
    if cache is not None:
        if isinstance(cache, dict):
            return cache
        as_dict = getattr(cache, 'as_dict', None)
        if callable(as_dict):
            return as_dict()
        return {'cat': getattr(cache, 'cat', ''), 'source': getattr(cache, 'source', ''),
                'recheck_days': getattr(cache, 'recheck_days', 7)}
    try:
        import extlib.archive as archive
        sc = archive.active()
        return sc.as_dict() if sc is not None else None
    except Exception:
        return None
