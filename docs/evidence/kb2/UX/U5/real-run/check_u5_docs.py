from __future__ import annotations

import json
from pathlib import Path

from docx import Document

ROOT = Path('/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/UX/U5')
PROMO_EXPECTED = ['是什么', '解决什么问题', '能带来什么', '怎么做到', '怎么开始']
PROMO_FORBIDDEN = [
    'LangBot', '朗布特', 'DSH', '工作概况', '主要做法', '成效与数据',
    '存在问题', '下一年度打算', '待确认', '待定', '待补', '占位',
    '还需要补齐', '尚未具备', '【',
]
FORMAL_EXPECTED = ['通知缘由', '有关事项', '工作要求', '联系方式']
FORMAL_FORBIDDEN = ['待确认', '待定', '待补', '占位', '【', '无检索依据']


def first_style(p):
    run = p.runs[0] if p.runs else None
    return {
        'font': run.font.name if run else None,
        'size': run.font.size.pt if run and run.font.size else None,
        'bold': run.bold if run else None,
        'color': str(run.font.color.rgb) if run and run.font.color and run.font.color.rgb else None,
    }


def check_promo(path: Path, label: str) -> dict:
    doc = Document(str(path))
    paras = [p for p in doc.paragraphs if p.text.strip()]
    text = '\n'.join(p.text.strip() for p in paras)
    plain = text.replace('\n', '').replace(' ', '')
    headings = [p.text.strip() for p in paras if p.style.name.startswith('Heading')]
    title = paras[0]
    h1 = next((p for p in paras if p.text.strip() == '是什么'), None)
    body = next((p for p in paras[1:] if not p.style.name.startswith('Heading')), None)
    section = doc.sections[0]
    checks = {
        'five_customer_headings': headings == PROMO_EXPECTED,
        'length_1200_1600': 1200 <= len(plain) <= 1600,
        'no_forbidden_terms': all(text.count(item) == 0 for item in PROMO_FORBIDDEN),
        'title_24pt_blue_bold': (
            first_style(title)['size'] == 24
            and first_style(title)['bold'] is True
            and first_style(title)['color'] == '1F3A5F'
        ),
        'heading_15pt_blue_bold': bool(h1) and (
            first_style(h1)['size'] == 15
            and first_style(h1)['bold'] is True
            and first_style(h1)['color'] == '1F3A5F'
        ),
        'promo_margins': (
            round(section.top_margin.cm, 2), round(section.left_margin.cm, 2),
            round(section.right_margin.cm, 2), round(section.bottom_margin.cm, 2),
        ) == (2.6, 2.8, 2.8, 2.6),
        'body_line_1_7_no_indent': (
            body is not None
            and body.paragraph_format.line_spacing == 1.7
            and round(body.paragraph_format.first_line_indent.pt, 1) == 0.0
        ),
    }
    return {
        'label': label,
        'docx': str(path),
        'chars_no_space': len(plain),
        'headings': headings,
        'title': title.text.strip(),
        'title_style': first_style(title),
        'heading_style': first_style(h1) if h1 else None,
        'forbidden_counts': {item: text.count(item) for item in PROMO_FORBIDDEN},
        'margins_cm': {
            'top': round(section.top_margin.cm, 2),
            'bottom': round(section.bottom_margin.cm, 2),
            'left': round(section.left_margin.cm, 2),
            'right': round(section.right_margin.cm, 2),
        },
        'checks': checks,
        'pass': all(checks.values()),
    }


def check_formal(path: Path, label: str) -> dict:
    doc = Document(str(path))
    paras = [p for p in doc.paragraphs if p.text.strip()]
    text = '\n'.join(p.text.strip() for p in paras)
    plain = text.replace('\n', '').replace(' ', '')
    headings = [p.text.strip() for p in paras if p.style.name.startswith('Heading')]
    title = paras[0]
    recipient = paras[1]
    body = next((p for p in paras if not p.style.name.startswith('Heading') and p.text.startswith('根据年度培训计划')), None)
    section = doc.sections[0]
    checks = {
        'title_first': title.text.strip() == '关于开展2026年冬季安全生产培训的通知',
        'recipient_second': recipient.text.strip() == '各生产单位：',
        'four_sections': headings == FORMAL_EXPECTED,
        'author_and_date_last': (
            paras[-2].text.strip() == '安全环保部'
            and paras[-1].text.strip() == '2026年12月19日'
        ),
        'length_ge_480': len(plain) >= 480,
        'no_forbidden_terms': all(text.count(item) == 0 for item in FORMAL_FORBIDDEN),
        'title_gongwen_font': (
            first_style(title)['font'] == '方正小标宋简体'
            and first_style(title)['size'] == 22
        ),
        'body_gongwen_font': bool(body) and (
            first_style(body)['font'] == '仿宋_GB2312'
            and first_style(body)['size'] == 16
        ),
        'heading_gongwen_font': bool(headings) and (
            first_style(next(p for p in paras if p.text.strip() == headings[0]))['font'] == '黑体'
        ),
        'gongwen_margins': (
            round(section.top_margin.cm, 2), round(section.left_margin.cm, 2),
        ) == (3.7, 2.8),
        'body_line_28pt_exact': (
            body is not None
            and body.paragraph_format.line_spacing == 355600
            and round(body.paragraph_format.first_line_indent.pt, 1) == 32.0
        ),
    }
    return {
        'label': label,
        'docx': str(path),
        'chars_no_space': len(plain),
        'headings': headings,
        'title': title.text.strip(),
        'title_style': first_style(title),
        'body_style': first_style(body) if body else None,
        'forbidden_counts': {item: text.count(item) for item in FORMAL_FORBIDDEN},
        'margins_cm': {
            'top': round(section.top_margin.cm, 2),
            'left': round(section.left_margin.cm, 2),
        },
        'checks': checks,
        'pass': all(checks.values()),
    }


promo_mobile = next(ROOT.glob('mobile/ux-u5-390-download-*.docx'))
results = {
    'promo_api_real_run': check_promo(ROOT / 'real-run' / '知识中枢企业版_定稿.docx',
                                      'U5 API 真实复跑（同一需求）'),
    'promo_mobile_390_real_run': check_promo(promo_mobile, 'U5 390 手机真实操作定稿'),
    'formal_notice_real_run': check_formal(ROOT / 'real-run' / '冬季安全生产培训通知_定稿.docx',
                                          'U5 正式通知真实回归'),
    'formal_pack': json.loads((ROOT / 'real-run' / 'formal-run.json').read_text(encoding='utf-8'))[
        'case'
    ]['pack_record'],
}
results['formal_pack_checks'] = {
    'doc_style_gongwen': results['formal_pack'].get('doc_style') == 'gongwen',
    'format_audit_pass': (results['formal_pack'].get('format_audit') or {}).get('pass') is True,
}
(ROOT / 'real-run' / 'doc-checks.json').write_text(
    json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8'
)
for key in ('promo_api_real_run', 'promo_mobile_390_real_run', 'formal_notice_real_run'):
    print(key, results[key]['pass'], results[key]['chars_no_space'], results[key]['checks'])
print('formal_pack_checks', results['formal_pack_checks'])
if not (
    results['promo_api_real_run']['pass']
    and results['promo_mobile_390_real_run']['pass']
    and results['formal_notice_real_run']['pass']
    and all(results['formal_pack_checks'].values())
):
    raise SystemExit(1)
