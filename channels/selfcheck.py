#!/usr/bin/env python3
"""channels/selfcheck.py — 通道联调自检（飞书 / 企业微信 / 微信）。

它只回答一个问题：**现在离「在手机上收到回复」还差什么？**

每一项都给三样东西：状态、看到的事实、下一步该做什么。凭据类只看「有没有、格式对不对」，
不会把 secret 打到屏幕上；能自动验的（拿令牌、探端口、看进程）就真去验一次。

用法：
    ./venv/bin/python channels/selfcheck.py             # 按当前启用的适配器自检
    ./venv/bin/python channels/selfcheck.py wecom
    ./venv/bin/python channels/selfcheck.py feishu wechat
    ./venv/bin/python channels/selfcheck.py --all       # 四个渠道都看一遍

退出码：0 全通 / 1 有阻塞项 / 2 参数错误

设计取舍：
  * 不依赖 Node 侧代码——凭据和平台 API 都是纯 HTTP，Python 直接验，
    这样「通道服务没起来」也能先把凭据问题查出来；
  * 需要外网的检查（拿令牌）在没凭据时直接跳过，不制造假报错；
  * 公网可达性没法从本机验证，给出「拿手机流量访问这条 URL」的手工步骤。
"""
from __future__ import annotations

import glob
import json
import os
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

HOME = os.path.join(ROOT, 'data/agent/channel')
HEALTH = 'http://127.0.0.1:8767/health'
PIDFILE = os.path.join(ROOT, 'logs/channel.pid')
ADAPTERFILE = os.path.join(HOME, 'adapter')

OK, BAD, WARN, SKIP = 'ok', 'bad', 'warn', 'skip'
MARK = {OK: '✓', BAD: '✗', WARN: '!', SKIP: '-'}


class Report:
    def __init__(self, title):
        self.title = title
        self.rows = []

    def add(self, status, name, detail='', hint=''):
        self.rows.append({'status': status, 'name': name, 'detail': detail, 'hint': hint})

    def ok(self, name, detail=''):
        self.add(OK, name, detail)

    def bad(self, name, detail='', hint=''):
        self.add(BAD, name, detail, hint)

    def warn(self, name, detail='', hint=''):
        self.add(WARN, name, detail, hint)

    def skip(self, name, detail=''):
        self.add(SKIP, name, detail)

    @property
    def blockers(self):
        return [r for r in self.rows if r['status'] == BAD]

    @property
    def warns(self):
        return [r for r in self.rows if r['status'] == WARN]

    def render(self):
        lines = [f'== {self.title} ==']
        width = max((len(r['name']) for r in self.rows), default=10)
        for r in self.rows:
            lines.append(f"  {MARK[r['status']]} {r['name'].ljust(width)}  {r['detail']}")
            if r['hint']:
                lines.append(f"    → {r['hint']}")
        if self.blockers:
            lines.append(f"  结论：还差 {len(self.blockers)} 项（见 ✗）")
        elif self.warns:
            lines.append(f"  结论：能跑，但有 {len(self.warns)} 个提醒（见 !）")
        else:
            lines.append('  结论：这一渠道的自检项全过')
        return '\n'.join(lines)


# ── 小工具 ───────────────────────────────────────────────────
def _load_json(path):
    try:
        with open(path) as f:
            return json.load(f) or {}
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        return {'__error__': str(e)}


def http_json(url, method='GET', body=None, timeout=8, headers=None):
    h = {'Accept': 'application/json'}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h['Content-Type'] = 'application/json; charset=utf-8'
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            try:
                return r.status, json.loads(raw or b'{}')
            except ValueError:
                return r.status, {'__raw__': raw[:200].decode('utf-8', 'replace')}
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw or b'{}')
        except ValueError:
            return e.code, {'__raw__': raw[:200].decode('utf-8', 'replace')}
    except Exception as e:                      # noqa: BLE001 - 网络问题一律当「连不上」
        return 0, {'__error__': str(e)}


