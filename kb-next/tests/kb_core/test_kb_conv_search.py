from __future__ import annotations

import json

from kb_core import config


def _write_day(root, day, rows):
    (root / f'{day}.json').write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')


def test_kb_conv_search_finds_doubao_snippets_and_digest(tmp_path, monkeypatch):
    from kb_core.tools.registry import load_builtin_tools, registry

    load_builtin_tools()
    conv = tmp_path / '对话记录'
    conv.mkdir()
    _write_day(
        conv,
        '2026-12-28',
        [
            {'session': 'doubao:1', 'role': 'user', 'time': '09:00:00', 'text': '帮我整理Mac清理清单'},
            {'session': 'doubao:1', 'role': 'assistant', 'time': '09:00:05', 'text': '可以先清废纸篓'},
            {'session': 'dsh:abc', 'role': 'user', 'time': '10:00:00', 'text': '修复自动升级按钮'},
        ],
    )
    monkeypatch.setattr(config, 'KB_CONV_DIR', str(conv))

    snippets = registry.invoke(
        'kb_conv_search',
        {'query': 'Mac 清理', 'source': '豆包', 'date': '2026-12-28'},
    )
    assert snippets.status == 'ok', snippets.error
    assert '帮我整理Mac清理清单' in snippets.content
    assert '修复自动升级按钮' not in snippets.content

    digest = registry.invoke(
        'kb_conv_search',
        {'source': 'doubao', 'date': '2026-12-28', 'mode': 'digest'},
    )
    assert digest.status == 'ok', digest.error
    assert '豆包 2 条' in digest.content
    assert '09:00:00' in digest.content

    none = registry.invoke(
        'kb_conv_search',
        {'query': '不存在的词', 'date': '2026-12-28'},
    )
    assert none.status == 'ok'
    assert '没有找到' in none.content


def test_library_overview_names_conversation_sources_and_tool(tmp_path, monkeypatch):
    from kb_core import library_overview as lo

    conv = tmp_path / '对话记录'
    conv.mkdir()
    _write_day(
        conv,
        '2026-12-28',
        [{'session': 'doubao:1', 'role': 'user', 'time': '09:00:00', 'text': '你好'}],
    )
    monkeypatch.setattr(config, 'KB_CONV_DIR', str(conv))
    monkeypatch.setattr(config, 'KNOWLEDGE_ROOT', str(tmp_path))
    monkeypatch.setattr(config, 'KB_SOURCES_ROOT', str(tmp_path / '原件库'))
    try:
        import kb_core.wiki_engine as wiki_engine

        monkeypatch.setattr(wiki_engine, 'stats', lambda: {'sources': 3, 'chunks': 9})
    except Exception:
        pass

    text = lo.build_overview(refresh=True)
    assert '豆包' in text and 'kb_conv_search' in text and 'kb_search' in text
    assert '2026-12-28' in text and '豆包 1 条' in text
    assert '没有权限访问豆包' in text
