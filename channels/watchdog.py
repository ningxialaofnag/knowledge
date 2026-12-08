#!/usr/bin/env python3
"""channels/watchdog.py — 通道服务健康检查与告警（施工计划 T3.7）。

查什么（每轮）：

| 检查 | 判据 | 动作 |
|---|---|---|
| 主站 | `GET :8765/api/im/health` 5 秒内 200 | 挂了只告警（主站由 health_guard.sh 负责拉起） |
| 通道进程 | `GET :8767/health` 5 秒内 200 | 自动重启通道服务 |
| 微信登录态 | 健康口 `adapterDetail.sessionOk` / `loggedIn` | 会话失效告警「需要重新扫码」 |
| 发件积压 | 健康口 `queued` 持续 > 0 | 积压告警（发不出去 = 用户收不到结果） |

告警去哪（三条腿，按优先级）：
1. `KB_ALERT_WEBHOOK` —— 企业微信/钉钉/飞书群机器人 URL，POST 一段 JSON，手机立刻响
2. `KB_ALERT_CMD` —— 自定义命令，stdin 收告警正文（可接 Server酱、邮件、脚本）
3. 落盘 `logs/channel_guard.log` + `data/agent/channel/alert.json`（网页横幅读它）

告警去重：同一类告警 30 分钟内只发一次，恢复时补一条「已恢复」。
否则每 2 分钟一条，人会把通知关掉，等于没告警。

用法：
    ./venv/bin/python channels/watchdog.py            # 跑一轮（cron 用）
    ./venv/bin/python channels/watchdog.py --loop 60  # 常驻
    ./venv/bin/python channels/watchdog.py --status   # 只看状态
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import kb_env  # noqa: E402  配置口径与 env.sh 一致
sys.path.insert(0, ROOT)
os.chdir(ROOT)

AGENT_HEALTH = kb_env.web_base() + '/api/im/health'
CHANNEL_HEALTH = f"http://127.0.0.1:{os.environ.get('KB_CHANNEL_HEALTH_PORT', '8767')}/health"
STATE = os.path.join(ROOT, 'data/agent/channel/alert.json')
LOG = os.path.join(ROOT, 'logs/channel_guard.log')
CHANNEL_SH = os.path.join(ROOT, 'channels/channel.sh')
# 「应该运行」标记：运维主动 stop 之后不该被自愈脚本反复拉起来
ENABLED = os.path.join(ROOT, 'data/agent/channel/enabled')

ALERT_COOLDOWN = int(os.environ.get('KB_ALERT_COOLDOWN', '1800'))  # 30 分钟
QUEUE_ALERT_THRESHOLD = int(os.environ.get('KB_ALERT_QUEUE', '5'))


def ts() -> str:
    return time.strftime('%Y-%m-%d %H:%M:%S')


def log(msg: str) -> None:
    line = f'{ts()} {msg}'
    print(line)
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:
        pass


def http_json(url: str, timeout: float = 5.0):
    try:
        req = urllib.request.Request(url, headers={'Connection': 'close'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or '{}')
    except Exception:
        return None


def load_state() -> dict:
    try:
        with open(STATE, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_state(d: dict) -> None:
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        tmp = STATE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE)
    except Exception:
        pass


# --- 告警出口 -------------------------------------------------------------

def send_alert(kind: str, text: str, severity: str = 'warn') -> str:
    """返回实际用掉的出口名（没发出去返回空串）。"""
    st = load_state()
    last = (st.get('alerts') or {}).get(kind) or {}
    now = int(time.time())
    if last and now - int(last.get('at') or 0) < ALERT_COOLDOWN:
        log(f'[DEDUP] {kind} 告警在冷却期内，不再重复发送')
        return ''

    body = f'【知识中枢】{text}'
    sent = ''

    hook = (os.environ.get('KB_ALERT_WEBHOOK') or '').strip()
    if hook:
        payload = {'msgtype': 'text', 'text': {'content': body}}
        try:
            req = urllib.request.Request(
                hook, data=json.dumps(payload).encode(),
                headers={'Content-Type': 'application/json'}, method='POST')
            with urllib.request.urlopen(req, timeout=8) as r:
                r.read()
            sent = 'webhook'
        except Exception as e:
            log(f'[WARN] webhook 告警失败: {e}')

    cmd = (os.environ.get('KB_ALERT_CMD') or '').strip()
    if cmd and not sent:
        try:
            subprocess.run(cmd, shell=True, input=body.encode(), timeout=20,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            sent = 'cmd'
        except Exception as e:
            log(f'[WARN] 自定义告警命令失败: {e}')

    st = load_state()
    st.setdefault('alerts', {})[kind] = {'at': now, 'text': text,
                                        'severity': severity, 'via': sent or 'log'}
    st['last_alert'] = {'at': now, 'kind': kind, 'text': text,
                        'severity': severity, 'via': sent or 'log'}
    save_state(st)
    log(f'[ALERT:{severity}] {text}' + (f'（已通过 {sent} 推送）' if sent else '（仅落盘）'))
    return sent or 'log'


def clear_alert(kind: str, text: str = '') -> None:
    """恢复通知：把告警标记清掉，并在状态里记一笔已恢复。"""
    st = load_state()
    alerts = st.get('alerts') or {}
    if kind not in alerts:
        return
    was = alerts.pop(kind)
    st['alerts'] = alerts
    st.setdefault('recovered', []).append({'at': int(time.time()), 'kind': kind,
                                          'since': was.get('at')})
    st['recovered'] = st['recovered'][-20:]
    save_state(st)
    log(f'[RECOVER] {kind} 已恢复 {text}')
    send_alert(kind + ':recovered', f'{text or kind} 已恢复。', 'info')


# --- 检查项 ---------------------------------------------------------------

def restart_channel() -> bool:
    log('[ACTION] 重启通道服务')
    try:
        r = subprocess.run(['bash', CHANNEL_SH, 'restart'], timeout=90,
                           capture_output=True, text=True)
        out = (r.stdout or '').strip().splitlines()
        if out:
            log('  ' + ' | '.join(out[-2:]))
        return r.returncode == 0
    except Exception as e:
        log(f'[ERROR] 重启失败: {e}')
        return False


def check_agent(st: dict) -> dict:
    a = http_json(AGENT_HEALTH)
    ok = bool(a and a.get('ok'))
    if not ok:
        if not st.get('agent_down'):
            st['agent_down'] = True
            send_alert('agent_down', '主站（知识中枢 :8765）健康检查失败，智能体暂时不可用。',
                       'error')
        else:
            log('[DOWN] 主站仍不可用')
        return {'ok': False}
    if st.get('agent_down'):
        st['agent_down'] = False
        clear_alert('agent_down', '主站')
    return {'ok': True, 'tools': a.get('tools'), 'running': a.get('running')}


def channel_enabled() -> bool:
    return os.path.isfile(ENABLED)


def check_channel(st: dict):
    if not channel_enabled():
        return {'ok': None, 'skipped': 'disabled'}
    h = http_json(CHANNEL_HEALTH)
    if not h:
        if not st.get('channel_down'):
            st['channel_down'] = True
            send_alert('channel_down', f'通道服务（:8767）无响应，正在尝试重启。', 'error')
        else:
            log('[DOWN] 通道服务仍不可用')
        ok = restart_channel()
        if ok:
            h2 = http_json(CHANNEL_HEALTH)
            if h2:
                st['channel_down'] = False
                clear_alert('channel_down', '通道服务')
                return {'restarted': True, 'ok': True,
                        'adapter': h2.get('adapter'),
                        'queued': h2.get('queued', 0),
                        'inbox': h2.get('inbox', 0)}
            log('[WARN] 重启后健康口仍不通')
        return {'ok': False}
    if st.get('channel_down'):
        st['channel_down'] = False
        clear_alert('channel_down', '通道服务')

    detail = h.get('adapterDetail') or {}
    out = {
        'ok': True,
        'adapter': h.get('adapter'),
        'queued': h.get('queued', 0),
        'inbox': h.get('inbox', 0),
        'active': h.get('active', 0),
        'uptime': h.get('uptimeSec'),
    }

    # 微信登录态：-14 之后外发会停，用户发什么都收不到回复，必须让人知道
    if detail.get('loggedIn') is False and not st.get('channel_down'):
        if not st.get('wechat_logged_out'):
            st['wechat_logged_out'] = True
            send_alert('wechat_logged_out',
                       '微信通道没有登录态，需要重新扫码（./channels/channel.sh restart 后看日志里的二维码）。',
                       'error')
    elif detail.get('loggedIn'):
        if st.get('wechat_logged_out'):
            st['wechat_logged_out'] = False
            clear_alert('wechat_logged_out', '微信登录态')

    if detail.get('sessionOk') is False:
        if not st.get('wechat_session_bad'):
            st['wechat_session_bad'] = True
            send_alert('wechat_session_bad', '微信会话失效（-14），通道暂停外发，等待网关重建。', 'error')
    elif st.get('wechat_session_bad'):
        st['wechat_session_bad'] = False
        clear_alert('wechat_session_bad', '微信会话')
        out['session_recovered'] = True

    # 飞书 / 企业微信：凭据或令牌失效时消息照样收不到，但服务是「健康」的，
    # 不主动看一眼就只会表现为「它怎么不回我」。tokenOk 由适配器状态口给出。
    if detail.get('tokenOk') is False and not st.get('channel_down'):
        who = h.get('adapter') or '通道'
        if not st.get('cred_invalid'):
            st['cred_invalid'] = True
            send_alert('cred_invalid',
                       f'{who} 的访问令牌拿不到（检查凭据是否过期/被改）：'
                       f'{"corp_id/secret/agentid" if who == "wecom" else "app_id/app_secret"}。'
                       f'配置命令：./channels/channel.sh {"wecom-config" if who == "wecom" else "feishu-config"}',
                       'error')
    elif detail.get('tokenOk'):
        if st.get('cred_invalid'):
            st['cred_invalid'] = False
            clear_alert('cred_invalid', '访问令牌')

    q = int(h.get('queued') or 0)
    if q >= QUEUE_ALERT_THRESHOLD:
        if not st.get('queue_backlog'):
            st['queue_backlog'] = True
            send_alert('queue_backlog', f'发件箱积压 {q} 条，结果发不出去，检查微信限流或网络。', 'warn')
    elif q == 0 and st.get('queue_backlog'):
        st['queue_backlog'] = False
        clear_alert('queue_backlog', '发件箱')
    return out


def run_once() -> dict:
    st = load_state()
    agent = check_agent(st)
    channel = check_channel(st)
    st['checked_at'] = int(time.time())
    st['agent'] = agent
    st['channel'] = channel
    save_state(st)
    ch_state = ('未启用' if channel.get('skipped') else
                ('ok' if channel.get('ok') else 'DOWN'))
    log(f"[CHECK] 主站 {'ok' if agent['ok'] else 'DOWN'}｜通道 "
        f"{ch_state}"
        + (f"（adapter={channel.get('adapter')} 队列={channel.get('queued')} "
           f"入口={channel.get('inbox')}）" if channel.get('ok') else ''))
    return {'agent': agent, 'channel': channel}


def main() -> int:
    args = sys.argv[1:]
    if '--status' in args:
        print(json.dumps({'health': {
            'agent': http_json(AGENT_HEALTH),
            'channel': http_json(CHANNEL_HEALTH),
        }, 'alert_state': load_state()}, ensure_ascii=False, indent=2))
        return 0
    if '--loop' in args:
        i = args.index('--loop')
        interval = int(args[i + 1]) if len(args) > i + 1 else 60
        log(f'[START] 常驻巡检，每 {interval}s 一轮')
        while True:
            try:
                run_once()
            except Exception as e:
                log(f'[ERROR] 巡检异常: {e}')
            time.sleep(interval)
    run_once()
    return 0


if __name__ == '__main__':
    sys.exit(main())