def port_listening(host, port):
    try:
        with socket.create_connection((host if host not in ('', '0.0.0.0') else '127.0.0.1', int(port)), timeout=3):
            return True
    except OSError:
        return False


def pid_alive(pid):
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError):
        return False


def mask(v, keep=4):
    s = str(v or '')
    if not s:
        return ''
    if len(s) <= keep * 2:
        return s[:2] + '***'
    return s[:keep] + '***' + s[-2:]


def current_adapter():
    try:
        with open(ADAPTERFILE) as f:
            return (f.read().strip() or 'console')
    except OSError:
        return ''


def channel_health():
    code, body = http_json(HEALTH, timeout=4)
    if code == 200:
        return body
    return None


# ── 通用项：通道进程 / 健康口 ────────────────────────────────
def check_channel_process(rep, expect_adapter):
    pid = ''
    try:
        with open(PIDFILE) as f:
            pid = f.read().strip()
    except OSError:
        pass
    if pid and pid_alive(pid):
        rep.ok('通道进程', f'pid={pid} 在跑')
    else:
        rep.warn('通道进程', '没在跑（或 pid 文件过期）',
                 '配好凭据后：./channels/channel.sh restart ' + (expect_adapter or 'wechat'))

    h = channel_health()
    if not h:
        rep.warn('健康口 :8767', '没响应',
                 '通道服务没起来时这里必然不通；不影响下面查凭据。起来后 ./channels/channel.sh status')
        return None
    rep.ok('健康口 :8767', f"adapter={h.get('adapter')} 队列={h.get('queued', 0)}")
    if expect_adapter and h.get('adapter') and h.get('adapter') != expect_adapter:
        rep.warn('当前启用的适配器', f"实际是 {h.get('adapter')}，不是 {expect_adapter}",
                 f'./channels/channel.sh restart {expect_adapter}')
    detail = h.get('adapterDetail') or {}
    return detail


# ── 飞书 ─────────────────────────────────────────────────────
def check_feishu(rep):
    conf_path = os.path.join(HOME, 'feishu.json')
    conf = _load_json(conf_path)
    if conf is None:
        rep.bad('飞书配置文件', f'{conf_path} 不存在',
                './channels/channel.sh feishu-config <app_id> <app_secret> [encrypt_key] [verification_token]')
        return
    if '__error__' in conf:
        rep.bad('飞书配置文件', f'读不了：{conf["__error__"]}', '检查 JSON 是否合法')
        return
    mode = os.stat(conf_path).st_mode & 0o777
    if mode == 0o600:
        rep.ok('飞书配置文件', f'{conf_path}（权限 0600）')
    else:
        rep.warn('飞书配置文件', f'权限 {oct(mode)[2:]}，建议 0600',
                 f'chmod 600 {conf_path}')

    missing = [k for k in ('app_id', 'app_secret') if not str(conf.get(k) or '').strip()]
    if missing:
        rep.bad('飞书凭据', '缺 ' + ' / '.join(missing),
                './channels/channel.sh feishu-config <app_id> <app_secret>')
        return
    rep.ok('飞书凭据', f"app_id={mask(conf.get('app_id'))}  secret 已填")

    if not str(conf.get('encrypt_key') or '').strip():
        rep.warn('Encrypt Key', '没配（能以明文模式收事件，但回调签名不校验）',
                 '开放平台「事件与回调 → 加密策略」里设一个，更稳')
    if not str(conf.get('verification_token') or '').strip():
        rep.warn('Verification Token', '没配', '开放平台里抄过来，防止伪造回调')

    base = str(conf.get('base_url') or 'https://open.feishu.cn').rstrip('/')
    code, body = http_json(
        base + '/open-apis/auth/v3/tenant_access_token/internal',
        method='POST',
        body={'app_id': str(conf.get('app_id')), 'app_secret': str(conf.get('app_secret'))},
        timeout=10,
    )
    if code == 0:
        rep.warn('拿 tenant_access_token', f'连不上 {base}',
                 '本机外网不通或 base_url 配错；联调时通道服务要能访问飞书')
    elif body.get('code') == 0 and body.get('tenant_access_token'):
        rep.ok('拿 tenant_access_token', f"成功（{body.get('expire', 7200)} 秒有效）")
    else:
        rep.bad('拿 tenant_access_token', f"失败：{body.get('msg') or body.get('__error__')}",
                '通常是 app_id / app_secret 抄错，或应用没发布')

    port = int(conf.get('webhook_port') or 8780)
    path = str(conf.get('webhook_path') or '/feishu/event')
    if port_listening('127.0.0.1', port):
        rep.ok('回调端口', f'127.0.0.1:{port} 在监听')
    else:
        rep.warn('回调端口', f'127.0.0.1:{port} 没监听',
                 './channels/channel.sh restart feishu 之后再看')

    rep.warn('公网可达性', '本机无法自证',
             f'用手机流量打开 https://<你的域名>{path} 应返回 405/404（不是超时）；'
             '再回开放平台保存回调地址，能保存成功就说明通')


