"""文档管理 → 入库控制：查看暂停状态、暂停 / 恢复 / 立即检查入库。

只做控制面：暂停 = 数据目录写 .maintenance 标记并停止当前 bulk_ingest 分片；
恢复 = 清标记并立刻拉起既有入库守护；立即检查 = 拉起既有入库守护扫描文档库。
真正的解析、切块、向量入库仍由既有 bulk_ingest / night_run 流水线完成，
不新建队列、不常驻新进程、不新开端口。
"""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import time
from pathlib import Path

from quart import jsonify, request
from kb_core import config

from ..settings.audit import record as audit_record
from .common import has_rule, json_error

ROUTE_EXTENSION = 'product_user_ingest_control_routes'


def _base_dir() -> Path:
    # kb-next/src/langbot/pkg/product/web_user/this.py → 仓库根
    return Path(__file__).resolve().parents[6]


def _flag() -> Path:
    return Path(config.KB_DATA_ROOT) / '.maintenance'


def _read_flag() -> dict | None:
    path = _flag()
    if not path.exists():
        return None
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = 0.0
    try:
        note = path.read_text(encoding='utf-8', errors='replace').strip()[:200]
    except OSError:
        note = ''
    return {
        'since': mtime,
        'since_text': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(mtime)) if mtime else '',
        'note': note,
    }


def _ingest_pids() -> list[int]:
    """当前安装正在跑的 bulk_ingest 分片 PID。"""
    try:
        out = subprocess.run(
            ['ps', '-eo', 'pid=,args='], capture_output=True, text=True, timeout=10
        ).stdout
    except Exception:  # noqa: BLE001
        return []
    me = os.getpid()
    base = os.path.realpath(str(_base_dir()))
    pids: list[int] = []
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        try:
            pid = int(parts[0])
        except ValueError:
            continue
        args = parts[1]
        if pid == me or 'bulk_ingest.py' not in args:
            continue
        try:
            cwd = os.path.realpath(f'/proc/{pid}/cwd')
        except OSError:
            cwd = ''
        # 同一台机器可能装了两份；Linux 上按 cwd 只认本安装。拿不到 cwd 时
        # （macOS / 无权限）退回命令行包含 --shard 的既有口径。
        if cwd:
            if cwd != base and base not in cwd:
                continue
        elif '--shard' not in args:
            continue
        pids.append(pid)
    return pids


def _snapshot() -> dict:
    flag = _read_flag()
    pids = _ingest_pids()
    return {
        'ok': True,
        'paused': flag is not None,
        'flag': flag,
        'running': bool(pids),
        'ingest_processes': len(pids),
        'workdocs': config.KB_WORKDOCS_DIR,
    }


def _write_flag(note: str) -> None:
    path = _flag()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {note}\n', encoding='utf-8')


def _launch(task: str) -> None:
    root = _base_dir()
    script = root / 'deploy' / 'cron_task.sh'
    if not script.is_file():
        raise RuntimeError('找不到后台任务入口 deploy/cron_task.sh，请确认安装完整')
    env = os.environ.copy()
    if not env.get('KB_ENV_FILE'):
        # 应用中心版：TRIM_PKGETC 指向 @appconf/<app>，cron_task.sh 靠它读环境。
        getc = (env.get('TRIM_PKGETC') or '').strip()
        if getc:
            cand = Path(getc) / 'kb-agent.env'
            if cand.is_file():
                env['KB_ENV_FILE'] = str(cand)
    log_path = Path(config.KB_DATA_ROOT) / '.ingest_control.log'
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, 'ab') as log:
        subprocess.Popen(
            ['bash', str(script), task],
            cwd=str(root),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
            close_fds=True,
        )


def _write_guard():
    headers = request.headers
    if (headers.get('X-KB-Shell') or '').strip() == '1':
        return None
    if (headers.get('X-Requested-With') or '').strip() in {'kb-ingest', 'XMLHttpRequest'}:
        return None
    base = request.host_url.rstrip('/')
    origin = (headers.get('Origin') or '').strip().rstrip('/')
    if origin and origin == base:
        return None
    referer = (headers.get('Referer') or '').strip()
    if referer and (referer == base or referer.startswith(base + '/')):
        return None
    return json_error('缺少写操作标记，请从系统内文档管理页面操作', 403)


def _audit(ap, action: str):
    try:
        audit_record(ap, action=action, object_id='ingest', fields=())
    except Exception:  # noqa: BLE001 - 审计失败不阻断操作
        pass


def _pause_sync() -> dict:
    _write_flag('manual pause from ui')
    killed = 0
    for pid in _ingest_pids():
        try:
            os.kill(pid, signal.SIGTERM)
            killed += 1
        except OSError:
            pass
    snap = _snapshot()
    snap['stopped_processes'] = killed
    return snap


def _resume_sync() -> dict:
    try:
        _flag().unlink()
    except FileNotFoundError:
        pass
    _launch('ingest')
    return _snapshot()


def _kick_sync() -> dict:
    if _flag().exists():
        return {'ok': False, 'error': '入库已暂停，请先点「恢复入库」'}
    _launch('ingest')
    return {'ok': True, 'started': True, 'state': _snapshot()}


def register_routes(app, ap=None) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    if not has_rule(app, '/api/ingest/control'):
        @app.get('/api/ingest/control')
        async def user_ingest_control_status():
            try:
                return jsonify(await asyncio.to_thread(_snapshot))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'读取入库控制状态失败：{str(exc)[:160]}', 500)

    if not has_rule(app, '/api/ingest/pause', 'POST'):
        @app.post('/api/ingest/pause')
        async def user_ingest_pause():
            blocked = _write_guard()
            if blocked is not None:
                return blocked
            try:
                data = await asyncio.to_thread(_pause_sync)
                _audit(ap, 'ingest.pause')
                return jsonify(data)
            except Exception as exc:  # noqa: BLE001
                return json_error(f'暂停入库失败：{str(exc)[:160]}', 500)

    if not has_rule(app, '/api/ingest/resume', 'POST'):
        @app.post('/api/ingest/resume')
        async def user_ingest_resume():
            blocked = _write_guard()
            if blocked is not None:
                return blocked
            try:
                data = await asyncio.to_thread(_resume_sync)
                _audit(ap, 'ingest.resume')
                return jsonify(data)
            except Exception as exc:  # noqa: BLE001
                return json_error(f'恢复入库失败：{str(exc)[:160]}', 500)

    if not has_rule(app, '/api/ingest/kick', 'POST'):
        @app.post('/api/ingest/kick')
        async def user_ingest_kick():
            blocked = _write_guard()
            if blocked is not None:
                return blocked
            try:
                data = await asyncio.to_thread(_kick_sync)
                if not data.get('ok'):
                    return json_error(str(data.get('error') or '无法启动入库'), 409)
                _audit(ap, 'ingest.kick')
                return jsonify(data)
            except Exception as exc:  # noqa: BLE001
                return json_error(f'启动入库失败：{str(exc)[:160]}', 500)
