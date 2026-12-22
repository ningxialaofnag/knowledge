#!/usr/bin/env python3
"""reanchor.py — 把服务定义与定时任务的绝对路径「重新锚定」到当前安装位置。

为什么需要它
------------
systemd 的 WorkingDirectory= / ExecStart= 和 cron 的命令行**只能绝对路径**
（systemd 与 cron 都不解析相对路径），这是唯一无法避免的写死点。
解法不是忍它，而是：**只在这两处出现，且由本工具从系统实况探测后生成**。
代码里（config.py）一律相对 BASE 派生，数据库里存相对路径，软链用相对目标。

所以「装到别人电脑」只需要：拷目录 → 跑一次 reanchor → 完事。
目录搬家（比如 /vol2 换成 /volume1）也一样：跑一次 reanchor 即可。

探测项（全部可被环境变量覆盖）
------------------------------
  TRIM_USER       服务运行账号     默认 SUDO_USER / 当前用户
  TRIM_NODE       通用 node 路径   默认 appcenter 的 nodejs_v*（取最高）
  WB_NODE         WB 桥专用 node   默认 nodejs_v22（WB 依赖 v22），没有则退回通用
  TRIM_HOST       对外地址         默认默认路由网卡的 IPv4
  端口：KB_WEB_PORT/KB_API_PORT/DSH_WEB_PORT/DSH_ENTRY_PORT/WB_PORT
        （与各项目 env.sh 里的端口保持一致，缺省用现有值）

用法
----
  sudo python3 deploy/reanchor.py --dry-run     # 只打印将要写什么
  sudo python3 deploy/reanchor.py               # 写 unit + cron.d，重载并重启
  sudo python3 deploy/reanchor.py --no-restart  # 只生成，不重启
  sudo python3 deploy/reanchor.py --only kb     # 只处理某一组：kb|dsh|wb
"""
import argparse
import glob
import os
import pwd
import re
import shutil
import socket
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # .../rag-stack
APPS_ROOT = os.path.dirname(os.path.dirname(BASE))                  # .../@appdata
KB_APP_ROOT = os.path.dirname(BASE)                                 # .../trim.knowledgehub
VOL_ROOT = os.path.dirname(APPS_ROOT)                               # .../vol2

UNIT_DIR = '/etc/systemd/system'
CRON_DIR = '/etc/cron.d'
STAMP = time.strftime('%Y%m%d-%H%M%S')


def env(name, default=''):
    v = os.environ.get(name)
    return v if v not in (None, '') else default


def detect_user():
    u = env('TRIM_USER')
    if u:
        return u
    s = os.environ.get('SUDO_USER')
    if s and s != 'root':
        return s
    return pwd.getpwuid(os.getuid()).pw_name


def _node_candidates(vol_root=None):
    """appcenter 的 node 运行时（fnOS 把 node 装在 @appcenter/nodejs_vNN）。"""
    return sorted(glob.glob(os.path.join(vol_root or VOL_ROOT,
                                         '@appcenter', 'nodejs_v*', 'bin', 'node')))


def _appdata_candidates():
    """可能的 @appdata 根：先按 BASE 推，再按磁盘实况扫（/vol1、/volume1 等）。"""
    cands = [APPS_ROOT]
    for pat in ('/vol*/@appdata', '/volume*/@appdata'):
        cands += sorted(glob.glob(pat))
    out, seen = [], set()
    for c in cands:
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _unit_text(unit):
    try:
        with open(os.path.join(UNIT_DIR, unit + '.service'), encoding='utf-8') as f:
            return f.read()
    except OSError:
        return ''


def _unit_wd(unit='kb-app'):
    m = re.search(r'^WorkingDirectory=(\S+)$', _unit_text(unit), re.M)
    return m.group(1) if m else ''


def _unit_envvar(unit, name):
    m = re.search(r'^Environment=' + re.escape(name) + r'=(\S+)$', _unit_text(unit), re.M)
    return m.group(1) if m else ''


