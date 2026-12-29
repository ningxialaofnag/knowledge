#!/usr/bin/env python3
"""文档处理流水线: PDF/docx/office -> Markdown -> wiki入库"""
import os, sys, json, shutil, argparse, time, glob, subprocess, tempfile
import html
from datetime import datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config
import wiki_engine as wiki
import rag_utils as ru

EXTS = ('.pdf', '.docx', '.doc', '.pptx', '.ppt', '.xlsx', '.xls', '.wps',
        '.md', '.markdown', '.txt', '.html', '.htm')


def convert_pdf_mineru(path):
    """尝试用 MinerU 解析 PDF（支持公式/表格/OCR）"""
    if not os.path.exists(config.MINERU_BIN):
        return None
    outdir = tempfile.mkdtemp(prefix='mineru_')
    try:
        r = subprocess.run([config.MINERU_BIN, 'parse', path, '-o', outdir, '--tier', 'basic'],
                           capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            ru.log.info('MinerU 返回码 %s: %s', r.returncode, (r.stderr or '')[-200:])
            return None
        mds = glob.glob(os.path.join(outdir, '**', '*.md'), recursive=True)
        if mds:
            with open(mds[0], encoding='utf-8', errors='replace') as f:
                return f.read()
    except Exception as e:
        ru.log.warning('MinerU 解析失败 %s: %s', os.path.basename(path), e)
    finally:
        shutil.rmtree(outdir, ignore_errors=True)
    return None


def _legacy_doc_text(path):
    """从 .doc/.wps 提取可读文本: catdoc 优先, antiword 次之, 最后 olefile 直读 WordDocument 流。"""
    import re as _re

    def _score(t):
        if not t:
            return 0.0
        cjk = sum(1 for c in t if '\u4e00' <= c <= '\u9fff')
        return cjk / max(1, len(t))

    def _run(tool, args):
        try:
            r = subprocess.run(args, capture_output=True, timeout=120)
            t = r.stdout.decode('utf-8', 'ignore')
            if _score(t) < 0.10:
                alt = r.stdout.decode('gb18030', 'ignore')
                if _score(alt) > _score(t):
                    t = alt
            return t or ''
        except Exception as e:
            ru.log.warning('%s 解析失败: %s', tool, e)
            return ''

    catdoc = shutil.which('catdoc')
    if catdoc:
        t = _run(catdoc, [catdoc, '-d', 'utf-8', path])
        if len(t.strip()) >= 100:
            return t
    anti = shutil.which('antiword')
    if anti:
        t = _run(anti, [anti, path])
        if len(t.strip()) >= 100 and _score(t) >= 0.10:
            return t
    try:
        import olefile
        ole = olefile.OleFileIO(path)
        try:
            data = ole.openstream('WordDocument').read()
        finally:
            ole.close()
        best = ''
        for enc in ('utf-16-le', 'gb18030'):
            txt = data.decode(enc, 'ignore')
            ch = ''.join(c for c in txt if '\u4e00' <= c <= '\u9fff'
                         or c.isalnum() or c in ' \n，。、；：（）《》%.- ')
            ch = _re.sub(r'[ \t]{3,}', ' ', ch)
            if len(ch) > len(best):
                best = ch
        if len(best.strip()) >= 100:
            return best
    except Exception as e:
        ru.log.warning('olefile 提取失败 %s: %s', os.path.basename(path), e)
    return ''


def _ooxml_direct_text(path):
    """绕过损坏的 zip 目录/markitdown 崩溃, 直接从 OOXML 部件抽文本。

    适用: 后缀是 docx/pptx/xlsx 但 markitdown 抛 BadZipFile/Bad CRC/AttributeError,
    或者根本是旧版 OLE2 .doc 改了后缀。
    """
    import zipfile, re as _re
    with open(path, 'rb') as f:
        magic = f.read(8)
    if magic[:4] == b'\xd0\xcf\x11\xe0':      # 其实是 OLE2 旧格式
        return _legacy_doc_text(path)
    if magic[:2] != b'PK':
        return ''
    want = ('word/document.xml', 'word/footnotes.xml', 'word/endnotes.xml')
    parts = []
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            # 按类型挑部件: ppt 按 slide 顺序, xlsx 读 sharedStrings + sheet
            if any(n.startswith('ppt/slides/slide') for n in names):
                want = sorted([n for n in names if _re.match(r'ppt/slides/slide\d+\.xml$', n)],
                              key=lambda s: int(_re.findall(r'\d+', s)[0]))
            elif any(n.startswith('xl/') for n in names):
                want = [n for n in names if n == 'xl/sharedStrings.xml' or _re.match(r'xl/worksheets/sheet\d+\.xml$', n)]
            else:
                want = [n for n in want if n in names]
            for n in want:
                try:
                    raw = z.read(n)
                except Exception:
                    continue
                xml = raw.decode('utf-8', 'ignore')
                # 段落/幻灯片分界 -> 换行; 单元格分界 -> 制表符
                xml = xml.replace('</a:p>', '\n').replace('<w:br/>', '\n')
                if '<w:p' in xml or '<w:t' in xml:
                    xml = xml.replace('</w:p>', '\n').replace('</w:tc>', '\t')
                xml = xml.replace('</c>', '\t')
                txt = _re.sub(r'<[^>]+>', '', xml)
                parts.append(txt)
    except Exception as e:
        ru.log.warning('OOXML 直读失败 %s: %s', os.path.basename(path), str(e)[:120])
        return ''
    out = '\n'.join(p for p in parts if p.strip())
    out = _re.sub(r'[ \t]{3,}', ' ', out)
    out = _re.sub(r'\n{3,}', '\n\n', out)
    # S-703：openpyxl sharedStrings.xml 会把中文写成 &#26426; 这样的数字实体。
    # 去 XML 标签不是反转义；必须再 html.unescape，否则 LLM/质量校验拿到实体乱码。
    return html.unescape(out).strip()


def _salvage_ooxml_text(path):
    """zip 中央目录损坏(EOCD 丢失/文件被截断)时, 顺着本地文件头逐个解压抢救正文。

    zipfile 在这种文件上直接抛 BadZipFile, 但本地头 + deflate 流往往是完好的。
    """
    import zlib, struct, re as _re
    try:
        data = open(path, 'rb').read()
    except Exception:
        return ''
    want = ('word/document.xml', 'ppt/slides/slide', 'xl/sharedStrings.xml',
            'xl/worksheets/sheet', 'word/footnotes.xml')
    chunks = []
    i = 0
    while True:
        i = data.find(b'PK\x03\x04', i)
        if i < 0:
            break
        try:
            (_sig, _ver, _flag, comp, _mt, _md, _crc, csz, usz, fnl, exl) = \
                struct.unpack('<IHHHHHIIIHH', data[i:i + 30])
        except Exception:
            break
        name_start = i + 30
        name = data[name_start:name_start + fnl].decode('utf-8', 'ignore')
        body = name_start + fnl + exl
        raw = b''
        if comp == 8:
            d = zlib.decompressobj(-15)
            try:
                raw = d.decompress(data[body:body + (csz or len(data))])
                if not csz:
                    raw += d.flush()
            except Exception:
                raw = b''
        elif comp == 0:
            raw = data[body:body + usz]
        if raw and any(name.startswith(w) or w in name for w in want):
            xml = raw.decode('utf-8', 'ignore')
            xml = xml.replace('</a:p>', '\n').replace('<w:br/>', '\n')
            xml = xml.replace('</w:p>', '\n').replace('</w:tc>', '\t').replace('</c>', '\t')
            chunks.append(_re.sub(r'<[^>]+>', '', xml))
        i = body + csz if csz else body + 1
        if i <= name_start:
            i = name_start + 1
    out = '\n'.join(c for c in chunks if c.strip())
    out = _re.sub(r'[ \t]{3,}', ' ', out)
    return html.unescape(_re.sub(r'\n{3,}', '\n\n', out)).strip()


def _pdf_direct_text(path):
    """S-702：数字文本 PDF 先用 PyMuPDF 抽文本层，不依赖 markitdown/OCR。"""
    try:
        import pymupdf
        doc = pymupdf.open(path)
        try:
            pages = min(len(doc), 80)
            return '\n'.join(doc.load_page(i).get_text('text') for i in range(pages))
        finally:
            doc.close()
    except Exception as e:
        ru.log.info('PDF 文本层抽取失败 %s: %s', os.path.basename(path), str(e)[:120])
        return ''


def _html_text(path):
    """HTML/HTM 直读正文：markitdown 不在最小依赖里，不能只靠它。"""
    import re as _re
    try:
        raw = ru.read_text(path, '')
    except Exception:
        return ''
    raw = _re.sub(r'(?is)<(script|style).*?</\1>', ' ', raw)
    raw = _re.sub(r'(?s)<[^>]+>', ' ', raw)
    return html.unescape(_re.sub(r'\s+', ' ', raw)).strip()


def _xls_text(path):
    """老版 Excel（.xls / OLE2）直读：xlrd 读单元格。"""
    try:
        import xlrd
        book = xlrd.open_workbook(path, on_demand=True)
    except Exception as e:
        ru.log.info('XLS 解析失败 %s: %s', os.path.basename(path), str(e)[:120])
        return ''
    parts = []
    try:
        for wt in range(book.nsheets):
            sh = book.sheet_by_index(wt)
            rows = []
            for r in range(min(sh.nrows, 2000)):
                vals = [str(v).strip() for v in sh.row_values(r) if str(v).strip()]
                if vals:
                    rows.append(' | '.join(vals))
            if rows:
                parts.append(f'## {sh.name}\n' + '\n'.join(rows))
    except Exception as e:
        ru.log.info('XLS 读取失败 %s: %s', os.path.basename(path), str(e)[:120])
    finally:
        try:
            book.release_resources()
        except Exception:
            pass
    return '\n\n'.join(parts)


_PPT_PLACEHOLDER = {
    '单击此处编辑母版标题样式', '编辑母版文本样式', '单击此处编辑母版副标题样式',
    '第二级', '第三级', '第四级', '第五级', '*',
}


def _ppt_text(path):
    """老版 PowerPoint（.ppt / OLE2）直读：olefile 扫 PowerPoint Document 流。"""
    try:
        import olefile
        import struct
        ole = olefile.OleFileIO(path)
        try:
            data = ole.openstream('PowerPoint Document').read()
        finally:
            try:
                ole.close()
            except Exception:
                pass
    except Exception as e:
        ru.log.info('PPT 解析失败 %s: %s', os.path.basename(path), str(e)[:120])
        return ''
    parts, n, i = [], len(data), 0
    while i + 8 <= n:
        if data[i] == 0 and data[i + 1] == 0 and data[i + 2] in (0xA0, 0xA8) and data[i + 3] == 0x0F:
            rtype = data[i + 2] | (data[i + 3] << 8)
            rlen = struct.unpack_from('<I', data, i + 4)[0]
            if 0 < rlen <= n - (i + 8) and rlen < 5_000_000:
                raw = data[i + 8:i + 8 + rlen]
                if rtype == 4000 and rlen % 2 == 0:
                    txt = raw.decode('utf-16le', errors='ignore')
                else:
                    try:
                        txt = raw.decode('utf-8')
                    except UnicodeDecodeError:
                        txt = raw.decode('gbk', errors='replace')
                lines = [ln.strip() for ln in txt.replace('\r', '\n').splitlines()
                         if ln.strip() and ln.strip() not in _PPT_PLACEHOLDER]
                if lines:
                    parts.append('\n'.join(lines))
                i += 8 + rlen
                continue
        i += 1
    return '\n\n'.join(parts)


def ocr_fallback(path):
    """OCR兜底: 处理扫描件"""
    try:
        import ocr_engine
        ext = os.path.splitext(path)[1].lower()
        if ext == '.pdf':
            return ocr_engine.ocr_pdf(path, max_pages=config.OCR_MAX_PAGES)
        if ext in ('.docx', '.pptx'):
            return ocr_engine.ocr_docx(path)
        return ocr_engine.ocr_image(path)
    except Exception as e:
        ru.log.warning('OCR 兜底失败 %s: %s', os.path.basename(path), e)
        return ''


def convert_to_md(path, allow_ocr=True):
    """转 Markdown: PDF优先MinerU, 失败回退markitdown; allow_ocr=False 时跳过 OCR。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == '.pdf':
        # MinerU 服务未运行时跳过，避免每个PDF都白启子进程(CPU浪费)
        if os.environ.get('RAG_USE_MINERU', '0') == '1':
            r = convert_pdf_mineru(path)
            if r and r.strip():
                return r
    text = ''
    md_err = ''
    try:
        from markitdown import MarkItDown
        text = MarkItDown().convert(path).text_content or ''
    except Exception as e:
        md_err = str(e)[:120]
    if ext == '.pdf' and len((text or '').strip()) < 100:
        direct = _pdf_direct_text(path)
        if len(direct.strip()) > len((text or '').strip()):
            text = direct
    if ext in ('.html', '.htm') and len((text or '').strip()) < 100:
        text = _html_text(path) or text
    if ext == '.xls' and len((text or '').strip()) < 100:
        text = _xls_text(path) or text
    if ext == '.ppt' and len((text or '').strip()) < 100:
        text = _ppt_text(path) or text
    if ext in ('.doc', '.wps') and len(text.strip()) < 100:
        text = _legacy_doc_text(path) or text
    # 格式与后缀不符 / zip 损坏 / markitdown 崩溃 -> 直读 OOXML 部件
    if ext in ('.docx', '.pptx', '.xlsx', '.doc') and len((text or '').strip()) < 100:
        direct = _ooxml_direct_text(path)
        if len(direct.strip()) > len((text or '').strip()):
            text = direct
        else:
            salv = _salvage_ooxml_text(path)      # 兜底: 中央目录损坏时抢救
            if len(salv.strip()) > len((text or '').strip()):
                text = salv
    # 文本太少(扫描件) -> OCR 兜底
    if allow_ocr and len((text or '').strip()) < 100:
        ocr_text = ocr_fallback(path)
        if ocr_text and len(ocr_text.strip()) > len((text or '').strip()):
            text = ocr_text
    # 只有真的没解析出正文才记一条。2026-12-12 审计：原来的 INFO 是「markitdown 抛异常就记」，
    # 而 .doc/.wps 本来就靠 catdoc/antiword 兜底（紧接着就解析成功），结果白天编译一小时
    # 刷十几条「markitdown 失败」，把「这份真没正文」埋在噪声里（同一份 doc 一天 16 条）。
    if len((text or '').strip()) < 100:
        ru.log.warning('解析不出正文 %s（markitdown: %s）', os.path.basename(path),
                       md_err or '空')
    return text


def ingest_file(path, keep_original=True, allow_ocr=True):
    """单文件: 解析->转md->入库"""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        return {'ok': False, 'error': f'文件不存在: {path}'}
    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    try:
        if ext in ('.md', '.markdown', '.txt', '.csv'):
            with open(path, encoding='utf-8', errors='replace') as f:
                content = f.read()
        else:
            content = convert_to_md(path, allow_ocr=allow_ocr)
    except Exception as e:
        return {'ok': False, 'error': f'解析失败: {e}', 'file': name}
    if not content or not content.strip():
        return {'ok': False, 'error': '解析结果为空', 'file': name}
    if keep_original:
        dst_dir = os.path.join(config.SOURCES_DIR, datetime.now().strftime('%Y-%m'))
        os.makedirs(dst_dir, exist_ok=True)
        dst = os.path.join(dst_dir, name)
        if os.path.abspath(path) != os.path.abspath(dst):
            shutil.copy2(path, dst)
    # 优先使用相对 workdocs 的路径, 避免同名文件互相覆盖
    try:
        rel = os.path.relpath(path, config.WORKDOCS_DIR)
        if rel.startswith('..'):
            rel = f"{datetime.now().strftime('%Y-%m')}/{name}"
    except ValueError:
        rel = f"{datetime.now().strftime('%Y-%m')}/{name}"
    res = wiki.ingest(content, rel, ext.lstrip('.'), {'original': path, 'filename': name})
    res['ok'] = True
    res['file'] = name
    return res


def ingest_dir(dirpath, pattern='*'):
    """批量入库目录"""
    results = []
    files = []
    for dp, dns, fns in os.walk(dirpath):
        dns[:] = [d for d in dns if not d.startswith('_')]
        for fn in fns:
            if fn.startswith('~$') or fn.startswith('.'):
                continue
            if fn.lower().endswith(EXTS):
                p = os.path.join(dp, fn)
                try:
                    if os.path.getsize(p) == 0:
                        continue
                except OSError:
                    continue
                files.append(p)
    for f in sorted(files):
        results.append(ingest_file(f))
    ok = sum(1 for r in results if r.get('ok'))
    return {'total': len(results), 'success': ok, 'failed': len(results) - ok, 'details': results}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('target', help='文件或目录路径')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    if os.path.isdir(a.target):
        r = ingest_dir(a.target)
    else:
        r = ingest_file(a.target)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        if r.get('ok'):
            print(f"✅ 入库成功: {r['file']} ({r['chunks']}块, {r['chars']}字符)")
        elif 'total' in r:
            print(f"批量: 共{r['total']} 成功{r['success']} 失败{r['failed']}")
            for d in r['details']:
                s = '✅' if d.get('ok') else '❌'
                print(f"  {s} {d.get('file', '?')} {d.get('error', '')}")
        else:
            print(f"❌ {r.get('error')}")


if __name__ == '__main__':
    main()
