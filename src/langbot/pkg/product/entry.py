"""最小开发核心的启动入口。"""

from __future__ import annotations

import argparse

from .settings import load_settings
from .version import PRODUCT_NAME, PRODUCT_VERSION


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=f"{PRODUCT_NAME} 新核心开发入口")
    parser.add_argument("--host", default=None, help="监听地址（默认取 PRODUCT_HOST 或 127.0.0.1）")
    parser.add_argument("--port", type=int, default=None, help="监听端口（dev 默认 18765，prod 默认 8765）")
    parser.add_argument("--profile", default=None, choices=["dev", "test", "prod"], help="运行 profile")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = load_settings(profile=args.profile, host=args.host, port=args.port)
    settings.ensure_directories()
    settings.apply_to_env()
    # kb_core 首次 import 时读取 KB_* 环境变量，因此必须在导入 app 之前设置环境。
    from .app import create_app

    app = create_app(settings)
    print(
        f"{PRODUCT_NAME} {PRODUCT_VERSION} 启动：http://{settings.host}:{settings.port} "
        f"profile={settings.profile} pid={__import__('os').getpid()}",
        flush=True,
    )
    app.run(host=settings.host, port=settings.port, debug=False, use_reloader=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

