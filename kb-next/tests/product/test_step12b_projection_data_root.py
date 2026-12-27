"""S-705：知识根模式下，产品模型设置必须投影到旧 worker 真正读取的 KB_DATA_DIR。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from langbot.pkg.product.settings.legacy_projection import render_legacy_worker_config


def _make_product_db(product_root: Path) -> None:
    product_root.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(product_root / 'langbot.db') as conn:
        conn.execute(
            'create table model_providers (uuid text, name text, requester text, base_url text, api_keys text)'
        )
        conn.execute('create table llm_models (uuid text, provider_uuid text, name text, prefered_ranking int)')
        conn.execute('create table workspace_metadata (workspace_uuid text, key text, value text)')
        conn.execute('create table product_schema_meta (key text primary key, value_json text, updated_at text)')
        conn.execute(
            'insert into model_providers values (?,?,?,?,?)',
            (
                'p1',
                'knowledgehub-deepseek',
                'deepseek-chat-completions',
                'https://api.deepseek.com',
                json.dumps(['sk-test-secret']),
            ),
        )
        conn.execute('insert into llm_models values (?,?,?,?)', ('uuid-chat', 'p1', 'deepseek-chat', 2))
        conn.execute('insert into llm_models values (?,?,?,?)', ('uuid-reasoner', 'p1', 'deepseek-reasoner', 1))
        conn.execute('insert into workspace_metadata values (?,?,?)', ('w1', 'starred_llm_model', 'uuid-reasoner'))
        conn.commit()


def test_default_projection_uses_kb_data_dir_not_legacy_program_root(tmp_path, monkeypatch) -> None:
    product_root = tmp_path / 'product'
    repo_root = tmp_path / 'repo'
    data_root = tmp_path / 'kb-root' / '系统数据'
    (data_root / 'config').mkdir(parents=True)
    (data_root / 'config' / 'system.json').write_text(
        json.dumps({'ai': {'model': 'old', 'temperature': 0.2}}), encoding='utf-8'
    )
    repo_root.mkdir()
    _make_product_db(product_root)

    # 与 Windows/macOS 服务实际环境一致：KB_ROOT 是程序/旧仓库根，
    # KB_DATA_DIR 才是 S-616 知识根里的系统数据目录。
    monkeypatch.setenv('KB_ROOT', str(repo_root))
    monkeypatch.setenv('KB_DATA_DIR', str(data_root))

    result = render_legacy_worker_config(product_data_root=product_root)

    models_path = data_root / 'config' / 'models.json'
    system_path = data_root / 'config' / 'system.json'
    assert Path(result['models_path']) == models_path
    assert Path(result['system_path']) == system_path
    assert models_path.is_file() and system_path.is_file()
    models = json.loads(models_path.read_text(encoding='utf-8'))
    system = json.loads(system_path.read_text(encoding='utf-8'))
    assert models['providers']['deepseek']['models'] == ['deepseek-chat', 'deepseek-reasoner']
    assert system['ai'] == {'model': 'deepseek-reasoner', 'temperature': 0.2}
    assert not (repo_root / 'data' / 'config' / 'models.json').exists()
    assert not (repo_root / 'data' / 'config' / 'system.json').exists()
