# 由 scripts/extract_kb_core.py 从 rag-stack/tools/output_dir.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/output_dir.py — 看/改「智能体生成的文件放哪儿」。

为什么要有这个命令：交付目录 **不能写死**。本机是飞牛的
`/vol2/1000/输出文件/知识中枢输出文件`，换到别人机器上可能根本没有 /vol2
（群晖是 /volume1，普通 Linux 是 /mnt/xxx）。装完跑一次 `show`，
不对就 `set` 一个本机能点开的目录，然后重启主服务。

用法：
    ./venv/bin/python tools/output_dir.py            # 看当前用哪个、为什么、能不能写
    ./venv/bin/python tools/output_dir.py check      # 真写一个探针文件再删掉
    ./venv/bin/python tools/output_dir.py set /mnt/data/输出文件/知识中枢输出文件
    ./venv/bin/python tools/output_dir.py set --auto # 清掉自定义，回到自动探测

优先级（见 config.resolve_output_dir）：
    环境变量 RAG_OUTPUT_DIR / RAG_EXPORT_DIR > 本命令写下的配置 > 共享盘自动探测 > <BASE>/exports
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kb_core import config  # noqa: E402


def show() -> int:
    info = config.output_dir_info()
    print(f'交付目录：{info["dir"]}')
    print(f'来源    ：{info["source"]}')
    print(f'存在    ：{"是" if info["exists"] else "否（写文件时自动建）"}')
    print(f'可写    ：{"是" if info["writable"] else "否（去 set 成别的目录）"}')
    print(f'配置文件：{info["config_file"]}')
    if not info['writable'] and info['exists']:
        print('提示：目录不可写，智能体一写文件就会报错。用 set 指到共享盘里的目录。')
    return 0


def check() -> int:
    try:
        d = config.ensure_output_dir()
    except Exception as e:  # noqa: BLE001
        print(f'FAIL 交付目录不可用：{e}')
        return 1
    probe = os.path.join(d, '.write_probe')
    print(f'ok   能建能写：{d}（探针已清理：{not os.path.exists(probe)}）')
    return 0


def set_dir(path: str) -> int:
    if path in ('--auto', 'auto', 'reset'):
        try:
            os.remove(config.KB_OUTPUT_DIR_FILE)
        except FileNotFoundError:
            print('本来就是自动探测，没改。')
            return 0
        print(f'已清掉自定义，下次启动按自动探测（当前会落 {config.KB_OUTPUT_ROOT}）。重启后生效。')
        return 0
    try:
        real = config.set_output_dir(path)
    except Exception as e:  # noqa: BLE001
        print(f'FAIL 这个目录用不了：{e}')
        return 1
    print(f'已记住交付目录：{real}')
    print('重启主服务后生效：./restart_app.sh')
    return 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ('show', 'status'):
        return show()
    cmd = argv[0]
    if cmd == 'check':
        return check()
    if cmd == 'set':
        if len(argv) < 2:
            print('用法：tools/output_dir.py set <绝对路径> | set --auto')
            return 2
        return set_dir(argv[1])
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
