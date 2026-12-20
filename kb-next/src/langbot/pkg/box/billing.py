"""Box 计费：第 12 步清退云端额度与用量上报后的本地占位实现。

单机部署的 Box 只使用本地/工作区自有凭据，不再向任何云端控制面报告用量，
也不再检查套餐余额。保留同名类是为了让内核里的调用点无需分支。
"""

from __future__ import annotations

from langbot_plugin.box.errors import BoxAdmissionError

# 保留给旧代码读取的常量；本地模式永远不进入云端账单路径。
_PAGE_SIZE = 200


class SandboxBilling:
    """No-op billing for local deployments."""

    def __init__(self, ap, client):
        self.ap = ap
        self.client = client
        self.ready = False

    def configure(self, backend: dict) -> None:
        del backend
        self.ready = False

    def snapshot(self):
        return None

    def offer(self, backend: str | None):
        del backend
        return None

    async def require_balance(self, workspace_uuid: str, snapshot) -> None:
        del workspace_uuid, snapshot
        raise BoxAdmissionError('Local sandbox does not use cloud credits')

    def bind(self, payload: dict, snapshot) -> None:
        del payload, snapshot
        raise BoxAdmissionError('Local sandbox does not use cloud billing')

    async def flush(self) -> int:
        return 0
