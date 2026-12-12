#!/usr/bin/env python3
"""mobile_pair.py — 设置页「移动端配置」：微信 / 飞书 / QQ 配对。

一句话：把 channels/ 里已经写好的通道能力，搬成「点一下出码、扫完就连上」的页面。

为什么单独一个模块不塞回 app.py：
    app.py 已经承担整个知识库页面，通道是一组独立概念（进程、凭据、二维码、
    外网可达性）。放这里，出问题只影响设置页的一块，不会让主站起不来。

四个渠道的真实能力（不粉饰）：
    微信（iLink bot）—— 本仓库 channels/node/src/vendor/weixin/ 里已有完整扫码登录：
        get_bot_qrcode 拿码 → 轮询 get_qrcode_status → confirmed 拿 bot_token。
        扫完即连，真正做到「一扫就连上」。这是本模块唯一全自动的渠道。
    飞书 —— 官方是「自建应用 + 公网回调」，没有「扫码登录机器人」的接口。
        要 app_id / app_secret，回调还得能被飞书服务器访问到。页面如实写这一步。
    企业微信 —— 同理，自建应用要 corp_id / secret / agentid / token / aeskey。
    QQ —— 官方开放平台没有扫码授权，channels/node/src/adapters/ 里也没有 qq 实现。
        页面标「暂不支持」，不做一个点不开的按钮。

二维码为什么自己画 PNG：
    2026-12-06 的老链路把 iLink 返回的 qrcode_img_content 当图片存，存下来是一坨 HTML；
    后来改成 chromium 截网页（760×860），二维码只占中间一小块，难扫、每次刷新还要起一次
    浏览器进程。现在直接用本地 qrcode 库把 URL 编成 460×460 黑白图：干净、100ms 出、
    不依赖 chromium。实测 OpenCV QRCodeDetector 能解出原文（见 docs/ISSUES.md S-51）。
"""
from __future__ import annotations

import io
import json
import os
import re
import socket
import subprocess
import threading
import time

from flask import Blueprint, Response, jsonify, request

import config

try:
    import qrcode
    from qrcode.constants import ERROR_CORRECT_M
    _HAS_QR = True
except Exception:  # noqa: BLE001 —— 没装 qrcode 时页面仍可用，只是出不了图
    qrcode = None
    ERROR_CORRECT_M = None
    _HAS_QR = False


CH_DIR = config.CHANNEL_HOME
CH_SH = os.path.join(config.BASE, 'channels', 'channel.sh')
PID_FILE = os.path.join(config.BASE, 'logs', 'channel.pid')
ENABLED_FILE = os.path.join(CH_DIR, 'enabled')
ADAPTER_FILE = os.path.join(CH_DIR, 'adapter')
CH_LOG_OUT = os.path.join(config.BASE, 'logs', 'channel.out')

WECHAT_DIR = os.path.join(CH_DIR, 'wechat', 'auth')
QR_TXT = os.path.join(WECHAT_DIR, 'qrcode.txt')
TOKEN = os.path.join(WECHAT_DIR, 'token.json')

FEISHU_CONF = os.path.join(CH_DIR, 'feishu.json')
WECOM_CONF = os.path.join(CH_DIR, 'wecom.json')

HEALTH_URL = 'http://127.0.0.1:%d/health' % config.CHANNEL_HEALTH_PORT

# 二维码对外的有效期。iLink 自己的码是 5 分钟，node 侧过期会自己换新（最多 3 次）；
# 这里比它短 15 秒，避免页面显示「还有 20 秒」而码其实已经废了。
QR_TTL = 285.0

PAIR_TIMEOUT = 75.0      # 起通道 + 拿码总共最多等多久
START_GRACE = 3.0

# RLock 不是保险起见：_start_pair 需要在「已有线程在跑」时回头算一次状态，
# 而 _wechat_state 自己也要拿这把锁。用普通 Lock 会在这里自锁——2026-12-12
# 08:0x 实测过一次：/api/mobile/wechat/status 从此永远不返回，还把锁永久占住，
# 连 /api/mobile/channels 一起拖死。递归锁 + 下面「锁内只读、锁外算」两层都做。
_LOCK = threading.RLock()
_PAIR = {
    'phase': 'idle',     # idle | starting | waiting | scanned | confirmed | expired | error
    'started_at': 0.0,
    'url': '',
    'qr_at': 0.0,
    'error': '',
    'thread': None,
}

