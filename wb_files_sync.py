#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wb_files_sync.py — 巴比（WorkBuddy）对话里产生的文件，同步进知识中枢。

背景（2026-12-08）
------------------
巴比每天把会话导出成 md 传到 sources/workdocs/对话/xiaomi/，但**只导对话文本**：
对话里让它做的 PPT/PDF/表格/图，文件本体留在它自己的工作区
（旧版是 workbuddy/workbuddy/我的助手，2.176 起是 workbuddy/workbuddy/<日期目录>），
知识中枢这边一个都没有。
于是「对话记录」里能看到「做好了 v5 了」，点不到 v5。

做法
----
1. 扫工作区，按白名单挑「成品类」文件（文档/图片/压缩包），跳过代码、依赖、密钥；
2. 复制到 sources/workdocs/对话/xiaomi/附件/，保留子目录结构；内容没变就跳过（幂等）；
3. 关联：在 xiaomi 的会话 md 里搜文件名，命中就记下「哪一天、哪个会话提过它」
   ——这样页面上能按天把文件挂回对话；
4. 落地索引 data/conv_xiaomi_files.json，供 /api/conversations 读。

不碰的东西
----------
ops/（补丁、升级包、secrets）、frontend/（48MB 前端源码）、node_modules、
__pycache__、.git、venv —— 它们不是「对话产生的文件」，塞进来只会撑爆库。

用法
----
    python3 wb_files_sync.py            # 同步 + 关联 + 写索引
    python3 wb_files_sync.py --dry      # 只看会同步什么，不落盘
    python3 wb_files_sync.py --json     # 机器可读结果
