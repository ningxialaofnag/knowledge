import io
import json

import pytest
from docx import Document
from openpyxl import Workbook
from pptx import Presentation

from langbot.pkg.storage.artifact_reader import read_artifact_content
from langbot.pkg.storage.artifacts import ArtifactError

DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
PPTX_MIME = 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def _docx_bytes():
    doc = Document()
    doc.add_heading('整改手册', level=1)
    doc.add_paragraph('第一段正文：检查安全责任制落实情况。')
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = '责任人'
    table.rows[0].cells[1].text = '张三'
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _pptx_bytes():
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.shapes.title.text = '检查汇报'
    textbox = slide.shapes.add_textbox(0, 0, 1000000, 1000000)
    textbox.text_frame.text = '第二页要点'
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _xlsx_bytes():
    book = Workbook()
    sheet = book.active
    sheet.title = '台账'
    sheet.append(['单位', '问题'])
    sheet.append(['一公司', '未按期整改'])
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize(
    ('name', 'mime', 'payload', 'needle'),
    [
        ('整改手册.docx', DOCX_MIME, _docx_bytes(), '第一段正文'),
        ('检查汇报.pptx', PPTX_MIME, _pptx_bytes(), '第二页要点'),
        ('台账.xlsx', XLSX_MIME, _xlsx_bytes(), '未按期整改'),
    ],
)
async def test_office_attachment_is_readable_as_text(name, mime, payload, needle):
    result = await read_artifact_content(payload, {'id': 'a1', 'ref': 'att-1', 'name': name, 'mime_type': mime})
    payload = json.loads(result[0]['text'])
    assert payload['artifact']['name'] == name
    assert needle in payload['text']
    assert payload['mode'] == 'text'


async def test_docx_reader_keeps_table_and_respects_max_chars():
    result = await read_artifact_content(
        _docx_bytes(),
        {'id': 'a1', 'name': '整改手册.docx', 'mime_type': DOCX_MIME},
        max_chars=40,
    )
    payload = json.loads(result[0]['text'])
    assert payload['truncated'] is True
    assert len(payload['text']) <= 40
    assert payload['next_offset'] == 40


@pytest.mark.parametrize('mode', ['text', 'native'])
async def test_corrupt_office_uses_artifact_error(mode):
    with pytest.raises(ArtifactError) as exc:
        await read_artifact_content(
            b'not-a-real-office-zip',
            {'id': 'a1', 'ref': 'att-1', 'name': '坏文件.docx', 'mime_type': DOCX_MIME},
            mode=mode,
        )
    assert exc.value.error_code == 'artifact_office_unreadable'
