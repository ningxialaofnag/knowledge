#!/usr/bin/env python3
"""unblock_retry.py — 重入库成功后，把文档从「失败次数已满」的黑名单里放出来。

背景（2026-12-07）：
knot.py（知识页）和 night_worker.py（知识图谱）都有 MAX_ATTEMPTS=2：连续失败两次
的文档永久跳过，免得每轮都在同一批解析不了的 .doc 上空转。这个设计本身是对的。

问题是 12-07 的 .doc/.wps 重入库把它们救活了 —— 正文换成了干净文本、重新进了向量库，
可「失败次数已满」的记录还留在 kpage_state.json / night_state.json 里。于是这些文档
查得到、却永远不会再生成知识页和知识图谱：重入库干了个半程，白干。

这个工具按 data/reingest_doc_state.json 的 done 清单，把对应文档从两个状态文件的
failed_attempts 和 failed 列表里摘掉，让它们重新进入待生成队列。

安全边界：
  · 只动「重入库确实成功」的那些文档，不碰别的；
  · knot.py / night_worker.py 正在跑时直接放弃（退出码 3），不在别人写状态文件时插一脚；
  · 状态文件用 rag_utils.write_json 原子写，改前先备份一份到 data/.bak 目录。

用法：
  ./venv/bin/python tools/unblock_retry.py             # 真放行
  ./venv/bin/python tools/unblock_retry.py --dry-run   # 只报告会放行多少
  ./venv/bin/python tools/unblock_retry.py --wait 120  # 等最多 120 秒让对方跑完
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config                      # noqa: E402
import rag_utils as ru             # noqa: E402

REINGEST_STATE = os.path.join(config.DATA_DIR, 'reingest_doc_state.json')
TARGETS = [
    ('知识页', os.path.join(config.DATA_DIR, 'kpage_state.json')),
    ('知识图谱', os.path.join(config.DATA_DIR, 'night_state.json')),
]
# 这两个进程写的就是上面两份状态文件，跑着的时候改会被覆盖
WRITERS = ('knot.py', 'night_worker.py')


def _writers_running() -> list[str]:
    try:
        out = subprocess.run(['ps', '-eo', 'args='], capture_output=True,
                             text=True, timeout=10).stdout
    except Exception:                                   # noqa: BLE001
        return []
    return [w for w in WRITERS if w in out]


def _wait_idle(max_wait: int) -> list[str]:
    """等对方跑完；返回仍然在跑的进程（空 = 可以动）。"""
    deadline = time.time() + max_wait
    while True:
        busy = _writers_running()
        if not busy or time.time() >= deadline:
            return busy
        time.sleep(5)


def load_done() -> set[str]:
    """重入库已完成文档的绝对路径集合。"""
    try:
        with open(REINGEST_STATE, 'r', encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        return set()
    src = os.path.abspath(config.WORKDOCS_DIR)
    out = set()
    for rel in (d.get('done') or []):
        out.add(os.path.normpath(os.path.join(src, str(rel))))
    return out


def unblock(state_path: str, done: set[str], dry_run: bool) -> dict:
    """从一份状态文件里摘掉这些文档。返回计数。"""
    try:
        with open(state_path, 'r', encoding='utf-8') as f:
            st = json.load(f)
    except (OSError, ValueError):
        return {'before_attempts': 0, 'before_failed': 0, 'cleared_attempts': 0,
                'cleared_failed': 0, 'changed': False, 'missing': True}

    attempts = st.get('failed_attempts') or {}
    failed = st.get('failed') or []
    hit_a = [k for k in attempts if os.path.normpath(k) in done]
    hit_f = [k for k in failed if os.path.normpath(str(k)) in done]
    res = {'before_attempts': len(attempts), 'before_failed': len(failed),
           'cleared_attempts': len(hit_a), 'cleared_failed': len(hit_f),
           'changed': bool(hit_a or hit_f), 'missing': False}
    if dry_run or not res['changed']:
        return res

    for k in hit_a:
        attempts.pop(k, None)
    keep = set(hit_f)
    st['failed_attempts'] = attempts
    st['failed'] = [x for x in failed if x not in keep]
    st['unblocked_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    # 改前留一份，出错能对回去
    bak_dir = os.path.join(config.DATA_DIR, '.bak')
    os.makedirs(bak_dir, exist_ok=True)
    try:
        bak = os.path.join(bak_dir, os.path.basename(state_path) + '.unblock')
        with open(state_path, 'r', encoding='utf-8') as src_f, \
                open(bak, 'w', encoding='utf-8') as dst_f:
            dst_f.write(src_f.read())
    except OSError:
        pass
    ru.write_json(state_path, st)
    return res


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    dry_run = '--dry-run' in argv
    max_wait = 0
    for i, a in enumerate(argv):
        if a == '--wait' and i + 1 < len(argv):
            try:
                max_wait = int(argv[i + 1])
            except ValueError:
                max_wait = 0
    done = load_done()
    if not done:
        print('[unblock] 重入库还没有成功记录，没东西可放行')
        return 0

    busy = _wait_idle(max_wait)
    if busy:
        print('[unblock] %s 正在跑，先不动状态文件（稍后再来）' % '/'.join(busy))
        return 3

    print('[unblock] 重入库已完成 %d 篇，检查是否被拉黑' % len(done))
    total_a = total_f = 0
    for label, path in TARGETS:
        r = unblock(path, done, dry_run)
        if r['missing']:
            print('  %-5s %s（还没生成过，跳过）' % (label, os.path.basename(path)))
            continue
        total_a += r['cleared_attempts']
        total_f += r['cleared_failed']
        verb = '会放行' if dry_run else '已放行'
        print('  %-5s %s：%s 失败计数 %d 条 / 失败清单 %d 条'
              % (label, os.path.basename(path), verb,
                 r['cleared_attempts'], r['cleared_failed']))
    if dry_run:
        print('[unblock] dry-run：不动文件（计数 %d / %d）' % (total_a, total_f))
    else:
        print('[unblock] 完成：解除失败计数 %d 条、失败清单 %d 条' % (total_a, total_f))
    return 0


if __name__ == '__main__':
    sys.exit(main())