def _same_dir(a, b):
    try:
        return bool(a) and bool(b) and os.path.realpath(a) == os.path.realpath(b)
    except OSError:
        return False


def pick_appdata_root():
    """挑出真正放着 trim.dsh / trim.wb 的那个 @appdata。

    2026-12-13（1.4 交付前）：那台机器把知识中枢装在 /vol2/apps/rag-stack，
    BASE 往上两级推出来的 APPS_ROOT 是 /vol2，于是 unit 里写成
    HOME=/vol2/trim.dsh/home —— 这目录根本不存在（真的在 /vol1/@appdata），
    重锚一次、重启一次，DSH 会话路径就全断了。改成按目录实况探测，
    探测不到才退回推算值。
    """
    for c in _appdata_candidates():
        if (os.path.isdir(os.path.join(c, 'trim.dsh', 'home'))
                or os.path.isdir(os.path.join(c, 'trim.wb'))):
            return c
    return APPS_ROOT


def detect_node(prefer_major=None, vol_root=None):
    """探测 node：优先指定大版本，其次全部候选取最高，最后退回 PATH。"""
    if prefer_major:
        hit = [p for p in _node_candidates(vol_root)
               if os.path.basename(os.path.dirname(os.path.dirname(p))).endswith('_v' + prefer_major)]
        if hit:
            return hit[-1]
    cands = _node_candidates(vol_root)
    if cands:
        return cands[-1]
    return shutil.which('node') or '/usr/bin/node'


def detect_host():
    """默认路由网卡的 IPv4（和原来 run-web.sh 用 `ip route get` 的做法一致）。"""
    h = env('TRIM_HOST')
    if h:
        return h
    try:
        out = subprocess.run(['ip', '-4', 'route', 'get', '1.1.1.1'],
                             capture_output=True, text=True, timeout=5).stdout
        for tok in out.split():
            pass
        if 'src' in out:
            return out.split('src', 1)[1].split()[0]
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('192.0.2.1', 9))  # 不可达地址，只用来选出口，不发包
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return '127.0.0.1'


def common():
    user = detect_user()
    root = pick_appdata_root()
    vol_root = os.path.dirname(root)
    node = detect_node(vol_root=vol_root)
    wb_node = detect_node(prefer_major='22', vol_root=vol_root)
    host = detect_host()
    # 机器上已经调好的写法优先沿用：目录指向同一处就不改写，线程数保留现场值。
    # 2026-12-13（1.4）：那台的 unit 把手写路径放在 /vol1/@appdata（软链到 /vol2/apps），
    # 而且特意把 OMP 降到 2 控温；重锚一次全改成 8，重启就白调了。
    base_lit = BASE
    wd = _unit_wd()
    if _same_dir(wd, BASE):
        base_lit = wd
    home_lit = os.path.join(root, 'trim.dsh', 'home')
    old_home = _unit_envvar('kb-app', 'HOME')
    if _same_dir(old_home, home_lit):
        home_lit = old_home
    omp = _unit_envvar('kb-app', 'OMP_NUM_THREADS') or env('KB_OMP') or '8'
    return dict(USER=user, NODE=node, WB_NODE=wb_node, HOST=host,
                BASE=base_lit, KB_ROOT=KB_APP_ROOT, APPS_ROOT=APPS_ROOT,
                DSH_APP=os.path.join(root, 'trim.dsh', 'app'),
                DSH_HOME=home_lit, OMP=omp,
                WB_APP=os.path.join(root, 'trim.wb', 'app'),
                CONF=os.path.join(vol_root, '@appconf'))


