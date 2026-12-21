#!/usr/bin/env python3
"""受控的本地模型桩：仅用于隔离环境验证写作流水线与产物下载。

提供 OpenAI 兼容的 /chat/completions（流式与非流式）。依据请求中的角色提示词
返回确定性的访谈状态、方案、证据、正文、审查与终审 JSON。不会联网。
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("STUB_MODEL_PORT", "19780"))
LOG = os.environ.get("STUB_MODEL_LOG", "/tmp/kb-release-clean/stub-model-requests.jsonl")
LOCK = threading.Lock()
COUNTER = {"interview": 0, "request": 0}

DRAFT = """各生产单位：

【小节】通知缘由
为做好2026年冬季安全生产工作，提升各单位安全管理人员和一线班组长的风险辨识、隐患排查和应急处置能力，经研究，决定举办2026年冬季安全生产培训。现将有关安排通知如下。

【小节】有关事项
一、培训时间：2026年12月22日上午9:00。
二、培训地点：办公楼三楼会议室。
三、参训人员：各生产单位安全管理人员和一线班组长，由各单位按名额组织参加。
四、培训内容：冬季安全生产形势分析、重点岗位风险辨识、隐患排查治理方法、典型事故案例警示和应急处置要点。
五、有关要求：参训人员应按时到场，遵守培训纪律，不得无故缺席。

【小节】工作要求
一、各单位要高度重视本次培训，明确一名负责人统筹组织，提前做好参训人员安排，确保培训覆盖到重点岗位。
二、请各单位于2026年12月20日前将参训人员名单报送安全环保部，报送方式为电子邮件或纸质材料，名单应写明姓名、岗位和联系方式。
三、参训人员应提前十分钟到场签到，培训期间不得迟到早退；因特殊原因不能参加的，应提前向本单位负责人报告，并由本单位统一说明。
四、各单位要结合本次培训内容，组织开展一次岗位风险自查，对发现的问题及时整改，并把整改情况纳入日常安全管理。