_QR_CACHE: dict[str, bytes] = {}
_QR_CACHE_LOCK = threading.Lock()


# ── 小工具 ────────────────────────────────────────────────────
def _lan_ip() -> str:
    """本机局域网地址。用 UDP connect 探一下路由，不真的发包。"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.4)
        s.connect(('223.5.5.5', 53))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return '127.0.0.1'


def _read_json(path: str):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


def _write_json_600(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _health(timeout: float = 2.5):
    """通道服务健康口。没起来就是 None，不抛异常。"""
    try:
        import urllib.request
        req = urllib.request.Request(HEALTH_URL)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode('utf-8'))
    except Exception:
        return None


def _channel_running() -> bool:
    try:
        pid = int((open(PID_FILE, encoding='utf-8').read() or '').strip())
    except Exception:
        return False
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _qr_url():
    """当前二维码链接 + 它落盘的时间。"""
    try:
        with open(QR_TXT, encoding='utf-8') as f:
            url = f.read().strip()
    except Exception:
        return '', 0.0
    try:
        return url, os.path.getmtime(QR_TXT)
    except Exception:
        return url, 0.0


def _wechat_token():
    tok = _read_json(TOKEN)
    return tok if isinstance(tok, dict) and tok.get('token') else None


_TS_RE = re.compile(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})')


def _log_scanned_since(ts: float) -> bool:
    """日志里有没有出现过「已扫待确认」。

    通道把自己的 stdout 同时写 logs/channel.out（channel.sh 重定向）和
    data/agent/channel/channel.log（logger 自己写）。这里读后者，按行首时间戳过滤，
    避免把上一轮配对留下的 'QR scanned' 当成本轮的。
    """
    path = os.path.join(CH_DIR, 'channel.log')
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as f:
            f.seek(max(0, size - 96 * 1024))
            tail = f.read().decode('utf-8', 'ignore')
    except Exception:
        return False
    for line in reversed(tail.splitlines()):
        if 'QR scanned' not in line:
            continue
        m = _TS_RE.match(line)
        if not m:
            return True
        try:
            t = time.mktime(time.strptime(m.group(1), '%Y-%m-%d %H:%M:%S'))
        except Exception:
            return True
        return t >= ts - 1
    return False


def _make_png(url: str, box: int = 11) -> bytes:
    """把 URL 编成二维码 PNG（460 像素见方，带 2 模块白边）。"""
    with _QR_CACHE_LOCK:
        hit = _QR_CACHE.get(url)
        if hit:
            return hit
    qr = qrcode.QRCode(version=None, error_correction=ERROR_CORRECT_M,
                       box_size=box, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color='black', back_color='white').convert('RGB')
    buf = io.BytesIO()
    img.save(buf, format='PNG', optimize=True)
    data = buf.getvalue()
    with _QR_CACHE_LOCK:
        if len(_QR_CACHE) > 24:
            _QR_CACHE.clear()
        _QR_CACHE[url] = data
    return data


# ── 配对（微信）────────────────────────────────────────────────
def _backup_token(tag: str = '') -> str:
    """把旧登录态挪走。不删——用户可能只是想换一个微信，旧的还能回滚。"""
    if not os.path.exists(TOKEN):
        return ''
    dst = TOKEN + ('.bak-' + tag if tag else '.bak')
    try:
        os.replace(TOKEN, dst)
        return dst
    except Exception:
        return ''


def _pair_worker(force: bool) -> None:
    global _PAIR
    try:
        if force:
            bak = _backup_token(time.strftime('%Y%m%d-%H%M%S'))
            if bak:
                _log('已把旧的微信登录态挪到 %s' % bak)
        proc = subprocess.run(
            ['bash', CH_SH, 'restart', 'wechat'],
            cwd=config.BASE, capture_output=True, text=True, timeout=150,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or '').strip()[-400:]
            with _LOCK:
                _PAIR.update(phase='error', error='通道服务没起来：' + (detail or '看 logs/channel.out'))
            return
        # 等码落盘。已登录的微信不会走 login，所以先看 token。
        deadline = time.time() + PAIR_TIMEOUT
        while time.time() < deadline:
            if _wechat_token():
                with _LOCK:
                    _PAIR.update(phase='confirmed', url='', qr_at=0.0)
                return
            url, at = _qr_url()
            if url and at >= _PAIR['started_at'] - 1:
                with _LOCK:
                    _PAIR.update(phase='waiting', url=url, qr_at=at, error='')
                return
            time.sleep(0.6)
        with _LOCK:
            _PAIR.update(phase='error', error='等了 %d 秒还没拿到二维码，看 logs/channel.out' % int(PAIR_TIMEOUT))
    except subprocess.TimeoutExpired:
        with _LOCK:
            _PAIR.update(phase='error', error='启动通道超时（150 秒），检查 node 是否可用')
    except Exception as e:  # noqa: BLE001
        with _LOCK:
            _PAIR.update(phase='error', error='配对失败：%s' % str(e)[:200])


def _log(msg: str) -> None:
    """配对过程留痕，排查时不用猜。"""
    try:
        os.makedirs(CH_DIR, exist_ok=True)
        with open(os.path.join(CH_DIR, 'mobile_pair.log'), 'a', encoding='utf-8') as f:
            f.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg))
    except Exception:
        pass


def _start_pair(force: bool = False) -> dict:
    start = False
    reuse = False
    # 先看一眼「通道是不是正拿着新鲜二维码在跑」：主站重启会把 _PAIR 清成 idle，
    # 但通道进程和码都还在。不查这一下，用户重启完点配对会把一条好好的通道白停一次。
    fresh_qr = False
    if not force:
        url, at = _qr_url()
        h = _health()
        fresh_qr = bool(url) and (time.time() - at < QR_TTL) and \
            (h or {}).get('adapter') == 'wechat'
    with _LOCK:
        alive = bool(_PAIR['thread'] and _PAIR['thread'].is_alive())
        reuse = (not force) and (_PAIR['phase'] in ('waiting', 'scanned') or fresh_qr)
        if not alive and not reuse:
            _PAIR.update(phase='starting', started_at=time.time(), url='', qr_at=0.0, error='')
            t = threading.Thread(target=_pair_worker, args=(force,), daemon=True)
            _PAIR['thread'] = t
            start = True
    # 线程必须在锁外 start：_pair_worker 第一件事就是读 _PAIR
    if start:
        t.start()
        _log('开始配对 force=%s' % force)
    elif reuse:
        # 复用的前提是那张码还没过期；过期的码直接换一张，别让用户对着死码扫
        url, at = _qr_url()
        if not url or time.time() - at >= QR_TTL:
            return _start_pair(force=True)
    return _wechat_state()


def _wechat_state(h=None) -> dict:
    """实时推算微信渠道的状态，不依赖 _PAIR.phase 是否及时更新。"""
    # 一次 /api/mobile/channels 要看四家，健康口只该打一次：这里允许从外面传进来
    h = _health() if h is None else h
    # index.mjs 的健康口把 adapter.status() 放在 adapterDetail 里（名字是历史原因，
    # 不能叫 adapter —— 那个键被 pipeline.status() 用掉了，值是适配器名）
    adapter = (h or {}).get('adapterDetail') or {}
    tok = _wechat_token()
    connected = bool(adapter.get('loggedIn')) or bool(tok)
    account = adapter.get('accountId') or (tok or {}).get('accountId') or ''

    with _LOCK:
        phase = _PAIR['phase']
        started = _PAIR['started_at']
        err = _PAIR['error']
        thread_alive = bool(_PAIR['thread'] and _PAIR['thread'].is_alive())

    url, qr_at = _qr_url()
    running = _channel_running()

    if connected:
        if phase != 'confirmed':
            with _LOCK:
                _PAIR.update(phase='confirmed', url='', qr_at=0.0)
        return {
            'key': 'wechat', 'name': '微信', 'state': 'connected',
            'account': account, 'session_ok': bool(adapter.get('sessionOk', True)),
            'running': running, 'detail': ('机器人 %s 在线' % account) if account else '已登录',
            'can_scan': True, 'qr_lib': _HAS_QR,
        }

    if phase == 'error':
        return {'key': 'wechat', 'name': '微信', 'state': 'error', 'account': '',
                'running': running, 'detail': err or '配对失败',
                'can_scan': True, 'qr_lib': _HAS_QR}

    # 通道自己报的阶段（index.mjs 的 adapter.status().loginPhase）比「猜日志」准：
    # 2026-12-12 的坑是手机上已经显示「登录成功」、页面还写「待扫码」，两边对不上。
    server_phase = str(adapter.get('loginPhase') or '')
    if server_phase == 'scaned':
        return {'key': 'wechat', 'name': '微信', 'state': 'scanned', 'account': '',
                'running': running, 'detail': '已扫码，请在微信里点「确认」',
                'can_scan': True, 'qr_lib': _HAS_QR}
    if server_phase == 'error':
        return {'key': 'wechat', 'name': '微信', 'state': 'starting', 'account': '',
                'running': running,
                'detail': '通道正在自动重新出码（不用管，扫最新那张即可）',
                'can_scan': True, 'qr_lib': _HAS_QR}

    if thread_alive or phase == 'starting':
        return {'key': 'wechat', 'name': '微信', 'state': 'starting', 'account': '',
                'running': running, 'detail': '正在拉起通道服务，约 10 秒…',
                'can_scan': True, 'qr_lib': _HAS_QR}

    if url:
        age = time.time() - qr_at if qr_at else 9999
        if age < QR_TTL:
            scanned = _log_scanned_since(started or qr_at)
            left = int(max(0, QR_TTL - age))
            return {
                'key': 'wechat', 'name': '微信',
                'state': 'scanned' if scanned else 'waiting',
                'account': '', 'running': running,
                'qr_ver': int(qr_at) if qr_at else 0,
                'expires_in': left,
                'detail': ('已扫码，请在微信里点「确认」' if scanned
                           else '用手机微信扫下面的码'),
                'can_scan': True, 'qr_lib': _HAS_QR,
            }
        return {'key': 'wechat', 'name': '微信', 'state': 'expired', 'account': '',
                'running': running, 'detail': '二维码已过期，换一张',
                'can_scan': True, 'qr_lib': _HAS_QR}

    return {'key': 'wechat', 'name': '微信', 'state': 'idle', 'account': '',
            'running': running,
            'detail': ('通道服务在跑，但还没有登录态' if running else '还没配对过'),
            'can_scan': True, 'qr_lib': _HAS_QR}


# ── 飞书 / 企微 / QQ 的状态 ────────────────────────────────────
def _feishu_state(h=None) -> dict:
    conf = _read_json(FEISHU_CONF) or {}
    ok = bool(conf.get('app_id') and conf.get('app_secret'))
    h = (_health() if h is None else h) or {}
    running = (h.get('adapter') == 'feishu')
    if not ok:
        return {'key': 'feishu', 'name': '飞书', 'state': 'unconfigured', 'account': '',
                'running': running, 'can_scan': False,
                'detail': '需要企业自建应用的 App ID / Secret（扫码登录机器人不是飞书的能力）',
                'needs': ['app_id', 'app_secret', 'encrypt_key', 'verification_token']}
    if running:
        return {'key': 'feishu', 'name': '飞书', 'state': 'connected', 'account': str(conf.get('app_id'))[:16] + '…',
                'running': True, 'can_scan': False, 'detail': '通道已按飞书启动'}
    return {'key': 'feishu', 'name': '飞书', 'state': 'configured', 'account': str(conf.get('app_id'))[:16] + '…',
            'running': False, 'can_scan': False,
            'detail': '凭据已保存，切换到飞书通道即可在线'}


def _wecom_state(h=None) -> dict:
    conf = _read_json(WECOM_CONF) or {}
    ok = all(conf.get(k) for k in ('corp_id', 'corp_secret', 'agent_id'))
    h = (_health() if h is None else h) or {}
    running = (h.get('adapter') == 'wecom')
    if not ok:
        return {'key': 'wecom', 'name': '企业微信', 'state': 'unconfigured', 'account': '',
                'running': running, 'can_scan': False,
                'detail': '需要 CorpID / Secret / AgentId / Token / EncodingAESKey',
                'needs': ['corp_id', 'corp_secret', 'agent_id', 'token', 'encoding_aes_key']}
    if running:
        return {'key': 'wecom', 'name': '企业微信', 'state': 'connected',
                'account': str(conf.get('corp_id'))[:12], 'running': True,
                'can_scan': False, 'detail': '通道已按企业微信启动'}
    return {'key': 'wecom', 'name': '企业微信', 'state': 'configured',
            'account': str(conf.get('corp_id'))[:12], 'running': False,
            'can_scan': False, 'detail': '凭据已保存，切换到企业微信通道即可在线'}


def _qq_state() -> dict:
    return {'key': 'qq', 'name': 'QQ', 'state': 'unsupported', 'account': '',
            'running': False, 'can_scan': False,
            'detail': 'QQ 官方开放平台没有扫码授权；通道侧适配器尚未实现，先不假装能做'}


def _channels() -> list[dict]:
    # 健康口只打一次：四个渠道共用。否则最坏情况下四个 2.5 秒超时叠成 10 秒，
    # 设置页一进来就卡住。
    h = _health()
    return [_wechat_state(h), _feishu_state(h), _wecom_state(h), _qq_state()]


# ── 路由 ──────────────────────────────────────────────────────
bp = Blueprint('mobile_pair', __name__)


@bp.route('/api/mobile/channels')
def api_mobile_channels():
    """四个渠道的状态 + 手机访问地址。设置页每进一次读一次。"""
    ip = _lan_ip()
    # 探测不到局域网地址时会退回 127.0.0.1 —— 那串地址手机扫了必然打不开，
    # 而页面过去会照原样显示成一个「看着正常」的地址和一个能扫的码（S-79）。
    lan_ok = ip not in ('127.0.0.1', '0.0.0.0', '', None)
    lan = 'http://%s:%d' % (ip, config.PORT)
    return jsonify({
        'ok': True,
        'channels': _channels(),
        'lan': {'ip': ip, 'port': config.PORT, 'url': lan, 'ok': lan_ok,
                'hint': '' if lan_ok else '本机没探测到局域网地址（可能没有默认路由），'
                                          '这个地址只有本机能打开，手机请用内网 IP 手动输入',
                'qr': '/api/mobile/qr?channel=lan&v=%d' % int(time.time() // 60)},
        'channel_running': _channel_running(),
        'adapter': (open(ADAPTER_FILE, encoding='utf-8').read().strip()
                    if os.path.exists(ADAPTER_FILE) else ''),
    })


@bp.route('/api/mobile/wechat/pair', methods=['POST'])
def api_mobile_wechat_pair():
    body = request.get_json(silent=True) or {}
    force = bool(body.get('force'))
    if not _HAS_QR:
        return jsonify({'ok': False, 'error': 'venv 里没有 qrcode 库，跑：'
                                              'venv/bin/python -m pip install qrcode'}), 503
    return jsonify({'ok': True, **_start_pair(force)})


@bp.route('/api/mobile/wechat/status')
def api_mobile_wechat_status():
    return jsonify({'ok': True, **_wechat_state()})


@bp.route('/api/mobile/wechat/logout', methods=['POST'])
def api_mobile_wechat_logout():
    """断开微信：停通道 + 把登录态挪成 .bak，回滚就把它挪回来。"""
    subprocess.run(['bash', CH_SH, 'stop'], cwd=config.BASE,
                   capture_output=True, text=True, timeout=40)
    bak = _backup_token(time.strftime('%Y%m%d-%H%M%S'))
    with _LOCK:
        _PAIR.update(phase='idle', started_at=0.0, url='', qr_at=0.0, error='')
    _log('已断开微信，登录态备份 %s' % (bak or '-'))
    return jsonify({'ok': True, 'backup': bak, **_wechat_state()})


@bp.route('/api/mobile/qr')
def api_mobile_qr():
    """二维码 PNG。channel=wechat 用 iLink 的码；channel=lan 是「手机打开本机」的码。"""
    channel = (request.args.get('channel') or 'wechat').strip()
    if channel not in ('wechat', 'lan'):
        return Response('unknown channel', status=400, mimetype='text/plain')
    if not _HAS_QR:
        return Response('qrcode library missing', status=503, mimetype='text/plain')
    if channel == 'lan':
        ip = _lan_ip()
        if ip in ('127.0.0.1', '0.0.0.0', '', None):
            # 给不了一个手机能打开的码，就别给一个看着正常的码
            return Response('no lan address (no default route?)', status=503,
                            mimetype='text/plain')
        url = 'http://%s:%d' % (ip, config.PORT)
    else:
        url, at = _qr_url()
        if not url:
            return Response('no qr yet', status=404, mimetype='text/plain')
        if time.time() - at > QR_TTL + 60:
            return Response('qr expired', status=410, mimetype='text/plain')
    try:
        png = _make_png(url)
    except Exception as e:  # noqa: BLE001
        return Response('qr build failed: %s' % e, status=500, mimetype='text/plain')
    return Response(png, mimetype='image/png', headers={
        'Cache-Control': 'no-store, max-age=0',
        'X-QR-Content': url[:120],
    })


ALLOWED_CONF = {
    'feishu': ('app_id', 'app_secret', 'encrypt_key', 'verification_token'),
    'wecom': ('corp_id', 'corp_secret', 'agent_id', 'token', 'encoding_aes_key'),
}


def _switch_worker(adapter: str) -> None:
    try:
        subprocess.run(['bash', CH_SH, 'restart', adapter], cwd=config.BASE,
                       capture_output=True, text=True, timeout=150)
        _log('已切换通道到 %s' % adapter)
    except Exception as e:  # noqa: BLE001
        _log('切换通道 %s 失败：%s' % (adapter, e))


@bp.route('/api/mobile/channel/switch', methods=['POST'])
def api_mobile_switch():
    """把通道切到指定渠道（飞书/企微配好凭据后才允许）。

    重启是 10~30 秒的事，不能卡住请求：开线程跑，前端轮询 /api/mobile/channels 看结果。
    """
    body = request.get_json(silent=True) or {}
    channel = str(body.get('channel') or '').strip()
    if channel == 'wechat':
        return jsonify({'ok': True, **_start_pair(force=False)})
    if channel not in ('feishu', 'wecom'):
        return jsonify({'ok': False, 'error': '只支持 wechat / feishu / wecom'}), 400
    path = FEISHU_CONF if channel == 'feishu' else WECOM_CONF
    conf = _read_json(path) or {}
    need = ('app_id', 'app_secret') if channel == 'feishu' else ('corp_id', 'corp_secret', 'agent_id')
    missing = [k for k in need if not conf.get(k)]
    if missing:
        return jsonify({'ok': False, 'error': '还缺凭据：' + '、'.join(missing)}), 400
    threading.Thread(target=_switch_worker, args=(channel,), daemon=True).start()
    return jsonify({'ok': True, 'starting': True,
                    'detail': '正在重启通道服务（10~30 秒），好了刷新看状态'})


@bp.route('/api/mobile/config', methods=['POST'])
def api_mobile_config():
    """保存飞书/企微凭据。只收白名单字段，写 0600，不回显 secret。"""
    body = request.get_json(silent=True) or {}
    channel = str(body.get('channel') or '').strip()
    values = body.get('values') or {}
    if channel not in ALLOWED_CONF:
        return jsonify({'ok': False, 'error': '不支持的渠道'}), 400
    if not isinstance(values, dict):
        return jsonify({'ok': False, 'error': 'values 必须是对象'}), 400
    path = FEISHU_CONF if channel == 'feishu' else WECOM_CONF
    conf = _read_json(path) or {}
    changed = []
    for k in ALLOWED_CONF[channel]:
        if k in values and str(values[k]).strip():
            conf[k] = str(values[k]).strip()
            changed.append(k)
    if channel == 'feishu':
        conf.setdefault('mode', 'webhook')
        conf.setdefault('webhook_host', '0.0.0.0')
        conf.setdefault('webhook_port', 8780)
        conf.setdefault('webhook_path', '/feishu/event')
    else:
        conf.setdefault('webhook_host', '0.0.0.0')
        conf.setdefault('webhook_port', 8781)
        conf.setdefault('webhook_path', '/wecom/callback')
    _write_json_600(path, conf)
    _log('保存 %s 凭据：%s' % (channel, ','.join(changed) or '无变化'))
    return jsonify({'ok': True, 'changed': changed,
                    'note': '已保存到 %s（0600）。要让通道用上它，点「切换到该通道」。' % path})


def register(app) -> None:
    app.register_blueprint(bp)
