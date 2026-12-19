"""kb-next 产品入口。

第 2 步只启动最小开发核心（健康检查、产品 API、管理端/旧 API 不挂载）。
第 6 步接入 LangBot boot 与原生 LocalAgent Runner 后，这里再改为先装配
kb_core 环境、再调用 ``langbot.__main__.main()``。
"""

from langbot.pkg.product.entry import main


if __name__ == "__main__":
    main()

