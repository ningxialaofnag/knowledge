#!/usr/bin/env python3
"""S-604：对话记录同步简化（选文件导入豆包 + 免费来源自动找到 + 一键同步）。

只使用临时目录与 Flask 测试客户端，不启动同步进程、不碰生产数据。
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok   %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s  %s' % (name, detail))


def main():
    tmp = tempfile.mkdtemp(prefix='kb-conv-simplify-')
    sources = os.path.join(tmp, 'sources')
    data = os.path.join(tmp, 'data')
    convs = os.path.join(tmp, 'conversations')
    os.makedirs(os.path.join(sources, '对话'), exist_ok=True)
    os.makedirs(data, exist_ok=True)
    old = (getattr(config, 'SOURCES_DIR', None), getattr(config, 'DATA_DIR', None),
           getattr(config, 'CONV_DIR', None))
    config.SOURCES_DIR = sources
    config.DATA_DIR = data
    config.CONV_DIR = convs
    try:
        import conv_sync as cs
        from flask import Flask

        cs.DATA_DIR = data
        cs.STATE = os.path.join(data, 'conv_sync.json')
        cs.PY = sys.executable
        calls = []

        def fake_run_now():
            calls.append(1)
            return {'ok': True, 'msg': '模拟同步完成'}

        cs.run_now = fake_run_now
        app = Flask(__name__)
        cs.register(app)
        client = app.test_client()

        print('[1] 默认目录选择：有导出文件的目录优先于空壳 sources')
        downloads = os.path.join(tmp, 'Downloads')
        os.makedirs(downloads)
        Path(downloads, '豆包-10月.md').write_text('会话 ID: 123\n', encoding='utf-8')
        fake_src = {'defaults': [sources, downloads], 'check': cs._count_doubao}
        check('选中有豆包文件的下载目录',
              cs._default_choice(fake_src) == downloads, cs._default_choice(fake_src))

        print('[2] 选文件导入豆包：不填目录也能保存并触发一键同步')
        resp = client.post('/api/conv/sync/import_doubao', data={
            'files': [
                (io.BytesIO(b'# export\n'), '我的导出.md'),
                (io.BytesIO(b'not markdown'), '备注.txt'),
            ],
        }, content_type='multipart/form-data')
        body = resp.get_json()
        dest = os.path.join(sources, '对话', '豆包导入')
        saved = os.path.join(dest, '豆包-我的导出.md')
        check('返回 200 且文件已改名并落到豆包导入目录',
              resp.status_code == 200 and os.path.isfile(saved) and '豆包-我的导出.md' in os.listdir(dest),
              '%s %s %s' % (resp.status_code, body, os.listdir(dest) if os.path.isdir(dest) else []))
        check('非 Markdown 被跳过且在返回中说明',
              body.get('skipped') == ['备注.txt'] or '备注.txt' in (body.get('skipped') or []), str(body))
        cfg = json.loads(Path(cs.STATE).read_text(encoding='utf-8'))
        check('保存的豆包目录指向导入位置',
              (cfg.get('doubao') or {}).get('dir') == dest, str(cfg.get('doubao')))
        check('导入后触发一次立即同步全部', len(calls) == 1 and body.get('ok') is True, str(body))
        env = cs._run_env_for({'doubao': {'dir': dest}})
        check('一键同步把豆包目录传给后台脚本',
              env.get('KB_DOUBAO_DIR') == dest, str(env.get('KB_DOUBAO_DIR')))
        wb_parent = os.path.join(tmp, 'wbparent')
        os.makedirs(os.path.join(wb_parent, '.workbuddy', 'projects'))
        env2 = cs._run_env_for({'babi': {'dir': wb_parent}})
        check('WorkBuddy 父目录会规范化成 .workbuddy',
              env2.get('WB_HOME') == os.path.join(wb_parent, '.workbuddy'), str(env2.get('WB_HOME')))

        print('[3] 上传失败与没有文件有明确提示')
        r = client.post('/api/conv/sync/import_doubao', data={}, content_type='multipart/form-data')
        check('没选文件返回 400 与中文提示',
              r.status_code == 400 and '没有收到文件' in (r.get_json() or {}).get('error', ''), str(r.get_json()))
        r = client.post('/api/conv/sync/import_doubao', data={
            'files': [(io.BytesIO(b'x'), 'a.txt')],
        }, content_type='multipart/form-data')
        check('只选非 Markdown 返回 400 且不触发同步',
              r.status_code == 400 and len(calls) == 1, '%s %s' % (r.status_code, r.get_json()))

        print('[4] 模板只保留一个主操作，路径输入收进高级')
        tmpl = (ROOT / 'templates' / 'main.html').read_text(encoding='utf-8')
        for must in ('id="csRunAllBtn"', '立即同步全部', 'id="csDoubaoSlot"',
                     '登录豆包', '同步设置', 'csDoubaoLogin()', 'csDoubaoConfig()',
                     '高级：没自动找到', '只是连接聊天机器人'):
            check('界面包含 %s' % must, must in tmpl)
        check('微信不再被引导成个人聊天记录同步', '去渠道连接' not in tmpl
              and '微信里的聊天会跟着' not in tmpl)
        check('旧的“选导出文件”主入口已换成应用内登录', '选择豆包导出的文件…' not in tmpl)
        for gone in ('怎么配（点开看）', '四个来源各自独立', '自动探测</button>'):
            check('界面不再出现 %s' % gone, gone not in tmpl)
        check('一对一来源的写入按钮放在可展开的高级区里',
              'id="csPath-\'+esc(s.key)' in tmpl and 'cs-advanced' in tmpl,
              'csPath marker missing')
        print('[4b] WorkBuddy 只宣称读取这台电脑，并给出官方迁移路线')
        for must in ('WorkBuddy（这台电脑）', '其他电脑的本地记录不会自动过来',
                     '设置 → 数据与安全 → 电脑数据迁移', '手机上的云电脑任务不在这份本机记录里'):
            check('界面包含 %s' % must, must in tmpl)
        st = client.get('/api/conv/sync/status').get_json()
        wb = next(s for s in st.get('sources', []) if s.get('key') == 'babi')
        check('WorkBuddy 来源描述说明只读这台电脑',
              '这台电脑' in str(wb.get('desc')) and '不会自动' in str(wb.get('desc')), str(wb.get('desc')))
        print('[5] 微信渠道不是个人微信聊天记录同步')
        st = client.get('/api/conv/sync/status').get_json()
        wx = next(s for s in st.get('sources', []) if s.get('key') == 'wechat')
        check('状态文案说清「渠道里的微信只是聊天机器人」',
              '暂不支持' in str(wx.get('desc')) and '聊天机器人' in str(wx.get('desc')), str(wx))
        r = client.post('/api/conv/sync/run', json={'key': 'wechat'})
        check('微信同步请求明确拒绝且不跳去渠道',
              r.status_code == 400 and '暂不支持' in str((r.get_json() or {}).get('error'))
              and '渠道' in str((r.get_json() or {}).get('error')), str(r.get_json()))
        print('[5b] 渠道页把微信机器人说清楚，避免再次误当成聊天记录同步')
        new_shell = (ROOT / 'kb-next' / 'src' / 'langbot' / 'templates_user' / 'main.html').read_text(encoding='utf-8')
        channel_js = (ROOT / 'kb-next' / 'src' / 'langbot' / 'static_user' / 'ui-v2' /
                      'settings-agent.js').read_text(encoding='utf-8')
        check('旧壳侧栏与页头不再只叫“渠道”',
              'data-sec="agent_channels" onclick="setSec(\'agent_channels\',1)">机器人渠道<' in tmpl
              and '给机器人收发消息用 · 不是聊天记录同步' in tmpl
              and '机器人渠道（不是聊天记录同步）' in new_shell)
        check('新壳渠道页顶部显著写明“不会读取、导出或同步个人微信聊天记录”',
              'id="agentWechatNotSync"' in new_shell
              and '不会读取、导出或同步你的个人微信聊天记录' in new_shell
              and '个人微信聊天记录目前不支持自动同步' in new_shell)
        check('微信登录按钮与状态都标明是机器人',
              '登录微信机器人（不读聊天记录）' in new_shell
              and '微信机器人已登录（仅用于机器人对话，不会读取聊天记录）' in channel_js
              and '微信扫码登录' not in new_shell)
        check('空状态与微信平台提示不再把人导向“微信扫码登录”',
              '想同步聊天记录，请返回「对话记录」' in channel_js
              and '它不是个人微信消息同步' in channel_js
              and '微信机器人：只用于机器人收发消息，不会读取或同步个人微信聊天记录' in channel_js)
    finally:
        config.SOURCES_DIR, config.DATA_DIR, config.CONV_DIR = old
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n== 通过 %d 项 / 失败 %d 项 ==' % (PASS, FAIL))
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
