#!/usr/bin/env python3
"""tests/test_im_sessions.py — 微信里怎么切换对话框（S-94）。

用户 2026-12-12 的原话：
    「微信或者其他的通讯工具接进来以后，它怎么切换对话框？用什么方式切换？
      切到哪一个智能体，哪一个对话框？」

微信里没有侧栏、没有按钮，所以只有一种可行的方式：**回数字**。
这里守住的几件事：

  1. /list 给的编号表里，电脑上开的会话（channel=web）也能看见、也能切过去，
     切过去之后微信说的话就写进那个会话 —— 电脑上开的稿子，手机上接着说；
  2. 编号表发出去之后又冒出新话题，回「3」仍然切到当时那个 3（按 snapshot 走）；
  3. /new 不再归档旧话题，旧话题留在列表里随时切回（以前归档=丢）；
  4. 15 分钟内没给过列表时，一个纯数字就是普通消息，不抢用户的字；
  5. 切话题这种命令的回复不进会话历史（否则列表会污染模型上下文）。

跑法：
    ./venv/bin/python tests/test_im_sessions.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import config                                        # noqa: E402
from agent import im as IM                           # noqa: E402
from agent import session as S                       # noqa: E402

OK = 0
FAIL = 0
USER = 'wx_self'


def check(name, cond, detail=''):
    global OK, FAIL
    if cond:
        OK += 1
        print(f'  ok   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}  {detail}')


def eq(name, got, want):
    check(name, got == want, f'期望 {want!r} 实际 {got!r}')


def say(channel, text, user=USER):
    """走真实入口：投递一条消息，命令类立刻返回终态 run。"""
    res = IM.start(channel, user, text)
    if not res.get('ok'):
        return None, res
    run = IM.get(res['run_id'])
    return (run.reply if run else None), res


def main() -> int:
    global OK, FAIL
    tmp = tempfile.mkdtemp(prefix='kb_im_sess_')
    S.reset_for_tests(os.path.join(tmp, 'agent.db'))
    IM.reset_for_tests()
    empty = tempfile.mkdtemp(prefix='kb_im_out_')
    saved_export = config.EXPORT_DIR
    config.EXPORT_DIR = empty          # 命令回复不写文件，但别让别处误写共享盘
    try:
        print('\n== 1. 还没有话题时 ==')
        reply, _ = say('wechat', '/list')
        check('/list 如实说没有话题', '还没有话题' in (reply or ''), reply)

        print('\n== 2. 电脑上先开一个对话，微信里要能看见 ==')
        web_sid = S.create_session('web', 'local', title='二期建设方案')
        S.append_message(web_sid, 'user', '把二期建设方案按季度拆一下')
        S.append_message(web_sid, 'assistant', '好的，拆成四个季度……')
        reply, _ = say('wechat', '/list')
        check('网页上开的会话出现在微信列表里', '二期建设方案' in (reply or ''), reply)
        check('列表带来源标记', '网页' in (reply or ''), reply)
        check('列表带编号', '1.' in (reply or '') or '▶ 1.' in (reply or ''), reply)

        print('\n== 3. 回数字切过去，而且真的写进那个会话 ==')
        reply, _ = say('wechat', '1')
        check('切换回执带话题名', '二期建设方案' in (reply or ''), reply)
        check('回执带「上次说到」便于接话', '上次说到' in (reply or ''), reply)
        sid, created = IM._find_or_create('wechat', USER, '继续')
        eq('后续消息落到那个网页会话', sid, web_sid)
        check('没有多建会话', not created)
        row = S.get_conn().execute(
            'SELECT session_id FROM im_bindings WHERE channel=? AND user_id=?',
            ('wechat', USER)).fetchone()
        eq('指针落库（进程重启也认）', row['session_id'] if row else None, web_sid)

        print('\n== 4. /new 不归档旧话题，旧的还能切回 ==')
        reply, _ = say('wechat', '/new 报销流程梳理')
        check('/new 回执说明旧话题还在', '没删' in (reply or ''), reply)
        new_sid = IM._find_or_create('wechat', USER, 'x')[0]
        check('新话题是另一个会话', new_sid != web_sid, new_sid)
        eq('旧话题没被归档', (S.get_session(web_sid) or {}).get('archived'), 0)
        reply, _ = say('wechat', '/list')
        check('新旧话题都在列表里', ('报销流程梳理' in (reply or '')
                                     and '二期建设方案' in (reply or '')), reply)
        # 旧话题排在第几个，就回第几个
        idx = [ln for ln in (reply or '').splitlines() if '二期建设方案' in ln][0]
        n = int(idx.split('.')[0].replace('▶', '').strip())
        reply, _ = say('wechat', str(n))
        eq('按编号切回旧话题', IM._find_or_create('wechat', USER, 'y')[0], web_sid)

        print('\n== 5. 编号表是「当时那个 3」，不是「此刻的 3」==')
        reply, _ = say('wechat', '/list')
        ids = IM._load_pick('wechat', USER)
        check('列表快照已存', len(ids) >= 2, ids)
        target = ids[-1]
        # 列表发出去之后，电脑上又开一个新会话（会把「最新」挤到后面）
        S.create_session('web', 'local', title='临时插进来的新话题')
        reply, _ = say('wechat', str(len(ids)))
        eq('仍然切到当时的最后一号', IM._find_or_create('wechat', USER, 'z')[0], target)

        print('\n== 6. 已归档的话题不能被数字切到 ==')
        S.archive_session(target)
        reply, _ = say('wechat', str(len(ids)))
        check('归档后如实说没这一号', '没有第' in (reply or ''), reply)

        print('\n== 7. 列表过期后，纯数字还原成普通消息 ==')
        IM._save_pick('wechat', USER, ['s_nonexistent'])
        S.get_conn().execute('UPDATE im_picks SET created_at=1 WHERE channel=? AND user_id=?',
                             ('wechat', USER))
        S.get_conn().commit()
        run = IM._handle_command('wechat', USER, '8')
        eq('过期后数字不抢', run, None)

        print('\n== 8. 改名 / 删 / 状态 ==')
        cur = IM._find_or_create('wechat', USER, 'q')[0]
        reply, _ = say('wechat', '/rename 报表模板')
        check('改名回执', '报表模板' in (reply or ''), reply)
        eq('标题真的改了', (S.get_session(cur) or {}).get('title'), '报表模板')
        reply, _ = say('wechat', '/status')
        check('状态里有当前话题', '当前话题' in (reply or ''), reply)
        check('状态里带来源', '来源' in (reply or ''), reply)
        reply, _ = say('wechat', '/del')
        check('删掉回执', '删掉了' in (reply or ''), reply)
        eq('删掉的是归档不是物理删', (S.get_session(cur) or {}).get('archived'), 1)
        after = IM._find_or_create('wechat', USER, 'w')[0]
        check('/del 后自动落到另一个话题或新建', bool(after) and after != cur, after)

        print('\n== 9. 命令回复不污染会话历史 ==')
        sid = IM._find_or_create('wechat', USER, 'r')[0]
        before = S.message_count(sid)
        say('wechat', '/list')
        eq('列表不进历史', S.message_count(sid), before)

        print('\n== 10. 帮助里写清了怎么切（主推最短写法） ==')
        reply, _ = say('wechat', '/help')
        for word in ('/l', '/s3', '/n', '/d', '/h'):
            check(f'帮助含 {word}', word in (reply or ''), reply)

        print('\n== 12. 短命令：尽量少打字母（用户 2026-12-12 的要求） ==')
        # /l 与 /list 等价
        reply_l, _ = say('wechat', '/l')
        reply_long, _ = say('wechat', '/list')
        check('/l 就是列表', '你的对话' in (reply_l or ''), reply_l)
        check('/l 与 /list 同一张表',
              [ln.split('（')[0] for ln in (reply_l or '').splitlines()[1:-1]]
              == [ln.split('（')[0] for ln in (reply_long or '').splitlines()[1:-1]],
              f'{reply_l!r} vs {reply_long!r}')
        # /s3 连写、/3 更短，都切到第 3 个 —— 先铺三个话题，别靠别的用例碰巧剩几个
        for t in ('短命令A', '短命令B', '短命令C'):
            S.create_session('web', 'local', title=t)
        reply, _ = say('wechat', '/l')
        ids = IM._load_pick('wechat', USER)
        check('/l 后至少有三个号', len(ids) >= 3, ids)
        reply, _ = say('wechat', '/s3')
        check('/s3 有切换回执', '已切到' in (reply or ''), reply)
        eq('/s3 切到第 3 个', IM._find_or_create('wechat', USER, 'm')[0], ids[2])
        reply, _ = say('wechat', '/1')
        check('/1 有切换回执', '已切到' in (reply or ''), reply)
        eq('/1 切到第 1 个', IM._find_or_create('wechat', USER, 'm2')[0], ids[0])
        # 长写法不许坏：老用户还在用 /list、/s 3
        reply, _ = say('wechat', '/s 2')
        eq('/s 2 仍然认', IM._find_or_create('wechat', USER, 'm3')[0], ids[1])
        # /n、/r、/d、/st、/h 短写都认
        reply, _ = say('wechat', '/n 短命令测试')
        check('/n 开新话题', '短命令测试' in (reply or ''), reply)
        short_sid = IM._find_or_create('wechat', USER, 'k')[0]
        reply, _ = say('wechat', '/r 短名')
        eq('/r 改名生效', (S.get_session(short_sid) or {}).get('title'), '短名')
        reply, _ = say('wechat', '/st')
        check('/st 报状态', '当前话题' in (reply or ''), reply)
        reply, _ = say('wechat', '/h')
        check('/h 出帮助', '切换话题' in (reply or ''), reply)
        reply, _ = say('wechat', '/d')
        check('/d 删当前', '删掉了' in (reply or ''), reply)

        print('\n== 11. 老用户升级上来：没有指针时沿用最近会话 ==')
        S.reset_for_tests(os.path.join(tmp, 'agent2.db'))
        IM.reset_for_tests()
        legacy = S.create_session('wechat', 'old_user', title='升级前的话题')
        sid, created = IM._find_or_create('wechat', 'old_user', '接着聊')
        eq('沿用最近活跃会话', sid, legacy)
        check('没有多建', not created)
    finally:
        config.EXPORT_DIR = saved_export
        S.close()
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(empty, ignore_errors=True)

    print(f'\n{"PASS" if FAIL == 0 else "FAIL"}: {OK} 通过 / {FAIL} 失败')
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
