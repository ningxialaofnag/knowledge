"""Web 对话入口：会话、路由、SSE 事件和默认对话助手。

本模块把旧的 ``/api/chat/*`` 契约接到新核心：

- 会话写 ``product_conversations``，消息复用 LangBot 的 ``transcript``；
- chat 分支通过 ``AgentRunOrchestrator`` 跑默认对话助手，按协议帧实时映射
  ``text_delta`` / ``tool_call`` / ``tool_result`` / ``progress`` / ``usage`` / ``run_end``；
- writing 分支交给注入的写作运行器（第 8 步接入默认写作 Workflow），
  把 ``role_progress``、最终 ``text``/``file`` 转发出去；
- 任何异常都补一个 ``error`` + ``run_end(status=error)``，不让前端悬挂。

路由判定直接使用 :class:`ProductRouter`，不调用模型。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable
from urllib.parse import quote

from quart import Response, jsonify, request

from ..api.authz import permissions_for_role
from ..api.context import ExecutionContext, PrincipalContext, PrincipalType, RequestContext, WorkspaceContext
from ..utils import constants
from .conversations import ProductConversationError, ProductConversationStore
from .files import ProductFileError, ProductFileService
from .labels import TOOL_LABELS
from .params import coerce_bool
from .router import ProductRouter
from .skill_install import SkillInstallError, get_installer
from .skill_naming import SkillNamingService
from .skills import ProductSkillPreloader, ProductSkillService
from .writing import ProductWritingService, is_fast_profile, task_from_prep
from .writing_pipeline import (
    PIPELINE_META_KEY,
    apply_prep_result,
    apply_run_end,
    apply_writing_event,
    begin_prep,
    begin_writing,
    normalize_pipeline,
    outputs_from_deliverables,
    pipeline_from_prep,
    set_outputs,
    set_role_state,
)
from .writing_prep import (
    CLIENT_MSG_CONFLICT_ERROR,
    ProductWritingPrepError,
    ProductWritingPrepService,
    clean_client_msg_id,
    client_msg_fingerprint,
)
from .writing_route import ProductWritingRouteService

logger = logging.getLogger(__name__)

CHAT_AGENT_NAME = '知识中枢对话助手'
ROUTE_WORKFLOW_NAME = '知识中枢路由（默认）'
ROUTE_WORKFLOW_VERSION = 3
ROUTE_WORKFLOW_MARKER = f'route=v{ROUTE_WORKFLOW_VERSION}'
HIDDEN_ACCOUNT_EMAIL = 'local-service@knowledgehub.invalid'
CHAT_PROMPT_PATH = Path(__file__).with_name('prompts') / 'chat_assistant.md'
CHAT_DEFAULT_TOOL_EXCLUDE = {'doc_long_write'}
DEFAULT_HISTORY_LIMIT = 200
MAX_TEXT_LENGTH = 20_000
MAX_UPLOAD_BYTES = 30 * 1024 * 1024
IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp'}
DRAFT_MATERIAL_RE = re.compile(r'^draft-[0-9a-f]{16}$')
SSE_HEADERS = {
    'Cache-Control': 'no-cache',
    'X-Accel-Buffering': 'no',
    'Connection': 'keep-alive',
}
# 写作访谈的准备阶段可能 30~60 秒不产生事件；移动端 WebView 会按空闲时长
# 断开响应。SSE 注释不是 data 事件，客户端会忽略，但连接不会空闲。
SSE_HEARTBEAT_SECONDS = 10.0
SSE_HEARTBEAT = ': keep-alive\n\n'


class ProductChatError(RuntimeError):
    """Web chat request or a missing product dependency."""


def _utc_ms() -> int:
    return int(time.time() * 1000)


def _extract_upload_text(data: bytes, ext: str) -> str:
    """把上传字节写临时文件后复用 kb_core.materials 的解析逻辑。"""
    from kb_core import config as kb_config
    from kb_core import materials as kb_materials

    # doc_read 只接受可读根内的路径；临时文件放在交付根下并立即清理。
    base = kb_config.KB_OUTPUT_ROOT
    os.makedirs(base, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix='.kb-upload-', suffix=ext, dir=base)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
        return kb_materials.extract_text(temp_name, ext) or ''
    finally:
        try:
            os.unlink(temp_name)
        except OSError:
            pass


def _event(type_: str, **fields: Any) -> dict[str, Any]:
    event: dict[str, Any] = {'type': type_, 'ts': _utc_ms()}
    event.update(fields)
    return event


def sse(event: dict[str, Any]) -> str:
    return 'data: ' + json.dumps(event, ensure_ascii=False, separators=(',', ':')) + '\n\n'


async def with_sse_heartbeat(
    events: AsyncIterator[dict[str, Any]],
    interval: float | None = None,
) -> AsyncIterator[str]:
    """把事件转成 SSE；等待上游产出时每 interval 秒发一次注释心跳。

    上游（尤其写作访谈的并行角色）可能长时间没有事件。直接 ``async for``
    会让 HTTP 响应静默，手机浏览器/微信 WebView 会报 Load failed。这里在
    等待下一事件期间插入 SSE 注释，同时保持原事件顺序与结束语义不变。
    """
    every = SSE_HEARTBEAT_SECONDS if interval is None else max(0.001, float(interval))
    iterator = events.__aiter__()
    pending: asyncio.Future[Any] | None = None
    try:
        while True:
            if pending is None:
                pending = asyncio.ensure_future(iterator.__anext__())
            done, _ = await asyncio.wait({pending}, timeout=every)
            if not done:
                yield SSE_HEARTBEAT
                continue
            task, pending = pending, None
            try:
                event = task.result()
            except StopAsyncIteration:
                return
            yield sse(event)
    finally:
        if pending is not None:
            if not pending.done():
                pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)


def _content_text(content: Any) -> str:
    """Extract plain text from a provider message/chunk content or a JSON dump."""

    if content is None:
        return ''
    if isinstance(content, str):
        return content
    if isinstance(content, (list, tuple)):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
                continue
            if hasattr(item, 'model_dump'):
                item = item.model_dump(mode='json')
            if isinstance(item, dict):
                if item.get('type') in {'text', None} and item.get('text') is not None:
                    parts.append(str(item.get('text') or ''))
                elif isinstance(item.get('content'), str):
                    parts.append(item['content'])
        return ''.join(parts)
    if hasattr(content, 'model_dump'):
        return _content_text(content.model_dump(mode='json'))
    if isinstance(content, dict):
        if 'content' in content:
            text = _content_text(content.get('content'))
            if text:
                return text
        if isinstance(content.get('all_content'), str):
            return content['all_content']
    return ''


def message_text(message: Any) -> str:
    """Plain text of a full message (``message.completed.data.message``)."""

    if message is None:
        return ''
    if hasattr(message, 'model_dump'):
        message = message.model_dump(mode='json')
    if isinstance(message, dict):
        text = _content_text(message.get('content'))
        if text:
            return text
        if isinstance(message.get('all_content'), str):
            return message['all_content']
        if isinstance(message.get('message'), dict):
            return message_text(message['message'])
    return _content_text(message)


def chunk_text(chunk: Any) -> str:
    """Plain text of a streamed message chunk (``message.delta.data.chunk``)."""

    if chunk is None:
        return ''
    if hasattr(chunk, 'model_dump'):
        chunk = chunk.model_dump(mode='json')
    if isinstance(chunk, dict):
        text = _content_text(chunk.get('content'))
        if text:
            return text
        if isinstance(chunk.get('all_content'), str):
            return chunk['all_content']
    return _content_text(chunk)


def tool_preview(result: Any, error: Any = None) -> str:
    if error:
        return str(error)[:300]
    if result is None:
        return ''
    if isinstance(result, str):
        return result[:300]
    try:
        return json.dumps(result, ensure_ascii=False, default=str)[:300]
    except (TypeError, ValueError):
        return str(result)[:300]


def _usage_fields(usage: Any) -> dict[str, Any]:
    if not isinstance(usage, dict):
        return {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0}
    prompt = int(usage.get('prompt_tokens') or usage.get('input_tokens') or 0)
    completion = int(usage.get('completion_tokens') or usage.get('output_tokens') or 0)
    return {
        'prompt_tokens': prompt,
        'completion_tokens': completion,
        'total_tokens': int(usage.get('total_tokens') or prompt + completion),
    }


def _longest_prefix_suffix(snapshot: str, existing: str) -> int:
    """Length of the longest prefix of ``snapshot`` that is a suffix of ``existing``."""

    if not snapshot or not existing:
        return 0
    combined = snapshot + '\x00' + existing
    prefix = [0] * len(combined)
    for index in range(1, len(combined)):
        candidate = prefix[index - 1]
        while candidate and combined[index] != combined[candidate]:
            candidate = prefix[candidate - 1]
        if combined[index] == combined[candidate]:
            candidate += 1
        prefix[index] = candidate
    return prefix[-1]


def append_snapshot(existing: str, snapshot: str) -> str:
    """Append only the new suffix of an accumulated snapshot.

    Native streaming snapshots are cumulative for the current turn and include
    the visible prefix of previous tool turns. The old Web contract expects
    incremental text, so the product layer must send only the unseen suffix.
    A shorter snapshot is a rollback of already-sent text and contributes
    nothing; a reset to a new turn contributes its new tail after the overlap.
    """

    if not snapshot or snapshot == existing:
        return ''
    if existing.startswith(snapshot):
        # Shorter/equal snapshot: the frontend already has it.
        return ''
    if snapshot.startswith(existing):
        return snapshot[len(existing) :]
    overlap = _longest_prefix_suffix(snapshot, existing)
    return snapshot[overlap:]


class _ChatStreamState:
    def __init__(self) -> None:
        self.run_id = ''
        self.run_started = False
        self.deltas = 0
        self.text = ''
        self.final_text = ''
        self.last_snapshot = ''
        self.frame_completed = False
        self.usage: dict[str, Any] | None = None
        self.file_paths: set[str] = set()
        self.ended = False
        self.tool_names: dict[str, str] = {}


class ProductWebChatService:
    """Product Web chat service owned by the application (``ap.product_web_chat``)."""

    def __init__(
        self,
        ap,
        *,
        router: ProductRouter | None = None,
        conversations: ProductConversationStore | None = None,
    ) -> None:
        self.ap = ap
        self.router = router or ProductRouter()
        self.conversations = conversations or ProductConversationStore(ap)
        self.default_agent_uuid: str | None = None
        self.route_workflow_uuid: str | None = None
        self.local_account_uuid: str | None = None
        self._agent_lock = asyncio.Lock()
        self._owner_lock = asyncio.Lock()
        self._route_lock = asyncio.Lock()
        self._routes_registered = False
        # S-513：本进程正在进行的写作运行（conversation_uuid -> (run_id, task)），
        # 供显式取消时中止当前流；重启后注册表为空，由租约对账恢复。
        self._active_writing: dict[str, tuple[str, asyncio.Task]] = {}
        # Tests/step-8 can replace these callables with doubles or the real
        # workflow-backed implementation.
        self.chat_runner: Callable[..., Awaitable[dict[str, Any]]] | None = self._default_chat_runner
        self.writing_runner: Callable[..., Awaitable[dict[str, Any]]] | None = None
        # 第 9 步：Skill 权威源是产品 SkillRepository；预加载器按触发词注入。
        self.skills = ProductSkillService(ap)
        self.skill_preloader = ProductSkillPreloader(self.skills)
        self.naming = SkillNamingService(ap, skills=self.skills)
        # T2-2 路由服务：读目录 + kbx 覆盖，按 need_brief 选包；T2-4 再接入 A1 后的流程。
        self.route = ProductWritingRouteService(
            ap,
            skills=self.skills,
            naming=self.naming,
            request_context=self._request_context,
        )
        try:
            ap.product_skills = self.skills
            ap.product_skill_preloader = self.skill_preloader
            ap.product_skill_naming = self.naming
            ap.product_writing_route = self.route
        except Exception:  # noqa: BLE001 - 测试替身可能不接受新属性
            pass
        # 第 8 步：默认写作 Workflow（5 角色、强制自检、有界两轮、文件交付）。
        self.writing = ProductWritingService(ap, self)
        ap.product_writing = self.writing
        self.writing_runner = self.writing.run
        # 写作前访谈与需求确认；访谈跨消息暂停，不占用写作 Workflow。
        self.prep = ProductWritingPrepService(ap, self)
        try:
            ap.product_writing_prep = self.prep
        except Exception:  # noqa: BLE001 - 测试替身可能不接受新属性
            pass
        self._file_service: ProductFileService | None = None
        # Filled by step 9: async callable(text) -> extra system prompt text.
        self.skill_provider: Callable[[str], Awaitable[str]] | None = None

    def file_service(self) -> ProductFileService:
        if self._file_service is None:
            existing = getattr(self.ap, 'product_files', None)
            if isinstance(existing, ProductFileService):
                self._file_service = existing
            else:
                self._file_service = ProductFileService.from_env()
                try:
                    self.ap.product_files = self._file_service
                except Exception:  # noqa: BLE001
                    pass
        return self._file_service

    # ------------------------------------------------------------------ writing pipeline
    @staticmethod
    def _pipeline_for(conversation: dict[str, Any] | None) -> dict[str, Any] | None:
        meta = (conversation or {}).get('meta')
        if isinstance(meta, dict) and isinstance(meta.get(PIPELINE_META_KEY), dict):
            return normalize_pipeline(meta[PIPELINE_META_KEY])
        return None

    async def _fresh_prep_view(self, workspace_uuid: str, conversation_uuid: str):
        """S-548：读取本次失败回滚后真正落库的 prep，供前端退出旧 planning 态。"""

        if self.prep is None:
            return None
        fresh = await self.conversations.get(workspace_uuid, conversation_uuid)
        state = self.prep.get_state(fresh) if fresh is not None else None
        return self.prep.view(state) if state is not None else None

    @staticmethod
    def _prep_run_is_current(prep_state: Any, run_id: str) -> bool:
        """S-513：prep 仍处于本次 writing run，才允许该 run 回填状态。"""

        if not isinstance(prep_state, dict):
            return False
        if str(prep_state.get('status') or '') != 'writing':
            return False
        current_run = str(prep_state.get('run_id') or '')
        expected = str(run_id or '')
        return not (expected and current_run and expected != current_run)

    async def _persist_pipeline(
        self, conversation_uuid: str, pipeline: dict[str, Any]
    ) -> None:
        execution = await self._execution_context()

        def _write_pipeline(meta: dict[str, Any]) -> dict[str, Any]:
            meta[PIPELINE_META_KEY] = pipeline
            return meta

        await self.conversations.update_meta(
            execution.workspace_uuid, conversation_uuid, _write_pipeline
        )

    async def _update_pipeline(
        self,
        conversation_uuid: str,
        updater,
        *,
        run_id: str = '',
    ):
        """在 store 统一的 per-conversation meta 读改写入口内更新 pipeline。

        A-46：同一 run 的多个事件以存储为基准依次合并，不再整份覆盖。
        S-533：传入 ``run_id`` 时，只有当前 pipeline 属于该 run 才允许更新；
        旧 run（或缺少 run_id 的旧格式事件）明确忽略，不会把当前 run 的状态、
        轮次或交付物改回去。
        """

        execution = await self._execution_context()
        outcome: dict[str, Any] = {}

        def _mutate(meta: dict[str, Any]) -> dict[str, Any] | None:
            raw = meta.get(PIPELINE_META_KEY)
            current = normalize_pipeline(raw) if isinstance(raw, dict) else None
            if run_id and str((current or {}).get('run_id') or '') != run_id:
                outcome['ignored'] = True
                return None
            updated = updater(current)
            if not isinstance(updated, dict):
                updated = normalize_pipeline(current)
            meta[PIPELINE_META_KEY] = updated
            outcome['pipeline'] = updated
            return meta

        stored = await self.conversations.update_meta(
            execution.workspace_uuid, conversation_uuid, _mutate
        )
        if 'pipeline' in outcome:
            return outcome['pipeline']
        if stored is None:
            return None
        raw = stored.get(PIPELINE_META_KEY)
        return normalize_pipeline(raw) if isinstance(raw, dict) else None

    def _legacy_outputs(self, conversation_uuid: str) -> list[dict[str, Any]]:
        """Active output files for older conversations without pipeline outputs."""

        try:
            rows = self.file_service().list(conversation_id=conversation_uuid, role='output')
        except Exception:  # noqa: BLE001 - 历史页兜底不能拖垮对话
            return []
        results: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict) or row.get('superseded_by'):
                continue
            artifact_id = str(row.get('artifact_id') or row.get('id') or '')
            path = str(row.get('path') or '')
            if not artifact_id and not path:
                continue
            name = str(row.get('name') or '')
            kind = Path(name).suffix.lstrip('.').lower() if name else ''
            results.append(
                {
                    'key': '',
                    'label': '',
                    'name': name,
                    'kind': kind,
                    'artifact_id': artifact_id,
                    'path': path,
                    'size': row.get('size'),
                    'sha256': str(row.get('sha256') or ''),
                }
            )
        return results

    # ------------------------------------------------------------------ 启动
    async def initialize(self) -> None:
        """Best-effort boot hook: ensure the persistent chat Agent exists."""

        try:
            # S-513：启动先对账租约过期的 writing；失败不阻断启动，后续请求仍会重试。
            await self.prep.reconcile_expired_writes()
        except Exception as exc:  # noqa: BLE001
            logger.warning('启动对账写作会话失败：%s', exc)
        try:
            try:
                await self.skills.ensure_seeded(sync_meta=True)
            except Exception as exc:  # noqa: BLE001 - 缺 Skill 不阻断基础对话
                logger.warning('内置 Skill 种子发布失败（首次使用时重试）：%s', exc)
            try:
                await self.naming.load()
            except Exception as exc:  # noqa: BLE001 - 显示名覆盖失败不阻断基础对话
                logger.warning('技能显示名覆盖加载失败（首次使用时重试）：%s', exc)
            await self.ensure_local_owner()
            await self.ensure_default_chat_agent()
            await self.writing.ensure_workflow()
            await self.ensure_route_workflow()
        except Exception as exc:  # noqa: BLE001 - a missing model must not kill boot
            logger.warning('产品 Web 服务初始化失败（首次使用时重试）：%s', exc)

    @staticmethod
    def _public_session(conversation: dict[str, Any] | None) -> dict[str, Any] | None:
        """Drop the large prep state from public conversation payloads.

        The state (brief/plan/evidence) stays in the database and is exposed to
        the page only as the compact ``prep`` view; otherwise sidebar lists and
        every SSE session event would carry the whole drafted plan.
        """

        if not isinstance(conversation, dict):
            return conversation
        result = dict(conversation)
        meta = result.get('meta')
        if isinstance(meta, dict) and 'writing_prep' in meta:
            meta = dict(meta)
            meta.pop('writing_prep', None)
            result['meta'] = meta or None
        return result

    async def ensure_local_owner(self) -> str:
        """Create/resolve the hidden local owner used by product requests.

        No password or token from this account is ever exposed.  The password
        is random and discarded after hashing; the account is only an internal
        Workspace owner for the no-login product.
        """

        if self.local_account_uuid:
            return self.local_account_uuid
        async with self._owner_lock:
            if self.local_account_uuid:
                return self.local_account_uuid
            binding = await self._binding()
            workspace_uuid = str(binding.workspace_uuid)
            owner = await self.ap.user_service.get_workspace_owner(workspace_uuid)
            if owner is not None:
                self.local_account_uuid = str(owner.uuid)
                return self.local_account_uuid
            from ..api.http.service.user import PublicRegistrationClosedError

            existing = await self.ap.user_service.get_user_by_email(HIDDEN_ACCOUNT_EMAIL)
            if existing is None:
                try:
                    account = await self.ap.user_service.create_initial_account(
                        HIDDEN_ACCOUNT_EMAIL, secrets.token_urlsafe(48)
                    )
                except PublicRegistrationClosedError as exc:
                    owner = await self.ap.user_service.get_workspace_owner(workspace_uuid)
                    if owner is not None:
                        self.local_account_uuid = str(owner.uuid)
                        return self.local_account_uuid
                    existing = await self.ap.user_service.get_user_by_email(HIDDEN_ACCOUNT_EMAIL)
                    if existing is None:
                        raise ProductChatError('工作区存在账号但没有 owner，无法初始化隐藏服务主体') from exc
                else:
                    self.local_account_uuid = str(account.uuid)
                    return self.local_account_uuid
            await self.ap.workspace_service.bootstrap_local_account(str(existing.uuid))
            self.local_account_uuid = str(existing.uuid)
            return self.local_account_uuid

    async def ensure_default_chat_agent(self) -> str:
        """Return the persistent chat Agent id, creating it once if needed."""

        async with self._agent_lock:
            if self.default_agent_uuid:
                return self.default_agent_uuid
            execution = await self._execution_context()
            agents = await self.ap.agent_service.get_agents(execution)
            for item in agents:
                if item.get('name') == CHAT_AGENT_NAME and item.get('kind') == 'agent':
                    uuid_value = str(item.get('uuid') or item.get('id') or '')
                    if uuid_value:
                        await self._upgrade_chat_install_tool(execution, uuid_value)
                        self.default_agent_uuid = uuid_value
                        return uuid_value
            config = await self._build_chat_agent_config(execution)
            created = await self.ap.agent_service.create_agent(
                execution,
                {
                    'name': CHAT_AGENT_NAME,
                    'description': '知识中枢默认对话助手：先检索、有据作答、交付文件。',
                    'emoji': '💬',
                    'kind': 'agent',
                    'config': config,
                },
            )
            self.default_agent_uuid = str(created['uuid'])
            return self.default_agent_uuid

    async def _upgrade_chat_install_tool(self, execution, agent_uuid: str) -> None:
        """给未自定义过工具表的旧对话助手补上技能搜索/URL 安装工具。

        只在该助手仍保留上一版默认工具集（允许额外插件工具）时追加，
        不覆盖用户自行关闭过默认工具或换成插件工具的选择。
        """

        new_tools = ('skill_install_url', 'skill_search_candidates')
        try:
            agent = await self.ap.agent_service.get_agent(execution, agent_uuid)
            if not isinstance(agent, dict):
                return
            config = dict(agent.get('config') or {})
            current = [str(name) for name in (config.get('allowed_tools') or [])]
            missing = [name for name in new_tools if name not in current]
            if not missing:
                return
            legacy_defaults = {
                name for name in self._default_chat_tools() if name not in new_tools
            }
            if not legacy_defaults.issubset(set(current)):
                return
            config['allowed_tools'] = [*current, *missing]
            await self.ap.agent_service.update_agent(
                execution, agent_uuid, {'config': config}
            )
        except Exception as exc:  # noqa: BLE001 - 旧助手升级失败不阻断启动
            logger.warning('给旧对话助手补技能搜索/URL 安装工具失败：%s', exc)

    async def ensure_route_workflow(self) -> str:
        """Accept the product route Workflow once; never let the UI rebuild it."""

        if self.route_workflow_uuid:
            return self.route_workflow_uuid
        async with self._route_lock:
            if self.route_workflow_uuid:
                return self.route_workflow_uuid
            request_context = await self._request_context()
            workflows = await self.ap.workflow_service.get_workflows(request_context)
            for item in workflows:
                if item.get('name') != ROUTE_WORKFLOW_NAME:
                    continue
                workflow_uuid = str(item.get('uuid') or '')
                stored = await self.ap.workflow_service.get_workflow(request_context, workflow_uuid)
                description = str((stored or {}).get('description') or '')
                graph = (stored or {}).get('graph') or {}
                if ROUTE_WORKFLOW_MARKER not in description:
                    if 'route=v1' in description or 'route=v2' in description:
                        # 第 8 步把写作分支从占位提示升级为真实默认写作流程；
                        # 第 15 步在绑定会话前加入入站白名单门禁。
                        # 只升级已知的内置图；无标记或未知版本仍然 fail-closed。
                        agent_uuid = await self.ensure_default_chat_agent()
                        writing_uuid = await self.writing.ensure_workflow()
                        graph = self._route_workflow_graph(agent_uuid, writing_uuid)
                        issues = await self.ap.workflow_service.validate_graph(request_context, graph)
                        errors = [issue for issue in issues if issue.get('severity') == 'error']
                        if errors:
                            raise ProductChatError(f'默认路由 Workflow 升级校验失败：{errors[:3]}')
                        await self.ap.workflow_service.update_workflow(
                            request_context,
                            workflow_uuid,
                            {
                                'description': (
                                    '知识中枢内置：先绑定产品会话，再按意图分到对话助手或默认写作流程。'
                                    f'{ROUTE_WORKFLOW_MARKER}'
                                ),
                                'graph': graph,
                            },
                        )
                        self.route_workflow_uuid = workflow_uuid
                        return self.route_workflow_uuid
                    raise ProductChatError(
                        f'默认路由 Workflow 版本不一致（缺少 {ROUTE_WORKFLOW_MARKER}），请由产品升级流程重建'
                    )
                issues = await self.ap.workflow_service.validate_graph(request_context, graph)
                errors = [issue for issue in issues if issue.get('severity') == 'error']
                if errors:
                    raise ProductChatError(f'默认路由 Workflow 校验失败：{errors[:3]}')
                self.route_workflow_uuid = workflow_uuid
                return self.route_workflow_uuid
            agent_uuid = await self.ensure_default_chat_agent()
            writing_uuid = await self.writing.ensure_workflow()
            graph = self._route_workflow_graph(agent_uuid, writing_uuid)
            issues = await self.ap.workflow_service.validate_graph(request_context, graph)
            errors = [item for item in issues if item.get('severity') == 'error']
            if errors:
                raise ProductChatError(f'默认路由 Workflow 校验失败：{errors[:3]}')
            workflow_uuid = await self.ap.workflow_service.create_workflow(
                request_context,
                {
                    'name': ROUTE_WORKFLOW_NAME,
                    'description': (
                        '知识中枢内置：先绑定产品会话，再按意图分到对话助手或默认写作流程。'
                        f'{ROUTE_WORKFLOW_MARKER}'
                    ),
                    'emoji': '🧭',
                    'graph': graph,
                    'is_enabled': True,
                },
            )
            self.route_workflow_uuid = str(workflow_uuid)
            return self.route_workflow_uuid

    @staticmethod
    def _route_workflow_graph(agent_uuid: str, writing_uuid: str = '') -> dict[str, Any]:
        return {
            'nodes': [
                {'id': 'start', 'type': 'start', 'name': '收到消息', 'config': {'type': 'message'}},
                {
                    'id': 'gate',
                    'type': 'operation',
                    'name': '入站白名单门禁',
                    'config': {
                        'operation': 'product.inbound.gate',
                        'params': {
                            'platform': '{{ trigger.platform }}',
                            'sender_id': '{{ trigger.sender_id }}',
                            'chat_type': '{{ trigger.chat_type }}',
                            'chat_id': '{{ trigger.chat_id }}',
                        },
                    },
                },
                {
                    'id': 'gate_branch',
                    'type': 'condition',
                    'name': '允许入站',
                    'config': {
                        'cases': [
                            {
                                'id': 'allowed',
                                'label': '允许',
                                'match': 'all',
                                'rules': [
                                    {'left': '{{ gate.result.allowed }}', 'op': 'is_true'},
                                ],
                            },
                        ]
                    },
                },
                {
                    'id': 'ensure',
                    'type': 'operation',
                    'name': '绑定产品会话',
                    'config': {
                        'operation': 'product.conversation.ensure',
                        'params': {
                            'source': '{{ gate.result.platform }}',
                            'external_key': (
                                '{{ trigger.bot_uuid }}:{{ trigger.chat_type }}:'
                                '{{ trigger.chat_id }}:{{ trigger.sender_id }}'
                            ),
                            'kind': 'channel',
                            'title': '',
                            'agent_uuid': agent_uuid,
                        },
                    },
                },
                {
                    'id': 'route',
                    'type': 'operation',
                    'name': '意图分流',
                    'config': {'operation': 'product.intent.classify', 'params': {'text': '{{ trigger.text }}'}},
                },
                {
                    'id': 'branch',
                    'type': 'condition',
                    'name': 'chat / writing',
                    'config': {
                        'cases': [
                            {
                                'id': 'chat',
                                'label': '对话',
                                'match': 'all',
                                'rules': [{'left': '{{ route.result.kind }}', 'op': 'equals', 'right': 'chat'}],
                            },
                            {
                                'id': 'writing',
                                'label': '写作',
                                'match': 'all',
                                'rules': [{'left': '{{ route.result.kind }}', 'op': 'equals', 'right': 'writing'}],
                            },
                        ]
                    },
                },
                {
                    'id': 'chat',
                    'type': 'call',
                    'name': '对话助手',
                    'config': {
                        'target_type': 'agent',
                        'target_uuid': agent_uuid,
                        'text': '{{ trigger.text }}',
                        'deliver': 'collect',
                        'conversation_id': '{{ ensure.result.uuid }}',
                    },
                },
                {
                    'id': 'reply_chat',
                    'type': 'reply',
                    'name': '回复对话',
                    'config': {'content': [{'type': 'text', 'text': '{{ chat.text }}'}]},
                },
                {
                    'id': 'writing',
                    'type': 'call',
                    'name': '默认写作流程',
                    'config': {
                        'target_type': 'workflow',
                        'target_uuid': writing_uuid,
                        'text': '{{ trigger.text }}',
                        'deliver': 'reply',
                        'conversation_id': '{{ ensure.result.uuid }}',
                    },
                },
                {
                    'id': 'reply_else',
                    'type': 'reply',
                    'name': '兜底',
                    'config': {'content': [{'type': 'text', 'text': '这条消息没有匹配到可处理的入口。'}]},
                },
                {
                    'id': 'reply_denied',
                    'type': 'reply',
                    'name': '未授权',
                    'config': {'content': [{'type': 'text', 'text': '未授权：该发送者不在入站白名单，未进入对话。'}]},
                },
            ],
            'edges': [
                {'from': 'start', 'to': 'gate'},
                {'from': 'gate', 'to': 'gate_branch'},
                {'from': 'gate_branch', 'branch': 'allowed', 'to': 'ensure'},
                {'from': 'gate_branch', 'branch': 'else', 'to': 'reply_denied'},
                {'from': 'ensure', 'to': 'route'},
                {'from': 'route', 'to': 'branch'},
                {'from': 'branch', 'branch': 'chat', 'to': 'chat'},
                {'from': 'chat', 'to': 'reply_chat'},
                {'from': 'branch', 'branch': 'writing', 'to': 'writing'},
                {'from': 'branch', 'branch': 'else', 'to': 'reply_else'},
            ],
        }

    async def _build_chat_agent_config(self, execution: ExecutionContext) -> dict[str, Any]:
        from ..api.http.service.workflow_builder import default_agent

        config = await default_agent(self.ap, execution)
        runner_id = str((config.get('runner') or {}).get('id') or '')
        if not runner_id:
            raise ProductChatError('默认对话助手没有可用 Runner')
        runner_config = config['runner_config'].setdefault(runner_id, {})
        prompt = self._chat_prompt()
        runner_config['prompt'] = [{'role': 'system', 'content': prompt}]
        runner_config['box-enabled'] = False
        runner_config.setdefault('remove-think', True)
        config['allowed_tools'] = self._default_chat_tools()
        config['allowed_platform_tools'] = []
        config['allowed_workspace_operations'] = []
        config['max_concurrent_runs'] = 0
        return config

    @staticmethod
    def _chat_prompt() -> str:
        prompt = CHAT_PROMPT_PATH.read_text(encoding='utf-8').strip()
        try:
            from kb_core.library_overview import build_overview

            prompt += '\n\n' + build_overview()
        except Exception:  # noqa: BLE001 - 概览失败不阻断对话
            pass
        try:
            from kb_core import profile as legacy_profile

            block = legacy_profile.prompt_block()
            if block:
                prompt += '\n\n' + block
        except Exception:  # noqa: BLE001 - 单位档案读取失败不阻断对话
            pass
        return prompt

    @staticmethod
    def _default_chat_tools() -> list[str]:
        tools = [
            'kb_conv_search',
            'kb_search',
            'kb_ingest',
            'kb_stats',
            'kb_list_folders',
            'doc_read',
            'doc_write',
            'doc_long_write',
            'doc_revise',
            'doc_render',
            'doc_from_template',
            'doc_template_list',
            'doc_template_outline',
            'doc_add_image',
            'doc_check',
            'doc_rules',
            'pdf_write',
            'ppt_write',
            'xlsx_write',
            'diagram_make',
            'skill_list',
            'skill_load',
            'skill_read_file',
            'skill_install_url',
            'skill_search_candidates',
            'activate',
            'std_check',
            'web_search',
            'profile_get',
            'profile_set',
        ]
        return [name for name in tools if name not in CHAT_DEFAULT_TOOL_EXCLUDE]

    # ------------------------------------------------------------------ 上下文
    async def _binding(self):
        return await self.ap.workspace_service.get_local_execution_binding()

    async def _execution_context(self, *, workspace_uuid: str | None = None) -> ExecutionContext:
        if workspace_uuid:
            binding = await self._binding()
            if str(binding.workspace_uuid) != workspace_uuid:
                raise ProductChatError('只能操作当前本地工作区')
        else:
            binding = await self._binding()
        return ExecutionContext(
            instance_uuid=constants.instance_id,
            workspace_uuid=str(binding.workspace_uuid),
            placement_generation=int(binding.placement_generation),
        )

    async def _request_context(self, *, workspace_uuid: str | None = None) -> RequestContext:
        execution = await self._execution_context(workspace_uuid=workspace_uuid)
        account_uuid = await self.ensure_local_owner()
        return RequestContext(
            instance_uuid=execution.instance_uuid,
            placement_generation=execution.placement_generation,
            request_id=uuid.uuid4().hex,
            auth_type='product-web',
            principal=PrincipalContext(
                principal_type=PrincipalType.ACCOUNT,
                account_uuid=account_uuid,
            ),
            workspace=WorkspaceContext(
                execution.workspace_uuid,
                membership_uuid=None,
                role='owner',
                permissions=permissions_for_role('owner'),
            ),
        )

    # ------------------------------------------------------------------ 会话接口
    async def create_session(
        self,
        *,
        session_id: str | None = None,
        kind: str = 'chat',
        source: str = 'web',
        title: str = '',
        agent_uuid: str | None = None,
    ) -> dict[str, Any]:
        execution = await self._execution_context()
        if kind not in {'chat', 'writing'}:
            raise ProductConversationError(f'不支持会话类型：{kind}')
        if session_id and len(session_id) > 255:
            raise ProductConversationError('会话 id 过长')
        # Do not let an unknown client-supplied id overwrite another
        # workspace's conversation; only an existing row is returned.
        existing = None
        if session_id:
            existing = await self.conversations.get(execution.workspace_uuid, session_id)
        if existing is not None:
            return self._public_session(existing) or existing
        session = await self.conversations.ensure(
            execution.workspace_uuid,
            session_id,
            kind=kind,
            source=source,
            title=title,
            agent_uuid=agent_uuid,
        )
        return self._public_session(session) or session

    async def list_sessions(self, *, source: str | None = None, kind: str | None = None, limit: int = 30) -> list[dict]:
        execution = await self._execution_context()
        sessions = await self.conversations.list(
            execution.workspace_uuid, source=source, kind=kind, limit=limit
        )
        return [self._public_session(item) or item for item in sessions]

    async def history(self, session_id: str, *, limit: int = DEFAULT_HISTORY_LIMIT) -> dict[str, Any]:
        execution = await self._execution_context()
        conversation = await self.conversations.get(execution.workspace_uuid, session_id)
        if conversation is None:
            raise ProductConversationError('会话不存在')
        if self.prep is not None:
            try:
                # S-513：读取前对账；超时/崩溃留下的 writing 在这里恢复为确认卡。
                await self.prep.reconcile_expired(session_id)
                conversation = (
                    await self.conversations.get(execution.workspace_uuid, session_id)
                    or conversation
                )
            except Exception as exc:  # noqa: BLE001 - 对账失败不阻断历史读取
                logger.warning('写作会话租约对账失败：%s', exc)
        messages = await self.conversations.list_messages(
            execution.workspace_uuid, conversation['uuid'], limit=limit
        )
        prep_state = self.prep.get_state(conversation) if self.prep is not None else None
        prep = self.prep.view(prep_state) if self.prep is not None else None
        pipeline = self._pipeline_for(conversation)
        if pipeline is None and prep_state is not None:
            pipeline = pipeline_from_prep(prep_state)
        outputs = list(pipeline.get('outputs') or []) if pipeline is not None else []
        if (
            pipeline is not None
            and not outputs
            and str(pipeline.get('status') or '') in ('completed', 'failed', 'ended', 'idle')
        ):
            legacy = self._legacy_outputs(conversation['uuid'])
            if legacy:
                pipeline = set_outputs(pipeline, legacy)
                outputs = pipeline['outputs']
        return {
            'session': self._public_session(conversation),
            'messages': messages,
            'prep': prep,
            'pipeline': pipeline,
            'outputs': outputs,
        }

    async def cancel_writing(self, session_id: str) -> dict[str, Any] | None:
        """S-513：显式取消/放弃写作：中止本进程内对应运行并释放 writing 状态。"""

        execution = await self._execution_context()
        conversation = await self.conversations.get(execution.workspace_uuid, session_id)
        if conversation is None:
            return None
        state = self.prep.get_state(conversation)
        run_id = ''
        if isinstance(state, dict) and state.get('status') == 'writing':
            run_id = str(state.get('run_id') or '')
        entry = self._active_writing.get(session_id)
        if entry is not None:
            entry_run_id, entry_task = entry
            if (
                (not run_id or not entry_run_id or entry_run_id == run_id)
                and not entry_task.done()
            ):
                entry_task.cancel()
        return await self.prep.cancel(conversation)

    @staticmethod
    def _public_model(item: dict[str, Any], *, default_uuid: str) -> dict[str, Any]:
        provider = item.get('provider') if isinstance(item.get('provider'), dict) else {}
        return {
            'uuid': str(item.get('uuid') or ''),
            'name': str(item.get('name') or ''),
            'provider_uuid': str(item.get('provider_uuid') or ''),
            'provider_name': str(provider.get('name') or ''),
            'abilities': [str(value) for value in (item.get('abilities') or [])],
            'reasoning_config': item.get('reasoning_config') or {'level': 'provider_default'},
            'is_default': str(item.get('uuid') or '') == default_uuid,
        }

    async def list_models(self, *, session_id: str = '') -> dict[str, Any]:
        """List usable models for the chat page without any provider secret."""

        execution = await self._execution_context()
        service = getattr(self.ap, 'llm_model_service', None)
        if service is None:
            return {'models': [], 'default_model_uuid': '', 'session_model_uuid': ''}
        context = await self._request_context(workspace_uuid=execution.workspace_uuid)
        rows = await service.get_llm_models(context, include_secret=False)
        default_uuid = str(await service.get_default_model(context) or '')
        session_model = ''
        if session_id:
            conversation = await self.conversations.get(execution.workspace_uuid, session_id)
            if conversation is not None:
                session_model = str(conversation.get('model_uuid') or '')
        return {
            'models': [self._public_model(row, default_uuid=default_uuid) for row in rows],
            'default_model_uuid': default_uuid,
            'session_model_uuid': session_model,
        }

    async def apply_session_model(
        self,
        workspace_uuid: str,
        conversation: dict[str, Any],
        model_uuid: str,
    ) -> dict[str, Any]:
        """Persist a per-conversation model selection (never a role/system change)."""

        value = str(model_uuid or '').strip()
        service = getattr(self.ap, 'llm_model_service', None)
        if service is None:
            raise ProductChatError('模型服务不可用')
        context = await self._request_context(workspace_uuid=workspace_uuid)
        if value and await service.get_llm_model(context, value) is None:
            raise ProductChatError('所选模型不存在')
        updated = await self.conversations.update(
            workspace_uuid, str(conversation['uuid']), model_uuid=value
        )
        result = updated if isinstance(updated, dict) else conversation
        return self._public_session(result) or result

    async def set_session_model(self, session_id: str, model_uuid: str | None) -> dict[str, Any]:
        execution = await self._execution_context()
        conversation = await self.conversations.get(execution.workspace_uuid, session_id)
        if conversation is None:
            raise ProductConversationError('会话不存在')
        return await self.apply_session_model(
            execution.workspace_uuid, conversation, str(model_uuid or '')
        )

    # ------------------------------------------------------------------ 上传与文件
    @staticmethod
    def _upload_kind(name: str) -> str:
        ext = os.path.splitext(str(name or ''))[1].lower()
        return 'image' if ext in IMAGE_EXTENSIONS else 'file'

    async def _create_agent_artifact(self, name: str, data: bytes, mime_type: str) -> str:
        """为 Agent 输入附件创建一个持久 Artifact；不可用时返回空串。

        上传原文仍由 ProductFileService 保存；这里只让模型/工具能经 LangBot
        输入附件通道读取同一份字节。>10MB 或内容存储不可用时退回资料上下文注入，
        不影响资料区与下载。
        """
        if len(data) > 10 * 1024 * 1024:
            return ''
        artifact_service = getattr(self.ap, 'artifact_service', None)
        if artifact_service is None:
            return ''
        try:
            import sqlalchemy

            from ..entity.persistence.artifact import Artifact

            context = await self._request_context()
            metadata = await artifact_service.create(
                context, name, data, mime_type, ttl_seconds=604800
            )
            artifact_id = str((metadata or {}).get('id') or '')
            if not artifact_id:
                return ''
            # create() 只允许最长 7 天 TTL；对话附件需要与产品库同寿命，
            # 在同一持久化边界内把 expires_at 清空（字节已在 content_objects）。
            async with self.ap.persistence_mgr.tenant_uow(context.workspace_uuid) as uow:
                await uow.execute(
                    sqlalchemy.update(Artifact)
                    .where(
                        Artifact.id == artifact_id,
                        Artifact.workspace_uuid == context.workspace_uuid,
                    )
                    .values(expires_at=None)
                )
            return artifact_id
        except Exception as exc:  # noqa: BLE001 - 附件通道失败不阻断资料区/下载
            logger.warning('创建 Agent 输入附件失败（退回资料上下文）：%s', exc)
            return ''

    async def _agent_artifact_available(self, artifact_id: str) -> bool:
        if not artifact_id:
            return False
        artifact_service = getattr(self.ap, 'artifact_service', None)
        if artifact_service is None:
            return False
        try:
            context = await self._request_context()
            await artifact_service.get(context, artifact_id)
            return True
        except Exception:  # noqa: BLE001 - 旧产品 artifact 不是 Agent artifact
            return False

    async def upload_attachment(
        self,
        *,
        session_id: str | None = None,
        filename: str = '',
        data: bytes = b'',
        mime_type: str = '',
    ) -> dict[str, Any]:
        """Web 上传：字节落 ProductFileService，文本进 materials，可下载。"""
        from kb_core import materials as kb_materials

        if not filename:
            raise ProductChatError('没有文件')
        if not data:
            raise ProductChatError('文件是空的')
        if len(data) > MAX_UPLOAD_BYTES:
            raise ProductChatError(f'文件超过 {MAX_UPLOAD_BYTES // (1024 * 1024)}MB')
        name = ProductFileService._safe_name(filename)
        ext = os.path.splitext(name)[1].lower()
        allowed = set(kb_materials.ALLOWED_EXT) | IMAGE_EXTENSIONS | {'.doc', '.ppt', '.xls'}
        if ext not in allowed:
            raise ProductChatError(f'不支持的文件类型 {ext or "（无扩展名）"}')
        parseable = ext in (set(kb_materials.TEXT_EXT) | set(kb_materials.DOC_EXT))
        if not parseable and len(data) > 10 * 1024 * 1024:
            raise ProductChatError(
                '超过 10MB 的图片/旧 Office 附件暂不能交给模型，请压缩或转换后再上传'
            )

        execution = await self._execution_context()
        session_value = str(session_id or '').strip() or None
        conversation = None
        draft_material_sid = ''
        if session_value:
            if len(session_value) > 255:
                raise ProductConversationError('会话 id 过长')
            conversation = await self.conversations.get(execution.workspace_uuid, session_value)
            if conversation is None:
                # 客户端已选了会话 id 就沿用；不能另建一个 UUID，避免前端后续
                # 用同一 id 聊天时资料留在孤儿会话。
                conversation = await self.conversations.ensure(
                    execution.workspace_uuid,
                    session_value,
                    kind='chat',
                    source='web',
                    title=name,
                )
        else:
            # 仿旧前端：还没建会话时先挂草稿，首条消息建会话后由
            # _adopt_draft_materials 搬过去，不产生垃圾会话。
            draft_material_sid = 'draft-' + uuid.uuid4().hex[:16]
        if conversation is not None and conversation.get('read_only'):
            raise ProductConversationError('旧版会话为只读，不能上传资料')

        text = ''
        if parseable:
            text = await asyncio.to_thread(_extract_upload_text, data, ext)
            if not text.strip():
                raise ProductChatError(f'没能从《{name}》里解析出文字（可能是扫描件或加密文件）')

        file_service = self.file_service()
        digest = hashlib.sha256(data).hexdigest()
        record_conversation_id = (
            str(conversation['uuid']) if conversation is not None else draft_material_sid
        )
        existing = file_service.find_by_slot(
            name,
            digest,
            conversation_id=record_conversation_id,
            role='input',
        )
        agent_artifact_id = ''
        if existing is None:
            # 先建 Agent Artifact，再把它作为产品文件记录的 artifact_id：
            # 上传结果、资料索引、transcript 附件引用与下载共用同一个 ID。
            agent_artifact_id = await self._create_agent_artifact(
                name, data, mime_type or self._guess_upload_mime(name)
            )
            record = file_service.put_bytes(
                name,
                data,
                conversation_id=record_conversation_id,
                role='input',
                mime_type=mime_type or None,
                artifact_id=agent_artifact_id or None,
            )
            if agent_artifact_id and record['artifact_id'] != agent_artifact_id:
                # 并发/重复上传抢先写入了同内容记录；不要制造对不上的引用。
                agent_artifact_id = ''
        else:
            record = existing
        if not agent_artifact_id and await self._agent_artifact_available(
            str(record.get('artifact_id') or '')
        ):
            agent_artifact_id = str(record['artifact_id'])
        if not agent_artifact_id and existing is not None and len(data) <= 10 * 1024 * 1024:
            # 旧记录（产品文件存在但当时没有 Agent Artifact）重传时补建并回填映射。
            stored_agent_id = str(existing.get('agent_artifact_id') or '')
            if stored_agent_id and await self._agent_artifact_available(stored_agent_id):
                agent_artifact_id = stored_agent_id
            else:
                agent_artifact_id = await self._create_agent_artifact(
                    name, data, mime_type or self._guess_upload_mime(name)
                )
                if agent_artifact_id:
                    file_service.set_agent_artifact(
                        str(record['artifact_id']), agent_artifact_id
                    )

        material_item = None
        material_added = False
        if text:
            if conversation is not None:
                material_sid = str(conversation.get('material_sid') or conversation['uuid'])
            else:
                material_sid = draft_material_sid
            try:
                material_item = await asyncio.to_thread(
                    kb_materials.add_file,
                    material_sid,
                    artifact_id=str(record['artifact_id']),
                    name=name,
                    mime=str(record.get('mime_type') or ''),
                    text=text,
                )
                material_added = True
            except ValueError as exc:
                raise ProductChatError(str(exc)) from exc

        attachment: dict[str, Any] = {
            'id': record['artifact_id'],
            'artifact_id': record['artifact_id'],
            'name': name,
            'size': record['size'],
            'sha256': record['sha256'],
            'mime_type': record.get('mime_type') or '',
            'kind': self._upload_kind(name),
            'material_added': material_added,
        }
        if agent_artifact_id:
            attachment['agent_artifact_id'] = agent_artifact_id
        else:
            attachment['product_artifact_only'] = True
        if draft_material_sid:
            attachment['draft_material_sid'] = draft_material_sid
            self._register_draft(draft_material_sid, kb_materials)
        return {
            'attachment': attachment,
            'material': material_item,
            'session': self._public_session(conversation) or conversation,
            'draft_material_sid': draft_material_sid or None,
        }

    def read_file(self, artifact_id: str) -> tuple[dict[str, Any], bytes]:
        return self.file_service().read_bytes(artifact_id)

    @staticmethod
    def _attachment_notice(attachments: list[dict[str, Any]] | None) -> str:
        names: list[str] = []
        for item in attachments or []:
            if not isinstance(item, dict):
                continue
            if item.get('product_artifact_only') and not item.get('material_added'):
                name = str(item.get('name') or '附件').strip()
                if name and name not in names:
                    names.append(name)
        if not names:
            return ''
        return '用户本轮上传了以下附件（已保存，可下载；未解析出可加入资料区的文本）：' + '、'.join(names[:10])

    @staticmethod
    def _draft_marker_path(kb_materials, draft: str) -> Path:
        return Path(kb_materials.BASE_DIR) / '_drafts' / f'{draft}.json'

    @classmethod
    def _register_draft(cls, draft: str, kb_materials) -> None:
        marker = cls._draft_marker_path(kb_materials, draft)
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            json.dumps({'draft': draft, 'created_at': _utc_ms()}, ensure_ascii=False),
            encoding='utf-8',
        )

    async def _adopt_draft_materials(
        self,
        conversation: dict[str, Any],
        attachments: list[dict[str, Any]],
    ) -> None:
        drafts: list[str] = []
        material_drafts: set[str] = set()
        for item in attachments:
            if not isinstance(item, dict):
                continue
            draft = str(item.get('draft_material_sid') or '').strip()
            if not DRAFT_MATERIAL_RE.fullmatch(draft):
                # 只接受上传接口签发的 draft-<16 hex>；绝不把任意会话 id/archive
                # 当草稿搬运目标。
                continue
            drafts.append(draft)
            if item.get('material_added'):
                material_drafts.add(draft)
        if not drafts:
            return
        from kb_core import materials as kb_materials

        target = str(conversation.get('material_sid') or conversation['uuid'])
        for draft in dict.fromkeys(drafts):
            marker = self._draft_marker_path(kb_materials, draft)
            if not marker.is_file():
                # 只认上传接口签发的 draft；客户端自选同格式 id 建普通会话
                # 也无法触发搬运。
                continue
            if draft in material_drafts:
                await asyncio.to_thread(kb_materials.move, draft, target)
            await asyncio.to_thread(
                self.file_service().rebind_conversation, draft, target
            )
            await asyncio.to_thread(self._cleanup_draft_dir, draft, kb_materials)
            try:
                marker.unlink()
            except OSError:
                pass

    @staticmethod
    def _cleanup_draft_dir(draft: str, kb_materials) -> None:
        """草稿资料搬空后移除临时资料目录，避免每次无会话上传留下空目录。"""
        base = Path(kb_materials.BASE_DIR).resolve()
        directory = (base / kb_materials.norm_sid(draft)).resolve()
        if directory.parent != base:
            return
        index = directory / 'index.json'
        if index.is_file():
            try:
                payload = json.loads(index.read_text(encoding='utf-8'))
            except (OSError, json.JSONDecodeError):
                return
            if isinstance(payload, dict) and payload.get('items'):
                return
        shutil.rmtree(directory, ignore_errors=True)

    @staticmethod
    def _guess_upload_mime(name: str) -> str:
        import mimetypes

        return mimetypes.guess_type(name)[0] or 'application/octet-stream'

    # ------------------------------------------------------------------ 请求幂等（S-514）
    @staticmethod
    def _check_client_msg_record(record: dict[str, Any], fingerprint: str) -> None:
        if str((record or {}).get('fingerprint') or '') != str(fingerprint or ''):
            raise ProductChatError(CLIENT_MSG_CONFLICT_ERROR)

    async def _complete_inflight(
        self,
        future: asyncio.Future,
        conversation_uuid: str,
        client_msg_id: str,
        *,
        completed: bool,
    ) -> None:
        """S-514：首个请求结束后唤醒同键等待者（成功结果或可重试失败）。"""

        outcome: dict[str, Any] = {
            'ok': False,
            'error': '同一请求未完成，可用相同 client_msg_id 重试',
        }
        try:
            if completed and self.prep is not None:
                execution = await self._execution_context()
                fresh = await self.conversations.get(
                    execution.workspace_uuid, conversation_uuid
                )
                record = self.prep.client_message_record(
                    self.prep.get_state(fresh), client_msg_id
                )
                if record is not None:
                    outcome = {'ok': True, 'record': record}
        except Exception:  # noqa: BLE001 - 结果登记失败不能掩盖首个请求的错误
            logger.exception('登记幂等请求结果失败')
            outcome = {
                'ok': False,
                'error': '同一请求结果暂不可用，可用相同 client_msg_id 重试',
            }
        finally:
            # 即使收尾被取消，也必须唤醒等待者并释放执行权，不能让同键永久卡住。
            if not future.done():
                future.set_result(outcome)
            if self.prep is not None:
                self.prep.release_inflight(conversation_uuid, client_msg_id, future)

    # ------------------------------------------------------------------ 主事件流
    async def stream_events(
        self,
        text: str,
        *,
        session_id: str | None = None,
        attachments: list[dict[str, Any]] | None = None,
        source: str = 'web',
        profile: str = '',
        materials: list[dict[str, Any]] | None = None,
        model_uuid: str | None = None,
        writing_model_uuid: str = '',
        retrieval: bool = True,
        skill: str = '',
        skills: list[str] | None = None,
        prep_action: str = '',
        client_msg_id: str = '',
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield old-contract SSE event dicts, always ending with run_end."""

        stripped = str(text or '').strip()
        attachments = list(attachments or [])
        if not stripped:
            raise ProductChatError('消息不能为空')
        if len(stripped) > MAX_TEXT_LENGTH:
            raise ProductChatError(f'消息过长（最多 {MAX_TEXT_LENGTH} 字）')
        try:
            client_msg_key = clean_client_msg_id(client_msg_id)
        except ValueError as exc:
            raise ProductChatError(str(exc)) from exc
        provided_skills: list[str] | None = None
        if skills is not None:
            provided_skills = []
            for value in skills:
                if not isinstance(value, str):
                    raise ProductChatError('skills 每一项必须是技能 id 字符串')
                skill_id = value.strip()
                if skill_id and skill_id not in provided_skills:
                    provided_skills.append(skill_id)
            if len(provided_skills) > 8:
                raise ProductChatError('一次最多指定 8 个技能包')
            if provided_skills:
                route_service = getattr(self, 'route', None)
                validator = getattr(route_service, 'validate_explicit', None)
                if callable(validator):
                    try:
                        problems = await validator(provided_skills)
                    except Exception as exc:  # noqa: BLE001 - 目录不可用要给明确反馈
                        raise ProductChatError(f'校验技能选择失败：{str(exc)[:300]}') from exc
                    if problems:
                        raise ProductChatError('；'.join(dict.fromkeys(problems))[:500])
        chat_skill = skill
        if provided_skills is not None:
            chat_skill = (
                skill
                if skill and skill in provided_skills
                else (provided_skills[0] if provided_skills else '')
            )
        request_fingerprint = client_msg_fingerprint(
            text=stripped,
            skills=provided_skills,
            skill=skill,
            attachments=attachments,
        )
        execution = await self._execution_context()
        route = self.router.classify(stripped, attachments)
        conversation = None
        if session_id:
            conversation = await self.conversations.get(execution.workspace_uuid, session_id)
        if conversation is None:
            conversation = await self.conversations.ensure(
                execution.workspace_uuid,
                kind='writing' if route['kind'] == 'writing' else 'chat',
                source=source,
                title=stripped[:30],
            )
        else:
            if conversation.get('read_only'):
                raise ProductChatError('旧版会话为只读，不能继续对话')
            await self.conversations.touch(
                execution.workspace_uuid,
                conversation['uuid'],
                title=conversation.get('title') if conversation.get('title') != '新对话' else stripped[:30],
            )

        if attachments:
            await self._adopt_draft_materials(conversation, attachments)

        if self.prep is not None and conversation is not None:
            try:
                # S-513：下一次请求/读取先对账；租约已过期的 writing 恢复为确认卡。
                await self.prep.reconcile_expired(conversation['uuid'])
                conversation = (
                    await self.conversations.get(
                        execution.workspace_uuid, conversation['uuid']
                    )
                    or conversation
                )
            except Exception as exc:  # noqa: BLE001 - 对账失败不阻断请求，后续仍会重试
                logger.warning('写作会话租约对账失败：%s', exc)
        prep_state = self.prep.get_state(conversation) if self.prep is not None else None
        prep_action = str(prep_action or '').strip()
        prep_mode = ''
        if prep_action == 'confirm':
            prep_mode = 'confirm'
        elif prep_state and prep_state.get('status') == 'awaiting_confirm' and self.prep.is_confirm_text(stripped):
            prep_mode = 'confirm'
        elif prep_state and self.prep.is_active(prep_state):
            prep_mode = 'prep'
        elif route['kind'] == 'writing':
            prep_mode = 'prep'

        # S-514：同会话幂等键。已处理消息直接重放；在途重复请求等待首个结果后重放。
        # 重复请求不进入 pipeline begin / 访谈，避免覆盖首个请求的 run_id 与状态。
        replay_record: dict[str, Any] | None = None
        if (
            client_msg_key
            and self.prep is not None
            and prep_action != 'confirm'
        ):
            record = self.prep.client_message_record(prep_state, client_msg_key)
            if record is not None:
                self._check_client_msg_record(record, request_fingerprint)
                replay_record = record
            elif prep_mode == 'prep':
                inflight = self.prep.inflight_future(conversation['uuid'], client_msg_key)
                if inflight is not None:
                    outcome = await asyncio.shield(inflight)
                    if not isinstance(outcome, dict) or not outcome.get('ok'):
                        message = (
                            str(outcome.get('error') or '')[:500]
                            if isinstance(outcome, dict)
                            else ''
                        )
                        raise ProductChatError(
                            message or '同一请求未完成，可用相同 client_msg_id 重试'
                        )
                    record = outcome.get('record')
                    if not isinstance(record, dict):
                        raise ProductChatError('同一请求结果暂不可用，可用相同 client_msg_id 重试')
                    self._check_client_msg_record(record, request_fingerprint)
                    replay_record = record
                    fresh = await self.conversations.get(
                        execution.workspace_uuid, conversation['uuid']
                    )
                    if fresh is not None:
                        conversation = fresh
                        prep_state = self.prep.get_state(conversation)

        if replay_record is None:
            if prep_state and prep_state.get('status') == 'writing' and route['kind'] != 'chat':
                raise ProductChatError('这篇稿正在写作中，等当前流程结束再发')
            if (
                prep_state
                and self.prep is not None
                and route['kind'] == 'writing'
                and prep_action != 'confirm'
            ):
                incoming = (
                    list(provided_skills)
                    if provided_skills is not None
                    else ([str(skill).strip()] if str(skill or '').strip() else None)
                )
                code, message = self.prep.switch_guard(prep_state, incoming)
                if code:
                    raise ProductChatError(message)
        effective_route = dict(route)
        if prep_mode:
            effective_route.update(
                kind='writing',
                is_task=True,
                hint='',
                reason='写作需求访谈' if prep_mode == 'prep' else '确认写作方案',
            )
        elif replay_record is not None:
            # 状态已推进到完成等非 prep 状态时，旧键重放仍按原写作请求路由。
            effective_route.update(
                kind='writing',
                is_task=True,
                hint='',
                reason='写作需求访谈',
            )

        owner_future: asyncio.Future | None = None
        if (
            prep_mode == 'prep'
            and replay_record is None
            and client_msg_key
            and self.prep is not None
        ):
            owner_future = self.prep.claim_inflight(conversation['uuid'], client_msg_key)
            if owner_future is None:
                raise ProductChatError('同一请求正在处理，请稍后重试')

        try:
            # None=请求没带这个字段（保持会话原选择）；空串=用户显式选“默认”，清掉
            # 会话级覆盖。模板选择“默认（继承系统设置）”时会显式传空串。
            if effective_route['kind'] == 'chat' and model_uuid is not None:
                await self.apply_session_model(
                    execution.workspace_uuid, conversation, str(model_uuid or '').strip()
                )
                conversation = (
                    await self.conversations.get(
                        execution.workspace_uuid, conversation['uuid']
                    )
                    or conversation
                )
            pipeline = self._pipeline_for(conversation)
            pipeline_run_id = ''
            if prep_mode == 'prep' and replay_record is None:
                pipeline_run_id = uuid.uuid4().hex
                fresh_prep = not bool(prep_state and self.prep.is_active(prep_state))
                pipeline = await self._update_pipeline(
                    conversation['uuid'],
                    lambda cur: begin_prep(cur, fresh=fresh_prep, run_id=pipeline_run_id),
                )
            yield _event(
                'session',
                session_id=conversation['uuid'],
                conversation=self._public_session(conversation),
                prep=self.prep.view(prep_state) if self.prep is not None else None,
                pipeline=pipeline,
            )
            yield _event(
                'route',
                **{key: effective_route[key] for key in ('kind', 'is_task', 'task_type', 'genre', 'reason', 'hint')},
            )
            if replay_record is not None:
                started = time.monotonic()
                replay_text = str(replay_record.get('text') or '')
                if replay_text:
                    yield _event('text', text=replay_text)
                yield _event(
                    'writing_prep',
                    prep=self.prep.view(prep_state) if self.prep is not None else None,
                )
                yield _event(
                    'run_end',
                    run_id='',
                    status='completed',
                    reason='',
                    steps=1,
                    elapsed_ms=int((time.monotonic() - started) * 1000),
                )
                return
            if prep_mode == 'prep' and pipeline is not None:
                yield _event('pipeline', pipeline=pipeline)
        except BaseException:
            if owner_future is not None:
                if not owner_future.done():
                    owner_future.set_result(
                        {'ok': False, 'error': '同一请求未开始或已中断，可用相同 client_msg_id 重试'}
                    )
                self.prep.release_inflight(
                    conversation['uuid'], client_msg_key, owner_future
                )
                owner_future = None
            raise

        if prep_mode == 'prep':
            started = time.monotonic()
            completed = False
            try:
                async for item in self.prep.run_message(
                    conversation,
                    stripped,
                    attachments=attachments,
                    materials=materials,
                    model_uuid=str(writing_model_uuid or model_uuid or ''),
                    skill=skill,
                    skills=provided_skills,
                    client_msg_id=client_msg_key,
                ):
                    if item.get('type') == 'progress':
                        yield _event('progress', text=str(item.get('text') or ''))
                    elif item.get('type') == 'role_progress':
                        role = str(item.get('role') or '')
                        role_state = str(item.get('state') or '')
                        if not role or not role_state:
                            continue
                        payload = {
                            'role': role,
                            'label': str(item.get('label') or ''),
                            'state': role_state,
                            'run_id': pipeline_run_id,
                        }
                        if item.get('round') is not None:
                            payload['round'] = item.get('round')
                        if item.get('elapsed_ms') is not None:
                            payload['elapsed_ms'] = item.get('elapsed_ms')
                        if item.get('error'):
                            payload['error'] = str(item.get('error'))[:300]
                        def _apply_prep_role(cur, _role=role, _state=role_state, _item=item):
                            p = normalize_pipeline(cur)
                            set_role_state(
                                p,
                                _role,
                                _state,
                                round_no=_item.get('round'),
                                elapsed_ms=_item.get('elapsed_ms'),
                                error=str(_item.get('error') or ''),
                            )
                            p['status'] = 'prepping'
                            return p
                        pipeline = await self._update_pipeline(
                            conversation['uuid'],
                            _apply_prep_role,
                            run_id=pipeline_run_id,
                        )
                        yield _event('role_progress', **payload)
                        yield _event('pipeline', pipeline=pipeline)
                    elif item.get('type') == 'route_plan':
                        yield _event('route_plan', route_plan=item.get('route_plan'))
                    elif item.get('type') == 'writing_prep':
                        yield _event('writing_prep', prep=item.get('prep'))
                    elif item.get('type') == 'result':
                        completed = True
                        yield _event('text', text=str(item.get('text') or ''))
                        yield _event('writing_prep', prep=item.get('prep'))
                        pipeline = await self._update_pipeline(
                            conversation['uuid'],
                            lambda cur, _prep=item.get('prep'): apply_prep_result(cur, _prep),
                            run_id=pipeline_run_id,
                        )
                        yield _event('pipeline', pipeline=pipeline)
                        yield _event(
                            'run_end',
                            run_id='',
                            status='completed',
                            reason='',
                            steps=1,
                            elapsed_ms=int((time.monotonic() - started) * 1000),
                        )
            except ProductWritingPrepError as exc:
                pipeline = await self._update_pipeline(
                    conversation['uuid'],
                    lambda cur: apply_run_end(cur, 'failed', run_id=pipeline_run_id or None),
                    run_id=pipeline_run_id,
                )
                try:
                    fresh_prep = await self._fresh_prep_view(
                        execution.workspace_uuid, conversation['uuid']
                    )
                    if fresh_prep is not None:
                        yield _event('writing_prep', prep=fresh_prep)
                except Exception as fresh_exc:  # noqa: BLE001 - 回读失败仍要发原错误
                    logger.warning('写作访谈失败后回读 prep 视图失败：%s', fresh_exc)
                error_event = {'message': str(exc)[:500], 'code': 'writing_prep'}
                readiness = getattr(exc, 'readiness', None)
                if isinstance(readiness, dict):
                    error_event['readiness'] = readiness
                yield _event('error', **error_event)
                yield _event('pipeline', pipeline=pipeline)
                yield _event(
                    'run_end',
                    run_id='',
                    status='error',
                    reason='writing_prep',
                    steps=0,
                    elapsed_ms=int((time.monotonic() - started) * 1000),
                )
            except Exception as exc:  # noqa: BLE001 - 访谈失败不拖垮 Web 流
                logger.exception('写作访谈失败')
                pipeline = await self._update_pipeline(
                    conversation['uuid'],
                    lambda cur: apply_run_end(cur, 'failed', run_id=pipeline_run_id or None),
                    run_id=pipeline_run_id,
                )
                try:
                    fresh_prep = await self._fresh_prep_view(
                        execution.workspace_uuid, conversation['uuid']
                    )
                    if fresh_prep is not None:
                        yield _event('writing_prep', prep=fresh_prep)
                except Exception as fresh_exc:  # noqa: BLE001 - 回读失败仍要发原错误
                    logger.warning('写作访谈异常后回读 prep 视图失败：%s', fresh_exc)
                yield _event('error', message=str(exc)[:500], code='exception')
                yield _event('pipeline', pipeline=pipeline)
                yield _event(
                    'run_end',
                    run_id='',
                    status='error',
                    reason='exception',
                    steps=0,
                    elapsed_ms=int((time.monotonic() - started) * 1000),
                )
            finally:
                if owner_future is not None:
                    await self._complete_inflight(
                        owner_future,
                        conversation['uuid'],
                        client_msg_key,
                        completed=completed,
                    )
            return

        if prep_mode == 'confirm':
            started = time.monotonic()
            try:
                # 前端「自动（推荐）」固定发 skills: []（表示不手工指定），
                # 不能把它当成与当前确认方案技能不一致；只有手工指定了技能
                # 才对照方案校验，避免自动模式点「确认并开始写作」被误拒。
                if provided_skills:
                    current_skills = self.prep.requested_ids(prep_state)
                    if set(provided_skills) != set(current_skills):
                        raise ProductWritingPrepError(
                            '确认时技能选择与当前确认方案不一致；'
                            '请先调整并确认技能选择，再开始写作'
                        )
                state = await self.prep.confirm(conversation)
            except ProductWritingPrepError as exc:
                error_event = {'message': str(exc)[:500], 'code': 'writing_prep'}
                readiness = getattr(exc, 'readiness', None)
                if isinstance(readiness, dict):
                    error_event['readiness'] = readiness
                yield _event('error', **error_event)
                yield _event(
                    'run_end',
                    run_id='',
                    status='error',
                    reason='writing_prep',
                    steps=0,
                    elapsed_ms=int((time.monotonic() - started) * 1000),
                )
                return
            confirmation_text = stripped or '确认并开始写作'
            await self.conversations.append_message(
                execution.workspace_uuid,
                conversation['uuid'],
                role='user',
                content=confirmation_text,
                metadata={'source': 'writing_prep'},
            )
            yield _event('writing_prep', prep=self.prep.view(state))
            status = 'failed'
            error_message = ''
            # 工作流只需要已确认的契约，不把整个访谈 dialogue/附件引用带进运行记录。
            prep_payload = {
                key: state.get(key)
                for key in (
                    'brief', 'plan', 'evidence', 'profile_id', 'skill',
                    'need_brief', 'task_type', 'route_plan', 'skills', 'route_version',
                    'base_draft', 'review_context', 'mode',
                )
            }
            task_text = str(state.get('original_text') or confirmation_text)
            if str(state.get('profile_id') or '') == 'promo':
                # 访谈中从“总结”改口为“给客户介绍”时，以已确认需求单里的新任务
                # 起写，避免旧请求里的“总结”继续影响起草。
                task_text = str((state.get('brief') or {}).get('task') or task_text)
            final_text = ''
            latest_pipeline: dict[str, Any] | None = None
            final_prep: dict[str, Any] | None = None
            tail_events: list[dict[str, Any]] = []
            readiness_failed = False
            state_run_id = str(state.get('run_id') or '')
            # W-53 / S-562：本次 run_id 只认 prep.confirm 自己落库的那个，
            # 不从流里第一条 pipeline 事件反推（旧 run 被拒时 _update_pipeline
            # 返回的可能是当前新 run 的 pipeline）。
            confirm_run_id = state_run_id
            try:
                async for event in self._stream_writing(
                    execution,
                    conversation,
                    task_text,
                    [],
                    profile=str(state.get('profile_id') or ''),
                    materials=[],
                    writing_model_uuid=str(writing_model_uuid or state.get('model_uuid') or ''),
                    retrieval=False,
                    skill=str(state.get('skill') or ''),
                    prep=prep_payload,
                    append_user=False,
                    run_id=state_run_id,
                ):
                    if event.get('type') == 'run_end':
                        status = 'completed' if event.get('status') == 'completed' else 'failed'
                        tail_events.append(event)
                        continue
                    elif event.get('type') == 'text':
                        final_text = str(event.get('text') or '')
                    elif event.get('type') == 'pipeline' and isinstance(event.get('pipeline'), dict):
                        event_pipeline = event.get('pipeline')
                        latest_pipeline = event_pipeline
                    elif event.get('type') == 'error' and event.get('readiness'):
                        # T3-6：缺工具/缺包在调用模型前停住，退回确认卡，不记成已写正文。
                        readiness_failed = True
                        error_message = str(event.get('message') or '')[:500]
                    yield event
            except Exception as exc:  # noqa: BLE001 - 写作失败要回填失败，不能停在 writing
                logger.exception('确认后的写作流程失败')
                status = 'failed'
                error_message = str(exc)[:500]
                yield _event('error', message=error_message, code='exception')
                tail_events.append(
                    _event(
                        'run_end',
                        run_id='',
                        status='error',
                        reason='exception',
                        steps=0,
                        elapsed_ms=int((time.monotonic() - started) * 1000),
                    )
                )
            finally:
                try:
                    if readiness_failed:
                        # S-513：readiness 回填也必须是当前这次 run；已被新确认/取消
                        # 取代的旧 run 不能把新 run 打回确认卡。
                        fresh_conv = await self.conversations.get(
                            execution.workspace_uuid, conversation['uuid']
                        )
                        fresh_state = self.prep.get_state(fresh_conv)
                        if self._prep_run_is_current(
                            fresh_state, confirm_run_id or state_run_id
                        ):
                            final_prep = await self.prep.reopen_after_readiness(
                                conversation['uuid'], error=error_message
                            )
                        else:
                            final_prep = None
                    else:
                        # W-53 / S-562：收尾前再以存储为准复核本次 run 仍是当前
                        # writing；已被新确认/取消/恢复取代的旧流不再回填状态。
                        fresh_conv = await self.conversations.get(
                            execution.workspace_uuid, conversation['uuid']
                        )
                        fresh_state = self.prep.get_state(fresh_conv)
                        if self._prep_run_is_current(
                            fresh_state, confirm_run_id or state_run_id
                        ):
                            final_prep = await self.prep.finish(
                                conversation['uuid'],
                                status=status,
                                error=error_message,
                                body=final_text,
                                # S-512：writing_not_ready/未启动到 pipeline 时显式传空，
                                # 不能回落到旧会话的 writing_pipeline 冒充本轮正文。
                                pipeline=latest_pipeline
                                if isinstance(latest_pipeline, dict)
                                else {},
                                run_id=confirm_run_id or state_run_id,
                            )
                        else:
                            final_prep = None
                except Exception:  # noqa: BLE001 - 状态回填失败不能覆盖真实结果
                    logger.exception('写作准备状态回填失败')
            if (
                final_prep is not None
                and confirm_run_id
                and str(final_prep.get('run_id') or '')
                and str(final_prep.get('run_id') or '') != confirm_run_id
            ):
                # S-513：本次 run 已被新确认/恢复取代，旧流不再推新状态。
                final_prep = None
            if final_prep is not None:
                view = self.prep.view(final_prep)
                yield _event('writing_prep', prep=view)
                # readiness 或成稿前普通失败回到确认卡时，本次 run 的 pipeline
                # 也同步回确认态，避免页面停在 failed 挡住重试。
                sync_run_id = confirm_run_id or state_run_id
                if sync_run_id and (
                    readiness_failed
                    or str((final_prep or {}).get('status') or '') == 'awaiting_confirm'
                ):
                    pipeline = await self._update_pipeline(
                        conversation['uuid'],
                        lambda cur, _view=view: apply_prep_result(cur, _view),
                        run_id=sync_run_id,
                    )
                    yield _event('pipeline', pipeline=pipeline)
            for event in tail_events:
                yield event
            return

        if route['kind'] == 'command':
            yield _event('error', message='命令请交给命令处理器处理，Web 对话不执行命令', code='command')
            yield _event('run_end', run_id='', status='error', reason='command', steps=0, elapsed_ms=0)
            return
        if route['kind'] == 'writing':
            async for event in self._stream_writing(
                execution,
                conversation,
                stripped,
                attachments,
                profile=profile,
                materials=materials,
                writing_model_uuid=writing_model_uuid,
                retrieval=retrieval,
                skill=chat_skill,
            ):
                yield event
            return
        if route['kind'] == 'install':
            async for event in self._stream_install(
                execution, conversation, stripped
            ):
                yield event
            return
        async for event in self._stream_chat(
            execution, conversation, stripped, attachments, skill=chat_skill
        ):
            yield event

    @staticmethod
    def _install_url_from_text(text: str) -> str:
        match = re.search(r'https?://[^\s<>"\']+', str(text or ''), re.IGNORECASE)
        return match.group(0).rstrip('.,;；。，') if match else ''

    @staticmethod
    def _install_reply(result: dict[str, Any], error: SkillInstallError | None = None) -> tuple[str, str]:
        """返回 (回复正文, 运行状态)；待确认也作为正常说明，不伪装成已安装。"""

        if error is not None:
            code = error.code
            text = f'安装没有完成（{code}）：{error}'
            details = error.details or {}
            if code == 'script_requires_confirm':
                plugin = details.get('plugin_install') or {}
                if plugin:
                    text += (
                        f" 需按插件安装入口处理（{plugin.get('settings')}），"
                        '不会自动执行脚本。'
                    )
            elif code == 'license_missing':
                text += ' 如你确认仅本地自用，请在设置页确认后安装；不会补写作者许可。'
            elif code == 'invalid_package':
                text += ' 如只是缺 description，可在设置页做格式改造后确认安装。'
            return text, 'completed'
        decision = str(result.get('decision') or '')
        if decision == 'installed':
            skill = result.get('skill') or {}
            return (
                f"已自动安装技能「{skill.get('display_name') or skill.get('name')}」"
                f"（{skill.get('name')}），来源：{skill.get('source_url')}，"
                f"版本：{skill.get('version') or '0.0.0'}。"
                '无需重启，技能列表与写作路由已刷新；中文命名确认在后续步骤提供。'
            ), 'completed'
        if decision == 'auto_install_disabled':
            return (
                '自动安装已关闭，本次没有安装。'
                '可到 系统设置 → 插件与技能 用链接手动安装，或重新开启自动安装。'
            ), 'completed'
        if decision == 'needs_license_confirmation':
            name = str(result.get('name') or '')
            return (
                f"技能「{name}」缺少许可证声明，未自动安装。"
                '如确认仅本地自用，请在设置页确认后安装；不会补写作者许可。'
                f" 详情：{result.get('message') or ''}"
            ), 'completed'
        if decision == 'plugin_required':
            plugin = result.get('plugin_install') or {}
            scripts = result.get('scripts') or []
            files = '、'.join(str(item) for item in scripts if item)
            return (
                f"技能含脚本/可执行文件{f'（{files}）' if files else ''}，未自动安装。"
                f" 请按插件路径处理后，在{plugin.get('settings') or '系统设置 → 插件与技能'}"
                '确认安装；技能不会自动执行脚本。'
            ), 'completed'
        if decision == 'needs_transform':
            changes = result.get('changes') or []
            notes = '；'.join(
                f"{item.get('field')}（{item.get('note') or '已补'}）"
                for item in changes
                if isinstance(item, dict)
            )
            return (
                f"技能「{result.get('name') or ''}」缺少 description，已生成改造预览"
                f"{'：' + notes if notes else ''}；尚未安装。"
                ' 请到 系统设置 → 插件与技能 查看改动并确认后安装。'
            ), 'completed'
        if decision == 'no_transform_needed':
            return '这份技能格式已符合标准，无需改造；可直接安装。', 'completed'
        return str(result.get('message') or '技能安装未完成。'), 'completed'

    async def _stream_install(
        self,
        execution: ExecutionContext,
        conversation: dict[str, Any],
        text: str,
    ) -> AsyncIterator[dict[str, Any]]:
        """标准纯文本技能在自动安装开启时直接装，其余分支给出可操作说明。"""

        started = time.monotonic()
        url = self._install_url_from_text(text)
        result: dict[str, Any] | None = None
        error: SkillInstallError | None = None
        if not url:
            error = SkillInstallError('消息里没有找到技能包链接', 'invalid_url')
        else:
            try:
                result = await get_installer(self.ap).auto_install_url(
                    url, actor='chat-assistant'
                )
            except SkillInstallError as exc:
                error = exc
            except Exception as exc:  # noqa: BLE001 - 直接分支不能把 SSE 流打断
                error = SkillInstallError(
                    f'自动安装失败：{type(exc).__name__}', 'install_failed'
                )
        reply, status = self._install_reply(result or {}, error)
        await self.conversations.append_message(
            execution.workspace_uuid,
            conversation['uuid'],
            role='user',
            content=text,
            metadata={'source': 'skill_install'},
        )
        await self.conversations.append_message(
            execution.workspace_uuid,
            conversation['uuid'],
            role='assistant',
            content=reply,
            metadata={
                'source': 'skill_install',
                'decision': (result or {}).get('decision') or 'error',
                'code': (error.code if error is not None else ''),
            },
        )
        yield _event('text_delta', text=reply)
        yield _event(
            'run_end',
            run_id='',
            status=status,
            reason='',
            steps=1,
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )

    async def _stream_chat(
        self,
        execution: ExecutionContext,
        conversation: dict[str, Any],
        text: str,
        attachments: list[dict[str, Any]],
        skill: str = '',
    ) -> AsyncIterator[dict[str, Any]]:
        runner = self.chat_runner
        if runner is None:
            yield _event('error', message='对话运行器未配置', code='chat_runner_missing')
            yield _event('run_end', run_id='', status='error', reason='chat_runner_missing', steps=0, elapsed_ms=0)
            return
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()

        async def on_result(frame: dict[str, Any]) -> None:
            await queue.put(('frame', frame))

        async def run() -> None:
            try:
                agent_uuid = conversation.get('agent_uuid') or await self.ensure_default_chat_agent()
                skill_context = await self._skill_context(text, explicit=skill)
                material_block = ''
                try:
                    from kb_core import materials as kb_materials

                    material_sid = str(conversation.get('material_sid') or conversation['uuid'])
                    material_block = await asyncio.to_thread(kb_materials.context_block, material_sid)
                except Exception as exc:  # noqa: BLE001 - 资料上下文失败不阻断对话
                    logger.warning('读取会话资料上下文失败：%s', exc)
                prompt_extra = '\n\n'.join(
                    part
                    for part in (
                        str(skill_context.get('text') or '').strip(),
                        material_block,
                        self._attachment_notice(attachments),
                    )
                    if part
                )
                request = {
                    'context': await self._request_context(workspace_uuid=execution.workspace_uuid),
                    'agent_uuid': agent_uuid,
                    'text': text,
                    'conversation': conversation,
                    'attachments': attachments,
                    'model_uuid': str(conversation.get('model_uuid') or ''),
                    'prompt_extra': prompt_extra,
                    'skill_catalog': skill_context.get('catalog') or None,
                }
                result = await runner(request, on_result)
            except asyncio.CancelledError:
                current = asyncio.current_task()
                if current is not None and current.cancelling():
                    raise
                await queue.put(('exception', ProductChatError('对话运行被取消')))
            except Exception as exc:  # noqa: BLE001 - converted to an SSE error below
                await queue.put(('exception', exc))
            else:
                await queue.put(('result', result or {}))
            finally:
                await queue.put(('done', None))

        task = asyncio.create_task(run())
        state = _ChatStreamState()
        started = time.monotonic()
        try:
            while True:
                kind, payload = await queue.get()
                if kind == 'done':
                    break
                if kind == 'exception':
                    if not state.ended:
                        yield _event('error', message=str(payload)[:500], code='exception')
                        yield _event(
                            'run_end',
                            run_id=state.run_id,
                            status='error',
                            reason='exception',
                            steps=0,
                            elapsed_ms=int((time.monotonic() - started) * 1000),
                        )
                        state.ended = True
                    continue
                if kind == 'result':
                    payload = payload if isinstance(payload, dict) else {}
                    final = str(payload.get('final_text') or '')
                    if final.strip() and not state.ended:
                        delta = append_snapshot(state.text, final)
                        if delta:
                            state.text += delta
                            state.deltas += 1
                            yield _event('text_delta', text=delta)
                    if not state.ended:
                        raw_files = payload.get('host_tool_files')
                        files = raw_files if isinstance(raw_files, list) else []
                        for item in files:
                            if not isinstance(item, dict):
                                continue
                            path = str(item.get('path') or '')
                            if not path or path in state.file_paths:
                                continue
                            state.file_paths.add(path)
                            name = str(item.get('name') or Path(path).name)
                            kind = str(item.get('kind') or '') or Path(path).suffix.lstrip('.').lower()
                            event: dict[str, Any] = {
                                'path': path,
                                'name': name,
                                'kind': kind,
                            }
                            if item.get('artifact_id'):
                                event['artifact_id'] = str(item['artifact_id'])
                            yield _event('file', **event)
                        usage = state.usage
                        if usage is None and isinstance(payload.get('usage'), dict):
                            usage = payload['usage']
                        if usage:
                            yield _event('usage', **_usage_fields(usage))
                        yield _event(
                            'run_end',
                            run_id=state.run_id,
                            status='completed',
                            reason='',
                            steps=0,
                            elapsed_ms=int((time.monotonic() - started) * 1000),
                        )
                        state.ended = True
                    continue
                if not isinstance(payload, dict):
                    continue
                for event in self.map_chat_frame(payload, state, conversation['uuid']):
                    yield event
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass

    def map_chat_frame(
        self,
        frame: dict[str, Any],
        state: _ChatStreamState,
        session_id: str,
    ) -> list[dict[str, Any]]:
        """Map one Runner protocol frame to old frontend SSE events."""

        result: list[dict[str, Any]] = []
        frame_type = str(frame.get('type') or '')
        data = frame.get('data') if isinstance(frame.get('data'), dict) else {}
        frame_run_id = str(frame.get('run_id') or '')
        if frame_run_id and not state.run_id:
            state.run_id = frame_run_id
        if state.run_id and not state.run_started:
            state.run_started = True
            result.append(_event('run_start', run_id=state.run_id, session_id=session_id, model=None))

        if frame_type == 'message.delta':
            text = chunk_text(data.get('chunk'))
            if text:
                state.last_snapshot = text
                delta = append_snapshot(state.text, text)
                if delta:
                    state.deltas += 1
                    state.text += delta
                    result.append(_event('text_delta', text=delta))
        elif frame_type == 'message.completed':
            message = data.get('message')
            final = message_text(message)
            if final.strip():
                state.final_text = final
                delta = append_snapshot(state.text, final)
                if delta:
                    state.deltas += 1
                    state.text += delta
                    result.append(_event('text_delta', text=delta))
        elif frame_type == 'tool.call.started':
            name = str(data.get('tool_name') or data.get('name') or '')
            call_id = str(data.get('tool_call_id') or data.get('id') or '')
            if call_id:
                state.tool_names[call_id] = name
            result.append(
                _event(
                    'tool_call',
                    id=call_id,
                    name=name,
                    name_label=TOOL_LABELS.get(name, ''),
                    args=data.get('parameters') if isinstance(data.get('parameters'), dict) else {},
                )
            )
        elif frame_type == 'tool.call.completed':
            call_id = str(data.get('tool_call_id') or data.get('id') or '')
            name = str(data.get('tool_name') or state.tool_names.get(call_id) or '')
            error = data.get('error')
            result.append(
                _event(
                    'tool_result',
                    id=call_id,
                    name=name,
                    name_label=TOOL_LABELS.get(name, ''),
                    status='error' if error else 'ok',
                    status_label='失败' if error else '成功',
                    preview=tool_preview(data.get('result'), error),
                    elapsed_ms=0,
                )
            )
        elif frame_type == 'run.progress':
            message = str(data.get('message') or data.get('stage') or '').strip()
            if message:
                result.append(_event('progress', text=message, tool=''))
        elif frame_type == 'run.completed':
            usage = frame.get('usage')
            if isinstance(usage, dict) and usage:
                state.usage = usage
            message = message_text(data.get('message'))
            if message.strip():
                state.final_text = message
                delta = append_snapshot(state.text, message)
                if delta:
                    state.deltas += 1
                    state.text += delta
                    result.append(_event('text_delta', text=delta))
            state.frame_completed = True
        elif frame_type == 'run.failed':
            message = str(data.get('error') or '运行失败')
            result.append(_event('error', message=message, code=str(data.get('code') or 'runner_error')))
            result.append(
                _event(
                    'run_end',
                    run_id=state.run_id,
                    status='error',
                    reason=str(data.get('code') or 'runner_error'),
                    steps=0,
                    elapsed_ms=0,
                )
            )
            state.ended = True
        elif frame_type == 'run.cancelled':
            if not state.ended:
                result.append(
                    _event(
                        'run_end',
                        run_id=state.run_id,
                        status='cancelled',
                        reason=str(data.get('reason') or 'cancelled'),
                        steps=0,
                        elapsed_ms=0,
                    )
                )
                state.ended = True
        return result

    async def _stream_writing(
        self,
        execution: ExecutionContext,
        conversation: dict[str, Any],
        text: str,
        attachments: list[dict[str, Any]],
        *,
        profile: str = '',
        materials: list[dict[str, Any]] | None = None,
        writing_model_uuid: str = '',
        retrieval: bool = True,
        skill: str = '',
        prep: dict[str, Any] | None = None,
        append_user: bool = True,
        run_id: str = '',
    ) -> AsyncIterator[dict[str, Any]]:
        runner = self.writing_runner
        if runner is None:
            yield _event('error', message='默认写作流程尚未接入（第 8 步），本次没有成稿', code='writing_not_ready')
            yield _event(
                'run_end', run_id='', status='error', reason='writing_not_ready', steps=0, elapsed_ms=0
            )
            return
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()

        async def emit(event: dict[str, Any]) -> None:
            await queue.put(('event', event))

        # 22F：先把流水线写入会话，刷新后仍能恢复「当前步/完成态」。
        fresh = await self.conversations.get(execution.workspace_uuid, conversation['uuid'])
        if fresh is not None:
            conversation = fresh
        task, _task_row = task_from_prep(prep or {})
        quick = task == 'write' and str((prep or {}).get('mode') or '') == 'quick'
        fast = task == 'write' and (
            is_fast_profile(profile)
            or is_fast_profile(str((prep or {}).get('profile_id') or ''))
            or quick
        )
        # S-533：每次写作运行有自己的 run_id；begin/事件/完成回写都带它。
        # pipeline 状态里保存当前 run_id，旧流（甚至缺 run_id 的旧格式事件）
        # 在统一 meta 写入边界处被忽略，不能改当前 run 的进度、轮次或交付物。
        # S-513：确认流程把 prep.confirm 生成的本次 run_id 传进来，使状态、pipeline、
        # finish 共用同一个 run；直接写作（非确认流程）仍按原样生成新 id。
        pipeline_run_id = str(run_id or uuid.uuid4().hex)
        pipeline = await self._update_pipeline(
            conversation['uuid'],
            lambda current: begin_writing(
                current, fast=fast, quick=quick, task=task, run_id=pipeline_run_id
            ),
        )
        yield _event('pipeline', pipeline=pipeline)

        started = time.monotonic()
        if append_user:
            await self.conversations.append_message(
                execution.workspace_uuid,
                conversation['uuid'],
                role='user',
                content=text,
                attachment_refs=attachments,
                metadata={'source': 'writing'},
            )
        assistant_text = ''

        async def run() -> None:
            nonlocal assistant_text
            try:
                writing_materials = list(materials or [])
                try:
                    from kb_core import materials as kb_materials

                    material_sid = str(
                        conversation.get('material_sid') or conversation['uuid']
                    )
                    session_block = await asyncio.to_thread(
                        kb_materials.context_block, material_sid
                    )
                    if session_block.strip():
                        writing_materials.append(
                            {
                                'title': '本会话资料区',
                                'source': '用户在本会话提供的资料',
                                'text': session_block,
                            }
                        )
                except Exception as exc:  # noqa: BLE001 - 资料读取失败不阻断写作
                    logger.warning('读取写作会话资料失败：%s', exc)
                if prep and self.prep is not None:
                    writing_materials.extend(self.prep.evidence_materials(prep))
                # S-720：轻量通道没有证据官；用户本次诉求本身就是依据，
                # 不能因为没有外部材料停在“无素材/不生成定稿”。
                if (
                    prep
                    and str(prep.get('mode') or '') == 'quick'
                    and not writing_materials
                ):
                    writing_materials.append(
                        {
                            'title': '用户本次需求',
                            'source': '用户输入',
                            'text': str(text or ''),
                        }
                    )
                result = await runner(
                    {
                        'context': await self._request_context(workspace_uuid=execution.workspace_uuid),
                        'conversation': conversation,
                        'text': text,
                        'attachments': attachments,
                        'profile': profile,
                        'materials': writing_materials,
                        'writing_model_uuid': writing_model_uuid,
                        'retrieval': retrieval,
                        'skill': skill,
                        'prep': prep or {},
                    },
                    emit,
                )
                assistant_text = str((result or {}).get('final_text') or '')
                await queue.put(('result', result or {}))
            except asyncio.CancelledError:
                current = asyncio.current_task()
                if current is not None and current.cancelling():
                    raise
                await queue.put(('exception', ProductChatError('写作运行被取消')))
            except Exception as exc:  # noqa: BLE001
                await queue.put(('exception', exc))
            finally:
                await queue.put(('done', None))

        task = asyncio.create_task(run())
        self._active_writing[conversation['uuid']] = (pipeline_run_id, task)
        final_text = ''
        text_emitted = False
        file_paths: set[str] = set()
        captured_files: list[dict[str, Any]] = []
        try:
            while True:
                kind, payload = await queue.get()
                if kind == 'done':
                    if task.cancelled():
                        # S-513：运行中被显式取消：给前端一个明确的结束事件。
                        yield _event(
                            'run_end',
                            run_id=pipeline_run_id,
                            status='cancelled',
                            reason='cancelled',
                            steps=0,
                            elapsed_ms=int((time.monotonic() - started) * 1000),
                        )
                    break
                if kind == 'event' and isinstance(payload, dict):
                    if payload.get('type') == 'text':
                        final_text = str(payload.get('text') or '')
                        text_emitted = True
                    elif payload.get('type') == 'role_progress':
                        payload = {**payload, 'run_id': pipeline_run_id}
                        changed_box = {'value': False}

                        def _apply_writing(cur, _payload=payload, _box=changed_box):
                            result, changed = apply_writing_event(cur, _payload)
                            _box['value'] = changed
                            return result

                        pipeline = await self._update_pipeline(
                            conversation['uuid'],
                            _apply_writing,
                            run_id=pipeline_run_id,
                        )
                        if changed_box['value']:
                            yield _event('pipeline', pipeline=pipeline)
                    elif payload.get('type') == 'file':
                        path = str(payload.get('path') or '')
                        if path:
                            file_paths.add(path)
                        captured_files.append(dict(payload))
                    yield payload
                elif kind == 'result':
                    result = payload if isinstance(payload, dict) else {}
                    final_text = str(result.get('final_text') or final_text)

                    def _superseded_end() -> dict[str, Any]:
                        # S-513 / W-53：旧 run 只收到取消结束事件，不声明完成。
                        return _event(
                            'run_end',
                            run_id=pipeline_run_id,
                            status='cancelled',
                            reason='superseded',
                            steps=0,
                            elapsed_ms=int((time.monotonic() - started) * 1000),
                        )

                    def _run_is_current_in_meta(meta: Any) -> bool:
                        # W-53 / S-562：以会话最新 meta 复核当前 run。pipeline 的
                        # run_id 已切到新 run 时，旧流（含直接写作）不再写
                        # pipeline、不追加迟到助手消息、不写交付物。
                        conv = {'meta': meta if isinstance(meta, dict) else None}
                        fresh_pipeline = self._pipeline_for(conv) or {}
                        if str(fresh_pipeline.get('run_id') or '') != pipeline_run_id:
                            return False
                        if prep is not None and self.prep is not None:
                            current_prep = self.prep.get_state(conv)
                            if not isinstance(current_prep, dict):
                                return False
                            current_run_id = str(current_prep.get('run_id') or '')
                            if str(current_prep.get('status') or '') != 'writing':
                                return False
                            if current_run_id and current_run_id != pipeline_run_id:
                                return False
                        return True

                    async def _result_run_is_current() -> bool:
                        fresh_conv = await self.conversations.get(
                            execution.workspace_uuid, conversation['uuid']
                        )
                        if fresh_conv is None:
                            return False
                        return _run_is_current_in_meta(fresh_conv.get('meta'))

                    if not await _result_run_is_current():
                        # S-513 / W-53：已取消/超时恢复/被新确认取代的旧 run 不再写
                        # pipeline、对话正文或交付物；旧流只收到取消结束事件。
                        yield _superseded_end()
                        continue
                    result_files = result.get('files') if isinstance(result.get('files'), list) else []
                    for item in result_files:
                        if isinstance(item, dict):
                            path = str(item.get('path') or '')
                            if path and path in file_paths:
                                continue
                            if path:
                                file_paths.add(path)
                            captured_files.append(dict(item))
                            yield _event(
                                'file',
                                path=path,
                                name=str(item.get('name') or ''),
                                kind=str(item.get('kind') or ''),
                            )
                    if final_text and not assistant_text:
                        assistant_text = final_text
                    if final_text and not text_emitted:
                        yield _event('text', text=final_text)
                        text_emitted = True
                    result_run_id = str(result.get('run_id') or '')
                    if result.get('usage'):
                        yield _event('usage', **_usage_fields(result.get('usage')))
                    deliverables = result.get('deliverables')
                    output_rows = outputs_from_deliverables(deliverables)
                    if not output_rows:
                        output_rows = [
                            {
                                'key': '',
                                'label': '',
                                'name': str(item.get('name') or ''),
                                'kind': str(item.get('kind') or '').lower(),
                                'artifact_id': str(item.get('artifact_id') or ''),
                                'path': str(item.get('path') or ''),
                            }
                            for item in captured_files
                        ]
                    outcome = str(result.get('outcome') or 'completed').strip().lower()
                    if outcome in ('', 'completed', 'success', 'ok'):
                        run_status = 'completed'
                    elif outcome in ('error', 'cancelled', 'canceled'):
                        run_status = 'error'
                    else:
                        run_status = 'failed'

                    def _finish_writing(
                        cur,
                        _rows=output_rows,
                        _case=str(result.get('case_id') or ''),
                        _outcome=outcome,
                    ):
                        p = set_outputs(
                            cur,
                            _rows,
                            case_id=_case,
                            run_id=pipeline_run_id,
                        )
                        return apply_run_end(p, _outcome, run_id=pipeline_run_id)

                    pipeline = await self._update_pipeline(
                        conversation['uuid'],
                        _finish_writing,
                        run_id=pipeline_run_id,
                    )
                    if str((pipeline or {}).get('run_id') or '') != pipeline_run_id:
                        # W-53 / S-562：更新被 run_id 守卫拒绝（当前已是新 run），
                        # 不把新 run 的 pipeline 当成本流结果发出，也不追加消息。
                        yield _superseded_end()
                        continue
                    if final_text:
                        if not await _result_run_is_current():
                            # W-53 / S-562：追加前再复核一次，快速失败。
                            yield _superseded_end()
                            continue
                        appended = await self.conversations.append_message(
                            execution.workspace_uuid,
                            conversation['uuid'],
                            role='assistant',
                            content=final_text,
                            run_id=result_run_id or None,
                            metadata={'source': 'writing'},
                            guard=_run_is_current_in_meta,
                        )
                        if appended is False:
                            # W-53 / S-562 第 3 条：复核后、追加前新 run 抢占了
                            # 会话，会话层 guard 拒绝写入；旧流不补发 pipeline
                            # 事件、不追加助手消息，只回取消结束。
                            yield _superseded_end()
                            continue
                    yield _event('pipeline', pipeline=pipeline)
                    yield _event(
                        'run_end',
                        run_id=result_run_id,
                        status=run_status,
                        reason='' if run_status == 'completed' else outcome,
                        steps=int(result.get('steps') or 0),
                        elapsed_ms=int((time.monotonic() - started) * 1000),
                    )
                elif kind == 'exception':
                    pipeline = await self._update_pipeline(
                        conversation['uuid'],
                        lambda cur: apply_run_end(cur, 'failed', run_id=pipeline_run_id),
                        run_id=pipeline_run_id,
                    )
                    yield _event('pipeline', pipeline=pipeline)
                    error_event = {'message': str(payload)[:500], 'code': 'exception'}
                    readiness = getattr(payload, 'readiness', None)
                    if isinstance(readiness, dict):
                        error_event['code'] = 'writing_readiness'
                        error_event['readiness'] = readiness
                    yield _event('error', **error_event)
                    yield _event(
                        'run_end',
                        run_id='',
                        status='error',
                        reason='exception',
                        steps=0,
                        elapsed_ms=int((time.monotonic() - started) * 1000),
                    )
        finally:
            entry = self._active_writing.get(conversation['uuid'])
            if entry is not None and entry[1] is task:
                self._active_writing.pop(conversation['uuid'], None)
            if not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass

    async def _skill_prompt(self, text: str) -> str:
        if self.skill_provider is None:
            return ''
        try:
            return str(await self.skill_provider(text) or '')
        except Exception as exc:  # noqa: BLE001 - skill injection must not break chat
            logger.warning('自动 Skill 注入失败：%s', exc)
            return ''

    async def _skill_context(self, text: str, *, explicit: str = '') -> dict[str, Any]:
        """返回本轮注入文本和冻结快照；自定义 provider 仍兼容旧的字符串接口。"""
        if self.skill_provider is not None:
            return {'text': await self._skill_prompt(text), 'catalog': None}
        if getattr(self.ap, 'skill_repository', None) is None:
            return {'text': '', 'catalog': None}
        try:
            return await self.skill_preloader.prepare(text, explicit=explicit)
        except Exception as exc:  # noqa: BLE001 - Skill 注入失败不阻断对话
            logger.warning('自动 Skill 注入失败：%s', exc)
            return {'text': '', 'catalog': None}

    async def _default_chat_runner(
        self,
        request_data: dict[str, Any],
        on_result: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> dict[str, Any]:
        attachments = request_data.get('attachments') or []
        artifact_ids = [
            str(item.get('agent_artifact_id') or (
                '' if item.get('product_artifact_only') else item.get('artifact_id') or ''
            ))
            for item in attachments
            if isinstance(item, dict)
        ]
        artifact_ids = [value for value in artifact_ids if value]
        payload: dict[str, Any] = {
            'text': request_data['text'],
            'conversation_id': request_data['conversation']['uuid'],
            'event_type': 'message.received',
            # Web 对话的最终文本直接显示在页面；不暴露模拟平台发送工具，
            # 否则模型可能把正文放进 event_reply 而只在最终回复里写摘要。
            'mock': {'unsupported_apis': ['send_message']},
        }
        if artifact_ids:
            payload['artifact_ids'] = artifact_ids
        extra: dict[str, Any] = {'prompt_extra': request_data.get('prompt_extra') or ''}
        if request_data.get('model_uuid'):
            extra['model_uuid'] = str(request_data['model_uuid'])
        if request_data.get('skill_catalog'):
            extra['skill_catalog'] = request_data['skill_catalog']
        try:
            return await self.ap.agent_service.debug_agent(
                request_data['context'],
                request_data['agent_uuid'],
                payload,
                on_result=on_result,
                **extra,
            )
        except TypeError as exc:
            message = str(exc)
            if 'skill_catalog' in message:
                extra.pop('skill_catalog', None)
                return await self.ap.agent_service.debug_agent(
                    request_data['context'],
                    request_data['agent_uuid'],
                    payload,
                    on_result=on_result,
                    **extra,
                )
            if 'prompt_extra' not in message:
                raise
            return await self.ap.agent_service.debug_agent(
                request_data['context'],
                request_data['agent_uuid'],
                payload,
                on_result=on_result,
            )

    # ------------------------------------------------------------------ HTTP
    def register_routes(self, app) -> None:
        if self._routes_registered or 'product_web_chat_routes' in app.extensions:
            return
        app.extensions['product_web_chat_routes'] = True
        self._routes_registered = True

        @app.post('/api/chat/session')
        async def chat_session():
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return jsonify({'ok': False, 'error': '请求体必须是对象'}), 400
            try:
                session = await self.create_session(
                    session_id=str(body.get('session_id') or '').strip() or None,
                    kind=str(body.get('kind') or 'chat'),
                    source=str(body.get('source') or 'web'),
                    title=str(body.get('title') or ''),
                    agent_uuid=str(body.get('agent_uuid') or '').strip() or None,
                )
            except ProductConversationError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 400
            return jsonify({'ok': True, 'session': session})

        @app.get('/api/chat/sessions')
        async def chat_sessions():
            try:
                limit = int(request.args.get('limit', 30))
            except (TypeError, ValueError):
                limit = 30
            sessions = await self.list_sessions(
                source=(request.args.get('channel') or request.args.get('source') or '').strip() or None,
                kind=(request.args.get('kind') or '').strip() or None,
                limit=limit,
            )
            return jsonify({'ok': True, 'sessions': sessions})

        @app.get('/api/chat/history')
        async def chat_history():
            session_id = str(request.args.get('session_id') or '').strip()
            if not session_id:
                return jsonify({'ok': False, 'error': '缺少 session_id'}), 400
            try:
                payload = await self.history(session_id)
            except ProductConversationError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 404
            return jsonify({'ok': True, **payload})

        @app.get('/api/chat/prep/route/options')
        async def chat_prep_route_options():
            session_id = str(request.args.get('session_id') or '').strip()
            if session_id:
                execution = await self._execution_context()
                conversation = await self.conversations.get(execution.workspace_uuid, session_id)
                if conversation is None:
                    return jsonify({'ok': False, 'error': '会话不存在'}), 404
            route_service = getattr(self, 'route', None)
            if route_service is None or not callable(getattr(route_service, 'options', None)):
                return jsonify({'ok': False, 'error': '技能路由服务尚未初始化'}), 503
            try:
                rows = await route_service.options()
            except Exception as exc:  # noqa: BLE001
                logger.exception('读取确认前可选技能失败')
                return jsonify({'ok': False, 'error': f'读取技能目录失败：{str(exc)[:200]}'}), 500
            return jsonify({'ok': True, 'options': rows})

        @app.post('/api/chat/prep/route')
        async def chat_prep_route():
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return jsonify({'ok': False, 'error': '请求体必须是对象'}), 400
            session_id = str(body.get('session_id') or '').strip()
            skills = body.get('skills')
            if not session_id:
                return jsonify({'ok': False, 'error': '缺少 session_id'}), 400
            if not isinstance(skills, list):
                return jsonify({'ok': False, 'error': 'skills 必须是数组'}), 400
            try:
                state = await self.prep.adjust_route({'uuid': session_id}, skills)
            except ProductWritingPrepError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 400
            except Exception as exc:  # noqa: BLE001
                logger.exception('确认前调整技能失败')
                return jsonify({'ok': False, 'error': f'调整技能失败：{str(exc)[:200]}'}), 500
            return jsonify({'ok': True, 'prep': self.prep.view(state)})

        @app.post('/api/chat/prep/switch')
        async def chat_prep_switch():
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return jsonify({'ok': False, 'error': '请求体必须是对象'}), 400
            session_id = str(body.get('session_id') or '').strip()
            skills = body.get('skills')
            if not session_id:
                return jsonify({'ok': False, 'error': '缺少 session_id'}), 400
            if not isinstance(skills, list):
                return jsonify({'ok': False, 'error': 'skills 必须是数组'}), 400
            try:
                state = await self.prep.request_switch({'uuid': session_id}, skills)
            except ProductWritingPrepError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 400
            except Exception as exc:  # noqa: BLE001
                logger.exception('请求技能切换失败')
                return jsonify({'ok': False, 'error': f'请求技能切换失败：{str(exc)[:200]}'}), 500
            return jsonify({'ok': True, 'prep': self.prep.view(state)})

        @app.post('/api/chat/prep/switch/decide')
        async def chat_prep_switch_decide():
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return jsonify({'ok': False, 'error': '请求体必须是对象'}), 400
            session_id = str(body.get('session_id') or '').strip()
            action = str(body.get('action') or '').strip().lower()
            if not session_id:
                return jsonify({'ok': False, 'error': '缺少 session_id'}), 400
            if action not in ('rewrite', 'keep', 'cancel'):
                return jsonify({'ok': False, 'error': 'action 只能是 rewrite / keep / cancel'}), 400
            try:
                state = await self.prep.decide_switch({'uuid': session_id}, action)
            except ProductWritingPrepError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 400
            except Exception as exc:  # noqa: BLE001
                logger.exception('确认技能切换失败')
                return jsonify({'ok': False, 'error': f'确认技能切换失败：{str(exc)[:200]}'}), 500
            return jsonify(
                {
                    'ok': True,
                    'prep': self.prep.view(state),
                    'start': action in ('rewrite', 'keep'),
                }
            )

        @app.post('/api/chat/prep/cancel')
        async def chat_prep_cancel():
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return jsonify({'ok': False, 'error': '请求体必须是对象'}), 400
            session_id = str(body.get('session_id') or '').strip()
            if not session_id:
                return jsonify({'ok': False, 'error': '缺少 session_id'}), 400
            try:
                state = await self.cancel_writing(session_id)
            except ProductWritingPrepError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 400
            except Exception as exc:  # noqa: BLE001
                logger.exception('取消写作失败')
                return jsonify({'ok': False, 'error': f'取消写作失败：{str(exc)[:200]}'}), 500
            return jsonify({'ok': True, 'prep': self.prep.view(state)})

        @app.post('/api/chat/upload')
        async def chat_upload():
            try:
                files = await request.files
                form = await request.form
            except Exception:  # noqa: BLE001
                return jsonify({'ok': False, 'error': '上传表单无法解析'}), 400
            upload = files.get('file') or files.get('files')
            if upload is None or not getattr(upload, 'filename', ''):
                return jsonify({'ok': False, 'error': '没有文件'}), 400
            try:
                data = await asyncio.to_thread(upload.stream.read)
            except Exception:  # noqa: BLE001
                return jsonify({'ok': False, 'error': '读取上传文件失败'}), 400
            try:
                result = await self.upload_attachment(
                    session_id=str(form.get('session_id') or '').strip() or None,
                    filename=str(upload.filename or ''),
                    data=data,
                    mime_type=str(getattr(upload, 'mimetype', '') or ''),
                )
            except ProductConversationError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 400
            except ProductChatError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 400
            except Exception as exc:  # noqa: BLE001
                logger.exception('上传文件失败')
                return jsonify({'ok': False, 'error': f'上传失败：{str(exc)[:200]}'}), 500
            return jsonify({'ok': True, **result})

        @app.get('/api/chat/file')
        async def chat_file():
            artifact_id = str(
                request.args.get('artifact_id') or request.args.get('id') or ''
            ).strip()
            service = self.file_service()
            record = None
            if not artifact_id:
                path = str(request.args.get('path') or '').strip()
                if not path:
                    return jsonify({'ok': False, 'error': '缺少 artifact_id'}), 400
                record = service.find_by_path(path)
                if record is None:
                    return jsonify({'ok': False, 'error': '文件不允许下载'}), 404
                artifact_id = str(record.get('artifact_id') or '')
            try:
                record, data = service.read_bytes(artifact_id)
            except ProductFileError:
                # 兼容 Agent 输入附件（transcript 里的 ref）：同一内容在
                # LangBot ArtifactService 中时也可按同一 artifact_id 下载。
                artifact_service = getattr(self.ap, 'artifact_service', None)
                if artifact_service is None:
                    return jsonify({'ok': False, 'error': '文件不存在'}), 404
                try:
                    context = await self._request_context()
                    result = await artifact_service.read(context, artifact_id)
                except Exception:  # noqa: BLE001
                    return jsonify({'ok': False, 'error': '文件不存在'}), 404
                metadata = result.get('metadata') or {}
                record = {
                    'name': metadata.get('name') or 'file',
                    'mime_type': metadata.get('mime_type') or 'application/octet-stream',
                }
                data = result.get('content') or b''
            name = str(record.get('name') or 'file')
            ascii_name = ''.join(ch if ch.isascii() and ch not in '"\\\r\n' else '_' for ch in name) or 'file'
            disposition = (
                f'attachment; filename="{ascii_name}"; '
                f"filename*=UTF-8''{quote(name, safe='')}"
            )
            return Response(
                data,
                mimetype=str(record.get('mime_type') or 'application/octet-stream'),
                headers={'Content-Disposition': disposition},
            )

        @app.post('/api/chat/stream')
        async def chat_stream():
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return jsonify({'ok': False, 'error': '请求体必须是对象'}), 400
            try:
                client_msg_id = clean_client_msg_id(body.get('client_msg_id'))
            except ValueError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 400
            text = str(body.get('text') or '').strip()
            prep_action = str(body.get('prep_action') or '').strip()
            if not text and prep_action != 'confirm':
                return jsonify({'ok': False, 'error': '消息不能为空'}), 400
            if not text:
                text = '确认并开始写作'
            if len(text) > MAX_TEXT_LENGTH:
                return jsonify({'ok': False, 'error': f'消息过长（最多 {MAX_TEXT_LENGTH} 字）'}), 400
            attachments = body.get('attachments')
            if not isinstance(attachments, list):
                attachments = []
            materials = body.get('materials')
            if not isinstance(materials, list):
                materials = []
            retrieval = body.get('retrieval')
            try:
                retrieval = True if retrieval is None else coerce_bool(
                    retrieval, field='retrieval'
                )
            except ValueError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 400
            model_uuid = None
            if 'model_uuid' in body:
                model_uuid = str(body.get('model_uuid') or '').strip()
            skill = str(body.get('skill') or '').strip()[:64]
            manual_skills: list[str] | None = None
            if 'skills' in body:
                raw_skills = body.get('skills')
                if not isinstance(raw_skills, list):
                    return jsonify({'ok': False, 'error': 'skills 必须是数组'}), 400
                manual_skills = []
                for value in raw_skills:
                    if not isinstance(value, str):
                        return jsonify({'ok': False, 'error': 'skills 每一项必须是技能 id 字符串'}), 400
                    skill_id = value.strip()[:64]
                    if skill_id and skill_id not in manual_skills:
                        manual_skills.append(skill_id)
                if len(manual_skills) > 8:
                    return jsonify({'ok': False, 'error': '一次最多指定 8 个技能包'}), 400
                if manual_skills:
                    route_service = getattr(self, 'route', None)
                    validator = getattr(route_service, 'validate_explicit', None)
                    if callable(validator):
                        try:
                            problems = await validator(manual_skills)
                        except Exception as exc:  # noqa: BLE001 - 校验失败不能静默忽略
                            logger.exception('校验请求技能选择失败')
                            return jsonify(
                                {'ok': False, 'error': f'校验技能选择失败：{str(exc)[:300]}'}
                            ), 503
                        if problems:
                            return jsonify({'ok': False, 'error': '；'.join(problems)[:500]}), 400

            if prep_action != 'confirm':
                session_value = str(body.get('session_id') or '').strip()
                if session_value:
                    execution = await self._execution_context()
                    conversation = await self.conversations.get(
                        execution.workspace_uuid, session_value
                    )
                    prep_state = (
                        self.prep.get_state(conversation) if self.prep is not None else None
                    )
                    guard_route = self.router.classify(text, attachments)
                    replay_ok = False
                    if prep_state and self.prep is not None and client_msg_id:
                        record = self.prep.client_message_record(prep_state, client_msg_id)
                        if record is not None:
                            fingerprint = client_msg_fingerprint(
                                text=text,
                                skills=manual_skills,
                                skill=skill,
                                attachments=attachments,
                            )
                            if str(record.get('fingerprint') or '') != fingerprint:
                                return jsonify(
                                    {
                                        'ok': False,
                                        'error': CLIENT_MSG_CONFLICT_ERROR,
                                        'code': 'client_msg_conflict',
                                    }
                                ), 409
                            replay_ok = True
                    if (
                        prep_state
                        and self.prep is not None
                        and guard_route.get('kind') == 'writing'
                        and not replay_ok
                    ):
                        incoming = (
                            manual_skills
                            if manual_skills is not None
                            else ([skill] if skill else None)
                        )
                        code, message = self.prep.switch_guard(prep_state, incoming)
                        if code:
                            return jsonify({'ok': False, 'error': message, 'code': code}), 409

            async def generate():
                try:
                    events = self.stream_events(
                        text,
                        session_id=str(body.get('session_id') or '').strip() or None,
                        attachments=attachments,
                        source=str(body.get('source') or 'web'),
                        profile=str(body.get('profile') or ''),
                        materials=materials,
                        model_uuid=model_uuid,
                        writing_model_uuid=str(body.get('writing_model_uuid') or ''),
                        retrieval=retrieval,
                        skill=skill,
                        skills=manual_skills,
                        prep_action=prep_action,
                        client_msg_id=client_msg_id,
                    )
                    async for chunk in with_sse_heartbeat(events):
                        yield chunk
                except Exception as exc:  # noqa: BLE001
                    logger.exception('Web 对话流失败')
                    yield sse(_event('error', message=str(exc)[:500], code='exception'))
                    yield sse(
                        _event(
                            'run_end',
                            run_id='',
                            status='error',
                            reason='exception',
                            steps=0,
                            elapsed_ms=0,
                        )
                    )

            response = Response(generate(), mimetype='text/event-stream', headers=SSE_HEADERS)
            # Long-running Agent/Workflow streams must not be cut by Quart's
            # default 60-second whole-response timeout.
            response.timeout = None
            return response

        @app.get('/api/chat/models')
        async def chat_models_get():
            try:
                payload = await self.list_models(
                    session_id=str(request.args.get('session_id') or '').strip()
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning('读取模型列表失败：%s', exc)
                return jsonify({'ok': False, 'error': 'models_unavailable', 'message': '模型列表暂不可用'}), 503
            return jsonify({'ok': True, **payload})

        @app.post('/api/chat/models')
        async def chat_models_post():
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return jsonify({'ok': False, 'error': '请求体必须是对象'}), 400
            session_id = str(body.get('session_id') or '').strip()
            if not session_id:
                return jsonify({'ok': False, 'error': '缺少 session_id'}), 400
            try:
                session = await self.set_session_model(session_id, str(body.get('model_uuid') or ''))
            except ProductConversationError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 404
            except ProductChatError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 400
            except Exception as exc:  # noqa: BLE001
                logger.warning('保存会话模型失败：%s', exc)
                return jsonify({'ok': False, 'error': 'model_selection_failed', 'message': '会话模型保存失败'}), 500
            return jsonify({'ok': True, 'session': session})

        self.writing.register_routes(app)


__all__ = [
    'CHAT_AGENT_NAME',
    'CHAT_DEFAULT_TOOL_EXCLUDE',
    'ProductChatError',
    'ProductWebChatService',
    'chunk_text',
    'message_text',
    'sse',
    'tool_preview',
]