# ---------------------------------------------------------------- unit 模板
UNIT_TMPL = {
    'kb-app': """[Unit]
Description=Knowledge Hub Web ({KB_WEB_PORT})
After=network-online.target kb-api.service
Wants=network-online.target

[Service]
Type=simple
User={USER}
WorkingDirectory={BASE}
Environment=HOME={DSH_HOME}
Environment=PYTHONUNBUFFERED=1
Environment=HF_HUB_OFFLINE=1
Environment=OMP_NUM_THREADS={OMP}
Environment=RAG_PORT={KB_WEB_PORT}
Environment=RAG_API_PORT={KB_API_PORT}
ExecStart=/bin/bash -lc 'cd {BASE} && . ./env.sh && exec ./venv/bin/python app.py'
Restart=always
RestartSec=5
KillMode=mixed
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
""",
    'kb-api': """[Unit]
Description=Knowledge Hub API ({KB_API_PORT})
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User={USER}
WorkingDirectory={BASE}
Environment=HOME={DSH_HOME}
Environment=PYTHONUNBUFFERED=1
Environment=HF_HUB_OFFLINE=1
Environment=OMP_NUM_THREADS={OMP}
Environment=RAG_PORT={KB_WEB_PORT}
Environment=RAG_API_PORT={KB_API_PORT}
ExecStart=/bin/bash -lc 'cd {BASE} && . ./env.sh && exec ./venv/bin/python api_server.py'
Restart=always
RestartSec=5
KillMode=mixed
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
""",
    'kb-gw': """[Unit]
Description=Knowledge Hub fnOS entry socket (kb_gateway)
After=network-online.target kb-app.service

[Service]
Type=simple
User={USER}
WorkingDirectory={BASE}
Environment=HOME={DSH_HOME}
Environment=PYTHONUNBUFFERED=1
ExecStart=/bin/bash -lc 'cd {BASE} && . ./env.sh && exec python3 kb_gateway.py'
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
""",
    'wb': """[Unit]
Description=WorkBuddy DSH bus bridge ({WB_PORT})
After=network-online.target dsh-web.service
Wants=network-online.target

[Service]
Type=simple
User={USER}
WorkingDirectory={WB_APP}/bridge
Environment=HOME={DSH_HOME}
Environment=WB_PORT={WB_PORT}
ExecStart={WB_NODE} wbbus.cjs
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
""",
    'dsh-web': """[Unit]
Description=DSH Web ({DSH_WEB_PORT})
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User={USER}
WorkingDirectory={DSH_APP}
Environment=HOME={DSH_HOME}
Environment=NODE_ENV=production
EnvironmentFile=-{CONF}/trim.dsh/dsh-web.env
ExecStart={DSH_APP}/run-web.sh
StandardOutput=append:{DSH_APP}/web.log
StandardError=append:{DSH_APP}/web.log
Restart=always
RestartSec=5
KillMode=mixed

[Install]
WantedBy=multi-user.target
""",
    'dsh-web-entry': """[Unit]
Description=DSH Web entry ({DSH_ENTRY_PORT})
After=dsh-web.service

[Service]
Type=simple
User={USER}
WorkingDirectory={DSH_APP}
Environment=HOME={DSH_HOME}
Environment=DSH_WEB_HOST={HOST}
Environment=DSH_WEB_PORT={DSH_WEB_PORT}
Environment=DSH_ENTRY_PORT={DSH_ENTRY_PORT}
EnvironmentFile=-{CONF}/trim.dsh/dsh-web.env
ExecStart={NODE} {DSH_APP}/entry.js
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
""",
}

# --------------------------------------------------------------- cron 模板
# 用 /etc/cron.d（可读、可版本化、按应用分组），不再写进用户 crontab。
CRON_TMPL = """# {title} — 由 deploy/reanchor.py 生成，请勿手改（改了下次重锚会被覆盖）
# 生成时间 {stamp}
SHELL=/bin/bash
PATH=/usr/local/bin:/usr/bin:/bin
{lines}
"""

