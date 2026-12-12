#!/usr/bin/env python3
"""LLM 调用封装: 支持多服务商(DeepSeek/OpenAI/Google/自定义)。

凭据解析优先级:
  1. data/config/models.json 中启用的服务商(按 ai.model 命中 models 列表)
  2. 回退到 OpenClaw 的 openclaw.json(models.providers.deepseek)
"""
import os, sys, json, time, urllib.request, urllib.error, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config
import rag_utils as ru

CFG = config.LLM_CONFIG
TIMEOUT = int(os.environ.get('RAG_LLM_TIMEOUT', '180'))
# 空回复时把 max_tokens 翻倍的硬上限：推理模型偶尔把整份预算花在思维链上，
# 翻倍一次通常就够；再高只是白烧 token（2026-12-12 实测 4000→8000 即出正文）。
_TOKEN_CAP = int(os.environ.get('RAG_LLM_TOKEN_CAP', '16000'))
# 推理模型的「起步预算记忆」：翻倍成功过一次，就说明这个模型的思维链确实要这么多，
# 下次同类调用直接从那个预算起步，别再白烧一轮。
# 2026-12-12 审计：一天 159 次「4000 空回复 → 8000 重试」，每次白等一次往返。
# 只对「像生成任务」的调用生效（max_tokens >= _HINT_MIN_TOKENS），
# 免得把「只回复 OK」这种小调用也抬到 8000。
_HINT_MIN_TOKENS = int(os.environ.get('RAG_LLM_HINT_MIN', '2000'))
_BUDGET_HINT = 0

# LLM 端点的代理策略。默认「绕过系统代理」：NAS 上常见全局 HTTP_PROXY 只为跑别的
# 服务，而它往往一挡就是 403 Tunnel forbidden，把模型调用一起打挂。
# 需要走代理时设 RAG_LLM_PROXY=http://host:port。
_LLM_PROXY = os.environ.get('RAG_LLM_PROXY', '').strip()
_opener = None


def _get_opener():
    global _opener
    if _opener is None:
        if _LLM_PROXY:
            handler = urllib.request.ProxyHandler({'http': _LLM_PROXY, 'https': _LLM_PROXY})
        else:
            handler = urllib.request.ProxyHandler({})
        _opener = urllib.request.build_opener(handler)
    return _opener


def _urlopen(req, timeout=None):
    return _get_opener().open(req, timeout=timeout or TIMEOUT)



def _openclaw_provider(model=None):
    d = ru.read_json(CFG, None)
    if not isinstance(d, dict):
        raise RuntimeError(f'无法读取 LLM 配置: {CFG}')
    try:
        p = d['models']['providers']['deepseek']
    except (KeyError, TypeError):
        raise RuntimeError('LLM 配置缺少 models.providers.deepseek')
    base = p.get('baseUrl') or 'https://api.deepseek.com'
    key = p.get('apiKey') or os.environ.get('DEEPSEEK_API_KEY', '')
    if not key:
        raise RuntimeError('未配置 DeepSeek apiKey')
    return {'id': 'deepseek', 'name': 'DeepSeek', 'type': 'deepseek',
            'baseUrl': base.rstrip('/'), 'apiKey': key,
            'model': model or 'deepseek-v4-flash', 'models': []}


def _provider(model=None):
    """返回当前生效服务商(含明文 key, 仅进程内使用)。

    models.json 一旦存在服务商配置, 就以它为准:
      - 有启用且可用的服务商 -> 使用它
      - 全部禁用/未配置 key -> 明确报错, 不回退到 OpenClaw(否则禁用不生效)
    只有在完全没有 models.json 服务商配置时才回退 OpenClaw。
    """
    try:
        import model_manager as mm
        conf = mm.load()
        if conf.get('providers'):
            p = mm.credentials(model=model)
            if p and p.get('apiKey') and p.get('baseUrl'):
                return p
            raise RuntimeError('没有启用且已配置 API Key 的模型服务，请在系统设置 → 模型服务中启用')
    except RuntimeError:
        raise
    except Exception as e:
        ru.log.warning('读取 models.json 失败, 回退 OpenClaw 配置: %s', e)
    return _openclaw_provider(model)