# ── 企业微信 ─────────────────────────────────────────────────
def check_wecom(rep):
    conf_path = os.path.join(HOME, 'wecom.json')
    conf = _load_json(conf_path)
    if conf is None:
        rep.bad('企微配置文件', f'{conf_path} 不存在',
                './channels/channel.sh wecom-config <corp_id> <corp_secret> <agent_id> <token> <encoding_aes_key>')
        return
    if '__error__' in conf:
        rep.bad('企微配置文件', f'读不了：{conf["__error__"]}', '检查 JSON 是否合法')
        return
    mode = os.stat(conf_path).st_mode & 0o777
    if mode == 0o600:
        rep.ok('企微配置文件', f'{conf_path}（权限 0600）')
    else:
        rep.warn('企微配置文件', f'权限 {oct(mode)[2:]}，建议 0600', f'chmod 600 {conf_path}')

    need = [
        ('corp_id', '我的企业 → 企业ID'),
        ('corp_secret', '应用 → Secret'),
        ('agent_id', '应用 → AgentId'),
        ('token', '接收消息 → Token'),
        ('encoding_aes_key', '接收消息 → EncodingAESKey'),
    ]
    missing = [(k, where) for k, where in need if not str(conf.get(k) or '').strip()]
    if missing:
        detail = '；'.join(f'{k}（{where}）' for k, where in missing)
        rep.bad('企微凭据', '缺 ' + detail,
                './channels/channel.sh wecom-config <corp_id> <corp_secret> <agent_id> <token> <encoding_aes_key>')
        return

    aes = str(conf.get('encoding_aes_key') or '').strip()
    if len(aes) == 43:
        rep.ok('企微凭据', f"corp_id={mask(conf.get('corp_id'))} agent_id={conf.get('agent_id')} 五项齐全")
    else:
        rep.bad('EncodingAESKey', f'长度 {len(aes)}，应该是 43 个字符',
                '从「接收消息」页面重新复制，注意别多带空格')

    verify_files = glob.glob(os.path.join(HOME, 'wecom', 'WW_verify_*.txt'))
    if verify_files:
        rep.ok('域名归属验证文件', os.path.basename(verify_files[0]))
    else:
        rep.warn('域名归属验证文件', '没找到 WW_verify_*.txt',
                 f'企业微信「设置 API 接收」会给一个下载链接；把文件放进 {HOME}/wecom/'
                 '（有 nginx 就放站点根目录）')

    base = str(conf.get('base_url') or 'https://qyapi.weixin.qq.com').rstrip('/')
    code, body = http_json(
        base + f"/cgi-bin/gettoken?corpid={urllib.parse.quote(str(conf.get('corp_id')))}"
               f"&corpsecret={urllib.parse.quote(str(conf.get('corp_secret')))}",
        timeout=10,
    )
    if code == 0:
        rep.warn('拿 access_token', f'连不上 {base}',
                 '本机外网不通或 base_url 配错；联调时通道服务要能访问 qyapi')
    elif body.get('errcode') == 0 and body.get('access_token'):
        rep.ok('拿 access_token', f"成功（{body.get('expires_in', 7200)} 秒有效）")
    else:
        err = body.get('errmsg') or body.get('__error__')
        hint = {
            40001: 'corp_secret 抄错了',
            40013: 'corp_id 抄错了',
            41004: 'corp_secret 没填或填成了别的应用的',
            60020: '服务器出口 IP 不在「企业可信IP」里',
        }.get(int(body.get('errcode') or 0), '对照文档排障表逐条查')
        rep.bad('拿 access_token', f'失败：{err}（errcode={body.get("errcode")}）', hint)

    port = int(conf.get('webhook_port') or 8781)
    path = str(conf.get('webhook_path') or '/wecom/callback')
    if port_listening('127.0.0.1', port):
        rep.ok('回调端口', f'127.0.0.1:{port} 在监听')
    else:
        rep.warn('回调端口', f'127.0.0.1:{port} 没监听',
                 './channels/channel.sh restart wecom 之后再看')

    rep.warn('公网可达性', '本机无法自证',
             f'企业微信要求域名 + 80/443，不能用内网 IP；'
             f'用手机流量打开 https://<你的域名>{path} 应返回 404/405；'
             '保存回调地址能过，就说明通')


