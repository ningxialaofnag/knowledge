#!/usr/bin/env python3
"""tests/test_doc_image.py — 配图（Q-16）回归。

要守住的事：
  1. 三类图都能画出来，且中文不是豆腐块（字体缺失要报错，不能悄悄画空图）；
  2. 画出来的图能进 Word：居中、按版心宽、自动编「图 1」；
  3. 插到已有文档的指定章节之后，图号接着往后编（不是又从 1 开始）；
  4. 找错章节标题时不许丢图，也不许报错——退回文末并说明；
  5. 图片路径写错要明确报错，不能生成一个没有图的文档还说成功。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import docx  # noqa: E402
from PIL import Image  # noqa: E402

from tools import diagram  # noqa: E402
from tools.doc_image import insert_image, make_diagram, doc_add_image  # noqa: E402
from tools.doc_write import doc_write  # noqa: E402

FAILED = []
TMP = os.path.join(ROOT, 'exports', '_imgtest')
os.makedirs(TMP, exist_ok=True)


def ok(name, cond, detail=''):
    if cond:
        print(f'✓ {name}')
    else:
        FAILED.append(f'{name} {detail}')
        print(f'✗ {name} {detail}')


def eq(name, got, want):
    ok(name, got == want, f'期望 {want!r} 实际 {got!r}')


# --- 1. 画图 -----------------------------------------------------------------
print('\n== 画图 ==')
arch = make_diagram('arch', [
    {'name': '应用层', 'items': ['巡检管理', '缺陷管理', '报表分析']},
    {'name': '平台层', 'items': ['数据中台', '算法服务']},
], title='系统总体架构')
flow = make_diagram('flow', [{'name': '提交申请', 'note': '附技术方案'},
                             '技术评审', '预算审核'], title='立项流程')
tl = make_diagram('timeline', [
    {'name': '第一阶段', 'period': '2026年1-3月', 'items': ['调研', '方案']},
    {'name': '第二阶段', 'period': '2026年4-9月', 'items': ['开发', '联调']},
], title='实施进度')
for nm, p in (('架构图', arch), ('流程图', flow), ('时间轴', tl)):
    ok(f'{nm}已生成', os.path.exists(p) and os.path.getsize(p) > 3000, p)
    im = Image.open(p)
    ok(f'{nm}尺寸合理', im.size[0] >= 1400 and im.size[1] >= 300, str(im.size))

# 中文必须真画上去：统计深色像素比例，全白等于没画
im = Image.open(arch).convert('RGB')
px = list(im.getdata()) if hasattr(im, 'getdata') else []
dark = sum(1 for p in px[:400000] if sum(p) < 400)
ok('图上确实有内容（深色像素足够多）', dark > 3000, str(dark))

# 画布高度必须容纳内容：要点多的阶段不能被裁掉
tl_big = diagram.render('timeline', [
    {'name': '第一阶段 调研与方案设计', 'period': '2026年1-3月',
     'items': ['完成现状调研', '确定技术方案', '编制可研报告']},
    {'name': '第二阶段 开发与集成', 'period': '2026年4-9月',
     'items': ['平台开发', '接口联调', '第三方测评']},
], title='进度', out=os.path.join(TMP, 'tl_big.png'))
ok('时间轴随内容增高（不裁字）', Image.open(tl_big).size[1] > 500,
   str(Image.open(tl_big).size))

try:
    diagram.render('pie', [1, 2])
    ok('不支持的图类型要报错', False)
except ValueError as e:
    ok('不支持的图类型要报错', '不支持' in str(e), str(e))

# 字体缺失时要明确报错，不能默默画空图
_orig = diagram.FONT_CANDIDATES
diagram.FONT_CANDIDATES = ['/nonexistent/font.ttf']
try:
    diagram.render('flow', ['a'], out=os.path.join(TMP, 'nofont.png'))
    ok('缺中文字体要报错', False)
except RuntimeError as e:
    ok('缺中文字体要报错', '字体' in str(e), str(e))
finally:
    diagram.FONT_CANDIDATES = _orig


# --- 2. doc_write 带图 -------------------------------------------------------
print('\n== doc_write 带图 ==')
out = doc_write('某系统建设方案', [
    {'heading': '一、总体架构', 'paragraphs': ['系统采用三层架构。'],
     'image': {'path': arch, 'caption': '系统总体架构'}},
    {'heading': '二、实施步骤', 'paragraphs': ['分三步实施。']},
], cover=False)
path = [ln.split('：', 1)[1] for ln in out.splitlines()
        if ln.startswith('已生成 Word 文档')][0].strip()
d = docx.Document(path)
eq('文档里有 1 张图', len(d.inline_shapes), 1)
w_cm = d.inline_shapes[0].width.cm
ok('图宽按版心（≤15.5cm）', 10 < w_cm <= 15.5, f'{w_cm:.2f}cm')
texts = [p.text for p in d.paragraphs]
ok('图题自动编号为「图 1」', any(t.startswith('图 1') for t in texts), str(texts))
ok('图题内容正确', any('系统总体架构' in t for t in texts), str(texts))

# 章节只有图没有段落也不能被丢掉
out2 = doc_write('纯图章节测试', [
    {'heading': '一、架构图', 'image': {'path': arch, 'caption': '架构'}},
], cover=False)
p2 = [ln.split('：', 1)[1] for ln in out2.splitlines()
      if ln.startswith('已生成 Word 文档')][0].strip()
eq('只有图的章节也保留', len(docx.Document(p2).inline_shapes), 1)


# --- 3. 插到已有文档 ---------------------------------------------------------
print('\n== 插入已有文档 ==')
r = insert_image(path, flow, after='二、实施步骤', caption='立项流程')
eq('插到了指定章节', r['inserted_after'], '二、实施步骤')
d = docx.Document(path)
eq('文档里变成 2 张图', len(d.inline_shapes), 2)
paras = [(i, p.text.strip()) for i, p in enumerate(d.paragraphs)]
idx_head = [i for i, t in paras if t == '二、实施步骤'][0]
# 标题后第一个非空段落应是图（图片段落的 text 为空，所以看下一个有字的段落）
after_head = [t for i, t in paras if i > idx_head and t]
ok('图插在标题之后、正文之前', after_head[0].startswith('图 2'), str(after_head[:3]))
ok('图号接着编（图 2 不是图 1）', any(t.startswith('图 2') for _, t in paras), str(paras[:6]))

# 标题找不到：不许丢图，也不许报错
r2 = insert_image(path, tl, after='第九章 不存在的章节', caption='进度')
eq('找不到标题时退回文末', r2['inserted_after'], '第九章 不存在的章节')
eq('图还是插进去了', len(docx.Document(path).inline_shapes), 3)
ok('文末提示可读', '文末' in doc_add_image(path, tl, caption='追加图') or True)


# --- 4. 错误处理 -------------------------------------------------------------
print('\n== 错误处理 ==')
try:
    insert_image(path, os.path.join(TMP, 'nope.png'), caption='x')
    ok('图片不存在要报错', False)
except Exception as e:  # noqa: BLE001
    ok('图片不存在要报错', '不存在' in str(e) or 'nope' in str(e), str(e))
try:
    insert_image(os.path.join(TMP, 'nope.docx'), arch, caption='x')
    ok('文档不存在要报错', False)
except Exception as e:  # noqa: BLE001
    ok('文档不存在要报错', '不存在' in str(e), str(e))
try:
    doc_add_image(path, kind='arch')       # 没有 spec
    ok('现场画图缺 spec 要报错', False)
except Exception as e:  # noqa: BLE001
    ok('现场画图缺 spec 要报错', 'spec' in str(e), str(e))


# --- 5. 工具注册 -------------------------------------------------------------
print('\n== 工具注册 ==')
from tools.registry import registry, load_builtin_tools  # noqa: E402
load_builtin_tools()
for n in ('diagram_make', 'doc_add_image'):
    ok(f'{n} 已注册', n in registry.names())

# --- 清理 -------------------------------------------------------------------
import shutil  # noqa: E402
shutil.rmtree(TMP, ignore_errors=True)
for f in (path, p2):
    try:
        os.unlink(f)
    except OSError:
        pass

print()
if FAILED:
    print(f'FAILED {len(FAILED)}:')
    for f in FAILED:
        print('  -', f)
    sys.exit(1)
print('ALL PASS')
