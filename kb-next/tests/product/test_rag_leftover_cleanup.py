"""A-39：RAG 残留配置/模型/维护路径的边界。

- 新生成的 config.yaml（模板+产品默认）不再出现 vdb/pgvector/max_knowledge_bases 死配置；
- 旧 RAG 表模型仍在（迁移/旧数据兼容），不删生产表；
- 迁移历史文件保留，旧数据迁移不回归。
"""
from __future__ import annotations

from pathlib import Path

import yaml

from langbot.pkg.product.settings.generator import generate_config

ROOT = Path(__file__).resolve().parents[2]


def _all_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _all_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            yield from _all_keys(item)


def test_template_has_no_rag_config():
    cfg = yaml.safe_load(
        (ROOT / 'src' / 'langbot' / 'templates' / 'config.yaml').read_text(encoding='utf-8')
    )
    keys = set(_all_keys(cfg))
    assert 'vdb' not in keys
    assert 'pgvector' not in keys
    assert 'max_knowledge_bases' not in keys


def test_generated_config_for_new_data_root_has_no_rag_config(tmp_path):
    cfg = generate_config(data_root=tmp_path)
    keys = set(_all_keys(cfg))
    assert 'vdb' not in keys
    assert 'pgvector' not in keys
    assert 'max_knowledge_bases' not in keys
    # 其它非 RAG 的原生默认不能被误删
    assert cfg.get('plugin', {}).get('enable') is True
    assert cfg.get('database', {}).get('use') == 'sqlite'


def test_legacy_rag_models_and_migrations_are_kept():
    from langbot.pkg.entity.persistence import rag

    assert rag.KnowledgeBase.__tablename__ == 'knowledge_bases'
    assert rag.File.__tablename__ == 'knowledge_base_files'
    assert rag.Chunk.__tablename__ == 'knowledge_base_chunks'
    versions = ROOT / 'src' / 'langbot' / 'pkg' / 'persistence' / 'alembic' / 'versions'
    assert (versions / '0013_tenant_pgvector.py').is_file()
    assert (versions / '001a_pgvector_dimension_3072.py').is_file()
    assert (versions / '0055_pgvector_dimension_2048.py').is_file()
