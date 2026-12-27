#!/usr/bin/env python3
"""多模型服务配置管理。

职责:
  * data/config/models.json 的读写(原子写 + 0600 权限)
  * API Key 安全存储: 优先 apiKeyRef(OpenClaw/环境变量), 本地 key 使用
    AES 之外的轻量加密(随机 nonce + SHA256 密钥流 + HMAC 完整性校验)
  * 对外输出永远脱敏(apiKeyMask = ••••••••)
  * 真实连通性测试: 用实际 key 请求 /models 或 /chat/completions

设计说明:
  - 不依赖第三方加密库, 加密密钥保存在 data/config/.models_secret(0600)。
  - 配置文件被单独 chmod 600, 即使磁盘被同机其他用户读取也受权限保护。
  - apiKeyRef 只允许指向项目根或 OpenClaw 目录, 防止任意文件读取。
"""
import os, sys, json, time, base64, hashlib, hmac, re, ssl
import urllib.request, urllib.error, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config
import rag_utils as ru

BASE = os.path.dirname(os.path.abspath(__file__))
# 与 config.LLM_CONFIG 共用同一个值：此前两处分别用「config, models.json」
# 和字符串 'config/models.json' 拼接，Windows 下会得到两个写法不同的路径；
# 若设置了 RAG_LLM_CONFIG，种子读取和 load()/save() 甚至会读写不同文件。
CFG = config.LLM_CONFIG
SECRET_FILE = os.path.join(config.DATA_DIR, 'config/.models_secret')
MASK = '••••••••'
TEST_TIMEOUT = int(os.environ.get('RAG_MODEL_TEST_TIMEOUT', '15'))
MAX_KEY_LEN = 600

# apiKeyRef 允许读取的根目录(只读, 不回显内容)
# 2026-12-06 移除 OpenClaw 后只允许项目目录，避免依赖已删除的外部路径。
_ALLOWED_REF_ROOTS = [os.path.realpath(BASE)]

PRESETS = {
    'deepseek': {
        'name': 'DeepSeek', 'type': 'deepseek',
        'baseUrl': 'https://api.deepseek.com',
        'models': ['deepseek-flash', 'deepseek-v4-pro'],
        'apiKeyHint': 'sk-...',
        'help': 'OpenAI 兼容接口, 支持 /models 与 /chat/completions',
    },
    'openai': {
        'name': 'OpenAI', 'type': 'openai',
        'baseUrl': 'https://api.openai.com/v1',
        'models': ['gpt-4o-mini', 'gpt-4o', 'gpt-4.1-mini'],
        'apiKeyHint': 'sk-...',
        'help': 'OpenAI 官方接口',
    },
    'google': {
        'name': 'Google Gemini', 'type': 'google',
        'baseUrl': 'https://generativelanguage.googleapis.com/v1beta',
        'models': ['gemini-2.0-flash', 'gemini-1.5-pro'],
        'apiKeyHint': 'AIza...',
        'help': 'Google Generative Language API',
    },
    'custom': {
        'name': '自定义服务', 'type': 'custom',
        'baseUrl': '',
        'models': [],
        'apiKeyHint': '',
        'help': '任何 OpenAI 兼容接口(如 vLLM/Ollama/OneAPI)',
    },
}


