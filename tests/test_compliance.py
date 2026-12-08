"""合规检查回归（Q-42）：标准依据 / 跨章引用 / 术语一致。

锁住三件事：
  1. 0 个标准号的招标/规范类文稿必须被判不合规（这是 Q-42 的原始现场）；
  2. 公文类不要求标准号，不能误伤；
  3. 「定义了简称又混用」「缩写第一次出现没释义」要被点名。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tools.doc_check import compliance  # noqa: E402


def paras(texts):
    return [{'text': t, 'style': 'Normal', 'i': i} for i, t in enumerate(texts)]


def _long(text, times=6):
    return ' '.join([text] * times)


def t_zero_standards_fails():
    body = paras([
        '第一章 总则',
        _long('本文件适用于公司信息化项目的建设与管理，各部门应当遵照执行。'),
        '第二章 建设要求',
        _long('项目应当按照统一规划分步实施，做好过程记录与验收归档。'),
        '第三章 验收',
        _long('验收由信息部门组织，形成验收报告并留存备查。'),
    ])
    r = compliance(body, 'zhaobiao')
    assert r['ok'] is False, r
    assert r['dims']['标准依据']['count'] == 0
    assert any('标准' in g for g in r['gaps']), r['gaps']
    print('t_zero_standards_fails   ok  0 标准号被判不合规')


def t_good_doc_passes():
    body = paras([
        '第一章 总则',
        _long('本文件依据 GB/T 22239-2019 与 DL/T 5003 编制，见第 2 章所述要求。'),
        '第二章 技术要求',
        _long('系统应满足 GB/T 22239-2019 第三级要求，如表 2-1 所示；'
              '设备选型执行 DL/T 5003 的规定，详见第 3 章。'),
        '第三章 验收',
        _long('验收按 GB/T 22239-2019 与 NB/T 10001 执行，'
              '结果记入台账，前文所述指标一并复核，见第 2 章。'),
    ])
    r = compliance(body, 'guifan')
    assert r['ok'] is True, r
    assert r['dims']['标准依据']['ok'] and r['dims']['跨章引用']['ok']
    print('t_good_doc_passes       ok  有依据有承接判合规')


def t_gongwen_no_standard_ok():
    body = paras([
        _long('经研究，定于本周五召开信息化工作推进会，请相关人员按时参加。'),
        _long('会议材料请于会前报送信息中心，联系人：张工。'),
    ])
    r = compliance(body, 'gongwen')
    assert r['dims']['标准依据']['ok'] is True, r
    print('t_gongwen_no_standard_ok ok  公文不要求标准号，没误伤')


def t_term_mixing_flagged():
    body = paras([
        _long('国家电网公司（以下简称"国网公司"）负责本制度的组织实施。'),
        _long('国网公司应当每季度检查一次，检查结果报国网公司备案。'),
        _long('第三条 本制度由国家电网公司负责解释，国网公司各单位遵照执行。'),
    ])
    r = compliance(body, 'zhidu')
    assert r['dims']['术语一致']['ok'] is False, r['dims']
    assert any('混用' in g for g in r['gaps']), r['gaps']
    print('t_term_mixing_flagged   ok  全称/简称混用被点名')


def t_undefined_acronym_flagged():
    body = paras([
        _long('系统通过 SGTMS 平台统一受理工单，SGTMS 与 ERP 对接。'),
        _long('工单在 SGTMS 中流转，处理结果回写 SGTMS，ERP 侧同步更新。'),
    ])
    r = compliance(body, 'fangan')
    assert any('中文全称' in g for g in r['gaps']), r['gaps']
    print('t_undefined_acronym_flagged ok  未释义缩写被点名')


def t_check_document_exposes_compliance():
    """check_document 的返回值里必须有 compliance（交付报告要用）。"""
    import tempfile
    from docx import Document
    from tools.doc_check import check_document

    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, 't.docx')
    doc = Document()
    doc.add_heading('第一章 总则', level=1)
    for _ in range(6):
        doc.add_paragraph('本文件适用于公司信息化项目建设，各部门遵照执行。')
    doc.save(path)
    res = check_document(path, doc_type='zhidu')
    assert 'compliance' in res, res.keys()
    assert isinstance(res['compliance'].get('dims'), dict)
    print('t_check_document_exposes_compliance ok  check_document 带 compliance 字段')


if __name__ == '__main__':
    t_zero_standards_fails()
    t_good_doc_passes()
    t_gongwen_no_standard_ok()
    t_term_mixing_flagged()
    t_undefined_acronym_flagged()
    t_check_document_exposes_compliance()
    print('ALL PASS')
