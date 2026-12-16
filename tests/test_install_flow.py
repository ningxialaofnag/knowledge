#!/usr/bin/env python3
"""tests/test_install_flow.py — B12 换机安装路径回归。

钉住：
  1. 仓库根有可执行的 ./install.sh，参数透传给 deploy/install.sh；
  2. deploy/install.sh 支持 --skip-model-download，且默认会自动下载 bge 模型；
  3. README 顶部有一眼看得到的「一条命令」和自动建 venv/装依赖/下模型/启动说明；
  4. 安装文档不把旧版本写成「当前版本」。

跑法：./venv/bin/python tests/test_install_flow.py
"""
import os
import subprocess
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    root = os.path.join(BASE, 'install.sh')
    dep = os.path.join(BASE, 'deploy/install.sh')
    check('根目录有 install.sh', os.path.isfile(root))
    check('install.sh 可执行', os.access(root, os.X_OK))
    r = subprocess.run(['bash', '-n', root], capture_output=True, text=True)
    check('install.sh 语法', r.returncode == 0, r.stderr)
    r = subprocess.run(['bash', '-n', dep], capture_output=True, text=True)
    check('deploy/install.sh 语法', r.returncode == 0, r.stderr)
    h = subprocess.run([root, '--help'], capture_output=True, text=True, timeout=20)
    check('--help 透传', h.returncode == 0 and '--skip-model-download' in h.stdout, h.stderr)

    src = open(dep, encoding='utf-8').read()
    check('支持 --skip-model-download', '--skip-model-download' in src)
    check('默认自动下模型', 'snapshot_download(repo_id="BAAI/bge-small-zh-v1.5"' in src)
    check('下载后校验 config.json', '下载完成但没有 config.json' in src)
    check('离线可跳过下载', 'AUTO_MODEL=0' in src and '已按 --skip-model-download 跳过自动下载' in src)

    readme = open(os.path.join(BASE, 'README.md'), encoding='utf-8').read()
    check('README 一条命令', 'git clone https://gitee.com/pcmsc/knowledge.git && cd knowledge && ./install.sh --yes' in readme)
    check('README 说明建 venv/装依赖/下模型/启动',
          all(x in readme for x in ('建 `venv/`', '装依赖', '自动下载 `bge-small-zh-v1.5`', '生成 `.env` 并启动')))
    check('README 指向自动生成的下载页、不写死版本号',
          'docs/下载.md' in readme and 'releases/download/' not in readme)
    gi = open(os.path.join(BASE, '.gitignore'), encoding='utf-8').read()
    check('installer 生成的 .env 不进 git', '\n.env\n' in gi)

    nas = open(os.path.join(BASE, 'docs/安装-飞牛NAS.md'), encoding='utf-8').read()
    check('NAS 文档不再写死旧版本', '（当前版本）' not in nas and '0.0.58' not in nas and '<当前版本>' in nas)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
