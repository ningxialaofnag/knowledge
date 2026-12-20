#!/usr/bin/env python3
"""第 14 步真实 boot 冒烟：旧会话/资料/附件迁移 + 上传/生成/下载 + 重启持久化。

全程使用临时旧数据副本与临时产品数据根，不触碰生产 rag-stack；真实 DeepSeek
密钥只从旧配置副本在进程内解密，不打印、不落证据。
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
REAL_LEGACY = Path('/vol2/@appdata/trim.knowledgehub/rag-stack')
COPY_FILES = ('models.json', '.models_secret', 'system.json')


def _copy_legacy(target: Path) -> None:
    config = target / 'data' / 'config'
    config.mkdir(parents=True, exist_ok=True)
    for rel in ('sources', 'outputs', 'agent-home'):
        (target / rel).mkdir(parents=True, exist_ok=True)
    for name in COPY_FILES:
        source = REAL_LEGACY / 'data' / 'config' / name
        if not source.is_file():
            raise RuntimeError(f'缺少真实旧配置 {source}')
        shutil.copy2(source, config / name)
    legacy_agent = target / 'data' / 'agent'
    legacy_agent.mkdir(parents=True, exist_ok=True)
    for name in ('agent.db', 'agent.db-wal', 'agent.db-shm'):
        source = REAL_LEGACY / 'data' / 'agent' / name
        if source.is_file():
            shutil.copy2(source, legacy_agent / name)
    for name in ('im_inbox', 'attachments'):
        source = REAL_LEGACY / 'data' / 'agent' / name
        if source.is_dir():
            shutil.copytree(source, legacy_agent / name)
    shutil.copytree(
        REAL_LEGACY / 'data' / 'agent_materials',
        target / 'data' / 'agent_materials',
    )


def _migration_env(legacy: Path, product: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            'LANGBOT_DATA_ROOT': str(product),
            'KB_ROOT': str(legacy),
            'KB_DATA_DIR': str(legacy / 'data'),
            'KB_SOURCES_DIR': str(legacy / 'sources'),
            'KB_OUTPUT_DIR': str(legacy / 'outputs'),
            'KB_AGENT_HOME': str(legacy / 'agent-home'),
            'KB_MATERIALS_DIR': str(product / 'materials'),
            'PLUGIN__ENABLE': 'false',
            'BOX__ENABLED': 'false',
            'API__HOST': '127.0.0.1',
            'API__PORT': '18899',
            'SYSTEM__ENABLE_ACCESS_CONTROL': 'false',
        }
    )
    return env


def _run_script(script: str, args: list[str], env: dict[str, str]) -> dict:
    completed = subprocess.run(
        [sys.executable, str(ROOT / 'scripts' / script), *args],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f'{script} 退出 {completed.returncode}: {completed.stderr[-2000:]}'
        )
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f'{script} 输出不是 JSON: {completed.stdout[-1000:]}') from exc


def _docx_bytes() -> bytes:
    from docx import Document

    document = Document()
    document.add_paragraph('第 14 步上传验收正文：知识中枢会话附件与资料区。')
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _data_manifest(root: Path) -> dict:
    rows = []
    total = 0
    for path in sorted(root.rglob('*')):
        if not path.is_file():
            continue
        # SQLite -shm 是连接共享内存文件，任何只读连接都会重建它；数据文件
        # （agent.db/-wal）才是“旧库未被改动”的对照对象。
        if path.name.endswith('-shm'):
            continue
        data = path.read_bytes()
        total += len(data)
        rows.append(f'{path.relative_to(root).as_posix()}\t{len(data)}\t{hashlib.sha256(data).hexdigest()}')
    return {
        'files': len(rows),
        'bytes': total,
        'sha256': hashlib.sha256('\n'.join(rows).encode('utf-8')).hexdigest(),
    }


def _product_file_count(product: Path) -> int:
    path = product / 'product_files' / 'index.json'
    if not path.is_file():
        return 0
    payload = json.loads(path.read_text(encoding='utf-8'))
    files = payload.get('files') if isinstance(payload, dict) else []
    return len(files) if isinstance(files, list) else 0


def _sse_events(body: str) -> list[dict]:
    events = []
    for line in body.splitlines():
        if not line.startswith('data: '):
            continue
        try:
            item = json.loads(line[6:])
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            events.append(item)
    return events


async def run(base: Path) -> dict:
    legacy = base / 'legacy'
    product = base / 'product'
    _copy_legacy(legacy)
    product.mkdir(parents=True, exist_ok=True)
    env = _migration_env(legacy, product)
    os.environ.update(env)
    result: dict = {'checks': {}}
    checks = result['checks']

    old_agent_manifest = _data_manifest(legacy / 'data' / 'agent')
    old_material_manifest = _data_manifest(legacy / 'data' / 'agent_materials')

    models = _run_script(
        'migrate_legacy.py',
        ['models', '--legacy-root', str(legacy), '--product-data-root', str(product), '--json'],
        env,
    )
    checks['models_migration_ok'] = bool(models.get('ok'))

    sessions_1 = _run_script(
        'migrate_legacy.py',
        ['sessions', '--legacy-root', str(legacy), '--product-data-root', str(product), '--json'],
        env,
    )
    files_after_sessions_1 = _product_file_count(product)
    sessions_2 = _run_script(
        'migrate_legacy.py',
        ['sessions', '--legacy-root', str(legacy), '--product-data-root', str(product), '--json'],
        env,
    )
    files_after_sessions_2 = _product_file_count(product)
    checks['sessions_source_counts'] = sessions_1.get('source_counts') == {
        'sessions': 247,
        'messages': 1577,
        'attachments': 13,
        'summaries': 32,
    }
    checks['sessions_imported_counts'] = (
        sessions_1.get('product_counts', {}).get('legacy_conversations') == 247
        and sessions_1.get('product_counts', {}).get('legacy_messages') == 1577
        and sessions_1.get('product_counts', {}).get('legacy_read_only') == 247
    )
    checks['sessions_idempotent'] = (
        sessions_2.get('imported', {}).get('sessions_created') == 0
        and sessions_2.get('imported', {}).get('messages_created') == 0
        and sessions_2.get('imported', {}).get('attachments') == 0
        and sessions_2.get('product_counts') == sessions_1.get('product_counts')
        and files_after_sessions_1 == files_after_sessions_2
    )
    checks['sessions_missing_attachment_reported'] = any(
        item.get('reason') == 'attachment_missing' for item in sessions_1.get('failures', [])
    )
    result['sessions_1'] = {
        key: sessions_1.get(key)
        for key in (
            'source_counts',
            'imported',
            'skipped',
            'product_counts',
            'source_changed_during_migration',
        )
    }
    result['sessions_1_failures'] = sessions_1.get('failures', [])

    materials_1 = _run_script(
        'migrate_legacy.py',
        ['materials', '--legacy-root', str(legacy), '--product-data-root', str(product), '--json'],
        env,
    )
    files_after_materials_1 = _product_file_count(product)
    materials_2 = _run_script(
        'migrate_legacy.py',
        ['materials', '--legacy-root', str(legacy), '--product-data-root', str(product), '--json'],
        env,
    )
    files_after_materials_2 = _product_file_count(product)
    checks['materials_counts'] = materials_1.get('items') == {
        'source': 7,
        'new': 7,
        'archive': 3,
        'artifacts': 7,
    }
    checks['materials_old_unchanged'] = (
        materials_1.get('old_unchanged') is True and materials_2.get('old_unchanged') is True
    )
    checks['materials_no_mismatch'] = (
        materials_1.get('failures') == [] and materials_1.get('mismatches') == []
    )
    checks['materials_rerun_index_stable'] = files_after_materials_1 == files_after_materials_2
    result['materials_1'] = {
        'items': materials_1.get('items'),
        'old_unchanged': materials_1.get('old_unchanged'),
        'failures': materials_1.get('failures'),
        'mismatches': materials_1.get('mismatches'),
    }

    v8 = _run_script(
        'check_migration.py',
        ['--legacy-root', str(legacy), '--product-data-root', str(product), '--json'],
        env,
    )
    checks['check_migration_pass'] = bool(v8.get('ok'))
    result['v8'] = v8

    from quart.datastructures import FileStorage

    from langbot.pkg.core import boot
    from langbot.pkg.product.files import ProductFileService
    from langbot.pkg.provider.tools.loaders.host import HostToolLoader

    ap = None
    try:
        ap = await boot.make_app(asyncio.get_running_loop())
        webchat = ap.product_web_chat
        client = ap.http_ctrl.quart_app.test_client()
        file_service = webchat.file_service()
        checks['file_service_ap_matches'] = isinstance(file_service, ProductFileService)
        checks['materials_root_configured'] = str(
            getattr(__import__('kb_core.config', fromlist=['KB_MATERIALS_DIR']), 'KB_MATERIALS_DIR')
        ) == str(product / 'materials')

        sessions_response = await client.get('/api/chat/sessions?limit=200')
        sessions_body = await sessions_response.get_json()
        listed = sessions_body.get('sessions', [])
        checks['legacy_sessions_api'] = (
            sessions_response.status_code == 200
            and len(listed) == 200
            and all(item.get('legacy') and item.get('read_only') for item in listed)
        )
        result['legacy_sessions_listed'] = len(listed)

        with sqlite3.connect(f'file:{product / "langbot.db"}?mode=ro', uri=True) as conn:
            row = conn.execute(
                'select conversation_id from transcript '
                "where attachment_refs_json is not null and attachment_refs_json != '' "
                'and conversation_id in (select uuid from product_conversations where legacy = 1) '
                'limit 1'
            ).fetchone()
        legacy_with_attachment = str(row[0]) if row else ''
        result['legacy_with_attachment'] = legacy_with_attachment
        if legacy_with_attachment:
            legacy_history = await client.get(
                f'/api/chat/history?session_id={legacy_with_attachment}'
            )
            legacy_history_body = await legacy_history.get_json()
            legacy_messages = legacy_history_body.get('messages', [])
            attachments_seen = [
                ref
                for message in legacy_messages
                for ref in (message.get('attachments') or [])
                if ref.get('artifact_id')
            ]
            checks['legacy_history_readable'] = (
                legacy_history.status_code == 200
                and bool(legacy_messages)
                and legacy_history_body.get('session', {}).get('read_only') is True
            )
            checks['legacy_attachment_refs_imported'] = bool(attachments_seen)
            if attachments_seen:
                artifact_id = str(attachments_seen[0]['artifact_id'])
                download = await client.get(f'/api/chat/file?artifact_id={artifact_id}')
                checks['legacy_attachment_downloadable'] = (
                    download.status_code == 200
                    and len(await download.get_data()) == int(attachments_seen[0].get('size') or 0)
                )
        else:
            checks['legacy_history_readable'] = False
            checks['legacy_attachment_refs_imported'] = False
            checks['legacy_attachment_downloadable'] = False

        legacy_target_id = str(listed[0]['uuid'])
        with sqlite3.connect(f'file:{product / "langbot.db"}?mode=ro', uri=True) as conn:
            legacy_updated_before = conn.execute(
                'select updated_at, title from product_conversations where uuid = ?',
                (legacy_target_id,),
            ).fetchone()
        legacy_stream = await client.post(
            '/api/chat/stream',
            json={'text': '继续这个旧会话', 'session_id': legacy_target_id},
        )
        legacy_stream_body = (await legacy_stream.get_data()).decode('utf-8')
        with sqlite3.connect(f'file:{product / "langbot.db"}?mode=ro', uri=True) as conn:
            legacy_updated_after = conn.execute(
                'select updated_at, title from product_conversations where uuid = ?',
                (legacy_target_id,),
            ).fetchone()
        checks['legacy_stream_rejected'] = (
            legacy_stream.status_code == 200
            and '旧版会话为只读' in legacy_stream_body
            and '"status":"error"' in legacy_stream_body
            and legacy_updated_before == legacy_updated_after
        )

        created = await client.post('/api/chat/session', json={'title': '第14步新会话'})
        created_body = await created.get_json()
        new_session_id = str(created_body.get('session', {}).get('uuid') or '')
        checks['new_session_created'] = bool(new_session_id)

        docx_data = _docx_bytes()
        upload = await client.post(
            '/api/chat/upload',
            form={'session_id': new_session_id},
            files={'file': FileStorage(stream=io.BytesIO(docx_data), filename='上传验收.docx')},
        )
        upload_body = await upload.get_json()
        result['upload_response'] = {
            'status': upload.status_code,
            'ok': upload_body.get('ok'),
            'attachment': upload_body.get('attachment'),
            'material_id': (upload_body.get('material') or {}).get('id'),
        }
        upload_error = str(upload_body.get('error') or '')
        checks['upload_ok'] = upload.status_code == 200 and upload_body.get('ok') is True
        if upload_error:
            result['upload_error'] = upload_error
        attachment = upload_body.get('attachment') or {}
        upload_artifact_id = str(attachment.get('artifact_id') or '')
        if upload_artifact_id:
            record = file_service.get(upload_artifact_id)
            checks['upload_bytes_persisted'] = bool(
                record and record.get('stored') and record.get('content_ref')
            )
            checks['upload_bytes_match'] = bool(
                file_service.read_bytes(upload_artifact_id)[1] == docx_data
            )
            downloaded = await client.get(f'/api/chat/file?artifact_id={upload_artifact_id}')
            checks['upload_download_match'] = bool(
                downloaded.status_code == 200 and (await downloaded.get_data()) == docx_data
            )
            material_index = product / 'materials' / new_session_id / 'index.json'
            uploaded_material = None
            if material_index.is_file():
                payload = json.loads(material_index.read_text(encoding='utf-8'))
                items = payload.get('items') or []
                uploaded_material = next(
                    (
                        item
                        for item in items
                        if item.get('artifact_id') == upload_artifact_id
                    ),
                    None,
                )
            checks['upload_indexed_in_materials'] = bool(
                uploaded_material
                and uploaded_material.get('enabled') is True
                and any('第 14 步上传验收正文' in str(chunk) for chunk in uploaded_material.get('chunks') or [])
            )
            checks['upload_agent_artifact_created'] = bool(attachment.get('agent_artifact_id'))
        else:
            checks['upload_bytes_persisted'] = False
            checks['upload_bytes_match'] = False
            checks['upload_download_match'] = False
            checks['upload_indexed_in_materials'] = False
            checks['upload_agent_artifact_created'] = False

        # 真实对话：新会话、附件引用、模型回答、transcript 落库。
        stream = await client.post(
            '/api/chat/stream',
            json={
                'text': '只回复两个字：收到',
                'session_id': new_session_id,
                'attachments': [attachment] if attachment else [],
            },
        )
        stream_body = (await stream.get_data()).decode('utf-8')
        checks['chat_stream_ok'] = bool(
            stream.status_code == 200
            and '"type":"text_delta"' in stream_body
            and '"type":"run_end"' in stream_body
            and '"status":"completed"' in stream_body
        )
        history = await client.get(f'/api/chat/history?session_id={new_session_id}')
        history_body = await history.get_json()
        messages = history_body.get('messages', [])
        result['new_history'] = [
            {
                'role': item.get('role'),
                'content': str(item.get('content') or '')[:200],
                'attachments': len(item.get('attachments') or []),
            }
            for item in messages
        ]
        checks['new_history_persisted'] = bool(
            any(item.get('role') == 'user' for item in messages)
            and any(
                item.get('role') == 'assistant' and str(item.get('content') or '').strip()
                for item in messages
            )
        )
        new_attachment_refs = [
            ref
            for item in messages
            if item.get('role') == 'user'
            for ref in (item.get('attachments') or [])
            if isinstance(ref, dict)
        ]
        checks['new_history_has_attachment'] = bool(new_attachment_refs)
        if new_attachment_refs:
            agent_ref_id = str(
                new_attachment_refs[0].get('ref') or new_attachment_refs[0].get('artifact_id') or ''
            )
            history_download = await client.get(
                f'/api/chat/file?artifact_id={agent_ref_id}'
            )
            checks['new_history_attachment_downloadable'] = bool(
                history_download.status_code == 200
                and (await history_download.get_data()) == docx_data
            )
            checks['new_history_attachment_same_id'] = agent_ref_id == upload_artifact_id
        else:
            checks['new_history_attachment_downloadable'] = False
            checks['new_history_attachment_same_id'] = False

        # 旧前端流程：还没会话就上传（不带 session_id），首条消息建会话后
        # 资料必须搬到新会话，不能生成孤儿会话或让资料区缺文件。
        with sqlite3.connect(f'file:{product / "langbot.db"}?mode=ro', uri=True) as conn:
            conversation_count_before_draft = conn.execute(
                'select count(*) from product_conversations'
            ).fetchone()[0]
        draft_upload = await client.post(
            '/api/chat/upload',
            files={'file': FileStorage(stream=io.BytesIO(docx_data), filename='旧前端草稿.docx')},
        )
        draft_body = await draft_upload.get_json()
        draft_attachment = draft_body.get('attachment') or {}
        checks['old_frontend_upload_without_session'] = bool(
            draft_upload.status_code == 200
            and draft_body.get('ok') is True
            and draft_body.get('session') is None
            and draft_attachment.get('draft_material_sid')
        )
        draft_stream = await client.post(
            '/api/chat/stream',
            json={
                'text': '只回复一个字：好',
                'attachments': [draft_attachment] if draft_attachment else [],
            },
        )
        draft_stream_body = (await draft_stream.get_data()).decode('utf-8')
        draft_events = _sse_events(draft_stream_body)
        draft_session_id = ''
        for event in draft_events:
            if event.get('type') == 'session':
                draft_session_id = str(event.get('session_id') or '')
                break
        checks['old_frontend_stream_ok'] = bool(
            draft_stream.status_code == 200
            and draft_session_id
            and any(
                event.get('type') == 'run_end' and event.get('status') == 'completed'
                for event in draft_events
            )
        )
        draft_index = product / 'materials' / draft_session_id / 'index.json'
        checks['old_frontend_draft_material_adopted'] = bool(
            draft_session_id
            and draft_index.is_file()
            and any(
                item.get('name') == '旧前端草稿.docx'
                for item in (json.loads(draft_index.read_text(encoding='utf-8')).get('items') or [])
            )
        )
        with sqlite3.connect(f'file:{product / "langbot.db"}?mode=ro', uri=True) as conn:
            conversation_count_after_draft = conn.execute(
                'select count(*) from product_conversations'
            ).fetchone()[0]
        checks['old_frontend_no_orphan_session'] = (
            conversation_count_after_draft == conversation_count_before_draft + 1
        )
        result['draft_session_id'] = draft_session_id

        # 生成文件：真实 Host 工具写 KB_OUTPUT_DIR → 登记 artifact + 持久化字节。
        loader = HostToolLoader(ap)
        await loader.initialize()
        query = SimpleNamespace(
            variables={'conversation_id': new_session_id},
            conversation_id=new_session_id,
        )
        try:
            content = await loader.invoke_tool(
                'doc_write',
                {
                    'title': '第14步生成验收',
                    'sections': [
                        {'heading': '一、概述', 'paragraphs': ['由 Host 工具生成并登记 artifact。']}
                    ],
                    'filename': 'step14-generated',
                },
                query,
            )
        finally:
            await loader.shutdown()
        host_files = query.variables.get('_host_tool_files') or []
        result['generated_content'] = str(content)[:200]
        generated_artifact_id = (
            str(host_files[0].get('artifact_id') or '') if host_files else ''
        )
        checks['generate_tool_ok'] = bool(
            not str(content).startswith('ERROR') and generated_artifact_id
        )
        if generated_artifact_id:
            generated_record = file_service.get(generated_artifact_id)
            checks['generated_bytes_persisted'] = bool(
                generated_record
                and generated_record.get('stored')
                and generated_record.get('role') == 'output'
            )
            generated_download = await client.get(
                f'/api/chat/file?artifact_id={generated_artifact_id}'
            )
            checks['generated_downloadable'] = bool(
                generated_download.status_code == 200
                and len(await generated_download.get_data()) > 0
            )
        else:
            checks['generated_bytes_persisted'] = False
            checks['generated_downloadable'] = False

        await ap.shutdown()
        ap = None

        # 重启后历史/附件/生成文件仍在。
        ap2 = await boot.make_app(asyncio.get_running_loop())
        try:
            webchat2 = ap2.product_web_chat
            client2 = ap2.http_ctrl.quart_app.test_client()
            file_service2 = webchat2.file_service()
            restarted_history = await client2.get(
                f'/api/chat/history?session_id={new_session_id}'
            )
            restarted_body = await restarted_history.get_json()
            restarted_messages = restarted_body.get('messages', [])
            checks['restart_history_persisted'] = bool(
                restarted_history.status_code == 200
                and any(item.get('role') == 'assistant' for item in restarted_messages)
            )
            if upload_artifact_id:
                restarted_download = await client2.get(
                    f'/api/chat/file?artifact_id={upload_artifact_id}'
                )
                checks['restart_upload_downloadable'] = bool(
                    restarted_download.status_code == 200
                    and (await restarted_download.get_data()) == docx_data
                )
            else:
                checks['restart_upload_downloadable'] = False
            if generated_artifact_id:
                restarted_generated = await client2.get(
                    f'/api/chat/file?artifact_id={generated_artifact_id}'
                )
                checks['restart_generated_downloadable'] = bool(
                    restarted_generated.status_code == 200
                    and len(await restarted_generated.get_data()) > 0
                )
                checks['restart_file_index_persisted'] = bool(
                    file_service2.get(generated_artifact_id)
                )
            else:
                checks['restart_generated_downloadable'] = False
                checks['restart_file_index_persisted'] = False
        finally:
            await ap2.shutdown()

        checks['old_agent_data_unchanged'] = _data_manifest(legacy / 'data' / 'agent') == old_agent_manifest
        checks['old_material_data_unchanged'] = (
            _data_manifest(legacy / 'data' / 'agent_materials') == old_material_manifest
        )
        result['pass'] = all(checks.values())
        return result
    finally:
        if ap is not None:
            try:
                await ap.shutdown()
            except Exception:  # noqa: BLE001
                pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--out', default='')
    args = parser.parse_args()
    original_stdout = sys.stdout
    if args.json:
        sys.stdout = sys.stderr
    try:
        with tempfile.TemporaryDirectory(prefix='kb-next-step14-') as tmp:
            result = asyncio.run(run(Path(tmp)))
    finally:
        sys.stdout = original_stdout
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print('OK' if result['pass'] else 'FAIL')
        for name, value in result['checks'].items():
            if not value:
                print(f'  FAIL: {name}')
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
