"""产品本地部署模型：不使用任何云 / Space 账号。

第 12 步已删除 ``pkg/cloud``。LangBot 内核原本通过闭源 Cloud bootstrap 选择
多工作区与计费能力；本产品固定为单机本地部署，不解析云端 Manifest，也不
创建云目录 / 云模型 / 配额相关的后台服务。
"""

from __future__ import annotations

import dataclasses
from typing import Any

from ..workspace.policy import SingleWorkspacePolicy


@dataclasses.dataclass(frozen=True, slots=True)
class LocalDeployment:
    """固定本地部署（单一工作区，无云）。

    字段与上游 ``OpenSourceDeployment`` 保持同名，避免内核里的
    ``deployment.workspace_policy`` / ``deployment.persistence_mode`` 等读取点
    出现分叉。
    """

    mode: str = 'local'
    workspace_policy: SingleWorkspacePolicy = dataclasses.field(default_factory=SingleWorkspacePolicy)
    persistence_mode: str = 'oss_compat'
    required_vector_backend: str | None = None

    @property
    def multi_workspace_enabled(self) -> bool:
        return False

    def validate_instance_config(self, config: dict[str, Any]) -> None:
        del config
