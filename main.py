"""kb-next 产品入口（第 16 步起走完整 LangBot boot）。

先装配 KB_* 与 LANGBOT_DATA_ROOT 环境，再调用 ``langbot.__main__.main()``；
用户壳、产品 API、渠道、Agent、Workflow 与设置在同一进程内。
"""

from langbot.pkg.product.entry import main


if __name__ == "__main__":
    main()

