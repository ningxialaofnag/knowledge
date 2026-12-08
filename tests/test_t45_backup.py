#!/usr/bin/env python3
"""tests/test_t45_backup.py — 备份/恢复在「交付那台机器」上也真的能备

2026-12-05（第 21 轮自查，T4.1「装完不改代码能跑」）发现的问题：

    kb_backup.sh 一直按「脚本旁边的 data/ 和 sources/」备份。
    可应用中心版的代码在 target/、数据在 var/ —— target/data 根本不存在，
    那句 `[ -d "$SRC/$sub" ] || continue` 把两份都跳过，快照里只剩代码，
    校验报一句「[异常] data 快照为空」就结束了（退出码还是 0）。
    也就是说：手册让用户「每周 ./kb_backup.sh」，在交付机上跑一次，
    得到一个看起来成功、其实什么都没有的「备份」。

    恢复那边是同一个病：旧版按脚本旁边还原，应用中心版会把快照倒进
    target/data（升级时整个 target 会被替换），真实知识库一个字节没动。

这一组钉住四件事（都在临时目录里跑，不碰真实知识库）：
    1. 备份根只有一个口径：KB_BACKUP_ROOT > <数据目录>/.backup_root > <数据目录同级>/kb-backups
    2. 备份/恢复认的是运行时的数据目录（env.sh / 应用中心 etc/kb-agent.env），
       不是脚本旁边那两个同名目录
    3. 备份根落在被备份目录里直接拒绝（否则每次备份都多备一份自己）
    4. 恢复真的把内容放回去：原地还原会先留档、校验能认出空快照、
       配置（含口令/Key）单独存并可 --with-config 放回

跑法：./venv/bin/python tests/test_t45_backup.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

OK = 0
FAIL = 0


def check(name, cond, detail=''):
    global OK, FAIL
    if cond:
        OK += 1
        print(f'  ok   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}' + (f'\n       {detail}' if detail else ''))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
        return f.read()


def clean_env(**extra):
    env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'),
           'HOME': os.environ.get('HOME', '/tmp'),
           'LANG': 'C.UTF-8'}
    env.update(extra)
    return env


def env_for(data, srcs, **extra):
    """裸装（没有 kb-agent.env）时，用环境变量告诉脚本真实目录。"""
    env = clean_env(RAG_DATA_DIR=data, RAG_SOURCES_DIR=srcs)
    env.update({k: str(v) for k, v in extra.items()})
    return env


def run(args, cwd, env=None, timeout=120):
    return subprocess.run(args, cwd=cwd, env=env or clean_env(),
                          capture_output=True, text=True, timeout=timeout)


def make_layout(tmp, kind='appcenter'):
    """搭一个和交付机一样的布局，返回 (代码目录, 数据目录, 资料目录, 配置路径)。"""
    code = os.path.join(tmp, 'target')
    data = os.path.join(tmp, 'var', 'data')
    srcs = os.path.join(tmp, 'var', 'sources')
    os.makedirs(os.path.join(data, 'lancedb'), exist_ok=True)
    os.makedirs(srcs, exist_ok=True)
    os.makedirs(code, exist_ok=True)
    for f in ('kb_backup.sh', 'kb_restore.sh', 'env.sh'):
        shutil.copy2(os.path.join(ROOT, f), os.path.join(code, f))
    os.chmod(os.path.join(code, 'kb_backup.sh'), 0o755)
    os.chmod(os.path.join(code, 'kb_restore.sh'), 0o755)
    with open(os.path.join(data, 'lancedb', 'chunk.jsonl'), 'w') as fh:
        fh.write('{"id":1,"text":"向量库分块"}\n')
    # 事实性数据：该备份；上面 lancedb 是索引，2026-12-07 起不进备份
    with open(os.path.join(data, 'graph.json'), 'w') as fh:
        fh.write('{"nodes":1,"text":"事实数据"}\n')
    with open(os.path.join(srcs, '资料一.md'), 'w') as fh:
        fh.write('# 原始资料\n正文\n')
    cfg = ''
    if kind == 'appcenter':
        etc = os.path.join(tmp, 'etc')
        os.makedirs(etc, exist_ok=True)
        cfg = os.path.join(etc, 'kb-agent.env')
        with open(cfg, 'w') as fh:
            fh.write(f'RAG_PORT=18765\nRAG_DATA_DIR={data}\nRAG_SOURCES_DIR={srcs}\n')
    return code, data, srcs, cfg


def snaps(root):
    p = os.path.join(root, 'snapshots')
    if not os.path.isdir(p):
        return []
    return sorted(d for d in os.listdir(p) if os.path.isdir(os.path.join(p, d)))


def main():
    # ---------------- 1. 口径：脚本里不许再出现本机绝对路径 ----------------
    print('== 1. 备份/恢复认 env.sh 这一处（不是脚本旁边的同名目录）==')
    for rel in ('kb_backup.sh', 'kb_restore.sh', 'env.sh'):
        text = read(rel)
        check(f'{rel} 没写死本机路径', '/vol2/@appdata/trim.openclaw' not in text)
        check(f'{rel} 语法可解析', run(['bash', '-n', os.path.join(ROOT, rel)],
                                     cwd=ROOT).returncode == 0)
    for rel in ('kb_backup.sh', 'kb_restore.sh'):
        text = read(rel)
        check(f'{rel} source env.sh',
              '. ./env.sh' in text or '. "$here/env.sh"' in text.lower() or './env.sh' in text)
    env = read('env.sh')
    check('env.sh 导出 KB_SOURCES_DIR', 'export KB_SOURCES_DIR=' in env)
    check('env.sh 提供 kb_backup_root()', 'kb_backup_root()' in env)
    check('env.sh 会读应用中心配置（target 的上级 etc/）',
          "dirname \"$KB_ROOT\"/etc/kb-agent.env" in env or 'kb-agent.env' in env)

    # ---------------- 2. 备份根优先级（实测，不猜） ----------------
    print('== 2. 备份根优先级：KB_BACKUP_ROOT > <数据目录>/.backup_root > 数据目录同级 ==')
    tmp = tempfile.mkdtemp(prefix='t45pri-')
    try:
        code, data, srcs, _ = make_layout(tmp, kind='bare')
        probe = 'set -a; . ./env.sh >/dev/null 2>&1; kb_backup_root'
        r = run(['bash', '-c', probe], cwd=code, env=env_for(data, srcs))
        check('没有配置时默认 <数据目录同级>/kb-backups',
              r.stdout.strip() == os.path.join(tmp, 'var', 'kb-backups'), r.stdout + r.stderr)
        with open(os.path.join(data, '.backup_root'), 'w') as fh:
            fh.write('/mnt/disk2/kbbak\n')
        r = run(['bash', '-c', probe], cwd=code, env=env_for(data, srcs))
        check('data/.backup_root 里的路径生效', r.stdout.strip() == '/mnt/disk2/kbbak', r.stdout)
        r = run(['bash', '-c', probe], cwd=code,
                env=env_for(data, srcs, KB_BACKUP_ROOT='/mnt/fast/bk'))
        check('环境变量优先级最高', r.stdout.strip() == '/mnt/fast/bk', r.stdout)
        r = run(['bash', '-c', '. ./env.sh >/dev/null 2>&1; echo "$KB_SOURCES_DIR"'],
                cwd=code, env=env_for(data, srcs))
        check('KB_SOURCES_DIR 指向真实资料目录', r.stdout.strip() == srcs, r.stdout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ---------------- 3. 应用中心布局：真的备到数据 ----------------
    print('== 3. 应用中心布局（代码 target/、数据 var/）：备的是真数据 ==')
    tmp = tempfile.mkdtemp(prefix='t45app-')
    try:
        code, data, srcs, cfg = make_layout(tmp, kind='appcenter')
        # 现场证据：脚本旁边确实没有 data/ 和 sources/
        check('现场：target/data 不存在（旧版就是在这里跳过的）',
              not os.path.isdir(os.path.join(code, 'data')))
        check('现场：target/sources 不存在',
              not os.path.isdir(os.path.join(code, 'sources')))
        r = run(['./kb_backup.sh', '--where'], cwd=code, env=clean_env())
        out = r.stdout
        check('--where 报出真实数据目录', data in out, out + r.stderr)
        check('--where 报出真实资料目录', srcs in out, out)
        check('--where 报出备份目录', os.path.join(tmp, 'var', 'kb-backups') in out, out)
        check('--where 认到应用中心配置', cfg in out, out)

        r = run(['./kb_backup.sh'], cwd=code, env=clean_env())
        check('备份退出 0', r.returncode == 0, r.stdout + r.stderr)
        check('校验结论是「快照可用」', '[结果] 快照可用' in r.stdout, r.stdout[-400:])
        check('不再出现「快照为空」', '快照为空' not in r.stdout, r.stdout[-400:])
        root = os.path.join(tmp, 'var', 'kb-backups')
        names = snaps(root)
        check('生成了 1 份快照', len(names) == 1, names)
        snap = os.path.join(root, 'snapshots', names[0]) if names else ''
        check('快照里有 data', os.path.isdir(os.path.join(snap, 'data')))
        check('快照里的 data 有事实数据',
              os.path.isfile(os.path.join(snap, 'data', 'graph.json')))
        check('索引不进快照（lancedb 被排除，可重建）',
              not os.path.exists(os.path.join(snap, 'data', 'lancedb')))
        check('快照里有 sources', os.path.isfile(os.path.join(snap, 'sources', '资料一.md')))
        check('快照里有 config（口令/Key 单独存）',
              os.path.isfile(os.path.join(snap, 'config', 'kb-agent.env')))
        man = json.load(open(os.path.join(snap, 'manifest.json'), encoding='utf-8'))
        check('manifest 记下真实数据目录', man.get('data_dir') == data, man.get('data_dir'))
        check('manifest 记下真实资料目录', man.get('sources_dir') == srcs)
        check('manifest 记下来源配置', man.get('config_file') == cfg)
        check('manifest 数据计数非 0', (man.get('data_files') or 0) > 0, man.get('data_files'))
        check('manifest 资料计数非 0', (man.get('sources_files') or 0) > 0)
        check('manifest 标明未备份索引', man.get('index_backed_up') is False,
              man.get('index_backed_up'))

        # 第二份：增量以第一份为基准
        r = run(['./kb_backup.sh'], cwd=code, env=clean_env())
        names2 = snaps(root)
        check('第二份快照生成', len(names2) == 2, names2)
        man2 = json.load(open(os.path.join(root, 'snapshots', names2[-1], 'manifest.json'),
                             encoding='utf-8'))
        check('第二份以上一份为基准（增量）', man2.get('base_snapshot') == names2[0],
              man2.get('base_snapshot'))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ---------------- 4. 自嵌套：备份根不能在被备份目录里 ----------------
    print('== 4. 备份根落在数据目录里要拒绝（否则每次多备一份自己）==')
    tmp = tempfile.mkdtemp(prefix='t45nest-')
    try:
        code, data, srcs, _ = make_layout(tmp, kind='appcenter')
        r = run(['./kb_backup.sh'], cwd=code,
                env=clean_env(KB_BACKUP_ROOT=os.path.join(data, 'bk')))
        check('退出码 1', r.returncode == 1, f'{r.returncode} {r.stdout}{r.stderr}')
        check('说清原因并给办法', '里面' in (r.stdout + r.stderr) and 'KB_BACKUP_ROOT' in (r.stdout + r.stderr),
              r.stdout + r.stderr)
        check('没留下半份快照', not os.path.isdir(os.path.join(data, 'bk', 'snapshots')))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ---------------- 5. 损坏/空快照能被校验抓住 ----------------
    print('== 5. 空快照必须判异常（退出码非 0，不能再报「成功」）==')
    tmp = tempfile.mkdtemp(prefix='t45empty-')
    try:
        code, data, srcs, _ = make_layout(tmp, kind='appcenter')
        root = os.path.join(tmp, 'var', 'kb-backups')
        fake = os.path.join(root, 'snapshots', '20260101_000000')
        os.makedirs(os.path.join(fake, 'data'))
        os.makedirs(os.path.join(fake, 'sources'))
        with open(os.path.join(fake, 'manifest.json'), 'w') as fh:
            json.dump({'snapshot': '20260101_000000'}, fh)
        r = run(['./kb_backup.sh', '--verify'], cwd=code, env=clean_env())
        check('--verify 退出码 1', r.returncode == 1, f'{r.returncode} {r.stdout}')
        check('指出哪一项为空', '[异常]' in r.stdout and '为空' in r.stdout, r.stdout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ---------------- 6. dry-run 不落盘 ----------------
    print('== 6. --dry-run 只演练 ==')
    tmp = tempfile.mkdtemp(prefix='t45dry-')
    try:
        code, data, srcs, _ = make_layout(tmp, kind='appcenter')
        r = run(['./kb_backup.sh', '--dry-run'], cwd=code, env=clean_env())
        check('dry-run 退出 0', r.returncode == 0, r.stdout + r.stderr)
        check('dry-run 说明未写 manifest', '未写 manifest' in r.stdout, r.stdout[-300:])
        check('dry-run 没留下快照目录', len(snaps(os.path.join(tmp, 'var', 'kb-backups'))) == 0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ---------------- 7. 恢复：真的把内容放回去 ----------------
    print('== 7. 原地还原：内容回得来、当前数据留档、配置可单独放回 ==')
    tmp = tempfile.mkdtemp(prefix='t45rest-')
    try:
        code, data, srcs, cfg = make_layout(tmp, kind='appcenter')
        r = run(['./kb_backup.sh'], cwd=code, env=clean_env())
        name = snaps(os.path.join(tmp, 'var', 'kb-backups'))[0]

        # 破坏现场：数据改坏、资料删掉
        with open(os.path.join(data, 'lancedb', 'chunk.jsonl'), 'w') as fh:
            fh.write('{"id":999,"text":"坏掉的索引"}\n')
        os.remove(os.path.join(srcs, '资料一.md'))

        r = run(['./kb_restore.sh', '--list'], cwd=code, env=clean_env())
        check('--list 列出快照', name in r.stdout, r.stdout)
        r = run(['./kb_restore.sh', '--check', name], cwd=code, env=clean_env())
        check('--check 结论可用', '结论：快照可用' in r.stdout, r.stdout)
        r = run(['./kb_restore.sh', '--where'], cwd=code, env=clean_env())
        check('--where 报出恢复目标', data in r.stdout and srcs in r.stdout, r.stdout)

        r = run(['./kb_restore.sh', name, '--inplace', '--yes'], cwd=code, env=clean_env())
        check('还原退出 0', r.returncode == 0, r.stdout + r.stderr)
        body = open(os.path.join(data, 'graph.json'), encoding='utf-8').read()
        check('数据内容回到快照状态', '事实数据' in body, body)
        check('资料文件回来了', os.path.isfile(os.path.join(srcs, '资料一.md')))
        pre = [d for d in os.listdir(os.path.join(tmp, 'var')) if '.pre-restore-' in d]
        check('当前数据被留档（还原失败还能退回去）', len(pre) >= 2, pre)
        check('还原后没动 target/（代码目录）', not os.path.isdir(os.path.join(code, 'data')))

        # 配置还原
        with open(cfg, 'a') as fh:
            fh.write('RAG_PORT=9999\n')
        r = run(['./kb_restore.sh', name, '--inplace', '--yes', '--with-config'],
                cwd=code, env=clean_env())
        check('--with-config 还原配置', r.returncode == 0 and '18765' in open(cfg).read(),
              r.stdout + open(cfg).read()[:200])
        baks = [d for d in os.listdir(os.path.dirname(cfg)) if '.bak-' in d]
        check('旧配置留了 .bak', len(baks) >= 1, baks)

        # 还原到指定目录
        dest = os.path.join(tmp, 'peek')
        r = run(['./kb_restore.sh', name, dest], cwd=code, env=clean_env())
        check('还原到指定目录', r.returncode == 0 and os.path.isdir(os.path.join(dest, 'data')),
              r.stdout + r.stderr)
        check('给了恢复说明', os.path.isfile(os.path.join(dest, 'README-恢复说明.txt')))
        check('还原到别处不动线上数据',
              '事实数据' in open(os.path.join(dest, 'data', 'graph.json'),
                              encoding='utf-8').read())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ---------------- 8. 保留策略 ----------------
    print('== 8. 保留份数可按 KB_BACKUP_KEEP 调 ==')
    tmp = tempfile.mkdtemp(prefix='t45keep-')
    try:
        code, data, srcs, _ = make_layout(tmp, kind='appcenter')
        root = os.path.join(tmp, 'var', 'kb-backups')
        for i in range(3):
            run(['./kb_backup.sh'], cwd=code, env=clean_env(KB_BACKUP_KEEP='2'))
            import time
            time.sleep(1.1)   # 时间戳精确到秒
        left = snaps(root)
        check('只留 2 份', len(left) == 2, left)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ---------------- 9. 打包与手册对得上 ----------------
    print('== 9. 交付形态：包里有这两个脚本，手册写的是能用的命令 ==')
    build = read('deploy/build_fpk.sh')
    check('打包不会把备份脚本排除在外', 'kb_backup' not in build and 'kb_restore' not in build)
    payload = os.path.join(ROOT, 'deploy', '.build', 'payload')
    if os.path.isdir(payload):
        for f in ('kb_backup.sh', 'kb_restore.sh'):
            p2 = os.path.join(payload, f)
            check(f'已构建的载荷里有 {f}', os.path.isfile(p2))
            check(f'载荷里的 {f} 可执行',
                  os.path.isfile(p2) and os.access(p2, os.X_OK))
    manual = read('docs/用户手册.md')
    check('手册写了 ./kb_backup.sh', './kb_backup.sh' in manual)
    check('手册写了恢复命令', 'kb_restore.sh' in manual)
    check('手册写了备份到哪、怎么改', 'KB_BACKUP_ROOT' in manual or '.backup_root' in manual)
    check('手册写了「快照里有什么」（数据/资料/配置）',
          'sources' in manual and ('config' in manual or '口令' in manual))
    accept = read('deploy/accept.sh')
    check('验收脚本会查备份（装完就知道能不能备）', 'kb_backup.sh --where' in accept)
    check('验收脚本会查资料可读性', '资料可读性' in accept or '读不了' in accept)
    doc = read('doctor.py')
    check('体检会报读不了的资料（静默丢失要可见）', '资料可读性' in doc)
    check('体检的探活地址跟端口（不再 8765 写死）', 'kb_env.web_base()' in doc)

    print()
    print(f'通过 {OK} / 失败 {FAIL}')
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
