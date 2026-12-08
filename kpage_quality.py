#!/usr/bin/env python3
"""知识页质量控制: 证据校验 + 低质重试"""
import os, sys, json, re, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config
import rag_utils as ru


def norm(s):
    return re.sub(r'[\s，。、；：""''（）()【】\[\]|]+', '', s or '')


def check_evidence(point, source_text):
    """验证要点是否有原文支撑"""
    evidence = norm(point.get('evidence', ''))
    if len(evidence) < 4:
        return False, 'evidence过短'
    src = norm(source_text)
    if evidence in src:
        return True, '原文匹配'
    # 模糊匹配: 证据的前半段是否在原文
    if len(evidence) >= 8:
        half = evidence[:len(evidence) // 2]
        if half in src:
            return True, '部分匹配'
    return False, '原文中未找到'


def validate_page(page, source_text):
    """校验知识页质量,返回(ok, score, issues)"""
    issues = []
    pts = page.get('points') or []
    if len(pts) < 2:
        issues.append('要点少于2条')
    if not page.get('title') or len(page['title']) < 3:
        issues.append('标题缺失')
    if not page.get('summary'):
        issues.append('摘要缺失')
    good = 0
    for i, p in enumerate(pts):
        ok, why = check_evidence(p, source_text)
        if ok:
            good += 1
        else:
            issues.append(f'要点{i + 1}证据不足({why})')
    total = max(len(pts), 1)
    score = round(good / total * 100)
    ok = score >= 60 and len(pts) >= 2 and bool(page.get('title'))
    return ok, score, issues


def source_text_for_page(page):
    """按知识页记录定位原文, 先直连路径再按文件名兜底。"""
    src = page.get('source')
    if src:
        try:
            p = ru.ensure_under(os.path.join(config.WORKDOCS_DIR, src), config.WORKDOCS_DIR)
            if os.path.isfile(p):
                return p
        except (ValueError, OSError):
            pass
    name = page.get('source_name')
    if name:
        for cand in glob.glob(os.path.join(config.WORKDOCS_DIR, '**', glob.escape(name)),
                              recursive=True):
            if os.path.isfile(cand):
                return cand
    return None


if __name__ == '__main__':
    files = sorted(glob.glob(os.path.join(config.KPAGE_DIR, '*.json')))
    print(f'校验 {len(files)} 个知识页')
    for f in files:
        p = ru.read_json(f, None)
        if not isinstance(p, dict):
            continue
        try:
            src_path = source_text_for_page(p)
            if not src_path:
                print(f'  ⚠️ {p.get("title", "?")}: 原文未找到')
                continue
            if src_path.lower().endswith(('.md', '.txt')):
                txt = ru.read_text(src_path)
            else:
                from markitdown import MarkItDown
                txt = MarkItDown().convert(src_path).text_content or ''
            ok, score, issues = validate_page(p, txt)
            flag = '✅' if ok else '⚠️'
            print(f'  {flag} {p.get("title", "?")[:22]} 质量{score}分 {len(issues)}问题')
        except Exception as e:
            print(f'  ✗ {os.path.basename(f)}: {str(e)[:60]}')