# 注意：cron.d 每行必须是「5 个时间字段 + 用户 + 命令」。
# 2026-12-06 迁移后这里少了第 5 个 *，cron 解析报 "bad day-of-week"，
# 整个 trim-kb 文件被忽略，知识中枢的定时入库/守护/对话同步全部停摆。
KB_CRON = """*/15 * * * * {USER} {BASE}/kb_ingest_daemon.sh >> {BASE}/logs/cron.log 2>&1
*/2 * * * * {USER} {KB_ROOT}/kb-next/scripts/health_guard.sh >> {KB_ROOT}/kb-next/logs/health_guard_cron.log 2>&1
# 2026-12-12：DSH 卡死探活（进程活着但事件循环卡住时 systemd 永远不会管）。
# 这个脚本 12-10 就写好了、12-12 修过 restart 授权（S-75），但**从来没进过 cron** ——
# 看护清单里有它、调度里没有，于是它是一条永远不跑的自愈；体检每 30 分钟报一次
# 「dsh_guard 没动静」，报了两天没人动。
*/2 * * * * {USER} {BASE}/scripts/dsh_guard.sh >> {BASE}/logs/dsh_guard.cron.log 2>&1
# 2026-12-15（B6）：对话自动同步统一由 dsh_conv_sync 一轮处理（DSH / WorkBuddy / 巴比 / 豆包），
# 每分钟起一次，脚本按设置页的 auto_sync 开关和 sync_interval_min 判断是否该跑；
# 以前固定 */10 且开关不生效，页面写的「每 3 分钟」也早过时。
* * * * * {USER} cd {BASE} && ./venv/bin/python dsh_conv_sync.py --quiet >> {BASE}/logs/dsh_conv.log 2>&1; date '+\%F \%T' > {BASE}/logs/.conv_sync.heartbeat
*/10 * * * * {USER} cd {BASE} && ./venv/bin/python kb_collect.py >> {BASE}/logs/kb_collect_cron.log 2>&1
*/10 * * * * {USER} cd {BASE} && ./venv/bin/python -m extlib.collector --if-due --trigger cron >> {BASE}/logs/extlib_cron.log 2>&1
# 2026-12-13：NAS 目录同步（系统设置 → 目录同步）。--if-due 按每条源自己的检查频率判断，
# 页面改频率立刻生效，不用动 crontab；扫完把收件箱交给既有入库流水线。
*/10 * * * * {USER} cd {BASE} && ./venv/bin/python dirsync.py --if-due >> {BASE}/logs/dirsync.log 2>&1
# 豆包与巴比（conv_babi_sync）不再单独挂 10 分钟 cron：都已在 dsh_conv_sync 的自动轮里，
# 由同一个 auto_sync 开关管；否则关掉自动同步后它们还会偷偷跑。
# 2026-12-08：巴比的对话文本已进「对话记录」，但对话里产出的 PPT/PDF/表格还留在它的工作区。
# 这条把成品文件搬进 sources/workdocs/对话/xiaomi/附件/，并在会话 md 里做文件名关联。
*/10 * * * * {USER} cd {BASE} && ./venv/bin/python wb_files_sync.py >> {BASE}/logs/wb_files.log 2>&1
*/10 * * * * {USER} cd {BASE} && ./venv/bin/python stability.py --sample >> {BASE}/logs/stability-sample.log 2>&1
# 体检：`--brief` 只打异常行并把 WARN/FAIL 去重记进 logs/doctor-warn.log。
# 2026-12-12 之前是把整份 40 多行输出 `cat` 进 cron.log，一周 300 多份几乎一样，
# 结果「分片1心跳 8280 分钟没更新」在日志里躺了 5 天多没人看见（S-77）。
# 2026-12-20 生产切换后新壳 doctor 接管新主站健康日志；但「知识概览 → 系统体检」
# 仍读根 data/doctor_last.json，根 doctor --brief 必须继续排期，否则卡片停在切换时刻。
*/30 * * * * {USER} {KB_ROOT}/kb-next/.venv/bin/python {KB_ROOT}/kb-next/scripts/doctor.py --brief >> {KB_ROOT}/kb-next/logs/doctor.log 2>&1
*/30 * * * * {USER} cd {BASE} && ./venv/bin/python doctor.py --brief > /tmp/kb_doctor.out 2>&1 || cat /tmp/kb_doctor.out >> {BASE}/logs/cron.log
30 3 * * * {USER} {BASE}/kb_backup.sh >> {BASE}/logs/cron.log 2>&1
30 3 * * * {USER} {KB_ROOT}/kb-next/scripts/backup.sh --source {BASE}/data/product --out-dir {KB_ROOT}/kb-backups/product --label product >> {KB_ROOT}/kb-next/logs/backup.log 2>&1
30 5 * * * {USER} cd {BASE} && ./venv/bin/python -c 'import hybrid_search as h; h.warm_sync(force=True)' >> {BASE}/logs/bm25_rebuild.log 2>&1
30 8 * * * {USER} cd {BASE} && ./venv/bin/python wiki_engine.py optimize >> {BASE}/logs/optimize.log 2>&1
0 6 * * * {USER} {KB_ROOT}/kb-next/scripts/restart_app.sh daily-cron >> {KB_ROOT}/kb-next/logs/restart.log 2>&1
*/10 * * * * {USER} {BASE}/kb_entry_health.sh >> {BASE}/logs/cron.log 2>&1
# 夜间知识编译（文档→图谱节点/边）。2026-12-07 补：迁移后这一条丢了，
# night_run.sh 从 12-03 起没人调用，259 篇文档卡在「待编译」没人管，而
# doctor.py 只查守护心跳、不查这条，所以四天没人发现。
# 2026-12-11：每小时一次太稀。用户传完文件看「入库没动」，一查是设置页的
#   schedule.enable_night 被关掉，night_run.sh 每小时都在 [SKIP]，8 天没编任何文档。
#   现在两路兜底 —— 上传入库成功会立刻写 .compile_kick 拉起本脚本（秒级）；
#   这里改成每 10 分钟重入一次，脚本自带 flock（在跑就 SKIP）和窗口判定，代价约 0。
*/10 * * * * {USER} /bin/bash {BASE}/night_run.sh >> {BASE}/logs/cron.log 2>&1
# 向量库碎片：每小时看一眼，够阈值才合（碎片曾从 1 涨到 16 个而无人合并）。
# 2026-12-07 审计：这一行此前只手工加在 /etc/cron.d/trim-kb 里、模板里没有，
# 下次重锚整份覆盖就等于把这项修复冲掉。
15 * * * * {USER} cd {BASE} && ./venv/bin/python tools/compact_db.py --if-needed >> {BASE}/logs/compact.log 2>&1
# 知识页补生成 / 老格式重入库两个守护：2026-12-06 迁移时漏在了 kevin 的用户 crontab 里。
# 2026-12-07 审计收进这里，用户 crontab 里的同名行已删（两个脚本各自写日志、各自带 flock）。
7 * * * * {USER} /bin/bash {BASE}/kb_kpage_daemon.sh
23,43 * * * * {USER} /bin/bash {BASE}/kb_reingest_daemon.sh
# 版本管理（2026-12-08）：每 30 分钟自动存档、每晚 03:40 推到裸仓库。
# 2026-12-08 审计：这两行当天只加在了 /etc/cron.d/trim-kb 里、模板里没有，
# 下次重锚整份覆盖就等于把版本管理的安全网冲掉。
*/30 * * * * {USER} /bin/bash {BASE}/scripts/kb_snapshot.sh --reason cron >/dev/null 2>&1
40 3 * * * {USER} /bin/bash {BASE}/scripts/kb_push_mirror.sh >/dev/null 2>&1
"""

