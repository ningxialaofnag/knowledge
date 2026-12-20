#!/usr/bin/env python3
"""第 5 步第三轮独立复核探针：L-5 / L-6 收口（经 HostToolLoader 实测）。

由验收专员独立编写，不修改任何被测源码；所有写入落在临时测试根
``/vol2/@appdata/trim.knowledgehub/kb-next-dev/step-5-round3-*``。

复核点：
- L-5：doc_render 渲染预检失败时，经 HostToolLoader 返回的文案只有一个
       「排版预检没跑起来」前缀（真实 render_and_inspect/format_report 路径）。
- L-6：模型可达但返回不可解析内容 / 字段全空规格时，doc_long_write(need_only)
       经 HostToolLoader 返回 ERROR；约束-only 规格（truthy constraints）仍可返回确认单；
       有效规格回归为 ok。
- M-3：本脚本顺带确认直接导入 mcp loader + xxhash 不抛错。

用法：
    .venv/bin/python docs/evidence/step-5/verify_round3_fixes.py
输出：
    docs/evidence/step-5/verify_round3_fixes.json（完整结果）
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
DEV = REPO.parent / 'kb-next-dev'
OUT_JSON = Path(__file__).resolve().parent / 'verify_round3_fixes.json'
TMP = Path(tempfile.mkdtemp(prefix='step-5-round3-', dir=str(DEV)))
for _rel in ('data', 'sources/workdocs', 'outputs', 'data/agent', 'inputs', 'langbot-data'):
    (TMP / _rel).mkdir(parents=True, exist_ok=True)

# 隔离环境：kb_core 在 import 时固定路径，必须先设环境再 import。
for _key in list(os.environ):
    if _key.startswith(('KB_', 'RAG_')):
        os.environ.pop(_key, None)
os.environ.update({
    'KB_PROFILE': 'dev',
    'KB_ROOT': str(TMP),
    'KB_DATA_DIR': str(TMP / 'data'),
    'KB_SOURCES_DIR': str(TMP / 'sources'),
    'KB_OUTPUT_DIR': str(TMP / 'outputs'),
    'KB_AGENT_HOME': str(TMP / 'data' / 'agent'),
    'LANGBOT_DATA_ROOT': str(TMP / 'langbot-data'),
})
for _p in (str(REPO / 'src'), str(REPO / 'src/langbot/pkg/agent/native/localagent')):
    if _p not in sys.path:
        sys.path.insert(0, _p)


class Logger:
    def __init__(self) -> None:
        self.records: list[tuple[str, str]] = []

    def _rec(self, level: str, message) -> None:
        self.records.append((level, str(message)))

    def info(self, message) -> None:
        self._rec('info', message)

    def warning(self, message) -> None:
        self._rec('warning', message)

    def error(self, message) -> None:
        self._rec('error', message)

    def debug(self, message) -> None:
        self._rec('debug', message)


def make_query(conv: str = 'conv-round3') -> SimpleNamespace:
    return SimpleNamespace(variables={'conversation_id': conv}, conversation_id=conv)


async def call(loader, name: str, args: dict, *, conv: str = 'conv-round3',
               query: SimpleNamespace | None = None) -> dict:
    q = query if query is not None else make_query(conv)
    raw = await loader.invoke_tool(name, args, q)
    text = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False, sort_keys=True, default=str)
    return {
        'query': q,
        'full_text': text,
        'record': {
            'tool': name,
            'args': args,
            'is_error': text.startswith('ERROR:'),
            'text_head': text[:1000],
            'text_len': len(text),
        },
    }


def make_docx(name: str, text: str = '这是需要检查版式的正文段落内容。') -> str:
    from docx import Document
    path = TMP / 'outputs' / name
    doc = Document()
    doc.add_paragraph(text)
    doc.save(str(path))
    return str(path)


def git_info() -> dict:
    def run(*args):
        r = subprocess.run(['git', *args], cwd=str(REPO), capture_output=True, text=True)
        return r.stdout.strip()
    return {
        'head': run('rev-parse', '--short', 'HEAD'),
        'head_subject': run('log', '-1', '--format=%s'),
        'recent': run('log', '--oneline', '-8').splitlines(),
        'status_porcelain': run('status', '--porcelain').splitlines(),
    }


async def probe_l5(loader) -> dict:
    from kb_core.tools import doc_render as dr

    out: dict = {'scenarios': []}
    out['renderer_available'] = bool(dr._renderer() or dr._soffice())
    out['renderer'] = dr._renderer()
    out['soffice'] = dr._soffice()

    orig_render_pdf = dr.render_pdf
    try:
        # 1) 真实 render_and_inspect / format_report 失败路径：仅把 render_pdf 置为失败
        dr.render_pdf = lambda path, out_dir='', timeout=180: {
            'ok': False, 'pdf': '', 'error': '既没有 dsh 渲染器也没有 LibreOffice，无法渲染'}
        rr = await call(loader, 'doc_render',
                        {'path': make_docx('l5-fail.docx'), 'out_dir': str(TMP / 'outputs')},
                        conv='conv-l5')
        text = rr['full_text']
        out['scenarios'].append({
            'id': 'l5_render_failure_single_prefix',
            'expect': 'ERROR: 排版预检没跑起来（…），文案只有一个前缀',
            'is_error': rr['record']['is_error'],
            'prefix_count': text.count('排版预检没跑起来'),
            'starts_with_error_prefix': text.startswith('ERROR: 排版预检没跑起来'),
            'text_head': text[:500],
            'passed': rr['record']['is_error']
            and text.startswith('ERROR: 排版预检没跑起来')
            and text.count('排版预检没跑起来') == 1,
        })

        # 2) 格式化函数直测：单一问题已带前缀时原样返回；无问题走普通失败文案
        direct_single = dr.format_report({
            'ok': False, 'skipped': False, 'facts': {},
            'problems': [{'level': 'low', 'text': '排版预检没跑起来（X），本次只按结构判版式'}],
        })
        direct_multi = dr.format_report({
            'ok': False, 'skipped': False, 'facts': {},
            'problems': [{'level': 'low', 'text': '磁盘满了'}, {'level': 'low', 'text': '渲染器退出'}],
        })
        out['scenarios'].append({
            'id': 'l5_format_report_direct',
            'expect': '单问题已带前缀原样返回；多问题/无前缀仍加一个总前缀',
            'direct_single': direct_single,
            'single_prefix_count': direct_single.count('排版预检没跑起来'),
            'direct_multi': direct_multi,
            'multi_prefix_count': direct_multi.count('排版预检没跑起来'),
            'passed': direct_single.count('排版预检没跑起来') == 1
            and direct_single.startswith('排版预检没跑起来（X）')
            and direct_multi.startswith('排版预检没跑起来：磁盘满了；渲染器退出')
            and direct_multi.count('排版预检没跑起来') == 1,
        })
    finally:
        dr.render_pdf = orig_render_pdf
    return out


async def probe_l6(loader) -> dict:
    from kb_core import model_port

    out: dict = {'scenarios': []}
    orig_port = model_port._PORT
    try:
        # 1) 模型返回不可解析内容（不是端口未配置）：必须 ERROR
        model_port._PORT = model_port.ScriptedPort('这不是 JSON')
        r = await call(loader, 'doc_long_write',
                       {'topic': '一份文件', 'need_only': True}, conv='conv-l6')
        text = r['full_text']
        out['scenarios'].append({
            'id': 'l6_need_only_model_unparsable',
            'expect': 'ERROR: 没能解析出需求规格（模型可达但返回不可解析内容）',
            'is_error': r['record']['is_error'],
            'starts_correctly': text.startswith('ERROR: 没能解析出需求规格'),
            'mentions_need_spec': 'need_spec' in text,
            'text_head': text[:500],
            'passed': r['record']['is_error'] and text.startswith('ERROR: 没能解析出需求规格'),
        })

        # 2) 模型返回合法 JSON 但字段全空的规格：必须 ERROR
        empty_spec = {
            'doctype': '', 'template': '', 'subject': '', 'audience': '',
            'purpose': '', 'issuer': '', 'constraints': [], 'assumptions': [],
            'clarify': [], 'title': '',
        }
        model_port._PORT = model_port.ScriptedPort(json.dumps(empty_spec, ensure_ascii=False))
        r = await call(loader, 'doc_long_write',
                       {'topic': '写个东西', 'need_only': True}, conv='conv-l6')
        text = r['full_text']
        out['scenarios'].append({
            'id': 'l6_need_only_empty_spec_dict',
            'expect': 'ERROR: 没能解析出需求规格（全空字段 dict 不再返回泛化确认单）',
            'is_error': r['record']['is_error'],
            'starts_correctly': text.startswith('ERROR: 没能解析出需求规格'),
            'not_confirm_card': '确认无误就再次调用' not in text,
            'text_head': text[:500],
            'passed': r['record']['is_error'] and text.startswith('ERROR: 没能解析出需求规格')
            and '确认无误就再次调用' not in text,
        })

        # 3) 约束-only 规格：仍可返回确认单
        spec_only = {
            'constraints': [{'id': 'R1', 'text': '不超过 2000 字', 'kind': 'amount'}],
        }
        model_port._PORT = model_port.ScriptedPort(json.dumps(spec_only, ensure_ascii=False))
        r = await call(loader, 'doc_long_write',
                       {'topic': '写个东西', 'need_only': True}, conv='conv-l6')
        text = r['full_text']
        out['scenarios'].append({
            'id': 'l6_need_only_constraints_only_spec',
            'expect': '约束-only 规格返回确认单、非 ERROR',
            'is_error': r['record']['is_error'],
            'contains_constraint': '不超过 2000 字' in text,
            'text_head': text[:600],
            'passed': (not r['record']['is_error']) and '不超过 2000 字' in text,
        })

        # 4) 有效规格回归
        spec = {
            'doctype': '招标文件', 'subject': '机房巡检机器人采购', 'audience': '潜在投标人',
            'purpose': '采购', 'issuer': '', 'title': '机房巡检机器人采购招标文件',
            'constraints': [{'text': '预算180万元', 'kind': 'amount'}],
            'assumptions': [{'text': '公开招标', 'why': '常规采购方式'}],
            'clarify': [],
        }
        model_port._PORT = model_port.ScriptedPort(json.dumps(spec, ensure_ascii=False))
        r = await call(loader, 'doc_long_write',
                       {'topic': '编制一份机房巡检机器人采购招标文件', 'need_only': True},
                       conv='conv-l6')
        text = r['full_text']
        out['scenarios'].append({
            'id': 'l6_need_only_valid_spec_regression',
            'expect': '有效规格仍返回 ok 确认单',
            'is_error': r['record']['is_error'],
            'contains_subject': '机房巡检机器人采购' in text,
            'text_head': text[:500],
            'passed': (not r['record']['is_error']) and '机房巡检机器人采购' in text,
        })

        # 5) 无模型端口：保持 H-1 口径 ERROR
        model_port._PORT = None
        r = await call(loader, 'doc_long_write',
                       {'topic': '编制一份机房巡检机器人采购招标文件', 'need_only': True},
                       conv='conv-l6')
        text = r['full_text']
        out['scenarios'].append({
            'id': 'l6_need_only_no_model_port_regression',
            'expect': '无模型端口仍 ERROR',
            'is_error': r['record']['is_error'],
            'text_head': text[:400],
            'passed': r['record']['is_error'] and text.startswith('ERROR: 模型端口尚未配置'),
        })
    finally:
        model_port._PORT = orig_port
    return out


async def run() -> dict:
    from langbot.pkg.provider.tools.loaders.host import HostToolLoader

    out: dict = {
        'started_at': time.strftime('%Y-%m-%d %H:%M:%S %z'),
        'test_root': str(TMP),
        'git': git_info(),
        'python': sys.version.split()[0],
    }
    app = SimpleNamespace(logger=Logger())
    loader = HostToolLoader(app)
    await loader.initialize()
    try:
        out['sections'] = {
            'L-5': await probe_l5(loader),
            'L-6': await probe_l6(loader),
        }
    finally:
        await loader.shutdown()
    out['finished_at'] = time.strftime('%Y-%m-%d %H:%M:%S %z')
    flat = []
    for sec, val in out['sections'].items():
        for s in val.get('scenarios', []):
            flat.append((sec, s))
    out['summary'] = {
        'total': len(flat),
        'passed': sum(1 for _, s in flat if s.get('passed') is True),
        'failed': [{'section': sec, 'id': s.get('id'), 'text_head': (s.get('text_head') or '')[:300]}
                   for sec, s in flat if s.get('passed') is not True],
    }
    return out


def main() -> int:
    try:
        result = asyncio.run(run())
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return 1
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps({'test_root': result['test_root'], 'git': result['git'],
                      'summary': result['summary']}, ensure_ascii=False, indent=1, default=str))
    print('JSON ->', OUT_JSON)
    return 0 if not result['summary']['failed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