# ── 微信 ─────────────────────────────────────────────────────
def check_wechat(rep, detail=None):
    token_file = os.path.join(HOME, 'wechat', 'auth', 'token.json')
    tok = _load_json(token_file)
    if tok is None:
        rep.bad('微信登录态', '没有 token.json（还没扫过码）',
                './channels/channel.sh start wechat，然后在日志里找二维码，5 分钟内扫')
    elif '__error__' in tok:
        rep.bad('微信登录态', f'读不了：{tok["__error__"]}', '删掉 token.json 重新扫码')
    else:
        rep.ok('微信登录态', f"机器人 {tok.get('accountId') or '未知'} 已保存")

    if detail is not None:
        if detail.get('loggedIn') is False:
            rep.bad('微信通道登录状态', '不在线', './channels/channel.sh restart 后看日志里的二维码')
        elif detail.get('sessionOk') is False:
            rep.bad('微信会话', '失效（-14），暂停外发', '等网关重建；一直不恢复就重启通道服务')
        elif detail.get('loggedIn'):
            rep.ok('微信通道登录状态', '在线')
    else:
        rep.skip('微信通道登录状态', '通道服务没起来，先看上面的「通道进程」')


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv == ['--']:
        cur = current_adapter()
        targets = [cur] if cur else ['wechat']
    elif argv[0] == '--all':
        targets = ['wechat', 'feishu', 'wecom']
    else:
        targets = argv
    targets = [t for t in targets if t and t != 'console']
    if not targets:
        print('当前启用的适配器是 console（自测用），没什么可联调的。')
        print('用法：./venv/bin/python channels/selfcheck.py wechat|feishu|wecom|--all')
        return 2
    unknown = [t for t in targets if t not in ('wechat', 'feishu', 'wecom')]
    if unknown:
        print(f'不认识的渠道：{" ".join(unknown)}；可选 wechat / feishu / wecom / --all')
        return 2

    print('通道联调自检  ' + ROOT)
    svc = Report('通道服务')
    detail = check_channel_process(svc, targets[0])
    print(svc.render())
    print()

    bad = len(svc.blockers)
    for t in targets:
        rep = Report({'wechat': '微信（iLink）', 'feishu': '飞书', 'wecom': '企业微信（自建应用）'}[t])
        if t == 'wechat':
            check_wechat(rep, detail)
        elif t == 'feishu':
            check_feishu(rep)
        else:
            check_wecom(rep)
        print(rep.render())
        print()
        bad += len(rep.blockers)

    if bad:
        print(f'还有 {bad} 项阻塞。按每个 ✗ 下面的 → 提示做，做完再跑一次本命令。')
        return 1
    print('自检项全过。剩下只能靠真机验：手机上发一句「你好」，看是否 10 秒内回话。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
