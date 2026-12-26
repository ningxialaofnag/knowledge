#!/usr/bin/env python3
"""应用内豆包登录与同步的基础回归（不联网、不读生产登录态）。

跑法：./venv/bin/python tests/test_doubao_sync.py
覆盖：扫码状态机、会话 Cookie 0600 保存且不泄漏、首次/增量同步、知识记录/文件夹两种目标、
      拔盘/目标不可用时失败不破坏已有文件、分块渲染、调度判断、配置与路由、模板入口。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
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


class Resp:
    def __init__(self, status=200, payload=None, text=''):
        self.status_code = status
        self._payload = payload
        self.text = text if text else json.dumps(payload or {}, ensure_ascii=False)
        self.content = self.text.encode('utf-8')

    def json(self):
        if self._payload is None:
            raise ValueError('not json')
        return self._payload


class FakeLoginSession:
    """模拟 passport 登录：csrf → 二维码 → new/scanned/confirmed → 账号资料。"""
    instances = []
    block_after_enter = False
    block_started = None
    block_release = None
    busy_after_scan = 0
    verify_2046 = 0
    hard_error = None
    qr_ttl = 120

    def __init__(self):
        self.headers = {}
        self.cookies = {}
        self.calls = []
        self.requests = []
        self.poll = 0
        FakeLoginSession.instances.append(self)

    def get(self, url, params=None, headers=None, timeout=None, allow_redirects=True):
        self.calls.append(url)
        self.requests.append((url, dict(params or {}), dict(headers or {})))
        if url.endswith('/login'):
            self.cookies['ttwid'] = 'ttwid-test'
            return Resp(200, text='')
        if 'csrf_token' in url:
            self.cookies['passport_csrf_token'] = 'csrf-test'
            return Resp(200, payload={'data': {'passport_csrf_token': 'csrf-test'}, 'message': 'success'})
        if 'get_qrcode' in url:
            return Resp(200, payload={'data': {
                'error_code': 0, 'token': 'qr-token-test',
                'qrcode': 'data:image/png;base64,FAKEQR',
                'expire_time': time.time() + FakeLoginSession.qr_ttl,
            }, 'message': 'success'})
        if 'check_qrconnect' in url:
            if FakeLoginSession.block_after_enter:
                if FakeLoginSession.block_started is not None:
                    FakeLoginSession.block_started.set()
                if FakeLoginSession.block_release is not None:
                    FakeLoginSession.block_release.wait(3)
            self.poll += 1
            if FakeLoginSession.hard_error:
                return Resp(200, payload={'data': {
                    'error_code': FakeLoginSession.hard_error,
                    'description': '非法请求',
                }, 'message': 'error'})
            if self.poll == 1:
                d = {'error_code': 0, 'status': 'new'}
            elif self.poll == 2:
                d = {'error_code': 0, 'status': 'scanned'}
            elif FakeLoginSession.verify_2046 > 0:
                FakeLoginSession.verify_2046 -= 1
                # 2046 是账号安全二次验证：官方登录页不丢掉二维码，
                # 继续轮询同一个 token，直到用户在官方页面/App 完成验证。
                d = {'error_code': 2046, 'description': '为保证账号安全，暂不支持此操作'}
            elif FakeLoginSession.busy_after_scan > 0:
                FakeLoginSession.busy_after_scan -= 1
                # 手机端确认后官方短暂返回服务繁忙：没有 status 字段
                d = {'error_code': 2156, 'description': '服务繁忙'}
            else:
                d = {'error_code': 0, 'status': 'confirmed',
                     'redirect_url': 'https://www.doubao.com/passport/web/web_login_success?x=1'}
            return Resp(200, payload={'data': d, 'message': 'success'})
        if 'web_login_success' in url:
            self.cookies['sessionid'] = 'secret-session-value'
            return Resp(200, text='')
        if 'account/info/v2' in url:
            return Resp(200, payload={'data': {'name': '测试用户', 'mobile': 'fake-mobile-value', 'email': 'fake-email-value'}})
        if url.endswith('/chat/'):
            return Resp(200, text='')
        raise AssertionError('unexpected GET %s' % url)

    def post(self, url, json=None, timeout=None):
        raise AssertionError('login helper should not POST %s' % url)


class FakeAPI:
    conversations = []
    metadata_map = {}
    messages_map = {}
    api_calls = {'ids': 0, 'meta': 0, 'msg': 0}

    def __init__(self, cookies):
        self.cookies = dict(cookies)

    def conversation_ids(self):
        FakeAPI.api_calls['ids'] += 1
        return list(self.conversations)

    def metadata(self, ids):
        FakeAPI.api_calls['meta'] += 1
        return {cid: FakeAPI.metadata_map[cid] for cid in ids if cid in FakeAPI.metadata_map}

    def messages_page(self, cid, anchor, limit=800):
        FakeAPI.api_calls['msg'] += 1
        arr = FakeAPI.messages_map.get(cid, [])
        eligible = [m for m in arr if int(m['index_in_conv']) <= int(anchor)]
        eligible.sort(key=lambda m: int(m['index_in_conv']))
        page = eligible[-limit:]
        has_more = len(eligible) > len(page)
        nxt = None
        if page:
            nxt = min(int(m['index_in_conv']) for m in page) - 1
        return list(reversed(page)), has_more, nxt


def msg(cid, idx, ts, user_type=1, text=''):
    return {
        'conversation_id': cid, 'message_id': '%s-%s' % (cid, idx), 'index_in_conv': idx,
        'create_time': ts, 'update_time': ts, 'user_type': user_type,
        'content_type': 10000, 'content': json.dumps({'text': text or ('消息 %s' % idx)}, ensure_ascii=False),
        'thinking_content': '', 'content_block': [], 'status': 0,
    }


def meta_of(cid, name, ts, msgs):
    last = msgs[-3:]
    return {'conversation_id': cid, 'name': name, 'create_time': ts,
            'update_time': max(int(m['update_time']) for m in msgs),
            'latest_index': max(int(m['index_in_conv']) for m in msgs),
            'messages': last}


def reset_env(ds, base):
    """把根工程与豆包模块都指到临时目录；返回目录字典。"""
    sources = os.path.join(base, 'sources')
    data = os.path.join(base, 'data')
    convs = os.path.join(base, 'conversations')
    os.makedirs(os.path.join(sources, '对话'), exist_ok=True)
    os.makedirs(data, exist_ok=True)
    os.makedirs(convs, exist_ok=True)
    config.SOURCES_DIR = sources
    config.DATA_DIR = data
    config.CONV_DIR = convs
    ds.DATA_DIR = data
    ds._LOGIN.update({'state': 'idle', 'message': '', 'qr_data_url': '', 'name': '',
                      'started_at': None, 'expires_at': None, 'gen': ''})
    ds._SYNC_RUNNING = False
    ds._PROGRESS = None
    try:
        ds._LOGIN_STOP.set()
    except Exception:
        pass
    ds._LOGIN_STOP = None
    return {'sources': sources, 'data': data, 'convs': convs}


def test_login_and_status(ds, base):
    print('[1] 扫码登录：二维码、轮询、登录态落盘与不泄漏')
    dirs = reset_env(ds, base)
    FakeLoginSession.instances.clear()
    old_interval, old_timeout = ds.POLL_INTERVAL, ds.LOGIN_TIMEOUT
    old_factory = ds._new_http_session
    ds.POLL_INTERVAL = 0.01
    ds.LOGIN_TIMEOUT = 5
    ds._new_http_session = lambda with_api_headers=False: FakeLoginSession()
    try:
        r = ds.start_login()
        check('start_login 返回二维码且状态 waiting_scan',
              r.get('ok') and r.get('state') == 'waiting_scan' and str(r.get('qr_data_url', '')).startswith('data:image/png'),
              str({k: v for k, v in (r or {}).items() if k != 'qr_data_url'}))
        inst = FakeLoginSession.instances[-1]
        qr_req = next(((u, p, h) for u, p, h in inst.requests if 'get_qrcode' in u), None)
        check('取二维码前先访问 /chat/ 落地设备 Cookie',
              bool(inst.calls) and inst.calls[0].endswith('/chat/'), str(inst.calls[:3]))
        check('取二维码参数与豆包网页版一致',
              bool(qr_req) and qr_req[1].get('aid') == '497858'
              and qr_req[1].get('device_platform') == 'web'
              and qr_req[1].get('account_sdk_source') == 'web'
              and qr_req[1].get('multi_login') == '1'
              and qr_req[1].get('ts', '').isdigit()
              and qr_req[2].get('x-tt-passport-csrf-token') == 'csrf-test',
              str(qr_req))
        deadline = time.time() + 3
        while time.time() < deadline and not ds.connected():
            time.sleep(0.02)
        check('轮询拿到 sessionid 后保存登录态', ds.connected(), ds.login_public())
        poll_req = next(((u, p, h) for u, p, h in inst.requests if 'check_qrconnect' in u), None)
        check('轮询带同一套网页参数与 csrf 头',
              bool(poll_req) and poll_req[1].get('aid') == '497858'
              and poll_req[1].get('token') == 'qr-token-test'
              and poll_req[1].get('device_platform') == 'web'
              and poll_req[1].get('ts', '').isdigit()
              and poll_req[2].get('x-tt-passport-csrf-token') == 'csrf-test',
              str(poll_req))
        sf = ds._session_file()
        check('登录态文件 0600', oct(os.stat(sf).st_mode & 0o777) == '0o600', oct(os.stat(sf).st_mode & 0o777))
        sess = json.loads(Path(sf).read_text(encoding='utf-8'))
        check('保存了登录 cookie 和昵称，不保存手机号/邮箱',
              sess.get('cookies', {}).get('sessionid') == 'secret-session-value'
              and sess.get('name') == '测试用户' and 'mobile' not in json.dumps(sess) and 'email' not in json.dumps(sess),
              list(sess.keys()))
        pub = ds.public_status()
        blob = json.dumps(pub, ensure_ascii=False)
        check('状态不泄漏 sessionid 或手机号', 'secret-session-value' not in blob and 'fake-mobile-value' not in blob)
        check('首次登录自动保存默认同步设置（知识中枢对话记录、仅手动）',
              pub.get('configured') and pub.get('dest_mode') == 'kb' and (pub.get('config') or {}).get('schedule') == 'manual',
              str(pub.get('config')))
        lr = ds.start_login()  # 再取一张二维码，取消后不影响已保存登录
        check('重新获取二维码不删除已保存登录', lr.get('ok') and ds.connected())
        ds.cancel_login()
        time.sleep(0.05)
        check('取消登录后原登录态仍在', ds.connected())
    finally:
        ds.POLL_INTERVAL = old_interval
        ds.LOGIN_TIMEOUT = old_timeout
        ds._new_http_session = old_factory
        ds.cancel_login()
    return dirs


def test_cancel_inflight(ds, base):
    print('[1b] 取消登录时，已在飞的扫码请求回来也不能覆盖 idle')
    reset_env(ds, base)
    FakeLoginSession.instances.clear()
    old_interval, old_timeout = ds.POLL_INTERVAL, ds.LOGIN_TIMEOUT
    old_factory = ds._new_http_session
    ds.POLL_INTERVAL = 0.01
    ds.LOGIN_TIMEOUT = 5
    FakeLoginSession.block_after_enter = True
    FakeLoginSession.block_started = threading.Event()
    FakeLoginSession.block_release = threading.Event()
    ds._new_http_session = lambda with_api_headers=False: FakeLoginSession()
    try:
        r = ds.start_login()
        check('启动登录成功', r.get('ok'), str(r))
        check('轮询确实进入了服务器请求', FakeLoginSession.block_started.wait(2))
        ds.cancel_login()
        FakeLoginSession.block_release.set()
        time.sleep(0.15)
        st = ds.login_public()
        check('取消后在飞请求返回也不会把状态改回 waiting_scan', st.get('state') == 'idle', str(st))
        check('取消后仍未登录', ds.connected() is False)
    finally:
        FakeLoginSession.block_after_enter = False
        FakeLoginSession.block_started = None
        FakeLoginSession.block_release = None
        ds.POLL_INTERVAL = old_interval
        ds.LOGIN_TIMEOUT = old_timeout
        ds._new_http_session = old_factory
        ds.cancel_login()


def test_login_busy_and_error(ds, base):
    print('[1c] 手机确认后短暂 2156 服务繁忙要继续等；其它错误要明确显示；过期要及时变 expired')
    reset_env(ds, base)
    FakeLoginSession.instances.clear()
    old_interval, old_timeout = ds.POLL_INTERVAL, ds.LOGIN_TIMEOUT
    old_factory = ds._new_http_session
    ds.POLL_INTERVAL = 0.01
    ds.LOGIN_TIMEOUT = 5
    ds._new_http_session = lambda with_api_headers=False: FakeLoginSession()
    try:
        FakeLoginSession.busy_after_scan = 1
        r = ds.start_login()
        check('忙时启动登录成功', r.get('ok'), str(r))
        deadline = time.time() + 3
        while time.time() < deadline and not ds.connected():
            time.sleep(0.02)
        check('确认后遇到 2156 仍继续轮询并最终登录成功',
              ds.connected() and ds.login_public().get('state') == 'done', str(ds.login_public()))
        FakeLoginSession.busy_after_scan = 0
        reset_env(ds, os.path.join(base, 'error'))
        FakeLoginSession.hard_error = 2035
        r = ds.start_login()
        check('非零错误时启动仍能拿到二维码', r.get('ok'), str(r))
        deadline = time.time() + 2
        st = {}
        while time.time() < deadline:
            st = ds.login_public()
            if st.get('state') == 'error':
                break
            time.sleep(0.02)
        check('2035 非法请求明确显示 error 和原因，不继续假装等待',
              st.get('state') == 'error' and '2035' in str(st.get('message')) and not ds.connected(), str(st))
        FakeLoginSession.hard_error = None
        reset_env(ds, os.path.join(base, 'expired'))
        # 已到期的二维码：后台第一轮就应标 expired（旧实现会走到 confirmed
        # 之前的假成功或一直等到 LOGIN_TIMEOUT）
        FakeLoginSession.qr_ttl = -1
        r = ds.start_login()
        check('过期测试启动成功', r.get('ok'), str(r))
        deadline = time.time() + 2
        while time.time() < deadline:
            st = ds.login_public()
            if st.get('state') == 'expired':
                break
            time.sleep(0.02)
        check('二维码到期立即变 expired，不等到 120 秒总超时',
              st.get('state') == 'expired' and '过期' in str(st.get('message')), str(st))
    finally:
        FakeLoginSession.busy_after_scan = 0
        FakeLoginSession.hard_error = None
        FakeLoginSession.qr_ttl = 120
        ds.POLL_INTERVAL = old_interval
        ds.LOGIN_TIMEOUT = old_timeout
        ds._new_http_session = old_factory
        ds.cancel_login()


def test_login_2046_keeps_waiting(ds, base):
    print('[1d] 2046 账号安全验证不当作失败中断，保留等待直到确认')
    reset_env(ds, base)
    FakeLoginSession.instances.clear()
    old_interval, old_timeout = ds.POLL_INTERVAL, ds.LOGIN_TIMEOUT
    old_factory = ds._new_http_session
    ds.POLL_INTERVAL = 0.01
    ds.LOGIN_TIMEOUT = 5
    ds._new_http_session = lambda with_api_headers=False: FakeLoginSession()
    try:
        FakeLoginSession.verify_2046 = 1
        r = ds.start_login()
        check('2046 场景启动仍能拿到二维码', r.get('ok'), str(r))
        seen, messages = [], []
        deadline = time.time() + 3
        while time.time() < deadline:
            st = ds.login_public()
            seen.append(st.get('state'))
            messages.append(str(st.get('message') or ''))
            if ds.connected() and st.get('state') == 'done':
                break
            time.sleep(0.01)
        st = ds.login_public()
        check('2046 进入 verify_required 而不是 error/expired',
              'verify_required' in seen and 'error' not in seen and 'expired' not in seen,
              '%s %s' % (seen, messages))
        check('提示用户去完成账号安全验证，且不要求重新扫码',
              any('账号安全验证' in m for m in messages), str(messages[-3:]))
        check('用户完成验证后继续用同一个 token 登录成功',
              ds.connected() and st.get('state') == 'done', str(st))
        tokens = {tp[1].get('token') for tp in FakeLoginSession.instances[-1].requests
                  if 'check_qrconnect' in tp[0]}
        check('二维码轮询使用同一个 token', len(tokens) == 1, str(tokens))
    finally:
        FakeLoginSession.verify_2046 = 0
        ds.POLL_INTERVAL = old_interval
        ds.LOGIN_TIMEOUT = old_timeout
        ds._new_http_session = old_factory
        ds.cancel_login()


def test_browser_login_import(ds, base):
    print('[1e] macOS 官方网页登录：只收 doubao.com 登录 Cookie、不泄漏、可恢复')
    reset_env(ds, os.path.join(base, 'browser'))
    old_fetch = ds._fetch_login_name
    ds._fetch_login_name = lambda session, csrf='': '网页用户'
    try:
        r = ds.import_browser_login([
            {'name': 'sessionid', 'value': 'browser-session-value', 'domain': '.doubao.com'},
            {'name': 'sessionid_ss', 'value': 'browser-ss-value', 'domain': 'www.doubao.com'},
            {'name': 'passport_csrf_token', 'value': 'browser-csrf', 'domain': '.doubao.com'},
            {'name': 'evil', 'value': 'other-domain-cookie', 'domain': '.example.com'},
        ])
        sess = json.loads(Path(ds._session_file()).read_text(encoding='utf-8'))
        check('网页登录保存成功并进入 done',
              r.get('ok') and r.get('state') == 'done' and ds.connected(), str(r))
        check('响应只回状态和昵称，不回 Cookie/登录值',
              'browser-session-value' not in json.dumps(r, ensure_ascii=False)
              and 'browser-csrf' not in json.dumps(r, ensure_ascii=False), str(r))
        check('只保存豆包域名 Cookie', sorted(sess.get('cookies', {})) ==
              ['passport_csrf_token', 'sessionid', 'sessionid_ss'], str(sess.keys()))
        check('登录态文件权限为 0600', (os.stat(ds._session_file()).st_mode & 0o777) == 0o600)
        check('登录状态说已连接', ds.public_status().get('connected') is True)
        try:
            ds.import_browser_login([
                {'name': 'evil', 'value': 'other-domain-cookie', 'domain': '.example.com'},
            ])
            bad = False
        except ValueError as exc:
            bad = '没有找到豆包登录会话' in str(exc)
        check('只有其它域 Cookie 时拒绝保存', bad)
        after = json.loads(Path(ds._session_file()).read_text(encoding='utf-8'))
        check('拒绝后原有豆包登录态不被覆盖',
              ds.connected() and after['cookies'].get('sessionid') == 'browser-session-value')
    finally:
        ds._fetch_login_name = old_fetch


def seed_synced_session(ds):
    """同步测试不需要真实扫码：直接写一份测试登录态。"""
    ds._save_session({'sessionid': 'secret-session-value'}, name='测试用户', expires_at=None)


def setup_fake_api():
    FakeAPI.api_calls = {'ids': 0, 'meta': 0, 'msg': 0}
    now = int(time.time())
    cid1, cid2 = '100100000000000001', '100200000000000002'
    m1 = [msg(cid1, 1, now - 7200, 1, '## 我是标题（别切段）'), msg(cid1, 2, now - 7100, 2, '你好，我是豆包')]
    m2 = [msg(cid2, 10, now - 3600, 1, '第二个会话'), msg(cid2, 11, now - 3500, 2, '收到')]
    FakeAPI.conversations = [cid1, cid2]
    FakeAPI.messages_map = {cid1: m1, cid2: m2}
    FakeAPI.metadata_map = {
        cid1: meta_of(cid1, '测试会话甲', now - 7200, m1),
        cid2: meta_of(cid2, '测试会话乙', now - 3600, m2),
    }
    return cid1, cid2, now


def test_sync_kb(ds, base):
    print('[2] 同步到知识中枢「对话记录」：首次同步、增量、幂等')
    dirs = reset_env(ds, base)
    seed_synced_session(ds)
    ok, why, _ = ds.configure({'dest_mode': 'kb', 'schedule': 'manual', 'folder': ''})
    check('保存为知识中枢对话记录', ok, why)
    cid1, cid2, now = setup_fake_api()
    old_api = ds.DoubaoAPI
    ds.DoubaoAPI = FakeAPI
    try:
        r = ds.sync_once('test')
        check('首次同步成功', r.get('ok') is True, str(r))
        target = ds._target_dir()
        files = sorted(f for f in os.listdir(target) if f.endswith('.md'))
        check('两个会话各写一份 Markdown', len(files) == 2, str(files))
        txt = '\n'.join(Path(target, f).read_text(encoding='utf-8') for f in files)
        check('Markdown 含会话 ID 和双方消息', '会话 ID: %s' % cid1 in txt and '## 我（' in txt and '## 豆包（' in txt, txt[:200])
        check('正文里像分段标题的行被降级（原文：## 我是标题（别切段））',
              '#### 我是标题（别切段）' in txt, txt[:400])
        archived = {}
        for f in Path(dirs['convs']).glob('*.json'):
            for m in json.loads(f.read_text(encoding='utf-8')):
                archived[m.get('session')] = archived.get(m.get('session'), 0) + 1
        check('写入知识中枢对话归档：4 条消息',
              archived.get('doubao:%s' % cid1) == 2 and archived.get('doubao:%s' % cid2) == 2, str(archived))
        st = json.loads(Path(ds._state_file()).read_text(encoding='utf-8'))
        check('状态记录首次同步新增 4 条', (st.get('last_run') or {}).get('ok') and (st.get('last_run') or {}).get('new_messages') == 4, str(st.get('last_run')))

        # 3 分钟后加一条新消息
        new_ts = now + 300
        FakeAPI.messages_map[cid1].append(msg(cid1, 3, new_ts, 1, '新消息'))
        FakeAPI.metadata_map[cid1] = meta_of(cid1, '测试会话甲', now - 7200, FakeAPI.messages_map[cid1])
        calls_before = dict(FakeAPI.api_calls)
        r2 = ds.sync_once('test')
        check('增量同步成功且只新增 1 条', r2.get('ok') and (r2.get('last_run') or {}).get('new_messages') == 1, str(r2))
        check('增量时确实重新请求了新消息', FakeAPI.api_calls['msg'] > calls_before['msg'])
        txt2 = '\n'.join(Path(target, f).read_text(encoding='utf-8') for f in os.listdir(target) if f.endswith('.md'))
        check('新消息已写入 Markdown', '新消息' in txt2)
        # 再同步一次，没有新东西：会话不应重复联网抓
        msg_calls = FakeAPI.api_calls['msg']
        r3 = ds.sync_once('test')
        check('无变化再同步成功且新增 0', r3.get('ok') and (r3.get('last_run') or {}).get('new_messages') == 0, str(r3))
        check('无变化时不重复抓消息', FakeAPI.api_calls['msg'] == msg_calls, '%s -> %s' % (msg_calls, FakeAPI.api_calls['msg']))
    finally:
        ds.DoubaoAPI = old_api


def test_sync_folder_and_offline(ds, base):
    print('[3] 同步到本机文件夹；目标消失时不写坏数据')
    dirs = reset_env(ds, base)
    seed_synced_session(ds)
    export = os.path.join(base, '导出文件夹')
    os.makedirs(export)
    ok, why, _ = ds.configure({'dest_mode': 'folder', 'folder': export, 'schedule': 'manual'})
    check('保存为本机文件夹', ok, why)
    setup_fake_api()
    old_api = ds.DoubaoAPI
    ds.DoubaoAPI = FakeAPI
    try:
        r = ds.sync_once('test')
        check('文件夹模式同步成功', r.get('ok'), str(r))
        files = [f for f in os.listdir(export) if f.endswith('.md')]
        check('导出文件写入用户选定的文件夹', len(files) == 2, str(files))
        check('文件夹模式不写入知识中枢对话记录',
              not list(Path(dirs['convs']).glob('*.json')), str(list(Path(dirs['convs']).glob('*'))))
        # 目录还在但在写的过程中消失：模拟拔盘（提前把 config 指向不存在的目录）
        gone = os.path.join(base, '已拔掉的移动盘')
        os.makedirs(gone)
        ok2, why2, _ = ds.configure({'dest_mode': 'folder', 'folder': gone, 'schedule': 'manual'})
        check('能先选中移动盘目录', ok2, why2)
        shutil.rmtree(gone)
        r2 = ds.sync_once('test')
        check('拔盘后返回失败而不是成功', r2.get('ok') is False, str(r2))
        check('拔盘错误提示可读', '同步文件夹不可用' in (r2.get('error') or '') or '移动盘' in (r2.get('error') or ''), str(r2))
        st = json.loads(Path(ds._state_file()).read_text(encoding='utf-8'))
        check('失败状态已记录', (st.get('last_run') or {}).get('ok') is False, str(st.get('last_run')))
        check('已导出的文件没有被清空', len([f for f in os.listdir(export) if f.endswith('.md')]) == 2)
        # 恢复回原文件夹后重试应成功
        ds.configure({'dest_mode': 'folder', 'folder': export, 'schedule': 'manual'})
        r3 = ds.sync_once('test')
        check('接回原目录后重试成功', r3.get('ok'), str(r3))
    finally:
        ds.DoubaoAPI = old_api


def test_chunking(ds):
    print('[4] 大会话分块、标题转义与时间覆盖')
    cid = '100300000000000003'
    now = int(time.time())
    msgs = []
    # 跨两个月：总计 805 条，触发月块；全部在 daily_from 之前
    for i in range(805):
        ts = now - 100 * 86400 + i * 3600
        msgs.append(msg(cid, i + 1, ts, 1 if i % 2 == 0 else 2, '第 %d 条' % i))
    meta = {'conversation_id': cid, 'name': '大会话 / 名称:*?', 'create_time': msgs[0]['create_time'],
            'update_time': now, 'messages': []}
    blocks = ds._plan_blocks(cid, msgs, meta, {'daily_from': now})
    check('大会话按块拆分', len(blocks) >= 2, len(blocks))
    total = sum(len(b['msgs']) for b in blocks)
    check('分块不丢消息', total == 805, total)
    names = [b['name'] for b in blocks]
    check('文件名去掉路径分隔符等非法字符', all('/' not in n and ':' not in n and '*' not in n for n in names), str(names[:2]))
    check('块名带会话短号避免重名', all(n.endswith('.md') and ('[000003]' in n) for n in names), str(names[:2]))
    md = ds._render_md(cid, msgs[:2], meta, '2026-01')
    check('Markdown 标题包含会话标题与周期', md.startswith('# 大会话 _ 名称___ · 2026-01'), md[:80])
    # 缺失时间的消息不能丢
    msgs2 = [msg(cid, i, 0, 1, '无时间') for i in range(805)]
    blocks2 = ds._plan_blocks(cid, msgs2, meta, {'daily_from': now})
    check('缺失时间的消息分块后仍保留', sum(len(b['msgs']) for b in blocks2) == 805)


def test_schedule(ds):
    print('[5] 定时判断：仅手动 / 每 N 分钟 / 每天')
    now = datetime(2026, 12, 26, 23, 30, 0).timestamp()
    check('仅手动永不自动到期', ds._scheduled_due({'schedule': 'manual'}, {}, now)[0] is False)
    check('间隔第一次只设锚点（不自动到点）', ds._scheduled_due({'schedule': 'interval', 'interval_min': 30}, {}, now)[0] is False)
    st = {'last_run': {'at': '2026-12-26 23:00:00'}}
    check('到 30 分钟会到期', ds._scheduled_due({'schedule': 'interval', 'interval_min': 30}, st, now)[0] is True)
    st2 = {'last_run': {'at': '2026-12-26 23:10:00'}}
    check('不到 30 分钟不跑', ds._scheduled_due({'schedule': 'interval', 'interval_min': 30}, st2, now)[0] is False)
    cfg = {'schedule': 'daily', 'daily_at': '23:00'}
    check('每天 23:30 且今天未同步 → 到期', ds._scheduled_due(cfg, {}, now)[0] is True)
    check('每天 23:30 且今天已同步 → 不跑',
          ds._scheduled_due(cfg, {'last_run': {'at': '2026-12-26 23:01:00'}}, now)[0] is False)
    check('每天 22:00 之前不跑', ds._scheduled_due(cfg, {}, datetime(2026, 12, 26, 22, 59).timestamp())[0] is False)
    check('每天已同步昨天 → 今天到期',
          ds._scheduled_due(cfg, {'last_run': {'at': '2026-12-25 23:01:00'}}, now)[0] is True)


def test_routes_and_template(ds, base):
    print('[6] 路由与界面入口')
    dirs = reset_env(ds, base)
    seed_synced_session(ds)
    ds.configure({'dest_mode': 'kb', 'schedule': 'manual', 'folder': ''})
    from flask import Flask
    app = Flask(__name__)
    ds.register(app)
    c = app.test_client()
    r = c.get('/api/conv/sync/doubao/status')
    body = r.get_json() or {}
    check('状态接口 200 且已连接', r.status_code == 200 and body.get('connected') is True, str(body))
    check('状态接口不返回 Cookie', 'secret-session-value' not in json.dumps(body, ensure_ascii=False))
    r = c.post('/api/conv/sync/doubao/config', json={'dest_mode': 'kb', 'schedule': 'bad'})
    check('非法同步时间返回 400 与中文提示', r.status_code == 400 and '同步时间' in (r.get_json() or {}).get('error', ''), str(r.get_json()))
    r = c.post('/api/conv/sync/doubao/config', json={'dest_mode': 'kb', 'schedule': 'interval', 'interval_min': 15})
    check('保存间隔设置 200', r.status_code == 200 and (r.get_json() or {}).get('ok'), str(r.get_json()))
    old_start = ds.start_sync
    ds.start_sync = lambda trigger='manual': {'ok': True, 'started': True, 'msg': 'fake started'}
    try:
        r = c.post('/api/conv/sync/doubao/now', json={})
        check('立即同步接口 200', r.status_code == 200 and (r.get_json() or {}).get('started'), str(r.get_json()))
    finally:
        ds.start_sync = old_start
    tmpl = (ROOT / 'templates' / 'main.html').read_text(encoding='utf-8')
    for must in ('id="csDoubaoSlot"', 'function csDoubaoLogin()', 'function csDoubaoConfig()',
                 'function csDoubaoNow()', 'function csDbBrowse(', '同步到哪儿', '登录豆包',
                 '仅手动', '每隔一段时间', '每天固定时间', 'csDbInterval', 'csDbDaily'):
        check('界面包含 %s' % must, must in tmpl)
    for gone in ('选择豆包导出的文件…', '在豆包 App 里导出聊天记录（Markdown）'):
        check('旧「选导出文件」主入口已移除：%s' % gone, gone not in tmpl)
    check('登录窗口提供官方网页登录入口',
          '用豆包官方网页登录（可完成安全验证）' in tmpl and '/doubao-web-login' in tmpl)
    check('登录窗口说明 2046 不是失败中断',
          "l.state==='verify_required'" in tmpl and '2046' in tmpl
          and '扫码窗口会继续等待' in tmpl)
    r = c.get('/doubao-web-login')
    check('官方网页登录说明页可访问',
          r.status_code == 200 and 'macOS 版知识中枢' in r.get_data(as_text=True))
    r = c.post('/api/conv/sync/doubao/login/import-browser', json={'cookies': []})
    check('空 Cookie 导入明确返回 400',
          r.status_code == 400 and '没有找到豆包登录会话' in (r.get_json() or {}).get('error', ''),
          str(r.get_json()))


def main():
    tmp = tempfile.mkdtemp(prefix='kb-doubao-sync-', dir='/tmp')
    old_cfg = (config.SOURCES_DIR, config.DATA_DIR, config.CONV_DIR,
               getattr(config, 'APPS_ROOT', None))
    # 关键：必须在 import conv_sync / doubao_sync 之前先把根目录指向临时目录
    config.SOURCES_DIR = os.path.join(tmp, 'sources')
    config.DATA_DIR = os.path.join(tmp, 'data')
    config.CONV_DIR = os.path.join(tmp, 'conversations')
    os.makedirs(os.path.join(config.SOURCES_DIR, '对话'), exist_ok=True)
    os.makedirs(config.DATA_DIR, exist_ok=True)
    os.makedirs(config.CONV_DIR, exist_ok=True)
    try:
        import doubao_sync as ds
        dirs = test_login_and_status(ds, os.path.join(tmp, 'case_login'))
        test_cancel_inflight(ds, os.path.join(tmp, 'case_cancel'))
        test_login_busy_and_error(ds, os.path.join(tmp, 'case_busy_error'))
        test_login_2046_keeps_waiting(ds, os.path.join(tmp, 'case_2046'))
        test_browser_login_import(ds, os.path.join(tmp, 'case_browser'))
        test_sync_kb(ds, os.path.join(tmp, 'case_kb'))
        test_sync_folder_and_offline(ds, os.path.join(tmp, 'case_folder'))
        test_chunking(ds)
        test_schedule(ds)
        test_routes_and_template(ds, os.path.join(tmp, 'case_routes'))
    finally:
        config.SOURCES_DIR, config.DATA_DIR, config.CONV_DIR = old_cfg[:3]
        shutil.rmtree(tmp, ignore_errors=True)
    print('\n== 通过 %d 项 / 失败 %d 项 ==' % (PASS, FAIL))
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
