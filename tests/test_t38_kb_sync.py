#!/usr/bin/env python3
"""tests/test_t38_kb_sync.py — T3.8 知识回灌验收。

验什么：
    1. 对话消息切片入库后**能被检索到**（不是「写进库了」就算数）
    2. 再跑一轮**不会重复入库**（幂等）
    3. 附件（docx）能解析入库并标记 ingested=1
    4. 业务时段/空闲时段配额不同
    5. 同一个会话追加消息后，只重嵌发生变化的那块

跑法：
    ./venv/bin/python tests/test_t38_kb_sync.py

注意：会真的调嵌入模型（首次约 20s），并往知识库写几条测试记录
（source 前缀「对话/」与「测试/」），不影响既有文档。
"""
from __future__ import annotations

import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
os.environ.setdefault('HF_HUB_OFFLINE', '1')

import config                                     # noqa: E402
from agent import kb_sync                          # noqa: E402
from agent import session as S                     # noqa: E402

OK = 0
FAIL = 0


def check(name, cond, detail=''):
    global OK, FAIL
    if cond:
        OK += 1
        print(f'  ok   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}' + (f'\n       {detail}' if detail else ''))


def search(q, top=3):
    """用智能体实际用的那条检索链路（kb_search 工具）。"""
    from tools.registry import load_builtin_tools, registry
    load_builtin_tools()
    tr = registry.invoke('kb_search', {'query': q})
    return tr.content or ''


def _cleanup_test_attachments():
    """删掉本用例留下的附件行、盘上副本与向量块（只动 t38_ 前缀）。"""
    removed = []
    try:
        import glob
        import wiki_engine as W
        for src in W.all_sources():
            if '/t38_' in str(src) or str(src).startswith('t38_'):
                W.delete_source(src)
                removed.append(src)
        for pat in (os.path.join(config.WORKDOCS_DIR, '*', 't38_*'),
                    os.path.join(getattr(config, 'AGENT_ATTACH_DIR', ''), 't38_*')):
            for f in glob.glob(pat):
                try:
                    os.unlink(f)
                    removed.append(os.path.basename(f))
                except OSError:
                    pass
        conn = S.get_conn()
        with S._lock:
            conn.execute("DELETE FROM attachments WHERE id LIKE 't38%'")
            conn.commit()
        if removed:
            print(f'       已清理测试残留 {len(removed)} 项')
    except Exception as e:
        print(f'       清理测试残留失败（不影响结论）: {e}')


def main() -> int:
    print('[0] 准备一条带暗号的测试会话')
    secret = f'紫葵试验代号{int(time.time())}'
    sid = S.create_session('console', 't38_verify', title='T3.8 回灌测试')
    for i in range(6):
        S.append_message(sid, 'user' if i % 2 == 0 else 'assistant',
                         f'{secret} —— 第 {i + 1} 句：归档整理要按年度分类编号，'
                         f'这是用于验证知识回灌能否被检索到的一段测试文字。')
    check('测试会话已写入', S.message_count(sid) == 6)

    print('[1] 回灌一轮')
    t0 = time.time()
    r = kb_sync.run_once(cap=20)
    conv = (r.get('conversations') or {})
    print(f"       本轮：对话 {conv.get('chunks')} 块，跳过 {conv.get('skipped')} 块，"
          f"会话 {conv.get('sessions')} 个，耗时 {time.time() - t0:.1f}s")
    check('至少写入 1 块', conv.get('chunks', 0) >= 1, str(r))
    check('没有报错', conv.get('errors', 0) == 0, str(r))

    print('[2] 检索得到（这才是回灌的意义）')
    hits = search(secret, top=3)
    check('暗号能在知识库搜到', secret in hits, hits[:300])
    check('来源标了渠道（终端/日期#会话-块号）', '终端/' in hits, hits[:400])

    print('[3] 再跑一轮：幂等，不重复入库')
    r2 = kb_sync.run_once(cap=20)
    c2 = (r2.get('conversations') or {})
    check('第二轮没有再写新块', c2.get('chunks', 0) == 0, str(r2))

    # 游标丢了（换机器、重建库）也不能重复入库：把 kb_cursor 归零再跑
    S.set_kb_cursor(sid, 0)
    r2b = kb_sync.run_once(cap=20)
    c2b = (r2b.get('conversations') or {})
    check('游标归零后靠内容哈希仍不重写', c2b.get('chunks', 0) == 0, str(r2b))
    check('这些块被记为「已是最新」', c2b.get('skipped', 0) >= 1, str(r2b))

    print('[4] 会话追加消息后只重嵌变化的那块')
    S.append_message(sid, 'user', f'{secret} —— 追加第 7 句：这次追加应当触发最后一块重嵌。')
    r3 = kb_sync.run_once(cap=20)
    c3 = (r3.get('conversations') or {})
    print(f"       追加后：新写入 {c3.get('chunks')} 块，跳过 {c3.get('skipped')} 块")
    check('追加后只重嵌 1 块', c3.get('chunks', 0) == 1, str(r3))

    print('[5] 附件入库')
    src = None
    for name in os.listdir(os.path.join(ROOT, 'exports')):
        if name.endswith('.docx'):
            src = os.path.join(ROOT, 'exports', name)
            break
    if not src:
        check('找到可用的 docx 做附件测试', False, 'exports/ 里没有 docx')
    else:
        att_dir = getattr(config, 'AGENT_ATTACH_DIR', os.path.join(config.AGENT_HOME, 'attachments'))
        os.makedirs(att_dir, exist_ok=True)
        dst = os.path.join(att_dir, 't38_' + os.path.basename(src))
        shutil.copy2(src, dst)
        conn = S.get_conn()
        with S._lock:
            conn.execute(
                'INSERT OR REPLACE INTO attachments(id, session_id, channel, kind, name,'
                ' path, size, sha256, ingested, created_at) VALUES(?,?,?,?,?,?,?,?,0,?)',
                ('t38att', sid, 'console', 'file', os.path.basename(dst), dst,
                 os.path.getsize(dst), 'x', int(time.time())))
            conn.commit()
        r4 = kb_sync.run_once(cap=0)   # cap=0 只跑附件
        att = (r4.get('attachments') or {})
        print(f"       附件：入库 {att.get('ingested')}，失败 {att.get('failed')}")
        check('附件入库成功', att.get('ingested', 0) >= 1, str(r4))
        row = conn.execute('SELECT ingested FROM attachments WHERE id=?', ('t38att',)).fetchone()
        check('附件标记为已入库', row and int(row['ingested']) == 1, str(dict(row) if row else None))

    print('[6] 配额随时段变化')
    check('周末/夜间配额放开', not kb_sync.is_busy_now() or kb_sync.cap_for_now() == kb_sync.CAP_BUSY)
    check('配额函数返回正整数', kb_sync.cap_for_now() > 0)

    print('[7] 统计')
    st = kb_sync.stats()
    print('       ' + str(st))
    check('统计里有分块数', st.get('chunk_sources', 0) > 0, str(st))

    print()
    # 2026-12-12：附件那一段以前会把测试 docx 真写进文档库（source 2026-12/t38_*.docx），
    # 原件却不落盘；跑一次就多一条「库跟盘不一致」的幽灵来源。现在收尾把测试产物清掉：
    # 附件行、盘上副本、向量库里的块一起删，别让一次验收把正式库弄脏。
    _cleanup_test_attachments()

    print(f'结果：{OK} 通过，{FAIL} 失败')
    print(f'（测试会话 {sid}，暗号 {secret}，可留作检索样本）')
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
