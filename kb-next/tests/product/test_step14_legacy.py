"""第 14 步：资料/附件 artifact 持久化、旧资料迁移与只读旧会话。"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from langbot.pkg.product.conversations import ProductConversationError
from langbot.pkg.product.files import ProductFileError, ProductFileService
from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.webchat import ProductChatError, ProductWebChatService


def _load_script(name: str):
    root = Path(__file__).resolve().parents[2]
    path = root / 'scripts' / f'{name}.py'
    spec = importlib.util.spec_from_file_location(f'kb_step14_{name}', path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_put_bytes_roundtrip_supersede_and_read_old_versions(tmp_path):
    service = ProductFileService(root=tmp_path / 'langbot-data')
    first = service.put_bytes('资料.txt', '第一版'.encode(), conversation_id='c1', role='input')
    assert first['path'] == 'artifact://资料.txt'
    assert first['stored'] is True
    assert first['content_ref'].startswith('artifacts/')
    assert service.read_bytes(first['artifact_id'])[1] == '第一版'.encode()
    assert service.put_bytes('资料.txt', '第一版'.encode(), conversation_id='c1', role='input') == first

    second = service.put_bytes('资料.txt', '第二版'.encode(), conversation_id='c1', role='input')
    assert second['artifact_id'] != first['artifact_id']
    assert service.get(first['artifact_id'])['superseded_by'] == second['artifact_id']
    # 被取代的旧版本字节仍可下载，历史消息附件不会断链。
    assert service.read_bytes(first['artifact_id'])[1] == '第一版'.encode()
    assert service.read_bytes(second['artifact_id'])[1] == '第二版'.encode()


def test_put_path_persist_keeps_bytes_after_source_removed(tmp_path):
    source = tmp_path / '生成.txt'
    source.write_bytes(b'generated')
    service = ProductFileService(root=tmp_path / 'langbot-data')
    record = service.put_path(source, conversation_id='c1', role='output', persist=True)
    assert record['stored'] is True
    source.unlink()
    assert service.read_bytes(record['artifact_id'])[1] == b'generated'


def test_put_bytes_rejects_oversize_and_bad_name(tmp_path):
    service = ProductFileService(root=tmp_path / 'langbot-data')
    with pytest.raises(ProductFileError):
        service.put_bytes('big.bin', b'x' * (30 * 1024 * 1024 + 1))
    with pytest.raises(ValueError):
        service.put_bytes('..', b'x')
    # 路径分隔符只保留文件名，不允许逃出 data/product。
    record = service.put_bytes('../../evil.txt', b'x')
    assert record['name'] == 'evil.txt'


def test_materials_migration_copies_bytes_text_and_archive(tmp_path):
    module = _load_script('migrate_legacy')
    legacy = tmp_path / 'legacy'
    product = tmp_path / 'product'
    old_text = '会议纪要正文\n第二段内容'
    session_dir = legacy / 'data' / 'agent_materials' / 's_demo'
    (session_dir / 'files').mkdir(parents=True)
    (session_dir / 'index.json').write_text(
        json.dumps(
            {
                'sid': 's_demo',
                'items': [
                    {
                        'id': 'm1',
                        'name': '会议纪要',
                        'kind': 'text',
                        'ext': '',
                        'chars': len(old_text),
                        'sha': hashlib.sha1(old_text.encode()).hexdigest()[:12],
                        'created': '2026-12-12 21:00:00',
                        'sid': 's_demo',
                        'enabled': True,
                        'chunks': old_text.split('\n'),
                    }
                ],
                'updated': '2026-12-12 21:00:00',
            },
            ensure_ascii=False,
        ),
        encoding='utf-8',
    )
    archive_dir = legacy / 'data' / 'agent_materials' / 'archive'
    (archive_dir / 'texts').mkdir(parents=True)
    archive_text = '档案正文'
    archive_file = archive_dir / 'texts' / 'a1.txt'
    archive_file.write_text(archive_text, encoding='utf-8')
    (archive_dir / 'index.json').write_text(
        json.dumps(
            {
                'items': [
                    {
                        'id': 'a1',
                        'name': '归档材料',
                        'kind': 'text',
                        'ext': '',
                        'chars': len(archive_text),
                        'sha': hashlib.sha1(archive_text.encode()).hexdigest()[:12],
                        'created': '2026-12-12 21:00:00',
                        'sid': 's_demo',
                        'text_path': str(archive_file),
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding='utf-8',
    )
    legacy_manifest_before = module._file_manifest(legacy / 'data' / 'agent_materials')

    first = module._migrate_materials(legacy, product)
    assert first['ok'] is True
    assert first['old_unchanged'] is True
    assert first['items'] == {'source': 2, 'new': 2, 'archive': 1, 'artifacts': 2}
    new_index = json.loads(
        (product / 'materials' / 's_demo' / 'index.json').read_text(encoding='utf-8')
    )
    item = new_index['items'][0]
    assert item['chunks'] == old_text.split('\n')
    assert item['enabled'] is True
    assert item['path'].startswith('artifact://')
    service = ProductFileService(root=product, env={**os.environ, 'KB_PROFILE': 'prod'})
    assert service.read_bytes(item['artifact_id'])[1] == old_text.encode()
    archive_index = json.loads(
        (product / 'materials' / 'archive' / 'index.json').read_text(encoding='utf-8')
    )
    assert archive_index['items'][0]['text_path'].startswith(str(product))
    assert Path(archive_index['items'][0]['text_path']).read_text(encoding='utf-8') == archive_text

    files_before_rerun = len(service.list())
    second = module._migrate_materials(legacy, product)
    assert second['ok'] is True
    assert second['old_unchanged'] is True
    assert module._file_manifest(legacy / 'data' / 'agent_materials') == legacy_manifest_before
    assert len(service.list()) == files_before_rerun


def test_legacy_attachment_importer_rerun_reuses_existing_artifacts(tmp_path):
    module = _load_script('migrate_legacy')
    legacy = tmp_path / 'legacy'
    inbox = legacy / 'data' / 'agent' / 'im_inbox'
    inbox.mkdir(parents=True)
    (inbox / 'a.docx').write_bytes(b'v1')
    (inbox / 'b.docx').write_bytes(b'v2')
    product = tmp_path / 'product'
    service = ProductFileService(root=product, env={**os.environ, 'KB_PROFILE': 'prod'})
    raw_items = [
        {'name': '测试.docx', 'kind': 'file', 'path': '/old/a.docx', 'size': 'bad'},
        {'name': '测试.docx', 'kind': 'file', 'path': '/old/b.docx', 'size': 2},
    ]
    first = module._LegacyAttachmentImporter(service, legacy)
    refs_first = first.refs('s1', raw_items)
    assert first.imported == 2
    assert len(service.list()) == 2

    second = module._LegacyAttachmentImporter(service, legacy)
    refs_second = second.refs('s1', raw_items)
    assert second.imported == 0
    assert len(service.list()) == 2
    assert [item['artifact_id'] for item in refs_second] == [
        item['artifact_id'] for item in refs_first
    ]


def test_legacy_helpers_truncate_source_and_find_recovered_attachment(tmp_path):
    module = _load_script('migrate_legacy')
    assert module._truncate_content('x' * 5000) == 'x' * 3997 + '...'
    assert module._source_for_channel('wechat') == 'wechat'
    assert module._source_for_channel('console') == 'legacy'
    inbox = tmp_path / 'data' / 'agent' / 'im_inbox'
    inbox.mkdir(parents=True)
    recovered = inbox / 'abc-测试.docx'
    recovered.write_bytes(b'docx')
    assert module._resolve_legacy_attachment(
        tmp_path, '/old/trim.openclaw/rag-stack/data/agent/im_inbox/abc-测试.docx'
    ) == recovered.resolve()
    assert module._resolve_legacy_attachment(tmp_path, '/missing/x.docx') is None


class _Workspace:
    async def get_local_execution_binding(self):
        return SimpleNamespace(workspace_uuid='ws-1', placement_generation=1)


class _LegacyConversations:
    def __init__(self) -> None:
        self.legacy = {
            'id': 's_old',
            'uuid': 's_old',
            'workspace_uuid': 'ws-1',
            'title': '旧会话',
            'kind': 'chat',
            'source': 'legacy',
            'material_sid': 's_old',
            'legacy': True,
            'read_only': True,
            'meta': None,
        }

    async def get(self, workspace_uuid, conversation_uuid):
        return self.legacy if conversation_uuid == 's_old' else None

    async def ensure(self, workspace_uuid, conversation_uuid=None, **kwargs):
        del workspace_uuid, conversation_uuid, kwargs
        raise AssertionError('不应为旧会话创建新行')

    async def touch(self, workspace_uuid, conversation_uuid, *, title=None):
        del workspace_uuid, conversation_uuid, title


def _service(tmp_path: Path) -> ProductWebChatService:
    service = ProductWebChatService(
        SimpleNamespace(workspace_service=_Workspace()),
        router=ProductRouter(),
        conversations=_LegacyConversations(),
    )
    service._file_service = ProductFileService(root=tmp_path / 'langbot-data')
    return service


async def test_legacy_conversation_is_read_only_for_stream_and_upload(tmp_path, monkeypatch):
    service = _service(tmp_path)
    with pytest.raises(ProductChatError, match='只读'):
        async for _event in service.stream_events('继续写', session_id='s_old'):
            pass
    with pytest.raises(ProductConversationError, match='只读'):
        await service.upload_attachment(
            session_id='s_old', filename='a.txt', data='正文'.encode(), mime_type='text/plain'
        )


async def test_upload_stores_bytes_and_indexes_material(tmp_path, monkeypatch):
    from kb_core import materials as kb_materials

    monkeypatch.setattr(kb_materials, 'BASE_DIR', str(tmp_path / 'materials'))
    service = _service(tmp_path)
    result = await service.upload_attachment(
        session_id=None,
        filename='汇报.txt',
        data='汇报正文\n第二段'.encode(),
        mime_type='text/plain',
    )
    attachment = result['attachment']
    assert attachment['artifact_id'].startswith('art_')
    assert attachment['material_added'] is True
    assert attachment['product_artifact_only'] is True
    draft_sid = str(result['draft_material_sid'])
    assert result['session'] is None
    assert draft_sid
    assert attachment['draft_material_sid'] == draft_sid
    assert service.read_file(attachment['artifact_id'])[1] == '汇报正文\n第二段'.encode()
    index = json.loads(
        (tmp_path / 'materials' / draft_sid / 'index.json').read_text(encoding='utf-8')
    )
    assert index['items'][0]['artifact_id'] == attachment['artifact_id']
    assert index['items'][0]['chunks'] == ['汇报正文\n第二段']
    marker = tmp_path / 'materials' / '_drafts' / f'{draft_sid}.json'
    assert marker.is_file()

    # 首条消息建会话后把草稿资料搬到正式会话，草稿目录清空。
    await service._adopt_draft_materials(
        {'uuid': 'conv-1', 'material_sid': 'conv-1'}, [attachment]
    )
    target = json.loads(
        (tmp_path / 'materials' / 'conv-1' / 'index.json').read_text(encoding='utf-8')
    )
    assert [item['name'] for item in target['items']] == ['汇报.txt']
    assert not (tmp_path / 'materials' / draft_sid).exists()
    assert service.file_service().get(attachment['artifact_id'])['conversation_id'] == 'conv-1'
    assert not marker.exists()


class _RecordingConversations:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.ensure_calls: list[str | None] = []

    async def get(self, workspace_uuid, conversation_uuid):
        del workspace_uuid
        return self.rows.get(conversation_uuid)

    async def ensure(self, workspace_uuid, conversation_uuid=None, **kwargs):
        self.ensure_calls.append(conversation_uuid)
        row = {
            'id': conversation_uuid,
            'uuid': conversation_uuid,
            'workspace_uuid': workspace_uuid,
            'title': kwargs.get('title') or '新对话',
            'kind': 'chat',
            'source': 'web',
            'material_sid': conversation_uuid,
            'legacy': False,
            'read_only': False,
        }
        self.rows[str(conversation_uuid)] = row
        return row

    async def touch(self, workspace_uuid, conversation_uuid, *, title=None):
        del workspace_uuid, conversation_uuid, title


async def test_upload_binds_client_session_id_instead_of_creating_orphan(tmp_path, monkeypatch):
    from kb_core import materials as kb_materials

    monkeypatch.setattr(kb_materials, 'BASE_DIR', str(tmp_path / 'materials'))
    conversations = _RecordingConversations()
    service = ProductWebChatService(
        SimpleNamespace(workspace_service=_Workspace()),
        router=ProductRouter(),
        conversations=conversations,
    )
    service._file_service = ProductFileService(root=tmp_path / 'langbot-data')
    result = await service.upload_attachment(
        session_id='client-chosen',
        filename='资料.txt',
        data='正文'.encode(),
        mime_type='text/plain',
    )
    assert conversations.ensure_calls == ['client-chosen']
    assert result['session']['uuid'] == 'client-chosen'
    assert (tmp_path / 'materials' / 'client-chosen' / 'index.json').is_file()


async def test_upload_rejects_large_image_that_agent_cannot_read(tmp_path, monkeypatch):
    from kb_core import materials as kb_materials

    monkeypatch.setattr(kb_materials, 'BASE_DIR', str(tmp_path / 'materials'))
    service = _service(tmp_path)
    with pytest.raises(ProductChatError, match='10MB'):
        await service.upload_attachment(
            session_id=None,
            filename='big.png',
            data=b'x' * (10 * 1024 * 1024 + 1),
            mime_type='image/png',
        )


async def test_reupload_product_only_record_backfills_agent_artifact(tmp_path, monkeypatch):
    from kb_core import materials as kb_materials

    monkeypatch.setattr(kb_materials, 'BASE_DIR', str(tmp_path / 'materials'))
    conversations = _RecordingConversations()
    service = ProductWebChatService(
        SimpleNamespace(workspace_service=_Workspace()),
        router=ProductRouter(),
        conversations=conversations,
    )
    service._file_service = ProductFileService(root=tmp_path / 'langbot-data')
    data = b'\x89PNG\r\n\x1a\nfake'
    first = await service.upload_attachment(
        session_id='s1', filename='pic.png', data=data, mime_type='image/png'
    )
    assert first['attachment']['product_artifact_only'] is True

    async def fake_create(name, payload, mime_type):
        del name, payload, mime_type
        return 'art_agent_123'

    async def fake_available(artifact_id):
        del artifact_id
        return False

    monkeypatch.setattr(service, '_create_agent_artifact', fake_create)
    monkeypatch.setattr(service, '_agent_artifact_available', fake_available)
    second = await service.upload_attachment(
        session_id='s1', filename='pic.png', data=data, mime_type='image/png'
    )
    assert second['attachment']['agent_artifact_id'] == 'art_agent_123'
    assert 'product_artifact_only' not in second['attachment']
    stored = service.file_service().get(second['attachment']['artifact_id'])
    assert stored['agent_artifact_id'] == 'art_agent_123'


async def test_adopt_rejects_non_issued_draft_ids(tmp_path, monkeypatch):
    from kb_core import materials as kb_materials

    monkeypatch.setattr(kb_materials, 'BASE_DIR', str(tmp_path / 'materials'))
    kb_materials.add_text('s_other', '别人的资料', '不应被搬走')
    service = _service(tmp_path)
    await service._adopt_draft_materials(
        {'uuid': 'conv-1', 'material_sid': 'conv-1'},
        [
            {'draft_material_sid': 's_other', 'material_added': True},
            {
                'draft_material_sid': 'draft-0123456789abcdef',
                'material_added': True,
            },
        ],
    )
    other = json.loads(
        (tmp_path / 'materials' / 's_other' / 'index.json').read_text(encoding='utf-8')
    )
    assert len(other['items']) == 1
    assert not (tmp_path / 'materials' / 'conv-1' / 'index.json').exists()


def test_attachment_notice_mentions_product_only_upload():
    notice = ProductWebChatService._attachment_notice(
        [
            {'name': '图片.png', 'product_artifact_only': True, 'material_added': False},
            {'name': '文档.docx', 'product_artifact_only': True, 'material_added': True},
            {'name': '附件.pdf', 'product_artifact_only': False},
        ]
    )
    assert '图片.png' in notice
    assert '文档.docx' not in notice
    assert '附件.pdf' not in notice
    assert ProductWebChatService._attachment_notice(
        [{'name': '文档.docx', 'material_added': True}]
    ) == ''


async def test_chat_runner_uses_agent_artifact_and_skips_product_only():
    calls = []

    class _AgentService:
        async def debug_agent(self, context, agent_uuid, payload, *, on_result=None, prompt_extra=''):
            del context, agent_uuid, on_result, prompt_extra
            calls.append(payload)
            return {'final_text': 'ok'}

    service = ProductWebChatService(
        SimpleNamespace(workspace_service=_Workspace(), agent_service=_AgentService()),
        router=ProductRouter(),
        conversations=_LegacyConversations(),
    )

    async def on_result(frame):
        del frame

    conversation = {'uuid': 'conv-1'}
    await service._default_chat_runner(
        {
            'context': SimpleNamespace(),
            'agent_uuid': 'agent-1',
            'text': '你好',
            'conversation': conversation,
            'attachments': [
                {'artifact_id': 'art-product', 'agent_artifact_id': 'art-agent'},
                {'artifact_id': 'art-product-2', 'product_artifact_only': True},
            ],
            'prompt_extra': '',
        },
        on_result,
    )
    assert calls[0]['artifact_ids'] == ['art-agent']

    calls.clear()
    await service._default_chat_runner(
        {
            'context': SimpleNamespace(),
            'agent_uuid': 'agent-1',
            'text': '你好',
            'conversation': conversation,
            'attachments': [{'artifact_id': 'art-product-2', 'product_artifact_only': True}],
            'prompt_extra': '',
        },
        on_result,
    )
    assert 'artifact_ids' not in calls[0]
