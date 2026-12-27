#!/usr/bin/env python3
"""paddle_boot.py — 在**任何** paddle/paddleocr import 之前把缓存目录钉到可写位置。

事故（2026-12-05，ADR-64）
--------------------------
cron 起入库守护时，HOME 取自 passwd：本机是 `/home/trim.openclaw`，而**这个目录
并不存在**。paddle 找不到 `$HOME/.cache/paddle`，就退到 `/tmp/.cache/paddle`——
那是 root 建的空壳，服务账号写不进去：

    PermissionError: [Errno 13] Permission denied: '/tmp/.cache/paddle'

更糟的是「失败的 import 会把 paddle 留成半初始化状态」：同一个进程里之后每次
重试都变成

    No module named 'paddle.base.libpaddle.pir'; 'paddle.base.libpaddle' is not a package

而 C 扩展的全局状态不是弹 sys.modules 就能清干净的（`reset_ocr()` 只弹模块没用），
于是整条 OCR 队列（当时 532 份）一份都过不去，每 15 分钟 cron 起来再烂一遍；
其中 32 份还被误记进「永久失败」清单——明明是环境问题，却把文件判了死刑。

修法分两层：
    1. `env.sh` 在 source 阶段就导出可写的 `HOME` / `PADDLE_PDX_CACHE_HOME`；
    2. 本模块兜底（不经 env.sh 启动的入口也要安全），并且**必须早于 paddle 导入**。
本模块不 import 项目内任何模块，避免自己变成新的循环依赖。
"""
from __future__ import annotations

import os
import sys


def _data_dir() -> str:
    d = os.environ.get('RAG_DATA_DIR')
    if d:
        return d
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')


def _usable(p: str) -> bool:
    """目录存在且可写（不创建）。"""
    return bool(p) and os.path.isdir(p) and os.access(p, os.W_OK)


def windows_avx_available() -> bool:
    """Windows x64 上 PaddlePaddle 能否初始化：先看 AVX 能力位。

    S-686：Windows 11 ARM64 上以 x64 模拟层运行 AMD64 Python 时，
    ``import paddle`` 的 C 扩展会以 WinError 1114（DLL 初始化例程失败）
    崩掉，进程随后 `0xC0000005`；而 ``find_spec`` 仍能看到安装好的包。
    ARM64 的 x64 模拟层不提供 AVX，Paddle 3.3.1 的 win_amd64 轮子就卡在这里。
    """
    if sys.platform != 'win32':
        return True
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.IsProcessorFeaturePresent.argtypes = [ctypes.c_uint]
        k32.IsProcessorFeaturePresent.restype = ctypes.c_int
        return bool(k32.IsProcessorFeaturePresent(39))  # PF_AVX_INSTRUCTIONS_AVAILABLE
    except Exception:  # noqa: BLE001 查不到能力位时不挡；setup 会真正 import 再判
        return True


def runtime_problem() -> str:
    """返回 Windows PaddleOCR 无法加载的环境原因；可用或非 Windows 返回空串。"""
    if sys.platform != 'win32' or windows_avx_available():
        return ''
    try:
        import platform
        arch = platform.machine() or '未知架构'
    except Exception:  # noqa: BLE001
        arch = '未知架构'
    return ('当前 Windows 环境的处理器（%s）不提供 AVX，PaddlePaddle/PaddleOCR '
            '无法加载，扫描件 OCR 不可用。这常见于 Windows ARM64 上运行 x64 Python '
            '的模拟层；请改用支持 AVX 的 Windows x64，或暂不使用扫描件 OCR。' % arch)


def _ensure_dir(p: str) -> bool:
    try:
        os.makedirs(p, exist_ok=True)
        return os.access(p, os.W_OK)
    except OSError:
        return False


def ensure_home(data: str | None = None) -> str:
    """挑一个真能写的 HOME。

    paddle 的 ``paddle/dataset/common.py`` 根本不看 PADDLE_HOME：它取 $HOME，
    HOME 不可写就退回 ``tempfile.gettempdir()``（/tmp），再去建
    ``/tmp/.cache/paddle``——root 建的空壳，服务账号写不进去，于是 import 直接失败。
    所以 HOME 必须是可写目录，这一层不是「顺手兜底」，是硬前提。
    """
    data = data or _data_dir()
    cur = os.environ.get('HOME') or ''
    if _usable(cur):
        return cur
    chosen = ''
    for c in (os.environ.get('KB_HOME'), os.environ.get('RAG_HOME'),
              os.path.join(data, 'home')):
        if _usable(c):
            chosen = c
            break
    if not chosen:
        chosen = os.path.join(data, 'home')
        _ensure_dir(chosen)
    os.environ['HOME'] = chosen
    return chosen


def ensure() -> dict:
    """钉住四个变量，返回实际生效的路径（便于日志/自检打印）。"""
    data = _data_dir()
    home = ensure_home(data)

    cache = os.environ.get('PADDLE_HOME') or os.path.join(data, 'paddle-cache')
    if not _ensure_dir(cache):                      # 配错的 PADDLE_HOME 也纠正回来
        cache = os.path.join(data, 'paddle-cache')
        _ensure_dir(cache)
    os.environ['PADDLE_HOME'] = cache
    os.environ.setdefault('XDG_CACHE_HOME', cache)

    pdx = os.environ.get('PADDLE_PDX_CACHE_HOME') or ''
    if not pdx:
        root = os.path.dirname(data)
        under_models = os.path.join(root, 'models', 'paddlex-cache')
        under_home = os.path.join(home, '.paddlex')
        # 优先已经下过模型的那份，避免离线环境重新下载；models/ 不进 data/ 的备份
        for c in (under_models, under_home):
            if os.path.isdir(c):
                pdx = c
                break
        if not pdx:
            pdx = under_models
    _ensure_dir(pdx)
    os.environ['PADDLE_PDX_CACHE_HOME'] = pdx
    return {'home': home, 'paddle_home': cache, 'paddlex': pdx}


# S-706：Windows 安装器/卸载器只需 runtime_problem()，不需要在这里创建缓存。
# setup 导入前临时设置此开关，避免在尚未选定知识根时把 data/paddle-cache
# 写进程序目录；服务与 OCR 正常入口仍会照常执行 ensure()。
if os.environ.get('KB_SKIP_PADDLE_BOOT_CACHE') != '1':
    ensure()
