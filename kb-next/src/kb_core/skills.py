# 由 scripts/extract_kb_core.py 从 rag-stack/agent/skills.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""agent/skills.py — 技能库（相当于 DSH 的 skill）。

一个技能 = 一个 .md 文件，开头是 frontmatter：

    ---
    id: zhidu
    name: 制度起草
    kind: writing          # writing / office / delivery / any（只用于排序和提示）
    triggers: 制度, 办法, 细则, 规定
    summary: 章条体例、职责到部门、条款可执行
    tools: doc_long_write, doc_rules      # 可选，只是提示
    ---
    # 正文…

发现目录（后者覆盖前者，同 id 以后者为准）：
    1) skills/*.md                随程序发布的技能（进 git，改它要提交）
    2) data/agent/skills/*.md     用户自建的技能（不进 git，界面里可增删改）

三条加载路径，都走这一个模块：
    - 常驻索引：每轮把「有哪几个技能、各管什么」一行一个塞进系统提示（渐进披露，
      不塞全文），模型才知道该去读哪个。
    - 自动注入：用户这句话命中触发词，直接把这一个技能的全文拼进本轮系统提示，
      不指望模型自己想起来调工具（2026-12-12 实测：只给工具不给索引，模型压根不读）。
    - 主动读取：模型调 skill_load(sid) / skill_list() 取全文或目录。

开关状态存在 data/agent/skills_state.json：关掉的技能不出现在索引里，也不能被自动注入，
但文件不动（用户可能只是暂时不想让它插手）。
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import tempfile
import threading
import time
import urllib.request
import zipfile
from contextlib import contextmanager

from kb_core import config

# 注入上限：一个技能正文最多带这么多字。技能是「打法」，8000 字足够，再多是塞资料。
BODY_INJECT_LIMIT = 8000
# 索引上限：技能多了不能把系统提示撑爆，超出就截断并提示用 skill_list 看全。
INDEX_LIMIT_CHARS = 1600
INDEX_LIMIT_SKILLS = 60

# 技能 id 允许中文：书的名字本来就该原样用，转成拼音反而没人认得出来。
_ID_RE = re.compile(r'^[A-Za-z0-9\u4e00-\u9fa5][A-Za-z0-9_.\-\u4e00-\u9fa5]{0,47}$')
_FM_RE = re.compile(r'^---\s*\n(.*?)\n---\s*\n', re.S)
_STATE_LOCK = None
_RUNTIME_CATALOG = threading.local()


def _runtime_catalog() -> dict | None:
    """Return the product runtime snapshot installed by the host tool loader."""
    catalog = getattr(_RUNTIME_CATALOG, 'catalog', None)
    return catalog if isinstance(catalog, dict) else None


@contextmanager
def using_catalog(catalog: dict | None):
    """Temporarily read skills from a frozen product SkillRepository snapshot.

    The product runs Skill tools on a worker thread, where the caller installs
    the snapshot captured at run start.  Tests and legacy callers keep the
    filesystem source when no snapshot is active.
    """
    previous = getattr(_RUNTIME_CATALOG, 'catalog', None)
    _RUNTIME_CATALOG.catalog = catalog
    try:
        yield
    finally:
        _RUNTIME_CATALOG.catalog = previous


def _state_path() -> str:
    return os.path.join(config.KB_AGENT_HOME, 'skills_state.json')


def _log(msg: str) -> None:
    """加载轨迹记一行：排查「为什么这轮没用技能」时靠它。"""
    try:
        d = config.KB_LOG_DIR
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, 'agent_skills.log'), 'a', encoding='utf-8') as f:
            f.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg))
    except OSError:
        pass


def log(msg: str) -> None:
    """对外记一行轨迹（runtime / 接口用）。"""
    _log(msg)


def skill_dirs() -> list[tuple[str, str]]:
    """返回 [(目录, 来源标记)]，先内置后用户目录（用户覆盖内置）。"""
    builtin = os.path.realpath(config.KB_BUILTIN_SKILLS_DIR)
    out: list[tuple[str, str]] = []
    for d in (config.KB_BUILTIN_SKILLS_DIR,
              config.KB_USER_SKILLS_DIR,
              os.path.join(config.KB_AGENT_HOME, 'skills')):
        if not os.path.isdir(d):
            continue
        # 注意：data/agent/skills 也在 config.KB_ROOT 下面，不能用 startswith(BASE) 判内置
        out.append((d, 'builtin' if os.path.realpath(d) == builtin else 'user'))
    return out


def _split_list(v: str) -> list[str]:
    return [x.strip() for x in re.split(r'[,，、;；]', v or '') if x.strip()]


def _default_enabled(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or '').strip().lower() not in ('false', '0', 'no', 'off')


def _parse_meta(text: str) -> dict:
    m = _FM_RE.match(text or '')
    if not m:
        return {}
    try:
        import yaml

        loaded = yaml.safe_load(m.group(1))
        if isinstance(loaded, dict):
            meta = dict(loaded)
            for key in ('triggers', 'tools'):
                if key in meta:
                    value = meta[key]
                    if isinstance(value, str):
                        meta[key] = _split_list(value)
                    elif isinstance(value, list):
                        meta[key] = [str(x).strip() for x in value if str(x).strip()]
            return meta
    except Exception:  # noqa: BLE001 - malformed YAML falls back to the flat reader
        pass
    meta = {}
    for line in m.group(1).splitlines():
        if ':' not in line:
            continue
        k, v = line.split(':', 1)
        k, v = k.strip(), v.strip()
        if not k:
            continue
        if k in ('triggers', 'tools'):
            meta[k] = _split_list(v)
        else:
            meta[k] = v
    return meta


def _read(path: str) -> tuple[dict, str]:
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            text = f.read()
    except OSError:
        return {}, ''
    meta = _parse_meta(text)
    body = _FM_RE.sub('', text, count=1).strip()
    return meta, body


def _record(path: str, source: str) -> dict | None:
    meta, body = _read(path)
    sid = (meta.get('id') or os.path.splitext(os.path.basename(path))[0]).strip()
    if not sid:
        return None
    name = (meta.get('display_name') or meta.get('name') or sid).strip()
    return {
        'id': sid,
        'name': name,
        'kind': (meta.get('kind') or 'writing').strip(),
        'doctype': (meta.get('doctype') or '').strip(),
        'summary': (meta.get('summary') or meta.get('description') or '').strip(),
        'triggers': meta.get('triggers') or [],
        'tools': meta.get('tools') or [],
        'when': (meta.get('when') or '').strip(),
        'body': body,
        'chars': len(body),
        'path': path,
        'source': source,
        'package': False,
        'dir': '',
        'files': [],
        'default_enabled': _default_enabled(meta.get('enabled')),
        'legacy_id': str(meta.get('legacy_id') or '').strip(),
        'aliases': [str(meta.get('legacy_id')).strip()] if meta.get('legacy_id') else [],
    }


# 技能包里允许出现的文件类型：只要「读得懂的东西」，一个可执行文件都不放进去。
# 这是刻意的：这个智能体没有 shell 工具，脚本进得来也用不上，反而成了隐患。
PKG_EXTS = {'.md', '.markdown', '.txt', '.csv', '.json', '.yaml', '.yml',
            '.html', '.htm', '.png', '.jpg', '.jpeg', '.webp', '.gif'}
PKG_MAX_FILES = 400
PKG_MAX_BYTES = 40 * 1024 * 1024        # 解压后总量上限
PKG_MAX_SINGLE = 8 * 1024 * 1024
SKILL_FILE_NAMES = ('skill.md', 'skills.md', 'index.md')
RESOURCE_READ_LIMIT = 40000             # 一次读一个章节/附录的上限


def _record_package(path: str, source: str) -> dict | None:
    """目录形态的技能包：path/SKILL.md + chapters/ references/ …"""
    skill_md = ''
    for name in os.listdir(path):
        if name.lower() in SKILL_FILE_NAMES:
            skill_md = os.path.join(path, name)
            break
    if not skill_md:
        return None
    meta, body = _read(skill_md)
    sid = (meta.get('id') or os.path.basename(path)).strip()
    if not sid:
        return None
    files = []
    for root, _dirs, names in os.walk(path):
        for n in sorted(names):
            fp = os.path.join(root, n)
            rel = os.path.relpath(fp, path).replace(os.sep, '/')
            if rel.lower() in SKILL_FILE_NAMES:
                continue
            try:
                sz = os.path.getsize(fp)
            except OSError:
                continue
            files.append({'path': rel, 'bytes': sz})
    files.sort(key=lambda x: x['path'])
    return {
        'id': sid,
        'name': (meta.get('display_name') or meta.get('name') or sid).strip(),
        'kind': (meta.get('kind') or 'writing').strip(),
        'doctype': (meta.get('doctype') or '').strip(),
        'summary': (meta.get('summary') or meta.get('description') or '').strip(),
        'triggers': meta.get('triggers') or [],
        'tools': meta.get('tools') or [],
        'when': (meta.get('when') or '').strip(),
        'body': body,
        'chars': len(body),
        'path': skill_md,
        'source': source,
        'package': True,
        'dir': path,
        'files': files,
        'default_enabled': _default_enabled(meta.get('enabled')),
        'legacy_id': str(meta.get('legacy_id') or '').strip(),
        'aliases': [str(meta.get('legacy_id')).strip()] if meta.get('legacy_id') else [],
    }


def _safe_rel(base: str, rel: str) -> str | None:
    """把包内相对路径解析成绝对路径；越出包目录的一律拒绝。"""
    base = os.path.realpath(base)
    cand = os.path.realpath(os.path.join(base, rel.lstrip('/')))
    if cand != base and not cand.startswith(base + os.sep):
        return None
    return cand if os.path.isfile(cand) else None


def resource_list(sid: str) -> list[dict]:
    s = get(sid, include_disabled=True)
    if not s or not s.get('package'):
        return []
    return s.get('files') or []


def resource_text(sid: str, rel: str, limit: int = RESOURCE_READ_LIMIT) -> str:
    """读技能包里的一个章节/附录。只读文本类文件。"""
    s = get(sid, include_disabled=True)
    if not s or not s.get('package'):
        return ''
    if os.path.basename((rel or '').replace('\\', '/')).lower() in SKILL_FILE_NAMES:
        return ''            # 入口文件用 skill_load 读，资源入口只给附件
    normalized = (rel or '').replace('\\', '/').lstrip('/')
    runtime = _runtime_catalog()
    if runtime is not None:
        if os.path.splitext(normalized)[1].lower() not in ('.md', '.markdown', '.txt', '.csv'):
            return ''
        content = (s.get('contents') or {}).get(normalized)
        return str(content or '')[:limit]
    p = _safe_rel(s['dir'], rel)
    if not p:
        return ''
    if os.path.splitext(p)[1].lower() not in ('.md', '.markdown', '.txt', '.csv'):
        return ''
    try:
        with open(p, encoding='utf-8', errors='replace') as f:
            return f.read(limit)
    except OSError:
        return ''


def _norm_zip_name(name: str) -> str:
    """把 zip 里的路径标准化，拒绝绝对路径、..、盘符、反斜杠。"""
    n = name.replace('\\', '/').strip()
    if not n or n.startswith('/') or ':' in n:
        return ''
    parts = []
    for seg in n.split('/'):
        if seg in ('', '.'):
            continue
        if seg == '..':
            return ''
        parts.append(seg)
    return '/'.join(parts)


def install_package(blob: bytes, *, name_hint: str = '') -> dict:
    """装一个技能包（zip）：校验 → 解到临时目录 → 找 SKILL.md → 落到 data/agent/skills/<id>/。

    校验点（顺序即防线）：条目数、单文件大小、解压总量、路径越界、扩展名白名单、
    必须有 SKILL.md。任何一条不过就整包拒绝，不做「部分导入」——半份技能比没有更糟。
    """
    if not blob:
        raise ValueError('空文件')
    try:
        zf = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise ValueError('不是合法的 zip')
    infos = zf.infolist()
    if len(infos) > PKG_MAX_FILES:
        raise ValueError(f'包内文件太多（{len(infos)} 个，上限 {PKG_MAX_FILES}）')
    total = 0
    clean: list[tuple[zipfile.ZipInfo, str]] = []
    for info in infos:
        if info.is_dir():
            continue
        rel = _norm_zip_name(info.filename)
        if not rel:
            raise ValueError(f'包里有越界路径：{info.filename!r}')
        ext = os.path.splitext(rel)[1].lower()
        if ext not in PKG_EXTS:
            raise ValueError(f'不支持的文件类型 {ext}（{rel}）——技能包里只放 md/txt/csv/json/图片')
        if info.file_size > PKG_MAX_SINGLE:
            raise ValueError(f'单个文件太大：{rel}（{info.file_size / 1048576:.1f}MB）')
        total += info.file_size
        if total > PKG_MAX_BYTES:
            raise ValueError('解压后总量超过 40MB')
        clean.append((info, rel))

    # SKILL.md 可能在包根，也可能在唯一的一层子目录里（GitHub 下载的 zip 常带一层）
    skill_rels = [rel for _i, rel in clean
                  if rel.lower() in SKILL_FILE_NAMES or rel.lower().endswith('/skill.md')]
    if not skill_rels:
        raise ValueError('包里没有 SKILL.md（技能包的入口文件）')
    skill_rel = sorted(skill_rels, key=lambda x: (x.count('/'), len(x)))[0]
    root = skill_rel.rsplit('/', 1)[0] if '/' in skill_rel else ''
    in_pkg = [(i, rel) for i, rel in clean
              if root == '' or rel == root or rel.startswith(root + '/')]
    if not in_pkg:
        raise ValueError('包里文件不在一层目录下，无法确定技能根')

    tmp = tempfile.mkdtemp(prefix='skillpkg_')
    try:
        for info, rel in in_pkg:
            rel2 = rel[len(root) + 1:] if root and rel.startswith(root + '/') else rel
            dst = os.path.join(tmp, rel2)
            os.makedirs(os.path.dirname(dst) or tmp, exist_ok=True)
            with zf.open(info) as src, open(dst, 'wb') as out:
                shutil.copyfileobj(src, out)
        meta, body = _read(os.path.join(tmp, skill_rel[len(root) + 1:] if root else skill_rel))
        sid = (meta.get('id') or (name_hint or root or '').strip()
               or os.path.splitext(os.path.basename(skill_rel))[0]).strip()
        sid = re.sub(r'[^A-Za-z0-9_.-]', '-', sid).strip('.-').lower()
        if not _ID_RE.match(sid):
            raise ValueError(f'技能 id 不合法：{sid!r}')
        name = (meta.get('name') or sid).strip()
        # 没有 frontmatter 的包（GitHub 上不少）也要能装：从正文首段凑一句简介
        if not meta.get('description') and not meta.get('summary'):
            first = ' '.join((body or '').split())[:120]
            meta['summary'] = first
        dest = os.path.join(_user_dir(), sid)
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        shutil.move(tmp, dest)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    state = _load_state()
    state[sid] = True
    _save_state(state)
    _log(f'install package {sid} files={len(in_pkg)}')
    rec = get(sid, include_disabled=True)
    if not rec:
        raise ValueError('装进来了但读不出来（SKILL.md 格式不对？）')
    return rec


def _ip_is_public(ip) -> bool:
    """公网地址才允许访问；IPv4-mapped IPv6 先还原。"""
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(ip.is_global) and not (
        ip.is_private or ip.is_loopback or ip.is_link_local
        or ip.is_multicast or ip.is_reserved or ip.is_unspecified
    )


def _assert_public_url(url: str) -> str:
    """A-41：技能下载只允许公网 http/https，拒绝本机/内网/保留地址。

    对域名先解析全部地址，任一落到私网就拒绝；重定向目标也必须过同一检查。
    """
    import ipaddress
    import socket
    from urllib.parse import urlparse

    raw = (url or '').strip()
    u = urlparse(raw)
    if u.scheme not in ('http', 'https') or not u.netloc:
        raise ValueError('只支持 http/https 链接')
    if u.username or u.password:
        raise ValueError('链接里不要带账号密码')
    host = (u.hostname or '').strip().rstrip('.')
    if not host:
        raise ValueError('链接缺少主机名')
    if host.lower() == 'localhost' or host.lower().endswith('.localhost'):
        raise ValueError('链接指向内网/本机地址，拒绝访问')
    host = host.split('%', 1)[0]  # IPv6 zone id 不允许
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if not _ip_is_public(ip):
            raise ValueError('链接指向内网/本机地址，拒绝访问')
        return raw
    port = u.port or (443 if u.scheme == 'https' else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f'无法解析链接域名：{host}') from exc
    addrs = {info[4][0] for info in infos if info and info[4]}
    if not addrs:
        raise ValueError(f'无法解析链接域名：{host}')
    for addr in addrs:
        try:
            addr_ip = ipaddress.ip_address(addr.split('%', 1)[0])
        except ValueError as exc:
            raise ValueError(f'链接域名解析到非法地址：{addr}') from exc
        if not _ip_is_public(addr_ip):
            raise ValueError('链接指向内网/本机地址，拒绝访问')
    return raw


class _PublicOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """A-41：每一跳重定向都先校验目标，避免 302 到内网绕过入口检查。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _assert_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _http_get(url: str, *, limit: int = PKG_MAX_BYTES, timeout: int = 25) -> tuple[bytes, str]:
    """取一个 URL 的字节。只许公网 http/https，带大小上限，重定向逐跳校验。"""
    safe_url = _assert_public_url(url)
    req = urllib.request.Request(safe_url, headers={'User-Agent': 'kb-skill-importer/1.0'})
    opener = urllib.request.build_opener(_PublicOnlyRedirectHandler())
    with opener.open(req, timeout=timeout) as resp:
        ctype = (resp.headers.get('Content-Type') or '').lower()
        data = resp.read(limit + 1)
    if len(data) > limit:
        raise ValueError('文件超过 40MB')
    return data, ctype


def install_url(url: str, *, name_hint: str = '') -> dict:
    """从链接装技能：zip（GitHub 仓库 zip / 技能包）或单份 SKILL.md。"""
    data, ctype = _http_get(url)
    if data[:2] == b'PK' or 'zip' in ctype or url.lower().split('?')[0].endswith('.zip'):
        return install_package(data, name_hint=name_hint)
    text = data.decode('utf-8', 'replace')
    meta, body = _read(text)
    if not body.strip():
        raise ValueError('链接内容不是 markdown（也没带 SKILL.md 的 frontmatter）')
    sid = (meta.get('id') or name_hint
           or os.path.splitext(os.path.basename(url.split('?')[0]))[0] or 'imported')
    sid = re.sub(r'[^A-Za-z0-9_.-]', '-', sid).strip('.-').lower()
    return save_skill(sid, name=(meta.get('name') or sid),
                      summary=(meta.get('summary') or meta.get('description') or ''),
                      triggers='、'.join(meta.get('triggers') or []) if isinstance(meta.get('triggers'), list) else (meta.get('triggers') or ''),
                      kind=(meta.get('kind') or 'any'), body=body)


def save_package(sid: str, *, name: str, summary: str = '', triggers: str = '',
                 kind: str = 'any', body: str = '',
                 chapters: list[dict] | None = None) -> dict:
    """写一个「包」形态的用户技能：SKILL.md + chapters/*.md（书转技能用它）。"""
    sid = (sid or '').strip()
    if not _ID_RE.match(sid):
        raise ValueError('技能 id 只能用字母、数字、点、下划线、连字符，2-48 位，字母或数字开头')
    if not (name or '').strip():
        raise ValueError('技能名不能为空')
    dest = os.path.join(_user_dir(), sid)
    tmp = tempfile.mkdtemp(prefix='skillgen_')
    try:
        ch_dir = os.path.join(tmp, 'chapters')
        os.makedirs(ch_dir, exist_ok=True)
        index_lines_ = []
        for i, ch in enumerate(chapters or [], 1):
            title = str(ch.get('title') or f'第 {i} 部分').strip()
            text = str(ch.get('text') or '').strip()
            if not text:
                continue
            slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')[:40]
            fn = f'ch{i:02d}-{slug}.md' if slug else f'ch{i:02d}.md'
            with open(os.path.join(ch_dir, fn), 'w', encoding='utf-8') as f:
                f.write('# ' + title + chr(10) + chr(10) + text + chr(10))
            index_lines_.append(f'- chapters/{fn}：{title}')
        doc = ['---', f'id: {sid}', f'name: {name.strip()}', f'kind: {(kind or "any").strip()}',
               f'summary: {(summary or "").strip()}',
               'triggers: ' + ', '.join(_split_list(triggers)), '---', '',
               (body or '').strip()]
        if index_lines_:
            doc += ['', '## 章节索引（要看细节就 skill_read_file 读对应文件）', ''] + index_lines_
        with open(os.path.join(tmp, 'SKILL.md'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(doc) + '\n')
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        shutil.move(tmp, dest)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    state = _load_state()
    state[sid] = True
    _save_state(state)
    _log(f'save package {sid} chapters={len(chapters or [])}')
    rec = get(sid, include_disabled=True)
    if not rec:
        raise ValueError('写进来了但读不出来')
    return rec


def _load_state() -> dict:
    try:
        with open(_state_path(), encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(state: dict) -> None:
    os.makedirs(config.KB_AGENT_HOME, exist_ok=True)
    tmp = _state_path() + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, _state_path())


def set_enabled(sid: str, on: bool) -> dict:
    rec = get(sid)
    if rec is None:
        raise KeyError(f'没有「{sid}」这个技能')
    state = _load_state()
    state[sid] = bool(on)
    _save_state(state)
    _log(f'toggle {sid} -> {bool(on)}')
    return get(sid) or rec


def all_skills(*, include_disabled: bool = False) -> dict[str, dict]:
    """id -> 记录。同名 id 用户目录覆盖内置。"""
    catalog = _runtime_catalog()
    if catalog is not None:
        out = {str(k): dict(v) for k, v in catalog.items()}
        if not include_disabled:
            out = {k: v for k, v in out.items() if v.get('enabled', True)}
        return out
    state = _load_state()
    out: dict[str, dict] = {}
    for d, source in skill_dirs():
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for n in names:
            if n.startswith('.') or n.startswith('_'):
                continue
            full = os.path.join(d, n)
            if os.path.isdir(full):
                rec = _record_package(full, source)
            elif n.endswith('.md'):
                rec = _record(full, source)
            else:
                rec = None
            if not rec:
                continue
            sid = rec['id']
            rec['enabled'] = bool(state.get(sid, rec['default_enabled']))
            out[sid] = rec
    if not include_disabled:
        out = {k: v for k, v in out.items() if v['enabled']}
    return out


def get(sid: str, *, include_disabled: bool = True) -> dict | None:
    sid = (sid or '').strip()
    if not sid:
        return None
    alls = all_skills(include_disabled=include_disabled)
    if sid in alls:
        return alls[sid]
    low = sid.lower()
    for k, v in alls.items():
        if k.lower() == low or v['name'] == sid:
            return v
    for k, v in alls.items():
        aliases = [str(x).strip() for x in (v.get('aliases') or []) if str(x).strip()]
        legacy = str(v.get('legacy_id') or '').strip()
        if sid == legacy or sid in aliases:
            return v
        if any(alias.lower() == low for alias in aliases):
            return v
    for k, v in alls.items():
        if low and (low in v['name'].lower() or sid in v['triggers']):
            return v
    return None


def resolve(sid: str) -> dict | None:
    """取一个技能（含已关闭的），用于工具读取；关闭的技能要给出明确提示。"""
    return get(sid, include_disabled=True)


def index_lines(*, max_skills: int = INDEX_LIMIT_SKILLS) -> list[str]:
    lines = []
    for s in sorted(all_skills().values(), key=lambda x: (x['kind'], x['id'])):
        trig = '、'.join(s['triggers'][:6])
        line = f"- {s['id']}｜{s['name']}：{s['summary']}"
        if trig:
            line += f"（触发：{trig}）"
        lines.append(line)
        if len(lines) >= max_skills:
            break
    return lines


def index_text(*, limit: int = INDEX_LIMIT_CHARS) -> str:
    """系统提示里的技能索引。技能多了按字数截断，并说明还有多少。"""
    alls = all_skills()
    lines = index_lines()
    if not lines:
        return ''
    text = ''
    for i, line in enumerate(lines):
        if text and len(text) + len(line) + 1 > limit:
            left = len(alls) - i
            text += f'\n…（还有 {left} 个技能，用 skill_list 查看）'
            break
        text += ('\n' if text else '') + line
    return text


def match(text: str, *, limit: int = 3) -> list[dict]:
    """按触发词/名称/摘要给技能打分，返回命中的前几个（score 高到低）。

    评分口径：id/名称整串命中 3 分，触发词命中 3+词长 分（越长越具体），
    摘要里的词命中 1 分。阈值 3 就是「至少命中一个触发词或名称」——
    宁可少注入，也不要每轮都塞错技能。
    """
    text = (text or '').strip()
    if not text:
        return []
    low = text.lower()
    scored: list[dict] = []
    for s in all_skills().values():
        score = 0
        # 名称/ID 整串命中
        if s['id'] and s['id'].lower() in low:
            score += 3
        if s['name'] and s['name'] in text:
            score += 3
        for t in s['triggers']:
            if t and t.lower() in low:
                # 触发词越长越具体：「有没有问题」比「报告」更能说明用户在干什么
                score += 3 + min(len(t), 8)
        for w in re.split(r'[\s，。、；：！？,.;:!?（）()\[\]【】]+', s['summary']):
            if len(w) >= 2 and w in text:
                score += 1
        if score >= 3:
            scored.append({'id': s['id'], 'name': s['name'], 'kind': s['kind'],
                           'score': score, 'summary': s['summary']})
    scored.sort(key=lambda x: (-x['score'], x['id']))
    return scored[:limit]


# 「这句话是在让我干活」的信号词。只命中名词（比如一句「报告」）不算，
# 否则用户问「这个报告写了什么」也会被塞一份《公文写作》，反而误导。
_INTENT_RE = re.compile(
    r'(写|起草|拟(定|制)?|编制|生成|制作|做(一|个|份|张|套)|出(一|个|份|张)|'
    r'来(一|个|份|张)|修订|改稿|改一改|改(一|个|下)|润色|整理|汇总|'
    r'列(一|个|份)|质检|检查|审核|审一|校核|把把关|'
    r'有没有.{0,4}(问题|毛病|错)|有(什么|啥)问题)')


def select(text: str, *, kind: str = '', explicit: str = '') -> dict | None:
    """挑本轮要注入的技能。

    优先级：用户/前端点名 > 触发词命中（写文稿时优先 writing 类）。
    返回 {id, name, body, reason, score} 或 None。
    """
    if explicit:
        s = get(explicit, include_disabled=False)
        if s:
            return {'id': s['id'], 'name': s['name'], 'body': s['body'],
                    'reason': 'explicit', 'score': 99}
        _log(f'miss explicit={explicit!r}')
    hits = [h for h in match(text) if get(h['id'], include_disabled=False)]
    if not hits:
        return None
    # 打招呼/纯提问不注入：「这个报告讲了啥」不该被塞一份《公文写作》。
    if kind != 'docx' and not _INTENT_RE.search(text):
        return None
    if kind == 'docx':
        writing = [h for h in hits if get(h['id'], include_disabled=False)['kind'] == 'writing']
        if writing:
            hits = writing
    top = hits[0]
    s = get(top['id'], include_disabled=False)
    if not s:
        return None
    return {'id': s['id'], 'name': s['name'], 'body': s['body'],
            'reason': 'auto', 'score': top['score']}


def injection_block(sel: dict, *, limit: int = BODY_INJECT_LIMIT) -> str:
    """把选中的技能拼成系统提示里的一段。"""
    body = (sel.get('body') or '').strip()
    if not body:
        return ''
    if len(body) > limit:
        body = body[:limit] + '\n…（技能过长已截断，剩余部分用 skill_load 读）'
    if sel.get('reason') == 'explicit':
        how = '用户指定'
    elif sel.get('reason') == 'route':
        how = '由技能路由选中'
    else:
        how = '按你这句话命中'
    return (f"【本轮已加载技能：{sel['name']}（{sel['id']}），{how}】\n"
            f'下面的骨架、条款写法、禁令和自检清单是硬要求，照它做，不要自己发明结构。\n\n'
            f'{body}')


# --- 用户自建技能的写接口（界面「新建 / 编辑技能」用） --------------------

def _user_dir() -> str:
    d = os.path.join(config.KB_AGENT_HOME, 'skills')
    os.makedirs(d, exist_ok=True)
    return d


def path_for(sid: str) -> str | None:
    s = get(sid)
    return s['path'] if s else None


def save_skill(sid: str, *, name: str, summary: str = '', triggers: str = '',
               kind: str = 'any', body: str = '', enabled: bool = True) -> dict:
    """写一个用户技能到 data/agent/skills/<id>.md（不碰内置技能文件）。"""
    sid = (sid or '').strip()
    if not _ID_RE.match(sid):
        raise ValueError('技能 id 只能用字母、数字、点、下划线、连字符，2-48 位，字母或数字开头')
    if not (name or '').strip():
        raise ValueError('技能名不能为空')
    if len(body or '') > 200000:
        raise ValueError('技能正文超过 20 万字符')
    d = _user_dir()
    tg = _split_list(triggers)
    lines = ['---', f'id: {sid}', f'name: {name.strip()}',
             f'kind: {(kind or "any").strip()}', f'summary: {(summary or "").strip()}',
             'triggers: ' + ', '.join(tg), '---', '', (body or '').strip(), '']
    path = os.path.join(d, sid + '.md')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    state = _load_state()
    state[sid] = bool(enabled)
    _save_state(state)
    _log(f'save {sid} by=user chars={len(body or "")}')
    return get(sid) or {}


def delete_skill(sid: str) -> bool:
    """只删用户目录里的技能；内置技能要删就改代码，不给界面开口子。"""
    d = os.path.realpath(_user_dir())
    path = os.path.join(d, (sid or '').strip() + '.md')
    real = os.path.realpath(path)
    if os.path.dirname(real) != d or not os.path.isfile(real):
        return False
    os.remove(real)
    state = _load_state()
    state.pop(sid, None)
    _save_state(state)
    _log(f'delete {sid} by=user')
    return True
