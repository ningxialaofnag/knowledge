#!/usr/bin/env python3
"""第 9 步固定冒烟：12 Skill 仓库快照、旧 id 别名、模板/规则与写作注入。

真实 LangBot boot + 临时数据根 + 文件系统 SkillRepository；不调用模型，
不写生产数据。确定性预加载用于证明“命中公文触发词会注入 gongwen 正文”
不依赖模型自觉。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / 'src', ROOT / 'tools'):
    value = str(path)
    if value not in sys.path:
        sys.path.insert(0, value)


async def run(root: Path, say) -> dict:
    result: dict = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'pass': False}
    from smoke_native_agent import prepare_root

    prepare_root(root, True)
    os.environ['SKILLS__PERSISTENCE'] = 'filesystem'
    os.environ['SKILLS__ROOT'] = str(root / 'data' / 'skills')
    previous_cwd = os.getcwd()
    os.chdir(root)
    ap = None
    try:
        from langbot.pkg.core import boot

        started = time.time()
        ap = await boot.make_app(asyncio.get_running_loop())
        result['boot_elapsed_s'] = round(time.time() - started, 2)
        from kb_core.tools.doc_template import load_templates
        from kb_core.tools.registry import load_builtin_tools, registry
        from langbot.pkg.api.context import ExecutionContext
        from langbot.pkg.product.webchat import ProductWebChatService
        from langbot.pkg.product.writing import ROLE_ALLOWED_TOOLS, load_profiles
        from langbot.pkg.provider.tools.loaders.host import SKILL_CATALOG_KEY, HostToolLoader
        from langbot.pkg.utils import constants

        binding = await ap.workspace_service.get_local_execution_binding()
        execution = ExecutionContext(
            instance_uuid=constants.instance_id,
            workspace_uuid=binding.workspace_uuid,
            placement_generation=binding.placement_generation,
        )
        skills_service = ap.product_skills
        catalog = await skills_service.catalog()
        names = sorted(catalog)
        desired = sorted(
            [
                'biaoshu', 'excel', 'fangan', 'gongwen', 'guifan', 'jiancha',
                'jishu-wendang', 'lunwen', 'ppt', 'zhaobiao', 'zhidu', 'capital-21c',
            ]
        )
        checks: dict[str, bool] = {}
        checks['catalog_12'] = names == desired
        checks['gongwen_display'] = catalog['gongwen']['name'] == '公文写作'
        checks['user_display'] = catalog['capital-21c']['name'] == '21世纪资本论'
        checks['alias_legacy_id'] = '21世纪资本论' in catalog['capital-21c']['aliases']
        checks['chapters_present'] = 'chapters/ch01.md' in catalog['capital-21c']['contents']
        checks['all_have_body'] = all(item['body'].strip() for item in catalog.values())
        checks['skill_manager_12'] = len(ap.skill_mgr.get_skills(execution)) == 12
        checks['chat_activate_allowed'] = 'activate' in ProductWebChatService._default_chat_tools()
        checks['role_activate_allowed'] = 'activate' in ROLE_ALLOWED_TOOLS
        try:
            skill_tools = await ap.tool_mgr.skill_tool_loader.get_tools()
            checks['activate_tool_present'] = 'activate' in [tool.name for tool in skill_tools]
        except Exception as exc:  # noqa: BLE001 - 记录而不是把静态失败伪装成通过
            checks['activate_tool_present'] = False
            result['activate_tool_error'] = f'{type(exc).__name__}: {exc}'
        try:
            chat_config = await ap.product_web_chat._build_chat_agent_config(execution)
            checks['chat_config_activate'] = 'activate' in (chat_config.get('allowed_tools') or [])
        except Exception as exc:  # noqa: BLE001
            checks['chat_config_activate'] = False
            result['chat_config_error'] = f'{type(exc).__name__}: {exc}'

        hit = await ap.product_web_chat._skill_context('写一份公文通知')
        checks['preloader_hits_gongwen'] = '【本轮已加载技能：公文写作（gongwen）' in (hit.get('text') or '')
        checks['preloader_has_snapshot'] = (hit.get('catalog') or {}).get('gongwen', {}).get('id') == 'gongwen'

        loader = HostToolLoader(ap)
        query = type('Query', (), {})()
        query.variables = {SKILL_CATALOG_KEY: hit.get('catalog')}
        query._execution_context = execution
        query.conversation_id = 'smoke-step9'
        await loader.initialize()
        try:
            listed = await loader.invoke_tool('skill_list', {}, query)
            checks['skill_list_contains_12'] = all(name in listed for name in names)
            for name in names:
                loaded = await loader.invoke_tool('skill_load', {'skill_id': name}, query)
                if not loaded.startswith('# '):
                    checks['skill_load_all'] = False
                    break
            else:
                checks['skill_load_all'] = True
            alias = await loader.invoke_tool('skill_load', {'skill_id': '21世纪资本论'}, query)
            checks['skill_load_old_alias'] = alias.startswith('# 21世纪资本论')
            chapter = await loader.invoke_tool(
                'skill_read_file',
                {'skill_id': '21世纪资本论', 'path': 'chapters/ch01.md'},
                query,
            )
            checks['skill_read_chapter'] = chapter.startswith('# 21世纪资本论 / chapters/ch01.md')
            templates = await loader.invoke_tool('doc_template_list', {}, query)
            checks['templates_8'] = '共 8 套模板' in templates
            rules = await loader.invoke_tool('doc_rules', {'topic': '公文格式'}, query)
            checks['rules_gbt9704'] = 'GB/T 9704-2012' in rules
        finally:
            await loader.shutdown()

        load_builtin_tools()
        generated = 0
        for tid, tpl in sorted(load_templates(force=True).items()):
            contents = {
                str(section.get('heading')): ['这是第 9 步模板生成冒烟正文。']
                for section in (tpl.get('outline') or [])
                if section.get('heading')
            }
            invocation = registry.invoke(
                'doc_from_template',
                {
                    'template': tid,
                    'title': f'第9步模板冒烟-{tid}',
                    'contents': contents,
                    'filename': f'smoke-tpl-{tid}',
                },
            )
            if invocation.status == 'ok':
                generated += 1
        checks['templates_generate_all'] = generated == 8

        prepared = await ap.product_writing.prepare_case(
            {
                'text': '写一份关于冬季培训的通知。',
                'profile': 'notice',
                'materials': [],
                'retrieval': False,
            }
        )
        case = ap.product_writing.cases.get(prepared['case_id'])
        checks['writing_case_records_skill'] = (case.get('skills') or [{}])[0].get('id') == 'gongwen'
        checks['writing_brief_injected'] = '【本轮已加载技能：公文写作（gongwen）' in (prepared.get('brief') or '')
        checks['profiles_10'] = len(load_profiles()) == 10
        result.update(
            {
                'root': str(root),
                'skills': names,
                'profiles': 10,
                'templates': 8,
                'templates_generated': generated,
                'rules': 7,
                'preloader': {
                    'id': hit.get('id'),
                    'name': hit.get('name'),
                    'reason': hit.get('reason'),
                    'chars': len(hit.get('text') or ''),
                },
                'checks': checks,
                'pass': all(checks.values()),
            }
        )
        return result
    except BaseException as exc:  # noqa: BLE001
        import traceback

        result['error'] = f'{type(exc).__name__}: {exc}'
        result['traceback'] = traceback.format_exc()[-4000:]
        return result
    finally:
        os.chdir(previous_cwd)
        if ap is not None:
            try:
                await ap.shutdown()
            except Exception:  # noqa: BLE001
                pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', default='')
    parser.add_argument('--keep-root', action='store_true')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--out', default='')
    args = parser.parse_args()
    root = Path(args.root).resolve() if args.root else Path(tempfile.mkdtemp(prefix='kb-next-step9-', dir='/tmp'))
    root.mkdir(parents=True, exist_ok=True)
    out_path = Path(args.out).resolve() if args.out else None

    async def runner():
        return await run(root, lambda message: print(message, flush=True))

    result = asyncio.run(runner())
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload + '\n', encoding='utf-8')
    if args.json:
        print(payload)
    else:
        print('CHECKS ' + json.dumps(result.get('checks', {}), ensure_ascii=False))
        if result.get('error'):
            print('ERROR ' + result['error'])
            print(result.get('traceback', ''))
        print('RESULT ' + ('PASS' if result.get('pass') else 'FAIL'))
    if not args.keep_root:
        import shutil

        shutil.rmtree(root, ignore_errors=True)
    return 0 if result.get('pass') else 1


if __name__ == '__main__':
    raise SystemExit(main())
