from __future__ import annotations

import asyncio

from ...agent.runner import AgentRunOrchestrator, RunnerDefaultConfigService, RunnerRegistry
from ...alerts import service as alert_service_module
from ...api.application import ApplicationAPI
from ...api.http.authz import WorkspaceRequiredError
from ...api.http.context import ExecutionContext, PrincipalContext, PrincipalType
from ...api.http.controller import main as http_controller
from ...api.http.service import agent as agent_service
from ...api.http.service import apikey as apikey_service
from ...api.http.service import bot as bot_service
from ...api.http.service import maintenance as maintenance_service
from ...api.http.service import mcp as mcp_service
from ...api.http.service import model as model_service
from ...api.http.service import monitoring as monitoring_service
from ...api.http.service import pipeline as pipeline_service
from ...api.http.service import provider as provider_service
from ...api.http.service import schedule as schedule_service
from ...api.http.service import space as space_service
from ...api.http.service import skill as skill_service
from ...api.http.service import totp as totp_service
from ...api.http.service import user as user_service
from ...api.http.service import webhook as webhook_service
from ...api.http.service import workflow as workflow_service
from ...box import service as box_service
from ...cloud import bootstrap as cloud_bootstrap
from ...cloud import launch as cloud_launch_module
from ...cloud import support_admin as cloud_support_admin_module
from ...cloud.directory import directory_projection_limits_from_config
from ...cloud.directory_projection import DirectoryProjectionService
from ...cloud.entitlements import EntitlementResolver
from ...cloud.model_catalog import CloudModelCatalogSyncService
from ...command import cmdmgr
from ...discover import engine as discover_engine
from ...notification import email as email_notification_module
from ...operation_trace import service as operation_trace_service
from ...persistence import mgr as persistencemgr
from ...persistence.repositories.schedule import SchedulerRepository
from ...pipeline import aggregator as message_aggregator
from ...pipeline import controller, pipelinemgr, pool
from ...platform import botmgr as im_mgr
from ...platform.webhook_pusher import WebhookPusher
from ...plugin import connector as plugin_connector
from ...product import knowledge as product_knowledge
from ...provider.modelmgr import modelmgr as llm_model_mgr
from ...provider.session import sessionmgr as llm_session_mgr
from ...provider.tools import toolmgr as llm_tool_mgr
from ...schedule.engine import SchedulerEngine
from ...skill import manager as skill_mgr
from ...skill import repository as skill_repository
from ...survey import manager as survey_module
from ...storage import mgr as storagemgr
from ...telemetry import telemetry as telemetry_module
from ...utils import constants, logcache, proxy, version
from ...workspace import collaboration as workspace_collaboration_module
from ...workspace import invitation_delivery as invitation_delivery_module
from ...workspace import service as workspace_service_module
from .. import app, entities as core_entities, stage, taskmgr


