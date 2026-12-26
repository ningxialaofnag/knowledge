"""产品层文件产物登记：第 5 步的最小前置实现，第 14 步由 ArtifactService 持久化字节。

登记语义（t5 / 验收 M-1 收口）：
- 以 ``(path, role, conversation_id)`` 作为一个“文件槽位”；每个槽位同一时刻只有一条
  未 superseded 的 active 记录（当前版本）；
- 同一槽位内容变化（``sha256``/``size`` 不同）时，``put_path`` 追加一条新记录，并把该槽位
  原有的 active 记录标记为 ``superseded_by=<新 artifact_id>``、``superseded_at=<UTC 时间>``；
  已被 superseded 的旧记录不再改动，形成 A→B→C 的历史链，不覆盖历史；
- 幂等判定只匹配 active（未 superseded）且 path/role/conversation/sha256/size 全等的记录；
  内容回退到旧版本时生成新记录，不会重新激活或返回旧的 superseded 记录；
- ``get``/``list`` 返回所有记录（含 superseded），调用方用 ``superseded_by`` 区分当前与历史；
- ``status()["count"]`` 仍是总记录数（兼容旧口径），另给 ``status()["active"]`` 表示当前版本数。

边界（第 5 步）：
- 只做元数据登记，不复制、不改写文件字节；``path`` 保留原始绝对路径供第 14 步迁移；
- 不依赖数据库；索引是 ``<root>/product_files/index.json``，写入走临时文件 + ``os.replace``；
- 线程安全（进程内 ``RLock``）且多进程安全（``index.lock`` 上的 ``flock``）；
- ``artifact_id`` 采用 LangBot ArtifactService 同形格式 ``art_<32 位十六进制>``，
  第 14 步创建真实 Artifact 后把索引里的 ``artifact_id`` 换成 ArtifactService 返回的 ID 即可；
- 默认不写生产数据根（``KB_PROFILE=prod`` 时才允许指向生产数据根）。

与第 14 步的衔接：
- ``put_path`` 生成的记录含 ``id/artifact_id/name/path/size/sha256/mime_type/role/
  conversation_id/created_at``（历史记录另有 ``superseded_by/superseded_at``）；第 14 步的
  ``ArtifactService`` 应在登记的同时把字节写入内容寻址存储，并把真实 Artifact ID 回填到
  ``product_file_refs``/索引；回填或替换 ``artifact_id`` 时须同步 ``superseded_by`` 引用，
  或保留“旧 ID → 新 Artifact ID”的映射，避免历史链断裂；
- 本步只存元数据：旧版本被就地覆盖后，其原始字节可能已不在磁盘。若需保留历史版本字节，
  必须在每次 ``put_path`` 时即持久化（ArtifactService 负责），不能事后按 ``path`` 补读；
  只迁移 active 记录时可按 ``path`` 读字节并用 ``sha256``/``size`` 校验后再创建 Artifact；
- 本模块不启动任何 HTTP/服务，不调用旧 8766/MCP。
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import mimetypes
import os
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

from kb_core import rag_utils as ru

from .settings import repo_root

INDEX_DIRNAME = "product_files"
INDEX_FILENAME = "index.json"
LOCK_FILENAME = "index.lock"
ARTIFACT_DIRNAME = "artifacts"
INDEX_VERSION = 1
ARTIFACT_ID_PREFIX = "art_"
HASH_CHUNK_SIZE = 1024 * 1024
DEFAULT_MIME_TYPE = "application/octet-stream"
MAX_UPLOAD_BYTES = 30 * 1024 * 1024
PRODUCTION_DATA_ROOT = repo_root().parent / "data"


class ProductFileError(RuntimeError):
    """文件登记索引损坏、参数非法或指向受保护的生产数据根。"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _default_dev_root() -> Path:
    return repo_root().parent / "kb-next-dev"


