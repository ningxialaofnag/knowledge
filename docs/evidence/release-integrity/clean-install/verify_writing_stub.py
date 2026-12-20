#!/usr/bin/env python3
"""在隔离的 0.0.111 四组件栈上跑一次受控桩写作，并验证 5 个产物可下载。

只用 127.0.0.1 临时端口与本地模型桩，不联网、不读生产数据、不写生产目录。
运行前先按 run-isolated.sh 启动四组件；脚本会创建 provider/model、完成
Grill Me 访谈、确认写作、下载 5 个产物并逐项核对 SHA-256 和 ZIP 结构。
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

BASE = os.environ.get("KB_CLEAN_BASE", "http://127.0.0.1:19765").rstrip("/")
TMP = Path(os.environ.get("KB_CLEAN_TMP", "/tmp/kb-release-clean"))
STUB_PORT = int(os.environ.get("STUB_MODEL_PORT", "19780"))
STUB_URL = f"http://127.0.0.1:{STUB_PORT}"
STUB_SCRIPT = Path(__file__).with_name("stub_model_server.py")
PROVIDER_NAME = "stub-local"
MODEL_NAME = "deepseek-v4-flash"
EXPECTED_VERSION = "0.0.111"
TITLE = "关于举办2026年冬季安全生产培训的通知"
EXPECTED_FILES = 5
SOURCE_MATERIAL = (
    "主送各生产单位。为做好2026年冬季安全生产工作，提升安全管理人员和一线班组长的"
    "风险辨识、隐患排查和应急处置能力，经研究，决定举办2026年冬季安全生产培训。\n"
    "培训时间：2026年12月22日上午9:00。培训地点：办公楼三楼会议室。"
    "参训人员：各生产单位安全管理人员和一线班组长。\n"
    "培训内容：冬季安全生产形势分析、重点岗位风险辨识、隐患排查治理方法、"
    "典型事故案例警示和应急处置要点。\n"
    "请各单位明确一名负责人统筹组织，于2026年12月20日前将参训人员名单报送安全环保部，"
    "报送方式为电子邮件或纸质材料，名单应写明姓名、岗位和联系方式。"
    "参训人员应提前十分钟到场签到，不得迟到早退。\n"
    "联系人：张工；联系电话：020-12345678；报名邮箱：safe@example.com。"
)

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CHECKS: list[dict[str, object]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    CHECKS.append({"name": name, "ok": bool(ok), "detail": detail[:800]})
    print(("PASS " if ok else "FAIL ") + name + (f"：{detail}" if detail else ""), flush=True)


def request_json(method: str, path: str, payload: dict | None = None, timeout: float = 60):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    try:
        with OPENER.open(request, timeout=timeout) as response:
            body = response.read()
            return response.status, json.loads(body.decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        body = exc.read()
        try:
            parsed = json.loads(body.decode("utf-8") or "{}")
        except Exception:
            parsed = {"raw": body.decode("utf-8", "replace")[:800]}
        return exc.code, parsed


def request_bytes(path: str, timeout: float = 60):
    request = urllib.request.Request(BASE + path)
    with OPENER.open(request, timeout=timeout) as response:
        return response.status, dict(response.headers), response.read()


def direct_ok(url: str, timeout: float = 2.0) -> bool:
    try:
        with OPENER.open(url, timeout=timeout) as response:
            return response.status == 200
    except Exception:
        return False


def ensure_stub() -> subprocess.Popen | None:
    if direct_ok(STUB_URL + "/v1/models"):
        return None
    env = dict(os.environ)
    env["STUB_MODEL_PORT"] = str(STUB_PORT)
    env.setdefault("STUB_MODEL_LOG", str(TMP / "stub-model-requests.jsonl"))
    process = subprocess.Popen(
        [sys.executable, str(STUB_SCRIPT)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(100):
        if direct_ok(STUB_URL + "/v1/models"):
            return process
        if process.poll() is not None:
            raise RuntimeError("本地模型桩启动失败")
        time.sleep(0.1)
    process.terminate()
    raise RuntimeError("本地模型桩未在 10 秒内就绪")


def configure_model() -> tuple[str, str]:
    status, payload = request_json("GET", "/api/product/settings/models/providers")
    check("读取模型 provider 列表", status == 200, f"http={status}")
    providers = payload.get("providers") or []
    provider = next((row for row in providers if row.get("name") == PROVIDER_NAME), None)
    if provider is None:
        status, created = request_json(
            "POST",
            "/api/product/settings/models/providers",
            {
                "name": PROVIDER_NAME,
                "requester": "deepseek-chat-completions",
                "base_url": STUB_URL,
                "api_keys": ["sk-local-stub"],
            },
        )
        check("创建本地模型 provider", status in (200, 201), f"http={status} {created.get('message') or ''}")
        provider = created.get("provider") or {}
    else:
        if provider.get("base_url") != STUB_URL:
            status, updated = request_json(
                "PUT",
                f"/api/product/settings/models/providers/{provider['uuid']}",
                {"base_url": STUB_URL},
            )
            check("更新本地模型 provider 地址", status == 200, f"http={status} {updated.get('message') or ''}")
            provider = updated.get("provider") or provider
    provider_uuid = str(provider.get("uuid") or "")
    check("本地模型 provider 已就绪", bool(provider_uuid) and provider.get("base_url") == STUB_URL, provider_uuid)

    status, payload = request_json("GET", "/api/product/settings/models/llm")
    check("读取模型列表", status == 200, f"http={status}")
    models = payload.get("models") or []
    model = next(
        (row for row in models if row.get("provider_uuid") == provider_uuid and row.get("name") == MODEL_NAME),
        None,
    )
    if model is None:
        status, created = request_json(
            "POST",
            "/api/product/settings/models/llm",
            {
                "provider_uuid": provider_uuid,
                "name": MODEL_NAME,
                "abilities": ["func_call", "reasoning"],
                "extra_args": {},
            },
        )
        check("创建本地模型", status in (200, 201), f"http={status} {created.get('message') or ''}")
        model = created.get("model") or {}
    else:
        status, updated = request_json(
            "PUT",
            f"/api/product/settings/models/llm/{model['uuid']}",
            {"abilities": ["func_call", "reasoning"]},
        )
        check("校正本地模型能力", status == 200, f"http={status} {updated.get('message') or ''}")
        model = updated.get("model") or model
    model_uuid = str(model.get("uuid") or "")
    check("本地模型已就绪", bool(model_uuid), f"{model_uuid} {model.get('name') or ''}")

    status, payload = request_json(
        "POST", "/api/product/settings/models/default", {"model_uuid": model_uuid}
    )
    check(
        "隔离数据根默认模型指向本地桩",
        status == 200 and payload.get("default_model_uuid") == model_uuid,
        f"http={status} default={payload.get('default_model_uuid')}",
    )
    return provider_uuid, model_uuid


def stream_turn(text: str, *, session_id: str = "", prep_action: str = "", materials=None) -> list[dict]:
    payload = {
        "text": text,
        "source": "web",
        "retrieval": False,
        "session_id": session_id,
        "prep_action": prep_action,
        "materials": materials or [],
    }
    if MODEL_UUID:
        payload["writing_model_uuid"] = MODEL_UUID
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        BASE + "/api/chat/stream",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
    )
    events: list[dict] = []
    with OPENER.open(request, timeout=300) as response:
        for raw in response:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if not data or data == "[DONE]":
                continue
            try:
                events.append(json.loads(data))
            except json.JSONDecodeError:
                continue
    return events


def end_status(events: list[dict]) -> str:
    for event in reversed(events):
        if event.get("type") == "run_end":
            return str(event.get("status") or "")
    return ""


def event_error(events: list[dict]) -> str:
    for event in events:
        if event.get("type") == "error":
            return str(event.get("message") or "")[:500]
    return ""


def prep_status(events: list[dict]) -> dict:
    for event in reversed(events):
        if event.get("type") == "writing_prep":
            return event.get("prep") or {}
    return {}


def run_writing() -> dict:
    global MODEL_UUID
    material = [{"title": "培训安排", "source": "安全环保部", "text": SOURCE_MATERIAL}]
    first = stream_turn(
        "写一份关于举办2026年冬季安全生产培训的通知",
        materials=material,
    )
    session_event = next((event for event in first if event.get("type") == "session"), None)
    session_id = str((session_event or {}).get("session_id") or "")
    check(
        "首轮访谈返回 session 与问题",
        bool(session_id) and end_status(first) == "completed" and not event_error(first),
        event_error(first) or session_id,
    )
    check("首轮进入访谈阶段", prep_status(first).get("status") == "interviewing", str(prep_status(first)))

    second = stream_turn("两份都按推荐答案。", session_id=session_id, materials=material)
    check(
        "第二轮访谈要求确认理解",
        end_status(second) == "completed" and not event_error(second) and "确认" in "".join(
            str(event.get("text") or "") for event in second if event.get("type") == "text"
        ),
        event_error(second) or str(prep_status(second)),
    )

    third = stream_turn("是，按此确认需求，请整理方案。", session_id=session_id, materials=material)
    prep = prep_status(third)
    check(
        "方案/证据并行后待确认",
        end_status(third) == "completed" and not event_error(third) and prep.get("status") == "awaiting_confirm" and prep.get("plan_ready") is True,
        event_error(third) or f"status={prep.get('status')} plan_ready={prep.get('plan_ready')}",
    )

    started = time.monotonic()
    confirmed = stream_turn(
        "确认并开始写作",
        session_id=session_id,
        prep_action="confirm",
    )
    elapsed_ms = int((time.monotonic() - started) * 1000)
    files = [event for event in confirmed if event.get("type") == "file"]
    roles = [event for event in confirmed if event.get("type") == "role_progress"]
    failed_roles = [event for event in roles if event.get("state") == "failed"]
    completed_roles = {str(event.get("role") or "") for event in roles if event.get("state") == "completed"}
    required_roles = {"draft", "initial", "detailed", "revise", "final", "deliver"}
    check(
        "确认后写作完成并交付",
        end_status(confirmed) == "completed" and not event_error(confirmed),
        event_error(confirmed) or "run_end=completed",
    )
    check(
        "执行角色全部完成",
        not failed_roles and required_roles <= completed_roles,
        f"completed={sorted(completed_roles)} failed={[event.get('role') for event in failed_roles]}",
    )
    check("产出 5 个文件", len(files) == EXPECTED_FILES, f"count={len(files)}")

    cases_dir = Path(
        os.environ.get("KB_WRITING_CASES_DIR", str(TMP / "var/data/product/writing/cases"))
    )
    case = None
    for path in sorted(cases_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if str(data.get("conversation_id") or "") == session_id:
            case = data
            break
    check("找到本次写作 case", case is not None and case.get("status") == "delivered", str((case or {}).get("status")))
    if case is None:
        return {
            "ok": False,
            "session_id": session_id,
            "elapsed_ms": elapsed_ms,
            "checks": CHECKS,
        }

    deliverables = case.get("deliverables") or {}
    check("交付物登记 5 项", len(deliverables) == EXPECTED_FILES, ",".join(sorted(deliverables)))
    title = str((case.get("pack_record") or {}).get("title") or "")
    check("标题为单行正式标题", title == TITLE, title)
    docx = deliverables.get("docx") or {}
    check(
        "定稿文件名取正式标题",
        str(docx.get("name") or "") == f"{TITLE}_定稿.docx",
        str(docx.get("name") or ""),
    )

    downloads_dir = TMP / "downloads"
    downloads_dir.mkdir(parents=True, exist_ok=True)
    download_rows: list[dict] = []
    for kind, record in deliverables.items():
        name = str(record.get("name") or "")
        artifact_id = str(record.get("artifact_id") or "")
        expected_sha = str(record.get("sha256") or "")
        status, headers, data = request_bytes("/api/chat/file?artifact_id=" + urllib.parse.quote(artifact_id, safe=""))
        sha = hashlib.sha256(data).hexdigest()
        source_path = Path(str(record.get("path") or ""))
        source_sha = ""
        if source_path.is_file():
            source_sha = hashlib.sha256(source_path.read_bytes()).hexdigest()
        ok = (
            status == 200
            and bool(data)
            and sha == expected_sha
            and (not source_sha or source_sha == sha)
            and name
            and artifact_id
        )
        check(f"下载 {kind} 并校验 SHA-256", ok, f"http={status} bytes={len(data)} sha={sha[:16]}")
        if source_sha and source_sha != sha:
            check(f"下载 {kind} 与源文件一致", False, f"source={source_sha[:16]}")
        if name:
            (downloads_dir / name).write_bytes(data)
        download_rows.append(
            {
                "kind": kind,
                "name": name,
                "artifact_id": artifact_id,
                "http_status": status,
                "bytes": len(data),
                "sha256": sha,
                "matches_record": sha == expected_sha,
                "matches_source_file": bool(source_sha) and source_sha == sha,
            }
        )

    docx_bytes = next((downloads_dir / row["name"]).read_bytes() for row in download_rows if row["kind"] == "docx")
    try:
        with zipfile.ZipFile(io.BytesIO(docx_bytes)) as archive:
            names = set(archive.namelist())
            document_xml = archive.read("word/document.xml").decode("utf-8", "replace")
        check(
            "定稿 DOCX 结构有效且写有标题",
            "word/document.xml" in names and TITLE in document_xml,
            f"entries={len(names)} title_present={TITLE in document_xml}",
        )
    except Exception as exc:
        check("定稿 DOCX 结构有效且写有标题", False, str(exc))

    xlsx_bytes = next((downloads_dir / row["name"]).read_bytes() for row in download_rows if row["kind"] == "audit_xlsx")
    try:
        with zipfile.ZipFile(io.BytesIO(xlsx_bytes)) as archive:
            names = set(archive.namelist())
        check("合规差异核查表 XLSX 结构有效", "xl/workbook.xml" in names, f"entries={len(names)}")
    except Exception as exc:
        check("合规差异核查表 XLSX 结构有效", False, str(exc))

    for row in download_rows:
        if not str(row["name"]).endswith(".md"):
            continue
        try:
            text = (downloads_dir / row["name"]).read_text(encoding="utf-8")
            check(f"{row['name']} 为可读 UTF-8", bool(text.strip()), f"chars={len(text)}")
        except Exception as exc:
            check(f"{row['name']} 为可读 UTF-8", False, str(exc))

    return {
        "ok": all(item["ok"] for item in CHECKS),
        "session_id": session_id,
        "case_id": str(case.get("case_id") or ""),
        "title": title,
        "elapsed_ms": elapsed_ms,
        "files": download_rows,
        "checks": CHECKS,
    }


def main() -> int:
    global MODEL_UUID
    parsed = urllib.parse.urlparse(BASE)
    if parsed.hostname not in {"127.0.0.1", "localhost"}:
        raise SystemExit(f"拒绝非本机隔离入口：{BASE}")
    if parsed.port in {8765, 8766, 8770, 8771}:
        raise SystemExit(f"拒绝使用生产端口：{BASE}")
    MODEL_UUID = ""
    stub = ensure_stub()
    try:
        status, about = request_json("GET", "/api/about")
        status2, product = request_json("GET", "/api/product/status")
        check(
            "隔离栈版本统一为 0.0.111",
            status == 200 and status2 == 200 and about.get("version") == EXPECTED_VERSION and product.get("version") == EXPECTED_VERSION,
            f"old={about.get('version')} agent={product.get('version')}",
        )
        provider_uuid, MODEL_UUID = configure_model()
        result = run_writing()
        result.update(
            {
                "base": BASE,
                "provider_uuid": provider_uuid,
                "model_uuid": MODEL_UUID,
                "finished_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
        result["ok"] = all(item["ok"] for item in CHECKS)
        output = Path(os.environ.get("KB_WRITING_RESULT", str(TMP / "writing-stub-result.json")))
        output.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"ok": result["ok"], "session_id": result.get("session_id"), "case_id": result.get("case_id"), "result": str(output)}, ensure_ascii=False))
        return 0 if result["ok"] else 1
    finally:
        if stub is not None:
            stub.terminate()
            try:
                stub.wait(timeout=5)
            except subprocess.TimeoutExpired:
                stub.kill()


if __name__ == "__main__":
    raise SystemExit(main())