def _cfg():
    """兼容旧接口: 返回 (baseUrl, apiKey)。"""
    p = _provider()
    return p['baseUrl'], p['apiKey']


def _decode_http_error(e):
    body = ''
    try:
        body = e.read().decode('utf-8', 'replace')[:300]
    except Exception:
        pass
    return body


def _chat_openai(p, messages, model, temperature, max_tokens, retries, extra=None):
    global _BUDGET_HINT
    base, key = p['baseUrl'], p['apiKey']
    body = {
        'model': model or p.get('model'),
        'messages': messages,
        'temperature': temperature,
        'max_tokens': max_tokens,
    }
    if extra:
        body.update(extra)
    last_err = None
    cur_max = int(max_tokens or 0)
    if _BUDGET_HINT and cur_max >= _HINT_MIN_TOKENS and cur_max < _BUDGET_HINT:
        cur_max = min(_BUDGET_HINT, _TOKEN_CAP)
    for attempt in range(max(1, retries)):
        if cur_max:
            body['max_tokens'] = cur_max
        payload = json.dumps(body).encode()
        try:
            req = urllib.request.Request(
                base.rstrip('/') + '/chat/completions',
                data=payload,
                headers={'Content-Type': 'application/json',
                         'Authorization': f'Bearer {key}'})
            with _urlopen(req, timeout=TIMEOUT) as r:
                d = json.loads(r.read())
            ch = (d.get('choices') or [{}])[0] or {}
            content = ((ch.get('message') or {}).get('content') or '')
            if content.strip():
                # 这次是（可能在加预算之后）真出了正文：记住这个预算当下次的起点。
                if cur_max >= _HINT_MIN_TOKENS:
                    _BUDGET_HINT = max(_BUDGET_HINT, cur_max)
                return content
            # 空 content 不能当成功返回（2026-12-12 实测：知识页补页连续 357 次「解析失败」）。
            # 原因只有一个：推理模型把 max_tokens 全花在思维链上，finish_reason=length、
            # completion_tokens 全算在 reasoning_tokens 里，正文一个字都没有。
            # 这种回复重发同样的请求没有意义，唯一有效的动作是把预算翻倍再要一次。
            finish = ch.get('finish_reason') or ''
            usage = d.get('usage') or {}
            reasoning = (usage.get('completion_tokens_details') or {}).get('reasoning_tokens')
            last_err = (f'空回复（finish_reason={finish or "?"}, max_tokens={cur_max},'
                        f' reasoning_tokens={reasoning}）')
            if finish == 'length' and 0 < cur_max < _TOKEN_CAP:
                cur_max = min(cur_max * 2, _TOKEN_CAP)
                if cur_max >= _HINT_MIN_TOKENS:
                    _BUDGET_HINT = max(_BUDGET_HINT, cur_max)
                ru.log.warning('LLM 空回复：思维链吃满 %s tokens，预算翻到 %s 重试',
                               body.get('max_tokens'), cur_max)
                continue
        except urllib.error.HTTPError as e:
            last_err = f'HTTP {e.code} {_decode_http_error(e)}'
            if e.code in (400, 401, 403, 404):
                break
        except Exception as e:
            last_err = e
        if attempt + 1 < retries:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f'LLM call failed: {last_err}')


