#!/usr/bin/env python3
"""跨设备对话来源：从 NAS/另一台电脑只读拉取 WorkBuddy、DSH 的本机会话。

设计（与用户 2026-12-26 讨论一致）：
- 知识中枢仍只在本机运行，不要求远端再装服务，也不使用 WorkBuddy 云端私有接口；
- 两种连接方式：
  1) folder：用户把 NAS 共享目录挂载到 Mac 后，填挂载后的本机路径；
  2) ssh：用系统 ssh（BatchMode，仅密钥/ssh-agent，不存密码）只读 tar 拉取；
- 远端原件不删除、不改名；拉回本机的副本放在 <知识根>/系统数据/远程同步/<来源>/
  再进入现有 WorkBuddy / DSH 对话导出与入库；
- 只拉对话需要的文件：WorkBuddy 的 projects/*/*.jsonl，DSH 的
  sessions/*/session-*/session.v4.jsonl.zstd；
- 失败/离线保留上一次成功的副本，状态写明 last_error，不冒充已同步；
- 豆包不需要在这里配置：登录账号后由豆包服务端接口同步，跨设备与客户端位置无关。
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import time
import uuid

import config

CONFIG_REL = os.path.join('系统数据', 'config', 'remote_sources.json')
STATE_REL = os.path.join('系统数据', 'remote_sync_state.json')
STAGE_REL = os.path.join('系统数据', '远程同步')
KINDS = ('workbuddy', 'dsh')
TRANSPORTS = ('folder', 'ssh')


def _root(root=None):
    root = root or getattr(config, 'KNOWLEDGE_ROOT', '') or ''
    return os.path.realpath(os.path.abspath(os.path.expanduser(str(root)))) if root else ''


def _config_path(root):
    return os.path.join(root, CONFIG_REL)


def _state_path(root):
    return os.path.join(root, STATE_REL)


def _write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _clean_source(raw: dict) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    sid = str(raw.get('id') or '').strip()
    if not sid:
        sid = 'rs-' + uuid.uuid4().hex[:10]
    if not all(c.isalnum() or c in '-_.' for c in sid) or len(sid) > 64:
        raise ValueError('来源 id 不合法')
    name = str(raw.get('name') or '').strip()
    if not name:
        raise ValueError('请填写来源名称（例如 NAS WorkBuddy）')
    kind = str(raw.get('kind') or '').strip().lower()
    if kind not in KINDS:
        raise ValueError('类型只能是 WorkBuddy 或 DSH')
    transport = str(raw.get('transport') or 'folder').strip().lower()
    if transport not in TRANSPORTS:
        raise ValueError('连接方式只能是挂载目录或 SSH')
    out = {
        'id': sid, 'name': name[:80], 'kind': kind, 'transport': transport,
        'enabled': bool(raw.get('enabled', True)),
        'path': '', 'host': '', 'port': 22, 'user': '', 'key': '', 'remote_path': '',
    }
    if transport == 'folder':
        path = str(raw.get('path') or '').strip()
        if not path or '\x00' in path or '\n' in path or '\r' in path:
            raise ValueError('请填写 NAS/另一台电脑共享目录挂载到本机后的路径')
        expanded = os.path.expanduser(path)
        if not os.path.isabs(expanded):
            raise ValueError('挂载后的本机路径要写绝对路径（例如 /Volumes/NAS/.../.workbuddy）')
        out['path'] = os.path.abspath(expanded)
    else:
        host = str(raw.get('host') or raw.get('user_at_host') or '').strip()
        if not host or any(ch.isspace() or ch in ';&|`$<>' for ch in host):
            raise ValueError('SSH 主机要填主机名/IP 或 ~/.ssh/config 里的 Host 别名')
        user = str(raw.get('user') or '').strip()
        if user and any(ch.isspace() or ch in ';&|`$<>' for ch in user):
            raise ValueError('SSH 用户名含非法字符')
        rpath = str(raw.get('remote_path') or '').strip()
        if not rpath or '\x00' in rpath or '\n' in rpath or '\r' in rpath:
            raise ValueError('请填写远端 WorkBuddy（.workbuddy）或 DSH（.dsh）目录的绝对路径')
        try:
            port = int(raw.get('port') or 22)
        except (TypeError, ValueError):
            raise ValueError('SSH 端口要是整数')
        if not (1 <= port <= 65535):
            raise ValueError('SSH 端口超出范围')
        key = str(raw.get('key') or '').strip()
        if key:
            key = os.path.abspath(os.path.expanduser(key))
            if not os.path.isfile(key):
                raise ValueError('SSH 私钥文件不存在：%s' % key)
        out.update({'host': host, 'user': user, 'port': port,
                    'remote_path': rpath, 'key': key})
    return out


def load_config(root=None):
    root = _root(root)
    if not root:
        return {'schema': 1, 'sources': []}
    try:
        with open(_config_path(root), encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    rows = data.get('sources') if isinstance(data, dict) else []
    out = []
    for row in rows if isinstance(rows, list) else []:
        try:
            out.append(_clean_source(row))
        except ValueError:
            # 离线时挂载目录可能暂时不存在，不能因此把旧配置整份弄丢
            if isinstance(row, dict):
                keep = {k: row.get(k) for k in (
                    'id', 'name', 'kind', 'transport', 'enabled', 'path',
                    'host', 'port', 'user', 'key', 'remote_path')}
                if keep.get('id') and keep.get('name') and keep.get('kind') in KINDS:
                    out.append(keep)
    return {'schema': 1, 'sources': out}


def save_config(root=None, data=None):
    root = _root(root)
    if not root:
        raise RuntimeError('还没有配置知识存储根目录')
    sources = []
    seen = set()
    for row in ((data or {}).get('sources') or []):
        src = _clean_source(row)
        if src['id'] in seen:
            raise ValueError('来源 id 重复：%s' % src['id'])
        seen.add(src['id'])
        sources.append(src)
    _write_json(_config_path(root), {'schema': 1, 'sources': sources})
    return {'schema': 1, 'sources': sources}


def upsert_source(root=None, source=None, delete_id=''):
    root = _root(root)
    data = load_config(root)
    if delete_id:
        data['sources'] = [s for s in data['sources'] if s.get('id') != delete_id]
        return save_config(root, data)
    src = _clean_source(source or {})
    old = {s.get('id'): s for s in data['sources']}
    old[src['id']] = src
    data['sources'] = list(old.values())
    return save_config(root, data)


def _stage_base(root):
    return os.path.join(root, STAGE_REL)


def source_stage(root, src):
    sid = ''.join(c if c.isalnum() or c in '-_.' else '_' for c in str(src.get('id') or ''))
    return os.path.join(_stage_base(root), sid)


def staged_homes(kind, root=None):
    """已成功拉取、可用于解析的 staging home 列表（每个含 projects/ 或 sessions/）。"""
    root = _root(root)
    if not root:
        return []
    out = []
    for src in load_config(root)['sources']:
        if not src.get('enabled', True) or src.get('kind') != kind:
            continue
        home = os.path.join(source_stage(root, src), 'home')
        need = 'projects' if kind == 'workbuddy' else 'sessions'
        if os.path.isdir(os.path.join(home, need)):
            out.append(home)
    return out


def _copy_workbuddy(src_path, home_new):
    projects = os.path.join(src_path, 'projects')
    if not os.path.isdir(projects):
        raise ValueError('这个目录下没有 projects/：%s（请选 WorkBuddy 的 .workbuddy 数据目录）' % src_path)
    out = 0
    for dp, dns, fns in os.walk(projects, followlinks=False):
        dns[:] = [d for d in dns if not os.path.islink(os.path.join(dp, d))]
        for fn in fns:
            if not fn.endswith('.jsonl'):
                continue
            full = os.path.join(dp, fn)
            if os.path.islink(full) or not os.path.isfile(full):
                continue
            rel = os.path.relpath(full, projects)
            dst = os.path.join(home_new, 'projects', rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(full, dst)
            out += 1
    return out


def _copy_dsh(src_path, home_new):
    sessions = os.path.join(src_path, 'sessions')
    if not os.path.isdir(sessions):
        raise ValueError('这个目录下没有 sessions/：%s（请选 DSH 的 .dsh 数据目录）' % src_path)
    out = 0
    import glob
    for full in glob.glob(os.path.join(sessions, '*', 'session-*', 'session.v4.jsonl.zstd')):
        if os.path.islink(full) or not os.path.isfile(full):
            continue
        rel = os.path.relpath(full, sessions)
        dst = os.path.join(home_new, 'sessions', rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(full, dst)
        out += 1
    return out


def _prune_stage(home_new, kind):
    """SSH tar 拉回后只保留对话入库需要的文件。"""
    if kind == 'workbuddy':
        projects = os.path.join(home_new, 'projects')
        if not os.path.isdir(projects):
            raise RuntimeError('远端没有 projects/（WorkBuddy 路径可能填错）')
        for dp, dns, fns in os.walk(projects, topdown=False):
            for fn in fns:
                if not fn.endswith('.jsonl'):
                    os.remove(os.path.join(dp, fn))
    else:
        sessions = os.path.join(home_new, 'sessions')
        if not os.path.isdir(sessions):
            raise RuntimeError('远端没有 sessions/（DSH 路径可能填错）')
        for dp, dns, fns in os.walk(sessions, topdown=False):
            for fn in fns:
                if fn != 'session.v4.jsonl.zstd':
                    os.remove(os.path.join(dp, fn))


def _ssh_tar(src, home_new, timeout=120):
    ssh = shutil.which('ssh')
    tar = shutil.which('tar')
    if not ssh or not tar:
        raise RuntimeError('本机缺少 ssh 或 tar，不能用 SSH 拉取')
    target = (src.get('user') + '@' if src.get('user') else '') + src.get('host', '')
    cmd = [ssh, '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
           '-o', 'StrictHostKeyChecking=accept-new', '-p', str(src.get('port') or 22)]
    if src.get('key'):
        cmd += ['-i', src['key']]
    cmd.append(target)
    sub = 'projects' if src.get('kind') == 'workbuddy' else 'sessions'
    rp = shlex.quote(str(src.get('remote_path') or ''))
    cmd.append('cd -- %s && tar -cf - %s' % (rp, sub))
    p1 = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    p2 = subprocess.Popen([tar, '-xf', '-', '-C', home_new],
                          stdin=p1.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p1.stdout:
        p1.stdout.close()
    try:
        _out2, err2 = p2.communicate(timeout=timeout)
        err1 = b''
        if p1.stderr:
            try:
                err1 = p1.stderr.read()
            except Exception:
                err1 = b''
        p1.wait(timeout=10)
    except subprocess.TimeoutExpired:
        for p in (p1, p2):
            try:
                p.kill()
            except Exception:
                pass
        raise RuntimeError('SSH 拉取超时（%ds），请检查 NAS/另一台电脑是否在线' % timeout)
    if p1.returncode != 0:
        msg = (err1 or b'').decode('utf-8', 'ignore').strip()[-300:]
        raise RuntimeError('SSH 拉取失败：%s' % (msg or ('rc=%s' % p1.returncode)))
    if p2.returncode != 0:
        msg = (err2 or b'').decode('utf-8', 'ignore').strip()[-300:]
        raise RuntimeError('解包远端对话失败：%s' % (msg or ('rc=%s' % p2.returncode)))


def _count_files(root):
    n = 0
    for _, _, fns in os.walk(root):
        n += len(fns)
    return n


def sync_source(root, src):
    root = _root(root)
    if not root:
        raise RuntimeError('还没有配置知识存储根目录')
    base = _stage_base(root)
    os.makedirs(base, exist_ok=True)
    final = source_stage(root, src)
    tmp = os.path.join(base, '.tmp-%s-%d-%d' % (src.get('id'), os.getpid(), int(time.time())))
    home_new = os.path.join(tmp, 'home')
    os.makedirs(home_new, exist_ok=True)
    started = time.time()
    try:
        if src.get('transport') == 'folder':
            path = src.get('path') or ''
            if not os.path.isdir(path):
                raise RuntimeError('挂载目录不存在/打不开：%s（NAS 离线或还没挂载？）' % path)
            if src.get('kind') == 'workbuddy':
                _copy_workbuddy(path, home_new)
            else:
                _copy_dsh(path, home_new)
        else:
            _ssh_tar(src, home_new)
            _prune_stage(home_new, src.get('kind'))
        files = _count_files(home_new)
        old = final + '.old-%d' % os.getpid()
        if os.path.exists(old):
            shutil.rmtree(old, ignore_errors=True)
        if os.path.exists(final):
            os.replace(final, old)
        os.replace(tmp, final)
        shutil.rmtree(old, ignore_errors=True)
        return {'ok': True, 'id': src.get('id'), 'name': src.get('name'),
                'kind': src.get('kind'), 'transport': src.get('transport'),
                'files': files, 'at': time.strftime('%Y-%m-%d %H:%M:%S'),
                'elapsed_sec': round(time.time() - started, 2), 'error': ''}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def load_state(root=None):
    root = _root(root)
    if not root:
        return {'sources': {}}
    try:
        with open(_state_path(root), encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {'sources': {}}
    except (OSError, ValueError):
        return {'sources': {}}


def sync_all(root=None, ids=None, timeout=None):
    root = _root(root)
    if not root:
        return {'ok': False, 'error': '还没有配置知识存储根目录', 'results': []}
    cfg = load_config(root)
    state = load_state(root)
    results = []
    want = set(ids) if ids else None
    for src in cfg['sources']:
        if not src.get('enabled', True):
            continue
        if want is not None and src.get('id') not in want:
            continue
        try:
            rec = sync_source(root, src)
        except Exception as e:  # noqa: BLE001
            rec = {'ok': False, 'id': src.get('id'), 'name': src.get('name'),
                   'kind': src.get('kind'), 'transport': src.get('transport'),
                   'files': 0, 'at': time.strftime('%Y-%m-%d %H:%M:%S'),
                   'elapsed_sec': 0, 'error': str(e)[:500]}
        # 成功时保留 staging；失败时若上次成功副本还在，状态里标明仍可用旧副本
        home = os.path.join(source_stage(root, src), 'home')
        rec['staged_exists'] = os.path.isdir(home)
        state.setdefault('sources', {})[src.get('id')] = rec
        results.append(rec)
    state['at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    state['all_ok'] = all(r.get('ok') for r in results) if results else True
    _write_json(_state_path(root), state)
    return {'ok': state['all_ok'], 'at': state['at'], 'results': results}


def public_status(root=None):
    root = _root(root)
    if not root:
        return {'ok': False, 'error': '还没有配置知识存储根目录', 'sources': [], 'results': {}}
    cfg = load_config(root)
    st = load_state(root).get('sources', {})
    out = []
    for src in cfg['sources']:
        home = os.path.join(source_stage(root, src), 'home')
        rec = dict(st.get(src.get('id')) or {})
        out.append({**src, 'last': rec,
                    'staged_exists': os.path.isdir(home),
                    'staged_files': _count_files(home) if os.path.isdir(home) else 0})
    return {'ok': True, 'sources': out, 'last_sync': load_state(root).get('at', ''),
            'all_ok': load_state(root).get('all_ok')}