# --------------------------------------------------------------------------
# 加密 / 密钥引用
# --------------------------------------------------------------------------
def _chmod600(path):
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _secret():
    """读取/创建本机加密密钥(0600)。"""
    try:
        with open(SECRET_FILE, 'r', encoding='utf-8') as f:
            raw = f.read().strip()
        if len(raw) >= 32:
            return bytes.fromhex(raw)
    except (OSError, ValueError):
        pass
    os.makedirs(os.path.dirname(SECRET_FILE), exist_ok=True)
    sec = os.urandom(32)
    fd = os.open(SECRET_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(sec.hex())
    _chmod600(SECRET_FILE)
    return sec


def _keystream(sec, nonce, n):
    out = bytearray()
    counter = 0
    while len(out) < n:
        out += hashlib.sha256(sec + nonce + counter.to_bytes(8, 'big')).digest()
        counter += 1
    return bytes(out[:n])


def encrypt_key(plain):
    if not plain:
        return ''
    nonce = os.urandom(16)
    data = str(plain).encode('utf-8')
    ks = _keystream(_secret(), nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    tag = hmac.new(_secret(), nonce + ct, hashlib.sha256).digest()[:16]
    return 'enc:v1:' + base64.urlsafe_b64encode(nonce + tag + ct).decode('ascii')


def decrypt_key(token):
    if not token:
        return ''
    if not str(token).startswith('enc:v1:'):
        return str(token)  # 兼容手工写入的明文, load() 会迁移
    try:
        raw = base64.urlsafe_b64decode(str(token)[7:].encode('ascii'))
        nonce, tag, ct = raw[:16], raw[16:32], raw[32:]
        want = hmac.new(_secret(), nonce + ct, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(tag, want):
            return ''
        ks = _keystream(_secret(), nonce, len(ct))
        return bytes(a ^ b for a, b in zip(ct, ks)).decode('utf-8')
    except Exception:
        return ''


def _resolve_ref(ref):
    """解析 file:path#a.b.c / env:VAR 形式的密钥引用。"""
    ref = str(ref or '').strip()
    if not ref:
        return ''
    if ref.startswith('env:'):
        return os.environ.get(ref[4:].strip(), '')
    if not ref.startswith('file:'):
        raise ValueError('apiKeyRef 仅支持 file: 或 env: 前缀')
    rest = ref[5:]
    if '#' in rest:
        path, pointer = rest.rsplit('#', 1)
    else:
        path, pointer = rest, ''
    path = path.strip()
    if not os.path.isabs(path):
        path = os.path.abspath(os.path.join(BASE, path))
    real = os.path.realpath(path)
    if not any(real == r or real.startswith(r + os.sep) for r in _ALLOWED_REF_ROOTS):
        raise ValueError('apiKeyRef 路径越界(仅允许项目目录/OpenClaw 目录)')
    if not os.path.isfile(real):
        raise ValueError('apiKeyRef 指向的文件不存在')
    if not pointer:
        with open(real, 'r', encoding='utf-8', errors='replace') as f:
            return f.read().strip()[:MAX_KEY_LEN]
    d = ru.read_json(real, None)
    cur = d
    for part in pointer.split('.'):
        if not isinstance(cur, dict) or part not in cur:
            raise ValueError(f'apiKeyRef 路径不存在: {pointer}')
        cur = cur[part]
    return str(cur or '').strip()[:MAX_KEY_LEN]


def _key_info(p):
    """返回 (key, source, error)。source: local / ref / env / None。"""
    enc = p.get('apiKeyEnc') or p.get('apiKey')
    if enc:
        k = decrypt_key(enc)
        if k:
            return k, 'local', None
        return '', None, '本地密钥解密失败(密钥文件可能已更换)'
    ref = str(p.get('apiKeyRef') or '').strip()
    if ref:
        try:
            k = _resolve_ref(ref)
        except Exception as e:
            return '', None, str(e)[:160]
        if not k:
            return '', 'ref', 'apiKeyRef 解析结果为空'
        return k, ('env' if ref.startswith('env:') else 'ref'), None
    return '', None, None


def _mask_error(err, key):
    s = str(err or '')
    if key:
        s = s.replace(key, '***')
    return s[:300]


def _display_path(path):
    """展示用相对路径；Windows 跨盘符时退回绝对路径，不能抛异常。"""
    try:
        return os.path.relpath(path, BASE)
    except ValueError:
        return path


# --------------------------------------------------------------------------
# 默认配置 / 读写
# --------------------------------------------------------------------------
def _seed_deepseek():
    ref, models = '', ['deepseek-flash']
    try:
        d = ru.read_json(config.LLM_CONFIG, None) or {}
        p = d['models']['providers']['deepseek']
        if p.get('apiKey'):
            rel = _display_path(config.LLM_CONFIG)
            ref = f'file:{rel}#models.providers.deepseek.apiKey'
        ms = p.get('models') or []
        ids = [m.get('id') for m in ms if isinstance(m, dict) and m.get('id')]
        if ids:
            models = ids
        if p.get('baseUrl'):
            base = p['baseUrl']
        else:
            base = 'https://api.deepseek.com'
    except Exception:
        base = 'https://api.deepseek.com'
    return {
        'name': 'DeepSeek', 'type': 'deepseek', 'enabled': True,
        'baseUrl': base, 'apiKeyRef': ref, 'models': models,
        'lastTested': None, 'testResult': None, 'latency_ms': None,
        'testedModels': [],
    }


def default_config():
    return {'version': 1, 'providers': {'deepseek': _seed_deepseek()}}


def _normalize(p):
    """迁移旧格式并确保字段齐全, 返回是否需要回写。"""
    changed = False
    if 'providers' not in p or not isinstance(p.get('providers'), dict):
        p['providers'] = {}
        changed = True
    for pid, prov in list(p['providers'].items()):
        if not isinstance(prov, dict):
            p['providers'].pop(pid, None)
            changed = True
            continue
        # 旧版明文 apiKey -> 加密存储
        if prov.get('apiKey') and not prov.get('apiKeyEnc'):
            prov['apiKeyEnc'] = encrypt_key(prov.pop('apiKey'))
            changed = True
        elif 'apiKey' in prov:
            prov.pop('apiKey', None)
            changed = True
        prov.setdefault('name', PRESETS.get(prov.get('type', ''), {}).get('name', pid))
        prov.setdefault('type', pid if pid in PRESETS else 'custom')
        prov.setdefault('enabled', True)
        prov.setdefault('baseUrl', '')
        prov.setdefault('apiKeyRef', '')
        prov.setdefault('models', [])
    return changed


def load():
    d = ru.read_json(CFG, None)
    if not isinstance(d, dict):
        # 文件存在但损坏时先备份, 避免静默覆盖用户配置
        if os.path.exists(CFG):
            try:
                os.replace(CFG, CFG + '.corrupt.' + time.strftime('%Y%m%d%H%M%S'))
            except OSError:
                pass
        d = default_config()
        save(d, _touch=False)
        return d
    if _normalize(d):
        save(d, _touch=False)
    _chmod600(CFG)
    return d


def save(d, _touch=True):
    if not isinstance(d, dict):
        raise ValueError('模型配置必须是对象')
    if _touch:
        d['updatedAt'] = time.strftime('%Y-%m-%d %H:%M:%S')
    ru.write_json(CFG, d, indent=2)
    _chmod600(CFG)
    return d


# --------------------------------------------------------------------------
# 对外视图
# --------------------------------------------------------------------------
def _status(prov):
    if not prov.get('enabled', True):
        return 'disabled'
    key, _src, err = _key_info(prov)
    if err and not key:
        return 'failed'
    if not key:
        return 'unconfigured'
    tr = str(prov.get('testResult') or '')
    if tr == 'ok':
        return 'connected'
    if tr == 'error':
        return 'failed'
    return 'untested'


def public_provider(pid, p):
    key, source, err = _key_info(p)
    return {
        'id': pid,
        'name': p.get('name') or pid,
        'type': p.get('type') or 'custom',
        'enabled': bool(p.get('enabled', True)),
        'baseUrl': p.get('baseUrl') or '',
        'models': list(p.get('models') or [])[:50],
        'apiKeyRef': p.get('apiKeyRef') or '',
        'apiKeySet': bool(key),
        'apiKeyMask': MASK if key else '',
        'apiKeySource': source,
        'apiKeySourceLabel': {'local': '本地加密存储', 'ref': 'OpenClaw 配置引用',
                              'env': '环境变量'}.get(source, '未配置'),
        'lastTested': p.get('lastTested'),
        'testResult': p.get('testResult'),
        'latency_ms': p.get('latency_ms'),
        'testedModels': list(p.get('testedModels') or [])[:50],
        'testError': _mask_error(p.get('testError'), key) if p.get('testError') else '',
        'keyError': _mask_error(err, key) if err else '',
        'status': _status(p),
    }


def active_provider(model=None):
    """按 ai.model 命中启用的服务商; 否则取第一个启用的。"""
    try:
        import config_manager as cm
        target = model or cm.get('ai.model', 'deepseek-flash')
    except Exception:
        target = model or 'deepseek-flash'
    d = load()
    enabled = [(pid, p) for pid, p in d.get('providers', {}).items()
               if isinstance(p, dict) and p.get('enabled', True)]
    for pid, p in enabled:
        if target in (p.get('models') or []):
            return pid, p
    if enabled:
        return enabled[0]
    return None, None


def list_providers():
    d = load()
    rows = [public_provider(pid, p) for pid, p in d.get('providers', {}).items()]
    rows.sort(key=lambda x: (not x['enabled'], x['name'].lower()))
    apid, _ = active_provider()
    return {
        'providers': rows,
        'active': apid,
        'presets': PRESETS,
        'configFile': _display_path(CFG),
        'savedAt': d.get('updatedAt'),
    }


def credentials(model=None, provider_id=None):
    """给 LLM 客户端使用: 返回解析后的凭据(含明文 key, 仅进程内使用)。"""
    d = load()
    p = None
    pid = provider_id
    if provider_id:
        p = d.get('providers', {}).get(provider_id)
    if p is None:
        pid, p = active_provider(model)
    if not p:
        return None
    key, _src, err = _key_info(p)
    if not key:
        return None
    models = list(p.get('models') or [])
    return {
        'id': pid,
        'name': p.get('name') or pid,
        'type': (p.get('type') or 'custom').lower(),
        'baseUrl': (p.get('baseUrl') or '').rstrip('/'),
        'apiKey': key,
        'model': model or (models[0] if models else ''),
        'models': models,
    }


# --------------------------------------------------------------------------
# 校验 / 增删改
# --------------------------------------------------------------------------
_ID_RE = re.compile(r'[^a-z0-9_-]+')


def _norm_id(raw, fallback='custom'):
    s = _ID_RE.sub('-', str(raw or '').strip().lower()).strip('-_')
    s = s[:40]
    return s or (fallback + '-' + str(int(time.time()))[-5:])


def _validate_base_url(v):
    v = str(v or '').strip()
    if not v:
        return ''
    if len(v) > 300:
        raise ValueError('baseUrl 过长(最多 300 字符)')
    if any(ch in v for ch in ' \t\r\n'):
        raise ValueError('baseUrl 不能包含空白字符')
    u = urllib.parse.urlparse(v)
    if u.scheme not in ('http', 'https') or not u.netloc:
        raise ValueError('baseUrl 必须是 http(s) 地址')
    v = v.rstrip('/')
    for suffix in ('/chat/completions', '/models'):
        if v.endswith(suffix):
            v = v[:-len(suffix)].rstrip('/')
            break
    return v


def _validate_models(v):
    if v is None:
        return None
    if isinstance(v, str):
        v = [x.strip() for x in re.split(r'[,，\n]+', v) if x.strip()]
    if not isinstance(v, list):
        raise ValueError('models 必须是字符串数组')
    out, seen = [], set()
    for m in v:
        if not isinstance(m, str):
            raise ValueError('models 中的每一项必须是字符串')
        m = m.strip()
        if not m:
            continue
        if len(m) > 80:
            raise ValueError('模型名过长(最多 80 字符)')
        if m not in seen:
            seen.add(m)
            out.append(m)
    if len(out) > 50:
        raise ValueError('模型数量过多(最多 50 个)')
    return out


def _validate_ref(v):
    v = str(v or '').strip()
    if not v:
        return ''
    if len(v) > 400:
        raise ValueError('apiKeyRef 过长')
    _resolve_ref(v)  # 不抛错才允许保存
    return v


def upsert(payload):
    if not isinstance(payload, dict):
        raise ValueError('请求体必须是 JSON 对象')
    d = load()
    providers = d.setdefault('providers', {})
    pid = _norm_id(payload.get('id') or payload.get('type') or payload.get('name'), 'custom')
    cur = providers.get(pid)
    if cur is None:
        if not payload.get('baseUrl') and not payload.get('apiKey') and not payload.get('apiKeyRef'):
            # 新建时允许先建空壳, 但类型必须合法
            pass
        cur = {'name': payload.get('name') or PRESETS.get(payload.get('type', ''), {}).get('name') or pid,
               'type': payload.get('type') or (pid if pid in PRESETS else 'custom'),
               'enabled': True, 'baseUrl': '', 'apiKeyRef': '', 'models': [],
               'lastTested': None, 'testResult': None, 'latency_ms': None,
               'testedModels': []}
    if 'name' in payload:
        name = str(payload.get('name') or '').strip()
        if not name or len(name) > 60:
            raise ValueError('名称不能为空且最多 60 字符')
        cur['name'] = name
    if 'type' in payload:
        t = str(payload.get('type') or '').strip().lower()
        if t not in PRESETS:
            raise ValueError('未知服务商类型')
        cur['type'] = t
    if 'baseUrl' in payload:
        cur['baseUrl'] = _validate_base_url(payload.get('baseUrl'))
    if 'models' in payload:
        cur['models'] = _validate_models(payload.get('models')) or []
    if 'enabled' in payload:
        if not isinstance(payload.get('enabled'), bool):
            raise ValueError('enabled 必须是布尔值')
        cur['enabled'] = payload['enabled']

    # 密钥三选一: 明文 apiKey / apiKeyRef / clearKey
    if payload.get('clearKey'):
        cur.pop('apiKeyEnc', None)
        cur.pop('apiKey', None)
        cur['apiKeyRef'] = ''
        cur['testResult'] = None
        cur['lastTested'] = None
        cur['testedModels'] = []
        cur['testError'] = ''
    elif 'apiKey' in payload and str(payload.get('apiKey') or '').strip() not in ('', MASK):
        key = str(payload.get('apiKey')).strip()
        if len(key) > MAX_KEY_LEN:
            raise ValueError('API Key 过长')
        if any(ch in key for ch in '\r\n\x00'):
            raise ValueError('API Key 含非法字符')
        cur['apiKeyEnc'] = encrypt_key(key)
        cur['apiKeyRef'] = ''
        cur['testResult'] = None
        cur['lastTested'] = None
        cur['testedModels'] = []
        cur['testError'] = ''
    elif 'apiKeyRef' in payload:
        ref = _validate_ref(payload.get('apiKeyRef'))
        cur['apiKeyRef'] = ref
        if ref:
            cur.pop('apiKeyEnc', None)
            cur.pop('apiKey', None)
            cur['testResult'] = None
            cur['lastTested'] = None
            cur['testedModels'] = []
            cur['testError'] = ''
    providers[pid] = cur
    save(d)
    return public_provider(pid, cur)


def delete(pid):
    d = load()
    pid = str(pid or '')
    if pid not in d.get('providers', {}):
        raise KeyError(pid)
    d['providers'].pop(pid)
    save(d)
    return True


# --------------------------------------------------------------------------
# 真实连通性测试
# --------------------------------------------------------------------------
def _http(url, headers=None, body=None, method=None, timeout=None):
    data = None
    h = dict(headers or {})
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        h.setdefault('Content-Type', 'application/json')
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout or TEST_TIMEOUT, context=ctx) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        try:
            raw = e.read()
        except Exception:
            raw = b''
        return e.code, raw


def _json_or_text(raw):
    try:
        return json.loads(raw.decode('utf-8', 'replace'))
    except Exception:
        return None


def _extract_models(obj):
    out = []
    if isinstance(obj, dict):
        arr = obj.get('data')
        if not isinstance(arr, list):
            arr = obj.get('models') or []
        if isinstance(arr, list):
            for m in arr:
                if isinstance(m, str):
                    mid = m
                elif isinstance(m, dict):
                    mid = m.get('id') or m.get('name') or m.get('model') or ''
                else:
                    continue
                mid = str(mid).replace('models/', '').strip()
                if mid and mid not in out:
                    out.append(mid)
    return out[:50]


def _err_text(raw):
    s = raw.decode('utf-8', 'replace') if isinstance(raw, (bytes, bytearray)) else str(raw)
    d = _json_or_text(s.encode('utf-8', 'replace') if isinstance(s, str) else raw)
    if isinstance(d, dict):
        e = d.get('error')
        if isinstance(e, dict):
            return str(e.get('message') or e.get('code') or e)[:240]
        if e:
            return str(e)[:240]
        if d.get('message'):
            return str(d['message'])[:240]
    return s.strip()[:240] or '未知错误'


def test_provider(payload):
    """用给定/已存 key 真实请求一次服务商 API。

    payload: {id?, baseUrl?, apiKey?, apiKeyRef?, models?, model?, type?}
    返回: {ok:True, connected:bool, latency_ms, models, error?, ...}
    """
    if not isinstance(payload, dict):
        raise ValueError('请求体必须是 JSON 对象')
    d = load()
    pid = _norm_id(payload.get('id'), '') if payload.get('id') else ''
    stored = d.get('providers', {}).get(pid) if pid else None
    base = payload.get('baseUrl')
    if base is None and stored:
        base = stored.get('baseUrl')
    base = _validate_base_url(base or '')
    typ = str(payload.get('type') or (stored or {}).get('type') or 'custom').lower()
    models = _validate_models(payload.get('models'))
    if models is None:
        models = list((stored or {}).get('models') or [])
    model = str(payload.get('model') or '').strip()
    if not model:
        model = models[0] if models else (
            'deepseek-flash' if typ == 'deepseek'
            else 'gpt-4o-mini' if typ == 'openai'
            else 'gemini-2.0-flash' if typ == 'google' else '')

    key = str(payload.get('apiKey') or '').strip()
    if key in ('', MASK):
        key = ''
    source = 'input' if key else None
    if not key and stored:
        key, source, _ = _key_info(stored)
    ref = str(payload.get('apiKeyRef') or '').strip()
    if not key and ref:
        try:
            key = _resolve_ref(ref)
            source = 'ref'
        except Exception as e:
            return {'ok': True, 'connected': False, 'status': 'unconfigured',
                    'error': _mask_error(e, key), 'latency_ms': 0,
                    'models': models, 'testedAt': time.strftime('%Y-%m-%d %H:%M:%S')}
    if not key:
        return {'ok': True, 'connected': False, 'status': 'unconfigured',
                'error': '未配置 API Key', 'latency_ms': 0, 'models': models,
                'testedAt': time.strftime('%Y-%m-%d %H:%M:%S')}
    if not base:
        raise ValueError('baseUrl 不能为空')

    t0 = time.time()
    connected = False
    available = []
    err = ''
    status = 'failed'
    try:
        if typ == 'google':
            url = base.rstrip('/') + '/models?' + urllib.parse.urlencode({'key': key})
            code, raw = _http(url, timeout=TEST_TIMEOUT)
            if code == 200:
                available = _extract_models(_json_or_text(raw))
                connected = True
                status = 'connected'
                if not available and models:
                    available = models
            else:
                err = f'HTTP {code}: {_err_text(raw)}'
                if code in (400, 401, 403):
                    raise RuntimeError(err)
                # 回退到 generateContent 验证
                if model:
                    gurl = (base.rstrip('/') + f'/models/{urllib.parse.quote(model)}:generateContent?'
                            + urllib.parse.urlencode({'key': key}))
                    gbody = {'contents': [{'role': 'user', 'parts': [{'text': 'ping'}]}],
                             'generationConfig': {'maxOutputTokens': 1, 'temperature': 0}}
                    gc, graw = _http(gurl, body=gbody, timeout=TEST_TIMEOUT)
                    if gc == 200:
                        connected, status = True, 'connected'
                        available = models or [model]
                    else:
                        err = f'HTTP {gc}: {_err_text(graw)}'
        else:
            # OpenAI 兼容: 先 GET /models, 失败再 POST /chat/completions
            url = base.rstrip('/') + '/models'
            code, raw = _http(url, headers={'Authorization': 'Bearer ' + key},
                              timeout=TEST_TIMEOUT)
            if code == 200:
                available = _extract_models(_json_or_text(raw))
                connected, status = True, 'connected'
                for m in models:
                    if m not in available:
                        available.append(m)
                available = available[:50]
            else:
                err = f'HTTP {code}: {_err_text(raw)}'
                if code in (401, 403):
                    raise RuntimeError(err)
                if model:
                    curl = base.rstrip('/') + '/chat/completions'
                    body = {'model': model,
                            'messages': [{'role': 'user', 'content': 'ping'}],
                            'max_tokens': 1, 'stream': False}
                    cc, craw = _http(curl, headers={'Authorization': 'Bearer ' + key},
                                     body=body, timeout=TEST_TIMEOUT)
                    if cc == 200:
                        connected, status = True, 'connected'
                        available = models or [model]
                    else:
                        err = f'HTTP {cc}: {_err_text(craw)}'
    except Exception as e:
        err = _mask_error(e, key)
        connected, status = False, 'failed'

    latency = round((time.time() - t0) * 1000)
    now = time.strftime('%Y-%m-%d %H:%M:%S')
    out = {
        'ok': True, 'connected': connected, 'status': status,
        'latency_ms': latency, 'models': available[:50],
        'model': model, 'baseUrl': base, 'provider': pid or typ,
        'error': '' if connected else _mask_error(err or '连接失败', key),
        'testedAt': now,
    }

    # 已保存的服务商且本次没有临时覆盖参数时, 落盘测试结果
    transient = any(k in payload for k in ('baseUrl', 'apiKey', 'apiKeyRef', 'models', 'type'))
    if stored is not None and (not transient or payload.get('persist') is True):
        stored['lastTested'] = now
        stored['testResult'] = 'ok' if connected else 'error'
        stored['latency_ms'] = latency
        stored['testedModels'] = available[:50]
        stored['testError'] = '' if connected else out['error']
        save(d)
    return out


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'list':
        print(json.dumps(list_providers(), ensure_ascii=False, indent=2))
    elif len(sys.argv) > 1 and sys.argv[1] == 'test':
        pid = sys.argv[2] if len(sys.argv) > 2 else ''
        print(json.dumps(test_provider({'id': pid}), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(load(), ensure_ascii=False, indent=2))
