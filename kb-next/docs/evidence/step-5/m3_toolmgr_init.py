"""M-3 复验：mcp loader 直接导入 + ToolManager.initialize 全 loader 成功。

最小 stub 只提供空 MCP 列表所需的 persistence_mgr/workspace_service；
真实 LangBot boot 在第 6 步 G2 复验。
"""
from __future__ import annotations

import asyncio
import traceback
from types import SimpleNamespace

import langbot.pkg.provider.tools.loaders.mcp  # noqa: F401 - 直接导入不得循环
import xxhash  # noqa: F401
from langbot.pkg.provider.tools.toolmgr import ToolManager


class Logger:
    def __getattr__(self, name):
        def _log(*args, **kwargs):
            print(name, *args)
        return _log


class Result:
    def all(self):
        return []


class PersistenceMgr:
    mode = SimpleNamespace(value='local')

    async def execute_async(self, stmt):
        return Result()

    def serialize_model(self, model, obj):
        return {}


async def main():
    ap = SimpleNamespace(
        logger=Logger(),
        persistence_mgr=PersistenceMgr(),
        workspace_service=SimpleNamespace(),
    )
    mgr = ToolManager(ap)
    try:
        await mgr.initialize()
        loaders = {
            'native': mgr.native_tool_loader,
            'host': mgr.host_tool_loader,
            'plugin': mgr.plugin_tool_loader,
            'mcp': mgr.mcp_tool_loader,
            'skill': mgr.skill_tool_loader,
            'platform': mgr.platform_tool_loader,
        }
        print('INIT OK', len(loaders), 'loaders:',
              ', '.join(f'{k}={type(v).__name__}' for k, v in loaders.items()))
        await mgr.shutdown()
        print('SHUTDOWN OK')
    except Exception:
        traceback.print_exc()
        raise


if __name__ == '__main__':
    asyncio.run(main())
