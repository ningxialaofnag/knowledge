#!/usr/bin/env python3
"""tests/test_mobile_pair.py — 设置页「移动端配置」的回归测试（S-79）。

为什么补这一组：
  手机配对 / 微信通道是用户每天真正在用的一环（微信里 /new 建会话、手机上打开知识中枢），
  但 `mobile_pair.py` 此前**一个测试都没有** —— 改坏了没人拦住。

钉住四件事：
  1. 登录令牌文件是 0600（里面有微信 bot_token，不能给同机其他账号读）
  2. 微信状态机的六种状态各自成立（已连 / 出错 / 启动中 / 等扫 / 已扫 / 过期 / 未配对）
  3. 「手机访问地址」探测不到局域网 IP 时**不许装作正常**：
     过去会显示 http://127.0.0.1:8765 和一个能扫但打不开的二维码
  4. 六条路由都还在（改名会让设置页整块失效，而页面只在点进去时才报错）

跑法：./venv/bin/python tests/test_mobile_pair.py
"""
import os
import re
import stat
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import mobile_pair as mp  # noqa: E402

PASS = FAIL = 0
FAILED = []


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ✓ %s' % name)
    else:
        FAIL += 1
        FAILED.append(name)
        print('  ✗ %s  %s' % (name, detail))


class FakePair:
    """把模块里那几个「读外部世界」的函数换掉，状态机就能单独验。"""

    def __init__(self, health=None, running=False, token=None, url='', qr_age=0.0):
        self.health = health or {}
        self.running = running
        self.token = token
        self.url = url
        self.qr_age = qr_age
        self.saved = {}

    def __enter__(self):
        import time
        self.saved = {k: getattr(mp, k) for k in
                      ('_health', '_channel_running', '_wechat_token', '_qr_url', '_log_scanned_since')}
        mp._health = lambda timeout=2.5: self.health
        mp._channel_running = lambda: self.running
        mp._wechat_token = lambda: self.token
        at = time.time() - self.qr_age
        mp._qr_url = lambda: (self.url, at if self.url else 0.0)
        mp._log_scanned_since = lambda ts: False
        return self

    def __exit__(self, *a):
        for k, v in self.saved.items():
            setattr(mp, k, v)
        return False


