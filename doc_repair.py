"""Office 文件兼容层：格式嗅探 + 损坏 OOXML 修复 + openpyxl 兜底。

语料里有一批「扩展名撒谎」和「包损坏」的文件，直接丢给 python-docx /
openpyxl / python-pptx 只会得到 Package not found、Bad magic、Bad CRC 之类的
异常，整篇文档被判失败。这里做两件事：

1. 按文件头判断真实格式（OOXML zip / OLE2 / PDF / RTF），让调用方按真实
   格式选解析器，而不是只看扩展名。
2. 对损坏的 OOXML 包做「保内容修复」：把还能读出来的成员重打成一个新 zip，
   坏掉的成员（常见是某个 media 图片 CRC 不对）丢掉；中央目录坏掉时退回
   扫描本地文件头，逐个成员解压。修复只用于读取，不改原文件。

全部纯 Python，不拉子进程，符合 bulk_ingest 的单进程约束。
"""
from __future__ import annotations

import base64
import io
import os
import struct
import tempfile
import zipfile
import zlib

OLE_MAGIC = b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
ZIP_MAGIC = b'PK\x03\x04'
PDF_MAGIC = b'%PDF'

_REQUIRED = {
    '.docx': 'word/document.xml',
    '.xlsx': 'xl/workbook.xml',
    '.pptx': 'ppt/presentation.xml',
}


def sniff(path):
    """返回 'zip' / 'ole' / 'pdf' / 'rtf' / 'unreadable' / 'other'。"""
    try:
        with open(path, 'rb') as f:
            head = f.read(8)
    except OSError:
        return 'unreadable'
    if head.startswith(ZIP_MAGIC):
        return 'zip'
    if head.startswith(OLE_MAGIC):
        return 'ole'
    if head.startswith(PDF_MAGIC):
        return 'pdf'
    if head.startswith(b'{\\rtf'):
        return 'rtf'
    return 'other'


def _local_entries(path, max_bytes=64 * 1024 * 1024):
    """扫描本地文件头，产出 (name, method, csize, data_offset)。

    中央目录损坏时 zipfile 直接拒绝打开，但本地头通常还在。只认 csize
    不为 0 的条目（带 data descriptor 的条目在这里没法可靠定位，跳过）。
    """
    with open(path, 'rb') as f:
        blob = f.read(max_bytes)
    pos = 0
    n = len(blob)
    while True:
        i = blob.find(ZIP_MAGIC, pos)
        if i < 0 or i + 30 > n:
            return
        try:
            (sig, _ver, flags, method, _t, _d, _crc,
             csize, usize, nlen, elen) = struct.unpack('<4sHHHHHIIIHH', blob[i:i + 30])
        except struct.error:
            return
        if method not in (0, 8):
            pos = i + 4
            continue
        name_end = i + 30 + nlen
        if name_end + elen > n:
            return
        try:
            name = blob[i + 30:name_end].decode('utf-8')
        except UnicodeDecodeError:
            pos = i + 4
            continue
        data_off = name_end + elen
        if csize and data_off + csize <= n and not (flags & 0x08):
            yield name, method, csize, data_off
            pos = data_off + csize
        else:
            pos = i + 4


def _extract_local(blob, method, csize, off):
    raw = blob[off:off + csize]
    if method == 0:
        return raw
    return zlib.decompress(raw, -15)


