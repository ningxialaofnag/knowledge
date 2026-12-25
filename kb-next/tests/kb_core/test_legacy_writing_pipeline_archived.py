from pathlib import Path

import pytest

from kb_core.writing import pipeline
from kb_core.writing import revise as RV

KB_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = KB_ROOT.parent


def test_legacy_six_step_run_task_fails_closed_without_packing():
    with pytest.raises(pipeline.LegacyWritingPipelineError, match='已归档'):
        pipeline.run_task('写一份通知')
    source = (KB_ROOT / 'src' / 'kb_core' / 'writing' / 'pipeline.py').read_text(
        encoding='utf-8'
    )
    assert 'P.pack' not in source and '_report(' not in source
    assert 'LegacyWritingPipelineError' in source


def test_legacy_revise_does_not_replace_body_with_advice_sentence():
    text = '经费预算600万元。'
    audit = {'rows': [{
        '原文片段': text,
        '规范原文': '经费超过500万元须上会',
        '不符合点': '数值不一致',
        '修改建议': '建议将600万元改为500万元，并补充会议纪要依据。',
        '来源库': '内部私有库',
    }]}
    revised = RV.revise(text, audit)
    assert revised['text'] == text
    assert revised['applied'] == 0
    assert '建议' not in revised['text']
    assert revised['skipped'][0]['reason'] == '修改建议是操作指令，不能直接当作正文替换'


def test_archived_contract_points_to_current_a1_a8_flow():
    doc = (REPO_ROOT / 'docs' / 'WRITING_V2_CONTRACT.md').read_text(encoding='utf-8')
    head = '\n'.join(doc.splitlines()[:12])
    assert '已归档' in head
    assert 'A1–A8' in head
    assert 'LegacyWritingPipelineError' in head
    assert '唯一接口约定' not in head
