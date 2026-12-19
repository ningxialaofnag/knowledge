"""产品启动入口。

第 16 步按手册 3.3 的启动路径改回完整 LangBot boot：先装配产品环境
（KB_*、LANGBOT_DATA_ROOT、API__HOST/PORT），再调用 ``langbot.__main__.main()``。
这样用户壳、产品 API、渠道、Agent、Workflow、设置与扩展都在同一个进程里。
"""

from __future__ import annotations

import argparse
import os
import sys

from .settings import load_settings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='知识中枢产品入口')
    parser.add_argument('--host', default=None, help='监听地址（默认取 PRODUCT_HOST 或 127.0.0.1）')
    parser.add_argument('--port', type=int, default=None, help='监听端口（dev 默认 18765，prod 默认 8765）')
    parser.add_argument('--profile', default=None, choices=['dev', 'test', 'prod'], help='运行 profile')
    return parser


def _project_env(settings) -> dict[str, str]:
    env = settings.apply_to_env()
    values = {
        'LANGBOT_DATA_ROOT': str(settings.langbot_data_root),
        'API__HOST': settings.host,
        'API__PORT': str(settings.port),
    }
    if settings.profile != 'prod':
        # 开发/测试不要求 Docker 沙箱与插件运行时；生产由配置与后续步骤决定。
        values.setdefault('PLUGIN__ENABLE', 'false')
        values.setdefault('BOX__ENABLED', 'false')
    for key, value in values.items():
        if key in ('LANGBOT_DATA_ROOT', 'API__HOST', 'API__PORT'):
            os.environ[key] = value
        else:
            os.environ.setdefault(key, value)
    return {**env, **values}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = load_settings(profile=args.profile, host=args.host, port=args.port)
    settings.ensure_directories()
    _project_env(settings)

    # 交接完整 boot：上游入口仍会解析自己的参数（本产品不暴露 --standalone-* / migrate）。
    sys.argv = [sys.argv[0]]
    from langbot.__main__ import main as langbot_main

    langbot_main()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
