"""版本信息：只读本地构建版本，不做在线升级/发行检查。

第 12 步已切断 LangBot Space / 云更新检查。``VersionManager`` 只保留读取当前
版本号的兼容接口，不再发起任何网络请求。
"""

from __future__ import annotations

import typing

from ..core import app
from . import constants


class VersionManager:
    """Version manager (local-only)."""

    ap: app.Application

    def __init__(self, ap: app.Application):
        self.ap = ap

    async def initialize(self):
        return None

    def get_current_version(self) -> str:
        return constants.semantic_version

    async def get_release_list(self) -> list:
        """在线发行列表已停用，始终返回空列表（不访问任何远端）。"""
        return []

    async def is_new_version_available(self) -> bool:
        return False

    async def show_version_update(self) -> typing.Tuple[str, int]:
        return ('', 0)
