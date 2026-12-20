from __future__ import annotations

import hashlib
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pytest

from langbot.pkg.product import files as files_module
from langbot.pkg.product.files import (
    INDEX_FILENAME,
    PRODUCTION_DATA_ROOT,
    ProductFileError,
    ProductFileService,
    resolve_root,
)

ARTIFACT_ID_RE = re.compile(r"^art_[0-9a-f]{32}$")
REQUIRED_KEYS = {
    "id",
    "artifact_id",
    "name",
    "path",
    "size",
    "sha256",
    "mime_type",
    "role",
    "conversation_id",
    "created_at",
}


def _write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _service(tmp_path: Path) -> ProductFileService:
    return ProductFileService(root=tmp_path / "langbot-data")


def test_put_path_registers_metadata_without_copying(tmp_path, monkeypatch):
    monkeypatch.delenv("KB_PROFILE", raising=False)
    source = _write(tmp_path / "outputs" / "报告.txt", "知识中枢输出\n".encode("utf-8"))
    service = _service(tmp_path)

    record = service.put_path(source, conversation_id="conv-1", role="output")

    assert REQUIRED_KEYS <= set(record)
    assert ARTIFACT_ID_RE.fullmatch(record["artifact_id"])
    assert record["id"] == record["artifact_id"]
    assert record["name"] == "报告.txt"
    assert record["path"] == str(source.resolve())
    assert record["size"] == source.stat().st_size
    assert record["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert record["mime_type"] == "text/plain"
    assert record["role"] == "output"
    assert record["conversation_id"] == "conv-1"
    parsed = datetime.fromisoformat(record["created_at"].replace("Z", "+00:00"))
    assert parsed.tzinfo is not None

    # 只登记元数据：不复制文件字节，索引下只有索引与锁文件。
    root_files = sorted(p.relative_to(service.root).as_posix() for p in service.root.rglob("*") if p.is_file())
    assert root_files == ["product_files/index.json", "product_files/index.lock"]
    assert source.read_bytes() == "知识中枢输出\n".encode("utf-8")


def test_index_persists_and_reloads(tmp_path):
    source = _write(tmp_path / "outputs" / "a.pdf", b"%PDF-1.4 fake")
    first = _service(tmp_path)
    record = first.put_path(source)

    index_path = first.root / "product_files" / INDEX_FILENAME
    assert index_path.is_file()
    payload = json.loads(index_path.read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert [item["artifact_id"] for item in payload["files"]] == [record["artifact_id"]]

    reopened = _service(tmp_path)
    assert reopened.get(record["id"]) == record
    assert reopened.get(record["artifact_id"]) == record
    assert reopened.list() == [record]
    assert reopened.list(conversation_id="missing") == []


def test_duplicate_registration_is_idempotent(tmp_path):
    source = _write(tmp_path / "outputs" / "notes.md", "# 标题\n".encode("utf-8"))
    service = _service(tmp_path)

    first = service.put_path(source, conversation_id="c1", role="output")
    second = service.put_path(source, conversation_id="c1", role="output")

    assert second == first
    assert len(service.list()) == 1

    # 同一文件换会话/角色各登记一条；同路径改内容生成新的 artifact_id。
    other_conv = service.put_path(source, conversation_id="c2", role="output")
    other_role = service.put_path(source, conversation_id="c1", role="input")
    assert other_conv["artifact_id"] != first["artifact_id"]
    assert other_role["artifact_id"] != first["artifact_id"]
    assert len(service.list()) == 3

    _write(source, b"# changed\n")
    changed = service.put_path(source, conversation_id="c1", role="output")
    assert changed["artifact_id"] != first["artifact_id"]
    assert changed["sha256"] == hashlib.sha256(b"# changed\n").hexdigest()
    assert len(service.list(conversation_id="c1", role="output")) == 2
    assert service.get(first["artifact_id"]) is not None
    # 只有同槽位（path+role+conversation）的旧记录被取代，其他槽位不受影响。
    assert "superseded_by" not in service.get(other_conv["artifact_id"])
    assert "superseded_by" not in service.get(other_role["artifact_id"])


def test_inplace_overwrite_supersedes_previous_record(tmp_path):
    """验收 M-1：doc_add_image 就地覆盖 doc_write 的同一 docx 后旧记录必须标为 superseded。"""
    docx = _write(tmp_path / "outputs" / "report.docx", b"v1-docx-bytes")
    service = _service(tmp_path)

    first = service.put_path(docx, conversation_id="conv-1", role="output")
    _write(docx, b"v2-docx-bytes-with-image")
    second = service.put_path(docx, conversation_id="conv-1", role="output")

    assert second["artifact_id"] != first["artifact_id"]
    assert second["path"] == first["path"]
    assert second["size"] == docx.stat().st_size
    assert second["sha256"] == hashlib.sha256(b"v2-docx-bytes-with-image").hexdigest()
    assert "superseded_by" not in second

    stale = service.get(first["artifact_id"])
    assert stale is not None
    assert stale["superseded_by"] == second["artifact_id"]
    assert stale["superseded_at"] == second["created_at"]
    assert datetime.fromisoformat(stale["superseded_at"].replace("Z", "+00:00")).tzinfo is not None
    # 旧记录的元数据保持登记时快照，便于追溯；磁盘当前内容由新 active 记录描述。
    assert stale["size"] == len(b"v1-docx-bytes")
    assert stale["sha256"] == hashlib.sha256(b"v1-docx-bytes").hexdigest()

    # list/get 仍能查到所有记录（含 superseded），status 区分总数与 active 数。
    rows = service.list(conversation_id="conv-1", role="output")
    assert [row["artifact_id"] for row in rows] == [first["artifact_id"], second["artifact_id"]]
    assert service.get(second["artifact_id"]) == second
    status = service.status()
    assert status["count"] == 2
    assert status["active"] == 1

    # 重新打开索引后 superseded 标记仍在。
    reopened = _service(tmp_path)
    assert reopened.get(first["artifact_id"])["superseded_by"] == second["artifact_id"]
    assert reopened.status()["active"] == 1


def test_three_overwrites_form_chain_and_keep_history(tmp_path):
    target = _write(tmp_path / "outputs" / "chain.txt", b"v1")
    service = _service(tmp_path)

    r1 = service.put_path(target, conversation_id="c", role="output")
    _write(target, b"v2")
    r2 = service.put_path(target, conversation_id="c", role="output")
    r1_after_r2 = service.get(r1["artifact_id"])
    _write(target, b"v3")
    r3 = service.put_path(target, conversation_id="c", role="output")

    r1_now = service.get(r1["artifact_id"])
    r2_now = service.get(r2["artifact_id"])
    assert r1_now["superseded_by"] == r2["artifact_id"]
    assert r2_now["superseded_by"] == r3["artifact_id"]
    assert "superseded_by" not in r3
    # 旧记录的后继链不被覆盖：r1 仍指向 r2，且 superseded_at 保持当时时间。
    assert r1_now["superseded_by"] != r3["artifact_id"]
    assert r1_now["superseded_at"] == r1_after_r2["superseded_at"]

    rows = service.list(conversation_id="c", role="output")
    assert [row["artifact_id"] for row in rows] == [r1["artifact_id"], r2["artifact_id"], r3["artifact_id"]]
    assert {row["sha256"] for row in rows} == {hashlib.sha256(v).hexdigest() for v in (b"v1", b"v2", b"v3")}
    status = service.status()
    assert status["count"] == 3
    assert status["active"] == 1


def test_same_content_repeat_is_idempotent_and_rollback_creates_new_record(tmp_path):
    target = _write(tmp_path / "outputs" / "rollback.txt", b"AAA")
    service = _service(tmp_path)

    a1 = service.put_path(target, conversation_id="c")
    assert service.put_path(target, conversation_id="c") == a1
    _write(target, b"BBB")
    b = service.put_path(target, conversation_id="c")
    assert b["artifact_id"] != a1["artifact_id"]

    # 内容回退到旧内容：不得返回已 superseded 的 a1，而是生成新记录并续链。
    _write(target, b"AAA")
    a2 = service.put_path(target, conversation_id="c")
    assert a2["artifact_id"] != a1["artifact_id"]
    assert a2["artifact_id"] != b["artifact_id"]
    assert a2["sha256"] == hashlib.sha256(b"AAA").hexdigest()
    assert service.get(a1["artifact_id"])["superseded_by"] == b["artifact_id"]
    assert service.get(b["artifact_id"])["superseded_by"] == a2["artifact_id"]
    assert "superseded_by" not in service.get(a2["artifact_id"])

    # 回退后的内容重复登记幂等返回当前新记录。
    assert service.put_path(target, conversation_id="c") == a2
    assert len(service.list(conversation_id="c")) == 3
    assert service.status()["active"] == 1


def test_concurrent_in_place_overwrites_keep_single_active_chain(tmp_path):
    target = tmp_path / "outputs" / "concurrent-overwrite.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    service = _service(tmp_path)
    barrier = threading.Barrier(8)
    write_lock = threading.Lock()

    def worker(index: int) -> dict:
        barrier.wait()
        payload = f"version-{index}".encode()
        with write_lock:
            target.write_bytes(payload)
        return service.put_path(target, conversation_id="c", role="output")

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(worker, range(8)))

    # 并发写后追加一个确定不同的新版本，保证至少有两条历史记录。
    _write(target, b"sentinel-final")
    final = service.put_path(target, conversation_id="c", role="output")

    rows = service.list(conversation_id="c", role="output")
    assert 2 <= len(rows) <= 9
    assert len({row["artifact_id"] for row in rows}) == len(rows)
    by_id = {row["artifact_id"]: row for row in rows}
    assert {result["artifact_id"] for result in results} <= set(by_id)
    active_rows = [row for row in rows if not row.get("superseded_by")]
    assert active_rows == [final]

    # 所有记录串成一条链：head 无前驱，每个节点的后继存在且最终走到 active。
    chain = {row["artifact_id"]: row["superseded_by"] for row in rows if row.get("superseded_by")}
    assert len(chain) == len(rows) - 1
    heads = [row_id for row_id in by_id if row_id not in set(chain.values())]
    assert heads == [rows[0]["artifact_id"]]
    visited = set()
    cursor = heads[0]
    while cursor in chain:
        assert cursor not in visited
        visited.add(cursor)
        assert chain[cursor] in by_id
        cursor = chain[cursor]
    assert cursor == final["artifact_id"]
    assert visited | {cursor} == set(by_id)
    status = service.status()
    assert status["ready"] is True
    assert status["count"] == len(rows)
    assert status["active"] == 1


def test_list_filters_limit_and_offset(tmp_path):
    service = _service(tmp_path)
    for index in range(3):
        service.put_path(_write(tmp_path / "out" / f"o{index}.bin", bytes([index])), conversation_id="out")
    service.put_path(_write(tmp_path / "in" / "i.bin", b"input"), conversation_id="in", role="input")

    assert len(service.list()) == 4
    assert [r["name"] for r in service.list(conversation_id="out")] == ["o0.bin", "o1.bin", "o2.bin"]
    assert [r["name"] for r in service.list(role="input")] == ["i.bin"]
    assert [r["name"] for r in service.list(limit=2)] == ["o0.bin", "o1.bin"]
    assert [r["name"] for r in service.list(limit=2, offset=2)] == ["o2.bin", "i.bin"]
    assert service.list(offset=99) == []
    with pytest.raises(ValueError):
        service.list(limit=-1)
    with pytest.raises(ValueError):
        service.list(offset=-1)


def test_missing_path_and_directory_raise(tmp_path):
    service = _service(tmp_path)

    with pytest.raises(FileNotFoundError):
        service.put_path(tmp_path / "nope.txt")
    with pytest.raises(IsADirectoryError):
        service.put_path(tmp_path)
    assert service.list() == []
    assert service.status()["count"] == 0


def test_mime_type_explicit_and_fallback(tmp_path):
    service = _service(tmp_path)
    explicit = service.put_path(_write(tmp_path / "x.data", b"x"), mime_type="application/x-custom")
    fallback = service.put_path(_write(tmp_path / "x.unknown-ext", b"y"))
    json_file = service.put_path(_write(tmp_path / "x.json", b"{}"))

    assert explicit["mime_type"] == "application/x-custom"
    assert fallback["mime_type"] == "application/octet-stream"
    assert json_file["mime_type"] == "application/json"


def test_unsupported_values_and_empty_role(tmp_path):
    service = _service(tmp_path)
    source = _write(tmp_path / "a.txt", b"a")
    with pytest.raises(ValueError):
        service.put_path(source, role="   ")
    with pytest.raises(ValueError):
        service.put_path(source, role="")
    assert service.put_path(source, conversation_id=None)["conversation_id"] is None


def test_concurrent_registration_is_thread_safe(tmp_path):
    service = _service(tmp_path)
    shared = _write(tmp_path / "out" / "shared.txt", b"shared")
    files_per_thread = 6
    threads = 8
    sources = [
        [_write(tmp_path / "out" / f"t{t}-{i}.txt", f"thread-{t}-{i}".encode()) for i in range(files_per_thread)]
        for t in range(threads)
    ]

    barrier = threading.Barrier(threads)

    def worker(thread_index: int) -> list[dict]:
        barrier.wait()
        results = [service.put_path(shared, conversation_id="shared")]
        for source in sources[thread_index]:
            results.append(service.put_path(source, conversation_id=f"conv-{thread_index}"))
        return results

    with ThreadPoolExecutor(max_workers=threads) as pool:
        nested = list(pool.map(worker, range(threads)))

    results = [record for group in nested for record in group]
    shared_ids = {group[0]["artifact_id"] for group in nested}
    assert len(shared_ids) == 1
    artifact_ids = [record["artifact_id"] for record in results]
    assert all(ARTIFACT_ID_RE.fullmatch(value) for value in artifact_ids)

    rows = service.list()
    expected = threads * files_per_thread + 1
    assert len(rows) == expected
    assert len({row["artifact_id"] for row in rows}) == expected
    assert len({row["path"] for row in rows}) == expected
    for row in rows:
        assert service.get(row["artifact_id"]) == row

    # 并发后索引仍是完整、可解析的 JSON，且没有残留临时文件。
    payload = json.loads(service.index_path.read_text(encoding="utf-8"))
    assert len(payload["files"]) == expected
    leftovers = [p.name for p in service.index_path.parent.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


def test_concurrent_reads_during_writes_never_see_torn_index(tmp_path):
    service = _service(tmp_path)
    stop = threading.Event()

    def reader() -> list[int]:
        seen = []
        while not stop.is_set():
            seen.append(len(service.list()))
            status = service.status()
            assert status["ready"] is True
            assert isinstance(status["count"], int)
        return seen

    with ThreadPoolExecutor(max_workers=4) as pool:
        readers = [pool.submit(reader) for _ in range(3)]
        for index in range(25):
            service.put_path(_write(tmp_path / "out" / f"r{index}.txt", f"r{index}".encode()))
        stop.set()
        counts = [count for future in readers for count in future.result()]

    assert counts and max(counts) <= 25
    assert len(service.list()) == 25


def test_status_reports_root_index_and_count(tmp_path):
    service = _service(tmp_path)
    status = service.status()
    assert status["ready"] is True
    assert status["root"] == str(service.root)
    assert status["index_path"] == str(service.root / "product_files" / INDEX_FILENAME)
    assert status["index_exists"] is False
    assert status["count"] == 0
    assert status["active"] == 0
    assert status["storage"] == "metadata-only"
    assert status["version"] == 1

    service.put_path(_write(tmp_path / "o.txt", b"o"))
    after = service.status()
    assert after["ready"] is True
    assert after["index_exists"] is True
    assert after["count"] == 1
    assert after["active"] == 1


def test_corrupt_index_fails_loudly_and_status_reports_not_ready(tmp_path):
    service = _service(tmp_path)
    source = _write(tmp_path / "o.txt", b"o")
    service.put_path(source)
    service.index_path.write_text("{not json", encoding="utf-8")

    with pytest.raises(ProductFileError):
        _service(tmp_path)
    status = service.status()
    assert status["ready"] is False
    assert "index_error" in status


def test_index_write_failure_keeps_previous_index_intact(tmp_path, monkeypatch):
    service = _service(tmp_path)
    first = service.put_path(_write(tmp_path / "a.txt", b"a"))

    def broken_replace(_src, _dst):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(files_module.os, "replace", broken_replace)
        with pytest.raises(OSError):
            service.put_path(_write(tmp_path / "b.txt", b"b"))

    assert service.list() == [first]
    assert payload_count(service) == 1
    assert [p.name for p in service.index_path.parent.iterdir() if p.name.endswith(".tmp")] == []


def payload_count(service: ProductFileService) -> int:
    return len(json.loads(service.index_path.read_text(encoding="utf-8"))["files"])


def test_from_env_and_explicit_root(tmp_path, monkeypatch):
    env_root = tmp_path / "env-root"
    monkeypatch.setenv("LANGBOT_DATA_ROOT", str(env_root))
    monkeypatch.delenv("KB_PROFILE", raising=False)

    service = ProductFileService.from_env()
    assert service.root == env_root
    assert service.status()["root"] == str(env_root)

    explicit = ProductFileService(root=tmp_path / "explicit")
    assert explicit.root == tmp_path / "explicit"
    assert explicit.root != env_root


def test_resolve_root_matches_product_settings_defaults(tmp_path, monkeypatch):
    dev_root = resolve_root(env={"KB_PROFILE": "dev"})
    assert dev_root.name == "langbot-data"
    assert dev_root.parent.name == "kb-next-dev"
    assert PRODUCTION_DATA_ROOT not in dev_root.parents and dev_root != PRODUCTION_DATA_ROOT

    prod_root = resolve_root(env={"KB_PROFILE": "prod"})
    assert prod_root == Path("/vol2/@appdata/trim.knowledgehub/rag-stack/data/product")

    custom = resolve_root(env={"LANGBOT_DATA_ROOT": str(tmp_path / "x")})
    assert custom == tmp_path / "x"
    assert resolve_root(root=tmp_path / "y", env={"LANGBOT_DATA_ROOT": str(tmp_path / "x")}) == tmp_path / "y"


def test_production_root_is_refused_outside_prod_profile(tmp_path, monkeypatch):
    monkeypatch.delenv("KB_PROFILE", raising=False)
    # 生产切换后 data/product 已真实存在；用一个不存在的子目录验证拒绝且不创建。
    guard_target = PRODUCTION_DATA_ROOT / "product" / "guard-should-not-exist"
    with pytest.raises(ProductFileError):
        ProductFileService(root=guard_target)
    assert not guard_target.exists()

    # prod 模式显式允许（只构造，不写入任何文件：用不存在的临时路径验证放行逻辑）。
    monkeypatch.setenv("KB_PROFILE", "prod")
    allowed = ProductFileService(root=tmp_path / "prod-sim")
    assert allowed.root == tmp_path / "prod-sim"


def test_does_not_write_production_data_root(tmp_path, monkeypatch):
    monkeypatch.delenv("KB_PROFILE", raising=False)
    production_before = _snapshot(PRODUCTION_DATA_ROOT)

    service = _service(tmp_path)
    record = service.put_path(_write(tmp_path / "out" / "safe.txt", b"safe"))
    service.get(record["id"])
    service.list()
    service.status()

    assert record["path"].startswith(str(tmp_path))
    assert service.root.is_relative_to(tmp_path)
    assert _snapshot(PRODUCTION_DATA_ROOT) == production_before


def _snapshot(path: Path) -> tuple:
    if not path.exists():
        return ("missing",)
    entries = []
    for child in sorted(path.iterdir()):
        try:
            stat = child.stat()
        except OSError:
            entries.append((child.name, None, None))
            continue
        entries.append((child.name, stat.st_mode, stat.st_mtime_ns))
    return tuple(entries)
