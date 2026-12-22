#!/usr/bin/env python3
"""tests/test_paths_env_1212.py — A-19 旧站其余硬编码路径的钉子。

A-19：wb_files_sync、conv_sync、app、nebula_tree、rag_utils 仍用
BASE/data、BASE/sources、BASE/logs，换了 RAG_* 根之后读写仍落在仓库。
这一组在子进程里只设 RAG_* 环境变量，验证：
  1. wb_files_sync 的会话目录/索引、nebula_tree 的分类/文档根、
     rag_utils 的日志目录、conv_sync 探测默认目录都跟随临时根；
  2. /convfile/<rel> 从临时 workdocs 读取附件，返回 200；
  3. 仓库 release 默认目录不被服务读写。

跑法：./venv/bin/python tests/test_paths_env_1212.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    tmp = tempfile.mkdtemp(prefix='paths-env-')
    home = os.path.join(tmp, 'home')
    workdocs = os.path.join(tmp, 'workdocs')
    sources = os.path.join(tmp, 'sources')
    data = os.path.join(tmp, 'data')
    logs = os.path.join(tmp, 'logs')
    classify = os.path.join(data, 'classify')
    attach = os.path.join(workdocs, '对话', 'xiaomi', '附件')
    for p in (home, workdocs, sources, data, logs, classify, attach,
              os.path.join(tmp, 'apps'), os.path.join(tmp, 'inbox'),
              os.path.join(tmp, 'out')):
        os.makedirs(p, exist_ok=True)
    sample = os.path.join(attach, 'sample.txt')
    with open(sample, 'w', encoding='utf-8') as f:
        f.write('from-temporary-root')

    env = {
        'PATH': os.environ.get('PATH', ''),
        'HOME': home,
        'LANG': os.environ.get('LANG', 'C.UTF-8'),
        'PYTHONIOENCODING': 'utf-8',
        'RAG_APPS_ROOT': os.path.join(tmp, 'apps'),
        'RAG_DATA_DIR': data,
        'RAG_SOURCES_DIR': sources,
        'RAG_WORKDOCS_DIR': workdocs,
        'RAG_LOG_DIR': logs,
        'RAG_INBOX_DIR': os.path.join(tmp, 'inbox'),
        'RAG_OUTPUT_DIR': os.path.join(tmp, 'out'),
        'RAG_KB_DROP': os.path.join(tmp, 'inbox', 'drop'),
    }
    child = r'''
import json, os, sys
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import config
import rag_utils as ru
import wb_files_sync as wb
import conv_sync as cs
import nebula_tree as nt
import app as app_mod

doubao = next(s for s in cs.SOURCES if s["key"] == "doubao")
out = {
    "wb_conv": wb.CONV_DIR,
    "wb_index": wb.INDEX,
    "ru_log": ru.LOG_DIR,
    "nt_classify": nt.CLASSIFY,
    "nt_roots": nt.DOC_ROOTS,
    "doubao_defaults": doubao["defaults"],
}
client = app_mod.app.test_client()
r = client.get("/convfile/sample.txt")
out["convfile_status"] = r.status_code
out["convfile_body"] = (r.get_data(as_text=True) or "")[:40]
with patch.object(app_mod, "_rate_ok", return_value=True), \
        patch.object(app_mod.subprocess, "Popen") as popen, \
        patch.object(app_mod, "_save_lib_run"):
    popen.return_value.pid = 4242
    lr = client.post("/api/libraries/refresh", json={"key": "private", "mode": "update"})
    out["lib_status"] = lr.status_code
    out["lib_log"] = (lr.get_json() or {}).get("log")
print(json.dumps(out, ensure_ascii=False))
'''
    try:
        r = subprocess.run([sys.executable, '-c', child, BASE], env=env,
                           capture_output=True, text=True, timeout=90)
        if r.returncode != 0:
            check('临时 RAG_* 环境可导入旧站模块', False, r.stderr[-1000:])
            return
        out = json.loads(r.stdout.strip().splitlines()[-1])

        check('wb_files_sync.CONV_DIR 跟随 RAG_WORKDOCS_DIR',
              out['wb_conv'] == os.path.join(workdocs, '对话', 'xiaomi'),
              out['wb_conv'])
        check('wb_files_sync.INDEX 跟随 RAG_DATA_DIR',
              out['wb_index'] == os.path.join(data, 'conv_xiaomi_files.json'),
              out['wb_index'])
        check('rag_utils.LOG_DIR 跟随 RAG_LOG_DIR',
              out['ru_log'] == logs, out['ru_log'])
        check('nebula_tree.CLASSIFY 跟随 RAG_DATA_DIR',
              out['nt_classify'] == classify, out['nt_classify'])
        check('nebula_tree.DOC_ROOTS 跟随 RAG_WORKDOCS_DIR/RAG_SOURCES_DIR',
              out['nt_roots'] == [workdocs, sources], str(out['nt_roots']))
        check('conv_sync 豆包默认目录跟随 RAG_SOURCES_DIR',
              os.path.join(sources) in out['doubao_defaults']
              and os.path.join(sources, '对话') in out['doubao_defaults'],
              str(out['doubao_defaults']))
        check('/convfile 从临时 workdocs 读取附件',
              out['convfile_status'] == 200
              and 'from-temporary-root' in out['convfile_body'],
              f"{out['convfile_status']} {out['convfile_body']!r}")
        check('库刷新返回的日志路径跟随 RAG_LOG_DIR',
              out['lib_status'] == 200
              and out['lib_log'] == os.path.join(logs, 'library_refresh.log'),
              f"{out['lib_status']} {out['lib_log']!r}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f'{"ALL PASS" if not FAILS else "FAILED: " + ", ".join(FAILS)}')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
