"""知识中枢用户壳（第 16 步）。

路由按职责拆分：

- ``routes_shell``：首页、/writing、静态资源、概览/设置状态；
- ``routes_knowledge``：检索、问答、文档、知识页、主题；
- ``routes_docs``：文档管理的文件整理、上传、查重、下架与重建索引；
- ``routes_dirsync``：文档管理的 NAS 目录来源（配置、浏览、状态与立即同步）；
- ``routes_agentroots``：文档管理的对话助手资料文件夹（只读附加来源清单）；
- ``routes_graph``：知识星图与星云数据（深色样式保持不变）；
- ``routes_materials``：会话资料区（旧路径兼容，内部走新产品服务）。

最小开发核心与完整 LangBot boot 共用同一套注册函数；已经存在的路由会被跳过，
避免两个宿主同时挂载时冲突。
"""

from __future__ import annotations


def register_user_shell(app, ap=None, *, settings=None) -> None:
    from .routes_agentroots import register_routes as register_agentroots
    from .routes_classify import register_routes as register_classify
    from .routes_dirsync import register_routes as register_dirsync
    from .routes_docs import register_routes as register_docs
    from .routes_extlib import register_routes as register_extlib
    from .routes_graph import register_routes as register_graph
    from .routes_ingest_control import register_routes as register_ingest_control
    from .routes_knowledge import register_routes as register_knowledge
    from .routes_materials import register_routes as register_materials
    from .routes_shell import register_routes as register_shell
    from .routes_wps import register_routes as register_wps

    register_shell(app, ap, settings=settings)
    register_docs(app, ap)
    register_extlib(app, ap)
    register_dirsync(app, ap)
    register_agentroots(app, ap)
    register_knowledge(app, ap)
    register_graph(app, ap)
    register_materials(app, ap)
    register_wps(app, ap, settings=settings)
    register_ingest_control(app, ap)
    register_classify(app, ap, settings=settings)


__all__ = ['register_user_shell']
