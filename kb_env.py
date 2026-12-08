#!/usr/bin/env python3
"""kb_env.py — python 侧的配置口径，和 env.sh 是同一套优先级。

为什么要有它：2026-12-05（第 21 轮）发现「换端口装」只修了 shell 那一半 ——
start.sh / health_guard.sh 已经认 .env 了，可 python 这边 doctor.py、stability.py、
kb_search.py、tools/incident.py、channels/watchdog.py 里还写着 127.0.0.1:8765。
于是 `install.sh --port 8080` 装出来的机器：服务真的在 8080 上跑，
体检报「web 连不上」、台账记满断线、现场留存探错口、通道看守以为主站挂了。
一个装好的系统，在自己端口上被判成故障 —— 这比端口错更难查。

优先级（和 env.sh 一致）：
    1. 已导出的环境变量（cron 里 source 了 env.sh 就是这种）
    2. <代码目录>/.env
    3. 应用中心版 <代码目录的上级>/etc/kb-agent.env
    4. 内置默认值（与 config.py 默认值一致）
"""
from __future__ import annotations

import os

ROOT = os.path.dirname(os.path.abspath(__file__))

_DEFAULTS = {
    'RAG_HOST': '0.0.0.0',
    'RAG_PORT': '8765',
    'RAG_API_PORT': '8766',
    'RAG_CHANNEL_HEALTH_PORT': '8767',
    'RAG_DATA_DIR': '',
    'RAG_SOURCES_DIR': '',
}

_cache: dict[str, dict] = {}


def _parse(path: str) -> dict:
    out: dict[str, str] = {}
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, v = line.split('=', 1)
                k = k.strip()
                if k.startswith('export '):
                    k = k[len('export '):].strip()
                v = v.strip().strip('"').strip("'")
                out[k] = v
    except OSError:
        pass
    return out


def _files() -> list[str]:
    cand = [os.path.join(ROOT, '.env')]
    env_file = os.environ.get('KB_ENV_FILE')
    if env_file:
        cand.insert(0, env_file)
    cand.append(os.path.join(os.path.dirname(ROOT), 'etc', 'kb-agent.env'))
    seen, out = set(), []
    for p in cand:
        p = os.path.abspath(p)
        if p in seen:
            continue
        seen.add(p)
        if os.path.isfile(p):
            out.append(p)
    return out


def all_settings() -> dict:
    """环境变量 > 配置文件 > 默认值（只读，不写回 os.environ）。"""
    key = tuple(_files())
    if key in _cache:
        return _cache[key]
    merged: dict[str, str] = dict(_DEFAULTS)
    for p in reversed(key):        # 后读的覆盖先读的
        merged.update(_parse(p))
    for k in list(merged):
        if os.environ.get(k):
            merged[k] = os.environ[k]
    _cache[key] = merged
    return merged


def get(key: str, default: str = '') -> str:
    v = all_settings().get(key, '')
    return v if v else default


def web_base() -> str:
    """主站（网页 + /api/*）地址。"""
    return f"http://127.0.0.1:{int(get('RAG_PORT', '8765') or 8765)}"


def api_base() -> str:
    """检索 API 服务地址。"""
    return f"http://127.0.0.1:{int(get('RAG_API_PORT', '8766') or 8766)}"


def channel_base() -> str:
    return f"http://127.0.0.1:{int(get('RAG_CHANNEL_HEALTH_PORT', '8767') or 8767)}"


def data_dir() -> str:
    return get('RAG_DATA_DIR') or os.path.join(ROOT, 'data')


def sources_dir() -> str:
    return get('RAG_SOURCES_DIR') or os.path.join(ROOT, 'sources')


if __name__ == '__main__':
    s = all_settings()
    print('配置文件:', _files() or '（没有，用默认值）')
    for label, val in (('web', web_base()), ('api', api_base()),
                       ('通道', channel_base()), ('数据', data_dir()), ('资料', sources_dir())):
        print(f'{label:<4} {val}')
