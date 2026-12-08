#!/usr/bin/env python3
"""tests/test_selfcheck.py — 通道联调自检（channels/selfcheck.py）的验收。

为什么值得单独测：这个脚本是「用户拿到凭据后第一个跑的东西」。
它一旦误报（把好凭据说成坏的）或者漏报（把缺项说成全通），
用户就会在真机联调上白耗一晚上。所以每一项都造两种态：该过的过、该拦的拦。

造什么：
  * 一个假飞书开放平台（租户令牌接口）
  * 一个假企业微信网关（gettoken 接口）
  * 一个真监听的本地端口（验「回调端口在监听」那项）

跑法：
    ./venv/bin/python tests/test_selfcheck.py
"""
from __future__ import annotations

import http.server
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'channels'))
os.chdir(ROOT)

import selfcheck                                    # noqa: E402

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


class FakePlatform:
    """一个够用的假平台：飞书租户令牌 + 企微 gettoken。"""

    def __init__(self):
        self.feishu_code = 0
        self.feishu_msg = 'ok'
        self.wecom_errcode = 0
        self.wecom_errmsg = 'ok'
        self.calls = []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, obj, code=200):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                n = int(self.headers.get('Content-Length') or 0)
                raw = self.rfile.read(n) if n else b''
                outer.calls.append(('POST', self.path, raw[:120]))
                if self.path.startswith('/open-apis/auth/v3/tenant_access_token/internal'):
                    if outer.feishu_code:
                        return self._json({'code': outer.feishu_code, 'msg': outer.feishu_msg}, 400)
                    return self._json({'code': 0, 'msg': 'ok',
                                       'tenant_access_token': 't-selftest', 'expire': 7200})
                return self._json({'code': 404, 'msg': 'not found'}, 404)

            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                outer.calls.append(('GET', u.path, dict(urllib.parse.parse_qsl(u.query))))
                if u.path == '/cgi-bin/gettoken':
                    if outer.wecom_errcode:
                        return self._json({'errcode': outer.wecom_errcode,
                                           'errmsg': outer.wecom_errmsg})
                    return self._json({'errcode': 0, 'errmsg': 'ok',
                                       'access_token': 'wc-selftest', 'expires_in': 7200})
                return self._json({'errcode': 404, 'errmsg': 'not found'})

        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.port = self.httpd.server_address[1]
        self.base = f'http://127.0.0.1:{self.port}'
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def listening_port():
    """真的占住一个端口，用来验「回调端口在监听」。"""
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    s.listen(1)
    return s, s.getsockname()[1]


def write_conf(home, name, obj, mode=0o600):
    os.makedirs(home, exist_ok=True)
    p = os.path.join(home, name)
    with open(p, 'w') as f:
        json.dump(obj, f, ensure_ascii=False)
    os.chmod(p, mode)
    return p


