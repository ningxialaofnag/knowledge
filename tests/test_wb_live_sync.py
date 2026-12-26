#!/usr/bin/env python3
"""tests/test_wb_live_sync.py — S-618 WorkBuddy 实时同步回归。

覆盖：
  1. 老版 ~/.workbuddy 与新版 ~/.workbuddy-ai 的 JSONL 同时导出，按各自 DB 取标题；
  2. 文件变化会改变指纹，相同内容不误触发；
  3. 监听线程只在防抖后调用一次同步；成功后记下新指纹、pending=false；
  4. dsh_conv_sync.py --wb-only --no-ingest 可独立走通并把状态写进 _run.babi；
  5. 界面有 WorkBuddy 实时状态说明，且不再把机器人渠道写成旧“渠道”。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
import wb_conv_export as wb  # noqa: E402
import wb_live_sync as live  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok   %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s  %s' % (name, detail))


def _write_msg(root: Path, slug: str, sid: str, text: str, ts_ms: int):
    d = root / 'projects' / slug
    d.mkdir(parents=True, exist_ok=True)
    p = d / (sid + '.jsonl')
    row = {
        'type': 'message', 'role': 'user', 'timestamp': ts_ms,
        'content': [{'type': 'input_text', 'text': '<user_query>%s</user_query>' % text}],
    }
    p.write_text(json.dumps(row, ensure_ascii=False) + '\n', encoding='utf-8')
    return p


def main():
    tmp = tempfile.mkdtemp(prefix='wb-live-20261226-')
    old_data, old_conv = config.DATA_DIR, config.CONV_DIR
    old_merge = wb.doubao.merge_days
    old_state = wb.STATE
    old_auto = live._auto_sync_enabled
    try:
        config.DATA_DIR = os.path.join(tmp, 'data')
        config.CONV_DIR = os.path.join(tmp, 'conversations')
        os.makedirs(config.DATA_DIR, exist_ok=True)
        os.makedirs(config.CONV_DIR, exist_ok=True)
        oldhome = Path(tmp) / '.workbuddy'
        newhome = Path(tmp) / '.workbuddy-ai'
        p_old = _write_msg(oldhome, 'Users-kevin-old', 'aaaaaaaa-old-session', '老版问一句', 1798268000000)
        p_new = _write_msg(newhome, 'Users-kevin-new', 'bbbbbbbb-new-session', '新版问一句', 1798268005000)

        print('[1] 同时读取老版 WorkBuddy 与新版 WorkBuddy AI')
        captured = {}

        def fake_merge(buckets):
            captured['buckets'] = buckets
            return sum(len(v) for v in buckets.values())

        wb.doubao.merge_days = fake_merge
        wb.STATE = os.path.join(tmp, 'data', 'wb_conv_state.json')
        r = wb.run(dry_run=False, verbose=False, homes=[str(oldhome), str(newhome)])
        state = json.loads(Path(wb.STATE).read_text(encoding='utf-8'))
        sessions = {m.get('session') for arr in captured.get('buckets', {}).values() for m in arr}
        check('两个数据根共导出 2 个文件/2 个会话/2 条消息',
              r.get('files') == 2 and r.get('sessions') == 2 and r.get('messages') == 2, str(r))
        check('两份会话都进入归档，不丢新版目录',
              'xiaomi:aaaaaaaa' in sessions and 'xiaomi:bbbbbbbb' in sessions, str(sessions))
        check('状态记录两个根目录', len(state.get('homes') or []) == 2, str(state))

        print('[2] 指纹只随 WorkBuddy JSONL 变化')
        fp1, n1, b1 = live._scan([str(oldhome), str(newhome)])
        fp1b, n1b, b1b = live._scan([str(oldhome), str(newhome)])
        check('未变化时指纹相同', fp1 == fp1b and n1 == n1b == 2 and b1 == b1b, (fp1, fp1b, n1))
        with p_new.open('a', encoding='utf-8') as fh:
            fh.write(json.dumps({
                'type': 'message', 'role': 'assistant', 'timestamp': 1798268006000,
                'content': [{'type': 'output_text', 'text': '新版答一句'}],
            }, ensure_ascii=False) + '\n')
        fp2, n2, b2 = live._scan([str(oldhome), str(newhome)])
        check('追加消息后指纹变化、文件数不变', fp2 != fp1 and n2 == 2 and b2 > b1, (fp1, fp2, n1, n2))

        print('[3] 监听线程：防抖后触发一次，成功后清 pending')
        live._auto_sync_enabled = lambda: True
        live._persist({'fingerprint': fp2, 'pending': False})
        calls = []
        done = threading.Event()

        def fake_runner(homes):
            calls.append(list(homes))
            done.set()
            return {'ok': True, 'busy': False, 'rc': 0, 'output': '[done-wb] 0.0s'}

        stop = threading.Event()
        t = threading.Thread(
            target=live._loop,
            args=(stop, fake_runner, 0.05, 0.05, lambda: [str(oldhome), str(newhome)]),
            daemon=True,
        )
        t.start()
        time.sleep(0.15)
        check('没有文件变化时不触发同步', len(calls) == 0, calls)
        with p_new.open('a', encoding='utf-8') as fh:
            fh.write(json.dumps({
                'type': 'message', 'role': 'user', 'timestamp': 1798268007000,
                'content': [{'type': 'input_text', 'text': '<user_query>再问一句</user_query>'}],
            }, ensure_ascii=False) + '\n')
        check('新消息出现后在 2 秒内调用同步', done.wait(2.0) and len(calls) == 1, calls)
        fp3, _n3, _b3 = live._scan([str(oldhome), str(newhome)])
        deadline = time.time() + 2.0
        saved = {}
        while time.time() < deadline:
            saved = json.loads(Path(live._state_path()).read_text(encoding='utf-8'))
            if saved.get('pending') is False and saved.get('fingerprint') == fp3:
                break
            time.sleep(0.05)
        check('同步完成后记录新指纹且 pending=false',
              saved.get('pending') is False and saved.get('fingerprint') == fp3, str(saved))
        check('监听线程结束后状态为 running=false',
              (stop.set(), t.join(1.0), not t.is_alive())[-1], 'thread still alive')

        print('[4] 只同步 WorkBuddy 的独立命令可走通（不加载模型）')
        tmp2 = os.path.join(tmp, 'cli')
        for sub in ('data', 'sources', 'logs'):
            os.makedirs(os.path.join(tmp2, sub), exist_ok=True)
        env = dict(os.environ)
        env.update({
            'RAG_DATA_DIR': os.path.join(tmp2, 'data'),
            'RAG_SOURCES_DIR': os.path.join(tmp2, 'sources'),
            'RAG_LOG_DIR': os.path.join(tmp2, 'logs'),
            'WB_HOME': str(oldhome),
            'HF_HUB_OFFLINE': '1',
            'KB_WORKBUDDY_LIVE': '1',
        })
        cp = subprocess.run(
            [sys.executable, str(ROOT / 'dsh_conv_sync.py'),
             '--force', '--wb-only', '--live', '--no-ingest'],
            cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=60,
        )
        sync_json = Path(tmp2, 'data', 'conv_sync.json')
        check('独立命令创建 conv_sync 状态文件', cp.returncode == 0 and sync_json.is_file(),
              'rc=%s out=%r err=%r' % (cp.returncode, cp.stdout[-400:], cp.stderr[-200:]))
        cli_state = json.loads(sync_json.read_text(encoding='utf-8')) if sync_json.is_file() else {}
        run_babi = (cli_state.get('_run') or {}).get('babi') or {}
        run_dsh = (cli_state.get('_run') or {}).get('dsh') or {}
        check('--wb-only --no-ingest rc=0 且只写 _run.babi',
              cp.returncode == 0 and run_babi.get('ok') is True
              and run_babi.get('new') == 1 and run_dsh == {},
              '%s %s %s' % (cp.returncode, cp.stdout[-300:], run_babi))
        check('独立命令生成 WorkBuddy 归档文件',
              any(Path(tmp2, 'data', 'conversations').glob('*.json'))
              if Path(tmp2, 'data', 'conversations').is_dir() else False,
              str(Path(tmp2, 'data').glob('*')))

        print('[5] 页面明确显示实时同步，并清除旧渠道文案')
        tmpl = (ROOT / 'templates' / 'main.html').read_text(encoding='utf-8')
        check('页面有 WorkBuddy 实时状态字段和说明',
              'workbuddy_live' in tmpl and '实时同步已开' in tmpl
              and '应用运行时新消息自动进来' in tmpl)
        check('微信行不再写旧的“系统设置 → 渠道 → 微信”',
              '系统设置 → 机器人渠道 → 微信机器人' in tmpl
              and '系统设置 → 渠道 → 微信' not in tmpl)
        check('旧壳文案仍保留“其他电脑不会自动同步”的边界',
              '其他电脑的本地记录不会自动过来' in tmpl)
    finally:
        wb.doubao.merge_days = old_merge
        wb.STATE = old_state
        live._auto_sync_enabled = old_auto
        config.DATA_DIR, config.CONV_DIR = old_data, old_conv
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n== 通过 %d 项 / 失败 %d 项 ==' % (PASS, FAIL))
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
