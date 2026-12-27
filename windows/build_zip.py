#!/usr/bin/env python3
"""windows/build_zip.py — 生成可直接交给 Windows 安装器的源码包。

这里只打包 Git 已跟踪的程序/文档文件，不包含 .git、venv、runtime、data、models，
也不含任何生产数据。包内 `windows/安装知识中枢.cmd` 负责首次安装与启动。
真正的 Windows 运行依赖由安装器在目标机器上安装，所以包体只有源码大小。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DIST = BASE / 'dist'
REQUIRED = (
    'windows/setup.py',
    'windows/kbctl.py',
    'windows/kbshell.py',
    'windows/install_paths.py',
    'windows/安装知识中枢.cmd',
    'windows/启动知识中枢.cmd',
    'windows/console.py',
    'windows/autostart.py',
    'windows/开机启动.cmd',
    'windows/uninstall.py',
    'windows/卸载知识中枢.cmd',
    'deploy/requirements-windows.txt',
    'deploy/requirements-agent.txt',
    'config.py',
)


def version() -> str:
    text = (BASE / 'config.py').read_text(encoding='utf-8')
    m = re.search(r"VERSION = _env\('KB_VERSION', '([0-9.]+)'\)", text)
    if not m:
        raise SystemExit('config.py 没有 VERSION')
    return m.group(1)


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='构建 Windows 源码安装包')
    ap.add_argument('--ref', default='HEAD', help='要打包的 git 引用（默认 HEAD）')
    ap.add_argument('--out', default=str(DIST), help='输出目录（默认 dist）')
    ns = ap.parse_args(argv)
    ver = version()
    out_dir = Path(ns.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f'知识中枢-{ver}-Windows-x64.zip'
    target = out_dir / name
    prefix = f'知识中枢-{ver}/'
    with tempfile.NamedTemporaryFile(
            prefix='.kb-winzip-', suffix='.zip', dir=str(out_dir), delete=False) as tf:
        tmp = Path(tf.name)
    try:
        p = subprocess.run(
            ['git', '-C', str(BASE), 'archive', '--format=zip',
             f'--prefix={prefix}', f'--output={tmp}', ns.ref],
            capture_output=True, text=True)
        if p.returncode != 0:
            raise SystemExit('git archive 失败：%s' % ((p.stderr or p.stdout or '').strip()))
        with zipfile.ZipFile(tmp) as zf:
            names = set(zf.namelist())
            missing = [x for x in REQUIRED if prefix + x not in names]
            if missing:
                raise SystemExit('Windows 安装包缺少必需文件：%s' % '、'.join(missing))
            if any('/.git/' in n or n.startswith(prefix + '.git/') for n in names):
                raise SystemExit('Windows 安装包里混入了 .git')
            private_prefix = '.' + 'dsh'
            private = sorted(
                n for n in names
                if any(part.startswith(private_prefix) for part in n.split('/')[1:])
            )
            if private:
                raise SystemExit('Windows 安装包不应包含本机 DSH 运行目录：%s'
                                 % '、'.join(private[:5]))
            top_dirs = {n[len(prefix):].split('/', 1)[0] for n in names
                        if n.startswith(prefix) and '/' in n[len(prefix):]}
            if top_dirs & {'runtime', 'venv', 'models', 'data', 'dist',
                           '__pycache__', '.venv'}:
                raise SystemExit('Windows 安装包不应包含 runtime/venv/models/data')
        os.replace(tmp, target)
        target.chmod(0o644)
        digest = sha256(target)
        (out_dir / (name + '.sha256')).write_text(
            '%s  %s\n' % (digest, name), encoding='utf-8')
        print('%s  %d 字节' % (target, target.stat().st_size))
        print('SHA-256 %s' % digest)
        return 0
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


if __name__ == '__main__':
    sys.exit(main())
