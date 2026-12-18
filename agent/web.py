#!/usr/bin/env python3
"""agent/web.py — 智能体的 Web 入口。

路由：
    GET  /agent                 对话页面
    POST /api/chat/session      新建会话
    GET  /api/chat/sessions     会话列表
    GET  /api/chat/history      取某个会话的消息
    POST /api/chat/stream       发消息，SSE 流式返回事件
    POST /api/chat/upload       上传附件（图片/文档），返回本地路径
    GET  /api/chat/file         下载生成的文件

设计上和现有 /api/ask（检索问答）并存：老的问答入口不动，新的走 /agent。
"""
from __future__ import annotations

import hashlib
import re
import json
import os
import time
import traceback

from flask import (Blueprint, Response, jsonify, redirect, render_template,
                   request, send_file, url_for)

import config
import rag_utils as ru
from agent import runtime as R
from agent import session as S

agent_bp = Blueprint('agent', __name__)

# 配额（T3.9）：装在别人机器上要能兜住磁盘。导入失败时退化为不限制。
try:
    import quota as _quota
    _QuotaExceeded = _quota.QuotaExceeded

    def _quota_check_session():
        _quota.check_session()

    def _quota_check_upload(size):
        _quota.check_upload(size)
except Exception:  # pragma: no cover
    _QuotaExceeded = type('QuotaExceeded', (RuntimeError,), {})

    def _quota_check_session():
        pass

    def _quota_check_upload(size):
        pass

UPLOAD_EXTS = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp',
               '.docx', '.doc', '.pdf', '.pptx', '.ppt',
               '.xlsx', '.xls', '.txt', '.md', '.csv'}
MAX_UPLOAD = 30 * 1024 * 1024


def _sse(ev: dict) -> str:
    return 'data: ' + json.dumps(ev, ensure_ascii=False) + '\n\n'


def _attach_dir() -> str:
    d = getattr(config, 'AGENT_ATTACH_DIR',
                os.path.join(config.DATA_DIR, 'agent', 'attachments'))
    os.makedirs(d, exist_ok=True)
    return d


@agent_bp.route('/agent')
def page():
    # P2-T2：智能写作接入主站统一外壳。
    #   /agent?embed=1  主站 iframe 内容（本页对话区 + 页内会话栏）
    #   /agent          直接访问则回主站外壳里的智能写作，不再出现两套壳
    if request.args.get('embed') == '1':
        return render_template('agent.html')
    return redirect(url_for('index', page='agent'))