def resolve_root(root: str | os.PathLike[str] | None = None, env: Mapping[str, str] | None = None) -> Path:
    """解析登记根：显式 root > ``LANGBOT_DATA_ROOT`` > 与 ProductSettings 一致的默认根。"""
    env = os.environ if env is None else env
    if root is not None:
        return Path(root).expanduser()
    configured = env.get("LANGBOT_DATA_ROOT")
    if configured:
        return Path(configured).expanduser()
    profile = (env.get("KB_PROFILE") or "dev").strip().lower()
    if profile == "prod":
        kb_root = Path(env.get("KB_ROOT") or repo_root().parent).expanduser()
        return kb_root / "data" / "product"
    return _default_dev_root() / "langbot-data"


def _guard_not_production(root: Path, env: Mapping[str, str]) -> None:
    profile = (env.get("KB_PROFILE") or "dev").strip().lower()
    if profile == "prod":
        return
    resolved = root.resolve()
    production = PRODUCTION_DATA_ROOT.resolve()
    if resolved == production or production in resolved.parents:
        raise ProductFileError(f"非 prod 模式禁止把文件登记根指向生产数据根：{root}")


class ProductFileService:
    """文件产物元数据登记服务（线程安全、无数据库、原子索引）。"""

    def __init__(
        self,
        root: str | os.PathLike[str] | None = None,
        *,
        env: Mapping[str, str] | None = None,
    ) -> None:
        env = os.environ if env is None else env
        self._env = dict(env)
        self._root = resolve_root(root, env)
        _guard_not_production(self._root, env)
        self._index_dir = self._root / INDEX_DIRNAME
        self._index_path = self._index_dir / INDEX_FILENAME
        self._lock_path = self._index_dir / LOCK_FILENAME
        self._lock = threading.RLock()
        self._index_dir.mkdir(parents=True, exist_ok=True)
        # 启动时校验既有索引，损坏就明确报错而不是静默丢历史。
        with self._guard(exclusive=False):
            self._load()

    # ------------------------------------------------------------------ 基本属性
    @property
    def root(self) -> Path:
        return self._root

    @property
    def index_path(self) -> Path:
        return self._index_path

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "ProductFileService":
        """按 ``LANGBOT_DATA_ROOT``（或默认开发根）创建服务。"""
        return cls(env=env)

    # ------------------------------------------------------------------ 锁与索引
    @contextlib.contextmanager
    def _guard(self, *, exclusive: bool = True) -> Iterator[None]:
        with self._lock:
            self._index_dir.mkdir(parents=True, exist_ok=True)
            fd = os.open(self._lock_path, os.O_RDWR | os.O_CREAT, 0o600)
            try:
                # Windows 的 msvcrt 没有共享锁；读写都用排他锁保证索引不坏。
                ru.lock_fd(fd, blocking=True)
                try:
                    yield
                finally:
                    ru.unlock_fd(fd)
            finally:
                os.close(fd)

    def _load(self) -> list[dict[str, Any]]:
        if not self._index_path.exists():
            return []
        try:
            raw = self._index_path.read_text(encoding="utf-8")
            payload = json.loads(raw)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise ProductFileError(f"文件登记索引无法解析：{self._index_path}（{e}）") from e
        if not isinstance(payload, dict):
            raise ProductFileError(f"文件登记索引格式错误：{self._index_path}")
        version = payload.get("version")
        if version != INDEX_VERSION:
            raise ProductFileError(f"文件登记索引版本不支持：{version!r}（{self._index_path}）")
        files = payload.get("files")
        if not isinstance(files, list) or any(not isinstance(item, dict) for item in files):
            raise ProductFileError(f"文件登记索引 files 字段格式错误：{self._index_path}")
        for item in files:
            for key in ("id", "artifact_id", "name", "path", "size", "sha256"):
                if key not in item:
                    raise ProductFileError(f"文件登记记录缺少字段 {key}：{self._index_path}")
        return files

    def _store(self, files: list[dict[str, Any]]) -> None:
        payload = {
            "version": INDEX_VERSION,
            "updated_at": _utc_now(),
            "files": files,
        }
        data = json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(prefix=".index-", suffix=".tmp", dir=str(self._index_dir))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, self._index_path)
            # Windows 不能 os.open() 一个目录（PermissionError），也不支持目录 fsync；
            # 索引文件本身已 fsync + os.replace；这里的目录 fsync 仅在能做的平台做。
            try:
                dir_fd = os.open(self._index_dir, os.O_RDONLY)
            except OSError:
                dir_fd = None
            if dir_fd is not None:
                try:
                    os.fsync(dir_fd)
                except OSError:
                    pass
                finally:
                    os.close(dir_fd)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
            raise

    # ------------------------------------------------------------------ 登记
    @staticmethod
    def _digest(path: Path) -> tuple[int, str]:
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(HASH_CHUNK_SIZE)
                if not chunk:
                    break
                digest.update(chunk)
                size += len(chunk)
        return size, digest.hexdigest()

    @staticmethod
    def _normalize_name(path: Path) -> str:
        return path.name or "file"

    @staticmethod
    def _guess_mime(name: str, mime_type: str | None) -> str:
        if mime_type:
            return str(mime_type)
        guessed, _encoding = mimetypes.guess_type(name)
        return guessed or DEFAULT_MIME_TYPE

    @staticmethod
    def _safe_name(name: str) -> str:
        """只保留文件名本身（去掉路径与控制字符），超长截断。"""
        candidate = os.path.basename(str(name or "").replace("\\", "/")).strip()
        candidate = "".join(ch for ch in candidate if ch >= " " and ch != "\x7f")
        if not candidate or candidate in {".", ".."}:
            raise ValueError("文件名不能为空")
        if len(candidate) > 255:
            stem, suffix = os.path.splitext(candidate)
            suffix = suffix[:32]
            candidate = stem[: 255 - len(suffix)] + suffix
        return candidate

    @staticmethod
    def _artifact_relpath(sha256: str) -> str:
        return f"{ARTIFACT_DIRNAME}/{sha256[:2]}/{sha256}"

    def _store_bytes_file(self, data: bytes, sha256: str) -> str:
        """内容寻址落盘；已存在同内容文件时不重写。返回相对根目录的 content_ref。"""
        relpath = self._artifact_relpath(sha256)
        target = self._root / relpath
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            fd, tmp_name = tempfile.mkstemp(prefix=".artifact-", suffix=".tmp", dir=str(target.parent))
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp_name, target)
            except BaseException:
                with contextlib.suppress(OSError):
                    os.unlink(tmp_name)
                raise
        return relpath

    def _bytes_from_record(self, record: dict[str, Any]) -> bytes:
        """优先读已持久化的 artifact 字节；元数据-only 旧记录回退到原路径。"""
        content_ref = str(record.get("content_ref") or "")
        expected = str(record.get("sha256") or "")
        if content_ref:
            path = self._root / content_ref
            if not path.is_file():
                raise ProductFileError(f"文件内容不存在：{content_ref}")
            data = path.read_bytes()
        else:
            raw_path = str(record.get("path") or "")
            if not raw_path or not os.path.isabs(raw_path) or not os.path.isfile(raw_path):
                raise ProductFileError("文件内容不可用")
            data = Path(raw_path).read_bytes()
        if expected and hashlib.sha256(data).hexdigest() != expected:
            raise ProductFileError("文件内容校验失败")
        return data

    @staticmethod
    def _find_existing(
        files: list[dict[str, Any]],
        *,
        path: str,
        conversation_id: str | None,
        role: str,
        sha256: str,
        size: int,
    ) -> dict[str, Any] | None:
        for item in files:
            if (
                not item.get("superseded_by")
                and item.get("path") == path
                and item.get("conversation_id") == conversation_id
                and item.get("role") == role
                and item.get("sha256") == sha256
                and item.get("size") == size
            ):
                return item
        return None

    @staticmethod
    def _supersede_active(
        files: list[dict[str, Any]],
        *,
        path: str,
        conversation_id: str | None,
        role: str,
        successor_id: str,
        when: str,
    ) -> list[str]:
        """把同一槽位仍为 active 的旧记录标记为 superseded；已 superseded 的记录不动。"""
        marked: list[str] = []
        for item in files:
            if item.get("superseded_by"):
                continue
            if (
                item.get("path") == path
                and item.get("conversation_id") == conversation_id
                and item.get("role") == role
            ):
                item["superseded_by"] = successor_id
                item["superseded_at"] = when
                marked.append(str(item.get("artifact_id")))
        return marked

    @staticmethod
    def _new_artifact_id(files: list[dict[str, Any]]) -> str:
        existing = {item.get("artifact_id") for item in files} | {item.get("id") for item in files}
        while True:
            candidate = ARTIFACT_ID_PREFIX + uuid.uuid4().hex
            if candidate not in existing:
                return candidate

    def put_path(
        self,
        path: str | os.PathLike[str],
        *,
        conversation_id: str | None = None,
        role: str = "output",
        mime_type: str | None = None,
        persist: bool = False,
    ) -> dict[str, Any]:
        """登记一个已存在的文件产物，返回当前 active 记录。

        同槽位内容未变且存在 active 记录时幂等返回该记录；内容变化时追加新记录，
        并把该槽位原 active 记录标记为 superseded（见模块 docstring）。
        ``persist=True`` 时同时把字节写入 ``artifacts/`` 内容寻址存储，供重启后下载；
        默认保持第 5 步的「只登记元数据」口径。
        """
        source = Path(path).expanduser()
        try:
            resolved = source.resolve(strict=True)
        except FileNotFoundError:
            raise FileNotFoundError(f"待登记的文件不存在：{source}") from None
        if not resolved.is_file():
            raise IsADirectoryError(f"待登记的路径不是普通文件：{resolved}")

        role_value = "output" if role is None else str(role)
        if not role_value.strip():
            raise ValueError("role 不能为空")
        conversation_value = None if conversation_id is None else str(conversation_id)

        size, sha256 = self._digest(resolved)
        name = self._normalize_name(resolved)
        mime = self._guess_mime(name, mime_type)
        path_value = str(resolved)

        with self._guard(exclusive=True):
            files = self._load()
            existing = self._find_existing(
                files,
                path=path_value,
                conversation_id=conversation_value,
                role=role_value,
                sha256=sha256,
                size=size,
            )
            if existing is not None:
                if persist and not existing.get("content_ref"):
                    content_ref = self._store_bytes_file(resolved.read_bytes(), sha256)
                    existing["content_ref"] = content_ref
                    existing["stored"] = True
                    self._store(files)
                return dict(existing)
            artifact_id = self._new_artifact_id(files)
            now = _utc_now()
            self._supersede_active(
                files,
                path=path_value,
                conversation_id=conversation_value,
                role=role_value,
                successor_id=artifact_id,
                when=now,
            )
            record = {
                "id": artifact_id,
                "artifact_id": artifact_id,
                "name": name,
                "path": path_value,
                "size": size,
                "sha256": sha256,
                "mime_type": mime,
                "role": role_value,
                "conversation_id": conversation_value,
                "created_at": now,
            }
            if persist:
                record["content_ref"] = self._store_bytes_file(resolved.read_bytes(), sha256)
                record["stored"] = True
            files.append(record)
            self._store(files)
            return dict(record)

    def put_bytes(
        self,
        name: str,
        data: bytes,
        *,
        conversation_id: str | None = None,
        role: str = "input",
        mime_type: str | None = None,
        artifact_id: str | None = None,
    ) -> dict[str, Any]:
        """登记上传/迁移的字节内容并写入内容寻址存储。

        同一会话、角色、文件名且内容未变时幂等返回 active 记录；内容变化时追加并
        supersede 旧记录，历史字节仍可按 artifact_id 读取。
        """
        if not isinstance(data, (bytes, bytearray)):
            raise ValueError("文件内容必须是 bytes")
        payload = bytes(data)
        if len(payload) > MAX_UPLOAD_BYTES:
            raise ProductFileError(f"文件超过 {MAX_UPLOAD_BYTES // (1024 * 1024)}MB")
        safe_name = self._safe_name(name)
        role_value = str(role or "").strip()
        if not role_value:
            raise ValueError("role 不能为空")
        conversation_value = None if conversation_id is None else str(conversation_id)
        sha256 = hashlib.sha256(payload).hexdigest()
        size = len(payload)
        mime = self._guess_mime(safe_name, mime_type)
        path_value = f"artifact://{safe_name}"

        with self._guard(exclusive=True):
            files = self._load()
            existing = self._find_existing(
                files,
                path=path_value,
                conversation_id=conversation_value,
                role=role_value,
                sha256=sha256,
                size=size,
            )
            if existing is not None and not existing.get("content_ref"):
                existing["content_ref"] = self._store_bytes_file(payload, sha256)
                existing["stored"] = True
                self._store(files)
            if existing is not None:
                return dict(existing)
            new_id = str(artifact_id or "").strip() or self._new_artifact_id(files)
            known = {item.get("artifact_id") for item in files} | {item.get("id") for item in files}
            if new_id in known:
                raise ProductFileError(f"artifact_id 已存在：{new_id}")
            now = _utc_now()
            self._supersede_active(
                files,
                path=path_value,
                conversation_id=conversation_value,
                role=role_value,
                successor_id=new_id,
                when=now,
            )
            content_ref = self._store_bytes_file(payload, sha256)
            record = {
                "id": new_id,
                "artifact_id": new_id,
                "name": safe_name,
                "path": path_value,
                "size": size,
                "sha256": sha256,
                "mime_type": mime,
                "role": role_value,
                "conversation_id": conversation_value,
                "created_at": now,
                "content_ref": content_ref,
                "stored": True,
            }
            files.append(record)
            self._store(files)
            return dict(record)

    def read_bytes(self, file_id: str) -> tuple[dict[str, Any], bytes]:
        """按 id/artifact_id 读取字节；不存在抛 ProductFileError。"""
        record = self.get(file_id)
        if record is None:
            raise ProductFileError("文件不存在")
        return record, self._bytes_from_record(record)

    # ------------------------------------------------------------------ 查询
    def get(self, file_id: str) -> dict[str, Any] | None:
        """按 ``id`` 或 ``artifact_id`` 查询（含 superseded 记录）；不存在返回 ``None``。"""
        if not isinstance(file_id, str) or not file_id:
            return None
        with self._guard(exclusive=False):
            for item in self._load():
                if item.get("id") == file_id or item.get("artifact_id") == file_id:
                    return dict(item)
        return None

    def find_by_path(self, path: str | os.PathLike[str]) -> dict[str, Any] | None:
        """按真实文件路径查当前 active 记录（旧下载链接兼容，不接受任意路径）。"""
        try:
            target = str(Path(path).expanduser().resolve())
        except OSError:
            return None
        with self._guard(exclusive=False):
            for item in reversed(self._load()):
                if not item.get("superseded_by") and item.get("path") == target:
                    return dict(item)
        return None

    def find_by_slot(
        self,
        name: str,
        sha256: str,
        *,
        conversation_id: str | None = None,
        role: str = "input",
    ) -> dict[str, Any] | None:
        """按会话/角色/文件名/内容查 active 记录（迁移幂等计数用）。"""
        path_value = f"artifact://{self._safe_name(name)}"
        with self._guard(exclusive=False):
            for item in self._load():
                if (
                    not item.get("superseded_by")
                    and item.get("path") == path_value
                    and item.get("conversation_id") == conversation_id
                    and item.get("role") == role
                    and item.get("sha256") == sha256
                ):
                    return dict(item)
        return None

    def find_any_by_slot(
        self,
        name: str,
        sha256: str,
        *,
        conversation_id: str | None = None,
        role: str = "input",
    ) -> dict[str, Any] | None:
        """同 ``find_by_slot``，但把 superseded 历史也算上。

        旧数据迁移重跑时同一槽位可能已有多个版本；应复用旧记录而不是再追加
        一条新记录。正常上传仍用 active-only 的 ``find_by_slot``。
        """
        path_value = f"artifact://{self._safe_name(name)}"
        with self._guard(exclusive=False):
            matches = [
                item
                for item in self._load()
                if item.get("path") == path_value
                and item.get("conversation_id") == conversation_id
                and item.get("role") == role
                and item.get("sha256") == sha256
            ]
        if not matches:
            return None
        active = next((item for item in matches if not item.get("superseded_by")), None)
        return dict(active if active is not None else matches[0])

    def set_agent_artifact(self, file_id: str, agent_artifact_id: str) -> bool:
        """把 ``LangBot ArtifactService`` 的附件 id 记到产品文件记录上。

        Agent Artifact 上限 10MB，而产品文件上限 30MB；当同一条产品文件记录
        后续补建 Agent Artifact 时，记录两者映射，避免每次重传都新建一个。
        """
        if not file_id or not agent_artifact_id:
            return False
        with self._guard(exclusive=True):
            files = self._load()
            changed = False
            for item in files:
                if item.get("id") == file_id or item.get("artifact_id") == file_id:
                    item["agent_artifact_id"] = str(agent_artifact_id)
                    changed = True
            if changed:
                self._store(files)
            return changed

    def rebind_conversation(self, from_conversation_id: str, to_conversation_id: str) -> int:
        """草稿上传转正：把 active 记录从草稿会话改绑到新会话。

        只改绑目标会话同槽位没有 active 记录的记录；避免把另一个版本悄悄变成
        第二条 active 或制造重复槽位。返回改绑条数。
        """
        if not from_conversation_id or not to_conversation_id:
            return 0
        if from_conversation_id == to_conversation_id:
            return 0
        with self._guard(exclusive=True):
            files = self._load()
            target_slots = {
                (item.get("path"), item.get("role"))
                for item in files
                if not item.get("superseded_by")
                and item.get("conversation_id") == to_conversation_id
            }
            changed = 0
            for item in files:
                if item.get("superseded_by"):
                    continue
                if item.get("conversation_id") != from_conversation_id:
                    continue
                slot = (item.get("path"), item.get("role"))
                if slot in target_slots:
                    continue
                item["conversation_id"] = to_conversation_id
                target_slots.add(slot)
                changed += 1
            if changed:
                self._store(files)
            return changed

    def list(
        self,
        conversation_id: str | None = None,
        role: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """按登记顺序列出记录（含 superseded），可按会话/角色过滤，支持 limit/offset。"""
        if limit is not None and int(limit) < 0:
            raise ValueError("limit 不能为负")
        if offset and int(offset) < 0:
            raise ValueError("offset 不能为负")
        with self._guard(exclusive=False):
            files = self._load()
        rows = [
            dict(item)
            for item in files
            if (conversation_id is None or item.get("conversation_id") == conversation_id)
            and (role is None or item.get("role") == role)
        ]
        start = int(offset or 0)
        if limit is None:
            return rows[start:]
        return rows[start : start + int(limit)]

    def status(self) -> dict[str, Any]:
        """服务状态：根目录、索引路径、记录数；索引损坏时 ready=false。

        ``count`` 保持总记录数（含 superseded，兼容旧口径）；``active`` 为未 superseded 数。
        """
        with self._guard(exclusive=False):
            exists = self._index_path.exists()
            count = 0
            active = 0
            ready = True
            index_error = None
            if exists:
                try:
                    files = self._load()
                    count = len(files)
                    active = sum(1 for item in files if not item.get("superseded_by"))
                except ProductFileError as e:
                    ready = False
                    index_error = str(e)
        payload: dict[str, Any] = {
            "ready": ready,
            "root": str(self._root),
            "index_path": str(self._index_path),
            "index_exists": exists,
            "count": count,
            "active": active,
            "storage": "metadata-only",
            "version": INDEX_VERSION,
        }
        if index_error is not None:
            payload["index_error"] = index_error
        return payload