WB_CRON = """* * * * * {USER} {WB_APP}/bridge/dispatch.sh >> {WB_APP}/bridge/state/cron.log 2>&1
"""


def render_group(name, ctx):
    """返回 [(路径, 内容)]；name = kb|dsh|wb。"""
    out = []
    ports = dict(
        KB_WEB_PORT=env('KB_WEB_PORT', '8765'), KB_API_PORT=env('KB_API_PORT', '8766'),
        DSH_WEB_PORT=env('DSH_WEB_PORT', '18790'), DSH_ENTRY_PORT=env('DSH_ENTRY_PORT', '18791'),
        WB_PORT=env('WB_PORT', '28950'))
    full = dict(ctx, stamp=STAMP, **ports)

    if name == 'kb':
        for u in ('kb-app', 'kb-api', 'kb-gw'):
            out.append((os.path.join(UNIT_DIR, u + '.service'), UNIT_TMPL[u].format(**full)))
        body = KB_CRON.format(**full)
        out.append((os.path.join(CRON_DIR, 'trim-kb'), CRON_TMPL.format(
            title='Knowledge Hub 定时任务', stamp=STAMP, lines=body.rstrip() + '\n')))
    elif name == 'dsh':
        for u in ('dsh-web', 'dsh-web-entry'):
            out.append((os.path.join(UNIT_DIR, u + '.service'), UNIT_TMPL[u].format(**full)))
    elif name == 'wb':
        out.append((os.path.join(UNIT_DIR, 'wb.service'), UNIT_TMPL['wb'].format(**full)))
        out.append((os.path.join(CRON_DIR, 'trim-wb'), CRON_TMPL.format(
            title='WorkBuddy 桥定时任务', stamp=STAMP,
            lines=WB_CRON.format(**full).rstrip() + '\n')))
    return out


