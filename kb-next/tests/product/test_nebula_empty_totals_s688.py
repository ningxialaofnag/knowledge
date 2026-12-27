"""S-688：空库的关系图谱不能把生产快照 31,612 / 163,122 当兜底总数。"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

UNIVERSE_JS = [
    ROOT / 'kb-next/src/langbot/static_user/universe/universe.js',
    ROOT / 'static/universe/universe.js',
]


def test_relation_summary_falls_back_to_zero_not_production_snapshot():
    for path in UNIVERSE_JS:
        src = path.read_text(encoding='utf-8')
        # 0 是合法真实值（空库），不能用 || 丢掉；缺失也必须是 0，不能回落到旧生产方式。
        assert 'total_nodes || 31612' not in src, path
        assert 'total_edges || 163122' not in src, path
        assert 'total_nodes || 0' in src, path
        assert 'total_edges || 0' in src, path
        assert "data-view" not in src or "total_nodes || 31612" not in src
