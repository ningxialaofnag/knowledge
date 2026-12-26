#!/usr/bin/env python3
"""conv_import_doubao.py — 把「豆包」导出的 Markdown 并进对话归档。

豆包 App 导出的格式（sources/**/*豆包*.md，一次导出按月切文件）：

    # 豆包 · 2026-10（第 21/23 部分）

    > 会话 ID: 12839238943746 ｜ 创建: … ｜ 消息数: 1328

    ## 我（2026-10-02 16:44）

    …用户说的话…

    ## 豆包（2026-10-02 16:44）

    …豆包的回答（里面还会有 ### 小标题，不能误当分段）…

这里把它拆成 data/conversations/YYYY-MM-DD.json 里与 DSH/巴比 同构的条目：
session = doubao:<会话ID>，seq 由「时间+正文哈希」派生，重复导入幂等。

用法：
  ./venv/bin/python conv_import_doubao.py --stats   # 只看能拆出多少
  ./venv/bin/python conv_import_doubao.py           # 导入（幂等）
  ./venv/bin/python conv_import_doubao.py --dry-run # 只报数不落盘
"""
from __future__ import annotations

import glob
import hashlib
import os
import re
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import config
import rag_utils as ru

MAX_TEXT = 4000
# 「## 我（2026-10-02 16:44）」/「## 豆包（…）」是分段点；正文里的 ### 不受影响
_SECTION = re.compile(r'(?m)^##[ \t]+(我|豆包)[ \t]*（([\d\- :]{10,19})）[ \t]*$')
_SESSION = re.compile(r'会话\s*ID[：:]\s*(\d+)')


# 导出目录可配（设置页「对话记录同步」写进 env；不配就是 sources/ 全局搜）。
# 2026-12-12：改成每次调用时再解析——写死成模块常量时，改 BASE 或中途改 env 都不生效，
# tests/test_conv_sources.py 把 BASE 指到临时目录后仍然扫到正式归档（一轮读进 64 个文件、
# 11292 条消息），用例从「首轮 3 条」直接错到 11292 条。
def src_root():
    return (os.environ.get('KB_DOUBAO_DIR') or '').strip() or config.SOURCES_DIR


# 旧名字保留成「导入那一刻的快照」，只给外部看路径用；真正取目录请调 src_root()。
SRC_ROOT = src_root()


def find_files(root=None):
    """找出豆包对话 md。

    实时同步守护按会话标题命名文件（如「2026-12-25 解决MacBook访问GitHub问题.md」），
    文件名里不一定有「豆包」两字；只看文件名会漏掉大多数实时同步会话。
    因此：文件名带「豆包」的仍算候选；其它 .md 只要开头含「会话 ID: 数字」
    也认（只读文件头 8KB，不把整个大文件读进内存）。
    """
    base = root or src_root()
    out = []
    for f in sorted(glob.glob(os.path.join(base, '**', '*.md'), recursive=True)):
        if '豆包' in os.path.basename(f):
            out.append(f)
            continue
        try:
            with open(f, encoding='utf-8', errors='ignore') as fh:
                head = fh.read(8192)
        except OSError:
            continue
        if _SESSION.search(head):
            out.append(f)
    return out


def count_transcripts(root=None):
    """真正能解析的对话文件数（列表页说真话，不把普通 md 算成聊天记录）。"""
    n = 0
    for f in find_files(root):
        try:
            with open(f, encoding='utf-8', errors='ignore') as fh:
                if _SESSION.search(fh.read(8192)):
                    n += 1
        except OSError:
            continue
    return n


def session_id(text, path):
    m = _SESSION.search(text)
    if m:
        return m.group(1)
    # 没有会话 ID 的（比如「豆包文件-飞书链接索引」）不是对话转录，跳过
    return ''


def parse_file(path):
    """拆出 [(session, role, dt, text)]；无法解析返回 []。"""
    try:
        text = open(path, encoding='utf-8', errors='ignore').read()
    except OSError:
        return []
    sid = session_id(text, path)
    if not sid:
        return []
    marks = list(_SECTION.finditer(text))
    out = []
    for i, m in enumerate(marks):
        who = m.group(1)
        ts_txt = m.group(2).strip()
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[m.end():end].strip()
        if not body:
            continue
        dt = None
        for _fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
            try:
                dt = datetime.strptime(ts_txt, _fmt)
                break
            except ValueError:
                continue
        if dt is None:
            continue
        role = 'user' if who == '我' else 'assistant'
        out.append((f'doubao:{sid}', role, dt, body[:MAX_TEXT]))
    return out


_TITLE_PREFIX = re.compile(r'^【[^\n]{1,80}】\n')
_IMAGE_TAG = re.compile(r'<image_local_path>.*?(?:</image_local_path>|$)', re.S)
_IMAGE_REF = re.compile(r'@image#\d+:[^\s]+')
_HR = re.compile(r'(?m)^\s*---\s*$')


