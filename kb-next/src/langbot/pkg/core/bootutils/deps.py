import importlib.util

# Check dependencies to prevent users from not installing
# Left is the import name, right is the dependency name
# 产品只要求核心运行时；QQ/飞书/钉钉/Telegram/Slack 等可选渠道的依赖不在启动门禁内。
# 渠道配置后若缺少对应依赖，会由该适配器在加载时明确报错，而不是拖垮整个产品启动。
required_deps = {
    'requests': 'requests',
    'openai': 'openai',
    'colorlog': 'colorlog',
    'aiocqhttp': 'aiocqhttp',
    'PIL': 'pillow',
    'tiktoken': 'tiktoken',
    'yaml': 'pyyaml',
    'aiohttp': 'aiohttp',
    'psutil': 'psutil',
    'async_lru': 'async-lru',
    'quart': 'quart',
    'quart_cors': 'quart-cors',
    'sqlalchemy': 'sqlalchemy[asyncio]',
    'aiosqlite': 'aiosqlite',
    'aiofiles': 'aiofiles',
    'aioshutil': 'aioshutil',
    'argon2': 'argon2-cffi',
    'jwt': 'pyjwt',
    'cryptography': 'cryptography',
    'certifi': 'certifi',
    'mcp': 'mcp',
    'sqlmodel': 'sqlmodel',
    'litellm': 'litellm',
    'xxhash': 'xxhash',
}


async def check_deps() -> list[str]:
    global required_deps

    missing_deps = []
    for dep in required_deps:
        # Use find_spec instead of __import__ to avoid actually loading
        # all modules into memory. find_spec only checks if the module
        # can be found, without executing module-level code.
        if importlib.util.find_spec(dep) is None:
            missing_deps.append(dep)
    return missing_deps
