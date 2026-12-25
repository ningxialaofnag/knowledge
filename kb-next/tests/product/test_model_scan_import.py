"""W-66 / S-579：模型设置「选服务商 → 填 Key → 选模型」的产品 API 回归。

不依赖完整 boot：用假 provider/LLM 服务验证产品层扫描、导入与错误映射；
界面部分只校验模板与脚本里的关键控件/调用存在（不启浏览器）。
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from quart import Quart

from langbot.pkg.product.settings import models_api


class _FakeWebChat:
    async def _request_context(self, workspace_uuid=None):
        return "ctx"


class _FakeProviderService:
    def __init__(self, providers=None, scanned=None):
        self.providers = dict(
            providers
            or {
                "p1": {
                    "uuid": "p1",
                    "name": "DeepSeek",
                    "requester": "deepseek-chat-completions",
                    "base_url": "https://api.deepseek.com",
                }
            }
        )
        self.scanned = list(
            scanned
            or [
                {
                    "id": "deepseek-flash",
                    "name": "deepseek-flash",
                    "type": "llm",
                    "abilities": ["func_call", "reasoning"],
                    "context_length": 131072,
                    "already_added": False,
                    "display_name": "DeepSeek Flash",
                },
                {
                    "id": "deepseek-v4-pro",
                    "name": "deepseek-v4-pro",
                    "type": "llm",
                    "abilities": ["func_call", "reasoning"],
                    "context_length": 131072,
                    "already_added": True,
                    "display_name": "DeepSeek V4 Pro",
                },
            ]
        )
        self.scan_error: Exception | None = None
        self.scan_calls: list[tuple] = []

    async def get_provider(self, context, provider_uuid, include_secret=False):
        assert include_secret is False
        return self.providers.get(provider_uuid)

    async def scan_provider_models(self, context, provider_uuid, model_type=None):
        self.scan_calls.append((context, provider_uuid, model_type))
        if self.scan_error is not None:
            raise self.scan_error
        return {"models": [dict(row) for row in self.scanned], "debug": {"token": "debug-should-not-leak"}}


class _FakeLLMService:
    def __init__(self, default_uuid: str = ""):
        self.models: dict[str, dict] = {}
        self.default_uuid = default_uuid
        self.created: list[dict] = []

    async def get_llm_models(self, context, include_secret=False):
        return list(self.models.values())

    async def get_default_model(self, context):
        return self.default_uuid

    async def create_llm_model(self, context, data, auto_set_to_default_pipeline=False):
        assert auto_set_to_default_pipeline is False
        model_uuid = f"m-{len(self.models) + 1}"
        row = dict(data, uuid=model_uuid)
        self.models[model_uuid] = row
        self.created.append(row)
        return model_uuid

    async def set_default_model(self, context, model_uuid):
        self.default_uuid = model_uuid or ""

    async def get_llm_model(self, context, model_uuid, include_secret=False):
        return self.models.get(model_uuid)


def _client(provider_service=None, llm_service=None, model_mgr=None):
    ap = SimpleNamespace(
        product_web_chat=_FakeWebChat(),
        provider_service=provider_service or _FakeProviderService(),
        llm_model_service=llm_service or _FakeLLMService(),
        product_models=None,
        model_mgr=model_mgr,
        logger=None,
    )
    app = Quart(__name__)
    models_api.register_routes(app, ap)
    return app.test_client(), ap


async def test_provider_catalog_lists_all_builtin_llm_requesters() -> None:
    class _Mgr:
        def __init__(self):
            self.calls: list[str] = []

        def get_available_requesters_info(self, model_type):
            self.calls.append(model_type)
            return [
                {'name': 'openai-codex', 'label': {'zh_Hans': 'OpenAI Codex'}, 'spec': {'config': []}},
                {
                    'name': 'ollama-chat',
                    'label': {'zh_Hans': 'Ollama'},
                    'spec': {'config': [{'name': 'base_url', 'default': 'http://127.0.0.1:11434'}]},
                },
                {
                    'name': 'anthropic-messages',
                    'label': {'zh_Hans': 'Anthropic'},
                    'spec': {'config': [{'name': 'base_url', 'default': 'https://api.anthropic.com'}]},
                    'description': {'zh_Hans': 'Claude 系列'},
                },
                {
                    'name': 'openai-chat-completions',
                    'label': {'en_US': 'OpenAI'},
                    'spec': {'config': [{'name': 'base_url', 'default': 'https://api.openai.com/v1'}]},
                },
                {
                    'name': 'some-local',
                    'label': {'zh_Hans': '本地模型'},
                    'spec': {'config': [{'name': 'base_url', 'default': 'http://localhost:1234/v1'}]},
                },
            ]

    mgr = _Mgr()
    client, _ap = _client(model_mgr=mgr)
    response = await client.get('/api/product/settings/models/provider-catalog')
    assert response.status_code == 200
    payload = await response.get_json()
    assert payload['ok'] is True
    rows = payload['providers']
    names = [row['name'] for row in rows]
    assert 'openai-codex' not in names
    assert names[:3] == ['openai-chat-completions', 'anthropic-messages', 'ollama-chat']
    by_name = {row['name']: row for row in rows}
    assert by_name['anthropic-messages']['label'] == 'Anthropic'
    assert by_name['anthropic-messages']['base_url'] == 'https://api.anthropic.com'
    assert by_name['anthropic-messages']['description'] == 'Claude 系列'
    assert by_name['anthropic-messages']['local'] is False
    assert by_name['anthropic-messages']['popular'] is True
    assert by_name['openai-chat-completions']['label'] == 'OpenAI'
    assert by_name['ollama-chat']['local'] is True
    assert by_name['some-local']['local'] is True
    assert by_name['some-local']['popular'] is False
    assert set(rows[0]) == {'name', 'label', 'base_url', 'description', 'local', 'popular', 'order'}
    assert mgr.calls == ['llm']


async def test_provider_catalog_is_empty_without_model_manager() -> None:
    client, _ap = _client()
    response = await client.get('/api/product/settings/models/provider-catalog')
    assert response.status_code == 200
    payload = await response.get_json()
    assert payload == {'ok': True, 'providers': []}


async def test_scan_lists_models_with_whitelisted_fields_only() -> None:
    provider_service = _FakeProviderService()
    client, _ap = _client(provider_service=provider_service)
    response = await client.get("/api/product/settings/models/providers/p1/scan-models")
    assert response.status_code == 200
    payload = await response.get_json()
    assert payload["ok"] is True
    rows = payload["models"]
    assert [row["name"] for row in rows] == ["deepseek-flash", "deepseek-v4-pro"]
    assert rows[0]["already_added"] is False
    assert rows[1]["already_added"] is True
    assert rows[0]["abilities"] == ["func_call", "reasoning"]
    assert rows[0]["context_length"] == 131072
    assert set(rows[0]) == {"name", "abilities", "context_length", "already_added", "display_name"}
    assert provider_service.scan_calls == [("ctx", "p1", "llm")]
    raw = await response.get_data(as_text=True)
    assert "debug-should-not-leak" not in raw
    assert "api_key" not in raw.lower()


async def test_scan_maps_missing_provider_to_404() -> None:
    client, _ap = _client()
    response = await client.get("/api/product/settings/models/providers/nope/scan-models")
    assert response.status_code == 404
    payload = await response.get_json()
    assert payload["ok"] is False
    assert payload["error"] == "model_not_found"


async def test_scan_maps_provider_failure_to_friendly_400() -> None:
    provider_service = _FakeProviderService()
    provider_service.scan_error = ValueError("Failed to scan models from provider")
    client, _ap = _client(provider_service=provider_service)
    response = await client.get("/api/product/settings/models/providers/p1/scan-models")
    assert response.status_code == 400
    payload = await response.get_json()
    assert payload["ok"] is False
    assert payload["error"] == "model_scan_failed"
    assert "API Key" in payload["message"]
    assert "Failed to scan" not in payload["message"]


async def test_import_creates_only_selected_new_models_and_sets_first_default() -> None:
    provider_service = _FakeProviderService(
        scanned=[
            {
                "id": "deepseek-flash",
                "name": "deepseek-flash",
                "abilities": ["func_call", "reasoning"],
                "context_length": 131072,
                "already_added": False,
            },
            {
                "id": "deepseek-v4-pro",
                "name": "deepseek-v4-pro",
                "abilities": ["func_call"],
                "context_length": 65536,
                "already_added": False,
            },
            {
                "id": "already-there",
                "name": "already-there",
                "abilities": [],
                "already_added": True,
            },
        ]
    )
    llm_service = _FakeLLMService()
    client, _ap = _client(provider_service=provider_service, llm_service=llm_service)
    response = await client.post(
        "/api/product/settings/models/providers/p1/import-models",
        json={"names": ["deepseek-flash", "already-there", "not-returned", "deepseek-flash"]},
    )
    assert response.status_code == 200
    payload = await response.get_json()
    assert payload["ok"] is True
    assert [row["name"] for row in payload["created"]] == ["deepseek-flash"]
    assert payload["default_model_uuid"] == "m-1"
    assert payload["set_default"] is True
    assert set(payload["skipped"]) == {"already-there", "not-returned"}
    assert [row["name"] for row in llm_service.created] == ["deepseek-flash"]
    created = llm_service.created[0]
    assert created["provider_uuid"] == "p1"
    assert created["abilities"] == ["func_call", "reasoning"]
    assert created["context_length"] == 131072
    assert created["reasoning_config"] == {"level": "provider_default"}
    assert llm_service.default_uuid == "m-1"


async def test_import_keeps_existing_default_and_validates_selection() -> None:
    provider_service = _FakeProviderService(
        scanned=[
            {"id": "m-new", "name": "m-new", "abilities": ["func_call"], "already_added": False},
            {"id": "m-old", "name": "m-old", "abilities": [], "already_added": True},
        ]
    )
    llm_service = _FakeLLMService(default_uuid="existing-default")
    client, _ap = _client(provider_service=provider_service, llm_service=llm_service)

    response = await client.post(
        "/api/product/settings/models/providers/p1/import-models", json={"names": ["m-new"]}
    )
    assert response.status_code == 200
    payload = await response.get_json()
    assert payload["set_default"] is False
    assert payload["default_model_uuid"] == "existing-default"
    assert llm_service.default_uuid == "existing-default"

    for names in ([], ["m-old"], ["unknown"]):
        response = await client.post(
            "/api/product/settings/models/providers/p1/import-models", json={"names": names}
        )
        assert response.status_code == 400
        payload = await response.get_json()
        assert payload["ok"] is False
    response = await client.post(
        "/api/product/settings/models/providers/p1/import-models", json={"names": "m-new"}
    )
    assert response.status_code == 400


async def test_import_maps_missing_provider_to_404() -> None:
    client, _ap = _client()
    response = await client.post(
        "/api/product/settings/models/providers/nope/import-models", json={"names": ["m"]}
    )
    assert response.status_code == 404
    payload = await response.get_json()
    assert payload["error"] == "model_not_found"


def test_settings_ui_has_service_presets_and_scan_flow() -> None:
    root = Path(__file__).resolve().parents[2] / "src" / "langbot"
    template = (root / "templates_user" / "main.html").read_text(encoding="utf-8")
    script = (root / "static_user" / "ui-v2" / "settings-agent.js").read_text(encoding="utf-8")

    assert 'id="agentProvPreset"' in template
    assert 'id="agentProvKey"' in template
    assert 'id="agentProvBase"' in template
    assert 'id="agentScanResult"' in template
    assert 'id="agentModelSummary"' in template
    assert 'id="agentModelManual"' in template
    assert 'id="agentProjection"' not in template
    assert '旧 worker 投影' not in template
    assert '#agentModelPanel .am-input{display:block;width:100%;height:50px' in template
    assert "agentApplyPreset" in template

    assert "deepseek-chat-completions" in script
    assert "https://api.deepseek.com" in script
    assert "anthropic-messages" in script
    assert "ollama-chat" in script
    assert "provider-catalog" in script
    assert "/scan-models" in script
    assert "/import-models" in script
    assert "agentApplyPreset" in script
    assert "agentScanModels" in script
    assert "agentImportScanned" in script
    assert "agentProvPreset" in script
    assert "renderProviderPresets" in script
