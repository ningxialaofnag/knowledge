"""doc_repair 回归：损坏 OOXML 修复 + 格式嗅探 + 扩展名撒谎路由。

背景（Q-46）：语料里有 4 份「.docx」其实是 OLE2 老 Word、2 份「.xlsx」其实是
老 Excel，还有 4 份 zip 包损坏（中央目录丢失/某个 media 成员 CRC 错）、
1 份 xlsx 带 openpyxl 不认识的 sheetProtection 属性。旧逻辑只看扩展名，
这 12 份全部进失败清单永久跳过。这里锁住修复能力，防止回归。
"""
import os
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import doc_repair as R  # noqa: E402


def _make_docx(path, text='知识中枢回归测试正文'):
    from docx import Document
    doc = Document()
    doc.add_paragraph(text)
    for i in range(40):
        doc.add_paragraph(f'第{i}段：这段用来把 zip 撑大，方便截断。' * 3)
    doc.save(path)
    return text


def t_sniff():
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, 'a.bin')
    open(p, 'wb').write(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' + b'0' * 32)
    assert R.sniff(p) == 'ole', R.sniff(p)
    open(p, 'wb').write(b'%PDF-1.4\n%...')
    assert R.sniff(p) == 'pdf'
    open(p, 'wb').write(b'PK\x03\x04' + b'0' * 32)
    assert R.sniff(p) == 'zip'
    open(p, 'wb').write(b'{\\rtf1\\ansi')
    assert R.sniff(p) == 'rtf'
    print('t_sniff   ok  文件头嗅探（ole/pdf/zip/rtf）')


def t_repair_truncated_docx():
    tmp = tempfile.mkdtemp()
    good = os.path.join(tmp, 'good.docx')
    text = _make_docx(good)
    raw = open(good, 'rb').read()
    broken = os.path.join(tmp, 'broken.docx')
    open(broken, 'wb').write(raw[: len(raw) - 800])   # 砍掉中央目录

    try:
        from docx import Document
        Document(broken)
        raise AssertionError('截断后的包不应该还能直接打开')
    except AssertionError:
        raise
    except Exception:
        pass

    fixed = R.repair_ooxml(broken, '.docx')
    assert fixed and os.path.exists(fixed), 'repair_ooxml 没修出来'
    got = '\n'.join(p.text for p in __import__('docx').Document(fixed).paragraphs)
    assert text in got, '修出来的包读不到原文'
    print(f't_repair_truncated_docx   ok  截断包修复后可读 {len(got)} 字')


def t_repair_crc_member():
    """模拟某个 media 成员 CRC 坏掉：包能打开，但读该成员失败时应跳过它。"""
    tmp = tempfile.mkdtemp()
    src = os.path.join(tmp, 'withmedia.docx')
    _make_docx(src)
    # 造一个坏成员：写入后把 zip 里该条目内容改坏（CRC 不匹配）
    from docx import Document
    doc = Document()
    doc.add_paragraph('带图片的文档')
    img = os.path.join(tmp, 'x.png')
    open(img, 'wb').write(R._STUB_IMAGES['.png'])
    doc.add_picture(img)
    doc.save(src)

    blob = bytearray(open(src, 'rb').read())
    name = b'word/media/image1.png'
    idx = blob.find(name)
    assert idx > 0, '没找到 media 成员'
    # 改坏压缩数据（名称后面跟着压缩字节），让 read 抛 BadZipFile
    for i in range(idx + len(name) + 2, min(idx + len(name) + 12, len(blob))):
        blob[i] ^= 0xFF
    broken = os.path.join(tmp, 'broken_media.docx')
    open(broken, 'wb').write(bytes(blob))

    fixed = R.repair_ooxml(broken, '.docx')
    assert fixed, 'CRC 损坏的包没修出来'
    got = '\n'.join(p.text for p in __import__('docx').Document(fixed).paragraphs)
    assert '带图片的文档' in got, '正文丢了'
    print('t_repair_crc_member     ok  坏成员被跳过，正文保留')


def t_openpyxl_unknown_attr():
    """openpyxl 遇到 allowRefreshQuery 这类新属性不应整表失败。"""
    R.patch_openpyxl()
    from openpyxl.worksheet.protection import SheetProtection
    # 直接喂一个未收录关键字：打过补丁后应被丢弃而不是 TypeError
    sp = SheetProtection(allowRefreshQuery=True)
    assert sp is not None
    print('t_openpyxl_unknown_attr ok  sheetProtection 未知属性被忽略')


def t_extract_text_routing():
    """bulk_ingest.extract_text：按文件头路由，不走扩展名。"""
    sys.path.insert(0, ROOT)
    import importlib.util
    spec = importlib.util.spec_from_file_location('bi_test', os.path.join(ROOT, 'bulk_ingest.py'))
    bi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bi)

    tmp = tempfile.mkdtemp()
    # 1) 老 Word（OLE2）伪装成 .docx：这里只验证不抛 Package not found，
    #    真实 OLE 文件见语料；用最小 OLE 头验证走的是 legacy 分支
    ole = os.path.join(tmp, 'fake.docx')
    open(ole, 'wb').write(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' + b'\0' * 512)
    try:
        bi.extract_text(ole, '.docx', 10000, 10)
    except Exception as e:
        assert 'Package not found' not in str(e), f'仍走 docx 分支: {e}'
    print('t_extract_text_routing  ok  OLE2 内容不再按 docx 解析')


if __name__ == '__main__':
    t_sniff()
    t_repair_truncated_docx()
    t_repair_crc_member()
    t_openpyxl_unknown_attr()
    t_extract_text_routing()
    print('ALL PASS')
