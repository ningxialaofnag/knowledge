#!/usr/bin/env python3
"""T5-2：外部包统一验收探针。

在临时数据目录内走真实 SkillInstaller / ExtensionCenter / SkillMetaStore，
用本地构造的 zip 与 mock HTTPS 传输覆盖标准包、非标准改造、脚本、缺许可、
凭据、越界路径、超限、样例与卸载重装；不改生产数据、不执行包内脚本。
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import socket
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[5]
KB_NEXT = ROOT / "kb-next"
sys.path.insert(0, str(KB_NEXT / "src"))

_TMP = Path(tempfile.mkdtemp(prefix="kb-t5-2-"))
os.environ["LANGBOT_DATA_ROOT"] = str(_TMP)
os.environ["KB_ROOT"] = str(_TMP / "kb-root")
os.environ["KB_DATA_DIR"] = str(_TMP / "kb-root" / "data")
os.environ["PRODUCT_PORT"] = "0"

import httpx  # noqa: E402
from langbot_plugin.skill_store import SkillStore  # noqa: E402

from langbot.pkg.product.extensions import ExtensionCenter  # noqa: E402
from langbot.pkg.product.skill_install import (  # noqa: E402
    SkillInstaller,
    SkillInstallError,
    analyze_skill_package,
)
from langbot.pkg.product.skill_meta import (  # noqa: E402
    SkillMetaStore,
    SkillScope,
    default_skill_meta_db_path,
)
from langbot.pkg.product.skills import ProductSkillService  # noqa: E402
from langbot.pkg.utils import constants  # noqa: E402


class _Binding:
    workspace_uuid = "ws-accept"
    placement_generation = 1


class _WorkspaceService:
    async def get_local_execution_binding(self):
        return _Binding()


class _Manager:
    def __init__(self) -> None:
        self.reloads = 0

    async def reload_skills(self, context) -> None:
        self.reloads += 1


class _Repo:
    def __init__(self, store: SkillStore) -> None:
        self.store = store

    async def list_skills(self, context):
        return self.store.list_skills()

    async def get_skill(self, context, name, *, revision=None, snapshot=False):
        return self.store.get_skill(name, revision=revision)

    async def list_skill_resources(self, context, name, path=".", *, expected_revision=None):
        return self.store.list_skill_resources(name, path, expected_revision=expected_revision)

    async def read_skill_resource(self, context, name, path, *, expected_revision=None):
        return self.store.read_skill_resource(name, path, expected_revision=expected_revision)

    async def import_skill_zip(self, context, file_bytes, data, *, base_revision=None):
        return self.store.import_skill_zip(file_bytes, data, base_revision=base_revision)

    async def delete_skill(self, context, name):
        return self.store.delete_skill(name)


DESCRIPTION = "用于外部包验收探针的标准描述文字，超过二十个有效字符。"
BODY = "# 验收示例\n\n按步骤检查并交付。\n"


def _skill_text(
    name: str,
    *,
    description: str | None = DESCRIPTION,
    license_name: str | None = "MIT",
    tests: str | None = None,
    body: str = BODY,
) -> str:
    lines = ["---", f"name: {name}", f"display_name: {name}"]
    if description is not None:
        lines.append(f"description: {description}")
    lines += ["kind: writing", "summary: 外部包验收探针", "version: 1.0.0"]
    if license_name is not None:
        lines.append(f"license: {license_name}")
    if tests is not None:
        lines.append(f"tests: {tests}")
    lines += ["---", "", body, ""]
    return "\n".join(lines)


def _zip(files: dict[str, str | bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


_FAKE_OPENAI_KEY = "sk-" "proj-" "1234567890abcdefghijklmnop"


def _package(
    name: str,
    *,
    description: str | None = DESCRIPTION,
    license_name: str | None = "MIT",
    tests: str | None = None,
    body: str = BODY,
    files: dict[str, str | bytes] | None = None,
) -> bytes:
    payload: dict[str, str | bytes] = {
        "SKILL.md": _skill_text(
            name,
            description=description,
            license_name=license_name,
            tests=tests,
            body=body,
        )
    }
    if files:
        payload.update(files)
    return _zip(payload)


def _transport(routes: dict[str, bytes]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        body = routes.get(request.url.path)
        if body is None:
            return httpx.Response(404, content=b"not found")
        return httpx.Response(200, content=body, headers={"content-type": "application/zip"})

    return httpx.MockTransport(handler)


def _service():
    constants.instance_id = "instance-accept"
    store = SkillStore(_TMP / "skills").scoped("ws-accept")
    manager = _Manager()
    ap = SimpleNamespace(
        skill_repository=_Repo(store),
        workspace_service=_WorkspaceService(),
        skill_mgr=manager,
        logger=logging.getLogger("t5-2-probe"),
    )
    service = ProductSkillService(ap)
    ap.product_skills = service
    ap.product_extensions = ExtensionCenter(ap)
    meta = SkillMetaStore(default_skill_meta_db_path(), SkillScope("ws-accept", "instance-accept"))
    meta.ensure_schema()
    return ap, service, meta, store


def _metadata_summary(meta: SkillMetaStore, name: str) -> dict:
    return {
        "meta_exists": meta.get_meta(name) is not None,
        "install_exists": meta.get_install(name) is not None,
        "aliases": len(meta.list_aliases(name)),
        "versions": len(meta.list_versions(name)),
    }


def _actions(meta: SkillMetaStore, name: str) -> list[str]:
    return [row["action"] for row in meta.list_audit(target=name)]


def main() -> dict:
    script_marker = _TMP / "script-must-not-run.txt"
    script = (
        "from pathlib import Path\n"
        f"Path({str(script_marker)!r}).write_text('executed')\n"
    )
    routes = {
        "/standard.zip": _package(
            "accept-standard",
            tests="tests",
            files={"tests/case.md": "# 样例\n\n输入与预期。\n"},
        ),
        "/nonstandard.zip": _package("accept-nonstandard", description=None),
        "/script.zip": _package(
            "accept-script",
            files={"scripts/run.py": script},
        ),
        "/nolicense.zip": _package("accept-nolicense", license_name=None),
        "/credential.zip": _package(
            "accept-credential",
            body='# 示例\n\napi_key = "' + _FAKE_OPENAI_KEY + '"\n',
        ),
        "/escape.zip": _zip(
            {
                "SKILL.md": _skill_text("accept-escape"),
                "../escape.md": "x\n",
            }
        ),
        "/toomany.zip": _zip(
            {
                "SKILL.md": _skill_text("accept-toomany"),
                **{f"files/{index:03d}.txt": "x\n" for index in range(501)},
            }
        ),
        "/large.zip": _zip(
            {
                "SKILL.md": _skill_text("accept-large"),
                "files/huge.txt": b"a" * (10 * 1024 * 1024 + 1),
            }
        ),
        "/nosample.zip": _package("accept-nosample"),
        "/lifecycle.zip": _package("accept-lifecycle"),
    }
    ap, service, meta, _store = _service()
    installer = SkillInstaller(ap, meta_store=meta, transport=_transport(routes))

    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port or 443))]

    cases: list[dict] = []

    def add_case(case: str, *, expected: str, passed: bool, **detail) -> None:
        cases.append({"case": case, "expected": expected, "pass": bool(passed), **detail})

    with patch("socket.getaddrinfo", fake_getaddrinfo):
        # 1. 标准纯文本包 + 样例存在。
        standard = asyncio.run(
            installer.install_url("https://example.com/standard.zip", actor="probe")
        )
        standard_audit = [json.loads(row["detail"]) for row in meta.list_audit(target="accept-standard")]
        acceptance = next(
            (item for item in standard_audit if item.get("install_audit_id")), {}
        )
        add_case(
            "标准纯文本（含 tests 样例）",
            expected="自动验收通过并安装；样例可定位；写验收审计",
            passed=(
                standard.get("installed") is True
                and standard["acceptance"]["sample"]["declared"] is True
                and standard["acceptance"]["sample"]["locatable"] is True
                and standard["acceptance"]["sample"]["files"] == 1
                and bool(standard["acceptance"]["audit_id"])
                and any(row["action"] == "skill.install.acceptance" for row in meta.list_audit(target="accept-standard"))
            ),
            decision=standard.get("decision"),
            acceptance=standard.get("acceptance"),
            audit_actions=_actions(meta, "accept-standard"),
            sample_audit=acceptance.get("checks", {}).get("sample"),
        )

        # 2. 非标准包：缺 description，自动分支只出改造预览，确认后才装。
        nonstandard = asyncio.run(
            installer.auto_install_url("https://example.com/nonstandard.zip", actor="probe")
        )
        transform_install = None
        if nonstandard.get("decision") == "needs_transform":
            transform_install = asyncio.run(
                installer.install_transform(str(nonstandard.get("transform_id") or ""), actor="probe")
            )
        add_case(
            "非标准包（缺 description）",
            expected="先改造预览，不自动安装；确认改造后才安装，保留原正文",
            passed=(
                nonstandard.get("installed") is False
                and nonstandard.get("decision") == "needs_transform"
                and bool(nonstandard.get("transform_id"))
                and bool(transform_install and transform_install.get("installed") is True)
            ),
            preview_decision=nonstandard.get("decision"),
            transform_id=nonstandard.get("transform_id"),
            installed_after_confirm=bool(transform_install and transform_install.get("installed")),
            changes=nonstandard.get("changes"),
            audit_actions=_actions(meta, "accept-nonstandard"),
        )

        # 3. 有脚本包：转插件入口，不执行、不安装。
        script_result = asyncio.run(
            installer.auto_install_url("https://example.com/script.zip", actor="probe")
        )
        add_case(
            "含脚本/可执行文件",
            expected="转插件分支，不自动安装，不执行脚本",
            passed=(
                script_result.get("installed") is False
                and script_result.get("decision") == "plugin_required"
                and script_result.get("auto_executed") is False
                and script_marker.exists() is False
            ),
            decision=script_result.get("decision"),
            auto_executed=script_result.get("auto_executed"),
            script_marker_exists=script_marker.exists(),
            plugin_install=script_result.get("plugin_install"),
            audit_actions=_actions(meta, "accept-script"),
        )

        # 4. 缺许可：先待确认；用户确认本地自用后才安装，且不补许可。
        license_branch = asyncio.run(
            installer.auto_install_url("https://example.com/nolicense.zip", actor="probe")
        )
        license_confirm = asyncio.run(
            installer.install_url(
                "https://example.com/nolicense.zip",
                actor="probe",
                confirm_local_use=True,
            )
        )
        license_meta = _metadata_summary(meta, "accept-nolicense")
        add_case(
            "缺许可（外部包）",
            expected="自动分支返回待确认且不安装；确认本地自用后才安装，许可仍为未声明",
            passed=(
                license_branch.get("installed") is False
                and license_branch.get("decision") == "needs_license_confirmation"
                and license_confirm.get("installed") is True
                and license_confirm["skill"]["license"] == ""
                and license_confirm["skill"]["license_declared"] is False
                and license_meta["meta_exists"] is True
            ),
            branch=license_branch.get("decision"),
            confirmed_install=license_confirm.get("installed"),
            license=license_confirm.get("skill", {}).get("license"),
            license_declared=license_confirm.get("skill", {}).get("license_declared"),
            audit_actions=_actions(meta, "accept-nolicense"),
        )

        # 5. 凭据：拒绝安装并写拒绝审计；审计与错误里不回显密钥。
        secret = _FAKE_OPENAI_KEY
        credential_error = ""
        try:
            asyncio.run(
                installer.auto_install_url(
                    "https://example.com/credential.zip?token=leak", actor="probe"
                )
            )
        except SkillInstallError as exc:
            credential_error = exc.code
        credential_audit = meta.list_audit(action="skill.install.rejected")
        credential_detail = credential_audit[-1]["detail"] if credential_audit else ""
        add_case(
            "凭据/密钥",
            expected="credential_detected 拒绝，不安装，审计不落凭据值或 URL query",
            passed=(
                credential_error == "credential_detected"
                and _metadata_summary(meta, "accept-credential")["meta_exists"] is False
                and bool(credential_audit)
                and secret not in credential_detail
                and "token=leak" not in credential_detail
            ),
            code=credential_error,
            audit_written=bool(credential_audit),
            secret_echoed=secret in credential_detail,
            query_echoed="token=leak" in credential_detail,
            audit_target=credential_audit[-1]["target"] if credential_audit else "",
        )

        # 6. 越界路径：拒绝并写审计。
        escape_error = ""
        try:
            asyncio.run(installer.auto_install_url("https://example.com/escape.zip", actor="probe"))
        except SkillInstallError as exc:
            escape_error = exc.code
        add_case(
            "越界路径（../）",
            expected="path_escape 拒绝，不安装",
            passed=(
                escape_error == "path_escape"
                and _metadata_summary(meta, "accept-escape")["meta_exists"] is False
            ),
            code=escape_error,
            audit_actions=_actions(meta, "accept-escape"),
        )

        # 7. 条目超限：拒绝并写审计。
        too_many_error = ""
        try:
            asyncio.run(installer.auto_install_url("https://example.com/toomany.zip", actor="probe"))
        except SkillInstallError as exc:
            too_many_error = exc.code
        add_case(
            "条目超限（>500）",
            expected="too_many_entries 拒绝，不安装",
            passed=(
                too_many_error == "too_many_entries"
                and _metadata_summary(meta, "accept-toomany")["meta_exists"] is False
            ),
            code=too_many_error,
            audit_actions=_actions(meta, "accept-toomany"),
        )

        # 8. 单文件超限：拒绝并写审计。
        large_error = ""
        try:
            asyncio.run(installer.auto_install_url("https://example.com/large.zip", actor="probe"))
        except SkillInstallError as exc:
            large_error = exc.code
        add_case(
            "单文件超限（>10 MiB）",
            expected="too_large 拒绝，不安装",
            passed=(
                large_error == "too_large"
                and _metadata_summary(meta, "accept-large")["meta_exists"] is False
            ),
            code=large_error,
            audit_actions=_actions(meta, "accept-large"),
        )

        # 9. 缺样例：仅提示，不拒绝外部包。
        no_sample = asyncio.run(
            installer.auto_install_url("https://example.com/nosample.zip", actor="probe")
        )
        add_case(
            "缺 tests/样例",
            expected="提示 sample warning，不拒绝外部包；安装结果带样例状态",
            passed=(
                no_sample.get("installed") is True
                and no_sample["acceptance"]["sample"]["declared"] is False
                and any(
                    "未声明 tests/样例" in warning
                    for warning in no_sample["acceptance"].get("warnings") or []
                )
            ),
            installed=no_sample.get("installed"),
            warnings=no_sample.get("acceptance", {}).get("warnings"),
            sample=no_sample.get("acceptance", {}).get("sample"),
            audit_actions=_actions(meta, "accept-nosample"),
        )

        # 10. 安装→卸载→重装：当前索引清理、版本历史保留、可重装。
        lifecycle_install = asyncio.run(
            installer.install_url("https://example.com/lifecycle.zip", actor="probe")
        )
        removal = asyncio.run(ap.product_extensions.uninstall_skill("accept-lifecycle"))
        after_uninstall = _metadata_summary(meta, "accept-lifecycle")
        lifecycle_reinstall = asyncio.run(
            installer.install_url("https://example.com/lifecycle.zip", actor="probe")
        )
        after_reinstall = _metadata_summary(meta, "accept-lifecycle")
        add_case(
            "安装→卸载→重装（S-505）",
            expected="卸载清当前索引、保留版本历史；同名重装成功",
            passed=(
                lifecycle_install.get("installed") is True
                and removal.get("removed") is True
                and after_uninstall["meta_exists"] is False
                and after_uninstall["install_exists"] is False
                and after_uninstall["aliases"] == 0
                and after_uninstall["versions"] >= 1
                and lifecycle_reinstall.get("installed") is True
                and after_reinstall["meta_exists"] is True
            ),
            uninstall=removal,
            after_uninstall=after_uninstall,
            after_reinstall=after_reinstall,
            audit_actions=_actions(meta, "accept-lifecycle"),
        )

    passed = sum(1 for item in cases if item["pass"])
    return {
        "schema": "kb.skill-acceptance-probe/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "isolation": f"temporary data root: {_TMP}",
        "production_untouched": True,
        "summary": {"total": len(cases), "passed": passed, "failed": len(cases) - passed},
        "cases": cases,
    }


if __name__ == "__main__":
    report = main()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["summary"]["failed"] == 0 else 1)
