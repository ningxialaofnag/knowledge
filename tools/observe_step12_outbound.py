#!/usr/bin/env python3
"""第 12 步真实 boot 出站观察。

启动 LangBot 核心（临时数据根，无插件/Box），运行 N 秒；每 5 秒采样一次进程的
TCP 连接，并捕获日志中的 LangBot 云域名。只读本机，不写生产数据。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / 'src', ROOT / 'tools'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

FORBIDDEN = re.compile(r'space\.langbot\.app|api\.langbot\.cloud|langbot\.app|cloud\.langbot\.app|langbot\.cloud', re.I)


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines: list[str] = []
        self.domain_hits: list[str] = []

    def emit(self, record):
        try:
            text = self.format(record)
        except Exception:
            return
        if len(self.lines) < 20000:
            self.lines.append(text)
        if FORBIDDEN.search(text) and len(self.domain_hits) < 100:
            self.domain_hits.append(text[:300])


def _connections(pid: int) -> list[dict]:
    try:
        out = subprocess.run(['ss', '-tnp'], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return []
    result = []
    for line in out.splitlines():
        if f'pid={pid}' not in line:
            continue
        parts = line.split()
        if len(parts) < 5:
            continue
        peer = parts[4]
        local = parts[3]
        state = parts[0]
        host = peer.rsplit(':', 1)[0].strip('[]')
        loopback = host in ('127.0.0.1', '::1', 'localhost') or host.startswith('127.')
        result.append({'state': state, 'local': local, 'peer': peer, 'loopback': loopback})
    return result


def _force_remove(path: Path) -> None:
    """技能仓库发布后部分文件只读；先补写权限再删除，避免临时根泄漏。"""
    for dirpath, dirnames, filenames in os.walk(path, topdown=False):
        for name in filenames + dirnames:
            target = os.path.join(dirpath, name)
            try:
                os.chmod(target, stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
            except OSError:
                pass
    shutil.rmtree(path, ignore_errors=True)


async def run(seconds: int, out_path: Path | None) -> dict:
    from smoke_native_agent import prepare_root

    root = Path(tempfile.mkdtemp(prefix='kb-next-step12-observe-'))
    prepare_root(root, True)
    os.environ['API__PORT'] = '18899'
    os.environ['API__HOST'] = '127.0.0.1'
    previous_cwd = os.getcwd()
    os.chdir(root)
    capture = _Capture()
    capture.setFormatter(logging.Formatter('%(message)s'))
    start = time.time()
    result: dict = {'seconds': seconds, 'pass': False}
    ap = None
    run_task = None
    try:
        from langbot.pkg.core import boot

        ap = await boot.make_app(asyncio.get_running_loop())
        # SetupLoggerStage 会重置 root handler；在 boot 之后挂上运行期日志捕获。
        logging.root.addHandler(capture)
        result['boot_elapsed_s'] = round(time.time() - start, 2)
        result['deployment'] = getattr(getattr(ap, 'deployment', None), 'mode', None)
        result['telemetry_none'] = getattr(ap, 'telemetry', None) is None
        result['survey_none'] = getattr(ap, 'survey', None) is None
        result['space_none'] = getattr(ap, 'space_service', None) is None
        result['runtime_ops_enabled'] = bool(
            getattr(getattr(ap, 'plugin_connector', None), 'runtime_ops_reporter', None)
            and ap.plugin_connector.runtime_ops_reporter.enabled
        )
        run_task = asyncio.create_task(ap.run())
        await asyncio.sleep(5)
        pid = os.getpid()
        non_loopback: set[str] = set()
        loopback_peers: set[str] = set()
        sample_count = 0
        end = time.time() + seconds
        while time.time() < end:
            sample_count += 1
            for item in _connections(pid):
                if item['loopback']:
                    loopback_peers.add(item['peer'])
                else:
                    non_loopback.add(item['peer'])
            await asyncio.sleep(5)
        result['samples'] = sample_count
        result['non_loopback_peers'] = sorted(non_loopback)
        result['loopback_peers'] = sorted(loopback_peers)
        result['log_domain_hits'] = capture.domain_hits
        result['log_lines'] = len(capture.lines)
        result['runtime_task_done'] = run_task.done()
        result['pass'] = (
            result['telemetry_none']
            and result['survey_none']
            and result['space_none']
            and result['deployment'] == 'local'
            and result['runtime_ops_enabled'] is False
            and not result['log_domain_hits']
            and not result['non_loopback_peers']
        )
        return result
    finally:
        if run_task is not None and not run_task.done():
            run_task.cancel()
            try:
                await run_task
            except BaseException:
                pass
        if ap is not None:
            try:
                await ap.shutdown()
            except Exception:
                pass
        logging.root.removeHandler(capture)
        os.chdir(previous_cwd)
        _force_remove(root)
        if out_path is not None:
            out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--seconds', type=int, default=600)
    parser.add_argument('--out', default='')
    args = parser.parse_args()
    out_path = Path(args.out).resolve() if args.out else None
    result = asyncio.run(run(args.seconds, out_path))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get('pass') else 1


if __name__ == '__main__':
    raise SystemExit(main())
