#!/usr/bin/env python3
"""交付文件名净化（tools/naming.py）的测试。

背景（Q-57）：没配单位信息时，模型把发文机关写成「××公司」，标题于是成了
《××公司关于开展冬季设备安全检查的通知》，用户收到的文件叫
「××公司关于开展冬季设备安全检查的通知_改稿_20261206_114712.docx」——
手机上一列出来就是模板。占位记号是给正文用的，不该进文件名。

跑法：./venv/bin/python tests/test_naming.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 交付目录必须在 import config 之前指到临时目录：本测试会真写一份 docx，
# 不能落在用户的 exports/ 里（config.EXPORT_DIR 读这个环境变量）。
_EXPORTS = tempfile.mkdtemp(prefix='name-exports-')
os.environ['RAG_EXPORT_DIR'] = _EXPORTS

FAIL = []


def check(name, ok, detail=''):
    if ok:
        print('  ✓ ' + name)
    else:
        print('  ✗ ' + name + ('  ' + str(detail) if detail else ''))
        FAIL.append(name)


def main():
    from tools.naming import safe_name, strip_placeholder

    print('\n== 剥占位前缀 ==')
    cases = [
        ('××公司关于开展冬季设备安全检查的通知', '关于开展冬季设备安全检查的通知'),
        ('×××电力有限公司年度工作总结', '年度工作总结'),
        ('XX集团关于报送2026年计划的请示', '关于报送2026年计划的请示'),
        ('某某公司管理制度', '管理制度'),
        ('＿＿单位年度总结', '年度总结'),
        ('××××通知', '通知'),
        ('××公司××部门检查记录', '检查记录'),      # 粘两层也要剥干净
    ]
    for src, want in cases:
        check(f'{src} → {want}', strip_placeholder(src) == want, strip_placeholder(src))

    print('\n== 不该动的 ==')
    for keep in ('国电北仑发电有限公司年度小结',
                 '关于进一步加强班组建设的通知',
                 '600×800尺寸的机柜选型方案',
                 '关于××的通知'):                        # 中间的占位不动，剥了反而更怪
        check(f'{keep} 保持原样', strip_placeholder(keep) == keep, strip_placeholder(keep))

    print('\n== 非法字符与扩展名 ==')
    check('去路径分隔符', safe_name('a/b:c*d') == 'a_b_c_d', safe_name('a/b:c*d'))
    check('去扩展名', safe_name('报告.docx', exts=('.docx',)) == '报告')
    check('去扩展名+剥占位',
          safe_name('××公司报告.pptx', exts=('.pptx',)) == '报告',
          safe_name('××公司报告.pptx', exts=('.pptx',)))
    check('空名给默认', safe_name('', '未命名文档') == '未命名文档')
    check('超长截断', len(safe_name('长' * 200)) == 80, len(safe_name('长' * 200)))

    print('\n== 四个写文件工具都走同一份 ==')
    from tools.docx_kit import safe_filename
    from tools import ppt_write, xlsx_write, pdf_write
    title = '××公司关于开展冬季设备安全检查的通知'
    got = {
        'docx': safe_filename(title),
        'pptx': ppt_write._safe(title),
        'xlsx': xlsx_write._safe(title),
        'pdf': pdf_write._safe(title),
    }
    for k, v in got.items():
        check(f'{k} 文件名没有 ××', '×' not in v and v == '关于开展冬季设备安全检查的通知', v)

    print('\n== doc_write 真写一次（文件名落盘） ==')
    import re as _re
    import tools.doc_write as DW
    msg = DW.doc_write(title, [{'heading': '一、范围', 'paragraphs': ['各单位按清单自查。']}])
    m = _re.search(r'(/[^\s：]+\.docx)', msg)     # doc_write 回的是人话，路径在里头
    path = m.group(1) if m else ''
    check('回了文件路径', bool(path), msg[:80])
    base = os.path.basename(path)
    check('落盘文件名不含 ××', '×' not in base, base)
    check('落盘文件在临时目录', os.path.dirname(path) == _EXPORTS, path)
    check('标题里的正文没被改', '关于开展冬季设备安全检查的通知' in base, base)

    print()
    if FAIL:
        print(f'FAILED {len(FAIL)}:')
        for f in FAIL:
            print('  -', f)
        sys.exit(1)
    print('ALL PASS')


if __name__ == '__main__':
    main()