def _chat_google(p, messages, model, temperature, max_tokens, retries):
    base, key = p['baseUrl'], p['apiKey']
    model = model or p.get('model') or 'gemini-2.0-flash'
    system_parts, contents = [], []
    for m in messages or []:
        role = m.get('role')
        text = str(m.get('content') or '')
        if role == 'system':
            system_parts.append(text)
            continue
        contents.append({'role': 'model' if role == 'assistant' else 'user',
                         'parts': [{'text': text}]})
    if not contents:
        contents = [{'role': 'user', 'parts': [{'text': 'ping'}]}]
    body = {'contents': contents,
            'generationConfig': {'temperature': temperature,
                                 'maxOutputTokens': max_tokens}}
    if system_parts:
        body['systemInstruction'] = {'parts': [{'text': '\n'.join(system_parts)}]}
    url = (base.rstrip('/') + f'/models/{urllib.parse.quote(model)}:generateContent?'
           + urllib.parse.urlencode({'key': key}))
    payload = json.dumps(body).encode()
    last_err = None
    for attempt in range(max(1, retries)):
        try:
            req = urllib.request.Request(url, data=payload,
                                         headers={'Content-Type': 'application/json'})
            with _urlopen(req, timeout=TIMEOUT) as r:
                d = json.loads(r.read())
            parts = (d.get('candidates') or [{}])[0].get('content', {}).get('parts') or []
            return ''.join(str(x.get('text') or '') for x in parts)
        except urllib.error.HTTPError as e:
            last_err = f'HTTP {e.code} {_decode_http_error(e)}'
            if e.code in (400, 401, 403, 404):
                break
        except Exception as e:
            last_err = e
        if attempt + 1 < retries:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f'LLM call failed: {last_err}')


def chat(messages, model=None, temperature=0.1, max_tokens=4000, retries=3, extra=None):
    p = _provider(model)
    model = model or p.get('model')
    if (p.get('type') or '').lower() == 'google':
        return _chat_google(p, messages, model, temperature, max_tokens, retries)
    return _chat_openai(p, messages, model, temperature, max_tokens, retries, extra)


# --- 工具调用与流式（供 agent/runtime.py 使用） ---------------------------

def _openai_request(base, key, body, timeout=None):
    payload = json.dumps(body, ensure_ascii=False).encode()
    req = urllib.request.Request(
        base.rstrip('/') + '/chat/completions',
        data=payload,
        headers={'Content-Type': 'application/json',
                 'Authorization': f'Bearer {key}'})
    return _urlopen(req, timeout=timeout or TIMEOUT)


def chat_message(messages, tools=None, model=None, temperature=0.1,
                 max_tokens=4000, retries=3, extra=None):
    """非流式，返回完整 assistant message：{role, content, tool_calls?}。

    tools 为 OpenAI 格式的工具数组；为 None 时与普通对话一致。
    """
    p = _provider(model)
    mdl = model or p.get('model')
    if (p.get('type') or '').lower() == 'google':
        txt = _chat_google(p, messages, mdl, temperature, max_tokens, retries)
        return {'role': 'assistant', 'content': txt}

    base, key = p['baseUrl'], p['apiKey']
    body = {'model': mdl, 'messages': messages,
            'temperature': temperature, 'max_tokens': max_tokens}
    if tools:
        body['tools'] = tools
        body['tool_choice'] = 'auto'
    if extra:
        body.update(extra)

    last_err = None
    for attempt in range(max(1, retries)):
        try:
            with _openai_request(base, key, body) as r:
                d = json.loads(r.read())
            choice = (d.get('choices') or [{}])[0] or {}
            msg = choice.get('message') or {}
            msg.setdefault('role', 'assistant')
            msg['content'] = msg.get('content') or ''
            # 默认空串返回时，光看 content 分不清「限流 / 内容过滤 / 思维链吃满
            # max_tokens」。把结束原因和用量带出去，调用方才能对症重试
            # （2026-12-06：三条空章全查不出原因）。
            msg['_finish_reason'] = choice.get('finish_reason') or ''
            msg['_usage'] = d.get('usage') or {}
            return msg
        except urllib.error.HTTPError as e:
            last_err = f'HTTP {e.code} {_decode_http_error(e)}'
            if e.code in (400, 401, 403, 404):
                break
        except Exception as e:
            last_err = e
        if attempt + 1 < retries:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f'LLM call failed: {last_err}')


