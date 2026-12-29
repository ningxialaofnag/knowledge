from __future__ import annotations

from pathlib import Path

import pytest

from langbot.pkg.product.app import create_app
from langbot.pkg.product.files import PRODUCTION_DATA_ROOT
from langbot.pkg.product.settings import load_settings
from langbot.pkg.product.version import PRODUCT_VERSION


def _settings(tmp_path: Path):
    return load_settings(
        {
            "KB_PROFILE": "test",
            "KB_ROOT": str(tmp_path / "kb-root"),
            "KB_OUTPUT_DIR": str(tmp_path / "outputs"),
            "LANGBOT_DATA_ROOT": str(tmp_path / "langbot-data"),
        }
    )


@pytest.fixture()
def app(tmp_path: Path):
    settings = _settings(tmp_path)
    settings.ensure_directories()
    return create_app(settings)


async def test_healthz(app):
    client = app.test_client()
    response = await client.get("/healthz")
    data = await response.get_json()
    assert response.status_code == 200
    assert data["code"] == 0
    assert data["msg"] == "ok"
    assert data["status"] == "ok"
    assert data["service"] == "kb-next"
    assert data["version"] == PRODUCT_VERSION
    assert data["knowledge_ready"] is True


async def test_health_alias(app):
    client = app.test_client()
    for path in ("/health", "/api/health"):
        response = await client.get(path)
        data = await response.get_json()
        assert response.status_code == 200
        assert data["status"] == "ok"
        assert data["service"] == "kb-next"


async def test_version_and_about(app):
    client = app.test_client()
    version = await (await client.get("/api/version")).get_json()
    assert version["ok"] is True
    assert version["version"] == PRODUCT_VERSION
    assert version["product"] == "知识中枢"
    assert version["edition"] == "kb-next"

    about = await (await client.get("/api/about")).get_json()
    assert about["license"] == "MIT"
    assert about["third_party"][0]["name"] == "LangBot"
    assert about["third_party"][0]["license"] == "Apache-2.0"
    for path in ("/api/search", "/api/search/stats", "/api/get", "/api/ask", "/api/knowledge/stats"):
        assert path in about["endpoints"]


async def test_product_status(app):
    response = await app.test_client().get("/api/product/status")
    data = await response.get_json()
    assert response.status_code == 200
    assert data["edition"] == "kb-next"
    assert data["stage"] == "step-4-knowledge-service"
    assert data["storage"]["data_roots_configured"] is True
    assert data["capabilities"]["knowledge"] is True
    assert data["knowledge"]["ready"] is True


async def test_admin_mounts_but_minimal_shell_omits_native_control_plane(app):
    client = app.test_client()
    for path in ("/admin", "/admin/"):
        response = await client.get(path)
        assert response.status_code == 302, path
        assert "/?page=settings" in response.headers["Location"]
    # 最小产品壳不启动完整 LangBot boot，/api/v1 与 /mcp 只由完整 boot 挂载；
    # A-07 的完整控制面由 tools/smoke_a07_mcp.py 验证。
    for path in ("/api/v1/knowledge", "/api/v1/models", "/mcp", "/admin/agents"):
        response = await client.get(path)
        data = await response.get_json()
        assert response.status_code == 404, path
        assert data["ok"] is False
        assert data["error"] == "not_found"


async def test_component_page_has_no_upstream_brand(app):
    # 独立新壳入口已删除：产品只提供旧壳内嵌的文档/上传/设置组件页。
    root = await app.test_client().get("/")
    assert root.status_code == 404
    response = await app.test_client().get("/agent-settings?embed=1&page=docs")
    html = await response.get_data(as_text=True)
    assert response.status_code == 200
    assert "知识中枢" in html
    assert "LangBot" not in html


def test_dev_profile_refuses_production_data(tmp_path: Path):
    with pytest.raises(ValueError):
        load_settings(
            {
                "KB_PROFILE": "dev",
                "KB_ROOT": str(tmp_path),
                "KB_DATA_DIR": str(PRODUCTION_DATA_ROOT),
                "LANGBOT_DATA_ROOT": str(tmp_path / "langbot-data"),
            }
        )


def test_prod_profile_accepts_custom_output_for_packaged_install(tmp_path: Path):
    settings = load_settings(
        {
            "KB_PROFILE": "prod",
            "KB_ROOT": str(tmp_path / "app"),
            "KB_DATA_DIR": str(tmp_path / "data"),
            "KB_SOURCES_DIR": str(tmp_path / "sources"),
            "KB_OUTPUT_DIR": str(tmp_path / "outputs"),
            "LANGBOT_DATA_ROOT": str(tmp_path / "langbot-data"),
        }
    )
    assert settings.kb_output_dir == tmp_path / "outputs"
    assert settings.kb_root == tmp_path / "app"


def test_directory_creation(tmp_path: Path):
    settings = _settings(tmp_path)
    settings.ensure_directories()
    for path in (
        settings.kb_root,
        settings.kb_data_dir,
        settings.kb_sources_dir,
        settings.kb_output_dir,
        settings.langbot_data_root,
    ):
        assert path.is_dir()