def main():
    tmp = tempfile.mkdtemp(prefix='mpair-')

    # ---- 1. 令牌文件权限 ----
    p = os.path.join(tmp, 'auth', 'token.json')
    mp._write_json_600(p, {'token': 'secret-bot-token', 'accountId': 'wxid_abc'})
    mode = stat.S_IMODE(os.stat(p).st_mode)
    check('[1] 令牌文件 0600', mode == 0o600, oct(mode))
    check('[1b] 原子写：临时文件不残留', not os.path.exists(p + '.tmp'))
    check('[1c] 内容可回读', (mp._read_json(p) or {}).get('token') == 'secret-bot-token')

    # ---- 2. 状态机 ----
    with FakePair(health={'adapterDetail': {'loggedIn': True, 'accountId': 'wxid_abc'}},
                  running=True):
        s = mp._wechat_state()
    check('[2] 已登录 → connected', s['state'] == 'connected', s)
    check('[2b] 带账号名', s['account'] == 'wxid_abc', s.get('account'))

    # 只有令牌文件、健康口没开：也算已连（通道刚起时健康口可能还没好）
    with FakePair(health={}, running=True, token={'token': 't', 'accountId': 'wxid_tok'}):
        s = mp._wechat_state()
    check('[2c] 只有令牌也算已连', s['state'] == 'connected' and s['account'] == 'wxid_tok', s)

    # 会话失效要如实说，不能算正常在线
    with FakePair(health={'adapterDetail': {'loggedIn': True, 'accountId': 'x',
                                            'sessionOk': False}}, token={'token': 't'}):
        s = mp._wechat_state()
    check('[2d] 会话失效如实标 session_ok=False', s.get('session_ok') is False, s)

    with FakePair(health={}):
        mp._PAIR.update(phase='error', error='拉起通道失败')
        s = mp._wechat_state()
    check('[2e] 出错 → error，并带原因', s['state'] == 'error' and '失败' in s['detail'], s)

    with FakePair(health={}):
        mp._PAIR.update(phase='starting', error='')
        s = mp._wechat_state()
    check('[2f] 正在拉起 → starting', s['state'] == 'starting', s)

    with FakePair(health={}, url='https://liteapp.weixin.qq.com/q/abc', qr_age=5):
        mp._PAIR.update(phase='waiting', error='')
        s = mp._wechat_state()
    check('[2g] 有新鲜二维码 → waiting', s['state'] == 'waiting', s)
    check('[2h] 有剩余秒数', 0 < int(s.get('expires_in') or 0) <= int(mp.QR_TTL), s.get('expires_in'))

    # S-85：通道自己报的 loginPhase 要能压过「猜日志」。
    # 2026-12-12 的坑：手机上已经「登录成功」，页面还写「待扫码」，两边对不上。
    with FakePair(health={'adapterDetail': {'loggedIn': False, 'loginPhase': 'scaned'}},
                  url='https://liteapp.weixin.qq.com/q/abc', qr_age=5):
        mp._PAIR.update(phase='waiting', error='')
        s = mp._wechat_state()
    check('[2g2] 通道报 scaned → 页面显示已扫码待确认', s['state'] == 'scanned', s)

    with FakePair(health={'adapterDetail': {'loggedIn': False, 'loginPhase': 'error'}},
                  url='https://liteapp.weixin.qq.com/q/abc', qr_age=5):
        mp._PAIR.update(phase='waiting', error='')
        s = mp._wechat_state()
    check('[2g3] 通道报 error → 说「自动重新出码」，不吓人也不装作正常',
          s['state'] == 'starting' and '重新出码' in s['detail'], s)

    with FakePair(health={}, url='https://liteapp.weixin.qq.com/q/abc', qr_age=mp.QR_TTL + 30):
        mp._PAIR.update(phase='waiting', error='')
        s = mp._wechat_state()
    check('[2i] 码过期 → expired（不再显示等待扫码）', s['state'] == 'expired', s)

    with FakePair(health={}):
        mp._PAIR.update(phase='idle', error='')
        s = mp._wechat_state()
    check('[2j] 什么都没做 → idle', s['state'] == 'idle', s)
    check('[2k] 每个状态都带 qr_lib（前端据此决定按钮）', 'qr_lib' in s, list(s))

    # ---- 3. 手机访问地址：探测不到局域网 IP 时不许装作正常 ----
    from flask import Flask
    app = Flask(__name__)
    mp.register(app)
    real_ip = mp._lan_ip
    try:
        mp._lan_ip = lambda: '127.0.0.1'
        with app.test_client() as c:
            d = c.get('/api/mobile/channels').get_json()
            lan = d.get('lan') or {}
            check('[3] 探测不到内网地址 → lan.ok=False', lan.get('ok') is False, lan)
            check('[3b] 并给出人话原因', '局域网' in (lan.get('hint') or ''), lan.get('hint'))
            r = c.get('/api/mobile/qr?channel=lan')
            check('[3c] 这种时候不出二维码（503，不是一张打不开的码）',
                  r.status_code == 503, r.status_code)

        # fake：只为验证 URL 拼串，不是任何真机地址
        FAKE_LAN_IP = '192.0.2.10'  # TEST-NET-1，不能用真内网地址
        mp._lan_ip = lambda: FAKE_LAN_IP
        with app.test_client() as c:
            d = c.get('/api/mobile/channels').get_json()
            lan = d.get('lan') or {}
            check('[3d] 有内网地址 → lan.ok=True 且地址正确',
                  lan.get('ok') is True and lan.get('url') == 'http://%s:%d' % (FAKE_LAN_IP, mp.config.PORT),
                  lan)
            check('[3e] 四家渠道都在', len(d.get('channels') or []) == 4,
                  [x.get('key') for x in d.get('channels') or []])
            r = c.get('/api/mobile/qr?channel=lan')
            check('[3f] 有地址时出二维码 PNG',
                  r.status_code == 200 and r.mimetype == 'image/png', r.status_code)
            r = c.get('/api/mobile/qr?channel=bogus')
            check('[3g] 未知渠道 400', r.status_code == 400, r.status_code)
    finally:
        mp._lan_ip = real_ip

    # ---- 4. 路由都在（改名 = 设置页整块失效）----
    rules = {r.rule for r in app.url_map.iter_rules()}
    need = ['/api/mobile/channels', '/api/mobile/wechat/pair', '/api/mobile/wechat/status',
            '/api/mobile/wechat/logout', '/api/mobile/qr', '/api/mobile/channel/switch',
            '/api/mobile/config']
    missing = [x for x in need if x not in rules]
    check('[4] 七条移动端路由都在', not missing, missing)

    # ---- 5. _lan_ip 本身返回合法 IPv4（真探测，不改环境）----
    ip = mp._lan_ip()
    check('[5] _lan_ip 返回合法 IPv4', bool(re.match(r'^\d{1,3}(\.\d{1,3}){3}$', ip)), ip)
    check('[5b] 本机能探到内网地址（探不到则手机配对不可用，需人工介入）',
          ip not in ('127.0.0.1', '0.0.0.0'), ip)

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print('\n%d passed, %d failed' % (PASS, FAIL))
    if FAILED:
        print('失败: ' + ', '.join(FAILED))
        return 1
    print('ALL PASS')
    return 0


sys.exit(main())