def main() -> int:
    tmp = tempfile.mkdtemp(prefix='selfcheck-')
    old_home, old_health, old_pid = selfcheck.HOME, selfcheck.HEALTH, selfcheck.PIDFILE
    selfcheck.HOME = tmp
    # 健康口指向一个一定不通的端口：模拟「通道服务没起来」，不影响查凭据
    selfcheck.HEALTH = f'http://127.0.0.1:{free_port()}/health'
    selfcheck.PIDFILE = os.path.join(tmp, 'channel.pid')
    fake = FakePlatform()
    sock = None
    try:
        print('[1] 什么都没配：必须逐条说清缺什么')
        md = ''
        rep = selfcheck.Report('企微')
        selfcheck.check_wecom(rep)          # 用 HOME（tmp）里的配置
        check('没配置文件算阻塞', len(rep.blockers) >= 1, str(rep.rows))
        check('提示了配置命令', 'wecom-config' in rep.render(), rep.render())
        rep2 = selfcheck.Report('飞书')
        selfcheck.check_feishu(rep2)
        check('飞书没配置文件也算阻塞', len(rep2.blockers) >= 1)
        check('飞书给了配置命令', 'feishu-config' in rep2.render())

        print('[2] 企微缺项要逐项点名')
        write_conf(tmp, 'wecom.json', {
            'corp_id': 'ww_selftest', 'corp_secret': 'secret',
            'agent_id': '1000002', 'token': 'tk',
        })
        rep = selfcheck.Report('企微')
        selfcheck.check_wecom(rep)
        txt = rep.render()
        check('缺 encoding_aes_key 被点名', 'encoding_aes_key' in txt, txt)
        check('阻塞项计数正确', len(rep.blockers) == 1, str(len(rep.blockers)))

        print('[3] 五项齐全 + 能拿到令牌 → 不再报阻塞')
        write_conf(tmp, 'wecom.json', {
            'corp_id': 'ww_selftest', 'corp_secret': 'secret',
            'agent_id': '1000002', 'token': 'tk',
            'encoding_aes_key': 'jWmYm7qr5nMoAUwZRjGtBxmz3KA1tkAj3ykkR6q2B2C',
            'base_url': fake.base,
            'webhook_port': free_port(),
        })
        rep = selfcheck.Report('企微')
        selfcheck.check_wecom(rep)
        txt = rep.render()
        check('不再有阻塞', not rep.blockers, str(rep.blockers))
        check('令牌那一项是 ok', any('access_token' in r['name'] and r['status'] == 'ok'
                                   for r in rep.rows), str(rep.rows))
        check('真的调了 gettoken', any(c[0] == 'GET' and c[1] == '/cgi-bin/gettoken'
                                       for c in fake.calls), str(fake.calls))
        check('令牌值没打到屏幕上', 'wc-selftest' not in txt)
        check('secret 没打到屏幕上', 'secret' not in txt)

        print('[4] 令牌拿不到 → 阻塞 + 给出该查什么')
        fake.wecom_errcode = 40001
        fake.wecom_errmsg = 'invalid credential'
        rep = selfcheck.Report('企微')
        selfcheck.check_wecom(rep)
        txt = rep.render()
        check('令牌失败算阻塞', len(rep.blockers) >= 1, txt)
        check('指出 corp_secret 抄错', 'corp_secret 抄错' in txt, txt)
        fake.wecom_errcode = 0

        print('[5] EncodingAESKey 长度不对要拦下来')
        write_conf(tmp, 'wecom.json', {
            'corp_id': 'ww', 'corp_secret': 's', 'agent_id': '1', 'token': 't',
            'encoding_aes_key': 'short', 'base_url': fake.base,
        })
        rep = selfcheck.Report('企微')
        selfcheck.check_wecom(rep)
        check('长度错算阻塞', any('43' in r['detail'] for r in rep.blockers), str(rep.rows))

        print('[6] 回调端口：真监听才算过')
        sock, port = listening_port()
        write_conf(tmp, 'wecom.json', {
            'corp_id': 'ww_selftest', 'corp_secret': 'secret', 'agent_id': '1000002',
            'token': 'tk', 'encoding_aes_key': 'jWmYm7qr5nMoAUwZRjGtBxmz3KA1tkAj3ykkR6q2B2C',
            'base_url': fake.base, 'webhook_port': port,
        })
        rep = selfcheck.Report('企微')
        selfcheck.check_wecom(rep)
        check('监听中的端口判为 ok', any(r['name'] == '回调端口' and r['status'] == 'ok'
                                       for r in rep.rows), str(rep.rows))
        sock.close()
        rep = selfcheck.Report('企微')
        selfcheck.check_wecom(rep)
        check('关掉后变成提醒', any(r['name'] == '回调端口' and r['status'] == 'warn'
                                  for r in rep.rows), str(rep.rows))

        print('[7] 域名归属验证文件')
        os.makedirs(os.path.join(tmp, 'wecom'), exist_ok=True)
        with open(os.path.join(tmp, 'wecom', 'WW_verify_abc123.txt'), 'w') as f:
            f.write('abc123')
        rep = selfcheck.Report('企微')
        selfcheck.check_wecom(rep)
        check('找到验证文件判 ok', any(r['name'] == '域名归属验证文件' and r['status'] == 'ok'
                                     for r in rep.rows), str(rep.rows))

        print('[8] 飞书：好凭据过、坏凭据拦')
        write_conf(tmp, 'feishu.json', {
            'app_id': 'cli_selftest', 'app_secret': 'shh-secret',
            'encrypt_key': 'ek', 'verification_token': 'vt',
            'base_url': fake.base, 'webhook_port': free_port(),
        })
        rep = selfcheck.Report('飞书')
        selfcheck.check_feishu(rep)
        txt = rep.render()
        check('飞书好凭据无阻塞', not rep.blockers, str(rep.blockers))
        check('飞书令牌项 ok', any('tenant_access_token' in r['name'] and r['status'] == 'ok'
                                  for r in rep.rows), str(rep.rows))
        check('飞书 secret 没打出来', 'shh-secret' not in txt)

        fake.feishu_code = 10014
        fake.feishu_msg = 'app secret invalid'
        rep = selfcheck.Report('飞书')
        selfcheck.check_feishu(rep)
        check('飞书坏凭据算阻塞', len(rep.blockers) >= 1)
        check('提到检查 app_id/app_secret',
              any('app_id' in (r.get('hint') or '') for r in rep.blockers), str(rep.blockers))
        fake.feishu_code = 0

        print('[9] 微信：没扫码要拦、扫码记录在就过')
        rep = selfcheck.Report('微信')
        selfcheck.check_wechat(rep)
        check('没登录态算阻塞', len(rep.blockers) == 1, str(rep.rows))
        os.makedirs(os.path.join(tmp, 'wechat', 'auth'), exist_ok=True)
        write_conf(os.path.join(tmp, 'wechat', 'auth'), 'token.json',
                   {'token': 'wx-token', 'accountId': 'bot@im.bot'})
        rep = selfcheck.Report('微信')
        selfcheck.check_wechat(rep, {'loggedIn': True, 'sessionOk': True})
        check('有登录态无阻塞', not rep.blockers, str(rep.rows))
        check('登录态打码（不吐 token）', 'wx-token' not in rep.render())

        print('[10] 退出码与参数')
        check('未知渠道返回 2', selfcheck.main(['qq']) == 2)
        check('--all 至少能跑', selfcheck.main(['--all']) in (0, 1))

        print('[11] 全通时退出码 0')
        # 把三个渠道都配成「能过」的态，再跑一遍 main
        write_conf(tmp, 'feishu.json', {
            'app_id': 'cli_selftest', 'app_secret': 's', 'encrypt_key': 'ek',
            'verification_token': 'vt', 'base_url': fake.base, 'webhook_port': free_port(),
        })
        write_conf(tmp, 'wecom.json', {
            'corp_id': 'ww_selftest', 'corp_secret': 's', 'agent_id': '1', 'token': 't',
            'encoding_aes_key': 'jWmYm7qr5nMoAUwZRjGtBxmz3KA1tkAj3ykkR6q2B2C',
            'base_url': fake.base, 'webhook_port': free_port(),
        })
        code = selfcheck.main(['--all'])
        check('三个渠道都能过时退出码 0', code == 0, 'exit=%s' % code)

    finally:
        try:
            sock and sock.close()
        except OSError:
            pass
        fake.close()
        selfcheck.HOME, selfcheck.HEALTH, selfcheck.PIDFILE = old_home, old_health, old_pid
        shutil.rmtree(tmp, ignore_errors=True)

    print(f'\n{OK} 通过 / {FAIL} 失败')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
