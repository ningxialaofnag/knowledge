#!/usr/bin/env python3
"""env_web.py — 「运行环境」页（/env 与 /api/env/*）：把安装器的能力做成按钮。

为什么需要这一页：
    macOS 版的发行包里**只有我们自己的代码**，Python 运行时、13 个依赖、91MB 向量
    模型都是装的时候现下。用户装到一半失败（断网、镜像挂了、磁盘满）时，如果只能
    回终端敲命令，这件事就变成"找维护者"。这一页让他自己在浏览器里就能看清缺什么、
    点一下补哪一块、失败时看到原始报错。

为什么按平台分三种形态（2026-12-13 修）：
    这一页原本只有一个形态——**macOS 安装器**。它把"Python 运行时"理解为包里自带的
    ``runtime/python/bin/python3``、把依赖清单里塞了 macOS 专属的 ``Vision`` 框架，
    在 Linux 上没有 ``sw_vers``、没有 ``shasum``。于是飞牛 NAS 上打开这一页看到的是
    "环境不完整 / Python 未安装 / 缺依赖"，而实际 venv 在、13 个依赖全可导入——全是
    假警报，而"一键安装"按钮点下去只会回一句"这个页面只对 macOS 版有效"。
    结论：**NAS 上的环境由应用安装包（fpk）维护**，页面只做只读体检，不给安装按钮；
    Windows 由 windows\\安装知识中枢.cmd 负责安装，本页只读体检；macOS 保持原样。

安全：
    能执行的命令是固定的（只有 install.sh，参数只有步骤白名单），前端传的 step
    只用来在字典里查一条写死的参数，不拼进命令行。非 macOS 平台直接拒绝 start()，
    "managed" 形态只跑只读的子进程（python -V / import 探针），不下载、不写盘。

为什么不在这个模块里重新实现安装：
    安装逻辑只有一份，就是 mac/install.sh。这里再写一遍"下 Python、建 venv、装依赖"
    必然和脚本走岔（两条路径、两次维护、两个不同的失败表现）。所以本模块只做三件事：
        1) 调 `install.sh --check --json` 拿结构化状态；
        2) 在后台跑 `install.sh`（子进程 + 日志文件），让按钮点了有进度；
        3) 把日志尾巴回给前端。
    安装器挂了，这里就什么都干不了——这是有意的，不是缺陷。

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


# ---------- 平台 ----------
def platform_key() -> str:
    """这台机器是什么平台——决定这一页表现成什么形态。

    macos / linux / windows / other 四种，对应三种页面形态：
        installer   macOS：包里没有 Python/依赖/模型，必须能在这补装
        managed     Linux（飞牛 NAS 等）/ Windows：由安装器备好，只读体检
        unsupported 其它平台：没有任何操作
    """
    if sys.platform == 'darwin':
        return 'macos'
    if sys.platform.startswith('linux'):
        return 'linux'
    if sys.platform.startswith('win'):
        return 'windows'
    return 'other'


# 非 macOS 的依赖清单：与 mac/install.sh 一致，但**去掉 Vision**——那是 macOS 的
# OCR 框架（pyobjc），Linux 上本来就没有，拿它判"缺依赖"是把 mac 的尺子用到 NAS 上。
NATIVE_MODS = ['flask', 'flask_cors', 'lancedb', 'pyarrow', 'numpy', 'scipy', 'pandas',
               'onnxruntime', 'tokenizers', 'jieba', 'rank_bm25', 'requests',
               'psutil', 'fitz', 'docx', 'openpyxl', 'pptx', 'mammoth',
               'qrcode', 'olefile', 'xlrd', 'markdown', 'pdfplumber', 'pypdf',
               'reportlab', 'PIL']


def _native_python() -> str:
    """本机跑**本程序**的解释器。

    优先用 ``sys.executable``：这个进程就是它拉起来的，它一定是那个正确的 venv。
    别去 BASE/venv 猜——fpk 安装时 venv 建在 ``<app>/var/venv``，代码在 ``<app>/kb/``，
    猜错一次的后果就是 2026-12-13 那个 bug 的翻版：明明 13 个库都能导入，页面报
    "缺 13 个"。（当时就是靠"拿包内代码 + 真实 venv 跑一遍"才发现的。）
    """
    if sys.executable and os.path.exists(sys.executable):
        return sys.executable
    py = os.path.join(BASE, 'venv', 'bin', 'python')
    return py if os.path.exists(py) else sys.executable


def _paddle_runtime_problem() -> str:
    """Windows 上先用和安装器/OCR 相同的 AVX 预检，避免把 DLL 初始化失败说成缺包。"""
    try:
        import paddle_boot  # noqa: PLC0415
        return paddle_boot.runtime_problem() or ''
    except Exception:  # noqa: BLE001 探针异常不能把环境页打挂
        return ''


def _native_check() -> dict:
    """非 macOS 的只读体检：不下载、不写盘，只回答"现在这几样到底能不能用"。

    为什么不复用 mac/install.sh --check：那个脚本按 macOS 写死了 sw_vers / shasum /
    Vision 和"独立 Python 运行时"的路径约定，在 Linux 上量出来的是错的东西。这里直接
    问本机的 venv：能不能跑、13 个库能不能 import、ONNX 文件在不在——这是唯一不会
    说谎的证据。
    """
    py = _native_python()
    plat = platform_key()
    is_windows = plat == 'windows'
    mods = list(NATIVE_MODS)
    ocr_problem = _paddle_runtime_problem() if is_windows else ''
    if is_windows and not ocr_problem:
        # Windows 没有系统 Vision，OCR 由 PaddleOCR 承担（S-662 安装清单）。
        # S-689：无 AVX 的模拟层先记成 OCR 不可用，不再把装好的 paddle 报成“缺 1 个”。
        mods += ['paddle', 'paddleocr']
    # "venv 在不在"要看两处：代码目录（源码/开发部署）与**当前进程是否就跑在 venv 里**
    # （fpk 安装：代码在 kb/，venv 在 var/venv；Windows 是 runtime/venv）。只看
    # BASE/venv 会把正常安装判成"没有环境"。
    in_venv = sys.prefix != getattr(sys, 'base_prefix', sys.prefix)
    if is_windows:
        venv = sys.prefix if in_venv else os.path.join(BASE, 'runtime', 'venv')
        venv_python = os.path.join(venv, 'Scripts', 'python.exe')
    else:
        venv = os.path.join(BASE, 'venv')
        venv_python = os.path.join(venv, 'bin', 'python')
    has_venv = os.path.exists(venv_python) or in_venv
    onnx = getattr(config, 'ONNX_MODEL_PATH', os.path.join(BASE, 'models/onnx/bge-small-zh-v1.5.onnx'))
    out = {
        'ok': True, 'platform': platform_key(), 'mode': 'managed',
        'arch': __import__('platform').machine(),
        'root': BASE, 'runtime': BASE, 'macos': '',
        'python': {'ok': False, 'version': None, 'path': py, 'size': 0},
        'venv': {'ok': has_venv, 'path': venv},
        'deps': {'ok': False, 'missing': list(mods), 'size': 235,
                 'total': len(mods)},
        'model': {'ok': os.path.exists(onnx), 'path': onnx, 'size': 91},
        'links': {'python': '', 'pypi': 'https://pypi.tuna.tsinghua.edu.cn/simple',
                  'model': 'https://modelscope.cn/models/Xenova/bge-small-zh-v1.5/files'},
    }
    if has_venv:
        try:
            r = subprocess.run([py, '-V'], capture_output=True, text=True, timeout=15)
            ver = (r.stdout or r.stderr or '').strip().replace('Python ', '').strip()
            if ver:
                out['python'] = {'ok': True, 'version': ver, 'path': py, 'size': 0}
        except Exception:  # noqa: BLE001
            pass
        code = (
            'import importlib, json\n'
            'mods = %r\n'
            'miss, why = [], []\n'
            'for m in mods:\n'
            '    try:\n'
            '        importlib.import_module(m)\n'
            '    except Exception as e:\n'
            '        miss.append(m); why.append(m + ": " + type(e).__name__)\n'
            'print(json.dumps({"missing": miss, "detail": why}))\n' % (mods,))
        try:
            r = subprocess.run([py, '-c', code], capture_output=True, text=True, timeout=90)
            raw = (r.stdout or '').strip().splitlines()
            data = json.loads(raw[-1]) if raw else {}
            miss = data.get('missing') or []
            out['deps'] = {'ok': not miss, 'missing': miss, 'size': 235,
                           'total': len(mods), 'detail': data.get('detail') or []}
        except subprocess.TimeoutExpired:
            out['deps'] = {'ok': False, 'missing': [], 'size': 235,
                           'total': len(NATIVE_MODS), 'error': '依赖探针超时（90 秒）'}
        except Exception as e:  # noqa: BLE001
            out['deps'] = {'ok': False, 'missing': [], 'size': 235,
                           'total': len(NATIVE_MODS), 'error': '依赖探针失败：%s' % str(e)[:160]}
    if is_windows:
        if ocr_problem:
            out['ocr'] = {'ok': False, 'problem': ocr_problem}
        else:
            missing_ocr = [m for m in ('paddle', 'paddleocr')
                           if m in (out['deps'].get('missing') or [])]
            out['ocr'] = {'ok': not missing_ocr,
                          'problem': ('PaddleOCR 依赖无法导入（' + '、'.join(missing_ocr) + '）'
                                      if missing_ocr else '')}
    out['ready'] = bool(out['deps']['ok'] and out['model']['ok']
                        and out.get('ocr', {'ok': True}).get('ok', True))
    return out


# ---------- 状态 ----------
def status(force: bool = False) -> dict:
    """体检并返回结构化状态。默认缓存 4 秒（页面 5 秒轮询一次）。"""
    now = time.time()
    if not force and _status_cache['data'] and now - _status_cache['ts'] < STATUS_TTL:
        return _status_cache['data']
    if platform_key() != 'macos':
        # NAS / 其他系统：环境由安装包维护，这里只读体检，绝不调安装器
        data = _native_check()
        _status_cache['ts'] = now
        _status_cache['data'] = data
        return data
    if not os.path.exists(INSTALLER):
        return {'ok': False, 'error': '安装器不存在：%s' % INSTALLER}
    try:
        r = subprocess.run(['/bin/bash', INSTALLER, '--check', '--json'],
                           capture_output=True, text=True, timeout=45)
        data = json.loads((r.stdout or '').strip() or '{}')
        data['ok'] = True
        data['platform'] = 'macos'
        data['mode'] = 'installer'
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
    plat = platform_key()
    if plat != 'macos':
        if plat == 'windows':
            return {'ok': False, 'error': 'Windows 的运行环境由 windows\\安装知识中枢.cmd '
                                          '安装或补装；本页只做只读体检。'}
        if plat in ('linux', 'other'):
            return {'ok': False, 'error': '本机的运行环境由应用安装包统一维护，不需要在这里装'
                                         '（要修复请到飞牛应用中心对「知识中枢」执行修复/重装）'}
        return {'ok': False, 'error': '本机系统（%s）没有知识中枢的发行版，无法安装' % plat}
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
