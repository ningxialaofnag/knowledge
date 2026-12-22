from __future__ import annotations

from importlib.metadata import version
from pathlib import Path

import yaml
from packaging.version import Version

from langbot.pkg.product.version import (
    PRODUCT_VERSION,
    UPSTREAM_COMMIT,
    UPSTREAM_LOCALAGENT_VERSION,
    UPSTREAM_SDK_VERSION,
    UPSTREAM_VERSION,
)

ROOT = Path(__file__).resolve().parents[2]


def test_upstream_pins() -> None:
    assert UPSTREAM_VERSION == "v4.12.3"
    assert UPSTREAM_COMMIT == "df40f3d9e209f8bd3f2ad08bc26d296103fa6da8"
    assert UPSTREAM_LOCALAGENT_VERSION == "0.2.22"
    assert UPSTREAM_SDK_VERSION == "0.7.36"
    assert Version(PRODUCT_VERSION) == Version(version("knowledgehub"))
    assert (ROOT / "src" / "langbot" / "pkg" / "core" / "boot.py").is_file()
    assert (ROOT / "sdk" / "pyproject.toml").is_file()


def test_localagent_manifest() -> None:
    manifest = yaml.safe_load(
        (ROOT / "src" / "langbot" / "pkg" / "agent" / "native" / "localagent" / "manifest.yaml").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["metadata"]["version"] == UPSTREAM_LOCALAGENT_VERSION


def test_sdk_version() -> None:
    sdk = (ROOT / "sdk" / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{UPSTREAM_SDK_VERSION}"' in sdk


def test_cloud_defaults_restore_native_space_and_marketplace() -> None:
    config = yaml.safe_load((ROOT / "src" / "langbot" / "templates" / "config.yaml").read_text(encoding="utf-8"))
    assert config["space"]["url"] == "https://space.langbot.app"
    assert config["space"]["models_gateway_api_url"] == "https://api.langbot.cloud/v1"
    assert config["space"]["oauth_authorize_url"] == "https://space.langbot.app/auth/authorize"
    assert config["space"]["disable_models_service"] is False
    assert config["space"]["disable_release_check"] is False
    assert config["space"]["disable_telemetry"] is False
    assert config["space"]["execution_trace"] == "off"
    assert config["plugin"]["enable_marketplace"] is True
    assert config["plugin"]["github_mirror"]["enabled"] is False


def test_langbot_react_admin_is_not_imported() -> None:
    assert not (ROOT / "web").exists()


def test_license_files_present() -> None:
    assert (ROOT / "LICENSE").is_file()
    assert (ROOT / "LICENSES" / "LangBot-Apache-2.0.txt").is_file()
    assert (ROOT / "LICENSES" / "LangBot-Plugin-SDK-Apache-2.0.txt").is_file()
    assert "MIT License" in (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in (ROOT / "LICENSES" / "LangBot-Apache-2.0.txt").read_text(encoding="utf-8")
