#!/usr/bin/env python3
"""env_web.py — 「运行环境」页（/env 与 /api/env/*）：把安装器的能力做成按钮。

为什么需要这一页：
    macOS 版的发行包里**只有我们自己的代码**，Python 运行时、13 个依赖、91MB 向量
    模型都是装的时候现下。用户装到一半失败（断网、镜像挂了、磁盘满）时，如果只能
    回终端敲命令，这件事就变成"找维护者"。这一页让他自己在浏览器里就能看清缺什么、
    点一下补哪一块、失败时看到原始报错。

为什么不在这个模块里重新实现安装：
    安装逻辑只有一份，就是 mac/install.sh。这里再写一遍"下 Python、建 venv、装依赖"
    必然和脚本走岔（两条路径、两次维护、两个不同的失败表现）。所以本模块只做三件事：
        1) 调 `install.sh --check --json` 拿结构化状态；
        2) 在后台跑 `install.sh`（子进程 + 日志文件），让按钮点了有进度；
        3) 把日志尾巴回给前端。
    安装器挂了，这里就什么都干不了——这是有意的，不是缺陷。

安全：
    能执行的命令是固定的（只有 install.sh，参数只有步骤白名单），前端传的 step
    只用来在字典里查一条写死的参数，不拼进命令行。

并发：
    同一时刻只允许一个安装任务。两个同时跑会抢同一个 venv 目录，表现是 pip 报
    "file in use" 这种看不懂的错，所以直接拒绝第二次点击。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time

import config

BASE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.join(BASE, 'mac', 'install.sh')
LOGDIR = getattr(config, 'LOG_DIR', os.path.join(BASE, 'logs'))
INSTALL_LOG = os.path.join(LOGDIR, 'install.log')

# 步骤白名单：前端只能点这些，参数在这里写死
STEPS = {
    'all':    [],                      # 一键：缺什么装什么
    'python': ['--step', 'python'],
    'venv':   ['--step', 'venv'],
    'deps':   ['--step', 'deps'],
    'model':  ['--step', 'model'],
    'verify': ['--step', 'verify'],
}
STEP_NAMES = {
    'all': '一键安装', 'python': 'Python 运行时', 'venv': '虚拟环境',
    'deps': 'Python 依赖', 'model': '向量模型', 'verify': '自检',
}

_lock = threading.Lock()
_proc = {'p': None, 'step': None, 'started': 0.0}
_status_cache = {'ts': 0.0, 'data': None}
STATUS_TTL = 4.0


# ---------- 状态 ----------
def status(force: bool = False) -> dict:
    """调安装器体检，返回结构化状态。默认缓存 4 秒（页面 5 秒轮询一次）。"""
    now = time.time()
    if not force and _status_cache['data'] and now - _status_cache['ts'] < STATUS_TTL:
        return _status_cache['data']
    if not os.path.exists(INSTALLER):
        return {'ok': False, 'error': '安装器不存在：%s' % INSTALLER}
    try:
        r = subprocess.run(['/bin/bash', INSTALLER, '--check', '--json'],
                           capture_output=True, text=True, timeout=45)
        data = json.loads((r.stdout or '').strip() or '{}')
        data['ok'] = True
    except subprocess.TimeoutExpired:
        return {'ok': False, 'error': '体检超时（45 秒）——机器可能在忙，稍后再刷新'}
    except Exception as e:  # noqa: BLE001
        return {'ok': False, 'error': '体检失败：%s' % str(e)[:200]}
    _status_cache['ts'] = now
    _status_cache['data'] = data
    return data


def _running() -> bool:
    p = _proc['p']
    return bool(p) and p.poll() is None


def state() -> dict:
    p = _proc['p']
    return {
        'running': _running(),
        'step': _proc['step'],
        'step_name': STEP_NAMES.get(_proc['step'] or '', ''),
        'rc': None if (p is None or p.poll() is None) else p.returncode,
        'elapsed_s': round(time.time() - _proc['started'], 1) if _proc['started'] else 0,
    }


def tail(lines: int = 120) -> list:
    try:
        with open(INSTALL_LOG, 'r', encoding='utf-8', errors='replace') as f:
            data = f.readlines()
        return [ln.rstrip('\n') for ln in data[-max(1, min(lines, 2000)):]]
    except FileNotFoundError:
        return []
    except Exception as e:  # noqa: BLE001
        return ['[读取日志失败] %s' % e]


# ---------- 动作 ----------
def start(step: str = 'all') -> dict:
    """后台跑安装器。返回 {ok, error?}。"""
    if sys.platform != 'darwin':
        return {'ok': False, 'error': '这个页面只对 macOS 版有效'}
    if step not in STEPS:
        return {'ok': False, 'error': '不认识的步骤：%s' % step[:40]}
    if not os.path.exists(INSTALLER):
        return {'ok': False, 'error': '安装器不存在：%s' % INSTALLER}
    with _lock:
        if _running():
            return {'ok': False, 'error': '已经有一个安装任务在跑（%s），等它结束'
                    % STEP_NAMES.get(_proc['step'] or '', _proc['step'] or '')}
        os.makedirs(LOGDIR, exist_ok=True)
        args = ['/bin/bash', INSTALLER, '--yes'] + STEPS[step]
        try:
            log = open(INSTALL_LOG, 'a', encoding='utf-8', errors='replace')
            log.write('\n\n===== %s  开始 %s =====\n'
                      % (time.strftime('%Y-%m-%d %H:%M:%S'), STEP_NAMES.get(step, step)))
            log.flush()
            p = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT,
                                 cwd=BASE, start_new_session=True)
        except Exception as e:  # noqa: BLE001
            return {'ok': False, 'error': '启动安装失败：%s' % str(e)[:200]}
        _proc.update(p=p, step=step, started=time.time())
        _status_cache['ts'] = 0.0   # 让下一次查询拿到新状态
        return {'ok': True, 'step': step}


def stop() -> dict:
    """中断当前安装（kill 整个进程组，别留下 pip 子进程继续写 venv）。"""
    with _lock:
        if not _running():
            return {'ok': False, 'error': '没有正在运行的安装任务'}
        p = _proc['p']
        try:
            os.killpg(os.getpgid(p.pid), 15)
            for _ in range(20):
                if p.poll() is not None:
                    break
                time.sleep(0.25)
            if p.poll() is None:
                os.killpg(os.getpgid(p.pid), 9)
        except Exception as e:  # noqa: BLE001
            return {'ok': False, 'error': '中断失败：%s' % str(e)[:200]}
        return {'ok': True}


# ---------- 路由 ----------
def register(app) -> None:
    from flask import Blueprint, jsonify, render_template, request

    bp = Blueprint('env_page', __name__)

    @bp.route('/env')
    def page():
        return render_template('env.html')

    @bp.route('/api/env/status')
    def api_status():
        force = request.args.get('force') in ('1', 'true', 'yes')
        st = status(force=force)
        out = {'ok': bool(st.get('ok')), **st, **state()}
        out['log_path'] = INSTALL_LOG
        out['steps'] = {k: STEP_NAMES[k] for k in STEPS}
        return jsonify(out)

    @bp.route('/api/env/install', methods=['POST'])
    def api_install():
        body = request.get_json(silent=True) or {}
        step = (body.get('step') or 'all').strip()
        r = start(step)
        return jsonify(r), (200 if r.get('ok') else 409)

    @bp.route('/api/env/stop', methods=['POST'])
    def api_stop():
        r = stop()
        return jsonify(r), (200 if r.get('ok') else 409)

    @bp.route('/api/env/log')
    def api_log():
        try:
            n = int(request.args.get('lines') or 120)
        except (TypeError, ValueError):
            n = 120
        return jsonify({'ok': True, 'lines': tail(n), **state()})

    app.register_blueprint(bp)