@agent_bp.route('/api/chat/session', methods=['POST'])
def api_new_session():
    body = request.get_json(silent=True) or {}
    channel = (body.get('channel') or 'web').strip() or 'web'
    user_id = (body.get('user_id') or 'local').strip() or 'local'
    title = (body.get('title') or '').strip()
    try:
        _quota_check_session()
        sid = S.create_session(channel, user_id, title)
        return jsonify({'ok': True, 'session': S.get_session(sid)})
    except _QuotaExceeded as e:
        return jsonify({'ok': False, 'error': str(e), 'quota': e.kind}), 429
    except Exception as e:
        ru.log.exception('创建会话失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@agent_bp.route('/api/chat/quota')
def api_quota():
    """配额用量（T3.9）：前端显示"还剩多少"，诊断也读这个。"""
    try:
        import quota
        return jsonify({'ok': True, **quota.summary()})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@agent_bp.route('/api/chat/sessions')
def api_sessions():
    channel = (request.args.get('channel') or '').strip() or None
    try:
        limit = max(1, min(int(request.args.get('limit', 30)), 200))
    except (TypeError, ValueError):
        limit = 30
    try:
        return jsonify({'ok': True, 'sessions': S.list_sessions(channel, limit)})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@agent_bp.route('/api/chat/history')
def api_history():
    sid = (request.args.get('session_id') or '').strip()
    if not sid:
        return jsonify({'ok': False, 'error': '缺少 session_id'}), 400
    sess = S.get_session(sid)
    if sess is None:
        return jsonify({'ok': False, 'error': '会话不存在'}), 404
    msgs = S.get_messages(sid)
    # tool 消息是过程，前端默认折叠；这里一并返回由前端决定怎么展示
    return jsonify({'ok': True, 'session': sess, 'messages': msgs})


@agent_bp.route('/api/chat/stream', methods=['POST'])
def api_stream():
    body = request.get_json(silent=True) or {}
    text = str(body.get('text') or '').strip()
    if not text:
        return jsonify({'ok': False, 'error': '消息不能为空'}), 400

    skill = str(body.get('skill') or '').strip()[:48]

    sid = str(body.get('session_id') or '').strip()
    try:
        if not sid or S.get_session(sid) is None:
            _quota_check_session()
            sid = S.create_session('web', 'local', text[:30])
    except _QuotaExceeded as e:
        return jsonify({'ok': False, 'error': str(e), 'quota': e.kind}), 429
    except Exception as e:
        return jsonify({'ok': False, 'error': f'会话创建失败：{e}'}), 500

    attachments = body.get('attachments')
    if not isinstance(attachments, list):
        attachments = None

    def gen():
        try:
            yield _sse({'type': 'session', 'session_id': sid})
            for ev in R.run(sid, text, attachments=attachments,
                            skill=skill or None):
                yield _sse(ev)
        except GeneratorExit:
            return
        except Exception as e:
            traceback.print_exc()
            yield _sse({'type': 'error', 'message': f'{type(e).__name__}: {e}'})
            yield _sse({'type': 'run_end', 'status': 'error', 'reason': 'exception'})

    return Response(gen(), mimetype='text/event-stream', headers={
        'Cache-Control': 'no-cache',
        'X-Accel-Buffering': 'no',
        'Connection': 'keep-alive',
    })


# --- 技能库接口（设置页「技能库」与对话页「技能」按钮用） ------------------

def _skill_public(s: dict, *, body: bool = False) -> dict:
    files = s.get('files') or []
    out = {
        'id': s['id'], 'name': s['name'], 'kind': s.get('kind') or '',
        'doctype': s.get('doctype') or '',
        'summary': s.get('summary') or '',
        'triggers': s.get('triggers') or [],
        'enabled': bool(s.get('enabled', True)),
        'source': s.get('source') or '',
        'chars': s.get('chars') or len(s.get('body') or ''),
        'package': bool(s.get('package')),
        'file_count': len(files),
        'files': [f['path'] for f in files[:40]],
    }
    if body:
        out['body'] = s.get('body') or ''
    return out


@agent_bp.route('/api/skills')
def api_skills():
    """技能清单。?body=1 连正文一起给（对话页选技能时用不到，设置页预览用）。"""
    from agent import skills as SK
    want_body = request.args.get('body') in ('1', 'true', 'yes')
    try:
        items = [_skill_public(s, body=want_body)
                 for s in sorted(SK.all_skills(include_disabled=True).values(),
                                 key=lambda x: (x['kind'], x['id']))]
        return jsonify({'ok': True, 'skills': items,
                        'enabled': sum(1 for i in items if i['enabled']),
                        'total': len(items)})
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        return jsonify({'ok': False, 'error': f'读取技能库失败：{e}'}), 500


@agent_bp.route('/api/skills/get')
def api_skill_get():
    from agent import skills as SK
    sid = (request.args.get('sid') or '').strip()
    s = SK.get(sid, include_disabled=True)
    if not s:
        return jsonify({'ok': False, 'error': f'没有「{sid}」这个技能'}), 404
    return jsonify({'ok': True, 'skill': _skill_public(s, body=True)})


@agent_bp.route('/api/skills/toggle', methods=['POST'])
def api_skill_toggle():
    from agent import skills as SK
    body = request.get_json(silent=True) or {}
    sid = str(body.get('sid') or '').strip()
    on = bool(body.get('on'))
    try:
        s = SK.set_enabled(sid, on)
    except KeyError as e:
        return jsonify({'ok': False, 'error': str(e)}), 404
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        return jsonify({'ok': False, 'error': f'保存失败：{e}'}), 500
    return jsonify({'ok': True, 'skill': _skill_public(s)})


@agent_bp.route('/api/skills/save', methods=['POST'])
def api_skill_save():
    """新建或修改一个用户技能（写 data/agent/skills/<id>.md，不动内置）。"""
    from agent import skills as SK
    body = request.get_json(silent=True) or {}
    sid = str(body.get('sid') or '').strip()
    try:
        s = SK.save_skill(
            sid,
            name=str(body.get('name') or ''),
            summary=str(body.get('summary') or ''),
            triggers=str(body.get('triggers') or ''),
            kind=str(body.get('kind') or 'any'),
            body=str(body.get('body') or ''),
            enabled=bool(body.get('enabled', True)),
        )
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        return jsonify({'ok': False, 'error': f'保存失败：{e}'}), 500
    return jsonify({'ok': True, 'skill': _skill_public(s)})


@agent_bp.route('/api/skills/delete', methods=['POST'])
def api_skill_delete():
    from agent import skills as SK
    body = request.get_json(silent=True) or {}
    sid = str(body.get('sid') or '').strip()
    s = SK.get(sid, include_disabled=True)
    if s and s.get('source') != 'user':
        return jsonify({'ok': False,
                        'error': '内置技能不能删（它随程序走）；不要就把它关掉'}), 400
    try:
        ok = SK.delete_skill(sid)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        return jsonify({'ok': False, 'error': f'删除失败：{e}'}), 500
    if not ok:
        return jsonify({'ok': False, 'error': '只删得掉用户自建的技能'}), 400
    return jsonify({'ok': True})


@agent_bp.route('/api/skills/import', methods=['POST'])
def api_skill_import():
    """上传一个技能包（zip）或单份 SKILL.md。

    装包的安全边界在 agent/skills.install_package 里：路径越界、可执行文件、
    超量都整包拒绝。这里只负责收字节和回结果。
    """
    from agent import skills as SK
    f = request.files.get('file')
    if not f or not getattr(f, 'filename', ''):
        return jsonify({'ok': False, 'error': '没有文件'}), 400
    data = f.read()
    if len(data) > 40 * 1024 * 1024:
        return jsonify({'ok': False, 'error': '文件超过 40MB'}), 400
    try:
        if data[:2] == b'PK' or f.filename.lower().endswith('.zip'):
            rec = SK.install_package(data, name_hint=os.path.splitext(f.filename)[0])
        else:
            meta, body = SK._read(data.decode('utf-8', 'replace'))
            if not body.strip():
                return jsonify({'ok': False, 'error': '这个文件里没有技能正文（要有 markdown 内容）'}), 400
            sid = (meta.get('id') or os.path.splitext(f.filename)[0]).strip()
            sid = re.sub(r'[^A-Za-z0-9_.-]', '-', sid).strip('.-').lower()
            rec = SK.save_skill(sid, name=meta.get('name') or sid,
                                summary=meta.get('summary') or meta.get('description') or '',
                                triggers=meta.get('triggers') if isinstance(meta.get('triggers'), str) else '、'.join(meta.get('triggers') or []),
                                kind=meta.get('kind') or 'any', body=body)
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        return jsonify({'ok': False, 'error': f'导入失败：{e}'}), 500
    return jsonify({'ok': True, 'skill': _skill_public(rec)})


@agent_bp.route('/api/skills/import_url', methods=['POST'])
def api_skill_import_url():
    """从链接装技能：GitHub 仓库 zip、技能包 zip、或一份 SKILL.md 的原始链接。"""
    from agent import skills as SK
    body = request.get_json(silent=True) or {}
    url = str(body.get('url') or '').strip()
    if not url:
        return jsonify({'ok': False, 'error': '缺少 url'}), 400
    try:
        rec = SK.install_url(url, name_hint=str(body.get('name') or '').strip())
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        return jsonify({'ok': False, 'error': f'导入失败：{e}'}), 500
    return jsonify({'ok': True, 'skill': _skill_public(rec)})


@agent_bp.route('/api/skills/from_doc', methods=['POST'])
def api_skill_from_doc():
    """一本书 → 一个技能（后台跑，返回 job id 让前端轮询进度）。"""
    from agent import book2skill as B
    body = request.get_json(silent=True) or {}
    path = str(body.get('path') or '').strip()
    if not path:
        return jsonify({'ok': False, 'error': '缺少文件路径（先上传）'}), 400
    if not os.path.isfile(path):
        return jsonify({'ok': False, 'error': f'文件不存在：{path}'}), 400
    try:
        jid = B.start_job(path, name=str(body.get('name') or ''),
                          triggers=str(body.get('triggers') or ''),
                          kind=str(body.get('kind') or 'writing'))
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        return jsonify({'ok': False, 'error': f'启动失败：{e}'}), 500
    return jsonify({'ok': True, 'job': B.job(jid)})


@agent_bp.route('/api/skills/job')
def api_skill_job():
    from agent import book2skill as B
    jid = (request.args.get('id') or '').strip()
    j = B.job(jid)
    if not j:
        return jsonify({'ok': False, 'error': '没有这个任务（服务重启过？）'}), 404
    return jsonify({'ok': True, 'job': j})


@agent_bp.route('/api/skills/file')
def api_skill_file():
    """读技能包里的一个文件（设置页预览用）。"""
    from agent import skills as SK
    sid = (request.args.get('sid') or '').strip()
    rel = (request.args.get('path') or '').strip()
    text = SK.resource_text(sid, rel)
    if not text:
        return jsonify({'ok': False, 'error': '读不到（不是文本文件或路径不对）'}), 404
    return jsonify({'ok': True, 'path': rel, 'text': text})

@agent_bp.route('/api/chat/upload', methods=['POST'])
def api_upload():
    f = request.files.get('file') or (
        request.files.get('files') if request.files.get('files') else None)
    if not f or not getattr(f, 'filename', ''):
        return jsonify({'ok': False, 'error': '没有文件'}), 400

    name = os.path.basename(f.filename)
    ext = os.path.splitext(name)[1].lower()
    if ext not in UPLOAD_EXTS:
        return jsonify({'ok': False, 'error': f'不支持的文件类型 {ext}'}), 400
    data = f.read()
    if len(data) > MAX_UPLOAD:
        return jsonify({'ok': False, 'error': '文件超过 30MB'}), 400
    try:
        _quota_check_upload(len(data))
    except _QuotaExceeded as e:
        return jsonify({'ok': False, 'error': str(e), 'quota': e.kind}), 429

    digest = hashlib.sha256(data).hexdigest()[:16]
    safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', name).strip('. ') or 'file'
    stored = f'{time.strftime("%Y%m%d")}_{digest}_{safe}'
    dst = os.path.join(_attach_dir(), stored)
    try:
        with open(dst, 'wb') as out:
            out.write(data)
    except Exception as e:
        return jsonify({'ok': False, 'error': f'保存失败：{e}'}), 500

    sid = str(request.form.get('session_id') or '').strip()
    try:
        conn = S.get_conn()
        with S._lock:
            conn.execute(
                'INSERT OR REPLACE INTO attachments(id, session_id, channel, kind,'
                ' name, path, size, sha256, ingested, created_at)'
                ' VALUES(?,?,?,?,?,?,?,?,0,?)',
                (digest, sid or 'adhoc', 'web', 'image' if ext in
                 ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp') else 'file',
                 name, dst, len(data), digest, int(time.time())))
            conn.commit()
    except Exception:
        traceback.print_exc()

    return jsonify({'ok': True, 'attachment': {
        'id': digest, 'name': name, 'path': dst,
        'size': len(data), 'kind': 'image' if ext in
        ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp') else 'file'}})


@agent_bp.route('/api/agent/materials/adopt', methods=['POST'])
def api_materials_adopt():
    """把「先加素材、后建会话」时挂在浏览器草稿名下的资料搬到正式会话。

    素材面板在还没有会话时用 localStorage 里的草稿名（matdraft_xxx）挂资料；
    第一条消息建好会话后前端马上调这里搬过来，模型这一轮才看得到。
    """
    body = request.get_json(silent=True) or {}
    frm = str(body.get('from') or '').strip()
    to = str(body.get('to') or '').strip()
    if not to or S.get_session(to) is None:
        return jsonify({'ok': False, 'error': '目标会话不存在'}), 404
    try:
        import agent_materials as _AM
        n = _AM.move(frm, to)
        return jsonify({'ok': True, 'moved': n, **_AM.summary(to)})
    except Exception as e:                          # noqa: BLE001
        ru.log.exception('搬运素材失败')
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


# ── IM 通道协议（T3.1）──────────────────────────────────────────────
# 通道服务（Node，独立进程）用这四个接口与智能体对话：
#   POST /api/im/inbound   投递一条用户消息 → 立刻拿 run_id
#   GET  /api/im/events    长轮询拉事件（带 since 游标，可断点续拉）
#   POST /api/im/ack       回执，记录已投递到第几条
#   GET  /api/im/pending   没投递完的 run，通道重启后补发
# 协议不绑定任何 IM 平台，换渠道只换 adapter。

def _im_allowed_dirs() -> list[str]:
    dirs = [_attach_dir()]
    for attr in ('AGENT_IM_INBOX',):
        try:
            dirs.append(getattr(config, attr))
        except Exception:
            pass
    dirs.append(config.EXPORT_DIR)
    return [os.path.realpath(d) for d in dirs if d]


def _im_check_path(path: str) -> str | None:
    """只接受附件目录 / IM 收件目录 / exports 下的真实文件。"""
    real = os.path.realpath(path or '')
    if not real or not os.path.isfile(real):
        return None
    for d in _im_allowed_dirs():
        if real == d or real.startswith(d + os.sep):
            return real
    return None


@agent_bp.route('/api/im/inbound', methods=['POST'])
def api_im_inbound():
    body = request.get_json(silent=True) or {}
    channel = str(body.get('channel') or 'console').strip().lower()
    user_id = str(body.get('user_id') or 'local').strip() or 'local'
    text = str(body.get('text') or '')
    msg_id = str(body.get('msg_id') or '').strip() or None

    raw_atts = body.get('attachments') or []
    if not isinstance(raw_atts, list):
        raw_atts = []
    atts, rejected = [], []
    for a in raw_atts[:10]:
        if not isinstance(a, dict):
            continue
        p = _im_check_path(str(a.get('path') or ''))
        if not p:
            rejected.append(str(a.get('path') or '')[:120])
            continue
        atts.append({'kind': str(a.get('kind') or 'file'),
                     'name': str(a.get('name') or os.path.basename(p)),
                     'path': p,
                     'size': os.path.getsize(p)})

    try:
        from agent import im as IM
        res = IM.start(channel, user_id, text, attachments=atts or None,
                       msg_id=msg_id,
                       model=str(body.get('model') or '').strip() or None)
        if rejected and res.get('ok'):
            res['rejected_attachments'] = rejected
        code = 200 if res.get('ok') else 400
        return jsonify(res), code
    except Exception as e:
        ru.log.exception('IM 投递失败')
        return jsonify({'ok': False, 'error': str(e)[:300]}), 500


@agent_bp.route('/api/im/events')
def api_im_events():
    run_id = (request.args.get('run_id') or '').strip()
    if not run_id:
        return jsonify({'ok': False, 'error': '缺少 run_id'}), 400
    try:
        since = max(0, int(request.args.get('since', 0)))
    except (TypeError, ValueError):
        since = 0
    try:
        timeout = float(request.args.get('timeout', 25))
    except (TypeError, ValueError):
        timeout = 25.0
    timeout = max(0.0, min(timeout, 60.0))
    wait = str(request.args.get('wait', '1')) not in ('0', 'false', 'no')

    try:
        from agent import im as IM
        d = IM.events(run_id, since=since, timeout=timeout, wait=wait)
    except Exception as e:
        ru.log.exception('IM 拉事件失败')
        return jsonify({'ok': False, 'error': str(e)[:300]}), 500
    if d is None:
        return jsonify({'ok': False, 'error': 'run 不存在', 'gone': True}), 404
    d['ok'] = True
    d['run_id'] = run_id
    return jsonify(d)


@agent_bp.route('/api/im/ack', methods=['POST'])
def api_im_ack():
    body = request.get_json(silent=True) or {}
    run_id = str(body.get('run_id') or '').strip()
    if not run_id:
        return jsonify({'ok': False, 'error': '缺少 run_id'}), 400
    try:
        idx = int(body.get('cursor', body.get('index', 0)))
    except (TypeError, ValueError):
        idx = 0
    try:
        from agent import im as IM
        return jsonify({'ok': IM.ack(run_id, idx)})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@agent_bp.route('/api/im/pending')
def api_im_pending():
    channel = (request.args.get('channel') or '').strip() or None
    try:
        limit = max(1, min(int(request.args.get('limit', 20)), 100))
    except (TypeError, ValueError):
        limit = 20
    try:
        from agent import im as IM
        return jsonify({'ok': True, 'runs': IM.pending(channel, limit)})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@agent_bp.route('/api/im/runs')
def api_im_runs():
    try:
        limit = max(1, min(int(request.args.get('limit', 20)), 200))
    except (TypeError, ValueError):
        limit = 20
    try:
        from agent import im as IM
        return jsonify({'ok': True, 'runs': IM.recent(limit), 'stats': IM.stats()})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


@agent_bp.route('/api/im/health')
def api_im_health():
    """给通道服务与运维看的健康口。"""
    out = {'ok': True, 'agent': 'up'}
    try:
        from agent import im as IM
        out.update(IM.stats())
    except Exception as e:
        out['ok'] = False
        out['error'] = str(e)[:200]
    try:
        R.ensure_tools()
        from tools.registry import registry
        out['tools'] = len(registry.names())
    except Exception:
        out['tools'] = 0
    # 通道服务要按这个白名单判断「这个文件能不能发给用户」。以前它自己默认
    # <repo>/exports，交付目录一换（或换机器）就对不上，文件明明生成了却发不出去。
    try:
        out['output_dirs'] = _im_allowed_dirs()
    except Exception:
        out['output_dirs'] = []
    return jsonify(out)


@agent_bp.route('/api/chat/file')
def api_file():
    """下载生成的文件。只允许 exports 与附件目录。"""
    path = (request.args.get('path') or '').strip()
    if not path:
        return jsonify({'ok': False, 'error': '缺少 path'}), 400
    real = os.path.realpath(path)
    allowed = [os.path.realpath(config.EXPORT_DIR),
               os.path.realpath(os.path.join(config.BASE, 'exports')),
               os.path.realpath(_attach_dir())]
    if not any(real == a or real.startswith(a + os.sep) for a in allowed):
        return jsonify({'ok': False, 'error': '路径不允许'}), 403
    if not os.path.isfile(real):
        return jsonify({'ok': False, 'error': '文件不存在'}), 404
    return send_file(real, as_attachment=True, download_name=os.path.basename(real))
