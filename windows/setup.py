#!/usr/bin/env python3
"""windows/setup.py — 知识中枢 Windows 首次安装器（S-662）。

只使用标准库，在 Windows 上运行（需要 64 位 Python 3.12）。它做五件事：

1. 先让用户选定知识存储目录（也可以用 --root 指定，--yes 使用默认目录）；
2. 在 runtime/venv 与 runtime/agent-venv 建两个虚拟环境；
3. 按 requirements-windows.txt 与 requirements-agent.txt 装依赖；
4. 下载并校验向量模型（ONNX 与 tokenizer），再实际跑一次编码自检；
5. 调用 windows/kbctl.py start，启动 Windows 桌面窗口（WebView2）；窗口壳不可用时
   回退到 http://127.0.0.1:8765/ 浏览器。

这一步只解决「拿到 Windows 源码归档后能装起来、能启动」。它不改系统 Python、
不需要管理员权限、不需要 bash/git；安装器本身仍待 Windows 实机验收。
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import struct
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import paddle_boot  # noqa: E402
import storage_root  # noqa: E402
from windows import kbctl  # noqa: E402
from windows.console import use_utf8_stdio  # noqa: E402

APP_NAME = '知识中枢'
DEFAULT_ROOT_NAME = '知识中枢资料'

# 与 mac/install.sh 保持一致：同一个公开来源、同一份 SHA-256。
MS_BASE = ('https://modelscope.cn/api/v1/models/Xenova/bge-small-zh-v1.5/'
           'repo?Revision=master&FilePath=')
SHA_ONNX = '69a0b846f4f116b5e6aabf9546ea6754d02264f3211a13a1bd69b31b8040749a'
SHA_TOKENIZER = '48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26'
ONNX_NAME = 'bge-small-zh-v1.5.onnx'
TOKEN_DIR = Path('models') / 'AI-ModelScope--bge-small-zh-v1.5' / 'snapshots' / 'master'

PYPI_MIRRORS = (
    'https://pypi.tuna.tsinghua.edu.cn/simple',
    'https://mirrors.aliyun.com/pypi/simple',
    'https://pypi.org/simple',
)

BASE_MODULES = (
    'flask', 'flask_cors', 'lancedb', 'pyarrow', 'numpy', 'scipy', 'pandas',
    'onnxruntime', 'tokenizers', 'jieba', 'rank_bm25', 'requests', 'psutil', 'webview',
    'docx', 'openpyxl', 'pptx', 'mammoth', 'fitz', 'qrcode', 'olefile',
    'xlrd', 'markdown', 'pdfplumber', 'pypdf', 'reportlab', 'PIL',
    'paddle', 'paddleocr',
)
# 不能拿 langbot / langbot_plugin 当依赖探针：_agent_env() 会把 kb-next/src 与
# kb-next/sdk/src 放进 PYTHONPATH，全新 venv 也能 find_spec 到源码，于是首次
# 安装会跳过 requirements-agent.txt（S-665）。这里只查第三方包。
AGENT_BASE_MODULES = (
    'quart', 'hypercorn', 'litellm', 'aiocqhttp', 'pydantic', 'sqlalchemy',
    'sqlmodel', 'alembic', 'cryptography', 'httpx', 'aiohttp', 'tiktoken',
)


class SetupError(RuntimeError):
    """可以直接展示给用户的安装错误。"""


def say(text='') -> None:
    print(text, flush=True)


def _read_pointer(path) -> str:
    try:
        with open(path, encoding='utf-8') as f:
            for line in f:
                raw = line.strip()
                if raw and not raw.startswith('#'):
                    return raw
    except OSError:
        pass
    return ''


def _sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def venv_python(venv) -> Path:
    """虚拟环境里的解释器：Windows Scripts/python.exe，POSIX bin/python。"""
    sub = 'Scripts' if os.name == 'nt' else 'bin'
    return Path(venv) / sub / 'python.exe' if os.name == 'nt' else Path(venv) / sub / 'python'


def runtime_paths(base=None, env=None) -> dict:
    """解析安装/检查用的目录；和 windows/kbctl.py 的优先级保持一致。"""
    base = Path(base or BASE).resolve()
    env = os.environ if env is None else env
    runtime = Path(env.get('KB_RUNTIME_DIR') or base / 'runtime')

    venv = None
    if env.get('KB_VENV_DIR'):
        venv = Path(env['KB_VENV_DIR'])
    else:
        for cand in (runtime / 'venv', base / 'venv'):
            if venv_python(cand).is_file():
                venv = cand
                break
        venv = venv or runtime / 'venv'

    agent_root = Path(env.get('KB_AGENT_ROOT') or base / 'kb-next')
    agent_venv = Path(env.get('KB_AGENT_VENV') or runtime / 'agent-venv')
    if not env.get('KB_AGENT_VENV'):
        for cand in (runtime / 'agent-venv', agent_root / '.venv'):
            if venv_python(cand).is_file():
                agent_venv = cand
                break

    if env.get('KB_MODELS_DIR'):
        model_root = Path(env['KB_MODELS_DIR'])
    elif (runtime / 'models' / 'onnx' / ONNX_NAME).is_file():
        model_root = runtime / 'models'
    elif (base / 'models' / 'onnx' / ONNX_NAME).is_file():
        model_root = base / 'models'
    else:
        model_root = runtime / 'models'

    return {
        'base': base,
        'runtime': runtime,
        'venv': venv,
        'venv_python': venv_python(venv),
        'agent_root': agent_root,
        'agent_venv': agent_venv,
        'agent_python': venv_python(agent_venv),
        'model_root': model_root,
        'onnx': model_root / 'onnx' / ONNX_NAME,
        'tokenizer_dir': model_root / TOKEN_DIR,
        'pointer': Path(kbctl.pointer_path(str(base), env)),
    }


def model_status(layout) -> dict:
    """返回模型文件与校验结果；缺文件时不算错误，交给 ensure_models 处理。"""
    onnx = Path(layout['onnx'])
    tok = Path(layout['tokenizer_dir']) / 'tokenizer.json'
    out = {'onnx': str(onnx), 'tokenizer': str(tok),
           'onnx_ok': False, 'tokenizer_ok': False}
    if onnx.is_file():
        try:
            out['onnx_ok'] = _sha256(onnx) == SHA_ONNX
        except OSError:
            pass
    if tok.is_file():
        try:
            out['tokenizer_ok'] = _sha256(tok) == SHA_TOKENIZER
        except OSError:
            pass
    out['ok'] = out['onnx_ok'] and out['tokenizer_ok']
    return out


def current_root(env, pointer) -> str:
    root = (env.get('KB_KNOWLEDGE_ROOT') or env.get('KB_STORAGE_ROOT') or '').strip()
    return os.path.realpath(os.path.abspath(os.path.expanduser(root))) if root else (
        _read_pointer(pointer) or '')


@contextlib.contextmanager
def _patched_environ(values):
    """临时设置 storage_root 需要读取的环境变量；退出恢复，测试也不污染本机。"""
    old = {k: os.environ.get(k) for k in values}
    try:
        for key, value in values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = str(value)
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def configure_root(base, env, root=None, yes=False, ask=input):
    """选定/读取知识根，并把它写进 windows/kbctl 使用的应用级指针。"""
    base = Path(base).resolve()
    pointer = Path(kbctl.pointer_path(str(base), env))
    existing = current_root(env, pointer)
    if existing:
        root_abs = os.path.realpath(os.path.abspath(os.path.expanduser(existing)))
        if root and os.path.realpath(os.path.abspath(os.path.expanduser(str(root)))) != root_abs:
            raise SetupError(
                '这台机器已经配置了知识存储目录（%s）。已有数据不能直接切到新目录；'
                '请在知识中枢「系统设置 → 资料目录」用迁移向导。' % root_abs)
        if not os.path.isdir(root_abs):
            raise SetupError('已配置的知识存储目录不存在：%s（移动盘可能没接上）' % root_abs)
    else:
        if not root:
            default = os.path.join(os.path.expanduser('~'), DEFAULT_ROOT_NAME)
            root = default if yes else (ask('知识存储目录 [默认 %s]: ' % default).strip()
                                        or default)
        # 只让 storage_root 看到新根；继承了别的 KB_KNOWLEDGE_ROOT 时不能静默覆盖。
        with _patched_environ({'KB_STORAGE_ROOT_FILE': str(pointer),
                               'KB_KNOWLEDGE_ROOT': None, 'KB_STORAGE_ROOT': None}):
            root_abs = storage_root.set_root(str(root))['root']

    if not os.path.isdir(root_abs):
        raise SetupError('知识存储目录不存在：%s' % root_abs)
    with _patched_environ({'KB_STORAGE_ROOT_FILE': str(pointer),
                           'KB_KNOWLEDGE_ROOT': root_abs, 'KB_STORAGE_ROOT': root_abs}):
        storage_root.ensure_layout(root_abs)
        if not _read_pointer(pointer):
            # 旧环境变量直接指定了根，但还没有落盘指针：补一份，之后 kbctl 能自己找到。
            storage_root.set_root(root_abs)
    env.update(storage_root.env_for(root_abs))
    env['KB_STORAGE_ROOT_FILE'] = str(pointer)
    env['KB_KNOWLEDGE_ROOT'] = root_abs
    env['KB_STORAGE_ROOT'] = root_abs
    return root_abs, str(pointer)


def _agent_env(layout, env) -> dict:
    """与 windows/kbctl.service_specs 相同的 PYTHONPATH，用于安装后的导入自检。"""
    paths = [str(Path(layout['agent_root']) / 'src'),
             str(Path(layout['agent_root']) / 'sdk' / 'src'),
             str(layout['base'])]
    if env.get('PYTHONPATH'):
        paths.append(env['PYTHONPATH'])
    out = dict(env)
    out['PYTHONPATH'] = os.pathsep.join(paths)
    out['KB_PROFILE'] = env.get('KB_PROFILE', 'prod')
    return out


def _run(cmd, base, env, timeout=None):
    return subprocess.run([str(x) for x in cmd], cwd=str(base), env=env,
                          timeout=timeout, check=False)


def _module_missing(python, modules, env) -> list[str]:
    if not Path(python).is_file():
        return list(modules)
    code = (
        'import importlib.util as u, json\n'
        'mods = %r\n'
        'miss = [m for m in mods if u.find_spec(m) is None]\n'
        'print("KB_MISSING=" + json.dumps(miss))\n'
    ) % (list(modules),)
    r = subprocess.run([str(python), '-c', code], capture_output=True, text=True,
                       env=env, timeout=120)
    line = next((x for x in (r.stdout or '').splitlines() if x.startswith('KB_MISSING=')),
                '')
    if r.returncode == 0 and line:
        try:
            return list(json.loads(line.split('=', 1)[1]))
        except ValueError:
            pass
    return list(modules)


def agent_deps_missing(layout, env) -> list[str]:
    """只查第三方 marker；langbot 源码在 PYTHONPATH 上，不能证明依赖已装。"""
    return _module_missing(layout['agent_python'], AGENT_BASE_MODULES,
                           _agent_env(layout, env))


SUPPORTED_PYTHON = (3, 12)


def python_problem(version_info=None, bits=None) -> str:
    """返回当前解释器不满足 Windows 安装要求的原因；满足时返回空串。

    版本和 64 位必须一起判断：32 位 Python 3.12 也能通过版本判断，却装不了
    依赖清单里的 win_amd64 轮子。`--check` 与真正安装使用同一判断（S-667）。
    """
    vi = sys.version_info if version_info is None else version_info
    bits = struct.calcsize('P') * 8 if bits is None else int(bits)
    if tuple(vi[:2]) != SUPPORTED_PYTHON:
        return ('Windows 安装器需要 64 位 Python 3.12（当前 %s，%d 位）。'
                '请从 https://www.python.org/downloads/windows/ 安装 Python 3.12 x64 后重开。'
                % (getattr(vi, 'version', '.'.join(str(x) for x in vi)), bits))
    if bits != 64:
        return ('Windows 安装器需要 64 位 Python 3.12（当前是 %d 位）。'
                '请安装 64 位（x64）版本后重开。' % bits)
    return ''


def ensure_python() -> None:
    problem = python_problem()
    if problem:
        raise SetupError(problem)


def ensure_venvs(layout) -> None:
    base = layout['base']
    for label, venv in (('旧站', layout['venv']), ('新智能体', layout['agent_venv'])):
        py = venv_python(venv)
        if py.is_file():
            continue
        if Path(venv).exists():
            raise SetupError('%s虚拟环境目录已存在但缺少解释器：%s（请删除该目录后重试）'
                             % (label, venv))
        say('创建%s虚拟环境：%s' % (label, venv))
        r = subprocess.run([sys.executable, '-m', 'venv', str(venv)], cwd=str(base))
        if r.returncode != 0 or not py.is_file():
            raise SetupError('创建%s虚拟环境失败：%s' % (label, venv))


def _pip_install(python, requirements, env, base, cache_dir, label) -> None:
    req = Path(base) / requirements
    if not req.is_file():
        raise SetupError('缺少依赖清单：%s' % req)
    Path(cache_dir).mkdir(parents=True, exist_ok=True)
    log_path = Path(cache_dir) / ('pip-win-%s.log' % label)
    last = ''
    for mirror in PYPI_MIRRORS:
        say('安装%s依赖：%s' % (label, mirror))
        envp = dict(env)
        envp.update({'PIP_DISABLE_PIP_VERSION_CHECK': '1', 'PIP_NO_INPUT': '1',
                     'PIP_ROOT_USER_ACTION': 'ignore'})
        with open(log_path, 'ab') as logf:
            r = subprocess.run(
                [str(python), '-m', 'pip', 'install', '--progress-bar', 'on',
                 '--timeout', '60', '--retries', '3', '-i', mirror, '-r', str(req)],
                cwd=str(base), env=envp, stdout=logf, stderr=subprocess.STDOUT)
        if r.returncode == 0:
            return
        last = log_path.read_text(encoding='utf-8', errors='replace')[-1200:]
        say('%s依赖源不可用（rc=%s），换下一个源。' % (label, r.returncode))
    raise SetupError('%s依赖安装失败。日志末尾：\n%s' % (label, last))


def ensure_deps(layout, env) -> None:
    base = layout['base']
    cache = layout['runtime'] / 'cache'
    if _module_missing(layout['venv_python'], BASE_MODULES, env):
        _pip_install(layout['venv_python'], 'deploy/requirements-windows.txt', env,
                     base, cache, '旧站')
    if agent_deps_missing(layout, env):
        _pip_install(layout['agent_python'], 'deploy/requirements-agent.txt', env,
                     base, cache, '新智能体')


def _model_url(rel: str) -> str:
    return MS_BASE + urllib.parse.quote(rel, safe='')


def _download_file(rel: str, dest: Path, expected_sha: str = '', required=True) -> bool:
    dest = Path(dest)
    if dest.is_file():
        if not expected_sha or _sha256(dest) == expected_sha:
            return True
        say('已有文件校验不一致，重新下载：%s' % dest.name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + '.part')
    url = _model_url(rel)
    try:
        req = urllib.request.Request(url, headers={
            'User-Agent': 'knowledgehub-windows-installer'})
        with urllib.request.urlopen(req, timeout=90) as resp, open(part, 'wb') as out:
            total = int(resp.headers.get('Content-Length') or 0)
            got = 0
            nxt = 8 * 1024 * 1024
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                got += len(chunk)
                if got >= nxt:
                    say('  %s：%.1f MB%s' % (
                        dest.name, got / 1048576.0,
                        (' / %.1f MB' % (total / 1048576.0)) if total else ''))
                    nxt += 8 * 1024 * 1024
        got_sha = _sha256(part)
        if expected_sha and got_sha != expected_sha:
            raise SetupError(
                '%s 校验失败（%s）。文件不完整或被替换，已删除临时文件：%s'
                % (dest.name, got_sha[:16], url))
        os.replace(part, dest)
        return True
    except (OSError, urllib.error.URLError, SetupError) as exc:
        try:
            part.unlink()
        except OSError:
            pass
        if not required:
            say('警告：可选文件 %s 没有下载成功（%s）；不影响启动。' % (dest.name, exc))
            return False
        raise SetupError('下载 %s 失败：%s\n可手工从 %s 下载后放到 %s'
                         % (dest.name, exc, url, dest)) from exc


def ensure_models(layout) -> None:
    st = model_status(layout)
    if not st['onnx_ok']:
        say('下载向量模型 ONNX（约 91 MB）…')
        _download_file('onnx/model.onnx', Path(layout['onnx']), expected_sha=SHA_ONNX)
    if not st['tokenizer_ok']:
        say('下载分词器 tokenizer.json…')
        _download_file('tokenizer.json', Path(layout['tokenizer_dir']) / 'tokenizer.json',
                       expected_sha=SHA_TOKENIZER)
    # 补充配置缺失时仍能跑（最长长度回退 512）；下载失败只警告。
    for name in ('tokenizer_config.json', 'config.json'):
        dest = Path(layout['tokenizer_dir']) / name
        if not dest.is_file():
            _download_file(name, dest, required=False)


def onnxruntime_problem(layout, env) -> str:
    """实际导入 onnxruntime；包已装但 DLL 加载失败时要给用户可操作的说明。

    `_module_missing()` 只看 find_spec()，全新 Windows 上 onnxruntime 包存在，
    但缺 Microsoft Visual C++ 2015–2022 x64 运行库时导入会失败；旧代码让
    make_encoder() 静默返回 None，最后只报「向量模型自检失败」。
    """
    py = Path(layout['venv_python'])
    if not py.is_file():
        return ''
    code = ('import onnxruntime\n'
            'print("KB_ONNXRUNTIME_OK", onnxruntime.__version__)\n')
    try:
        r = subprocess.run(
            [str(py), '-c', code], cwd=str(layout['base']), env=env,
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return '无法运行旧站 Python 检查 ONNX Runtime：%s' % str(exc)[:200]
    if r.returncode == 0:
        return ''
    lines = [ln.strip() for ln in ((r.stderr or '') + '\n' + (r.stdout or '')).splitlines()
             if ln.strip()]
    detail = ' / '.join(lines[-2:])[:300]
    return ('ONNX Runtime 无法加载%s。全新 Windows 常见原因是缺 Microsoft Visual C++ '
            '2015–2022 x64 运行库：请先安装 https://aka.ms/vs/17/release/vc_redist.x64.exe '
            '后重跑安装器（已装好的 venv 与模型会复用）。' % ('：' + detail if detail else ''))


def paddle_ocr_problem(layout, env) -> str:
    """真实 import 一次 Paddle/PaddleOCR；只看 find_spec 会把 DLL 初始化失败误报为就绪。

    S-686：Windows 11 ARM64 的 x64 模拟层不提供 AVX，PaddlePaddle 3.3.1 的
    libpaddle.pyd 在 import 时 DLL 初始化失败（WinError 1114），随后进程以
    0xC0000005 退出。安装器此前只 find_spec，所以 --check 全 ✓；真实上传扫描件
    时 app 服务直接消失。这里先在支持 AVX 的环境里真 import，失败就明确报错，
    不让“能查到包”冒充“OCR 可用”。
    """
    pre = paddle_boot.runtime_problem()
    if pre:
        return pre
    py = Path(layout['venv_python'])
    if not py.is_file():
        return '旧站虚拟环境不存在，无法检查扫描件 OCR。'
    code = ('import paddle, paddleocr\n'
            'print("KB_PADDLEOCR_OK", paddle.__version__, paddleocr.__version__)\n')
    try:
        r = subprocess.run(
            [str(py), '-c', code], cwd=str(layout['base']), env=env,
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=240,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return '无法运行旧站 Python 检查 PaddleOCR：%s' % str(exc)[:200]
    if r.returncode == 0 and 'KB_PADDLEOCR_OK' in (r.stdout or ''):
        return ''
    lines = [ln.strip() for ln in ((r.stderr or '') + '\n' + (r.stdout or '')).splitlines()
             if ln.strip()]
    detail = ' / '.join(lines[-2:])[:300]
    return ('PaddleOCR 无法加载%s。扫描件 OCR 不可用；需要支持 AVX 的 Windows x64 '
            '与 Microsoft Visual C++ 2015–2022 x64 运行库。'
            % ('：' + detail if detail else ''))


def _encoder_probe_code(layout) -> str:
    """生成编码自检脚本；单独成函数，方便回归测到 numpy 数组的真值判断。"""
    return (
        'import os, sys\n'
        'sys.path.insert(0, %r)\n'
        'os.environ["RAG_ONNX_MODEL"] = %r\n'
        'os.environ["RAG_MODEL_PATH"] = %r\n'
        'import embed_onnx\n'
        'enc = embed_onnx.make_encoder(%r, %r, threads=2)\n'
        'if enc is None:\n'
        '    raise SystemExit("make_encoder 返回 None")\n'
        'v = enc.encode(["知识中枢 Windows 安装自检", "second check sentence"])\n'
        'print("KB_ENCODER_OK", len(v), len(v[0]) if len(v) else 0)\n'
    ) % (str(layout['base']), str(layout['onnx']), str(layout['tokenizer_dir']),
         str(layout['tokenizer_dir']), str(layout['onnx']))


def _encoder_probe(layout, env) -> None:
    code = _encoder_probe_code(layout)
    r = subprocess.run([str(layout['venv_python']), '-c', code],
                       cwd=str(layout['base']), env=env, timeout=180)
    if r.returncode != 0:
        raise SetupError('向量模型自检失败：无法完成一次编码（见上面的报错）')


def check_shell_problem(base, env, layout) -> str:
    """用旧站 venv 的 Python 跑 kbshell --check；setup 自身是系统 Python。

    S-684：系统 Python 里没有 pywebview，直接 import windows.kbshell 会误判
    “缺 WebView2”，于是安装器总是回退浏览器。这里改为专用 venv 子进程检查。
    """
    py = str(layout['venv_python'])
    script = str(Path(base) / 'windows' / 'kbshell.py')
    if not Path(py).is_file() or not Path(script).is_file():
        return '缺少窗口壳解释器或脚本'
    try:
        r = subprocess.run(
            [py, script, '--check'],
            cwd=str(base),
            env=env,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=90,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return '运行窗口壳检查失败：%s' % exc
    if r.returncode == 0:
        return ''
    text = '\n'.join(x for x in ((r.stdout or ''), (r.stderr or '')) if x).strip()
    marker = [ln for ln in text.splitlines() if 'KB_SHELL_CHECK_FAIL' in ln]
    if marker:
        return marker[-1].split('KB_SHELL_CHECK_FAIL', 1)[-1].strip()
    return '窗口壳检查失败（rc=%s）：%s' % (r.returncode, text[-500:])


def verify_runtime(layout, env) -> None:
    miss = _module_missing(layout['venv_python'], BASE_MODULES, env)
    if miss:
        raise SetupError('旧站依赖仍缺少：%s' % '、'.join(miss))
    ort_problem = onnxruntime_problem(layout, env)
    if ort_problem:
        raise SetupError(ort_problem)
    ocr_problem = paddle_ocr_problem(layout, env)
    if ocr_problem:
        raise SetupError(ocr_problem)
    _encoder_probe(layout, env)
    agent_miss = agent_deps_missing(layout, env)
    if agent_miss:
        raise SetupError('新智能体依赖仍缺少：%s' % '、'.join(agent_miss))
    agent_env = _agent_env(layout, env)
    r = subprocess.run(
        [str(layout['agent_python']), '-c',
         'import langbot; print("KB_AGENT_IMPORT_OK")'],
        cwd=str(layout['agent_root']), env=agent_env, timeout=180)
    if r.returncode != 0:
        raise SetupError('新智能体依赖自检失败：无法导入 langbot')


def start_services(base, env, layout) -> None:
    say('启动知识中枢四个本地服务…')
    r = subprocess.run(
        [str(layout['venv_python']), str(Path(base) / 'windows' / 'kbctl.py'), 'start'],
        cwd=str(base), env=env)
    if r.returncode != 0:
        raise SetupError('服务启动失败，请看上面的 kbctl 日志')
    # kbctl start 可能因 8765 被其它程序占用而自动选了空闲端口（S-681），
    # 这里从同一份状态读回实际端口，不能假设仍是 8765。
    _, info = kbctl.load_ports(str(base), env)
    port = info['ports']['http']
    say('%s 已启动：http://127.0.0.1:%s/' % (APP_NAME, port))
    if env.get('KB_WINDOWS_SETUP_NO_BROWSER') not in ('1', 'true', 'yes'):
        shell_problem = ''
        if os.name == 'nt':
            shell_problem = check_shell_problem(base, env, layout)
        if not shell_problem and launch_shell(base, env, layout):
            say('已打开知识中枢桌面窗口。')
        else:
            if shell_problem:
                say('桌面窗口暂时不可用：%s' % shell_problem)
                say('先用浏览器打开知识中枢。')
            try:
                webbrowser.open('http://127.0.0.1:%d/' % port)
            except Exception as exc:  # noqa: BLE001
                say('未能自动打开浏览器（%s），请手工打开上面的地址。' % exc)


def launch_shell(base, env, layout) -> bool:
    """启动无控制台的 Windows 窗口壳；spawn 失败时由调用方回退浏览器。"""
    if os.name != 'nt':
        return False
    shell = Path(base) / 'windows' / 'kbshell.py'
    pythonw = Path(layout['venv_python']).with_name('pythonw.exe')
    if not shell.is_file() or not pythonw.is_file():
        return False
    try:
        subprocess.Popen(
            [str(pythonw), str(shell)],
            cwd=str(base),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return True


def inspect_install(base, env) -> dict:
    layout = runtime_paths(base, env)
    pointer = layout['pointer']
    root = current_root(env, pointer)
    root_ok = bool(root) and os.path.isdir(root) and os.access(root, os.W_OK)
    py_problem = python_problem()
    base_missing = _module_missing(layout['venv_python'], BASE_MODULES, env)
    agent_missing = agent_deps_missing(layout, env)
    model = model_status(layout)
    ort_problem = ''
    if not base_missing and Path(layout['venv_python']).is_file():
        ort_problem = onnxruntime_problem(layout, env)
    ocr_problem = ''
    if not base_missing and Path(layout['venv_python']).is_file():
        ocr_problem = paddle_ocr_problem(layout, env)
    ocr_ready = (not base_missing and Path(layout['venv_python']).is_file()
                 and not ocr_problem)
    steps = {
        'root': root_ok,
        'venv': Path(layout['venv_python']).is_file(),
        'agent_venv': Path(layout['agent_python']).is_file(),
        'base_deps': not base_missing,
        'ocr': ocr_ready,
        'agent_deps': not agent_missing,
        'models': model['ok'],
    }
    return {
        'ok': all(steps.values()) and not py_problem and not ort_problem and not ocr_problem,
        'python': '%d.%d.%d' % sys.version_info[:3],
        'python_bits': struct.calcsize('P') * 8,
        'python_problem': py_problem,
        'onnxruntime_problem': ort_problem,
        'ocr_problem': ocr_problem,
        'root': root,
        'pointer': str(pointer),
        'venv': str(layout['venv']),
        'agent_venv': str(layout['agent_venv']),
        'model_root': str(layout['model_root']),
        'steps': steps,
        'missing_modules': base_missing,
        'missing_agent_modules': agent_missing,
        'model': model,
    }


def print_inspect(st: dict) -> None:
    mark = lambda ok: '✓' if ok else '✗'  # noqa: E731
    say('Python：%s %s' % (st['python'], mark(not st.get('python_problem'))))
    if st.get('python_problem'):
        say('  ' + st['python_problem'])
    if st.get('onnxruntime_problem'):
        say('  ' + st['onnxruntime_problem'])
    say('知识存储目录：%s %s' % (st['root'] or '未配置', mark(st['steps']['root'])))
    say('旧站虚拟环境：%s %s' % (st['venv'], mark(st['steps']['venv'])))
    say('新智能体虚拟环境：%s %s' % (st['agent_venv'], mark(st['steps']['agent_venv'])))
    say('旧站依赖：%s' % mark(st['steps']['base_deps']))
    say('扫描件 OCR：%s' % mark(st.get('steps', {}).get('ocr', False)))
    if st.get('ocr_problem'):
        say('  ' + st['ocr_problem'])
    say('新智能体依赖：%s' % mark(st['steps']['agent_deps']))
    say('向量模型：%s（%s）' % (mark(st['steps']['models']), st['model_root']))
    if st['missing_modules']:
        say('  缺旧站依赖：' + '、'.join(st['missing_modules']))
    if st['missing_agent_modules']:
        say('  缺新智能体依赖：' + '、'.join(st['missing_agent_modules']))


def set_login_autostart(base, env, enabled: bool) -> str:
    """设置当前用户的登录启动项；失败转成可直接展示的 SetupError。"""
    from windows import autostart  # noqa: PLC0415 - 只在 Windows 需要
    try:
        return autostart.set_enabled(base, runtime_paths(base, env), enabled)
    except autostart.AutostartError as exc:
        raise SetupError(str(exc)) from exc


def install(base, env, root=None, yes=False, start=True) -> dict:
    base = Path(base).resolve()
    ensure_python()
    pre = paddle_boot.runtime_problem()
    if pre:
        raise SetupError(pre)
    root_abs, pointer = configure_root(base, env, root=root, yes=yes)
    say('知识存储目录：%s' % root_abs)
    layout = runtime_paths(base, env)
    ensure_venvs(layout)
    ensure_deps(layout, env)
    ort_problem = onnxruntime_problem(layout, env)
    if ort_problem:
        raise SetupError(ort_problem)
    ensure_models(layout)
    verify_runtime(layout, env)
    if start:
        start_services(base, env, layout)
    return {'ok': True, 'root': root_abs, 'pointer': pointer,
            'venv': str(layout['venv']), 'agent_venv': str(layout['agent_venv']),
            'model_root': str(layout['model_root'])}


def main(argv=None) -> int:
    use_utf8_stdio()
    ap = argparse.ArgumentParser(description='知识中枢 Windows 首次安装器')
    ap.add_argument('--check', action='store_true', help='只检查已装好的状态，不下载/不写盘')
    ap.add_argument('--root', default='', help='知识存储目录（首次安装使用）')
    ap.add_argument('--yes', action='store_true', help='不问问题；使用默认知识存储目录')
    ap.add_argument('--no-start', action='store_true', help='装完依赖与模型后不启动服务')
    ap.add_argument('--json', action='store_true', help='--check 时输出 JSON')
    group = ap.add_mutually_exclusive_group()
    group.add_argument('--autostart', action='store_true',
                       help='安装完成后设为登录 Windows 后自动启动（当前用户）')
    group.add_argument('--no-autostart', action='store_true',
                       help='安装完成后关闭登录自动启动（不改其它启动项）')
    ns = ap.parse_args(argv)
    try:
        if os.name != 'nt':
            raise SetupError('windows/setup.py 只在 Windows 上运行；macOS 用 mac/install.sh，'
                             'Linux/NAS 用 deploy/install.sh。')
        env = dict(os.environ)
        if ns.check:
            st = inspect_install(BASE, env)
            if ns.json:
                print(json.dumps(st, ensure_ascii=False, indent=2))
            else:
                print_inspect(st)
            return 0 if st['ok'] else 1
        ensure_python()
        install(BASE, env, root=(ns.root or None), yes=ns.yes, start=not ns.no_start)
        if ns.autostart or ns.no_autostart:
            value = set_login_autostart(BASE, env, bool(ns.autostart))
            if ns.autostart:
                say('已开启登录 Windows 后自动启动：%s' % value)
            else:
                say('已关闭登录 Windows 后自动启动。')
        say('安装完成。下次启动可双击：windows\\启动知识中枢.cmd')
        return 0
    except SetupError as exc:
        print('安装失败：%s' % exc, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('\n已取消。', file=sys.stderr)
        return 130


if __name__ == '__main__':
    sys.exit(main())
