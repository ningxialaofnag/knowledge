#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""doubao_sync.py — 应用内豆包登录、增量同步、导出与定时调度。

范围（2026-12-26 用户纠偏）：
- 用户只需要在知识中枢里登录豆包（手机扫码），不需要电脑安装豆包客户端，也不依赖
  Downloads 里的外部守护；
- 登录后自己选「同步到哪儿」：知识中枢的「对话记录」（默认），或本机任意文件夹；
- 同步时间：仅手动 / 每隔 N 分钟 / 每天固定时间；都只在知识中枢运行期间执行；
- 首次全量，之后按会话增量；移动硬盘/U盘等目标不可写时直接报错，不把半截结果算完成。

边界：豆包没有开放个人历史会话的官方 OpenAPI；这里走豆包网页自己的登录态和会话
接口。登录 Cookie 只保存在本机数据目录（0600），不上传任何第三方，也不写日志。
"""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
import config          # noqa: E402
import rag_utils as ru  # noqa: E402

try:
    import requests
except Exception:      # pragma: no cover - 生产环境有 requests
    requests = None

try:
    from flask import Blueprint, jsonify, request as flask_request
except Exception:      # pragma: no cover
    Blueprint = None
    flask_request = None

# 测试会替换这些模块级路径/参数；生产保持默认即可。
DATA_DIR = config.DATA_DIR
HOME = os.path.expanduser('~')
DEFAULT_CONFIG = {
    'dest_mode': 'kb',       # kb = 知识中枢「对话记录」；folder = 本机文件夹
    'folder': '',
    'schedule': 'manual',    # manual / interval / daily
    'interval_min': 30,
    'daily_at': '23:00',
}
POLL_INTERVAL = 1.5
LOGIN_TIMEOUT = 120
# 2046 是豆包对登录设备的二次安全验证，不是二维码失效，也不能当成普通错误让用户
# 反复重新扫码。官方登录页此时会保留同一个二维码 token 继续轮询；给用户留足完成
# 官方验证的时间（并用“用豆包官方网页登录”兜底）。
VERIFY_TIMEOUT = 300
API_BASE = 'https://www.doubao.com'
LOGIN_AID = 497858
# 与豆包网页版登录实际参数保持一致（aid 与 device_platform 必须配套）：
# 缺参数时手机端确认后 check_qrconnect 可能返回 2156「服务繁忙」而没有
# status；旧实现把它当普通失败继续轮询，桌面端就永远停在「已扫码」。
QR_PARAMS = {
    'aid': str(LOGIN_AID),
    'language': 'zh',
    'next': 'https://www.doubao.com',
    'is_from_ttaccountsdk': '1',
    'passport_jssdk_version': '4.4.6',
    'passport_jssdk_type': 'normal',
    'account_app_language': 'zh-CN',
    'multi_login': '1',
    'account_sdk_source': 'web',
    'device_platform': 'web',
    'os_type': '1',
    'terminal_type': '2',
}
API_QS = ('version_code=20800&language=zh&device_platform=web&doubao_device_platform=web'
          '&aid=497858&real_aid=497858&pkg_type=release_version&device_id=2684343782221740')
UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
WEB_HEADERS = {
    'User-Agent': UA,
    'Accept': 'application/json, text/plain, */*',
    'Referer': 'https://www.doubao.com/chat/login',
    'Origin': 'https://www.doubao.com',
}
API_HEADERS = {
    'User-Agent': UA,
    'Content-Type': 'application/json; encoding=utf-8',
    'Agw-Js-Conv': 'str',
    'Accept': 'application/json, text/plain, */*',
}
AUTH_CODES = {712012001}
_MAX_SAFE_INTEGER = 9007199254740991
SINGLE_FILE_LIMIT = 800
MONTH_CHUNK_LIMIT = 4000
MONTH_CHUNK_SIZE = 3000
MAX_TITLE = 80
MAX_CONTENT = 20000

_bp = Blueprint('doubao_sync', __name__) if Blueprint is not None else None

# ────────────────────────── 小工具：路径 / 原子写 ──────────────────────────
def _data_dir():
    return DATA_DIR


def _config_file():
    return os.path.join(_data_dir(), 'doubao_sync_config.json')


def _session_file():
    return os.path.join(_data_dir(), 'doubao_session.json')


def _state_file():
    return os.path.join(_data_dir(), 'doubao_sync_state.json')


def _cache_dir():
    return os.path.join(_data_dir(), 'doubao_cache')


def _ensure(path):
    os.makedirs(path, exist_ok=True)
    return path


def _chmod_best(path, mode):
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _atomic_write_text(path, text, mode=0o644):
    """先写同目录临时文件，完整写完并落盘后再原子改名；失败不留半截目标文件。"""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, '.%s.tmp-%d-%d' % (os.path.basename(path), os.getpid(), threading.get_ident()))
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(text)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        _chmod_best(tmp, mode)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _atomic_write_json(path, obj, mode=0o600):
    _atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=2) + '\n', mode)


def _read_json(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def _now_text():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def _sha256_text(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _expand(path):
    p = os.path.expanduser(str(path or '').strip())
    return os.path.abspath(p) if p else ''


def _same_or_inside(path, parent):
    try:
        p, q = os.path.realpath(path), os.path.realpath(parent)
        return p == q or p.startswith(q.rstrip(os.sep) + os.sep)
    except OSError:
        return False


# ────────────────────────── 配置 ──────────────────────────
def _load_config():
    raw = _read_json(_config_file(), {})
    cfg = dict(DEFAULT_CONFIG)
    if isinstance(raw, dict):
        for k in DEFAULT_CONFIG:
            if k in raw:
                cfg[k] = raw[k]
    try:
        cfg['interval_min'] = max(1, min(1440, int(cfg.get('interval_min') or 30)))
    except (TypeError, ValueError):
        cfg['interval_min'] = 30
    if cfg.get('dest_mode') not in ('kb', 'folder'):
        cfg['dest_mode'] = 'kb'
    if cfg.get('schedule') not in ('manual', 'interval', 'daily'):
        cfg['schedule'] = 'manual'
    if not re.match(r'^([01]\d|2[0-3]):[0-5]\d$', str(cfg.get('daily_at') or '')):
        cfg['daily_at'] = '23:00'
    cfg['folder'] = str(cfg.get('folder') or '')
    return cfg


def _legacy_conv_state_path():
    try:
        import conv_sync as cs
        return cs.STATE
    except Exception:
        return os.path.join(config.DATA_DIR, 'conv_sync.json')


def _point_legacy_doubao_dir(dest):
    """让旧的对话导入器也认识这份输出目录（重复导入幂等）。"""
    p = _legacy_conv_state_path()
    cfg = _read_json(p, {})
    if not isinstance(cfg, dict):
        cfg = {}
    item = cfg.setdefault('doubao', {})
    item['dir'] = dest
    item['saved_at'] = _now_text()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        _atomic_write_json(p, cfg, mode=0o644)
    except Exception:
        ru.log.warning('写入对话同步旧配置失败（不影响应用内同步）', exc_info=True)


def _validate_folder(path):
    """用户选的导出文件夹：必须已存在、可写，且不能是系统/程序/数据目录。"""
    raw = _expand(path)
    if not raw:
        return False, '请选择一个本机文件夹', ''
    if not os.path.isdir(raw):
        return False, '文件夹不存在或当前无法访问：%s' % raw, ''
    real = os.path.realpath(raw)
    forbidden = ['/', '/System', '/Library', '/Applications', '/usr', '/bin', '/sbin',
                 '/private/etc', '/private/var']
    if real == '/' or any(real == p or real.startswith(p + '/') for p in forbidden if p != '/'):
        return False, '不能把同步文件夹选在系统目录：%s' % real, ''
    for label, p in (('程序目录', BASE), ('知识中枢数据目录', config.DATA_DIR),
                     ('知识中枢资料目录', getattr(config, 'SOURCES_DIR', ''))):
        if p and _same_or_inside(real, p):
            return False, '不能把导出文件夹选在%s里：%s' % (label, real), ''
    probe = os.path.join(real, '.kb-doubao-write-test-%d' % os.getpid())
    try:
        with open(probe, 'w', encoding='utf-8') as f:
            f.write('ok')
        os.unlink(probe)
    except OSError as exc:
        return False, '这个文件夹当前不能写入（可能是移动盘已拔掉或没有权限）：%s' % (exc,), ''
    return True, '', real


def public_config():
    cfg = _load_config()
    return {
        'dest_mode': cfg['dest_mode'], 'folder': cfg['folder'],
        'schedule': cfg['schedule'], 'interval_min': cfg['interval_min'],
        'daily_at': cfg['daily_at'],
    }


def configure(data):
    """校验并保存同步设置。返回 (ok, message, config)。"""
    data = data if isinstance(data, dict) else {}
    old = _load_config()
    cfg = dict(old)
    if 'dest_mode' in data:
        cfg['dest_mode'] = 'folder' if str(data.get('dest_mode')) == 'folder' else 'kb'
    if 'schedule' in data:
        s = str(data.get('schedule') or 'manual')
        if s not in ('manual', 'interval', 'daily'):
            return False, '同步时间只能选：仅手动、每隔 N 分钟、每天固定时间', cfg
        cfg['schedule'] = s
    if 'interval_min' in data:
        try:
            n = int(data.get('interval_min'))
        except (TypeError, ValueError):
            return False, '同步间隔必须是 1–1440 分钟的数字', cfg
        if n < 1 or n > 1440:
            return False, '同步间隔必须在 1–1440 分钟之间', cfg
        cfg['interval_min'] = n
    if 'daily_at' in data:
        t = str(data.get('daily_at') or '').strip()
        if not re.match(r'^([01]\d|2[0-3]):[0-5]\d$', t):
            return False, '每天同步时间要写成 HH:MM，例如 23:00', cfg
        cfg['daily_at'] = t
    folder = str(data.get('folder') if 'folder' in data else cfg.get('folder') or '').strip()
    if cfg['dest_mode'] == 'folder':
        ok, why, real = _validate_folder(folder)
        if not ok:
            return False, why, cfg
        cfg['folder'] = real
    else:
        if folder:
            real = _expand(folder)
            cfg['folder'] = real
    _ensure(_data_dir())
    _atomic_write_json(_config_file(), cfg, mode=0o644)
    if cfg['dest_mode'] == 'kb':
        _point_legacy_doubao_dir(_target_dir(cfg))
    return True, '已保存同步设置', cfg


def _target_dir(cfg=None):
    cfg = cfg or _load_config()
    if cfg.get('dest_mode') == 'folder':
        return _expand(cfg.get('folder') or '')
    return os.path.join(config.SOURCES_DIR, '对话', '豆包导入')


# ────────────────────────── 登录态 ──────────────────────────
def _read_session():
    d = _read_json(_session_file(), None)
    if not isinstance(d, dict):
        return None
    cookies = d.get('cookies')
    if not isinstance(cookies, dict) or not cookies.get('sessionid'):
        return None
    return d


def connected():
    return _read_session() is not None


def _save_session(cookies, name='', expires_at=None):
    os.makedirs(_data_dir(), exist_ok=True)
    obj = {'version': 1, 'saved_at': _now_text(), 'name': name or '',
           'expires_at': expires_at, 'cookies': cookies}
    _atomic_write_json(_session_file(), obj, mode=0o600)


def _delete_session():
    p = _session_file()
    try:
        if os.path.exists(p):
            os.unlink(p)
    except OSError:
        ru.log.warning('删除豆包登录态失败', exc_info=True)


def _cookie_dict(session):
    if requests is not None:
        try:
            return requests.utils.dict_from_cookiejar(session.cookies)
        except Exception:
            pass
    return dict(session.cookies)


def _session_cookie_expiry(session):
    try:
        for c in session.cookies:
            if getattr(c, 'name', '') == 'sessionid' and getattr(c, 'expires', None):
                return float(c.expires)
    except Exception:
        pass
    return None


_BROWSER_COOKIE_NAME_RE = re.compile(r'^[A-Za-z0-9_.-]{1,80}$')


def _is_doubao_cookie_domain(domain):
    d = str(domain or '').strip().lower().lstrip('.')
    return d == 'doubao.com' or d.endswith('.doubao.com')


def _browser_cookie_dict(items):
    """收窄 macOS 内嵌网页回传的豆包登录 Cookie。

    只接受 doubao.com 域的普通 cookie 名称/值；不保存其它域 Cookie，不把
    内容写日志。返回 dict（空或缺少 sessionid 视为无效）。
    """
    cookies = {}
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            name = str(item.get('name') or '').strip()
            value = str(item.get('value') or '')
            domain = str(item.get('domain') or '').strip()
            if not _BROWSER_COOKIE_NAME_RE.fullmatch(name):
                continue
            if not value or len(value) > 8192 or any(ord(ch) < 32 for ch in value):
                continue
            if domain and not _is_doubao_cookie_domain(domain):
                continue
            cookies[name] = value
    elif isinstance(items, dict):
        for name, value in items.items():
            name, value = str(name or '').strip(), str(value or '')
            if not _BROWSER_COOKIE_NAME_RE.fullmatch(name):
                continue
            if not value or len(value) > 8192 or any(ord(ch) < 32 for ch in value):
                continue
            cookies[name] = value
    if not cookies.get('sessionid'):
        raise ValueError('没有找到豆包登录会话，请先在官方网页完成登录')
    return cookies


def import_browser_login(items):
    """保存 macOS 内嵌官方网页登录得到的豆包 Cookie（不返回 Cookie 内容）。"""
    cookies = _browser_cookie_dict(items)
    _cancel_login_thread()
    with _LOGIN_GUARD:
        _LOGIN_GEN = uuid.uuid4().hex
        _LOGIN.update({
            'state': 'confirmed',
            'message': '已从豆包官方网页取得登录，正在保存…',
            'qr_data_url': '',
            'name': '',
        })
    session = _new_http_session()
    session.cookies.update(cookies)
    csrf = cookies.get('passport_csrf_token') or cookies.get('passport_csrf_token_default') or ''
    name = _fetch_login_name(session, csrf)
    _save_session(cookies, name=name, expires_at=None)
    if not os.path.exists(_config_file()):
        try:
            configure(dict(DEFAULT_CONFIG))
        except Exception:
            ru.log.warning('首次登录默认豆包同步设置保存失败（不影响登录）', exc_info=True)
    _mark_login_ok()
    _login_set(state='done', message='登录成功', name=name, qr_data_url='')
    return {'ok': True, 'state': 'done', 'name': name, 'message': '登录成功', 'connected': True}


def _new_http_session(with_api_headers=False):
    if requests is None:
        raise RuntimeError('缺少 requests 组件，无法连接豆包')
    s = requests.Session()
    s.headers.update(API_HEADERS if with_api_headers else WEB_HEADERS)
    return s


# ────────────────────────── 扫码登录状态机 ──────────────────────────
_LOGIN_GUARD = threading.Lock()
_LOGIN = {'state': 'idle', 'message': '还没有登录豆包', 'qr_data_url': '', 'name': '',
          'started_at': None, 'expires_at': None, 'gen': ''}
_LOGIN_STOP = None
_LOGIN_THREAD = None
_LOGIN_SESSION = None
_LOGIN_TOKEN = ''
_LOGIN_CSRF = ''
_LOGIN_GEN = ''


def _login_set(**kw):
    with _LOGIN_GUARD:
        _LOGIN.update(kw)
        if kw.get('state') is not None or kw.get('message') is not None:
            _LOGIN['updated_at'] = _now_text()


def _login_still_current(gen):
    with _LOGIN_GUARD:
        return gen == _LOGIN_GEN and not (_LOGIN_STOP is not None and _LOGIN_STOP.is_set())


def _qr_params(extra=None):
    """官方 passport 参数；ts 每次刷新，不能缓存旧时间。"""
    p = dict(QR_PARAMS)
    p['ts'] = str(int(time.time()))
    if extra:
        p.update(extra)
    return p


def login_public():
    with _LOGIN_GUARD:
        d = {k: v for k, v in _LOGIN.items() if k not in ('gen',)}
    # QR 由 start 返回；status 不重复回传 login token/cookie。
    d.pop('qr_data_url', None)
    return d


def _qr_data_url(raw):
    raw = str(raw or '').strip()
    if not raw:
        return ''
    if raw.startswith('data:'):
        return raw
    if raw.startswith('http'):
        try:
            r = _new_http_session().get(raw, timeout=15)
            if r.status_code == 200 and r.content:
                return 'data:image/png;base64,' + base64.b64encode(r.content).decode('ascii')
        except Exception:
            return ''
        return ''
    return 'data:image/png;base64,' + raw


def _read_qr_response(data):
    """解析 passport/web/get_qrcode 的 JSON；返回 (token, qr_data_url, expire_time, err)。"""
    d = (data or {}).get('data') or {}
    code = d.get('error_code', (data or {}).get('error_code', -1))
    msg = (data or {}).get('message') or ''
    if code not in (0, '0') or str(msg).lower() not in ('success', ''):
        return '', '', None, d.get('description') or d.get('desc_url') or msg or ('获取二维码失败（%s）' % code)
    token = str(d.get('token') or '')
    if not token:
        return '', '', None, '豆包没有返回登录二维码，请稍后再试'
    qr_url = _qr_data_url(d.get('qrcode') or d.get('qrcode_url') or '')
    if not qr_url:
        return '', '', None, '豆包返回了二维码，但图片无法读取'
    try:
        exp = float(d.get('expire_time') or 0) or None
    except (TypeError, ValueError):
        exp = None
    return token, qr_url, exp, ''


def _fetch_login_name(session, csrf=''):
    """只取昵称，不保存手机号/邮箱等字段。"""
    try:
        headers = {'x-tt-passport-csrf-token': csrf} if csrf else None
        r = session.get(API_BASE + '/passport/account/info/v2/', headers=headers, timeout=15)
        if r.status_code != 200:
            return ''
        d = (r.json() or {}).get('data') or {}
        return str(d.get('name') or d.get('screen_name') or '')[:60]
    except Exception:
        return ''


def _login_poll(session, csrf, token, gen, expires_at=None):
    global _LOGIN_SESSION
    last = ''
    started = time.monotonic()
    verify_started = 0.0
    while True:
        with _LOGIN_GUARD:
            if gen != _LOGIN_GEN or (_LOGIN_STOP is not None and _LOGIN_STOP.is_set()):
                return
        now_mono = time.monotonic()
        if verify_started:
            if now_mono - verify_started >= VERIFY_TIMEOUT:
                _login_set(state='expired', message='账号安全验证等待超时，请重新获取二维码')
                return
        else:
            if now_mono - started >= LOGIN_TIMEOUT:
                _login_set(state='expired', message='二维码已过期，请重新获取')
                return
            # 官方二维码约 60 秒有效。不能只等 check_qrconnect 主动回 expired：
            # 实测过期后旧实现会一直停在 scanned，直到 120 秒总超时才变过期。
            if expires_at and time.time() >= float(expires_at):
                _login_set(state='expired', message='二维码已过期，请重新获取')
                return
        try:
            r = session.get(API_BASE + '/passport/web/check_qrconnect/',
                            params=_qr_params({'token': token}),
                            headers={'x-tt-passport-csrf-token': csrf}, timeout=15)
            if not _login_still_current(gen):
                return
            j = r.json() or {}
            d = j.get('data') or {}
            raw_code = d.get('error_code', j.get('error_code', 0))
            code = str(raw_code)
            desc = str(d.get('description') or '')
            msg = str(j.get('message') or '')
            if code not in ('0',) or msg.lower() not in ('success', ''):
                if 'expired' in desc.lower() or '过期' in desc:
                    _login_set(state='expired', message='二维码已过期，请重新获取')
                    return
                if code == '2046':
                    # 账号安全二次验证：不把它当失败，更不要求反复重新扫码。
                    # 保留当前二维码 token 继续轮询；用户完成官方安全验证后，
                    # check_qrconnect 会继续回 scanned/confirmed。
                    if not verify_started:
                        verify_started = time.monotonic()
                    _login_set(
                        state='verify_required',
                        message='豆包要求完成账号安全验证。请点下方「用豆包官方网页登录」完成验证，'
                                '不要关闭本窗口；也可以用手机按豆包提示验证后继续等待。',
                    )
                    time.sleep(POLL_INTERVAL)
                    continue
                if code in ('2156', '2157'):
                    # 手机端已确认后官方偶尔短暂「服务繁忙」；保留轮询并告诉
                    # 用户正在确认，不要静默卡在旧状态。
                    _login_set(message='豆包正在确认登录，请稍候…')
                    time.sleep(POLL_INTERVAL)
                    continue
                # 其它非 0 错误（例如 2035 非法请求）要明确报出来，绝不能
                # 当作仍在等待扫码而一直转圈。
                _login_set(state='error',
                           message='豆包登录确认失败（%s：%s），请重新获取二维码' % (code, desc or msg or '未知错误'))
                return
            status = str(d.get('status') or '')
            if status == 'new':
                if last != status:
                    _login_set(state='waiting_scan', message='请用手机抖音或豆包 App 扫码，并在手机上确认登录')
            elif status == 'scanned':
                if last != status:
                    _login_set(state='scanned', message='已扫码，请在手机上点确认')
            elif status == 'confirmed':
                if not _login_still_current(gen):
                    return
                _login_set(state='confirmed', message='已确认，正在保存登录…')
                redirect = str(d.get('redirect_url') or '')
                if redirect.startswith('http'):
                    try:
                        session.get(redirect, timeout=20, allow_redirects=True)
                    except Exception:
                        pass
                if not _cookie_dict(session).get('sessionid'):
                    try:
                        session.get(API_BASE + '/chat/', timeout=20)
                    except Exception:
                        pass
                if not _login_still_current(gen):
                    return
                cookies = _cookie_dict(session)
                if not cookies.get('sessionid'):
                    _login_set(state='error', message='登录确认了，但没有拿到登录态，请重新扫码')
                    return
                name = _fetch_login_name(session, csrf)
                if not _login_still_current(gen):
                    return
                _save_session(cookies, name=name, expires_at=_session_cookie_expiry(session))
                if not os.path.exists(_config_file()):
                    try:
                        configure(dict(DEFAULT_CONFIG))
                    except Exception:
                        ru.log.warning('首次登录默认豆包同步设置保存失败（不影响登录）', exc_info=True)
                _mark_login_ok()
                _login_set(state='done', message='登录成功', name=name, qr_data_url='')
                return
            elif status == 'expired':
                _login_set(state='expired', message='二维码已过期，请重新获取')
                return
            last = status
        except Exception as exc:
            ru.log.warning('豆包扫码轮询暂时失败: %s', type(exc).__name__)
        time.sleep(POLL_INTERVAL)


def start_login():
    """获取二维码并在后台轮询扫码状态。不会阻塞当前请求。"""
    global _LOGIN_STOP, _LOGIN_THREAD, _LOGIN_SESSION, _LOGIN_GEN, _LOGIN_TOKEN, _LOGIN_CSRF
    _cancel_login_thread()
    with _LOGIN_GUARD:
        _LOGIN_GEN = uuid.uuid4().hex  # 立即作废旧轮询线程，别让它回来覆盖新状态
        _LOGIN.update({'state': 'fetching', 'message': '正在获取二维码…',
                       'qr_data_url': '', 'name': '', 'updated_at': _now_text()})
    gen = uuid.uuid4().hex
    session = _new_http_session()
    try:
        # 与真实网页一致：先访问 /chat/ 落地 ttwid/odin_tt 等设备 Cookie，
        # 否则手机确认后登录态可能无法绑定到本会话。
        session.get(API_BASE + '/chat/', timeout=20)
        r = session.get(API_BASE + '/passport/safe/csrf_token/', params={'aid': LOGIN_AID}, timeout=20)
        if r.status_code != 200:
            return {'ok': False, 'error': '豆包登录服务返回 %s，请稍后再试' % r.status_code}
        csrf = session.cookies.get('passport_csrf_token') or session.cookies.get('passport_csrf_token_default') or ''
        if not csrf:
            try:
                csrf = str(((r.json() or {}).get('data') or {}).get('passport_csrf_token') or '')
            except Exception:
                csrf = ''
        if not csrf:
            csrf = session.cookies.get('passport_csrf_token') or session.cookies.get('passport_csrf_token_default') or ''
        if not csrf:
            return {'ok': False, 'error': '没有拿到豆包登录校验值，请稍后再试'}
        r = session.get(API_BASE + '/passport/web/get_qrcode/',
                        params=_qr_params(),
                        headers={'x-tt-passport-csrf-token': csrf}, timeout=20)
        token, qr_url, exp, err = _read_qr_response(r.json() or {})
        if err:
            return {'ok': False, 'error': err}
    except Exception as exc:
        ru.log.warning('获取豆包二维码失败: %s', type(exc).__name__)
        return {'ok': False, 'error': '连不上豆包（请检查网络），或豆包登录页暂时不可用'}
    stop = threading.Event()
    with _LOGIN_GUARD:
        _LOGIN_STOP = stop
        _LOGIN_SESSION = session
        _LOGIN_GEN = gen
        _LOGIN_TOKEN = token
        _LOGIN_CSRF = csrf
        _LOGIN.update({'state': 'waiting_scan', 'message': '请用手机抖音或豆包 App 扫码，并在手机上确认登录',
                       'qr_data_url': qr_url, 'name': '', 'started_at': _now_text(),
                       'expires_at': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(exp)) if exp else None,
                       'updated_at': _now_text(), 'gen': gen})
    t = threading.Thread(target=_login_poll, args=(session, csrf, token, gen, exp),
                         name='doubao-login-poll', daemon=True)
    _LOGIN_THREAD = t
    t.start()
    return {'ok': True, 'state': 'waiting_scan', 'message': '请用手机抖音或豆包 App 扫码，并在手机上确认登录',
            'qr_data_url': qr_url, 'expires_at': _LOGIN['expires_at']}


def _cancel_login_thread():
    with _LOGIN_GUARD:
        if _LOGIN_STOP is not None:
            _LOGIN_STOP.set()


def cancel_login():
    _cancel_login_thread()
    with _LOGIN_GUARD:
        _LOGIN_GEN = uuid.uuid4().hex   # 在飞请求回来也不能再把状态改回 waiting_scan
        _LOGIN.update({'state': 'idle', 'message': '已取消登录', 'qr_data_url': '',
                       'updated_at': _now_text()})
    return {'ok': True}


def logout():
    _cancel_login_thread()
    _delete_session()
    _mark_login_ok()
    _login_set(state='idle', message='已退出豆包登录', qr_data_url='', name='')
    return {'ok': True, 'message': '已退出登录；已同步的对话不会删除'}


# ────────────────────────── 同步状态 / 配置状态 ──────────────────────────
_SYNC_GUARD = threading.Lock()
_SYNC_RUNNING = False
_PROGRESS = None
_SCHED_THREAD = None
_SCHED_LAST_ANCHOR = None


def _load_state():
    st = _read_json(_state_file(), {})
    return st if isinstance(st, dict) else {}


def _save_state(st):
    os.makedirs(_data_dir(), exist_ok=True)
    _atomic_write_json(_state_file(), st, mode=0o600)


def _mark_login_ok():
    try:
        st = _load_state()
        if st.get('login_expired'):
            st['login_expired'] = False
            _save_state(st)
    except Exception:
        pass


def _mark_login_expired():
    try:
        st = _load_state()
        st['login_expired'] = True
        st['last_auth_error_at'] = _now_text()
        _save_state(st)
    except Exception:
        pass


def public_status():
    sess = _read_session()
    st = _load_state()
    cfg = public_config()
    with _SYNC_GUARD:
        running = _SYNC_RUNNING
        prog = copy.deepcopy(_PROGRESS) if _PROGRESS else None
    login = login_public()
    try:
        target = _target_dir(cfg)
    except Exception:
        target = ''
    return {
        'ok': True,
        'connected': bool(sess),
        'name': (sess or {}).get('name') or '',
        'saved_at': (sess or {}).get('saved_at') or '',
        'login_expired': bool(st.get('login_expired')),
        'login': login,
        'configured': os.path.exists(_config_file()),
        'config': cfg,
        'target_dir': target,
        'dest_mode': cfg['dest_mode'],
        'syncing': running,
        'progress': prog,
        'last_run': st.get('last_run') or {},
        'now': _now_text(),
    }


# ────────────────────────── 豆包 API ──────────────────────────
class DoubaoError(RuntimeError):
    pass


class DoubaoAuthError(DoubaoError):
    pass


class DoubaoNetworkError(DoubaoError):
    pass


class DoubaoAPI:
    def __init__(self, cookies):
        self.s = _new_http_session(with_api_headers=True)
        try:
            self.s.cookies.update(cookies or {})
        except Exception:
            for k, v in (cookies or {}).items():
                self.s.cookies.set(k, v)

    def _post(self, path, body):
        url = API_BASE + path + '?' + API_QS
        try:
            r = self.s.post(url, json=body, timeout=45)
        except Exception as exc:
            raise DoubaoNetworkError('连接豆包失败：%s' % type(exc).__name__)
        if r.status_code != 200:
            raise DoubaoNetworkError('豆包接口返回 HTTP %s' % r.status_code)
        try:
            j = r.json()
        except Exception:
            raise DoubaoNetworkError('豆包接口返回了无法识别的数据')
        code = j.get('status_code', 0)
        if code not in (0, '0'):
            desc = str(j.get('status_desc') or j.get('error') or '')
            if code in AUTH_CODES or '登录' in desc or '未登录' in desc:
                raise DoubaoAuthError('豆包登录已失效，请在同步设置里重新扫码登录')
            raise DoubaoError('豆包接口报错：%s（%s）' % (desc or '未知错误', code))
        return j

    def conversation_ids(self):
        ids, seen = [], set()
        cursor = 0
        first = True
        for _ in range(200):
            body = {
                'cmd': 3200,
                'uplink_body': {'pull_recent_conv_chain_uplink_body': {
                    'limit': 100, 'message_count_per_conv': 0, 'api_version': 1,
                    'conv_version': 0 if first else cursor,
                    'direction': 3 if first else 1,
                    'option': {'not_need_message': True, 'need_complete_conversation': True,
                               'exclude_archive': False, 'only_archive': False,
                               'need_pc_pin_chain': True, 'pc_pin_query_type': 0,
                               'lazy_load_strategy': 0},
                }},
                'sequence_id': str(uuid.uuid4()), 'channel': 2, 'version': '1',
            }
            j = self._post('/im/chain/recent_conv', body)
            b = ((j.get('downlink_body') or {}).get('pull_recent_conv_chain_downlink_body') or {})
            cells = b.get('cells') or []
            for c in cells:
                cid = str(c.get('id') or '')
                if cid and cid not in seen:
                    seen.add(cid)
                    ids.append(cid)
            if not b.get('has_more'):
                break
            nxt = b.get('next_conv_version')
            if not nxt or str(nxt) == str(cursor):
                break
            cursor = nxt
            first = False
        return ids

    def metadata(self, ids):
        out = {}
        for i in range(0, len(ids), 10):
            chunk = ids[i:i + 10]
            j = self._post('/im/conversation/batch_get', {
                'cmd': 1111,
                'uplink_body': {'batch_get_conv_info_uplink_body': {
                    'conversation_id': chunk,
                    'option': {'recent_message_count_per_conv': 3}, 'ext': {},
                }},
                'sequence_id': str(uuid.uuid4()), 'channel': 2, 'version': '1',
            })
            b = ((j.get('downlink_body') or {}).get('batch_get_conv_info_downlink_body') or {})
            for c in b.get('conversation_info_list') or []:
                out[str(c.get('conversation_id') or '')] = c
            time.sleep(0.05)
        return out

    def messages_page(self, cid, anchor, limit=800):
        j = self._post('/im/chain/single', {
            'cmd': 3100,
            'uplink_body': {'pull_singe_chain_uplink_body': {
                'conversation_id': cid, 'anchor_index': anchor, 'conversation_type': 3,
                'direction': 1, 'limit': limit, 'ext': {}, 'filter': {'index_list': []},
                'evaluate_ab_params': '', 'evaluate_common_params': '',
                'option': {'lazy_load_strategy': 0},
            }},
            'sequence_id': str(uuid.uuid4()), 'channel': 2, 'version': '1',
        })
        b = ((j.get('downlink_body') or {}).get('pull_singe_chain_downlink_body') or {})
        return b.get('messages') or [], bool(b.get('has_more')), b.get('next_index')

    def display_name(self):
        try:
            r = self.s.get(API_BASE + '/passport/account/info/v2/', timeout=15)
            if r.status_code == 200:
                d = (r.json() or {}).get('data') or {}
                return str(d.get('name') or d.get('screen_name') or '')[:60]
        except Exception:
            pass
        return ''


# ────────────────────────── 消息缓存与 Markdown ──────────────────────────
def _as_int(v, default=0):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _messages_text(m):
    if isinstance(m.get('text'), str) and not m.get('content'):
        return m['text']
    c = m.get('content')
    text = ''
    if isinstance(c, dict):
        text = str(c.get('text') or c.get('content') or '')
    elif isinstance(c, str):
        try:
            j = json.loads(c)
            if isinstance(j, dict):
                text = str(j.get('text') or j.get('content') or '')
            elif isinstance(j, (str, list)):
                text = str(j)
            else:
                text = c
        except Exception:
            text = c
    if not text:
        blocks = m.get('content_block') or []
        parts = []
        for b in blocks if isinstance(blocks, list) else []:
            if not isinstance(b, dict):
                continue
            if _as_int(b.get('block_type'), -1) == 10000:
                tb = b.get('text_block') or {}
                t = tb.get('text') if isinstance(tb, dict) else ''
                if t:
                    parts.append(str(t))
        text = '\n'.join(parts)
    if not text and m.get('thinking_content'):
        text = '（思考）' + str(m.get('thinking_content') or '')
    if not text:
        text = '（非文本内容 content_type=%s）' % (m.get('content_type', ''))
    text = text.strip()
    if len(text) > MAX_CONTENT:
        text = text[:MAX_CONTENT] + '\n…（内容过长，已截断）'
    return text


def _escape_headings(text):
    return re.sub(r'(?m)^(#{1,6}) ', lambda m: '#' * min(6, len(m.group(1)) + 2) + ' ', text or '')


def _slim_message(m):
    # 只保留渲染需要的字段；正文在入库前就转成纯文本，避免把豆包原始结构/大块
    # content_block 全存进 data/doubao_cache（实测原始单条可达上百 KB）。
    return {
        'conversation_id': str(m.get('conversation_id') or ''),
        'message_id': str(m.get('message_id') or ''),
        'index_in_conv': m.get('index_in_conv'),
        'create_time': m.get('create_time'),
        'update_time': m.get('update_time'),
        'user_type': m.get('user_type'),
        'content_type': m.get('content_type'),
        'text': _messages_text(m),
        'status': m.get('status'),
        'content_status': m.get('content_status'),
    }


def _load_cache(cid):
    p = os.path.join(_cache_dir(), '%s.json' % cid)
    d = _read_json(p, [])
    if isinstance(d, dict):
        d = d.get('messages') or []
    return d if isinstance(d, list) else []


def _save_cache(cid, messages):
    _ensure(_cache_dir())
    messages = sorted(messages, key=lambda m: _as_int(m.get('index_in_conv')))
    _atomic_write_json(os.path.join(_cache_dir(), '%s.json' % cid), {'version': 1, 'messages': messages}, mode=0o600)


def _fmt_ts(ts):
    try:
        t = float(ts)
        if t <= 0:
            return '未知'
        return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))
    except (TypeError, ValueError, OSError):
        return '未知'


def _ymd(ts):
    try:
        t = float(ts)
        if t <= 0:
            return '0000-00-00'
        return time.strftime('%Y-%m-%d', time.localtime(t))
    except (TypeError, ValueError, OSError):
        return '0000-00-00'


def _month(ts):
    return _ymd(ts)[:7]


def _day(ts):
    return _ymd(ts)


def _clean_title(s):
    t = re.sub(r'[/\\:*?"<>|\x00-\x1f]', '_', str(s or '未命名会话'))
    t = re.sub(r'\s+', ' ', t).strip().strip('.')
    return (t or '未命名会话')[:MAX_TITLE]


def _render_md(cid, msgs, meta, period=''):
    title = _clean_title(meta.get('name') or meta.get('title') or '未命名会话')
    if period:
        title = '%s · %s' % (title, period)
    head = ['# ' + title, '',
            '> 会话 ID: %s ｜ 创建: %s ｜ 最后更新: %s ｜ 消息数: %d' % (
                cid, _fmt_ts(meta.get('create_time')), _fmt_ts(meta.get('update_time')), len(msgs)),
            '']
    body = []
    for m in sorted(msgs, key=lambda x: _as_int(x.get('index_in_conv'))):
        who = '我' if _as_int(m.get('user_type')) == 1 else '豆包'
        body += ['## %s（%s）' % (who, _fmt_ts(m.get('create_time'))), '',
                 _escape_headings(_messages_text(m)), '']
    return '\n'.join(head + body).rstrip() + '\n'


def _plan_blocks(cid, msgs, meta, st):
    """把会话切成稳定的 Markdown 文件块：小会话一份，大会话历史按月/3000 条，之后按天。"""
    total = len(msgs)
    title = _clean_title(meta.get('name') or meta.get('title') or '未命名会话')
    suffix = '[%s]' % cid[-6:]
    if total <= SINGLE_FILE_LIMIT:
        return [{'key': 'ALL', 'kind': 'all', 'period': '',
                 'name': '%s %s %s.md' % (_ymd(meta.get('create_time')), title, suffix),
                 'msgs': sorted(msgs, key=lambda x: _as_int(x.get('index_in_conv')))}]
    daily_from = _as_int(st.get('daily_from')) or int(time.time())
    blocks = []
    months = {}
    for m in msgs:
        ts = _as_int(m.get('create_time'))
        if not ts or ts < daily_from:
            months.setdefault(_month(ts), []).append(m)
    for M in sorted(months):
        arr = sorted(months[M], key=lambda x: _as_int(x.get('index_in_conv')))
        if len(arr) <= MONTH_CHUNK_LIMIT:
            blocks.append({'key': 'M:' + M, 'kind': 'month', 'period': M,
                           'name': '%s %s %s.md' % (M, title, suffix), 'msgs': arr})
        else:
            for k in range(0, len(arr), MONTH_CHUNK_SIZE):
                part = arr[k:k + MONTH_CHUNK_SIZE]
                label = '（第 %d/%d 部分）' % (k // MONTH_CHUNK_SIZE + 1,
                                                (len(arr) + MONTH_CHUNK_SIZE - 1) // MONTH_CHUNK_SIZE)
                blocks.append({'key': 'M:%s#%d' % (M, k // MONTH_CHUNK_SIZE + 1),
                               'kind': 'month_part', 'period': M + label,
                               'name': '%s-%02d %s %s.md' % (M, k // MONTH_CHUNK_SIZE + 1, title, suffix),
                               'msgs': part})
    days = {}
    for m in msgs:
        ts = _as_int(m.get('create_time'))
        if ts and ts >= daily_from:
            days.setdefault(_day(ts), []).append(m)
    for D in sorted(days):
        arr = sorted(days[D], key=lambda x: _as_int(x.get('index_in_conv')))
        blocks.append({'key': 'D:' + D, 'kind': 'day', 'period': D,
                       'name': '%s %s %s.md' % (D, title, suffix), 'msgs': arr})
    if not blocks:
        arr = sorted(msgs, key=lambda x: _as_int(x.get('index_in_conv')))
        blocks.append({'key': 'ALL', 'kind': 'all', 'period': '',
                       'name': '%s %s %s.md' % (_ymd(meta.get('create_time')), title, suffix),
                       'msgs': arr})
    return blocks


def _write_target(dest, name, text):
    """往目标目录写一个导出文件（原子写）。name 仅允许单层文件名。"""
    if os.path.basename(name) != name or not name.endswith('.md'):
        raise DoubaoError('导出文件名不合法')
    path = os.path.join(dest, name)
    try:
        if os.path.exists(path) and os.path.islink(path):
            raise DoubaoError('目标位置是一个符号链接，已拒绝覆盖：%s' % path)
        if os.path.isfile(path):
            try:
                with open(path, encoding='utf-8') as f:
                    if f.read() == text:
                        return False, path
            except OSError:
                pass
        _atomic_write_text(path, text, mode=0o644)
        return True, path
    except DoubaoError:
        raise
    except OSError as exc:
        raise DoubaoError('写入同步文件夹失败：%s（可能是磁盘已满或移动盘被拔掉）' % exc)


def _dir_writable(dest):
    try:
        if not os.path.isdir(dest):
            return False
        probe = os.path.join(dest, '.kb-doubao-write-test-%d' % os.getpid())
        with open(probe, 'w', encoding='utf-8') as f:
            f.write('ok')
        os.unlink(probe)
        return True
    except OSError:
        return False


# ────────────────────────── 同步一轮 ──────────────────────────
def _fetch_messages(api, cid, known_max, on_progress=None):
    """从最新往旧翻。已有缓存时只补新消息（翻到已知最大 index 为止）。"""
    anchor = _MAX_SAFE_INTEGER
    pages = 0
    got = []
    while pages < 6000:
        pages += 1
        msgs, has_more, nxt = api.messages_page(cid, anchor)
        if not msgs:
            break
        got.extend(_slim_message(m) for m in msgs)
        min_idx = min(_as_int(m.get('index_in_conv')) for m in msgs)
        if on_progress:
            try:
                on_progress(len(got), pages)
            except Exception:
                pass
        if known_max is not None and min_idx <= known_max:
            break
        if not has_more:
            break
        ni = _as_int(nxt, None)
        if ni is None or ni >= anchor or ni < 0:
            if min_idx >= anchor:
                break
            ni = min_idx - 1
        anchor = ni
        time.sleep(0.03)
    # 同一页可能重复出现边界消息：按 index 去重，保留较新的那份
    by_idx = {}
    for m in got:
        by_idx[_as_int(m.get('index_in_conv'))] = m
    return [by_idx[k] for k in sorted(by_idx)]


def _meta_sig(meta):
    recs = meta.get('messages') or []
    last = recs[-1] if recs else {}
    content = last.get('content')
    clen = len(content) if isinstance(content, str) else len(json.dumps(content, ensure_ascii=False) if content is not None else '')
    return '%s|%s|%s|%s|%s' % (
        meta.get('update_time') or '', meta.get('latest_index') or '',
        last.get('update_time') or '', clen, meta.get('name') or '')


def _sync_worker(trigger):
    global _PROGRESS, _SYNC_RUNNING
    started = time.time()
    progress = {'phase': 'starting', 'message': '准备同步…', 'conv_index': 0, 'conv_total': 0,
                'current': '', 'new_messages': 0, 'started_at': _now_text()}
    with _SYNC_GUARD:
        _PROGRESS = progress
    ok = False
    err = ''
    result = None
    st = _load_state()
    try:
        cfg = _load_config()
        sess = _read_session()
        if not sess:
            raise DoubaoAuthError('还没有登录豆包，请先点「登录豆包」扫码')
        dest = _target_dir(cfg)
        if not dest:
            raise DoubaoError('还没有选择同步到哪儿，请打开「同步设置」选择目标')
        if cfg['dest_mode'] == 'folder':
            if not os.path.isdir(dest):
                raise DoubaoError('同步文件夹不可用（可能已被移除或移动盘未连接）：%s' % dest)
        else:
            try:
                os.makedirs(dest, exist_ok=True)
            except OSError as exc:
                raise DoubaoError('无法创建知识中枢对话目录：%s' % exc)
        if not _dir_writable(dest):
            raise DoubaoError('同步目标当前不能写入（可能是移动盘被拔掉、没有权限或磁盘已满）')
        api = DoubaoAPI(sess.get('cookies') or {})
        progress.update(phase='listing', message='正在读取豆包会话列表…')
        ids = api.conversation_ids()
        progress['conv_total'] = len(ids)
        if not ids:
            progress.update(phase='done', message='豆包账号里没有会话')
        meta = api.metadata(ids) if ids else {}
        st.setdefault('convs', {})
        changed_files = 0
        added_messages = 0
        wrote_convs = 0
        now_ts = int(time.time())
        for idx, cid in enumerate(ids, 1):
            m = meta.get(cid) or {'conversation_id': cid, 'name': '未命名会话'}
            title = str(m.get('name') or m.get('title') or '未命名会话')
            progress.update(phase='messages', conv_index=idx, conv_total=len(ids),
                            current=title, message='正在同步：%s（%d/%d）' % (title, idx, len(ids)))
            prev = st['convs'].get(cid) or {}
            cache = _load_cache(cid)
            known_max = max((_as_int(x.get('index_in_conv')) for x in cache), default=None)
            sig = _meta_sig(m)
            target = _target_dir(cfg)
            skip = (bool(prev.get('meta_sig')) and prev.get('meta_sig') == sig
                    and prev.get('dest') == target and cache and prev.get('files'))
            if skip:
                # 文件被用户删掉/移动盘换了位置时重写；不重新联网抓消息。
                missing = False
                for fn in (prev.get('files') or {}):
                    if not os.path.isfile(os.path.join(dest, fn)):
                        missing = True
                        break
                if not missing:
                    continue
            new_raw = _fetch_messages(api, cid, known_max if cache else None,
                                      on_progress=lambda n, p: progress.update(
                                          message='正在同步：%s（第 %d 页，已取 %d 条）' % (title, p, n)))
            by_idx = {_as_int(x.get('index_in_conv')): x for x in cache}
            before = len(by_idx)
            for x in new_raw:
                by_idx[_as_int(x.get('index_in_conv'))] = x
            cache = [by_idx[k] for k in sorted(by_idx)]
            if cache:
                _save_cache(cid, cache)
            added = max(0, len(cache) - before)
            if not cache:
                # 空会话：保留一条状态，不产生空 Markdown。
                st['convs'][cid] = {'title': title, 'create_time': m.get('create_time'),
                                    'update_time': m.get('update_time'), 'meta_sig': sig,
                                    'dest': target, 'dest_mode': cfg['dest_mode'], 'files': {},
                                    'messages': 0, 'synced_at': _now_text(), 'daily_from': now_ts}
                _save_state(st)
                continue
            if not prev.get('daily_from'):
                prev['daily_from'] = now_ts
            prev['title'] = title
            prev['create_time'] = m.get('create_time')
            blocks = _plan_blocks(cid, cache, m, prev)
            files = {}
            for b in blocks:
                md = _render_md(cid, b['msgs'], m, b.get('period') or '')
                changed, path = _write_target(dest, b['name'], md)
                if changed:
                    changed_files += 1
                files[b['name']] = _sha256_text(md)
            old_files = set((prev.get('files') or {}))
            new_files = set(files)
            # 只有仍在同一个目标目录时才清理旧分块；换目标时绝不拿旧清单去删新目录里的文件。
            if prev.get('dest') == target:
                for old in old_files - new_files:
                    if os.path.basename(old) != old or not old.endswith('.md'):
                        continue
                    try:
                        op = os.path.join(dest, old)
                        if os.path.isfile(op):
                            os.unlink(op)
                    except OSError:
                        pass
            st['convs'][cid] = {'title': title, 'create_time': m.get('create_time'),
                                'update_time': m.get('update_time'), 'meta_sig': sig,
                                'dest': target, 'dest_mode': cfg['dest_mode'], 'files': files,
                                'messages': len(cache), 'synced_at': _now_text(),
                                'daily_from': prev.get('daily_from') or now_ts}
            _save_state(st)
            added_messages += added
            wrote_convs += 1
            progress['new_messages'] = added_messages
        archived_added = 0
        if cfg['dest_mode'] == 'kb':
            progress.update(phase='importing', message='正在写入知识中枢「对话记录」…')
            try:
                import conv_import_doubao as cidmod
                res = cidmod.run(verbose=False, root=dest) or {}
                archived_added = int(res.get('added') or 0)
            except Exception as exc:
                raise DoubaoError('导出文件已写好，但写入知识中枢对话记录失败：%s' % exc)
            _point_legacy_doubao_dir(dest)
        secs = round(time.time() - started, 1)
        last_run = {'at': _now_text(), 'ok': True, 'trigger': trigger, 'dest_mode': cfg['dest_mode'],
                    'dest': dest, 'conv_total': len(ids), 'convs_touched': wrote_convs,
                    'new_messages': added_messages, 'changed_files': changed_files,
                    'archived_added': archived_added, 'secs': secs, 'error': ''}
        st['last_run'] = last_run
        st['login_expired'] = False
        _save_state(st)
        progress.update(phase='done', message='同步完成：新增 %d 条消息' % added_messages)
        ok = True
        result = {'ok': True, 'msg': '同步完成：新增 %d 条消息，更新 %d 个文件（%.1f 秒）' % (
            added_messages, changed_files, secs), 'last_run': last_run}
    except DoubaoAuthError as exc:
        err = str(exc)
        _mark_login_expired()
    except DoubaoError as exc:
        err = str(exc)
    except Exception as exc:  # noqa: BLE001
        ru.log.exception('豆包同步失败')
        err = '同步失败：%s' % (str(exc)[:200] or type(exc).__name__)
    if not ok:
        secs = round(time.time() - started, 1)
        try:
            st = _load_state()
            st['last_run'] = {'at': _now_text(), 'ok': False, 'trigger': trigger,
                              'error': err or '同步失败', 'secs': secs,
                              'new_messages': 0, 'changed_files': 0}
            _save_state(st)
        except Exception:
            ru.log.exception('记录豆包同步失败状态出错')
        progress.update(phase='error', message=err or '同步失败')
        with _SYNC_GUARD:
            _PROGRESS = dict(progress)
            _SYNC_RUNNING = False
        return {'ok': False, 'error': err or '同步失败', 'msg': err or '同步失败'}
    with _SYNC_GUARD:
        _PROGRESS = None
        _SYNC_RUNNING = False
    return result or {'ok': True, 'msg': ''}


def sync_once(trigger='manual'):
    """阻塞式同步一轮；测试/命令行用。已有同步在跑时返回 busy，不叠加。"""
    global _SYNC_RUNNING
    with _SYNC_GUARD:
        if _SYNC_RUNNING:
            return {'ok': False, 'busy': True, 'error': '豆包同步正在进行，别重复点'}
        _SYNC_RUNNING = True
    return _sync_worker(trigger)


def start_sync(trigger='manual'):
    """后台开始同步一轮，立即返回。"""
    global _SYNC_RUNNING
    with _SYNC_GUARD:
        if _SYNC_RUNNING:
            return {'ok': True, 'running': True, 'busy': True, 'msg': '豆包同步正在进行，别重复点'}
        if not connected():
            return {'ok': False, 'error': '还没有登录豆包，请先点「登录豆包」扫码'}
        _SYNC_RUNNING = True
    t = threading.Thread(target=_sync_worker, args=(trigger,), name='doubao-sync', daemon=True)
    t.start()
    return {'ok': True, 'running': True, 'started': True, 'msg': '已开始同步豆包对话，进度会显示在这里'}


# ────────────────────────── 定时调度（仅应用运行期间） ──────────────────────────
def _parse_dt(text):
    try:
        return datetime.strptime(str(text), '%Y-%m-%d %H:%M:%S')
    except Exception:
        return None


def _scheduled_due(cfg, state, now_ts=None):
    """纯函数：按配置判断本轮是否到点。返回 (due, reason)。

    时间按本机时间；interval 从上次同步（或第一次看见该设置的时刻）起算；
    daily 在过了当天 HH:MM 且今天还没有同步过时触发。只负责“该不该跑”，不联网。
    """
    if cfg.get('schedule') not in ('interval', 'daily'):
        return False, '仅手动同步'
    now_ts = time.time() if now_ts is None else float(now_ts)
    now = datetime.fromtimestamp(now_ts)
    last = (state or {}).get('last_run') or {}
    last_dt = _parse_dt(last.get('at')) if isinstance(last, dict) else None
    if cfg.get('schedule') == 'interval':
        try:
            mins = max(1, min(1440, int(cfg.get('interval_min') or 30)))
        except (TypeError, ValueError):
            mins = 30
        if last_dt:
            return (now - last_dt >= timedelta(minutes=mins)), '每 %d 分钟' % mins
        anchor = (state or {}).get('sched_anchor')
        if not anchor:
            return False, '等待第一个 %d 分钟周期' % mins
        return (now_ts - float(anchor) >= mins * 60), '每 %d 分钟' % mins
    # daily
    try:
        hh, mm = [int(x) for x in str(cfg.get('daily_at') or '23:00').split(':')]
    except Exception:
        hh, mm = 23, 0
    target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if now < target:
        return False, '每天 %02d:%02d' % (hh, mm)
    if last_dt and last_dt.date() == now.date():
        return False, '今天已同步'
    return True, '每天 %02d:%02d' % (hh, mm)


def _scheduler_tick(now_ts=None):
    cfg = _load_config()
    if cfg.get('schedule') == 'manual' or not connected():
        return None
    state = _load_state()
    if cfg.get('schedule') == 'interval' and not state.get('last_run') and not state.get('sched_anchor'):
        state['sched_anchor'] = time.time() if now_ts is None else float(now_ts)
        _save_state(state)
    due, _why = _scheduled_due(cfg, state, now_ts)
    if not due:
        return None
    return start_sync('schedule')


def start_scheduler():
    """在 app 进程内起一个轻量线程，每 30 秒看一眼是否到点；不新开端口/进程。"""
    global _SCHED_THREAD
    if _SCHED_THREAD is not None and _SCHED_THREAD.is_alive():
        return False
    if os.environ.get('KB_DOUBAO_SCHEDULER', '1') in ('0', 'false', 'False'):
        return False

    def _loop():
        try:
            time.sleep(max(0.0, float(os.environ.get('KB_DOUBAO_SCHED_START_DELAY', '20'))))
            tick = max(5.0, float(os.environ.get('KB_DOUBAO_SCHED_TICK_SECONDS', '30')))
        except (TypeError, ValueError):
            time.sleep(20)
            tick = 30.0
        while True:
            try:
                _scheduler_tick()
            except Exception:
                ru.log.exception('豆包定时同步检查失败（下一轮继续）')
            time.sleep(tick)

    _SCHED_THREAD = threading.Thread(target=_loop, name='doubao-scheduler', daemon=True)
    _SCHED_THREAD.start()
    return True


# ────────────────────────── Flask 路由 ──────────────────────────
if _bp is not None:
    @_bp.route('/api/conv/sync/doubao/status')
    def api_doubao_status():
        try:
            return jsonify(public_status())
        except Exception as exc:
            ru.log.exception('读取豆包同步状态失败')
            return jsonify({'ok': False, 'error': str(exc)[:200]}), 500

    @_bp.route('/api/conv/sync/doubao/config', methods=['POST'])
    def api_doubao_config():
        try:
            ok, msg, cfg = configure(flask_request.get_json(silent=True) or {})
            if not ok:
                return jsonify({'ok': False, 'error': msg}), 400
            return jsonify({'ok': True, 'message': msg, 'config': cfg,
                            'target_dir': _target_dir(cfg), 'status': public_status()})
        except Exception as exc:
            ru.log.exception('保存豆包同步设置失败')
            return jsonify({'ok': False, 'error': '保存失败：%s' % str(exc)[:160]}), 500

    @_bp.route('/api/conv/sync/doubao/login/start', methods=['POST'])
    def api_doubao_login_start():
        try:
            r = start_login()
            return jsonify(r), (200 if r.get('ok') else 502)
        except Exception as exc:
            ru.log.exception('启动豆包登录失败')
            return jsonify({'ok': False, 'error': '启动登录失败：%s' % str(exc)[:160]}), 500

    @_bp.route('/api/conv/sync/doubao/login/status')
    def api_doubao_login_status():
        d = login_public()
        d['connected'] = connected()
        try:
            d['name'] = (_read_session() or {}).get('name') or d.get('name') or ''
        except Exception:
            pass
        return jsonify({'ok': True, **d})

    @_bp.route('/api/conv/sync/doubao/login/cancel', methods=['POST'])
    def api_doubao_login_cancel():
        return jsonify(cancel_login())

    @_bp.route('/api/conv/sync/doubao/login/import-browser', methods=['POST'])
    def api_doubao_login_import_browser():
        """macOS 桌面壳的官方豆包网页登录窗口回传 Cookie 时调用。

        只接受 doubao.com Cookie 的名称/值；不返回、不记录 Cookie/会话值。
        """
        try:
            j = flask_request.get_json(silent=True) or {}
            return jsonify(import_browser_login(j.get('cookies')))
        except ValueError as exc:
            return jsonify({'ok': False, 'error': str(exc)[:160]}), 400
        except Exception:
            ru.log.exception('保存豆包官方网页登录态失败')
            return jsonify({'ok': False, 'error': '保存豆包登录态失败，请重试'}), 500

    @_bp.route('/doubao-web-login')
    def doubao_web_login_help():
        return (
            '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>登录豆包</title>'
            '<body style="margin:0;background:#f8f6f2;color:#202d3a;font:15px/1.8 -apple-system,PingFang SC,sans-serif">'
            '<main style="max-width:560px;margin:12vh auto;padding:28px;background:#fff;border:1px solid #e5dfd4;border-radius:16px">'
            '<h1 style="font-size:20px;margin:0 0 12px">用豆包官方网页登录</h1>'
            '<p>这个入口需要 <b>macOS 版知识中枢</b> 的内置网页窗口：请回到应用里的「登录豆包」窗口，'
            '点「用豆包官方网页登录（可完成安全验证）」。登录完成后知识中枢会自动保存登录态并关闭该窗口。</p>'
            '<p>如果你是在浏览器里打开知识中枢，浏览器不允许知识中枢读取另一个网站（豆包）的登录状态；'
            '可以继续用当前窗口的扫码登录，遇到安全验证时请在手机抖音 App 里完成验证。</p>'
            '<p>知识中枢只保存登录态，不保存密码，也不会把登录信息发给其他人。</p>'
            '<a href="/?page=settings" style="display:inline-block;padding:9px 16px;border-radius:9px;background:#2f6f8f;color:#fff;text-decoration:none">返回知识中枢</a>'
            '</main></body></html>',
            200,
            {'Content-Type': 'text/html; charset=utf-8'},
        )

    @_bp.route('/api/conv/sync/doubao/logout', methods=['POST'])
    def api_doubao_logout():
        return jsonify(logout())

    @_bp.route('/api/conv/sync/doubao/now', methods=['POST'])
    def api_doubao_now():
        r = start_sync('manual')
        code = 200 if r.get('ok') else 400
        return jsonify(r), code


def register(app):
    if _bp is not None:
        app.register_blueprint(_bp)


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description='知识中枢 · 豆包同步')
    ap.add_argument('--once', action='store_true', help='阻塞同步一轮')
    ap.add_argument('--status', action='store_true', help='打印同步状态（不含登录 Cookie）')
    args = ap.parse_args()
    if args.status:
        print(json.dumps(public_status(), ensure_ascii=False, indent=2))
    elif args.once:
        print(json.dumps(sync_once('cli'), ensure_ascii=False, indent=2))
    else:
        ap.print_help()
