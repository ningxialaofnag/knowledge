"""A-02：入站运行时平台键必须与产品白名单/目录用的 manifest ID 一致。

审计复现：白名单存 ``telegram-omni``，入站 MessageContext 带 ``TelegramAdapter``，
旧 ``normalize_platform`` 得到 ``telegramadapter``，gate 判 ``not_in_allowlist``。
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from langbot.pkg.platform.botmgr import RuntimeBot
from langbot.pkg.product.channels import ProductChannelService, normalize_platform

KB_NEXT = Path(__file__).resolve().parents[2]
LANG = KB_NEXT / "src" / "langbot"
PLATFORM = LANG / "pkg" / "platform"
# botmgr.initialize() 明确排除的三个旧 source 清单（与统一适配器重名）。
EXCLUDED = {
    "pkg/platform/sources/http_bot.yaml",
    "pkg/platform/sources/websocket.yaml",
    "pkg/platform/sources/web_page_bot.yaml",
}


def _adapter_manifests() -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for path in sorted(PLATFORM.rglob("*.yaml")):
        manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or manifest.get("kind") != "MessagePlatformAdapter":
            continue
        rel = path.relative_to(LANG).as_posix()
        if rel in EXCLUDED:
            continue
        metadata = manifest.get("metadata") or {}
        python = ((manifest.get("execution") or {}).get("python") or {})
        name = str(metadata.get("name") or "")
        attr = str(python.get("attr") or "")
        assert name and attr, path
        rows.append((name, attr))
    return rows


def test_every_adapter_class_and_manifest_id_normalize_equal():
    rows = _adapter_manifests()
    assert len(rows) >= 35, f"只发现 {len(rows)} 个适配器清单"
    bad = [
        (name, attr, normalize_platform(name), normalize_platform(attr))
        for name, attr in rows
        if normalize_platform(attr) != normalize_platform(name)
    ]
    assert not bad, bad


def test_every_adapter_gate_accepts_listed_sender_by_manifest_id():
    rows = _adapter_manifests()
    bad = []
    for name, attr in rows:
        key = normalize_platform(name)
        decision = ProductChannelService.gate_decision(
            {"inbound_allowlist_json": {key: ["u1"]}, "feature_flags_json": {}},
            platform=attr,
            sender_id="u1",
            chat_type="private",
        )
        if decision.get("allowed") is not True:
            bad.append((name, attr, key, decision))
    assert not bad, bad


def test_telegram_manifest_allowlist_works_for_runtime_class():
    decision = ProductChannelService.gate_decision(
        {"inbound_allowlist_json": {"telegram-omni": ["u1"]}, "feature_flags_json": {}},
        platform="TelegramAdapter",
        sender_id="u1",
        chat_type="private",
    )
    assert decision["allowed"] is True
    assert decision["code"] == "allowed"
    assert normalize_platform("TelegramAdapter") == "telegram-omni"


def test_old_telegram_allowlist_key_still_matches_after_normalization():
    decision = ProductChannelService.gate_decision(
        {"inbound_allowlist_json": {"telegram": ["u1"]}, "feature_flags_json": {}},
        platform="TelegramAdapter",
        sender_id="u1",
        chat_type="private",
    )
    assert decision["allowed"] is True


@pytest.mark.parametrize(
    ("saved", "adapter_class", "expected"),
    [
        ("telegram-omni", "TelegramAdapter", "telegram-omni"),
        ("discord-omni", "DiscordAdapter", "discord-omni"),
        ("wecom-omni", "WecomAdapter", "wecom"),
        ("openclaw-weixin", "OpenClawWeixinAdapter", "wechat"),
    ],
)
def test_runtime_message_context_uses_saved_manifest_id(saved, adapter_class, expected):
    stub = SimpleNamespace(bot_entity=SimpleNamespace(adapter=saved))
    assert RuntimeBot._runtime_platform_id(stub, object()) == saved
    assert normalize_platform(RuntimeBot._runtime_platform_id(stub, object())) == expected
