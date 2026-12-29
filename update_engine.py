#!/usr/bin/env python3
"""知识中枢 · Gitee 自动升级引擎（检查 / 触发 / 状态）。

设计约束（2026-12-16）：
  * **只认 Gitee 上的 vX.Y.Z 版本标签**，不直接追 main 分支。main 可能带
    未发布的合并/文档提交；版本标签才是可对外的版本号。
  * 只做 **fast-forward**。工作区有改动、或本地有 Gitee 不含的提交时，
    自动升级一律停手并把原因告诉界面，绝不覆盖别人的工作。
  * 检查是只读的（git fetch 到私有 ref `refs/kb-update/tag`，不动工作区）。
  * 真正执行升级由 `deploy/self_update.py` 在独立进程/独立 systemd 单元里做；
    它会重启本服务，所以不能是 app.py 的子进程。
  * 状态写入 `data/update/`，升级进行时用户刷新页面也能看到进度。

这个模块不依赖 Flask，供 app.py、update_web.py 和独立升级进程共用。
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime

log = logging.getLogger('kb.update')

BASE = os.path.dirname(os.path.abspath(__file__))

UPDATE_REF = 'refs/kb-update/tag'
TAG_RE = re.compile(r'^v(\d+)\.(\d+)\.(\d+)$')
VERSION_RE = re.compile(r"VERSION\s*=\s*_env\(\s*'KB_VERSION'\s*,\s*'(\d+\.\d+\.\d+)'\s*\)")
CHANGELOG_RE = re.compile(r'^## \[(\d+\.\d+\.\d+)\][^\n]*\n(.*?)(?=^## \[|\Z)', re.M | re.S)

# 启动后首查一次，之后每天一次；页面打开/刷新不再额外触发 Gitee 检查。
CHECK_INTERVAL = int(os.environ.get('KB_UPDATE_INTERVAL', '86400'))
AUTO_GRACE = int(os.environ.get('KB_UPDATE_AUTO_GRACE', '600'))
AUTO_RETRY_COOLDOWN = int(os.environ.get('KB_UPDATE_RETRY_COOLDOWN', '21600'))
CHECK_THROTTLE = 30

# macOS 安装包版（DMG 安装器铺的代码目录，没有 .git）的自动升级来源。
# 版本标签、config.py、CHANGELOG 都从 Gitee 公开仓库取；不改任何本机 git 状态。
GITEE_URL = os.environ.get('KB_UPDATE_GITEE_URL') or 'https://gitee.com/pcmsc/knowledge.git'
ARCHIVE_URL_TPL = (os.environ.get('KB_UPDATE_ARCHIVE_URL') or
                   'https://gitee.com/pcmsc/knowledge/repository/archive/{tag}.zip')
RAW_URL_TPL = (os.environ.get('KB_UPDATE_RAW_URL') or
               'https://gitee.com/pcmsc/knowledge/raw/{tag}/{path}')
GITEE_API_TPL = (os.environ.get('KB_UPDATE_GITEE_API') or
                 'https://gitee.com/api/v5/repos/pcmsc/knowledge/tags?per_page=100&page={page}')
RELEASE_MARKER = '.kb-release.json'
# 升级只换程序文件；这些是运行数据 / 本机运行时，永远不进归档覆盖范围。
ARCHIVE_KEEP = {
    'data', 'sources', 'logs', 'exports', 'shots', 'runtime', 'models', 'venv',
    'inbox', 'backups', 'attic', 'run', 'dist', 'wiki', 'node_modules', '.git',
    '__pycache__', '.build', '.kb-preflight',
}

ACTIVE_OP_STATES = {
    'queued', 'fetching', 'updating', 'installing_deps', 'checking',
    'restarting', 'verifying', 'rolling_back',
}

_state_lock = threading.RLock()
_check_run_lock = threading.Lock()
_check_spawn_lock = threading.Lock()
_check_thread = None
_daemon_started = False
_daemon_lock = threading.Lock()


class UpdateError(Exception):
    """可展示给用户升级错误。"""


def default_base():
    return os.environ.get('KB_UPDATE_BASE') or BASE


def _default_data_dir(base=None):
    base = base or default_base()
    if os.environ.get('KB_UPDATE_DATA_DIR'):
        return os.environ['KB_UPDATE_DATA_DIR']
    try:
        import config as _cfg
        return _cfg.DATA_DIR
    except Exception:
        return os.path.join(base, 'data')


def update_dir(data_dir):
    return os.path.join(data_dir, 'update')


def _file(data_dir, name):
    return os.path.join(update_dir(data_dir), name)


def _now():
    return time.time()


def _text_time(ts):
    if not ts:
        return ''
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(float(ts)))


def _read_json(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.tmp-', suffix='.json', dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        try:
            if os.path.exists(tmp):
                os.unlink(tmp)
        except OSError:
            pass


def _redact(text):
    text = str(text or '')
    text = re.sub(r'(https?://)[^/\s@]+@', r'\1***@', text)
    return text[:900]


def parse_version(value):
    """把 '0.0.82' / 'v0.0.82' 变成 (0, 0, 82)；不合法返回 None。"""
    m = re.match(r'^v?(\d+)\.(\d+)\.(\d+)$', str(value or '').strip())
    return tuple(int(x) for x in m.groups()) if m else None


def version_tag(value):
    p = parse_version(value)
    return 'v%d.%d.%d' % p if p else ''


def parse_config_version(text):
    m = VERSION_RE.search(text or '')
    return m.group(1) if m else None


def extract_changelog(text, version):
    """取 CHANGELOG 里某个版本的正文作为升级说明。"""
    m = CHANGELOG_RE.search(text or '')
    for item in CHANGELOG_RE.finditer(text or ''):
        if item.group(1) == version:
            body = item.group(2).strip()
            return body[:12000]
    return (m.group(2).strip()[:12000] if m else '')


def _git_env():
    env = os.environ.copy()
    env['GIT_TERMINAL_PROMPT'] = '0'
    env['LC_ALL'] = 'C'
    env['LANG'] = 'C'
    return env


def _git(base, args, timeout=60):
    try:
        p = subprocess.run(
            ['git', '-C', base] + list(args),
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout,
            env=_git_env(),
        )
    except FileNotFoundError:
        raise UpdateError('找不到 git，无法检查或升级')
    except subprocess.TimeoutExpired:
        raise UpdateError('git 操作超时（网络慢或远端无响应）')
    if p.returncode != 0:
        detail = (p.stderr or p.stdout or '').strip()
        raise UpdateError(_redact(detail or ('git 退出码 %s' % p.returncode)))
    return p.stdout.strip()


def _safe_remote_url(url):
    return _redact(url)


def _pick_remote(base, preferred=None):
    names = [x for x in _git(base, ['remote']).splitlines() if x.strip()]
    if preferred and preferred in names:
        return preferred
    if 'gitee' in names:
        return 'gitee'
    for name in names:
        try:
            url = _git(base, ['remote', 'get-url', name])
        except UpdateError:
            continue
        if 'gitee.com' in url:
            return name
    raise UpdateError('当前 Git 仓库没有 Gitee 远端，无法自动升级')


def installation_info(base=None, preferred_remote=None):
    """返回当前安装是否支持自升级：带 Gitee 远端的 git 源码安装，或 macOS/Windows 安装包版（archive）。"""
    base = base or default_base()
    out = {
        'supported': False,
        'mode': 'unsupported',
        'reason': '当前安装方式不支持自动升级（仅支持 Gitee 源码安装 / macOS 安装包版）',
        'remote': '',
        'remote_url': '',
    }
    try:
        inside = _git(base, ['rev-parse', '--is-inside-work-tree'], timeout=10)
    except UpdateError:
        inside = ''
    if inside != 'true':
        # 飞牛应用中心版：包里也带 mac/、windows/ 目录，若不先拦住会被误判成
        # archive 模式，页面的「应用内升级」会下载源码归档覆盖 @appcenter 程序，
        # 绕过应用中心的升级流程。这里明确交给应用中心升级 FPK。
        if _is_fnos_appcenter(base):
            out['reason'] = '飞牛应用中心版请通过应用中心更新 FPK 安装包（不支持应用内自升级）'
            return out
        # macOS 安装包版（DMG）和 Windows 源码安装包都没有 .git：前者有 mac/kbctl，
        # 后者有 windows/kbctl.py + windows/setup.py。都走 Gitee 的 vX.Y.Z 标签升级：
        # 下载源码归档、只换程序文件（数据/运行时不动）。
        if _is_mac_package(base) or _is_windows_package(base):
            out.update({
                'supported': True,
                'mode': 'archive',
                'reason': '',
                'remote': 'gitee',
                'remote_url': _safe_remote_url(GITEE_URL),
            })
        return out
    try:
        remote = _pick_remote(base, preferred_remote)
        url = _git(base, ['remote', 'get-url', remote], timeout=10)
    except UpdateError as e:
        out['reason'] = str(e)
        return out
    out.update({
        'supported': True,
        'mode': 'git',
        'reason': '',
        'remote': remote,
        'remote_url': _safe_remote_url(url),
    })
    return out


def local_version(base=None):
    base = base or default_base()
    if os.path.abspath(base) == os.path.abspath(BASE):
        try:
            import config as _cfg
            return str(_cfg.VERSION)
        except Exception:
            pass
    try:
        txt = open(os.path.join(base, 'config.py'), encoding='utf-8').read()
        v = parse_config_version(txt)
        if v:
            return v
    except OSError:
        pass
    return ''


def _is_ancestor(base, older, newer):
    p = subprocess.run(
        ['git', '-C', base, 'merge-base', '--is-ancestor', older, newer],
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30, env=_git_env(),
    )
    if p.returncode == 0:
        return True
    if p.returncode == 1:
        return False
    raise UpdateError(_redact((p.stderr or p.stdout or '').strip() or 'git merge-base 失败'))


def _ls_version_tags(base, remote):
    out = _git(base, ['ls-remote', '--tags', '--refs', remote, 'refs/tags/v*'], timeout=45)
    tags = []
    for line in out.splitlines():
        parts = line.split('\t')
        if len(parts) != 2:
            continue
        ref = parts[1]
        tag = ref.rsplit('/', 1)[-1]
        m = TAG_RE.match(tag)
        if m:
            tags.append((tuple(int(x) for x in m.groups()), tag))
    if not tags:
        return None
    return max(tags, key=lambda x: x[0])


def _blank_status(current_version=''):
    return {
        'state': 'idle',
        'supported': False,
        'mode': 'unsupported',
        'reason': '',
        'current_version': current_version,
        'latest_version': '',
        'latest_tag': '',
        'update_available': False,
        'can_apply': False,
        'blocked_reason': '',
        'version_relation': '',
        'remote': '',
        'remote_url': '',
        'local_branch': '',
        'local_commit': '',
        'remote_commit': '',
        'dirty': False,
        'commit_subject': '',
        'release_notes': '',
        'checked_at': 0,
        'checked_at_text': '',
        'last_attempt_at': 0,
        'available_since': 0,
        'error': '',
    }


def _evaluate_git(base, current_version, preferred_remote=None):
    info = installation_info(base, preferred_remote)
    result = _blank_status(current_version)
    result.update({
        'supported': info['supported'],
        'mode': info['mode'],
        'reason': info['reason'],
        'remote': info['remote'],
        'remote_url': info['remote_url'],
    })
    if not info['supported']:
        result['state'] = 'unsupported'
        return result

    local_commit = _git(base, ['rev-parse', 'HEAD'])
    branch = _git(base, ['branch', '--show-current'], timeout=15)
    dirty = bool(_git(base, ['status', '--porcelain'], timeout=30).strip())
    result.update({
        'local_commit': local_commit,
        'local_branch': branch,
        'dirty': dirty,
    })
    cur_v = parse_version(current_version)
    if not cur_v:
        raise UpdateError('当前版本号格式不对：%r' % current_version)

    found = _ls_version_tags(base, info['remote'])
    if not found:
        result.update({
            'state': 'no_release',
            'reason': 'Gitee 上还没有 vX.Y.Z 版本标签',
        })
        return result
    tag_v, tag = found
    latest = '%d.%d.%d' % tag_v
    result.update({'latest_version': latest, 'latest_tag': tag})

    # 版本低于当前：不下载新对象，直接说本地领先
    if tag_v < cur_v:
        result.update({
            'state': 'local_ahead',
            'version_relation': 'older',
        })
        return result

    # 版本相同或更新：取回这个标签，确认它真的指向对应版本，并检查能否 ff
    _git(base, ['fetch', '--no-tags', '--quiet', info['remote'],
                '+refs/tags/%s:%s' % (tag, UPDATE_REF)], timeout=180)
    remote_commit = _git(base, ['rev-parse', UPDATE_REF + '^{commit}'])
    conf = _git(base, ['show', '%s:config.py' % remote_commit], timeout=30)
    remote_v_text = parse_config_version(conf)
    remote_v = parse_version(remote_v_text)
    if not remote_v:
        raise UpdateError('Gitee 标签 %s 指向的 config.py 里没有版本号' % tag)
    if remote_v != tag_v:
        raise UpdateError('版本标签不一致：标签 %s，config.py 里是 %s' %
                          (latest, remote_v_text))
    notes = ''
    try:
        notes = extract_changelog(
            _git(base, ['show', '%s:CHANGELOG.md' % remote_commit], timeout=30), latest)
    except UpdateError:
        pass
    subject = ''
    try:
        subject = _git(base, ['log', '-1', '--format=%s', remote_commit], timeout=15)
    except UpdateError:
        pass

    local_is_anc = _is_ancestor(base, local_commit, remote_commit)
    remote_is_anc = _is_ancestor(base, remote_commit, local_commit)
    behind = '0'
    try:
        behind = _git(base, ['rev-list', '--count',
                             '%s..%s' % (local_commit, remote_commit)], timeout=30)
    except UpdateError:
        pass

    # 版本优先，但同版本若 Gitee 标签还在前面（常见于补发文档/脚本），
    # 且本地是它的祖先，也视为可同步的“更新”。
    update = False
    relation = 'same'
    if tag_v > cur_v:
        relation = 'newer'
        update = remote_commit != local_commit
    elif tag_v == cur_v:
        if remote_commit == local_commit:
            update = False
        elif local_is_anc:
            update = True
        elif remote_is_anc:
            update = False
        else:
            update = False

    blocked = ''
    if update:
        if dirty:
            blocked = '工作区有未提交修改，自动升级已暂停'
        elif not local_is_anc:
            blocked = '本地有 Gitee 尚未包含的提交（分叉），不能自动升级'
        elif remote_commit == local_commit:
            blocked = '代码已经是 Gitee 这个版本，但没有重启或版本号不一致'

    result.update({
        'state': 'update_available' if update else (
            'local_ahead' if tag_v < cur_v or (tag_v == cur_v and remote_is_anc and remote_commit != local_commit)
            else 'up_to_date'),
        'latest_version': latest,
        'latest_tag': tag,
        'remote_commit': remote_commit,
        'update_available': bool(update),
        'can_apply': bool(update and not blocked),
        'blocked_reason': blocked,
        'version_relation': relation,
        'commit_subject': subject,
        'release_notes': notes,
        'behind_commits': behind,
    })
    return result


def _is_mac_package(base):
    """DMG 安装出来的 macOS 程序目录（不是 git clone）。"""
    return (os.path.isfile(os.path.join(base, 'mac', 'kbctl')) and
            os.path.isfile(os.path.join(base, 'mac', 'env.mac.sh')) and
            os.path.isfile(os.path.join(base, 'mac', 'install.sh')))


def _is_fnos_appcenter(base):
    """飞牛应用中心（FPK）安装目录。

    应用中心把代码放 @appcenter/<app>/kb，数据放 @appdata，升级由应用中心替换
    FPK；不能在应用内下载源码归档覆盖程序文件（会绕过应用中心的属主/版本登记）。
    """
    if os.environ.get('TRIM_APPNAME') and os.environ.get('TRIM_PKGVAR'):
        return True
    rp = os.path.realpath(base or '')
    return '/@appcenter/' in rp or rp.rstrip('/').endswith('/@appcenter')


def _is_windows_package(base):
    """Windows 首次安装器铺出来的源码目录（同样没有 .git）。"""
    return (os.path.isfile(os.path.join(base, 'windows', 'kbctl.py')) and
            os.path.isfile(os.path.join(base, 'windows', 'setup.py')))


def _read_release_marker(base):
    data = _read_json(os.path.join(base, RELEASE_MARKER), {})
    return data if isinstance(data, dict) else {}


def _write_release_marker(base, version, tag, commit):
    _write_json(os.path.join(base, RELEASE_MARKER), {
        'version': version,
        'tag': tag,
        'commit': commit,
        'installed_at': _now(),
    })


def _http_get_text(url, timeout=30, limit=2 * 1024 * 1024):
    req = urllib.request.Request(url, headers={'User-Agent': 'kb-update-check'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(limit + 1)
    except Exception as e:  # noqa: BLE001
        raise UpdateError('访问 Gitee 失败：%s' % _redact(str(e)))
    if len(data) > limit:
        raise UpdateError('Gitee 返回内容过大：%s' % _redact(url))
    return data.decode('utf-8', 'replace')


def _tags_from_gitee_api(tpl=None, max_pages=20):
    """Gitee 公开 tags API（不依赖本机 git）。返回 [(ver_tuple, tag, sha)]。"""
    tpl = tpl or GITEE_API_TPL
    out = []
    for page in range(1, max_pages + 1):
        try:
            data = json.loads(_http_get_text(tpl.format(page=page), timeout=30, limit=4 * 1024 * 1024))
        except UpdateError:
            break
        except ValueError:
            break
        if not isinstance(data, list) or not data:
            break
        for item in data:
            name = str((item or {}).get('name') or '')
            m = TAG_RE.match(name)
            if not m:
                continue
            sha = str((item.get('commit') or {}).get('sha') or '')
            out.append((tuple(int(x) for x in m.groups()), name, sha))
        if len(data) < 100:
            break
    return out


def _ls_remote_tags_any(remote_url=None):
    """最高版本标签 + commit。优先 git ls-remote；没有 git 时走 Gitee API。"""
    url = remote_url or GITEE_URL
    try:
        # 不能加 --refs：注释标签的 ref 指向 tag 对象，真正的提交在
        # refs/tags/vX.Y.Z^{}（peeled）行里。S-581：拿 tag 对象和安装版
        # `.kb-release.json` 的提交 SHA 比较，同版本会被误判成“补发更新”。
        p = subprocess.run(
            ['git', 'ls-remote', '--tags', url, 'refs/tags/v*'],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=45, env=_git_env())
        if p.returncode == 0:
            direct = {}
            peeled = {}
            for line in p.stdout.splitlines():
                parts = line.split('\t')
                if len(parts) != 2:
                    continue
                ref = parts[1]
                if not ref.startswith('refs/tags/v'):
                    continue
                tag = ref[len('refs/tags/'):]
                if tag.endswith('^{}'):
                    peeled[tag[:-3]] = parts[0]
                else:
                    m = TAG_RE.match(tag)
                    if m:
                        direct[tag] = (tuple(int(x) for x in m.groups()), parts[0])
            rows = []
            for tag, (version, sha) in sorted(direct.items()):
                rows.append((version, tag, peeled.get(tag, sha)))
            if rows:
                return rows
    except (OSError, subprocess.TimeoutExpired):
        pass
    rows = _tags_from_gitee_api()
    if rows:
        return rows
    return []


def _evaluate_archive(base, current_version, remote_url=None):
    """macOS 安装包版：按 Gitee 最高 vX.Y.Z 标签判断更新（只读，不下载归档）。"""
    result = _blank_status(current_version)
    result.update({
        'supported': True,
        'mode': 'archive',
        'reason': '',
        'remote': 'gitee',
        'remote_url': _safe_remote_url(remote_url or GITEE_URL),
    })
    cur_v = parse_version(current_version)
    if not cur_v:
        raise UpdateError('当前版本号格式不对：%r' % current_version)
    marker = _read_release_marker(base)
    local_commit = str(marker.get('commit') or '')
    result.update({'local_commit': local_commit, 'dirty': False, 'local_branch': ''})

    rows = _ls_remote_tags_any(remote_url)
    if not rows:
        result.update({
            'state': 'no_release',
            'reason': 'Gitee 上还没有 vX.Y.Z 版本标签',
        })
        return result
    tag_v, tag, sha = max(rows, key=lambda x: x[0])
    latest = '%d.%d.%d' % tag_v
    result.update({'latest_version': latest, 'latest_tag': tag, 'remote_commit': sha})
    if tag_v < cur_v:
        result.update({'state': 'local_ahead', 'version_relation': 'older'})
        return result

    conf = _http_get_text(RAW_URL_TPL.format(tag=tag, path='config.py'), timeout=30)
    remote_v_text = parse_config_version(conf)
    remote_v = parse_version(remote_v_text)
    if not remote_v:
        raise UpdateError('Gitee 标签 %s 指向的 config.py 里没有版本号' % tag)
    if remote_v != tag_v:
        raise UpdateError('版本标签不一致：标签 %s，config.py 里是 %s' %
                          (latest, remote_v_text))
    notes = ''
    try:
        notes = extract_changelog(
            _http_get_text(RAW_URL_TPL.format(tag=tag, path='CHANGELOG.md'), timeout=30),
            latest)
    except UpdateError:
        pass

    update = False
    relation = 'same'
    if tag_v > cur_v:
        relation = 'newer'
        update = True
    else:
        # 同版本：只有「本机上次装的 commit」和标签现在指向的 commit 不同，
        # 才当作补发更新（没有标记的老安装只比版本号，不贸然重装）。
        if local_commit and sha and local_commit != sha:
            update = True
    result.update({
        'state': 'update_available' if update else 'up_to_date',
        'update_available': bool(update),
        'can_apply': bool(update),
        'blocked_reason': '',
        'version_relation': relation,
        'commit_subject': '',
        'release_notes': notes,
        'behind_commits': '',
    })
    return result


def _read_status(data_dir):
    data = _read_json(_file(data_dir, 'status.json'), {})
    return data if isinstance(data, dict) else {}


def read_status(data_dir):
    return _read_status(data_dir)


def _write_status(data_dir, status):
    _write_json(_file(data_dir, 'status.json'), status)


def read_operation(data_dir):
    return _read_json(_file(data_dir, 'operation.json'), {}) or {}


def write_operation(data_dir, op):
    op = dict(op)
    op['updated_at'] = _now()
    _write_json(_file(data_dir, 'operation.json'), op)


def active_operation(op):
    return bool(op and op.get('state') in ACTIVE_OP_STATES)


def read_settings(data_dir):
    s = _read_json(_file(data_dir, 'settings.json'), {}) or {}
    # 默认开启：发现新版本 10 分钟后自动升级（用户仍可在面板里关掉）
    # 默认只提示安装，不自动安装；需要无人值守的用户可在面板里手动打开。
    s.setdefault('auto_apply', False)
    return s


def write_settings(data_dir, s):
    out = dict(s)
    out['updated_at'] = _now()
    out['updated_at_text'] = _text_time(out['updated_at'])
    _write_json(_file(data_dir, 'settings.json'), out)
    return out


def set_auto_apply(enabled, data_dir=None):
    data_dir = data_dir or _default_data_dir()
    s = read_settings(data_dir)
    s['auto_apply'] = bool(enabled)
    return write_settings(data_dir, s)


def _check_operation_alive(data_dir, op):
    if not active_operation(op):
        return True
    pid = op.get('pid')
    now = _now()
    if pid:
        import rag_utils as ru
        return ru.pid_alive(pid)
    started = float(op.get('started_at') or 0)
    return bool(started and now - started < 600)


def reconcile_operation(data_dir):
    """应用启动时/后台轮询时，把已经死掉的升级任务标成失败，避免永久卡在“升级中”。"""
    op = read_operation(data_dir)
    if not active_operation(op):
        return op
    if _check_operation_alive(data_dir, op):
        return op
    op = dict(op)
    op['state'] = 'failed'
    op['error'] = '升级进程已退出（可能被中断）；请重新检查更新后再试'
    op['finished_at'] = _now()
    op['finished_at_text'] = _text_time(op['finished_at'])
    write_operation(data_dir, op)
    log.warning('升级进程已退出，operation=%s', op.get('id'))
    return op


def _read_previous_status(data_dir):
    prev = read_status(data_dir)
    return prev if isinstance(prev, dict) else {}


def perform_check(base=None, data_dir=None, current_version=None, remote=None):
    """同步执行一次检查并落状态；并发调用会直接返回当前状态。"""
    base = base or default_base()
    data_dir = data_dir or _default_data_dir(base)
    current_version = str(current_version or local_version(base))
    if not _check_run_lock.acquire(blocking=False):
        return read_status(data_dir)
    try:
        op = read_operation(data_dir)
        if active_operation(op):
            return read_status(data_dir)
        prev = _read_previous_status(data_dir)
        checking = _blank_status(current_version)
        checking.update(prev if isinstance(prev, dict) else {})
        checking.update({
            'state': 'checking',
            'supported': True,
            'current_version': current_version,
            'error': '',
        })
        _write_json(_file(data_dir, 'status.json'), checking)

        try:
            _info = installation_info(base, remote)
            if _info.get('mode') == 'archive':
                result = _evaluate_archive(base, current_version, remote)
            else:
                result = _evaluate_git(base, current_version, remote)
        except Exception as e:  # noqa: BLE001
            failed = dict(prev or _blank_status(current_version))
            failed.update({
                'state': 'error',
                'current_version': current_version,
                'error': _redact(str(e)),
                'last_attempt_at': _now(),
            })
            _write_json(_file(data_dir, 'status.json'), failed)
            log.warning('更新检查失败: %s', failed['error'])
            return failed

        now = _now()
        result['current_version'] = current_version
        result['checked_at'] = now
        result['checked_at_text'] = _text_time(now)
        result['last_attempt_at'] = now
        result['error'] = ''
        if result.get('update_available'):
            same = (prev.get('update_available') and
                    prev.get('latest_tag') == result.get('latest_tag') and
                    prev.get('remote_commit') == result.get('remote_commit'))
            result['available_since'] = (prev.get('available_since') if same else 0) or now
        else:
            result['available_since'] = 0
        _write_json(_file(data_dir, 'status.json'), result)
        return result
    finally:
        _check_run_lock.release()


def trigger_check(force=False, base=None, data_dir=None, current_version=None, remote=None):
    """异步检查；不会阻塞 HTTP 请求。返回 {started, reason}。"""
    global _check_thread
    base = base or default_base()
    data_dir = data_dir or _default_data_dir(base)
    if active_operation(read_operation(data_dir)):
        return {'started': False, 'reason': 'operation_active'}
    with _check_spawn_lock:
        if _check_thread is not None and _check_thread.is_alive():
            return {'started': False, 'reason': 'checking'}
        prev = read_status(data_dir)
        last = float(prev.get('last_attempt_at') or 0)
        if not force and last and _now() - last < CHECK_THROTTLE:
            return {'started': False, 'reason': 'throttled'}
        _check_thread = threading.Thread(
            target=perform_check,
            kwargs=dict(base=base, data_dir=data_dir,
                        current_version=current_version, remote=remote),
            name='kb-update-check', daemon=True)
        _check_thread.start()
        return {'started': True}


def _launch_detached(base, job_path):
    """把升级进程从 kb-app 的 cgroup 里脱离出去。返回 (pid_or_None, how)。"""
    worker = os.path.join(base, 'deploy', 'self_update.py')
    if not os.path.isfile(worker):
        raise UpdateError('缺少自动升级执行脚本：deploy/self_update.py')
    # 不能用 realpath：venv 的 python 是指向系统 python 的软链，
    # 解开后会把 venv 的 pyflakes / pip 一起丢掉。
    python = sys.executable
    in_systemd = bool(os.environ.get('INVOCATION_ID'))
    if in_systemd and shutil.which('systemd-run'):
        usr = _uid_name()
        grp = _gid_name()
        env_home = os.environ.get('HOME', '')
        env_path = os.environ.get('PATH', '/usr/local/bin:/usr/bin:/bin')
        unit = 'kb-update-%s-%s' % (time.strftime('%Y%m%d-%H%M%S'), os.getpid())
        cmd = []
        if os.geteuid() != 0:
            cmd += ['sudo', '-n']
        cmd += [
            'systemd-run', '--unit=' + unit, '--collect',
            '--uid=' + usr, '--gid=' + grp,
            '--setenv=HOME=' + env_home,
            '--setenv=PATH=' + env_path,
            '--setenv=PYTHONUNBUFFERED=1',
            python, worker, '--job', job_path,
        ]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
        except Exception as e:  # noqa: BLE001
            raise UpdateError('启动独立升级进程失败：%s' % _redact(str(e)))
        if r.returncode != 0:
            raise UpdateError('启动独立升级进程失败：%s' %
                              _redact((r.stderr or r.stdout or '').strip()))
        return None, 'systemd-run:' + unit

    # 非 systemd 安装（Mac 源码 / Docker / 裸机）：setsid 脱离当前会话
    import rag_utils as ru
    log_path = os.path.join(_knowledge_log_dir(base), 'update.log')
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        out = open(log_path, 'ab', buffering=0)  # noqa: SIM115
        proc = subprocess.Popen(
            [python, worker, '--job', job_path],
            stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
            close_fds=True, **ru.detached_process_kwargs(),
        )
        return proc.pid, 'setsid'
    except Exception as e:  # noqa: BLE001
        raise UpdateError('启动独立升级进程失败：%s' % _redact(str(e)))


def _uid_name():
    try:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_name
    except Exception:
        return str(os.getuid())


def _gid_name():
    try:
        import grp
        return grp.getgrgid(os.getgid()).gr_name
    except Exception:
        return str(os.getgid())


def _verify_url():
    if os.environ.get('KB_UPDATE_VERIFY_URL'):
        return os.environ['KB_UPDATE_VERIFY_URL']
    port = os.environ.get('RAG_PORT') or ''
    if not port:
        try:
            import config as _cfg
            port = str(_cfg.PORT)
        except Exception:
            port = '8765'
    return 'http://127.0.0.1:%s/api/version' % port


def _make_job(base, data_dir, check_status, reason):
    return {
        'id': time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6],
        'created_at': _now(),
        'base': base,
        'data_dir': data_dir,
        'remote': check_status.get('remote') or 'gitee',
        'tag': check_status.get('latest_tag') or '',
        'target_commit': check_status.get('remote_commit') or '',
        'target_version': check_status.get('latest_version') or '',
        'from_version': check_status.get('current_version') or '',
        'from_commit': check_status.get('local_commit') or '',
        'mode': check_status.get('mode') or 'git',
        'remote_url': check_status.get('remote_url') or '',
        'archive_url': ARCHIVE_URL_TPL,
        'raw_url': RAW_URL_TPL,
        'reason': reason,
        'verify_url': _verify_url(),
    }


def _knowledge_log_dir(base):
    """S-616/S-627：有知识根时升级日志写 <根>/日志，不再在程序目录重建 logs/。"""
    root = (os.environ.get('KB_KNOWLEDGE_ROOT') or os.environ.get('KB_STORAGE_ROOT') or '').strip()
    if not root:
        pointer = (os.environ.get('KB_STORAGE_ROOT_FILE') or '').strip()
        if not pointer:
            pointer = os.path.join(base, '知识存储位置.txt')
        try:
            with open(pointer, encoding='utf-8') as f:
                for line in f:
                    raw = line.strip()
                    if raw and not raw.startswith('#'):
                        root = raw
                        break
        except OSError:
            pass
    if root:
        return os.path.join(os.path.expanduser(root), '日志')
    return os.path.join(base, 'logs')


def trigger_apply(reason='manual', base=None, data_dir=None, current_version=None):
    base = base or default_base()
    data_dir = data_dir or _default_data_dir(base)
    with _state_lock:
        op = read_operation(data_dir)
        if active_operation(op):
            raise UpdateError('已有升级正在进行，请稍候')
        st = read_status(data_dir)
        if not st.get('supported'):
            raise UpdateError(st.get('reason') or '当前安装方式不支持自动升级')
        if not st.get('update_available'):
            raise UpdateError('当前没有可用的新版本')
        if not st.get('can_apply'):
            raise UpdateError(st.get('blocked_reason') or '当前不能自动升级')
        if not st.get('latest_tag') or not st.get('remote_commit'):
            raise UpdateError('缺少版本标签信息，请重新检查更新')
        if current_version and st.get('current_version') and \
                current_version != st.get('current_version'):
            raise UpdateError('运行版本已变化，请重新检查更新')
        # UID/GID that the detached worker should run as
        job = _make_job(base, data_dir, st, reason)
        job_path = _file(data_dir, 'job.json')
        _write_json(job_path, job)
        try:
            os.chmod(job_path, 0o600)
        except OSError:
            pass
        op = {
            'id': job['id'],
            'state': 'queued',
            'reason': reason,
            'phase': '已排队',
            'message': '正在准备升级…',
            'target_version': job['target_version'],
            'from_version': job['from_version'],
            'target_tag': job['tag'],
            'target_commit': job['target_commit'],
            'started_at': _now(),
            'started_at_text': _text_time(_now()),
            'log_tail': '',
            'error': '',
        }
        write_operation(data_dir, op)
        try:
            _pid, how = _launch_detached(base, job_path)
            op = dict(op)
            op['launcher'] = how
            write_operation(data_dir, op)
        except Exception as e:
            op = dict(op)
            op.update({
                'state': 'failed',
                'error': _redact(str(e)),
                'finished_at': _now(),
                'finished_at_text': _text_time(_now()),
            })
            write_operation(data_dir, op)
            raise
        return get_snapshot(base=base, data_dir=data_dir, current_version=current_version)


def get_snapshot(base=None, data_dir=None, current_version=None, running_commit=''):
    base = base or default_base()
    data_dir = data_dir or _default_data_dir(base)
    st = read_status(data_dir)
    op = read_operation(data_dir)
    settings = read_settings(data_dir)
    # 顶层 version 以“正在运行的进程”为准；状态文件里的 current_version 可能是上一次
    # 检查时的值（或者刚从旧版本升级完还没重新检查）。
    cur_v = str(current_version or local_version(base) or st.get('current_version') or '')
    auto_due_at = 0
    if st.get('update_available') and settings.get('auto_apply') and st.get('can_apply'):
        since = float(st.get('available_since') or st.get('checked_at') or 0)
        auto_due_at = since + AUTO_GRACE if since else 0
    return {
        'ok': True,
        'current_version': cur_v,
        'current_commit': running_commit or '',
        'check': st,
        'operation': op,
        'settings': settings,
        'auto_due_at': auto_due_at,
        'auto_grace_seconds': AUTO_GRACE,
        'check_interval_seconds': CHECK_INTERVAL,
        'now': _now(),
    }


def maybe_auto_apply(base=None, data_dir=None, current_version=None):
    base = base or default_base()
    data_dir = data_dir or _default_data_dir(base)
    settings = read_settings(data_dir)
    if not settings.get('auto_apply'):
        return False
    st = read_status(data_dir)
    if not st.get('update_available') or not st.get('can_apply'):
        return False
    op = read_operation(data_dir)
    if active_operation(op):
        return False
    since = float(st.get('available_since') or st.get('checked_at') or 0)
    if not since or _now() < since + AUTO_GRACE:
        return False
    if op.get('state') == 'failed' and op.get('target_commit') == st.get('remote_commit'):
        if _now() - float(op.get('finished_at') or 0) < AUTO_RETRY_COOLDOWN:
            return False
    try:
        trigger_apply(reason='auto', base=base, data_dir=data_dir,
                      current_version=current_version or st.get('current_version'))
        log.info('自动升级已触发：%s', st.get('latest_tag'))
        return True
    except UpdateError as e:
        log.warning('自动升级触发失败：%s', e)
        return False


def _daemon_loop():
    base = default_base()
    data_dir = _default_data_dir(base)
    time.sleep(20)
    next_check = 0.0
    while True:
        try:
            reconcile_operation(data_dir)
            if _now() >= next_check:
                if not active_operation(read_operation(data_dir)):
                    perform_check(base=base, data_dir=data_dir)
                next_check = _now() + max(60, CHECK_INTERVAL)
            maybe_auto_apply(base=base, data_dir=data_dir)
        except Exception:  # noqa: BLE001
            log.exception('更新后台线程异常')
        time.sleep(30)


def _installed_support_base():
    return os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', '知识中枢')


def _new_launcher_sync_backup_dir(data_dir):
    """启动对账替换启动壳时的备份目录（可识别的 launcher-sync-*，不参与旧备份清理）。"""
    backups = os.path.join(data_dir, 'update', 'backups')
    os.makedirs(backups, exist_ok=True)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    for _ in range(20):
        path = os.path.join(backups, 'launcher-sync-%s-%s' %
                            (stamp, uuid.uuid4().hex[:6]))
        try:
            os.makedirs(path)
            return path
        except FileExistsError:
            continue
    raise UpdateError('无法创建启动壳对账备份目录')


def sync_installed_launcher(base, data_dir, current_version, force=False):
    """S-627：启动时对账已安装的 ~/Applications/知识中枢.app 启动壳。

    只有 base 的真实路径就是安装包版 Support 目录、App 是本产品时才同步；开发仓库
    运行不会碰生产安装的 App（force=True 仅测试用，跳过路径判断但仍校验 bundle id）。
    字节相同不动；不同则把旧 app 壳备份到 data_dir/update/backups/launcher-sync-* /
    launcher/ 下，再原子替换。不杀/不重开 UI，下次用户重开 App 即执行新壳。
    """
    import launcher_sync

    result = {'ok': True, 'changed': False, 'skipped': '', 'backup': '', 'executable': ''}
    if not force:
        try:
            same_base = (os.path.realpath(os.path.abspath(base)) ==
                         os.path.realpath(_installed_support_base()))
        except Exception:  # noqa: BLE001
            same_base = False
        if not same_base:
            result['skipped'] = 'not-installed-base'
            return result
    app = launcher_sync.default_app_path()
    try:
        ctx = launcher_sync.inspect_launcher(app)
    except launcher_sync.LauncherError as e:
        log.warning('启动核对启动壳跳过（%s）', e)
        result.update({'ok': False, 'skipped': 'invalid-launcher', 'error': str(e)})
        return result
    if ctx is None:
        result['skipped'] = 'not-our-app'
        return result
    if not ctx.get('exe_path'):
        result['skipped'] = 'no-executable-key'
        return result
    shell = os.path.join(base, 'mac', 'KBShell')
    if not os.path.lexists(shell):
        result['skipped'] = 'no-archived-shell'
        return result
    try:
        launcher_sync.validate_shell(shell)
    except launcher_sync.LauncherError as e:
        log.warning('启动核对启动壳跳过（归档壳无效）：%s', e)
        result.update({'ok': False, 'skipped': 'invalid-archived-shell',
                       'error': str(e)})
        return result
    exe = ctx['exe_path']
    result['executable'] = exe
    if launcher_sync.same_file_bytes(shell, exe):
        result['skipped'] = 'same'
        return result
    try:
        backup_dir = _new_launcher_sync_backup_dir(data_dir)
        res = launcher_sync.refresh_launcher(
            base, current_version, backup_dir=backup_dir, restore=False)
    except Exception as e:  # noqa: BLE001
        log.warning('启动核对启动壳失败（不影响本次启动）：%s', e)
        result.update({'ok': False, 'skipped': 'error', 'error': str(e)})
        return result
    result.update({
        'ok': bool(res.get('ok', True)),
        'changed': bool(res.get('replaced')),
        'backup': res.get('backup') or '',
    })
    if res.get('replaced'):
        log.info('启动壳已对账：%s 与 base/mac/KBShell 对齐（旧壳备份 %s）；'
                 '不重启、不关闭当前界面，下次重新打开 App 生效',
                 exe, res.get('backup') or backup_dir)
    return result


def start_daemon(base=None, data_dir=None):
    """启动后台检查线程（app 启动时调用；重复调用安全）。"""
    global _daemon_started
    if os.environ.get('KB_UPDATE_DISABLE') == '1':
        return False
    with _daemon_lock:
        if _daemon_started:
            return True
        _daemon_started = True
    if base or data_dir:
        # 目前生产只用默认路径；保留参数用于测试时显式关闭/定制
        log.warning('start_daemon 只使用默认路径（传入的 base/data_dir 被忽略）')
    try:
        sync_base = default_base()
        sync_installed_launcher(sync_base, _default_data_dir(sync_base),
                                local_version(sync_base))
    except Exception:  # noqa: BLE001
        log.exception('启动时对账应用启动壳失败')
    try:
        reconcile_operation(_default_data_dir())
    except Exception:  # noqa: BLE001
        log.exception('启动时核对升级任务失败')
    threading.Thread(target=_daemon_loop, name='kb-update-daemon', daemon=True).start()
    return True


def main(argv=None):
    """命令行入口（调试用）：python update_engine.py check|status|apply|auto-on|auto-off"""
    argv = argv or sys.argv[1:]
    cmd = argv[0] if argv else 'status'
    base = default_base()
    data_dir = _default_data_dir(base)
    if cmd == 'check':
        print(json.dumps(perform_check(base=base, data_dir=data_dir), ensure_ascii=False, indent=1))
    elif cmd == 'status':
        print(json.dumps(get_snapshot(base=base, data_dir=data_dir), ensure_ascii=False, indent=1))
    elif cmd == 'apply':
        print(json.dumps(trigger_apply(base=base, data_dir=data_dir), ensure_ascii=False, indent=1))
    elif cmd in ('auto-on', 'auto-off'):
        print(json.dumps(set_auto_apply(cmd == 'auto-on', data_dir=data_dir),
                         ensure_ascii=False, indent=1))
    else:
        raise SystemExit('用法: python update_engine.py check|status|apply|auto-on|auto-off')


if __name__ == '__main__':
    main()