def chat_stream(messages, tools=None, model=None, temperature=0.1,
                max_tokens=4000, retries=2, extra=None):
    """流式对话。逐条 yield 事件：

        {'type': 'text',   'text': '增量文字'}
        {'type': 'usage',  'prompt_tokens': n, 'completion_tokens': m}
        {'type': 'done',   'message': {role, content, tool_calls?}}

    不支持流式的服务商（Google）自动降级为一次性返回。
    """
    p = _provider(model)
    mdl = model or p.get('model')
    if (p.get('type') or '').lower() == 'google':
        txt = _chat_google(p, messages, mdl, temperature, max_tokens, retries)
        if txt:
            yield {'type': 'text', 'text': txt}
        yield {'type': 'done', 'message': {'role': 'assistant', 'content': txt}}
        return

    base, key = p['baseUrl'], p['apiKey']
    body = {'model': mdl, 'messages': messages, 'temperature': temperature,
            'max_tokens': max_tokens, 'stream': True}
    if tools:
        body['tools'] = tools
        body['tool_choice'] = 'auto'
    if extra:
        body.update(extra)

    last_err = None
    for attempt in range(max(1, retries)):
        content_parts: list[str] = []
        thinking_parts: list[str] = []
        slots: dict[int, dict] = {}
        try:
            with _openai_request(base, key, body) as resp:
                for raw in resp:
                    line = raw.decode('utf-8', 'replace').strip()
                    if not line or not line.startswith('data:'):
                        continue
                    data = line[5:].strip()
                    if data == '[DONE]':
                        break
                    try:
                        chunk = json.loads(data)
                    except Exception:
                        continue
                    choice = (chunk.get('choices') or [{}])[0]
                    delta = choice.get('delta') or {}
                    piece = delta.get('content')
                    if piece:
                        content_parts.append(piece)
                        yield {'type': 'text', 'text': piece}
                    # 推理模型（deepseek-v4 等）把思考过程放在 reasoning_content，
                    # content 在思考阶段为 null。思考要单独成事件，不能当正文。
                    think = delta.get('reasoning_content')
                    if think:
                        thinking_parts.append(think)
                        yield {'type': 'thinking', 'text': think}
                    for tc in (delta.get('tool_calls') or []):
                        idx = int(tc.get('index') or 0)
                        slot = slots.setdefault(idx, {
                            'id': '', 'type': 'function',
                            'function': {'name': '', 'arguments': ''}})
                        if tc.get('id'):
                            slot['id'] = tc['id']
                        fn = tc.get('function') or {}
                        if fn.get('name'):
                            slot['function']['name'] += fn['name']
                        if fn.get('arguments'):
                            slot['function']['arguments'] += fn['arguments']
                    if chunk.get('usage'):
                        u = chunk['usage']
                        yield {'type': 'usage',
                               'prompt_tokens': u.get('prompt_tokens') or 0,
                               'completion_tokens': u.get('completion_tokens') or 0}

            message = {'role': 'assistant', 'content': ''.join(content_parts)}
            if thinking_parts:
                message['reasoning_content'] = ''.join(thinking_parts)
            if slots:
                calls = []
                for idx in sorted(slots):
                    s = slots[idx]
                    if not s.get('id'):
                        s['id'] = f'call_{idx}'
                    calls.append({'id': s['id'], 'type': 'function',
                                  'function': s['function']})
                message['tool_calls'] = calls
            yield {'type': 'done', 'message': message}
            return
        except urllib.error.HTTPError as e:
            last_err = f'HTTP {e.code} {_decode_http_error(e)}'
            if e.code in (400, 401, 403, 404):
                break
        except Exception as e:
            last_err = e
        if attempt + 1 < retries:
            time.sleep(2 * (attempt + 1))

    yield {'type': 'error', 'message': f'LLM stream failed: {last_err}'}


if __name__ == '__main__':
    print(chat([{'role': 'user', 'content': '只回复OK'}], max_tokens=20))