【小节】联系方式
联系人：张工
联系电话：020-12345678
报名邮箱：safe@example.com
请各单位按时做好名单报送和参训组织工作。
"""

PLAN = {
    "title": "关于举办2026年冬季安全生产培训的通知",
    "central_message": "请各生产单位于2026年12月20日前报送参训名单，并按安排参加12月22日的冬季安全生产培训。",
    "reader_action": "各单位按要求组织人员参加培训，并在截止时间前报送名单。",
    "sections": [
        {"title": "通知缘由", "goal": "说明举办培训的背景和目的", "key_points": ["冬季安全生产", "提升培训覆盖面"], "evidence_needs": [], "target_words": 90},
        {"title": "有关事项", "goal": "写清培训时间、地点、人员和内容", "key_points": ["时间地点", "参训人员", "培训内容"], "evidence_needs": ["用户提供的培训安排"], "target_words": 180},
        {"title": "工作要求", "goal": "写清组织责任、报名时限和报送方式", "key_points": ["明确负责人", "12月20日前报送名单", "签到和纪律要求"], "evidence_needs": ["用户提供的时限与联系人"], "target_words": 180},
        {"title": "联系方式", "goal": "提供联系人、电话和邮箱", "key_points": ["联系人张工", "联系电话和邮箱"], "evidence_needs": ["用户提供的联系方式"], "target_words": 60},
    ],
    "must_include": ["培训时间", "培训地点", "12月20日前报送名单", "联系人"],
    "must_avoid": ["编造未提供的培训内容", "使用占位符"],
    "risks": [],
    "open_questions": [],
}

EVIDENCE = {
    "summary": "用户提供的培训安排覆盖时间、地点、报名时限和联系方式，证据足以支撑本通知。",
    "items": [
        {"claim": "培训于2026年12月22日上午9:00举办", "quote": "定于2026年12月22日上午9:00举办培训", "source": "用户提供的培训安排", "locator": "培训安排", "date": "2026-12-21", "confidence": "high"},
        {"claim": "培训地点为办公楼三楼会议室", "quote": "在办公楼三楼会议室举办培训", "source": "用户提供的培训安排", "locator": "培训安排", "date": "2026-12-21", "confidence": "high"},
        {"claim": "名单于2026年12月20日前报送", "quote": "请于2026年12月20日前报送名单", "source": "用户提供的培训安排", "locator": "培训安排", "date": "2026-12-21", "confidence": "high"},
        {"claim": "联系人张工及联系电话", "quote": "联系人：张工；联系电话：020-12345678", "source": "用户提供的培训安排", "locator": "培训安排", "date": "2026-12-21", "confidence": "high"},
    ],
    "gaps": [],
    "conflicts": [],
}


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                parts.append(str(item.get("text") or ""))
            else:
                parts.append(str(getattr(item, "text", "") or ""))
        return "".join(parts)
    return str(content or "")


def _messages_text(payload: dict) -> str:
    rows = []
    for message in payload.get("messages") or []:
        if isinstance(message, dict):
            rows.append(_text(message.get("content")))
    return "\n".join(rows)


def _role(text: str) -> str:
    checks = [
        ("合规审查专家", "compliance"),
        ("你是知识中枢的「写作需求访谈官」", "interview"),
        ("你是知识中枢的「写作方案架构师」", "plan"),
        ("你是知识中枢的「证据资料官」", "evidence"),
        ("你是知识中枢的「结构审校官」", "initial"),
        ("你是知识中枢的「事实审校官」", "detailed"),
        ("你是知识中枢的「终审官」", "final"),
        ("你是知识中枢的「修订润色官」", "revise"),
        ("你是知识中枢的「主笔」", "draft"),
    ]
    for marker, role in checks:
        if marker in text:
            return role
    return "unknown"


def _interview_state(answer_rounds: int, text: str) -> str:
    brief = {
        "task": "写一份关于举办2026年冬季安全生产培训的通知，发给各生产单位。",
        "doc_type": "通知",
        "audience": "各生产单位",
        "purpose": "部署2026年冬季安全生产培训，组织人员参加并报送名单。",
        "reader_action": "各单位组织人员参加培训，并在2026年12月20日前报送名单。",
        "must_include": ["培训时间", "培训地点", "报送时限", "联系人"],
        "must_avoid": ["编造未提供的事实", "使用占位符"],
        "length": "约600字",
        "tone": "庄重、简明、可执行",
        "format": "通知",
        "evidence_queries": [],
        "open_questions": [],
    }
    ready = answer_rounds >= 1
    if not ready:
        frontier = ["这份通知的主送范围是否按“各生产单位”拟定？", "培训安排是否按用户提供的日期、地点和联系人执行？"]
        visible = (
            "Q1 这份通知的主送范围是否按“各生产单位”拟定？推荐回答：是。\n"
            "Q2 培训安排是否按用户提供的日期、地点和联系人执行？推荐回答：是。"
        )
    else:
        frontier = []
        visible = "需求已确认，正在整理写作方案。"
    state = {"ready": ready, "frontier": frontier, "brief": brief}
    return visible + "\n【访谈状态】\n" + json.dumps(state, ensure_ascii=False)


def _answer(role: str, text: str) -> str:
    if role == "interview":
        match = re.search(r"【已完成问答轮次】\s*(\d+)", text)
        rounds = int(match.group(1)) if match else COUNTER["interview"]
        with LOCK:
            COUNTER["interview"] += 1
        return _interview_state(rounds, text)
    if role == "plan":
        return json.dumps(PLAN, ensure_ascii=False)
    if role == "evidence":
        return json.dumps(EVIDENCE, ensure_ascii=False)
    if role == "draft":
        return DRAFT
    if role in {"initial", "detailed"}:
        return json.dumps({"issues": []}, ensure_ascii=False)
    if role == "revise":
        return json.dumps({"revised": DRAFT, "changes": []}, ensure_ascii=False)
    if role == "final":
        return json.dumps(
            {
                "items": [
                    {"name": "文种要素齐全", "verdict": "pass", "note": "通知缘由、有关事项、工作要求、联系方式齐全。"},
                    {"name": "时限与报送要求明确", "verdict": "pass", "note": "2026年12月20日前报送名单，联系人和报送方式明确。"},
                    {"name": "数据与口径一致", "verdict": "pass", "note": "时间、地点与素材一致。"},
                    {"name": "引用与依据可核对", "verdict": "pass", "note": "事实来自用户提供的培训安排。"},
                ],
                "verdict": "pass",
            },
            ensure_ascii=False,
        )
    if role == "compliance":
        return "[]"
    return "模型桩：已收到。"


def _log(entry: dict) -> None:
    with LOCK:
        with open(LOG, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send_json(self, payload: dict, status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.rstrip("/").endswith("/models"):
            self._send_json({"object": "list", "data": [{"id": "deepseek-v4-flash", "object": "model"}]})
            return
        self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            payload = {}
        if self.path.rstrip("/").endswith("/models"):
            self._send_json({"object": "list", "data": [{"id": "deepseek-v4-flash", "object": "model"}]})
            return
        if not self.path.endswith("/chat/completions"):
            self.send_error(404)
            return
        text = _messages_text(payload)
        role = _role(text)
        content = _answer(role, text)
        model = str(payload.get("model") or "deepseek-v4-flash")
        stream = bool(payload.get("stream"))
        with LOCK:
            COUNTER["request"] += 1
            request_no = COUNTER["request"]
        _log(
            {
                "request": request_no,
                "role": role,
                "stream": stream,
                "path": self.path,
                "model": model,
                "messages": len(payload.get("messages") or []),
                "text_head": text[:260],
            }
        )
        chunk_id = f"chatcmpl-stub-{request_no}"
        created = int(time.time())
        if not stream:
            self._send_json(
                {
                    "id": chunk_id,
                    "object": "chat.completion",
                    "created": created,
                    "model": model,
                    "choices": [
                        {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
                    ],
                    "usage": {"prompt_tokens": max(1, len(text) // 4), "completion_tokens": max(1, len(content) // 4), "total_tokens": max(1, (len(text) + len(content)) // 4)},
                }
            )
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

        def emit(delta: dict, finish: str | None = None) -> None:
            event = {
                "id": chunk_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model,
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            }
            self.wfile.write(("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8"))
            self.wfile.flush()

        emit({"role": "assistant", "content": ""})
        size = 180
        for index in range(0, len(content), size):
            emit({"content": content[index : index + size]})
        emit({}, "stop")
        usage = {
            "prompt_tokens": max(1, len(text) // 4),
            "completion_tokens": max(1, len(content) // 4),
            "total_tokens": max(1, (len(text) + len(content)) // 4),
        }
        self.wfile.write(("data: " + json.dumps({"id": chunk_id, "object": "chat.completion.chunk", "created": created, "model": model, "choices": [], "usage": usage}, ensure_ascii=False) + "\n\n").encode("utf-8"))
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"stub model listening on 127.0.0.1:{PORT}", flush=True)
    server.serve_forever()
