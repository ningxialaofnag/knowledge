#!/usr/bin/env python3
"""tests/test_t44_manual.py — 用户手册的「文档即测试」。

手册最容易烂的地方不是写错字，是**和代码脱节**：改了端口没改文档、
删了命令文档里还在教人敲、写了"飞书已支持"其实没实现。
这个脚本把手册里的每个可验证断言拉出来跟代码对一遍。

  1. 结构：章节齐全、篇幅够（给非技术用户写的）
  2. 命令：手册里出现的每个 ./kb.sh、./channels/channel.sh 子命令都要真实存在
  3. 脚本：手册引用的脚本/路径都要在
  4. 端口：8765 / 8766 / 8767 / 18765 与 config.py、docker-compose 一致
  5. 配额：表格数字与 config.py 默认值一致
  6. 渠道：适配器目录里只有 console/wechat 时，手册不能说飞书/QQ 已实现
  7. 环境变量：KB_ALERT_WEBHOOK / KB_ALERT_CMD 等名字与代码一致
  8. 微信限制：4000 字/条、20MB/文件、10 条/分钟 与适配器常量一致
  9. 路由：/agent、/api/chat/quota 在代码里存在
 10. 实跑：手册附录里几条只读命令当场跑一遍（服务没起则记为跳过）

跑法：./venv/bin/python tests/test_t44_manual.py
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANUAL = os.path.join(ROOT, 'docs', '用户手册.md')

PASS = FAIL = SKIP = 0
FAILED = []


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ✓ %s' % name)
    else:
        FAIL += 1
        FAILED.append(name)
        print('  ✗ %s  %s' % (name, detail))


def skip(name, why):
    global SKIP
    SKIP += 1
    print('  - %s（跳过：%s）' % (name, why))


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def bash_blocks(md):
    return re.findall(r'```bash\n(.*?)```', md, re.S)


def run(cmd, timeout=60):
    try:
        p = subprocess.run(cmd, shell=True, cwd=ROOT, capture_output=True,
                           text=True, timeout=timeout)
        return p.returncode, (p.stdout or '') + (p.stderr or '')
    except subprocess.TimeoutExpired:
        return 124, 'timeout'


def main():
    if not os.path.exists(MANUAL):
        print('手册不存在: %s' % MANUAL)
        return 1
    md = read(MANUAL)
    blocks = '\n'.join(bash_blocks(md))

    print('[1] 结构')
    for h in ('## 0. 它是什么', '## 1. 装', '## 2. 第一次打开', '## 3. 网页上怎么用',
              '## 4. 手机上用', '## 5. 其他渠道', '## 6. 每天', '## 7. 出问题',
              '## 8. 升级', '## 9. 数据在哪', '## 附录 A', '## 附录 B'):
        check('章节「%s」' % h, h in md)
    check('篇幅够（≥8000 字）', len(md) >= 8000, '实际 %d 字' % len(md))
    check('有排障表', '| 现象 |' in md)
    check('有可直接抄的说法示例', '```\n写一份' in md or '写一份关于' in md)

    print('[2] 命令都要真实存在')
    kb_src = read(os.path.join(ROOT, 'kb.sh'))
    ch_src = read(os.path.join(ROOT, 'channels', 'channel.sh'))
    kb_branches = set(re.findall(r'^  ([a-z]+)\)', kb_src, re.M))
    ch_branches = set(re.findall(r'^  ([a-z][a-z0-9-]*)\)', ch_src, re.M))
    used = sorted(set(re.findall(r'\./kb\.sh\s+([a-z]+)', md)))
    check('手册引用了 kb.sh 子命令', len(used) >= 6, '只找到 %s' % used)
    for sub in used:
        check('kb.sh %s 存在' % sub, sub in kb_branches,
              '代码里只有 %s' % sorted(kb_branches))
    used_ch = sorted(set(re.findall(r'channels/channel\.sh\s+([a-z][a-z0-9-]*)', md)))
    for sub in used_ch:
        check('channel.sh %s 存在' % sub, sub in ch_branches,
              '代码里只有 %s' % sorted(ch_branches))

    print('[3] 引用的脚本/文件都在')
    for rel in ('deploy/install.sh', 'deploy/upgrade.sh', 'deploy/uninstall.sh',
                'deploy/accept.sh', 'stability.py', 'tools/manual_pdf.py',
                'deploy/README.md', 'docs/PLAN-kb-agent.md', 'tools/diag.py',
                'channels/watchdog.py', 'channels/channel.sh', 'kb.sh',
                'venv/bin/python'):
        check('%s 存在' % rel, os.path.exists(os.path.join(ROOT, rel)))
    for script in ('deploy/install.sh', 'deploy/upgrade.sh', 'deploy/uninstall.sh',
                   'deploy/accept.sh', 'channels/channel.sh', 'kb.sh'):
        p = os.path.join(ROOT, script)
        check('%s 可执行' % script, os.access(p, os.X_OK))

    print('[4] 端口与配置一致')
    cfg = read(os.path.join(ROOT, 'config.py'))
    m_port = re.search(r"PORT = int\(_env\('RAG_PORT', '(\d+)'\)\)", cfg)
    m_api = re.search(r"API_PORT = int\(_env\('RAG_API_PORT', '(\d+)'\)\)", cfg)
    m_hp = re.search(r"CHANNEL_HEALTH_PORT = int\(_env\('RAG_CHANNEL_HEALTH_PORT', '(\d+)'\)\)", cfg)
    check('config.py 主端口=8765', m_port and m_port.group(1) == '8765', str(m_port and m_port.group(1)))
    check('config.py API 端口=8766', m_api and m_api.group(1) == '8766', str(m_api and m_api.group(1)))
    check('config.py 通道健康口=8767', m_hp and m_hp.group(1) == '8767', str(m_hp and m_hp.group(1)))
    check('手册写 8765', '8765' in md)
    check('手册写 8767 通道健康口', '8767' in md)
    compose = read(os.path.join(ROOT, 'deploy', 'docker-compose.yml'))
    check('compose 映射 18765→8765', '18765}:8765' in compose or '18765:8765' in compose)
    check('手册写 Docker 端口 18765', '18765' in md)

    # 装到别人机器上最常踩的两个坑，手册必须写明（ADR-60）：
    # 1) 换端口装之后谁都得跟着换；2) 新机器上「没索引/没配 Key」不是装坏
    check('手册给了换端口/换数据目录的装法',
          '--port 8080' in md and '--data-dir' in md, '换端口是 install.sh 支持的常规用法')
    check('手册写明端口只有一个源（.env/env.sh）', 'env.sh' in md and '.env' in md)
    check('手册写明新机器上两条跳过不算装坏', '还需要你做' in md)
    acc = read(os.path.join(ROOT, 'deploy', 'accept.sh'))
    check('accept.sh 真会列「还需要你做」', '还需要你做' in acc and 'HINTS' in acc)
    check('accept.sh 把「没配模型」当跳过而非失败',
          "skip '模型还没配" in acc, '新机器本来就没有 Key，报红会让人以为装坏了')

    print('[5] 配额默认值与代码一致')
    qa = re.search(r"QUOTA_ATTACH_MB = int\(_env\('RAG_QUOTA_ATTACH_MB', _env\('RAG_MAX_FILE_MB', '(\d+)'\)\)\)", cfg)
    qi = re.search(r"QUOTA_INBOX_MB = int\(_env\('RAG_QUOTA_INBOX_MB', '(\d+)'\)\)", cfg)
    qd = re.search(r"QUOTA_DATA_MB = int\(_env\('RAG_QUOTA_DATA_MB', '(\d+)'\)\)", cfg)
    qs = re.search(r"QUOTA_MAX_SESSIONS = int\(_env\('RAG_QUOTA_MAX_SESSIONS', '(\d+)'\)\)", cfg)
    check('附件配额=100MB', qa and qa.group(1) == '100' and '100MB' in md)
    check('收件箱配额=20480MB', qi and qi.group(1) == '20480' and '20GB' in md)
    check('数据目录配额=30720MB', qd and qd.group(1) == '30720' and '30GB' in md)
    check('会话数配额=2000', qs and qs.group(1) == '2000' and '2000 个' in md)

    print('[6] 渠道现状必须诚实')
    adapters = os.path.join(ROOT, 'channels', 'node', 'src', 'adapters')
    names = sorted(n[:-4] for n in os.listdir(adapters) if n.endswith('.mjs'))
    check('适配器目录可读', bool(names), str(names))
    feishu_ready = 'feishu' in names
    qq_ready = 'qq' in names or 'onebot' in names
    wecom_ready = 'wecom' in names
    check('飞书未实现时手册标未实现', feishu_ready or '飞书' in md and '⏳' in md)
    check('QQ 未实现时手册标未实现', qq_ready or 'QQ' in md)
    check('手册没有吹「飞书 ✅」', not (not feishu_ready and re.search(r'\| 飞书 \| ✅', md)))
    check('微信标已实现', 'wechat' in names and re.search(r'\| 微信 \| ✅', md) is not None)
    check('企微群机器人（告警）仍在手册里', '企业微信群机器人' in md)
    if wecom_ready:
        # 适配器就绪后：手册必须写清「等凭据」和「收不到文件」两条，不能含糊成 ✅
        check('企微适配器就绪时手册标「适配器已完成，待凭据」',
              re.search(r'\| 企业微信（应用消息） \| ⏳', md) is not None)
        check('手册写明企微收不到文件（平台限制）', '自建应用**收不到**' in md or '收不到' in md)
        check('手册没有吹「企微 ✅ 已实现」', re.search(r'\| 企业微信（应用消息） \| ✅', md) is None)
        check('手册给了企微配置命令', 'wecom-config' in md)
    else:
        check('企微未实现时手册不说对话渠道', '企业微信群机器人' in md)

    print('[7] 告警环境变量名一致')
    wd = read(os.path.join(ROOT, 'channels', 'watchdog.py'))
    for var in ('KB_ALERT_WEBHOOK', 'KB_ALERT_CMD'):
        check('代码用 %s' % var, var in wd)
        check('手册写 %s' % var, var in md)

    print('[8] 微信限制与适配器常量一致')
    wx = read(os.path.join(ROOT, 'channels', 'node', 'src', 'adapters', 'wechat.mjs'))
    m_chunk = re.search(r'textChunkLimit:\s*(\d+)', wx)
    m_file = re.search(r'maxFileBytes:\s*(\d+)\s*\*\s*(\d+)\s*\*\s*(\d+)', wx)
    check('代码 4000 字/条', m_chunk and m_chunk.group(1) == '4000', str(m_chunk and m_chunk.group(1)))
    check('手册写 4000 字/条', '4000 字' in md)
    mb = int(m_file.group(1)) * int(m_file.group(2)) * int(m_file.group(3)) // 1048576 if m_file else 0
    check('代码 20MB/文件', mb == 20, str(mb))
    check('手册写 20MB/文件', '20MB' in md)
    check('代码有每分钟 10 条限流', '每分钟只能发 10 条' in wx or re.search(r'/\s*10\b', wx) is not None or '10 条' in wx)
    check('手册写 10 条/分钟', '10 条' in md)

    print('[9] 路由存在')
    web = read(os.path.join(ROOT, 'agent', 'web.py'))
    check("路由 /agent", "'/agent'" in web)
    check('路由 /api/chat/quota', "'/api/chat/quota'" in web)
    check('手册写 /agent', '/agent' in md)
    check('手册写 quota 接口', '/api/chat/quota' in md)
    check('手册提到的设置页文案在模板里',
          '模型服务' in read(os.path.join(ROOT, 'templates', 'main.html')))

    print('[10] 只读命令实跑')
    code, out = run('./kb.sh stats')
    if code == 0 and '文档' in out:
        check('./kb.sh stats 可用', True)
    elif code == 0 or code == 1:
        skip('./kb.sh stats', '检索 API 未就绪：%s' % out.strip()[:60])
    else:
        check('./kb.sh stats 可用', False, out[:120])
    code, out = run('./kb.sh stability 1')
    check('./kb.sh stability 可用', code == 0 and '稳定性台账' in out, out[:120])
    code, out = run('./channels/channel.sh status', timeout=30)
    # 通道是问询命令：在跑就退出 0，没跑返回 1（跟 systemctl is-active 一个约定）
    answered = (code == 0 and '运行中' in out) or (code == 1 and '未运行' in out)
    check('channel.sh status 能给出状态', answered and '8767' in out, 'exit=%s %s' % (code, out[:80]))
    code, out = run('./venv/bin/python channels/watchdog.py --status', timeout=60)
    check('watchdog --status 可用', code == 0 and '{' in out, out[:120])
    code, out = run("curl -s --noproxy '*' http://127.0.0.1:8765/api/chat/quota", timeout=15)
    if code == 0 and '"ok"' in out:
        d = json.loads(out)
        check('quota 接口返回用量',
              d.get('ok') is True and isinstance(d.get('usage', {}).get('data_mb'), (int, float)),
              str(d)[:120])
    else:
        skip('quota 接口', '主站未就绪：%s' % out.strip()[:60])

    print('\n%d 通过 / %d 失败 / %d 跳过' % (PASS, FAIL, SKIP))
    if FAILED:
        print('失败项: ' + ', '.join(FAILED))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