def repair_ooxml(path, ext, workdir=None):
    """尝试把损坏的 OOXML 包修成可读 zip，返回临时文件路径；修不了返回 None。"""
    need = _REQUIRED.get(ext)
    workdir = workdir or tempfile.mkdtemp(prefix='kb-repair-')
    out = os.path.join(workdir, 'repaired' + ext)
    have = None

    # 先试正常打开；坏成员（CRC 不对）逐个丢掉
    try:
        src = zipfile.ZipFile(path)
        names = src.namelist()
        if need and need not in names:
            src = None
            names = []
    except zipfile.BadZipFile:
        src, names = None, []

    dropped = []
    if src is not None:
        try:
            with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as dst:
                for nm in names:
                    if nm.endswith('/'):
                        continue
                    try:
                        dst.writestr(nm, src.read(nm))
                    except Exception:
                        dropped.append(nm)
        except Exception:
            return None
        finally:
            try:
                src.close()
            except Exception:
                pass
        if need and need not in zipfile.ZipFile(out).namelist():
            return None
        if ext == '.docx':
            _ensure_docx_parts(out)
            _patch_docx_rels(out)
        return out

    # 中央目录坏了：扫本地头
    with open(path, 'rb') as f:
        blob = f.read(64 * 1024 * 1024)
    entries = list(_local_entries(path))
    if not entries:
        return None
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as dst:
        for name, method, csize, off in entries:
            try:
                dst.writestr(name, _extract_local(blob, method, csize, off))
            except Exception:
                dropped.append(name)
    try:
        ok = zipfile.ZipFile(out).namelist()
    except Exception:
        return None
    if need and need not in ok:
        return None
    if ext == '.docx':
        _ensure_docx_parts(out)
        _patch_docx_rels(out)
    return out


_APP_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
    'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
    '<Application>Microsoft Office Word</Application></Properties>'
)
_W_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
_STUB_PARTS = {
    'word/numbering.xml': f'<w:numbering xmlns:w="{_W_NS}"/>',
    'word/styles.xml': f'<w:styles xmlns:w="{_W_NS}"/>',
    'word/settings.xml': f'<w:settings xmlns:w="{_W_NS}"/>',
    'word/fontTable.xml': f'<w:fonts xmlns:w="{_W_NS}"/>',
    'word/webSettings.xml': f'<w:webSettings xmlns:w="{_W_NS}"/>',
    'word/stylesWithEffects.xml': f'<w:styles xmlns:w="{_W_NS}"/>',
    'word/theme/theme1.xml': (
        '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Office">'
        '<a:themeElements>'
        '<a:clrScheme name="Office"><a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>'
        '<a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>'
        '<a:dk2><a:srgbClr val="44546A"/></a:dk2><a:lt2><a:srgbClr val="E7E6E6"/></a:lt2>'
        '<a:accent1><a:srgbClr val="4472C4"/></a:accent1><a:accent2><a:srgbClr val="ED7D31"/></a:accent2>'
        '<a:accent3><a:srgbClr val="A5A5A5"/></a:accent3><a:accent4><a:srgbClr val="FFC000"/></a:accent4>'
        '<a:accent5><a:srgbClr val="5B9BD5"/></a:accent5><a:accent6><a:srgbClr val="70AD47"/></a:accent6>'
        '<a:hlink><a:srgbClr val="0563C1"/></a:hlink><a:folHlink><a:srgbClr val="954F72"/></a:folHlink>'
        '</a:clrScheme>'
        '<a:fontScheme name="Office"><a:majorFont><a:latin typeface="Calibri Light"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
        '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
        '<a:fmtScheme name="Office"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
        '<a:lnStyleLst><a:ln><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
        '<a:ln><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
        '<a:ln><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
        '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle>'
        '<a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
        '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>'
        '</a:fmtScheme></a:themeElements></a:theme>'),
}

_CORE_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/"/>'
)


def _ensure_docx_parts(path):
    """补回 _rels/.rels 声明了、但重建时丢掉的 docProps 部件。

    python-docx 打开包时无条件读 docProps/app.xml，缺一个就 KeyError。
    损坏包里这两个小文件经常先坏，补一个最小可用版本即可。
    """
    try:
        z = zipfile.ZipFile(path)
        names = set(z.namelist())
        rels = z.read('_rels/.rels').decode('utf-8', 'ignore') if '_rels/.rels' in names else ''
        ct = z.read('[Content_Types].xml').decode('utf-8', 'ignore') if '[Content_Types].xml' in names else ''
        doc_rels = (z.read('word/_rels/document.xml.rels').decode('utf-8', 'ignore')
                    if 'word/_rels/document.xml.rels' in names else '')
        add = {}
        if 'docProps/app.xml' not in names:
            add['docProps/app.xml'] = _APP_XML
        if 'docProps/core.xml' not in names:
            add['docProps/core.xml'] = _CORE_XML
        # rels 里声明了、包里却没有的标准部件：补最小空壳
        for nm, body in _STUB_PARTS.items():
            if nm not in names and nm.split('/', 1)[1] in doc_rels:
                add[nm] = body
        z.close()
        if not add:
            return path
        tmp = path + '.fix'
        with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as dst:
            for nm in src.namelist():
                data = src.read(nm)
                if nm == '[Content_Types].xml' and 'docProps/app.xml' in add \
                        and '/docProps/app.xml' not in ct:
                    data = data.replace(
                        b'</Types>',
                        b'<Override PartName="/docProps/app.xml" ContentType="application/vnd.'
                        b'openxmlformats-officedocument.extended-properties+xml"/></Types>')
                dst.writestr(nm, data)
            for nm, body in add.items():
                dst.writestr(nm, body)
        os.replace(tmp, path)
        return path
    except Exception:
        return path


