#!/usr/bin/env python3
"""S-616 统一知识存储根：初始化、校验、路径派生与旧配置隔离（离线，临时目录）。"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import storage_root  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok   %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s  %s' % (name, detail))


def base_env(pointer, root=''):
    env = os.environ.copy()
    for k in list(env):
        if k.startswith(('KB_KNOWLEDGE_ROOT', 'KB_STORAGE_', 'RAG_DATA_DIR', 'RAG_SOURCES_DIR',
                         'RAG_LOG_DIR', 'RAG_INBOX_DIR', 'RAG_CONV_DIR', 'RAG_EXT_DIR',
                         'RAG_WORKDOCS_', 'KB_WORKDOCS_', 'KB_DATA_DIR', 'KB_SOURCES_DIR',
                         'KB_LOG_DIR', 'KB_INBOX_DIR', 'KB_CONV_DIR', 'KB_AGENT_HOME',
                         'LANGBOT_DATA_ROOT', 'KB_ORG', 'KB_OUTPUT')):
            env.pop(k, None)
    env['KB_STORAGE_ROOT_FILE'] = pointer
    if root:
        env['KB_KNOWLEDGE_ROOT'] = root
    return env


def run_code(env, code, cwd=ROOT):
    p = subprocess.run([sys.executable, '-c', code], cwd=cwd, env=env,
                       capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def main():
    tmp = os.path.realpath(tempfile.mkdtemp(prefix='kb-storage-root-test-'))
    old_pointer = os.environ.get('KB_STORAGE_ROOT_FILE')
    old_root = os.environ.get('KB_KNOWLEDGE_ROOT')
    try:
        appdata = os.path.join(tmp, 'appdata')
        os.makedirs(appdata)
        pointer = os.path.join(appdata, '知识存储位置.txt')
        os.environ['KB_STORAGE_ROOT_FILE'] = pointer
        os.environ.pop('KB_KNOWLEDGE_ROOT', None)
        os.environ.pop('KB_STORAGE_ROOT', None)
        check('未设置时不配置知识根', not storage_root.configured_root())
        st = storage_root.status()
        check('未设置时状态明确', st['configured'] is False and st['issues'] == [])

        # 不合格的根
        for label, bad in [('/', '硬盘根目录'), (os.path.join(ROOT, 'tmp-root'), '程序目录内'),
                           (pointer, '已有文件')]:
            try:
                storage_root.set_root(bad)
                check('拒绝 ' + label, False, '没有报错')
            except ValueError:
                check('拒绝 ' + label, True)
        check('校验失败不写指针', not os.path.exists(pointer))

        root = os.path.join(tmp, '知识中枢资料')
        r = storage_root.set_root(root)
        check('初始化返回根', r['root'] == os.path.realpath(root))
        check('指针写入', open(pointer, encoding='utf-8').read().strip() == os.path.realpath(root))
        check('根标记存在', os.path.isfile(os.path.join(root, '.knowledgehub-root.json')))
        marker = json.load(open(os.path.join(root, '.knowledgehub-root.json'), encoding='utf-8'))
        check('根标记内容', marker.get('schema') == 1 and marker.get('kind') == 'knowledgehub-knowledge-root')
        check('固定子目录', all(os.path.isdir(os.path.join(root, d)) for d in storage_root.TOP_DIRS))
        check('主文档目录', os.path.isdir(os.path.join(root, '原件库', '我的文档')))
        list_txt = open(os.path.join(root, '知识库位置.txt'), encoding='utf-8').read().strip()
        check('文档清单指向根内主文档', list_txt == os.path.join(root, '原件库', '我的文档'))

        # 幂等
        marker_before = open(os.path.join(root, '.knowledgehub-root.json'), encoding='utf-8').read()
        storage_root.set_root(root)
        check('重复初始化幂等', open(pointer, encoding='utf-8').read().strip() == os.path.realpath(root))
        check('重复初始化不改根标记', open(os.path.join(root, '.knowledgehub-root.json'), encoding='utf-8').read() == marker_before)

        # 不可直接切到另一目录
        other = os.path.join(tmp, '另一个根')
        try:
            storage_root.set_root(other)
            check('已有根时拒绝直接切换', False)
        except ValueError:
            check('已有根时拒绝直接切换', True)
        check('拒绝切换不改指针', open(pointer, encoding='utf-8').read().strip() == os.path.realpath(root))
        check('拒绝切换不创建新根', not os.path.exists(other))

        st = storage_root.status()
        check('状态可用', st['usable'] and st['source'] == 'pointer')
        check('状态列出外部采集', st['paths']['ext']['path'] == os.path.join(root, '外部采集'))
        check('派生环境覆盖全部关键路径',
              storage_root.env_for()['RAG_DATA_DIR'] == os.path.join(root, '系统数据') and
              storage_root.env_for()['RAG_EXT_DIR'] == os.path.join(root, '外部采集') and
              storage_root.env_for()['RAG_LOG_DIR'] == os.path.join(root, '日志') and
              storage_root.env_for()['RAG_OUTPUT_DIR'] == os.path.join(root, '导出'))

        # 旧链配置不应把上传又写回程序目录
        cfgdir = os.path.join(root, '系统数据', 'config')
        os.makedirs(cfgdir, exist_ok=True)
        with open(os.path.join(cfgdir, 'system.json'), 'w', encoding='utf-8') as f:
            json.dump({'upload': {'inbox_dir': os.path.join(tmp, 'old-inbox'),
                                  'doc_dir': os.path.join(tmp, 'old-docs')}}, f)

        env = base_env(pointer, root)
        env['PYTHONPATH'] = ROOT
        rc, out, err = run_code(env, r'''
import json, config, config_manager
cfg = config_manager.load()
print(json.dumps({
  "kr": config.KNOWLEDGE_ROOT,
  "data": config.DATA_DIR,
  "sources": config.SOURCES_DIR,
  "workdocs": config.WORKDOCS_DIR,
  "list": config._WORKDOCS_SAVED,
  "log": config.LOG_DIR,
  "inbox": config.INBOX_DIR,
  "conv": config.CONV_DIR,
  "output": config.EXPORT_DIR,
  "ext": __import__("extlib.config", fromlist=["EXT_DIR"]).EXT_DIR,
  "up_inbox": cfg["upload"]["inbox_dir"],
  "up_docs": cfg["upload"]["doc_dir"],
}, ensure_ascii=False))
''')
        check('旧站配置导入', rc == 0, err[-500:])
        if rc == 0:
            d = json.loads(out.splitlines()[-1])
            check('旧站数据目录=根/系统数据', d['data'] == os.path.join(root, '系统数据'), d)
            check('旧站原件目录=根/原件库', d['sources'] == os.path.join(root, '原件库'), d)
            check('旧站主文档=根/原件库/我的文档', d['workdocs'] == os.path.join(root, '原件库', '我的文档'), d)
            check('旧站日志=根/日志', d['log'] == os.path.join(root, '日志'), d)
            check('旧站收件箱=根/收件箱', d['inbox'] == os.path.join(root, '收件箱'), d)
            check('旧站对话=根/对话记录', d['conv'] == os.path.join(root, '对话记录'), d)
            check('旧站导出=根/导出', d['output'] == os.path.join(root, '导出'), d)
            check('外部采集=根/外部采集', d['ext'] == os.path.join(root, '外部采集'), d)
            check('旧 system.json 不把上传写回旧目录',
                  d['up_inbox'] == os.path.join(root, '收件箱') and
                  d['up_docs'] == os.path.join(root, '原件库', '我的文档'), d)

        nenv = base_env(pointer, root)
        nenv['PYTHONPATH'] = os.path.join(ROOT, 'kb-next', 'src')
        rc, out, err = run_code(nenv, r'''
import json
from kb_core import config
print(json.dumps({"kr": config.KNOWLEDGE_ROOT, "data": config.KB_DATA_ROOT,
 "sources": config.KB_SOURCES_ROOT, "docs": config.KB_WORKDOCS_DIR,
 "log": config.KB_LOG_DIR, "conv": config.KB_CONV_DIR,
 "inbox": config.KB_INBOX_DIR, "out": config.KB_OUTPUT_ROOT}, ensure_ascii=False))
''', cwd=os.path.join(ROOT, 'kb-next'))
        check('新智能体配置导入', rc == 0, err[-500:])
        if rc == 0:
            d = json.loads(out.splitlines()[-1])
            check('新智能体数据目录=根/系统数据', d['data'] == os.path.join(root, '系统数据'), d)
            check('新智能体主文档=根/原件库/我的文档', d['docs'] == os.path.join(root, '原件库', '我的文档'), d)
            check('新智能体日志/对话/收件箱/导出都在根内',
                  d['log'] == os.path.join(root, '日志') and
                  d['conv'] == os.path.join(root, '对话记录') and
                  d['inbox'] == os.path.join(root, '收件箱') and
                  d['out'] == os.path.join(root, '导出'), d)

        benv = base_env(pointer, root)
        p = subprocess.run(['bash', '-c', 'source mac/env.mac.sh; printf "%s\\n%s\\n%s\\n%s\\n%s\\n" '
                            '"$KB_KNOWLEDGE_ROOT" "$RAG_DATA_DIR" "$RAG_WORKDOCS_LIST" '
                            '"$RAG_EXT_DIR" "$KB_LOG_DIR"'],
                           cwd=ROOT, env=benv, capture_output=True, text=True, timeout=60)
        lines = p.stdout.splitlines()
        check('env.mac.sh 加载', p.returncode == 0 and len(lines) >= 5, p.stderr[-300:])
        if len(lines) >= 5:
            check('env.mac.sh 派生知识根', lines[0] == os.path.realpath(root), lines)
            check('env.mac.sh 派生数据/清单/采集/日志',
                  lines[1] == os.path.join(root, '系统数据') and
                  lines[2] == os.path.join(root, '知识库位置.txt') and
                  lines[3] == os.path.join(root, '外部采集') and
                  lines[4] == os.path.join(root, '日志'), lines)
        # mac/env.mac.sh 不得在程序目录创建与新根无关的目录
        check('新根模式不在程序目录建 inbox', not os.path.exists(os.path.join(ROOT, 'inbox', '.write_probe')))
        # API 进程的 pid 也必须写进根内日志目录，不能每启动一次又在程序目录建 logs/api.pid
        api_src = open(os.path.join(ROOT, 'api_server.py'), encoding='utf-8').read()
        check('API pid 跟随 LOG_DIR',
              'os.path.join(log_dir, \'api.pid\')' in api_src and
              'log_dir = config.LOG_DIR' in api_src and
              "os.path.join('logs', 'api.pid')" not in api_src,
              'api_server.py 仍往相对 logs/ 写 pid')
    finally:
        if old_pointer is None:
            os.environ.pop('KB_STORAGE_ROOT_FILE', None)
        else:
            os.environ['KB_STORAGE_ROOT_FILE'] = old_pointer
        if old_root is None:
            os.environ.pop('KB_KNOWLEDGE_ROOT', None)
        else:
            os.environ['KB_KNOWLEDGE_ROOT'] = old_root
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n%d passed, %d failed' % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
