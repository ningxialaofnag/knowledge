"""知识中枢兼容层：把 LangBot 旧知识库 HTTP API 映射到 kb_core。

LangBot 自带知识库/RAG 已被知识中枢替换，因此这里不再提供多知识库/向量库 CRUD；
对外仍保持上游路由形状，旧知识库 UUID 都映射到唯一的内置知识库 ``knowledgehub``。
文件清单来自 kb_core 文档库，检索走 A-05 同一套知识中枢检索实现。
"""

from __future__ import annotations

import hashlib

from .....application import capabilities
from ....authz import Permission
from ....context import RequestContext
from ... import group


HUB_UUID = 'knowledgehub'
HUB_NAME = '知识中枢'
HUB_DESCRIPTION = '知识中枢全文库（kb_core 混合检索，唯一知识库）'


def _hub() -> dict:
    return {
        'uuid': HUB_UUID,
        'name': HUB_NAME,
        'description': HUB_DESCRIPTION,
        'emoji': '📚',
        'knowledge_engine_plugin_id': 'knowledgehub/kb_core',
        'collection_id': 'kb_core',
        'creation_settings': {},
        'retrieval_settings': {},
        'initialized': True,
    }


def _file_id(path: str) -> str:
    return hashlib.md5(path.encode('utf-8')).hexdigest()