_STUB_IMAGES = {
    '.jpeg': base64.b64decode(
        '/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRof'
        'Hh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAAB'
        'AAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q=='),
    '.jpg': None,
    '.png': base64.b64decode(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmM'
        'IQAAAABJRU5ErkJggg=='),
    '.gif': base64.b64decode('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'),
}
_STUB_IMAGES['.jpg'] = _STUB_IMAGES['.jpeg']


def _patch_docx_rels(path):
    """扫所有 .rels，把「被引用但不存在的部件」补上。

    python-docx 打开包时会沿关系链加载全部部件，缺一个就 KeyError。
    媒体补 1x1 占位（只影响渲染），其余补空部件——文本提取不读它们。
    """
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            rels_map = {n: z.read(n).decode('utf-8', 'ignore')
                        for n in names if n.endswith('.rels')}
        add, drop = {}, []
        import posixpath
        import re as _re
        for rel_name, rels in rels_map.items():
            base = '' if rel_name == '_rels/.rels' else posixpath.dirname(posixpath.dirname(rel_name))
            for m in _re.finditer(r'<Relationship\b[^>]*/>', rels):
                tag = m.group(0)
                t = _re.search(r'Target="([^"]+)"', tag)
                if not t:
                    continue
                target = t.group(1)
                if target.startswith(('http://', 'https://', '/')):
                    continue
                member = posixpath.normpath(posixpath.join(base, target))
                if member in names or member in add:
                    continue
                ext = os.path.splitext(target)[1].lower()
                stub = _STUB_IMAGES.get(ext) if member.startswith('word/media/') else None
                if stub:
                    add[member] = stub
                elif member.startswith(('word/media/', 'word/diagrams/',
                                        'word/embeddings/', 'word/charts/')):
                    drop.append((rel_name, m.group(0)))
                else:
                    add[member] = b''
        if not add and not drop:
            return path
        fixed_rels = dict(rels_map)
        for rel_name, tag in drop:
            fixed_rels[rel_name] = fixed_rels[rel_name].replace(tag, '', 1)
        tmp = path + '.rels'
        with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as dst:
            for nm in src.namelist():
                dst.writestr(nm, fixed_rels[nm].encode() if nm in fixed_rels else src.read(nm))
            for nm, body in add.items():
                dst.writestr(nm, body)
        os.replace(tmp, path)
        return path
    except Exception:
        return path


def patch_openpyxl():
    """忽略 openpyxl 不认识的 sheetProtection 属性。

    Excel 新版本会写出 allowRefreshQuery 这类 openpyxl 尚未收录的属性，
    3.1.x 的 SheetProtection.__init__ 直接 TypeError，整份表读不出来。
    """
    try:
        from openpyxl.worksheet import protection as _p
    except Exception:
        return False
    orig = _p.SheetProtection.__init__
    if getattr(orig, '_kb_tolerant', False):
        return True
    import inspect
    params = {n for n, v in inspect.signature(orig).parameters.items()
              if v.kind in (v.POSITIONAL_OR_KEYWORD, v.KEYWORD_ONLY)}

    def __init__(self, *args, **kw):
        for k in list(kw):
            if k not in params:
                kw.pop(k)
        orig(self, *args, **kw)

    __init__._kb_tolerant = True
    _p.SheetProtection.__init__ = __init__
    return True