def sh(cmd, check=True, quiet=True):
    r = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=quiet, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"{cmd} -> {r.returncode}\n{(r.stderr or '')[:500]}")
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--no-restart', action='store_true')
    ap.add_argument('--only', choices=['kb', 'dsh', 'wb'])
    a = ap.parse_args()

    ctx = common()
    groups = ['kb', 'dsh', 'wb'] if not a.only else [a.only]
    print('探测结果：')
    for k in ('USER', 'NODE', 'WB_NODE', 'HOST', 'BASE', 'APPS_ROOT', 'DSH_APP', 'WB_APP'):
        print(f'  {k:10} = {ctx[k]}')
    print()

    files = []
    for g in groups:
        files += render_group(g, ctx)

    for path, body in files:
        old = ''
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                old = f.read()
        status = 'unchanged' if old == body else ('new' if not old else 'update')
        print(f'[{status:9}] {path}')
        if a.dry_run or status == 'unchanged':
            continue
        if old:
            bak = f'{path}.bak-{STAMP}'
            shutil.copy2(path, bak)
            print(f'            备份 {bak}')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(body)
        if path.startswith(UNIT_DIR):
            os.chmod(path, 0o644)
        else:
            os.chmod(path, 0o644)  # /etc/cron.d 必须是 644

    if a.dry_run:
        print('\n--dry-run：未写入任何文件')
        return

    if any(p.startswith(UNIT_DIR) for p, _ in files):
        sh(['systemctl', 'daemon-reload'])
        print('\nsystemd daemon-reload 完成')
        for p, _ in files:
            if p.startswith(UNIT_DIR):
                u = os.path.basename(p)
                sh(['systemctl', 'enable', u], check=False)
                if not a.no_restart:
                    sh(['systemctl', 'restart', u], check=False)
                    print(f'  重启 {u}')

    print('\n完成。验证：')
    print('  systemctl is-active kb-app kb-api kb-gw wb dsh-web dsh-web-entry')
    print('  curl -s 127.0.0.1:8765/health; curl -s 127.0.0.1:8766/health')


if __name__ == '__main__':
    sys.exit(main())