def norm_text(text):
    """去重/算 seq 用的正文归一化：去掉标题前缀、图片临时标记、分隔线和多余空白。

    同一句话经 WorkBuddy 本机 JSONL 和旧 md 两条导入路径进来时，正文可能只差
    一个「【会话标题】」前缀、几根 --- 或 <image_local_path> 尾巴。这些不是新消息，
    归一化后必须得到同一个 key，否则重复项会永久留在按天文件里。
    """
    t = str(text or '')
    t = _TITLE_PREFIX.sub('', t)
    t = _IMAGE_TAG.sub('', t)
    t = _IMAGE_REF.sub('', t)
    t = _HR.sub('', t)
    return re.sub(r'\s+', ' ', t).strip()


def message_key(m):
    """消息身份：来源 + 毫秒时间 + 角色 + 归一化正文。与 seq/datetime 写法无关。"""
    return (str(m.get('session') or ''), int(m.get('ts') or 0),
            str(m.get('role') or ''), norm_text(m.get('text', '')))


def _entry(role, dt, body):
    # naive/aware 都先落到本机时区：以前 wb_conv_export 传 naive、xiaomi 传 aware，
    # 同一句话的 isoformat 不同 → seq 不同 → 重复入库。
    # naive 按本机时区解释；aware 转成本机时区。最后都带同一个本地 offset。
    dt = dt.astimezone()
    ts_ms = int(dt.timestamp() * 1000)
    key = f'{ts_ms}|{role}|{norm_text(body)}'.encode('utf-8')
    seq = int(hashlib.sha1(key).hexdigest()[:12], 16)
    return {'session': '', 'seq': seq, 'role': role,
            'time': dt.strftime('%H:%M:%S'), 'ts': ts_ms, 'text': body}


def _origin_id(m):
    return str((m or {}).get('origin_id') or '').strip()


def merge_days(buckets):
    """把 {day: [entries]} 并进按天文件，按内容身份去重。返回新增数。

    S-622：不同设备/客户端的消息即使 session 恰好同名，也按 origin_id 分开保存。
    旧归档没有 origin_id：新消息第一次带来来源身份时就地补上，不重复追加；
    老的、不区分来源的导入路径（豆包 md / xiaomi 导出）仍按原口径去重。
    """
    conv_dir = config.CONV_DIR
    os.makedirs(conv_dir, exist_ok=True)
    added = 0
    for day, entries in sorted(buckets.items()):
        path = os.path.join(conv_dir, day + '.json')
        existing = ru.read_json(path, []) or []
        if not isinstance(existing, list):
            existing = []
        seen_origin = set()
        seen_any = set()
        legacy = {}
        for m in existing:
            if not isinstance(m, dict):
                continue
            k = message_key(m)
            seen_any.add(k)
            oid = _origin_id(m)
            if oid:
                seen_origin.add((k, oid))
            else:
                legacy.setdefault(k, []).append(m)
        fresh = []
        dirty = False
        for m in entries:
            k = message_key(m)
            oid = _origin_id(m)
            if oid:
                if (k, oid) in seen_origin:
                    continue
                pending = legacy.get(k)
                if pending:
                    # 旧消息缺来源：这一份来源对上后补写身份，不再多存一条。
                    old = pending.pop(0)
                    if not pending:
                        legacy.pop(k, None)
                    old['origin_id'] = oid
                    if m.get('origin_label'):
                        old['origin_label'] = m.get('origin_label')
                    seen_origin.add((k, oid))
                    dirty = True
                    continue
                seen_origin.add((k, oid))
                seen_any.add(k)
                fresh.append(m)
            else:
                # 仍走旧导入路径的消息保留原去重（与旧数据、其它导入不重复）。
                if k in seen_any:
                    continue
                seen_any.add(k)
                fresh.append(m)
        if not fresh:
            # 即便没有新增消息，也可能刚给旧消息补了来源身份，需要写回。
            if dirty:
                ru.write_json(path, existing)
            continue
        existing.extend(fresh)
        existing.sort(key=lambda x: (x.get('ts') or 0, x.get('seq') or 0))
        ru.write_json(path, existing)
        added += len(fresh)
    return added


def run(dry_run=False, verbose=True, root=None):
    # root: 允许应用内同步把刚导出的文件直接交给这里，不必临时改进程环境变量。
    files = find_files(root)
    buckets = {}
    total = 0
    parsed_files = 0
    for f in files:
        rows = parse_file(f)
        if rows:
            parsed_files += 1
        for sid, role, dt, body in rows:
            e = _entry(role, dt, body)
            e['session'] = sid
            buckets.setdefault(dt.strftime('%Y-%m-%d'), []).append(e)
            total += 1
    uniq = len({(e['session'], e['seq']) for arr in buckets.values() for e in arr})
    if verbose:
        print(f'[doubao] 文件 {len(files)} 个，可解析 {parsed_files} 个，'
              f'消息 {total} 条（去重后 {uniq}），涉及 {len(buckets)} 天')
    if dry_run:
        return {'files': len(files), 'parsed': parsed_files,
                'messages': total, 'unique': uniq, 'days': len(buckets), 'added': 0}
    added = merge_days(buckets)
    if verbose:
        print(f'[doubao] 新增入库 {added} 条')
    return {'files': len(files), 'parsed': parsed_files, 'messages': total,
            'unique': uniq, 'days': len(buckets), 'added': added}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if '--stats' in argv or '--dry-run' in argv:
        run(dry_run=True)
    else:
        run()
    return 0


if __name__ == '__main__':
    sys.exit(main())