"""
import os
import sys
import json
import time
import hashlib
import shutil
import re
import glob

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import config  # noqa: E402


def _wb_root():
    """WorkBuddy 客户端数据根。

    以前写死 /vol2/@appdata/workbuddy/workbuddy/我的助手 —— 那是旧 NAS 的布局；
    搬到 1.4（数据卷 /vol1）后 cron 每 10 分钟报「工作区不存在」，附件永远同步不进来。
    现在跟着 config.APPS_ROOT 走，RAG_WB_ROOT 可覆盖；新旧两种结构都找：
      旧版：<apps>/workbuddy/workbuddy/我的助手
      2.176：<apps>/workbuddy/workbuddy/<日期目录>
    """
    env = (os.environ.get('RAG_WB_ROOT') or '').strip()
    if env:
        return env
    roots = []
    try:
        import config
        roots.append(config.APPS_ROOT)
    except Exception:
        pass
    # 1.4 上 rag-stack 物理路径在 /vol2/apps（APPS_ROOT 会推成 /vol2），
    # 而 WorkBuddy 在 /vol1/@appdata；HOME=<apps_root>/trim.dsh/home 能反推出来。
    h = (os.environ.get('HOME') or '').strip()
    if h:
        roots.append(os.path.dirname(os.path.dirname(h)))
    for apps in roots:
        base = os.path.join(apps, 'workbuddy', 'workbuddy')
        for cand in (os.path.join(base, '我的助手'), base):
            if os.path.isdir(cand):
                return cand
    base = os.path.join(roots[0] if roots else '/vol1/@appdata', 'workbuddy', 'workbuddy')
    return os.path.join(base, '我的助手')


WB_ROOT = _wb_root()
CONV_DIR = os.path.join(config.WORKDOCS_DIR, '对话', 'xiaomi')
DST_ROOT = os.path.join(CONV_DIR, '附件')
INDEX = os.path.join(config.DATA_DIR, 'conv_xiaomi_files.json')

# 「成品」白名单：文档、表格、演示、图片、音视频、压缩包
EXTS = {
    '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.pdf', '.wps', '.ofd',
    '.md', '.txt', '.csv', '.html', '.htm',
    '.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg',
    '.mp4', '.mp3', '.wav',
    '.zip',
}
# 这些目录不是对话产物：依赖/缓存/版本库/虚拟环境/密钥/前端源码
SKIP_DIRS = {
    'node_modules', '__pycache__', '.git', 'venv', '.venv', 'dist', 'build',
    '.workbuddy', '.cloudstudio', 'secrets', 'ops', 'frontend', '.dsh-ppt',
    '.cache', '.next', '_work',
}
MAX_BYTES = 30 * 1024 * 1024       # 单文件 30MB 以上不进（PPT 大图能到 8MB，留余量）

# md 文件名长这样：2026-12-06#4ba3d996-p040.md
MD_RE = re.compile(r'^(\d{4}-\d{2}-\d{2})#([0-9a-f-]+)-p\d+\.md$')


def _sha256(path, limit=8 * 1024 * 1024):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _skip_dir(name):
    return name in SKIP_DIRS or name.startswith('.')


def collect(root=WB_ROOT):
    """挑出白名单内的文件；返回 [(绝对路径, 相对路径)]。"""
    out = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if not _skip_dir(d)]
        for fn in fns:
            if fn.startswith('.'):
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext not in EXTS:
                continue
            p = os.path.join(dp, fn)
            try:
                if os.path.getsize(p) > MAX_BYTES:
                    continue
            except OSError:
                continue
            out.append((p, os.path.relpath(p, root)))
    out.sort(key=lambda x: x[1])
    return out


def _md_mentions():
    """读 xiaomi 的会话 md，建「文件名 → 提到它的日期/会话」映射。"""
    idx = {}
    for p in sorted(glob.glob(os.path.join(CONV_DIR, '*.md'))):
        m = MD_RE.match(os.path.basename(p))
        if not m:
            continue
        day, sid = m.group(1), m.group(2)
        try:
            with open(p, 'r', encoding='utf-8', errors='replace') as f:
                text = f.read()
        except OSError:
            continue
        # 只认「带扩展名的完整文件名」，避免 "产品介绍" 这种泛词乱命中
        for name in set(re.findall(r'([^\s/\\（）()\[\]，,。:：；;"\'`|]+\.(?:docx?|xlsx?|pptx?|pdf|wps|ofd|md|csv|png|jpe?g|gif|svg|zip))', text, re.I)):
            name = name.strip('`*_')
            idx.setdefault(name, set()).add((day, sid))
    return idx


def _nearest_day(mentions, mtime_day):
    """一堆命中里挑最靠近文件修改日的那天（文件多半就是那天生成的）。"""
    if not mentions:
        return None, None
    best = min(mentions, key=lambda x: abs(_d2i(x[0]) - _d2i(mtime_day)))
    return best


def _d2i(day):
    try:
        return int(day.replace('-', ''))
    except Exception:
        return 0


def run(dry=False, verbose=True):
    if not os.path.isdir(WB_ROOT):
        if verbose:
            print(f'[wb-files] 工作区不存在：{WB_ROOT}'
                  f'（WorkBuddy 还没用过就是这样；路径不对可用 RAG_WB_ROOT 指定）')
        return {'ok': False, 'error': 'no workspace', 'added': 0, 'root': WB_ROOT}

    files = collect()
    mentions = _md_mentions()
    os.makedirs(DST_ROOT, exist_ok=True)

    rows, added, skipped = [], 0, 0
    for src, rel in files:
        try:
            st = os.stat(src)
        except OSError:
            continue
        base = os.path.basename(rel)
        mday = time.strftime('%Y-%m-%d', time.localtime(st.st_mtime))
        hit_day, hit_sid = _nearest_day(mentions.get(base), mday)
        dst = os.path.join(DST_ROOT, rel)

        same = False
        if os.path.exists(dst):
            try:
                if os.path.getsize(dst) == st.st_size:
                    same = True
            except OSError:
                pass
        if same:
            skipped += 1
        elif dry:
            added += 1
        else:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            added += 1

        rows.append({
            'rel': rel,
            'name': base,
            'size': st.st_size,
            'mtime': time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime)),
            'day': hit_day or mday,          # 对话里提过 → 挂那天；没提过 → 按文件日期
            'session': hit_sid or '',
            'linked': bool(hit_day),         # 是否真的在对话里被提到
            'sha256': '' if dry else _sha256(dst if os.path.exists(dst) else src),
            'subdir': os.path.dirname(rel),
        })

    payload = {
        'generated': time.strftime('%Y-%m-%d %H:%M:%S'),
        'root': WB_ROOT,
        'dst': DST_ROOT,
        'total': len(rows),
        'bytes': sum(r['size'] for r in rows),
        'linked': sum(1 for r in rows if r['linked']),
        'files': rows,
    }
    if not dry:
        os.makedirs(os.path.dirname(INDEX), exist_ok=True)
        tmp = INDEX + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
        os.replace(tmp, INDEX)

    if verbose:
        print(f'[wb-files] 候选 {len(rows)} 个 / '
              f'{payload["bytes"]/1048576:.1f}MB，新增 {added}，未变 {skipped}，'
              f'对话里提过 {payload["linked"]} 个')
        for r in rows[:8]:
            mark = '对话引用' if r['linked'] else '按日期'
            print(f'  {r["mtime"]}  {r["size"]/1024:>8.0f}K  {mark}  {r["rel"]}')
        if len(rows) > 8:
            print(f'  …其余 {len(rows)-8} 个见 {os.path.relpath(INDEX, BASE)}')
    return {'ok': True, 'added': added, 'skipped': skipped,
            'total': len(rows), 'linked': payload['linked']}


def by_day(day):
    """给页面用：某一天的附件清单。"""
    d = {}
    try:
        with open(INDEX, 'r', encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    out = []
    for r in d.get('files') or []:
        if r.get('day') != day:
            continue
        out.append({
            'name': r.get('name'),
            'rel': r.get('rel'),
            'size': r.get('size'),
            'mtime': r.get('mtime'),
            'linked': bool(r.get('linked')),
            'url': '/convfile/' + r.get('rel', ''),
        })
    out.sort(key=lambda x: x.get('mtime') or '')
    return out


if __name__ == '__main__':
    dry = '--dry' in sys.argv
    as_json = '--json' in sys.argv
    r = run(dry=dry, verbose=not as_json)
    if as_json:
        print(json.dumps(r, ensure_ascii=False))
    sys.exit(0 if r.get('ok') else 1)