@group.group_class('knowledge', '/api/v1/knowledge')
class KnowledgeRootRouterGroup(group.RouterGroup):
    async def initialize(self) -> None:
        @self.route(
            '',
            methods=['GET'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_VIEW,
        )
        async def handle_knowledge_root(request_context: RequestContext):
            return self.success(
                data={
                    'knowledge_base_uuid': HUB_UUID,
                    'engine': 'kb_core',
                    'description': HUB_DESCRIPTION,
                    'endpoints': ['bases', 'engines', 'parsers'],
                }
            )


@group.group_class('knowledge_base', '/api/v1/knowledge/bases')
class KnowledgeBaseRouterGroup(group.RouterGroup):
    async def initialize(self) -> None:
        @self.route(
            '',
            methods=['GET'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_VIEW,
        )
        async def handle_knowledge_bases(request_context: RequestContext):
            return self.success(data={'bases': [_hub()]})

        @self.route(
            '',
            methods=['POST'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_MANAGE,
        )
        async def create_knowledge_base(request_context: RequestContext):
            return self.http_status(
                409,
                'single_knowledge_hub',
                '知识中枢只有一个内置知识库，请在「文档管理」新增或导入文章。',
            )

        @self.route(
            '/<knowledge_base_uuid>',
            methods=['GET'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_VIEW,
        )
        async def get_specific_knowledge_base(
            knowledge_base_uuid: str,
            request_context: RequestContext,
        ):
            # 旧配置里的 KB UUID 也映射到唯一知识库，避免迁移后失效。
            return self.success(data={'base': _hub()})

        @self.route(
            '/<knowledge_base_uuid>',
            methods=['DELETE', 'PUT'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_MANAGE,
        )
        async def mutate_specific_knowledge_base(
            knowledge_base_uuid: str,
            request_context: RequestContext,
        ):
            return self.http_status(
                409,
                'single_knowledge_hub',
                '知识中枢的内置知识库名称与配置由产品统一管理，不能通过旧知识库接口改名或删除。',
            )

        @self.route(
            '/<knowledge_base_uuid>/files',
            methods=['GET'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_VIEW,
        )
        async def get_knowledge_base_files(
            knowledge_base_uuid: str,
            request_context: RequestContext,
        ):
            kb = getattr(self.ap, 'kb', None)
            if kb is None:
                return self.http_status(503, -1, '知识中枢知识服务未就绪')
            inventory = await kb.inventory()
            files = []
            for doc in inventory.get('docs') or []:
                path = str(doc.get('path') or '')
                files.append(
                    {
                        'uuid': _file_id(path),
                        'file_id': _file_id(path),
                        'kb_id': HUB_UUID,
                        'file_name': doc.get('name') or path,
                        'extension': doc.get('ext') or '',
                        'status': doc.get('status') or 'pending',
                        'size': int(doc.get('size') or 0),
                        'path': path,
                    }
                )
            return self.success(data={'files': files})

        @self.route(
            '/<knowledge_base_uuid>/files',
            methods=['POST'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_MANAGE,
        )
        async def add_knowledge_base_file(
            knowledge_base_uuid: str,
            request_context: RequestContext,
        ):
            return self.http_status(
                409,
                'use_document_management',
                '请通过知识中枢「文档管理」上传文件；旧知识库文件接口不再单独入库。',
            )

        @self.route(
            '/<knowledge_base_uuid>/files/artifact',
            methods=['POST'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_MANAGE,
        )
        async def add_knowledge_artifact(
            knowledge_base_uuid: str,
            request_context: RequestContext,
        ):
            return self.http_status(
                409,
                'use_document_management',
                '请通过知识中枢「文档管理」上传文件；旧知识库文件接口不再单独入库。',
            )

        @self.route(
            '/<knowledge_base_uuid>/files/<file_id>',
            methods=['DELETE'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_MANAGE,
        )
        async def delete_specific_file_in_kb(
            file_id: str,
            knowledge_base_uuid: str,
            request_context: RequestContext,
        ):
            return self.http_status(
                409,
                'use_document_management',
                '请通过知识中枢「文档管理」删除文章；旧知识库文件接口不再单独删除。',
            )

        @self.route(
            '/<knowledge_base_uuid>/retrieve',
            methods=['POST'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_VIEW,
        )
        async def retrieve_knowledge_base(
            knowledge_base_uuid: str,
            request_context: RequestContext,
        ):
            payload = await group.require_json_object()
            query = payload.get('query')
            if not isinstance(query, str) or not query.strip():
                return self.http_status(400, -1, 'Query is required and cannot be empty')
            settings = payload.get('retrieval_settings') or {}
            if not isinstance(settings, dict):
                return self.http_status(400, -1, 'retrieval_settings must be a JSON object')
            top_k = settings.get('top_k', 5)
            if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k <= 0:
                return self.http_status(400, -1, 'retrieval_settings.top_k must be a positive integer')
            results = await capabilities.retrieve_knowledge(
                self.ap,
                request_context,
                knowledge_base_uuid,
                query,
                top_k,
            )
            return self.success(data={'results': results})


@group.group_class('knowledge_engines', '/api/v1/knowledge/engines')
class KnowledgeEnginesRouterGroup(group.RouterGroup):
    async def initialize(self) -> None:
        @self.route(
            '',
            methods=['GET'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_VIEW,
        )
        async def list_knowledge_engines(request_context: RequestContext):
            # 知识检索固定由 kb_core 承担，不再列出 LangBot 自带 RAG 引擎。
            return self.success(data={'engines': []})

        @self.route(
            '/<path:plugin_id>/creation-schema',
            methods=['GET'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_VIEW,
        )
        async def get_engine_creation_schema(plugin_id: str, request_context: RequestContext):
            return self.http_status(404, 'resource_not_found', '知识库引擎由知识中枢 kb_core 承担')

        @self.route(
            '/<path:plugin_id>/retrieval-schema',
            methods=['GET'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_VIEW,
        )
        async def get_engine_retrieval_schema(plugin_id: str, request_context: RequestContext):
            return self.http_status(404, 'resource_not_found', '知识库引擎由知识中枢 kb_core 承担')


@group.group_class('parsers', '/api/v1/knowledge/parsers')
class ParsersRouterGroup(group.RouterGroup):
    async def initialize(self) -> None:
        @self.route(
            '',
            methods=['GET'],
            auth_type=group.AuthType.USER_TOKEN_OR_API_KEY,
            permission=Permission.RESOURCE_VIEW,
        )
        async def list_parsers(request_context: RequestContext):
            # 文档解析由 kb_core 按文件类型自动处理；旧 RAG parser 插件不再驱动入库。
            return self.success(data={'parsers': []})
