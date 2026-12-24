from __future__ import annotations

import json
from pathlib import Path

from docx import Document

DOCX = Path('/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/UX/U3/real-run/知识中枢企业版介绍_定稿.docx')
EXPECTED_HEADINGS = ['是什么', '解决什么问题', '能带来什么', '怎么做到', '怎么开始']
FORBIDDEN = ['工作概况', '主要做法', '成效与数据', '存在问题', '下一年度打算', '待确认', '待定', '待补', '占位', '还需要补齐', '尚未具备', '【']

doc = Document(str(DOCX))
paras = [p for p in doc.paragraphs if p.text.strip()]
text = '\n'.join(p.text.strip() for p in paras)
plain = text.replace('\n', '').replace(' ', '')

def style_info(p):
    run = p.runs[0] if p.runs else None
    return {
        'text': p.text.strip()[:40],
        'style': p.style.name,
        'font': run.font.name if run else None,
        'size': run.font.size.pt if run and run.font.size else None,
        'bold': run.bold if run else None,
        'color': str(run.font.color.rgb) if run and run.font.color and run.font.color.rgb else None,
        'align': str(p.alignment) if p.alignment is not None else None,
        'first_line_indent_pt': p.paragraph_format.first_line_indent.pt if p.paragraph_format.first_line_indent is not None else None,
        'line_spacing': p.paragraph_format.line_spacing,
    }

headings = [p.text.strip() for p in paras if p.style.name.startswith('Heading')]
first_body = next(p for p in paras if p.style.name == 'Normal' and p.text.strip() != paras[0].text.strip())
title = paras[0]
h1 = next(p for p in paras if p.text.strip() == '是什么')
section = doc.sections[0]
result = {
    'docx': str(DOCX),
    'paragraphs': len(paras),
    'body_chars_no_space': len(plain),
    'title': style_info(title),
    'headings': headings,
    'heading_style': style_info(h1),
    'first_body_style': style_info(first_body),
    'margins_cm': {
        'top': round(section.top_margin.cm, 2),
        'bottom': round(section.bottom_margin.cm, 2),
        'left': round(section.left_margin.cm, 2),
        'right': round(section.right_margin.cm, 2),
    },
    'forbidden_counts': {item: text.count(item) for item in FORBIDDEN},
    'checks': {
        'five_customer_headings_styled': headings == EXPECTED_HEADINGS,
        'no_forbidden_headings_or_placeholders': all(text.count(item) == 0 for item in FORBIDDEN),
        'length_1200_1600': 1200 <= len(plain) <= 1600,
        'title_24pt_blue_bold': title.runs[0].font.size.pt == 24 and title.runs[0].bold is True and str(title.runs[0].font.color.rgb) == '1F3A5F',
        'heading_15pt_blue_bold': h1.runs[0].font.size.pt == 15 and h1.runs[0].bold is True and str(h1.runs[0].font.color.rgb) == '1F3A5F',
        'body_no_indent_1_7': (first_body.paragraph_format.first_line_indent is None or first_body.paragraph_format.first_line_indent.pt == 0)
        and first_body.paragraph_format.line_spacing == 1.7,
        'promo_margins': (round(section.top_margin.cm, 2), round(section.left_margin.cm, 2)) == (2.6, 2.8),
    },
}
print(json.dumps(result, ensure_ascii=False, indent=2))
if not all(result['checks'].values()):
    raise SystemExit(1)