@stage.stage_class('BuildAppStage')
class BuildAppStage(stage.BootingStage):
    """Build LangBot application"""

    async def run(self, ap: app.Application):
        """Build LangBot application"""
        timer = getattr(ap, 'startup_timer', None)

        def lap(name: str) -> None:
            if timer is not None:
                timer.lap(name)

        # 产品知识内核先于 LangBot 服务构造完成初始化：主核心是同进程用户，
        # ap.kb 提供检索/问答/统计的线程化入口；第 6 步原生 Runner 也复用这里。
        if getattr(ap, 'kb', None) is None:
            ap.kb = product_knowledge.build_knowledge_service()
            lap('product_knowledge')

        # A-07：恢复上游 Cloud/Space 部署解析；未安装闭源 bootstrap 时自动
        # 选择 OpenSourceDeployment（本地单工作区，与产品原有行为一致）。
        deployment = await cloud_bootstrap.resolve_deployment(
            instance_uuid=constants.instance_id,
            instance_config=ap.instance_config.data,
        )
        lap('resolve_deployment')
        ap.deployment = deployment
        ap.deployment_admission = cloud_bootstrap.DeploymentAdmissionGuard(
            constants.instance_id,
            deployment,
        )
        ap.manifest_refresh_service = (
            cloud_bootstrap.CloudManifestRefreshService(
                ap.deployment_admission,
                deployment.manifest_provider,
                ap.logger,
            )
            if deployment.multi_workspace_enabled
            else None
        )
        ap.entitlement_resolver = (
            EntitlementResolver(
                constants.instance_id,
                deployment.entitlement_provider,
                deployment_admission=ap.deployment_admission.require_active,
            )
            if deployment.multi_workspace_enabled
            else None
        )

        ap.task_mgr = taskmgr.AsyncTaskManager(ap)

        discover = discover_engine.ComponentDiscoveryEngine(ap)
        discover.discover_blueprint('templates/components.yaml')
        ap.discover = discover
        lap('discover_blueprint')

        space_service_inst = space_service.SpaceService(ap)
        ap.space_service = space_service_inst

        llm_model_service_inst = model_service.LLMModelsService(ap)
        ap.llm_model_service = llm_model_service_inst

        embedding_models_service_inst = model_service.EmbeddingModelsService(ap)
        ap.embedding_models_service = embedding_models_service_inst

        rerank_models_service_inst = model_service.RerankModelsService(ap)
        ap.rerank_models_service = rerank_models_service_inst

        asr_models_service_inst = model_service.ASRModelsService(ap)
        ap.asr_models_service = asr_models_service_inst

        tts_models_service_inst = model_service.TTSModelsService(ap)
        ap.tts_models_service = tts_models_service_inst

        provider_service_inst = provider_service.ModelProviderService(ap)
        ap.provider_service = provider_service_inst

        pipeline_service_inst = pipeline_service.PipelineService(ap)
        ap.pipeline_service = pipeline_service_inst
        ap.workflow_service = workflow_service.WorkflowService(ap)
        from ...workflow.scheduler import WorkflowScheduler

        ap.workflow_scheduler = WorkflowScheduler(ap)

        agent_service_inst = agent_service.AgentService(ap)
        ap.agent_service = agent_service_inst

        bot_service_inst = bot_service.BotService(ap)
        ap.bot_service = bot_service_inst

        mcp_service_inst = mcp_service.MCPService(ap)
        ap.mcp_service = mcp_service_inst

        workspace_settings_service_inst = operation_trace_service.WorkspaceSettingsService(ap)
        ap.workspace_settings_service = workspace_settings_service_inst

        apikey_service_inst = apikey_service.ApiKeyService(ap)
        ap.apikey_service = apikey_service_inst

        webhook_service_inst = webhook_service.WebhookService(ap)
        ap.webhook_service = webhook_service_inst

        ap.skill_repository = skill_repository.SkillRepository(ap)
        skill_service_inst = skill_service.SkillService(ap)
        ap.skill_service = skill_service_inst
        ap.application_api = ApplicationAPI(ap)
        lap('construct_services')

        proxy_mgr = proxy.ProxyManager(ap)
        await proxy_mgr.initialize()
        ap.proxy_mgr = proxy_mgr

        ver_mgr = version.VersionManager(ap)
        await ver_mgr.initialize()
        ap.ver_mgr = ver_mgr
        lap('proxy_and_version')

        log_cache = logcache.LogCache()
        ap.log_cache = log_cache

        storage_mgr_inst = storagemgr.StorageMgr(ap)
        ap.storage_mgr = storage_mgr_inst
        await storage_mgr_inst.initialize()
        lap('storage')

        from ...storage.artifact_publication import ArtifactPublicationService
        from ...storage.artifacts import ArtifactService

        ap.artifact_service = ArtifactService(ap)
        ap.artifact_publication_service = ArtifactPublicationService(ap)

        persistence_mgr_inst = persistencemgr.PersistenceManager(
            ap,
            mode=persistencemgr.PersistenceMode(deployment.persistence_mode),
        )
        ap.persistence_mgr = persistence_mgr_inst
        await persistence_mgr_inst.initialize()
        lap('persistence')
        schedule_repository = SchedulerRepository(ap.persistence_mgr)
        ap.schedule_service = schedule_service.ScheduleService(ap, repository=schedule_repository)

        from ...persistence import bot_command_migration

        if deployment.multi_workspace_enabled:
            directory_projection_service = DirectoryProjectionService(
                ap,
                deployment.directory_provider,
                constants.instance_id,
                limits=directory_projection_limits_from_config(ap.instance_config.data),
            )
            await directory_projection_service.initialize()
            lap('directory_projection')
            ap.directory_projection_service = directory_projection_service
            ap.directory_projection_task = ap.task_mgr.create_task(
                directory_projection_service.run(),
                name='cloud-directory-projection',
                scopes=[core_entities.LifecycleControlScope.APPLICATION],
            )

        workspace_policy = deployment.workspace_policy
        workspace_service_inst = workspace_service_module.WorkspaceService(
            ap,
            policy=workspace_policy,
        )
        if not workspace_policy.multi_workspace_enabled:
            await workspace_service_inst.ensure_singleton_workspace()
        ap.workspace_service = workspace_service_inst
        await bot_command_migration.migrate_global_command_config(ap)
        lap('workspace_service')
        if workspace_policy.multi_workspace_enabled:
            await workspace_service_inst.prime_startup_execution_bindings()
            lap('startup_execution_bindings')

            if not isinstance(deployment, cloud_bootstrap.VerifiedCloudDeployment):
                raise RuntimeError('Multi-Workspace runtime requires a verified Cloud deployment')
            cloud_model_catalog_service = CloudModelCatalogSyncService(
                ap,
                deployment.model_catalog_provider,
                constants.instance_id,
            )
            await cloud_model_catalog_service.initialize()
            lap('cloud_model_catalog')
            ap.cloud_model_catalog_service = cloud_model_catalog_service
            if deployment.sandbox_config_provider is not None:
                from ...cloud.sandbox_config import CloudSandboxConfigSyncService

                cloud_sandbox_config_service = CloudSandboxConfigSyncService(
                    ap,
                    deployment.sandbox_config_provider,
                    constants.instance_id,
                )
                await cloud_sandbox_config_service.initialize()
                lap('cloud_sandbox_config')
                ap.cloud_sandbox_config_service = cloud_sandbox_config_service
            ap.cloud_usage_reporter = deployment.usage_reporter

        # Persistence and the Workspace directory are both ready now. Open the
        # cheap global traceability gate if any Workspace already has tracing
        # enabled, so a restart resumes recording without ever checking the
        # database on the request path.
        if ap.workspace_settings_service is not None:
            await ap.workspace_settings_service.prime_global_flag()

        ap.workspace_collaboration_service = workspace_collaboration_module.WorkspaceCollaborationService(
            ap,
            workspace_service_inst,
        )
        ap.email_service = email_notification_module.EmailService(ap)
        ap.invitation_delivery_service = invitation_delivery_module.InvitationDeliveryService(ap)
        ap.alert_service = alert_service_module.AlertService(ap)
        ap.support_admin_session_service = cloud_support_admin_module.SupportAdminSessionService(ap)
        ap.space_launch_service = cloud_launch_module.SpaceLaunchService(ap)

        user_service_inst = user_service.UserService(ap)
        ap.user_service = user_service_inst

        ap.totp_service = totp_service.TotpService(ap)

        async def resolve_singleton_execution_context() -> ExecutionContext:
            if workspace_policy.multi_workspace_enabled:
                raise WorkspaceRequiredError('Cloud runtime work requires an explicit Workspace context')
            binding = await workspace_service_inst.get_local_execution_binding()
            return ExecutionContext(
                instance_uuid=binding.instance_uuid,
                workspace_uuid=binding.workspace_uuid,
                placement_generation=binding.placement_generation,
                trigger_principal=PrincipalContext(PrincipalType.SYSTEM),
            )

        concurrency_config = ap.instance_config.data.get('concurrency', {})
        ap.query_pool = pool.QueryPool(
            singleton_context_resolver=resolve_singleton_execution_context,
            max_queries=int(concurrency_config.get('pending_queries', 1000)),
            max_queries_per_workspace=int(concurrency_config.get('pending_queries_per_workspace', 100)),
        )

        telemetry_inst = telemetry_module.TelemetryManager(ap)
        ap.telemetry = telemetry_inst
        await telemetry_inst.initialize()

        survey_inst = survey_module.SurveyManager(ap)
        ap.survey = survey_inst
        await survey_inst.initialize()

        cmd_mgr_inst = cmdmgr.CommandManager(ap)
        await cmd_mgr_inst.initialize()
        ap.cmd_mgr = cmd_mgr_inst
        lap('commands')

        llm_model_mgr_inst = llm_model_mgr.ModelManager(ap)
        ap.model_mgr = llm_model_mgr_inst
        await llm_model_mgr_inst.initialize()
        lap('model_manager')

        llm_session_mgr_inst = llm_session_mgr.SessionManager(ap)
        await llm_session_mgr_inst.initialize()
        ap.sess_mgr = llm_session_mgr_inst

        box_service_inst = box_service.BoxService(ap)
        ap.box_service = box_service_inst
        await box_service_inst.initialize()
        lap('session_and_box')

        # No HTTP, plugin or bot writer may observe a partially imported catalog.
        from ...skill.migration import initialize_skill_migration
        from ...storage.migration import initialize_storage_migration

        config = ap.instance_config.data
        await initialize_skill_migration(
            ap, source_required=config.get('skills', {}).get('migration', {}).get('require_source', False)
        )
        await initialize_storage_migration(
            ap, source_required=config.get('storage', {}).get('migration', {}).get('require_source', False)
        )
        lap('skill_and_storage_migrations')

        llm_tool_mgr_inst = llm_tool_mgr.ToolManager(ap)
        ap.tool_mgr = llm_tool_mgr_inst
        await llm_tool_mgr_inst.initialize()
        lap('tool_manager')

        # Bot message policies are compiled lazily; routing and Messaging stages share this.
        from ...message_policy import manager as message_policy_manager

        ap.message_policy_mgr = message_policy_manager.MessagePolicyManager(ap)

        im_mgr_inst = im_mgr.PlatformManager(ap=ap)
        ap.platform_mgr = im_mgr_inst
        await im_mgr_inst.initialize()
        lap('platform_manager')

        # Initialize webhook pusher
        webhook_pusher_inst = WebhookPusher(ap)
        ap.webhook_pusher = webhook_pusher_inst

        pipeline_mgr = pipelinemgr.PipelineManager(ap)
        await pipeline_mgr.initialize()
        ap.pipeline_mgr = pipeline_mgr
        lap('pipeline_manager')

        # Initialize message aggregator (after pipeline_mgr, as it needs pipeline config)
        msg_aggregator_inst = message_aggregator.MessageAggregator(ap)
        ap.msg_aggregator = msg_aggregator_inst

        # Initialize skill manager
        skill_mgr_inst = skill_mgr.SkillManager(ap)
        await skill_mgr_inst.initialize()
        ap.skill_mgr = skill_mgr_inst
        lap('skill_manager')

        http_ctrl = http_controller.HTTPController(ap)
        ap.http_ctrl = http_ctrl
        await http_ctrl.initialize()
        lap('http_controller')

        monitoring_service_inst = monitoring_service.MonitoringService(ap)
        ap.monitoring_service = monitoring_service_inst

        maintenance_service_inst = maintenance_service.MaintenanceService(ap)
        ap.maintenance_service = maintenance_service_inst

        async def runtime_disconnect_callback(connector: plugin_connector.PluginRuntimeConnector) -> None:
            connector.schedule_reconnect()

        plugin_connector_inst = plugin_connector.PluginRuntimeConnector(ap, runtime_disconnect_callback)
        ap.plugin_connector = plugin_connector_inst
        # Keep the scheduler kernel behind the persistence repository and
        # action registry seams.  Business executors can register themselves
        # later without introducing imports into ``pkg.schedule``.
        ap.scheduler_mgr = SchedulerEngine(
            schedule_repository,
            alert_notifier=None,
            logger=ap.logger,
        )
        workspace_service_inst.release_startup_execution_bindings()

        # Initialize agent runner subsystem
        runner_registry_inst = RunnerRegistry(ap)
        ap.runner_registry = runner_registry_inst

        runner_default_config_service_inst = RunnerDefaultConfigService(ap)
        ap.runner_default_config_service = runner_default_config_service_inst

        agent_run_orchestrator_inst = AgentRunOrchestrator(ap, runner_registry_inst)
        ap.agent_run_orchestrator = agent_run_orchestrator_inst
        from ...agent.schedule_executor import AgentScheduledExecutor
        from ...box.schedule_executor import BoxScriptScheduledExecutor
        from ...platform.schedule_conversation import ConversationScheduledExecutor
        from ...platform.schedule_delivery import ScheduleDeliveryService
        from ...platform.schedule_executor import BotMessageScheduledExecutor
        from ...plugin.schedule_executor import PluginScheduledExecutor
        from ...workflow.schedule_executor import WorkflowScheduledExecutor

        conversation_executor = ConversationScheduledExecutor(ap)
        ap.scheduler_mgr.registry.replace('conversation', conversation_executor)
        ap.scheduler_mgr.registry.replace(
            'agent', AgentScheduledExecutor(ap, conversation_executor=conversation_executor)
        )
        ap.scheduler_mgr.registry.replace(
            'box_script', BoxScriptScheduledExecutor(ap, delivery_service=ScheduleDeliveryService(ap))
        )
        ap.scheduler_mgr.registry.replace('bot_message', BotMessageScheduledExecutor(ap))
        ap.scheduler_mgr.registry.replace('plugin_handler', PluginScheduledExecutor(ap))
        ap.scheduler_mgr.registry.replace('workflow', WorkflowScheduledExecutor(ap))

        def schedule_alert(workspace_uuid: str, event: str, details: dict) -> None:
            if event == 'circuit_open' and getattr(ap, 'alert_service', None) is not None:
                ap.alert_service.observe_failure(
                    workspace_uuid,
                    'scheduled_task_circuit_open',
                    str(details.get('run_uuid') or ''),
                    subject_name='Scheduled task',
                    error_type='circuit_open',
                    error_message=str(details.get('status_reason') or ''),
                )

        ap.scheduler_mgr.alert_notifier = schedule_alert
        from ...api.http.service.schedule_usage import run_observer as schedule_run_observer

        ap.scheduler_mgr.run_observer = schedule_run_observer(ap)
        await agent_run_orchestrator_inst.interaction_manager.store.cancel_orphaned_pending(set())

        from ...product.conversations import ProductConversationStore
        from ...product.router import ProductRouter
        from ...product.webchat import ProductWebChatService

        ap.product_router = ProductRouter()
        ap.product_conversations = ProductConversationStore(ap)
        ap.product_web_chat = ProductWebChatService(
            ap,
            router=ap.product_router,
            conversations=ap.product_conversations,
        )
        await ap.product_web_chat.initialize()
        ap.product_web_chat.register_routes(http_ctrl.quart_app)
        lap('product_web_chat')

        from kb_core import model_port

        from ...product.model_bridge import LangBotModelBridge
        from ...product.models import ProductModelService, ProductModelSync

        ap.product_model_sync = ProductModelSync(ap)
        ap.product_models = ProductModelService(ap)
        ap.product_model_bridge = LangBotModelBridge(
            ap,
            loop=asyncio.get_running_loop(),
            context_factory=ap.product_web_chat._request_context,
        )
        model_port.set_port(ap.product_model_bridge)
        lap('product_model_bridge')

        from ...product.channels import ProductChannelService
        from ...product.settings.api import register_routes as register_product_settings_routes
        from ...product.settings.channels_api import register_routes as register_product_channel_routes
        from ...product.settings.chat_agent_api import register_routes as register_product_chat_agent_routes
        from ...product.settings.extensions_api import register_routes as register_product_extension_routes
        from ...product.settings.models_api import register_routes as register_product_model_routes
        from ...product.settings.store import ProductSettingsStore
        from ...product.settings.workflow_api import register_routes as register_product_workflow_routes

        ap.product_settings = ProductSettingsStore(ap)
        register_product_settings_routes(http_ctrl.quart_app, ap)
        register_product_model_routes(http_ctrl.quart_app, ap)
        register_product_chat_agent_routes(http_ctrl.quart_app, ap)
        register_product_workflow_routes(http_ctrl.quart_app, ap)
        register_product_extension_routes(http_ctrl.quart_app, ap)
        ap.product_channels = ProductChannelService(ap)
        register_product_channel_routes(http_ctrl.quart_app, ap)
        # 通信适配器与插件 Webhook 的公开入口由恢复后的 /api/v1 控制组
        # （webhooks / plugin_webhooks）统一注册，避免与产品早期补丁重复。
        lap('product_settings')

        from ...product.web_user import register_user_shell

        register_user_shell(http_ctrl.quart_app, ap)
        lap('product_user_shell')

        ctrl = controller.Controller(ap)
        ap.ctrl = ctrl
        lap('finalize')
        try:
            import hashlib

            from ...product.settings.generator import config_path
            from ...product.settings.schema import FIELD_OWNERSHIP_VERSION

            config_hash = hashlib.sha256(config_path().read_bytes()).hexdigest()
            await ap.product_settings.set_meta('generated_config_sha256', config_hash)
            await ap.product_settings.set_meta('field_ownership_version', FIELD_OWNERSHIP_VERSION)
        except Exception as exc:  # noqa: BLE001 - 观测元数据不阻断启动
            if ap.logger is not None:
                ap.logger.warning(f'Failed to record generated config hash: {exc}')
