#!/usr/bin/env python3
"""windows/kbctl.py — Windows 本地服务控制器（S-661）。

对应 macOS 的 mac/env.mac.sh + mac/kbctl 和 Linux 的 deploy/restart_all.sh。
Windows 没有 bash/flock/systemd，所以用当前 Python 直接启动四个本地进程：

    app.py（旧站，默认 :8770）  api_server.py（检索 API，:8766）
    kb-next/main.py（新产品，:8771）  kb-next/gateway/kb_gateway.py（网关，:8765）

这不是 Windows 安装器或桌面壳，只是源码/运行时已经装好之后的服务启动入口，
让 Windows 也能“启动 / 停止 / 重启 / 看状态 / 看日志”。自动升级重启时由
deploy/self_update.py 调用本脚本的 restart。

边界：
- 只读现有的知识根指针，不新建、不猜一个不存在的知识根；知识根不可用时
  拒绝启动（与 mac/kbctl 一致，绝不把空挂载点或程序目录当知识根）。
- 进程脱离当前控制台，控制脚本退出后服务继续运行，服务输出写 <知识根>/日志 或
  程序目录 logs。
- 桌面窗口由 `windows/kbshell.py`（2.0.60，S-680）使用；这里仍是服务控制层。
  Windows 10/ARM64/32 位、OCR 与普通交互用户完整流程的验收边界见安装说明。
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import rag_utils as ru  # noqa: E402
import storage_root  # noqa: E402
from windows.console import use_compatible_stdio  # noqa: E402

APP_NAME = '知识中枢'
POINTER_NAME = '知识存储位置.txt'
DEFAULT_PORTS = {
    'http': 8765,
    'legacy': 8770,
    'api': 8766,
    'agent': 8771,
}
PORT_ORDER = ('http', 'legacy', 'api', 'agent')
PORT_ENV_KEYS = {
    'http': ('KB_HTTP_PORT',),
    'legacy': ('KB_LEGACY_PORT', 'RAG_PORT'),
    'api': ('RAG_API_PORT',),
    'agent': ('KB_AGENT_PORT',),
}
PORT_STATE_NAME = '服务端口.json'
SERVICE_ORDER = ('api', 'app', 'agent', 'gateway')


class KbctlError(RuntimeError):
    """可直接打印给用户的启动错误。"""


def _env_text(env, name, default=''):
    value = (env.get(name) or '').strip()
    return value or default


def app_data_dir(env=None) -> str:
    """Windows 应用级配置目录；允许 KB_APP_DATA_DIR 覆盖（测试/便携安装用）。"""
    env = os.environ if env is None else env
    override = _env_text(env, 'KB_APP_DATA_DIR')
    if override:
        return os.path.abspath(os.path.expanduser(override))
    appdata = _env_text(env, 'APPDATA')
    if appdata:
        return os.path.join(os.path.abspath(os.path.expanduser(appdata)), APP_NAME)
    return os.path.join(os.path.expanduser('~'), 'AppData', 'Roaming', APP_NAME)


def _read_pointer(path) -> str:
    try:
        with open(path, encoding='utf-8') as f:
            for line in f:
                value = line.strip()
                if value and not value.startswith('#'):
                    return value
    except OSError:
        pass
    return ''


def pointer_path(base=None, env=None) -> str:
    """应用级知识根指针路径：环境变量 > 已存在的应用级指针 > 程序目录指针。"""
    base = os.path.abspath(base or BASE)
    env = os.environ if env is None else env
    explicit = _env_text(env, 'KB_STORAGE_ROOT_FILE')
    if explicit:
        return os.path.abspath(os.path.expanduser(explicit))
    app_pointer = os.path.join(app_data_dir(env), POINTER_NAME)
    base_pointer = os.path.join(base, POINTER_NAME)
    if os.path.isfile(app_pointer):
        return app_pointer
    if os.path.isfile(base_pointer):
        return base_pointer
    return app_pointer


def _port(env, name, default) -> int:
    raw = _env_text(env, name, str(default))
    return _port_value(name, raw)


def _port_value(name, raw) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise KbctlError('%s 不是有效端口：%r' % (name, raw)) from exc
    if not (1 <= value <= 65535):
        raise KbctlError('%s 超出端口范围：%s' % (name, raw))
    return value


def _first_file(*paths) -> str:
    for path in paths:
        if os.path.isfile(path):
            return path
    return ''


def build_env(base=None, env=None) -> tuple[dict, dict]:
    """组织四个进程共用的环境变量；不启动进程、不创建目录。

    返回 (env, layout)。env 是传给子进程的副本；layout 含端口、解释器、日志目录。
    """
    base = os.path.abspath(base or BASE)
    env = dict(os.environ if env is None else env)

    http_port = _port(env, 'KB_HTTP_PORT', DEFAULT_PORTS['http'])
    legacy_raw = (_env_text(env, 'KB_LEGACY_PORT')
                  or _env_text(env, 'RAG_PORT', str(DEFAULT_PORTS['legacy'])))
    legacy_port = _port_value('KB_LEGACY_PORT/RAG_PORT', legacy_raw)
    api_port = _port(env, 'RAG_API_PORT', DEFAULT_PORTS['api'])
    agent_port = _port(env, 'KB_AGENT_PORT', DEFAULT_PORTS['agent'])
    # 兼容旧 self_update（2.0.54/55 的 worker 不能自身更新）：它误把 mac 的
    # `_restart_env` 套到 Windows 源码包（仓库里有 mac/），把 RAG_API_PORT 设成
    # verify 端口 +1（旧站 8770→8771），正好与默认 agent 8771 冲突（S-678）。
    # 新 self_update 已在 Windows 返回 None；这里对被旧 worker 传入的这一个
    # 冲突值回退 API 默认端口（8766），其它真正的端口冲突仍报错。
    if os.name == 'nt' and api_port == agent_port and env.get('RAG_API_PORT'):
        api_port = DEFAULT_PORTS['api']
    ports = {'http': http_port, 'legacy': legacy_port, 'api': api_port, 'agent': agent_port}
    if len(set(ports.values())) != len(ports):
        raise KbctlError('四个本地端口不能相同：%r' % ports)

    env.update({
        'KB_HTTP_PORT': str(http_port),
        'KB_LEGACY_PORT': str(legacy_port),
        'RAG_PORT': str(legacy_port),
        'RAG_API_PORT': str(api_port),
        'KB_AGENT_PORT': str(agent_port),
    })

    pointer = pointer_path(base, env)
    env['KB_STORAGE_ROOT_FILE'] = pointer
    root = _env_text(env, 'KB_KNOWLEDGE_ROOT') or _env_text(env, 'KB_STORAGE_ROOT')
    if not root:
        root = _read_pointer(pointer)
    if root:
        root = os.path.realpath(os.path.abspath(os.path.expanduser(root)))
        env['KB_KNOWLEDGE_ROOT'] = root
        env['KB_STORAGE_ROOT'] = root
        # 统一用 storage_root 的固定路径映射，避免与 mac/env.mac.sh 漂移。
        env.update(storage_root.env_for(root))
        env['KB_STORAGE_ROOT_FILE'] = pointer
    else:
        data = _env_text(env, 'RAG_DATA_DIR', os.path.join(base, 'data'))
        sources = _env_text(env, 'RAG_SOURCES_DIR', os.path.join(base, 'sources'))
        logs = (_env_text(env, 'KB_LOG_DIR')
                or _env_text(env, 'RAG_LOG_DIR', os.path.join(base, 'logs')))
        env.update({
            'RAG_DATA_DIR': data,
            'RAG_SOURCES_DIR': sources,
            'RAG_LOG_DIR': logs,
            'KB_DATA_DIR': data,
            'KB_SOURCES_DIR': sources,
            'KB_LOG_DIR': logs,
        })
        env.setdefault('KB_AGENT_HOME', os.path.join(data, 'agent'))
        env.setdefault('LANGBOT_DATA_ROOT', os.path.join(data, 'product'))
        env.setdefault('KB_AGENT_IM_INBOX', os.path.join(env['LANGBOT_DATA_ROOT'], 'im_inbox'))
        env.setdefault('RAG_WORKDOCS_DIR', os.path.join(sources, 'workdocs'))
        env.setdefault('RAG_WORKDOCS_LIST', os.path.join(base, '知识库位置.txt'))

    runtime = os.path.abspath(os.path.expanduser(
        _env_text(env, 'KB_RUNTIME_DIR', os.path.join(base, 'runtime'))))
    agent_root = os.path.abspath(os.path.expanduser(
        _env_text(env, 'KB_AGENT_ROOT', os.path.join(base, 'kb-next'))))
    agent_venv = os.path.abspath(os.path.expanduser(
        _env_text(env, 'KB_AGENT_VENV', os.path.join(runtime, 'agent-venv'))))
    env.update({
        'KB_RUNTIME_DIR': runtime,
        'KB_AGENT_ROOT': agent_root,
        'KB_AGENT_VENV': agent_venv,
        'KB_PROFILE': _env_text(env, 'KB_PROFILE', 'prod'),
        'RAG_HOST': _env_text(env, 'RAG_HOST', '127.0.0.1'),
        'RAG_EMBED_DEVICE': _env_text(env, 'RAG_EMBED_DEVICE', 'cpu'),
        'RAG_QUERY_ENCODER': _env_text(env, 'RAG_QUERY_ENCODER', 'onnx'),
        'OMP_NUM_THREADS': _env_text(env, 'OMP_NUM_THREADS', '4'),
        'HF_HUB_OFFLINE': '1',
        'PYTHONUNBUFFERED': '1',
        'TOKENIZERS_PARALLELISM': 'false',
        'KB_TEMP_LIMIT': _env_text(env, 'KB_TEMP_LIMIT', '0'),
        'KB_COOL_TEMP': _env_text(env, 'KB_COOL_TEMP', '0'),
        'KB_RESUME_TEMP': _env_text(env, 'KB_RESUME_TEMP', '0'),
        'KB_TEMP_RAW_ABORT': _env_text(env, 'KB_TEMP_RAW_ABORT', '0'),
        'KB_DIRSYNC_IN_APP': '0',
        'KB_WORKBUDDY_LIVE': _env_text(env, 'KB_WORKBUDDY_LIVE', '1'),
        'KB_COMPILE_KICK_WATCH': _env_text(env, 'KB_COMPILE_KICK_WATCH', '1'),
    })

    # 服务只在本机回环通信：清掉继承的代理，和 mac/env.mac.sh 保持一致。
    for key in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'):
        env.pop(key, None)
    env['no_proxy'] = '*'
    env['NO_PROXY'] = '*'

    models = _env_text(env, 'KB_MODELS_DIR')
    if not models:
        runtime_onnx = os.path.join(runtime, 'models', 'onnx', 'bge-small-zh-v1.5.onnx')
        models = os.path.join(runtime, 'models') if os.path.isfile(runtime_onnx) \
            else os.path.join(base, 'models')
    models = os.path.abspath(os.path.expanduser(models))
    env['KB_MODELS_DIR'] = models
    if not env.get('RAG_MODEL_PATH'):
        env['RAG_MODEL_PATH'] = os.path.join(
            models, 'models', 'AI-ModelScope--bge-small-zh-v1.5', 'snapshots', 'master')
    if not env.get('RAG_ONNX_MODEL'):
        env['RAG_ONNX_MODEL'] = os.path.join(models, 'onnx', 'bge-small-zh-v1.5.onnx')
    env.setdefault('KB_MODEL_PATH', env['RAG_MODEL_PATH'])
    env.setdefault('KB_ONNX_MODEL', env['RAG_ONNX_MODEL'])

    main_py = _env_text(env, 'KB_PY')
    if not main_py:
        main_py = _first_file(
            os.path.join(runtime, 'venv', 'Scripts', 'python.exe'),
            os.path.join(base, 'venv', 'Scripts', 'python.exe'),
        ) or sys.executable
    agent_py = _env_text(env, 'KB_AGENT_PY')
    if not agent_py:
        agent_py = _first_file(
            os.path.join(agent_venv, 'Scripts', 'python.exe'),
            os.path.join(agent_root, '.venv', 'Scripts', 'python.exe'),
        ) or main_py
    env['KB_PY'] = os.path.abspath(main_py)
    env['KB_AGENT_PY'] = os.path.abspath(agent_py)

    layout = {
        'base': base,
        'root': root,
        'pointer': pointer,
        'runtime_dir': runtime,
        'agent_root': agent_root,
        'python': env['KB_PY'],
        'agent_python': env['KB_AGENT_PY'],
        'models_dir': models,
        'log_dir': env.get('KB_LOG_DIR') or os.path.join(base, 'logs'),
        'ports': ports,
    }
    return env, layout


def validate_root(layout) -> str:
    """知识根已配置但不可用时返回错误文本；未配置旧布局返回空串。"""
    root = layout.get('root') or ''
    if not root:
        return ''
    if not os.path.isdir(root):
        return ('知识存储目录不存在：%s（移动盘可能没接上）；未启动，未回落写程序目录'
                % root)
    if not os.access(root, os.W_OK):
        return '知识存储目录不可写：%s；未启动' % root
    return ''


def service_specs(layout, env) -> list[dict]:
    """返回四个服务进程的启动契约，顺序为 api/app/agent/gateway。"""
    base = layout['base']
    agent_root = layout['agent_root']
    ports = layout['ports']
    log_dir = layout['log_dir']
    main_py = layout['python']
    agent_py = layout['agent_python']

    old_pythonpath = env.get('PYTHONPATH') or ''
    agent_paths = [
        os.path.join(agent_root, 'src'),
        os.path.join(agent_root, 'sdk', 'src'),
        base,
    ]
    if old_pythonpath:
        agent_paths.append(old_pythonpath)
    agent_env = dict(env)
    agent_env.update({
        'PYTHONPATH': os.pathsep.join(agent_paths),
        'PRODUCT_HOST': '127.0.0.1',
        'PRODUCT_PORT': str(ports['agent']),
        'PLUGIN__ENABLE': _env_text(env, 'PLUGIN__ENABLE', 'true'),
        'SYSTEM__ENABLE_ACCESS_CONTROL': _env_text(
            env, 'SYSTEM__ENABLE_ACCESS_CONTROL', 'false'),
        'BOX__ENABLED': _env_text(env, 'BOX__ENABLED', 'false'),
    })
    gateway_env = dict(env)
    gateway_env.update({
        'PRODUCT_PORT': str(ports['agent']),
        'KB_LEGACY_PORT': str(ports['legacy']),
        'KB_GATEWAY_PREFIX': _env_text(env, 'KB_GATEWAY_PREFIX', '/app/kb-agent'),
        'KB_GATEWAY_TCP_HOST': '127.0.0.1',
        'KB_GATEWAY_TCP_PORT': str(ports['http']),
    })

    def spec(name, port, script, python, args=(), cwd=base, extra_env=None):
        return {
            'name': name,
            'port': port,
            'script': script,
            'python': python,
            'args': list(args),
            'cwd': cwd,
            'log': os.path.join(log_dir, name + '.log'),
            'pidfile': os.path.join(log_dir, 'win-%s-%s.pid' % (name, port)),
            'env': extra_env if extra_env is not None else env,
        }

    return [
        spec('api', ports['api'], os.path.join(base, 'api_server.py'), main_py),
        spec('app', ports['legacy'], os.path.join(base, 'app.py'), main_py),
        spec(
            'agent', ports['agent'], os.path.join(agent_root, 'main.py'), agent_py,
            args=('--host', '127.0.0.1', '--port', str(ports['agent']), '--profile', 'prod'),
            cwd=agent_root, extra_env=agent_env),
        spec(
            'gateway', ports['http'],
            os.path.join(agent_root, 'gateway', 'kb_gateway.py'), agent_py,
            args=('--prefix=' + gateway_env['KB_GATEWAY_PREFIX'],), extra_env=gateway_env),
    ]


def ensure_runtime_dirs(layout, env) -> None:
    """只在实际启动前建目录；知识根无效时绝不调用。"""
    if validate_root(layout):
        return
    # 只建已经解析出的派生路径；不碰知识根以外、也没有把空挂载点变成目录。
    for key in ('KB_LOG_DIR', 'KB_DATA_DIR', 'KB_SOURCES_DIR', 'KB_WORKDOCS_DIR',
                'KB_ORGANIZED_DIR', 'KB_OUTPUT_DIR'):
        path = env.get(key)
        if path:
            os.makedirs(path, exist_ok=True)


def preflight(specs) -> list[str]:
    missing = []
    for spec in specs:
        for label, path in (('解释器', spec['python']), ('脚本', spec['script'])):
            if not os.path.isfile(path):
                missing.append('%s: %s=%s' % (spec['name'], label, path))
    return missing


def _health_opener():
    # 不用环境代理访问本机；Windows 上系统代理经常把 127.0.0.1 也接走。
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def healthy(port, timeout=1.5) -> bool:
    url = 'http://127.0.0.1:%s/health' % int(port)
    try:
        with _health_opener().open(url, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode('utf-8'))
        return isinstance(data, dict) and data.get('status') == 'ok'
    except (OSError, ValueError, urllib.error.URLError):
        return False


def _read_pidfile(path):
    try:
        with open(path, encoding='utf-8') as f:
            return int(f.read().strip().split()[0])
    except (OSError, ValueError, IndexError):
        return 0


def _write_pidfile(path, pid):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(str(int(pid)) + '\n')


def _remove_pidfile(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _proc_matches(pid, script) -> bool:
    """确认 pid 确实是预期脚本，避免端口/pid 复用时误杀别的进程。"""
    try:
        import psutil
        proc = psutil.Process(int(pid))
        if not proc.is_running():
            return False
        cmd = proc.cmdline()
        needle = os.path.basename(script).lower()
        return bool(cmd) and needle in ' '.join(cmd).lower()
    except Exception:  # noqa: BLE001 读不到命令行时宁可不认它
        return False


def _pid_on_port(port):
    try:
        import psutil
        for conn in psutil.net_connections(kind='inet'):
            if (conn.status == psutil.CONN_LISTEN and conn.laddr
                    and int(conn.laddr.port) == int(port) and conn.pid):
                return int(conn.pid)
    except Exception:  # noqa: BLE001
        pass
    return 0


def find_pid(spec) -> int:
    pid = _read_pidfile(spec['pidfile'])
    if pid and _proc_matches(pid, spec['script']):
        return pid
    pid = _pid_on_port(spec['port'])
    if pid and _proc_matches(pid, spec['script']):
        return pid
    return 0


def _explicit_port_override(env) -> bool:
    for names in PORT_ENV_KEYS.values():
        if any((env.get(name) or '').strip() for name in names):
            return True
    return False


def _with_ports(env, ports) -> dict:
    out = dict(env)
    out['KB_HTTP_PORT'] = str(ports['http'])
    out['KB_LEGACY_PORT'] = str(ports['legacy'])
    out['RAG_PORT'] = str(ports['legacy'])
    out['RAG_API_PORT'] = str(ports['api'])
    out['KB_AGENT_PORT'] = str(ports['agent'])
    return out


def port_state_path(env=None) -> str:
    return os.path.join(app_data_dir(env), PORT_STATE_NAME)


def _read_port_state(env) -> dict:
    try:
        with open(port_state_path(env), encoding='utf-8') as f:
            data = json.load(f)
        ports = data.get('ports') if isinstance(data, dict) else None
        if not isinstance(ports, dict):
            return {}
        out = {role: int(ports[role]) for role in PORT_ORDER}
        if any(not (1 <= p <= 65535) for p in out.values()):
            return {}
        if len(set(out.values())) != len(PORT_ORDER):
            return {}
        return out
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def _write_port_state(env, ports) -> None:
    path = port_state_path(env)
    tmp = path + '.%d.tmp' % os.getpid()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'version': 1, 'ports': ports}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except OSError as exc:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise KbctlError('无法保存端口选择：%s（%s）' % (path, exc)) from exc


def _port_bindable(port, host='127.0.0.1') -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((host, int(port)))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def choose_free_ports(is_free=None) -> dict:
    """按默认端口逐个向后找空闲端口；四角色互不重复。"""
    check = is_free or _port_bindable
    used = set()
    chosen = {}
    for role in PORT_ORDER:
        port = DEFAULT_PORTS[role]
        while port <= 65535:
            if port not in used and check(port):
                chosen[role] = port
                used.add(port)
                break
            port += 1
        if role not in chosen:
            raise KbctlError('没有可用的本地端口（%s 起扫描到 65535）' % role)
    return chosen


def load_ports(base=None, env=None) -> tuple[dict, dict]:
    """只读取/解析当前端口，不重新挑选；用于 status/stop/logs。"""
    env = dict(os.environ if env is None else env)
    if not _explicit_port_override(env):
        state = _read_port_state(env)
        if state:
            env = _with_ports(env, state)
    return build_env(base, env)


def prepare_ports(base=None, env=None, *, is_free=None, pid_finder=None) -> tuple[dict, dict]:
    """为 start/restart 选择可用端口。

    有显式 KB_*/RAG_* 端口时完全尊重显式值（升级 worker 会传）；否则：
    - 若上次保存的端口上仍有我们的服务，沿用，保证 status/stop/UI 能找到；
    - 若没有任何服务在跑，从默认端口起扫描空闲端口，保证 8765 被输入法/浏览器
      等其它程序占用时不会直接启动失败（S-681，Windows 11 实测 BaiduPinyin 占 8765）。
    """
    env = dict(os.environ if env is None else env)
    if _explicit_port_override(env):
        return build_env(base, env)
    finder = pid_finder or find_pid
    state = _read_port_state(env)
    if state:
        try:
            env_state = _with_ports(env, state)
            env_tmp, layout_tmp = build_env(base, env_state)
            specs = service_specs(layout_tmp, env_tmp)
            if any(finder(spec) for spec in specs):
                return env_tmp, layout_tmp
        except KbctlError:
            pass
    chosen = choose_free_ports(is_free)
    _write_port_state(env, chosen)
    return build_env(base, _with_ports(env, chosen))


def _spawn(spec):
    os.makedirs(os.path.dirname(spec['log']), exist_ok=True)
    with open(spec['log'], 'ab') as logf:
        proc = subprocess.Popen(
            [spec['python'], spec['script'], *spec['args']],
            cwd=spec['cwd'], env=spec['env'], stdin=subprocess.DEVNULL,
            stdout=logf, stderr=subprocess.STDOUT, close_fds=True,
            **ru.detached_process_kwargs())
    _write_pidfile(spec['pidfile'], proc.pid)
    return proc


def _caller_guard(psutil):
    """当前 kbctl 调用链（自己与所有祖先）的 pid。

    自升级时进程树是 app → self_update worker → kbctl restart。停止 app
    不能把调用它的 worker 或 kbctl 自己当成“子进程”一起 terminate；否则
    更新还没重启完，worker 就死了（S-664）。只保护这条祖先链，app 这个
    根对象仍由 _stop_one 按原流程停止。
    """
    guard = {os.getpid()}
    try:
        guard.update(p.pid for p in psutil.Process(os.getpid()).parents())
    except Exception:  # noqa: BLE001 读不到祖先时至少保护自己
        pass
    return guard


def _tail(path, n=25) -> str:
    try:
        with open(path, 'rb') as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 16000))
            lines = f.read().decode('utf-8', 'replace').splitlines()
        return '\n'.join(lines[-n:])
    except OSError:
        return ''


def _wait_services(entries, timeout=240) -> bool:
    """entries: [{'spec': spec, 'proc': Popen|None}]；同时等所有服务健康。"""
    deadline = time.monotonic() + timeout
    pending = list(entries)
    while pending and time.monotonic() < deadline:
        for entry in list(pending):
            spec = entry['spec']
            if healthy(spec['port']):
                print('[kbctl] %s 就绪 http://127.0.0.1:%s/' % (spec['name'], spec['port']))
                pending.remove(entry)
                continue
            proc = entry.get('proc')
            if proc is not None and proc.poll() is not None:
                print('[kbctl] %s 进程已退出（rc=%s），日志末尾：' % (spec['name'], proc.returncode),
                      file=sys.stderr)
                print(_tail(spec['log'], 30), file=sys.stderr)
                return False
        if pending:
            time.sleep(0.5)
    for entry in pending:
        spec = entry['spec']
        print('[kbctl] %s 健康检查超时（:%s），日志末尾：' % (spec['name'], spec['port']),
              file=sys.stderr)
        print(_tail(spec['log'], 30), file=sys.stderr)
    return not pending


def _start_group(entries, timeout) -> bool:
    for entry in entries:
        spec = entry['spec']
        if healthy(spec['port']):
            print('[kbctl] %s 已在 :%s 正常' % (spec['name'], spec['port']))
            entry['proc'] = None
            continue
        existing = find_pid(spec)
        if existing:
            print('[kbctl] %s 已存在 pid=%s，等待健康检查…' % (spec['name'], existing))
            entry['proc'] = None
        else:
            _remove_pidfile(spec['pidfile'])
            try:
                proc = _spawn(spec)
            except OSError as exc:
                print('[kbctl] 拉起 %s 失败：%s' % (spec['name'], exc), file=sys.stderr)
                return False
            entry['proc'] = proc
            print('[kbctl] %s 已拉起 pid=%s，等健康检查…' % (spec['name'], proc.pid))
    return _wait_services(entries, timeout)


def _stop_one(spec) -> bool:
    pid = find_pid(spec)
    if not pid:
        _remove_pidfile(spec['pidfile'])
        print('[kbctl] %s 没在跑' % spec['name'])
        return True
    try:
        import psutil
        proc = psutil.Process(pid)
        guard = _caller_guard(psutil)
        # 自升级 worker 是 app 的子孙，却必须活得比这次 stop/start 更久；
        # 否则 kbctl 在停止 app 的瞬间把调用者一起杀掉（S-664）。
        children = [p for p in proc.children(recursive=True) if p.pid not in guard]
    except Exception as exc:  # noqa: BLE001
        print('[kbctl] 停止 %s 失败：%s' % (spec['name'], exc), file=sys.stderr)
        return False
    print('[kbctl] 停止 %s pid=%s' % (spec['name'], pid))
    procs = [proc] + list(reversed(children))
    for p in procs:
        try:
            p.terminate()
        except Exception:  # noqa: BLE001
            pass
    deadline = time.monotonic() + 30
    for p in procs:
        while time.monotonic() < deadline:
            try:
                # 先看是否已经退出：psutil.wait() 在 POSIX 上对“非自己子进程”
                # 会一直等到 timeout（测试里的 app 就是调用者的祖先），已退出时
                # 不该白等 30 秒。仍在跑时用短 wait 回收自己的子进程并轮询。
                if not p.is_running() or p.status() == psutil.STATUS_ZOMBIE:
                    break
            except Exception:  # noqa: BLE001 已退出/进程消失
                break
            try:
                p.wait(timeout=max(0.05, min(0.2, deadline - time.monotonic())))
            except Exception:  # noqa: BLE001 非子进程/超时都继续核对
                pass
    alive = []
    for p in procs:
        try:
            if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                alive.append(p)
        except Exception:  # noqa: BLE001 已退出
            pass
    if alive:
        print('[kbctl] %s 30 秒没退，强杀' % spec['name'])
        for p in alive:
            try:
                p.kill()
            except Exception:  # noqa: BLE001
                pass
    _remove_pidfile(spec['pidfile'])
    return True


def start(layout, specs, env) -> int:
    err = validate_root(layout)
    if err:
        print('[kbctl] ' + err, file=sys.stderr)
        return 1
    ensure_runtime_dirs(layout, env)
    missing = preflight(specs)
    if missing:
        print('[kbctl] 缺少运行环境或代码：\n  ' + '\n  '.join(missing), file=sys.stderr)
        return 1
    core = specs[:3]
    gw = specs[3]
    ok = _start_group([{'spec': s, 'proc': None} for s in core], timeout=240)
    if not ok:
        return 1
    return 0 if _start_group([{'spec': gw, 'proc': None}], timeout=45) else 1


def stop(layout, specs) -> int:
    for spec in reversed(specs):
        if not _stop_one(spec):
            return 1
    return 0


def status(layout, specs) -> int:
    err = validate_root(layout)
    if err:
        print('[kbctl] ' + err)
    print('[kbctl] 知识根：%s' % (layout.get('root') or layout['base'] + '（旧布局）'))
    unhealthy = False
    for spec in specs:
        pid = find_pid(spec)
        ok = healthy(spec['port'])
        if not ok:
            unhealthy = True
        mark = '正常' if ok else ('进程在但不健康' if pid else '未运行')
        print('%-8s :%-5s pid=%-8s %s' % (
            spec['name'], spec['port'], pid or '-', mark))
    # 查看状态.cmd 仅在非零时 pause。服务未运行/不健康也必须返回非零，否则
    # 双击脚本时窗口立刻关闭，用户在最需要看状态的时候看不到任何输出（S-668）。
    return 1 if (err or unhealthy) else 0


def logs(layout, specs, name) -> int:
    match = next((s for s in specs if s['name'] == name), None)
    if not match:
        print('[kbctl] 未知服务：%s（可选 %s）' % (name, '/'.join(SERVICE_ORDER)),
              file=sys.stderr)
        return 2
    text = _tail(match['log'], 80)
    if not text:
        print('[kbctl] 日志为空或不存在：%s' % match['log'], file=sys.stderr)
        return 1
    print(text)
    return 0


def main(argv=None) -> int:
    use_compatible_stdio()
    ap = argparse.ArgumentParser(
        description='知识中枢 Windows 本地服务控制器（启动/停止/重启/状态/日志）')
    ap.add_argument('cmd', nargs='?', default='status',
                    choices=('start', 'stop', 'restart', 'status', 'logs'))
    ap.add_argument('service', nargs='?', default='app', choices=SERVICE_ORDER,
                    help='logs 时要看的服务（默认 app）')
    ns = ap.parse_args(argv)
    try:
        if ns.cmd in ('start', 'restart'):
            env, layout = prepare_ports(BASE)
        else:
            env, layout = load_ports(BASE)
        specs = service_specs(layout, env)
    except KbctlError as exc:
        print('[kbctl] %s' % exc, file=sys.stderr)
        return 2
    if ns.cmd == 'status':
        return status(layout, specs)
    if ns.cmd == 'logs':
        return logs(layout, specs, ns.service)
    err = validate_root(layout)
    if err:
        print('[kbctl] ' + err, file=sys.stderr)
        return 1
    ensure_runtime_dirs(layout, env)
    try:
        with ru.FileLock(os.path.join(layout['log_dir'], '.kbctl.lock'), timeout=30):
            if ns.cmd == 'start':
                return start(layout, specs, env)
            if ns.cmd == 'stop':
                return stop(layout, specs)
            rc = stop(layout, specs)
            if rc != 0:
                return rc
            return start(layout, specs, env)
    except TimeoutError as exc:
        print('[kbctl] 另一个控制流程正在跑：%s' % exc, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
