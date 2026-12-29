"""WPS 云文档持续同步。

只做个人 WPS 云文档：授权一次后由知识中枢进程内的后台线程按固定间隔检查，
按文件 ID / version / mtime / size 判断新增和更新，把可读正文转成 Markdown 落到
``sources/workdocs/WPSDCS/...``。不新建进程、端口或常驻服务；不保存明文 Token，
复用 ``kdocs-cli`` 的加密凭据文件。

同步范围是“可读取正文的文档”。图片、压缩包、可执行文件等没有正文读取能力，
记录为 skipped，后续未发生变化不反复重试。远程删除只记录数量，不删本地文件和
知识库；移动/改名通过清单里的旧路径就地搬迁。
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .params import coerce_bool

LOG = logging.getLogger("kb.wps")

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": True,
    "interval_minutes": 10,
    "target_dir": "WPSDCS",
}
DEFAULT_INTERVAL = 10
MIN_INTERVAL = 5
MAX_INTERVAL = 1440
RETRY_FAILED_SECONDS = 3600
AUTH_CACHE_SECONDS = 15

# drive.read_file 能读出正文的扩展名。.dbt/.ksheet 需要专用 sheet/dbsheet 工具，
# 这里不把它们当成普通正文文件，避免每轮产生大量失败记录。
READABLE_EXTS = {
    ".docx", ".doc", ".pdf", ".pptx", ".ppt", ".wps",
    ".otl", ".xlsx", ".xls", ".et", ".csv", ".md", ".markdown",
    ".txt", ".html", ".htm",
}
# read_file 服务端不支持、也没有本地替代解析的格式；明确跳过，不反复计为 failed。
WPS_UNSUPPORTED_EXTS = {".docm", ".rtf"}
UNREADABLE_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".svg", ".webp", ".zip",
    ".rar", ".7z", ".tar", ".gz", ".vsdx", ".json", ".xml", ".mp4",
    ".mp3", ".wav", ".mov", ".avi", ".exe", ".dll",
}

_AUTH_URL_RE = re.compile(r"https://[^\s\"']+auth-guide[^\s\"']+")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
# 文档类 read-file 的 Markdown 会把内嵌图片以 data:image/...;base64,... 原样返回。
# 这些图片不是可检索正文，且单个 PPT 可到数十 MB，必须省略后再落 WPSDCS。
_MD_DATA_IMAGE_RE = re.compile(r"!\[[^\]]*\]\(\s*data:image/[^)]*\)", re.I | re.S)
_DATA_URI_RE = re.compile(
    r"data:[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+;base64,[A-Za-z0-9+/=_-]+",
    re.I | re.S,
)


def _now_ts() -> float:
    return time.time()


def _fmt_ts(ts: float | None) -> str:
    if not ts:
        return ""
    try:
        return datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, OSError):
        return ""


def _clip_utf8(text: str, max_bytes: int) -> str:
    """按 UTF-8 字节数截断，不切坏多字节字符。"""
    raw = str(text or "").encode("utf-8")
    if len(raw) <= max_bytes:
        return str(text or "")
    cut = raw[:max_bytes]
    while cut:
        try:
            return cut.decode("utf-8")
        except UnicodeDecodeError:
            cut = cut[:-1]
    return ""


def _safe_name(value: Any, default: str = "未命名") -> str:
    """把云文档里的名称变成单层安全文件名（保留原扩展名，按 UTF-8 字节截断）。"""
    name = str(value or "").replace("\\", "/").split("/")[-1].strip()
    name = _CTRL_RE.sub("", name).replace("\u200b", "")
    if name in ("", ".", ".."):
        name = default
    if name.startswith("."):
        name = "_" + name
    # Linux 单文件名上限 255 字节；给 .md 和冲突后缀预留空间，源名最多 180 字节。
    if len(name.encode("utf-8")) > 180:
        stem, ext = os.path.splitext(name)
        ext = _clip_utf8(ext, 32)
        stem = _clip_utf8(stem, max(1, 180 - len(ext.encode("utf-8"))))
        name = (stem.rstrip(" .") + ext)
    return name or default


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def clean_markdown(text: str) -> tuple[str, int]:
    """去掉 Markdown 里的内嵌 base64 图片/附件，返回 (正文, 省略个数)。"""
    text, images = _MD_DATA_IMAGE_RE.subn("[图片已省略]", str(text or ""))
    text, others = _DATA_URI_RE.subn("[附件已省略]", text)
    # 连续占位符压一行，避免几十张切图变成几十个重复标记。
    text = re.sub(r"(?:\[图片已省略\]\s*)+", "[图片已省略]\n", text)
    return text, int(images + others)


class WpsError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        auth_required: bool = False,
        rate_limit: bool = False,
        permanent: bool = False,
    ) -> None:
        super().__init__(message)
        self.auth_required = bool(auth_required)
        self.rate_limit = bool(rate_limit)
        # permanent: WPS 端明确无法抽取/格式不支持，重试无意义；转 skipped 并保留原因。
        self.permanent = bool(permanent)


class KdocsCli:
    """kdocs-cli 的最小封装：调用现有授权凭据与文件读取接口。"""

    def __init__(self, path: str | Path | None = None, home: str | Path | None = None) -> None:
        env_path = os.environ.get("KB_KDOCS_CLI", "").strip()
        env_home = os.environ.get("KB_KDOCS_HOME", "").strip()
        self.home = Path(home or env_home or os.environ.get("HOME") or "/home/kevin").expanduser()
        self.path = Path(path or env_path or (self.home / ".local/bin/kdocs-cli")).expanduser()

    @property
    def available(self) -> bool:
        try:
            return self.path.is_file() and os.access(self.path, os.X_OK)
        except OSError:
            return False

    def _env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["HOME"] = str(self.home)
        # 服务在 NAS 上运行；授权页由用户自己的浏览器打开。禁止 CLI 尝试起本机浏览器。
        env["BROWSER"] = "/bin/false"
        env.pop("DISPLAY", None)
        return env

    @staticmethod
    def _looks_rate_limited(raw: str) -> bool:
        return bool(re.search(r"\b429\b|too[ _-]?many[ _-]?requests|rate[ _-]?limit|限流|频繁", str(raw or ""), re.I))

    @classmethod
    def _error_message(cls, raw: str) -> tuple[str, bool]:
        text = str(raw or "").strip()
        auth_required = bool(
            re.search(r"userNotLogin|not[ _-]?login|未登录|登录态|unauthori[sz]ed|\b401\b", text, re.I)
        )
        candidates = [line.strip() for line in text.splitlines() if line.strip().startswith("{")]
        for candidate in reversed(candidates):
            try:
                payload = json.loads(candidate)
            except (TypeError, ValueError):
                continue
            message = payload.get("message") or payload.get("msg") or payload.get("error") or ""
            if isinstance(message, dict):
                message = json.dumps(message, ensure_ascii=False)
            if message:
                return _CTRL_RE.sub("", str(message))[:400], auth_required
        text = " ".join(text.split())
        return (_CTRL_RE.sub("", text)[:400] or "WPS 同步组件返回未知错误"), auth_required

    def _run(self, args: list[str], timeout: int = 60) -> str:
        if not self.available:
            raise WpsError(f"未安装 kdocs-cli：{self.path}")
        try:
            completed = subprocess.run(
                [str(self.path), *args],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=self._env(),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise WpsError(f"WPS 操作超时（{timeout} 秒）") from exc
        except OSError as exc:
            raise WpsError(f"无法执行 WPS 同步组件：{str(exc)[:160]}") from exc
        if completed.returncode != 0:
            raw_error = completed.stderr or completed.stdout or ""
            message, auth_required = self._error_message(raw_error)
            raise WpsError(
                message,
                auth_required=auth_required,
                rate_limit=self._looks_rate_limited(raw_error),
            )
        return (completed.stdout or "").strip()

    def _run_json(self, args: list[str], timeout: int = 60) -> dict[str, Any]:
        text = self._run(args, timeout=timeout)
        if not text:
            raise WpsError("WPS 同步组件没有返回内容")
        try:
            payload = json.loads(text)
        except ValueError as exc:
            raise WpsError("WPS 同步组件返回了无法解析的内容") from exc
        if not isinstance(payload, dict):
            raise WpsError("WPS 同步组件返回结构异常")
        code = payload.get("code")
        if code not in (None, 0, "0"):
            message, auth_required = self._error_message(text)
            raise WpsError(
                message,
                auth_required=auth_required,
                rate_limit=self._looks_rate_limited(text),
            )
        return payload

    def auth_status(self) -> bool:
        payload = self._run_json(["auth", "status"], timeout=20)
        return bool(payload.get("authenticated"))

    def list_my_files(self, page_size: int = 500, page_token: str = "") -> dict[str, Any]:
        params: dict[str, Any] = {"page_size": page_size}
        if page_token:
            params["page_token"] = page_token
        return self._run_json(["drive", "list-my-files", json.dumps(params, ensure_ascii=False)], timeout=45)

    def list_files(
        self,
        drive_id: str,
        parent_id: str,
        page_size: int = 500,
        page_token: str = "",
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "drive_id": drive_id,
            "parent_id": parent_id,
            "page_size": page_size,
        }
        if page_token:
            params["page_token"] = page_token
        return self._run_json(["drive", "list-files", json.dumps(params, ensure_ascii=False)], timeout=45)

    def read_file(self, file_id: str, *, wait_seconds: int = 360,
                  fmt: str = "markdown") -> dict[str, Any]:
        params: dict[str, Any] = {
            "file_id": file_id,
            "format": fmt,
            "enable_upload_medias": False,
        }
        deadline = time.monotonic() + max(30, wait_seconds)
        task_id = ""
        while True:
            request = dict(params)
            if task_id:
                request["task_id"] = task_id
            payload = self._run_json(
                ["drive", "read-file", json.dumps(request, ensure_ascii=False)],
                timeout=60,
            )
            status = str(payload.get("status") or "")
            if status != "pending" and (status == "ok" or "content" in payload):
                return payload
            if status == "pending" and payload.get("task_id"):
                task_id = str(payload["task_id"])
            else:
                # 某些文件类型直接返回正文，status 可能不存在。
                if "content" in payload and status in ("", "ok"):
                    return payload
                raise WpsError("WPS 文档内容读取失败：没有返回正文")
            if time.monotonic() >= deadline:
                raise WpsError("WPS 文档内容读取超时")
            time.sleep(2)

    def start_login(self) -> subprocess.Popen[str]:
        if not self.available:
            raise WpsError(f"未安装 kdocs-cli：{self.path}")
        try:
            return subprocess.Popen(
                [str(self.path), "auth", "login", "--oauth-timeout", "300000"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                bufsize=1,
                env=self._env(),
            )
        except OSError as exc:
            raise WpsError(f"无法启动 WPS 授权：{str(exc)[:160]}") from exc


class WpsSyncManager:
    def __init__(
        self,
        settings: Any,
        *,
        cli: Any | None = None,
        auto_scheduler: bool = False,
    ) -> None:
        self.settings = settings
        self.data_dir = Path(settings.kb_data_dir) / "wps_sync"
        self.sources_dir = Path(settings.kb_sources_dir)
        # 统一知识存储根下文档库是「原件库/我的文档」，不是 sources/workdocs；
        # 已配根目录时按 kb_core.config 的最终 workdocs（含 知识库位置.txt 覆盖）。
        self._knowledge_root = ""
        self.workdocs_dir = self.sources_dir / "workdocs"
        try:
            from kb_core import config as _kb_config

            if getattr(_kb_config, "KNOWLEDGE_ROOT", ""):
                self._knowledge_root = str(_kb_config.KNOWLEDGE_ROOT)
                self.workdocs_dir = Path(_kb_config.KB_WORKDOCS_DIR)
        except Exception:  # noqa: BLE001 - 独立测试可用简易 settings 对象
            pass
        self.config_path = self.data_dir / "config.json"
        self.state_path = self.data_dir / "state.json"
        self.manifest_path = self.data_dir / "manifest.json"
        self.log_path = self.data_dir / "sync.log"
        self.cli = cli or KdocsCli()

        self._lock = threading.RLock()
        self._auth_io_lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._scheduler_thread: threading.Thread | None = None
        self._sync_thread: threading.Thread | None = None
        self._sync_running = False
        self._sync_started_at: float | None = None
        self._current = ""
        self._sync_reason = ""
        self._auth_cache: dict[str, Any] | None = None
        self._auth_cache_at = 0.0
        self._auth_state: dict[str, Any] = {
            "state": "unknown",
            "installed": bool(getattr(self.cli, "available", False)),
            "message": "",
            "url": "",
            "started_at": "",
        }
        self._auth_proc: subprocess.Popen[str] | None = None
        self._auth_thread: threading.Thread | None = None
        self._auth_cancelled = False
        self._auth_previous: dict[str, Any] | None = None
        self._state = self._empty_state()
        self._manifest: dict[str, Any] = {"version": 1, "files": {}}
        self._config = dict(DEFAULT_CONFIG)
        self._load()
        self._log("启动 WPS 同步管理器（enabled=%s, interval=%s）" % (
            self._config.get("enabled"), self._config.get("interval_minutes")))
        if auto_scheduler:
            self.start_scheduler()

    # ------------------------------------------------------------------ 持久化
    def _empty_state(self) -> dict[str, Any]:
        return {
            "version": 1,
            "last_run_at": "",
            "last_finished_at": "",
            "last_finished_ts": 0,
            "last_status": "never",
            "last_error": "",
            "last_reason": "",
            "last_counts": {},
        }

    def _load(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        cfg: dict[str, Any] | None = None
        if self.config_path.exists():
            try:
                loaded = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    cfg = loaded
            except (OSError, ValueError):
                cfg = None
        if cfg is None:
            cfg = dict(DEFAULT_CONFIG)
            _atomic_write_json(self.config_path, cfg)
        self._config = self._normalize_config(cfg)
        state = self._empty_state()
        if self.state_path.exists():
            try:
                loaded_state = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(loaded_state, dict):
                    state.update(loaded_state)
            except (OSError, ValueError):
                pass
        if state.get("last_status") == "running":
            state["last_status"] = "interrupted"
            state["last_error"] = "上次同步被进程退出中断，下一轮会自动续跑"
        self._state = state
        if self.manifest_path.exists():
            try:
                loaded_manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
                if isinstance(loaded_manifest, dict) and isinstance(loaded_manifest.get("files"), dict):
                    self._manifest = loaded_manifest
            except (OSError, ValueError):
                pass

    def _normalize_config(self, raw: dict[str, Any]) -> dict[str, Any]:
        raw_enabled = raw.get("enabled", DEFAULT_CONFIG["enabled"])
        try:
            enabled = coerce_bool(raw_enabled, field="enabled")
        except ValueError:
            LOG.warning(
                "WPS 配置 enabled 非法，回退默认 %r: %r",
                DEFAULT_CONFIG["enabled"],
                raw_enabled,
            )
            enabled = bool(DEFAULT_CONFIG["enabled"])
        try:
            interval = int(raw.get("interval_minutes", DEFAULT_INTERVAL))
        except (TypeError, ValueError):
            interval = DEFAULT_INTERVAL
        interval = max(MIN_INTERVAL, min(MAX_INTERVAL, interval))
        target = _safe_name(raw.get("target_dir") or DEFAULT_CONFIG["target_dir"], "WPSDCS")
        # 只允许单层目录，避免把同步内容散到文档库其他位置。
        target = target.replace("/", "_").replace("\\", "_") or "WPSDCS"
        return {"enabled": enabled, "interval_minutes": interval, "target_dir": target}

    def save_config(self, enabled: bool | None = None, interval_minutes: int | None = None) -> dict[str, Any]:
        with self._lock:
            current = dict(self._config)
        if enabled is not None:
            current["enabled"] = coerce_bool(enabled, field="enabled")
        if interval_minutes is not None:
            try:
                interval = int(interval_minutes)
            except (TypeError, ValueError) as exc:
                raise ValueError("检查间隔必须是整数分钟") from exc
            if interval < MIN_INTERVAL or interval > MAX_INTERVAL:
                raise ValueError(f"检查间隔必须在 {MIN_INTERVAL}~{MAX_INTERVAL} 分钟之间")
            current["interval_minutes"] = interval
        normalized = self._normalize_config(current)
        with self._lock:
            self._config = normalized
        _atomic_write_json(self.config_path, normalized)
        self._wake.set()
        return self.status()

    def _target_dir_rel(self) -> str:
        with self._lock:
            return str(self._config.get("target_dir") or "WPSDCS")

    def _target_root(self) -> Path:
        root = (self.workdocs_dir / self._target_dir_rel()).resolve()
        workdocs = self.workdocs_dir.resolve()
        if root != workdocs and workdocs not in root.parents:
            raise WpsError("WPS 同步目标目录越出文档库")
        return root

    def _abs_target(self, rel: str) -> Path:
        rel = str(rel or "").replace("\\", "/").strip("/")
        if not rel:
            raise WpsError("WPS 同步目标路径为空")
        target = (self.workdocs_dir / rel).resolve()
        workdocs = self.workdocs_dir.resolve()
        if target != workdocs and workdocs not in target.parents:
            raise WpsError("WPS 同步目标路径越出文档库")
        return target

    # ------------------------------------------------------------------ 授权
    def _auth_thread_alive(self) -> bool:
        thread = self._auth_thread
        return bool(thread and thread.is_alive())

    def _auth_url_from_text(self, text: str) -> str:
        match = _AUTH_URL_RE.search(str(text or ""))
        return match.group(0).rstrip(".,;)") if match else ""

    def start_auth(self) -> dict[str, Any]:
        with self._lock:
            if self._auth_thread_alive():
                return self._auth_view_locked()
            if not getattr(self.cli, "available", False):
                state = {
                    "state": "unavailable",
                    "installed": False,
                    "message": f"未找到 WPS 同步组件：{getattr(self.cli, 'path', '')}",
                    "url": "",
                    "started_at": "",
                }
                self._auth_state = state
                self._auth_cache = dict(state)
                self._auth_cache_at = _now_ts()
                return dict(state)
            try:
                proc = self.cli.start_login()
            except WpsError as exc:
                state = {
                    "state": "failed",
                    "installed": True,
                    "message": str(exc),
                    "url": "",
                    "started_at": _fmt_ts(_now_ts()),
                }
                self._auth_state = state
                self._auth_cache = dict(state)
                self._auth_cache_at = _now_ts()
                return dict(state)
            self._auth_cancelled = False
            self._auth_previous = dict(self._auth_state)
            self._auth_proc = proc
            self._auth_state = {
                "state": "waiting",
                "installed": True,
                "message": "正在生成 WPS 授权链接…",
                "url": "",
                "started_at": _fmt_ts(_now_ts()),
            }
            self._auth_cache = None
            self._auth_cache_at = 0.0
            thread = threading.Thread(
                target=self._read_login,
                args=(proc,),
                name="wps-auth-login",
                daemon=True,
            )
            self._auth_thread = thread
            thread.start()
            return self._auth_view_locked()

    def _read_login(self, proc: subprocess.Popen[str]) -> None:
        url = ""
        last_message = ""
        try:
            if proc.stdout is not None:
                for raw_line in proc.stdout:
                    line = str(raw_line or "").strip()
                    if not line:
                        continue
                    candidate = self._auth_url_from_text(line)
                    if candidate:
                        url = candidate
                        with self._lock:
                            self._auth_state["url"] = url
                            self._auth_state["message"] = "请在浏览器打开授权页并确认"
                            self._auth_state["started_at"] = _fmt_ts(_now_ts())
                    else:
                        # 只保留面向用户的最后一行，不回传 CLI 内部提示。
                        if "WPS 授权" in line or "等待登录" in line or "授权" in line:
                            last_message = line[:160]
            returncode = proc.wait()
        except Exception as exc:  # noqa: BLE001 - 授权线程不能把进程拖垮
            returncode = 1
            last_message = f"授权进程异常：{str(exc)[:120]}"
        finally:
            try:
                if proc.stdout is not None:
                    proc.stdout.close()
            except Exception:  # noqa: BLE001
                pass
        with self._lock:
            cancelled = self._auth_cancelled
            previous = dict(self._auth_previous or {})
            self._auth_proc = None
            self._auth_thread = None
            previous_authorized = previous.get("state") == "authorized"
            if cancelled:
                if previous_authorized:
                    self._auth_state = dict(previous)
                    self._auth_state["message"] = "已取消重新授权；原连接仍有效"
                    self._auth_state["url"] = ""
                else:
                    self._auth_state = {
                        "state": "unauthorized",
                        "installed": bool(getattr(self.cli, "available", False)),
                        "message": "已取消授权",
                        "url": "",
                        "started_at": "",
                    }
                self._auth_cache = dict(self._auth_state)
                self._auth_cache_at = _now_ts()
            elif returncode == 0:
                self._auth_state = {
                    "state": "authorized",
                    "installed": True,
                    "message": "已连接 WPS；后台会自动检查更新",
                    "url": "",
                    "started_at": _fmt_ts(_now_ts()),
                }
                self._auth_cache = dict(self._auth_state)
                self._auth_cache_at = _now_ts()
                self._wake.set()
            else:
                if previous_authorized:
                    self._auth_state = dict(previous)
                    self._auth_state["message"] = "重新授权未完成；原连接仍有效"
                    self._auth_state["url"] = ""
                else:
                    self._auth_state = {
                        "state": "failed",
                        "installed": True,
                        "message": (last_message or "授权未完成；请重新点击连接 WPS")[:200],
                        "url": "",
                        "started_at": "",
                    }
                self._auth_cache = dict(self._auth_state)
                self._auth_cache_at = _now_ts()
        self._log("WPS 授权%s" % ("成功" if returncode == 0 and not cancelled else "未完成"))

    def cancel_auth(self) -> dict[str, Any]:
        with self._lock:
            proc = self._auth_proc
            self._auth_cancelled = True
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
            except OSError:
                pass
        with self._lock:
            if not self._auth_thread_alive():
                # 旧的那次授权可能仍然有效，取消新登录后重新确认一下。
                self._auth_cache = None
                self._auth_cache_at = 0.0
        return self.status()

    def _auth_view_locked(self) -> dict[str, Any]:
        view = dict(self._auth_state)
        view["installed"] = bool(getattr(self.cli, "available", False))
        return view

    def _auth_state_now(self, *, force: bool = False) -> dict[str, Any]:
        with self._lock:
            if self._auth_thread_alive():
                return self._auth_view_locked()
            now = _now_ts()
            if not force and self._auth_cache is not None and (now - self._auth_cache_at) < AUTH_CACHE_SECONDS:
                return dict(self._auth_cache)
        with self._auth_io_lock:
            with self._lock:
                if self._auth_thread_alive():
                    return self._auth_view_locked()
                now = _now_ts()
                if not force and self._auth_cache is not None and (now - self._auth_cache_at) < AUTH_CACHE_SECONDS:
                    return dict(self._auth_cache)
            if not getattr(self.cli, "available", False):
                state = {
                    "state": "unavailable",
                    "installed": False,
                    "message": f"未找到 WPS 同步组件：{getattr(self.cli, 'path', '')}",
                    "url": "",
                    "started_at": "",
                }
            else:
                try:
                    authorized = bool(self.cli.auth_status())
                    state = {
                        "state": "authorized" if authorized else "unauthorized",
                        "installed": True,
                        "message": "已连接 WPS" if authorized else "尚未授权 WPS",
                        "url": "",
                        "started_at": "",
                    }
                except WpsError as exc:
                    state = {
                        "state": "error",
                        "installed": True,
                        "message": str(exc),
                        "url": "",
                        "started_at": "",
                    }
            with self._lock:
                self._auth_state = dict(state)
                self._auth_cache = dict(state)
                self._auth_cache_at = _now_ts()
            return state

    # ------------------------------------------------------------------ 同步线程
    def _auth_required(self) -> WpsError:
        return WpsError("WPS 尚未授权或授权已失效，请在 系统设置 → WPS同步 中重新连接", auth_required=True)

    def trigger_sync(self, reason: str = "manual") -> dict[str, Any]:
        auth = self._auth_state_now(force=True)
        if auth.get("state") != "authorized":
            return {"ok": False, "error": auth.get("message") or "尚未授权 WPS"}
        with self._lock:
            if self._sync_running:
                return {"ok": True, "started": False, "message": "同步正在进行，请稍后刷新状态"}
            self._sync_running = True
            self._sync_started_at = _now_ts()
            self._sync_reason = reason
            self._current = "准备扫描 WPS 云文档…"
            self._state["last_status"] = "running"
            self._state["last_error"] = ""
            self._state["last_reason"] = reason
            self._state["last_run_at"] = _fmt_ts(self._sync_started_at)
            self._state["last_finished_at"] = ""
            self._state["last_finished_ts"] = 0
            _atomic_write_json(self.state_path, self._state)
            thread = threading.Thread(
                target=self._sync_job,
                args=(reason,),
                name="wps-sync",
                daemon=True,
            )
            self._sync_thread = thread
            thread.start()
        return {"ok": True, "started": True, "message": "已开始同步"}

    def _sync_job(self, reason: str) -> None:
        started = self._sync_started_at or _now_ts()
        counts: dict[str, int] = {}
        error = ""
        status = "ok"
        try:
            auth = self._auth_state_now(force=True)
            if auth.get("state") != "authorized":
                raise self._auth_required()
            counts = self._perform_sync()
            self._log("WPS 同步完成 reason=%s %s" % (reason, json.dumps(counts, ensure_ascii=False)))
        except WpsError as exc:
            error = str(exc)
            status = "auth_required" if exc.auth_required else "failed"
            self._log("WPS 同步失败 reason=%s error=%s" % (reason, error))
            if exc.auth_required:
                with self._lock:
                    self._auth_state = {
                        "state": "unauthorized",
                        "installed": bool(getattr(self.cli, "available", False)),
                        "message": error,
                        "url": "",
                        "started_at": "",
                    }
                    self._auth_cache = dict(self._auth_state)
                    self._auth_cache_at = _now_ts()
        except Exception as exc:  # noqa: BLE001 - 同步线程必须收口
            error = f"{type(exc).__name__}: {str(exc)[:240]}"
            status = "failed"
            self._log("WPS 同步异常 reason=%s error=%s" % (reason, error))
        finally:
            finished = _now_ts()
            with self._lock:
                if counts:
                    counts["seconds"] = int(max(0, finished - started))
                self._state.update(
                    {
                        "last_run_at": _fmt_ts(started),
                        "last_finished_at": _fmt_ts(finished),
                        "last_finished_ts": finished,
                        "last_status": status,
                        "last_error": error,
                        "last_reason": reason,
                        "last_counts": counts,
                    }
                )
                self._sync_running = False
                self._current = ""
                self._sync_thread = None
                _atomic_write_json(self.state_path, self._state)
            self._wake.set()

    # ------------------------------------------------------------------ 远程扫描
    def _list_all(self, folder_id: str, drive_id: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        token = ""
        seen_tokens = {""}
        while True:
            data = self.cli.list_files(drive_id, folder_id, page_size=500, page_token=token)
            page = data.get("items")
            if isinstance(page, list):
                items.extend(item for item in page if isinstance(item, dict))
            token = str(data.get("next_page_token") or data.get("nextPageToken") or "")
            if not token:
                break
            if token in seen_tokens:
                raise WpsError("WPS 目录分页返回重复的 next_page_token，已停止扫描")
            seen_tokens.add(token)
        return items

    def _scan_remote(self) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        files: list[dict[str, Any]] = []
        folders: list[dict[str, Any]] = []
        shortcuts: list[dict[str, Any]] = []
        root_items: list[dict[str, Any]] = []
        token = ""
        drive_id = ""
        seen_root_tokens = {""}
        while True:
            data = self.cli.list_my_files(page_size=500, page_token=token)
            page = data.get("items")
            if isinstance(page, list):
                root_items.extend(item for item in page if isinstance(item, dict))
            drive_id = drive_id or str(data.get("drive_id") or "")
            token = str(data.get("next_page_token") or data.get("nextPageToken") or "")
            if not token:
                break
            if token in seen_root_tokens:
                raise WpsError("WPS 文件分页返回重复的 next_page_token，已停止扫描")
            seen_root_tokens.add(token)

        def add_item(item: dict[str, Any], parent_path: str,
                     fallback_drive_id: str = "") -> None:
            kind = str(item.get("type") or "")
            name = _safe_name(item.get("name"))
            fid = str(item.get("id") or "")
            if not fid:
                return
            rel = f"{parent_path}/{name}" if parent_path else name
            entry = {
                "id": fid,
                "name": name,
                "path": rel,
                "type": kind,
                "mtime": int(item.get("mtime") or 0),
                "version": int(item.get("version") or 0),
                "size": int(item.get("size") or 0),
                "drive_id": str(item.get("drive_id") or fallback_drive_id or drive_id),
            }
            if kind == "folder":
                folders.append(entry)
            elif kind == "file":
                files.append(entry)
            else:
                shortcuts.append(entry)

        for item in root_items:
            add_item(item, "", drive_id)

        queue: list[tuple[str, str, str]] = [
            (f["id"], f["path"], str(f.get("drive_id") or drive_id)) for f in folders
        ]
        seen_folders = {f["id"] for f in folders}
        while queue:
            folder_id, folder_path, folder_drive_id = queue.pop(0)
            with self._lock:
                self._current = f"扫描 WPS 目录：{folder_path}"
            try:
                children = self._list_all(folder_id, folder_drive_id)
            except WpsError as exc:
                if exc.auth_required:
                    raise
                shortcuts.append(
                    {
                        "name": folder_path,
                        "path": folder_path,
                        "type": "unreadable-folder",
                        "error": str(exc),
                    }
                )
                continue
            for item in children:
                before = len(folders)
                add_item(item, folder_path, folder_drive_id)
                if len(folders) > before:
                    new_folder = folders[-1]
                    if new_folder["id"] not in seen_folders:
                        seen_folders.add(new_folder["id"])
                        queue.append((
                            new_folder["id"],
                            new_folder["path"],
                            str(new_folder.get("drive_id") or folder_drive_id),
                        ))
        files.sort(key=lambda row: row.get("id") or "")
        folders.sort(key=lambda row: (row.get("path") or "", row.get("id") or ""))
        return drive_id, files, folders, shortcuts

    # ------------------------------------------------------------------ 落盘
    def _target_rel(self, file: dict[str, Any], claimed: dict[str, str]) -> str:
        parent = str(file.get("path") or "").rsplit("/", 1)[0] if "/" in str(file.get("path") or "") else ""
        name = _safe_name(file.get("name"))
        ext = os.path.splitext(name)[1].lower()
        target_name = name if ext == ".md" else name + ".md"
        # 目标名同样按字节限制：给 -<fid8>-N 冲突后缀留出余量，不能超 NAME_MAX。
        if len(target_name.encode("utf-8")) > 200:
            stem, suffix = os.path.splitext(target_name)
            suffix = _clip_utf8(suffix, 32)
            stem = _clip_utf8(stem, max(1, 200 - len(suffix.encode("utf-8"))))
            target_name = stem + suffix
        target_parts = [self._target_dir_rel()]
        if parent:
            target_parts.append(parent)
        fid = str(file.get("id") or "")
        stem, suffix = os.path.splitext(target_name)
        n = 0
        while True:
            rel = "/".join(target_parts + [target_name])
            key = rel.lower()
            if key not in claimed or claimed[key] == fid:
                break
            suffix_id = fid[:8] or "dup"
            extra = f"-{suffix_id}" + (f"-{n}" if n else "")
            target_name = f"{stem}{extra}{suffix}"
            n += 1
        claimed[rel.lower()] = fid
        return rel

    def _content_from_payload(self, payload: dict[str, Any]) -> tuple[str, list[str]]:
        content = payload.get("content")
        warnings = payload.get("warnings") or []
        if isinstance(warnings, str):
            warnings = [warnings]
        elif not isinstance(warnings, list):
            warnings = []
        warnings = [str(item)[:180] for item in warnings if str(item).strip()][:6]
        if isinstance(content, str):
            text = content
        elif content is None:
            text = ""
        else:
            text = "```json\n" + json.dumps(content, ensure_ascii=False, indent=2) + "\n```\n"
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text, omitted = clean_markdown(text)
        if omitted:
            warnings.append(f"已省略 {omitted} 个内嵌图片/附件（只保留文字）")
        if text and not text.endswith("\n"):
            text += "\n"
        return text, warnings

    def _write_target(self, target: Path, text: str) -> None:
        _atomic_write_text(target, text)

    def _move_old_target(self, old_target: Path, new_target: Path) -> bool:
        if old_target == new_target or not old_target.is_file():
            return False
        if new_target.exists():
            # 目标已被另一份文档占用：绝不 os.replace 覆盖，交给上层换名/失败。
            return False
        new_target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(old_target, new_target)
            return True
        except OSError:
            return False

    def _initial_claimed(self, old_files: dict[str, Any]) -> dict[str, str]:
        """本轮 claimed 的起点：磁盘上已有目标 + 旧 manifest 目标。

        只按本轮 files 顺序重建 claimed 会漏掉「上一轮已在磁盘上的同名/旧目标」，
        随后写入或改名就可能覆盖另一份文档的本地文件。
        """
        claimed: dict[str, str] = {}
        try:
            root = self._target_root()
            prefix = self._target_dir_rel().strip("/")
            if root.is_dir():
                for p in root.rglob("*"):
                    if not p.is_file():
                        continue
                    rel = p.relative_to(root).as_posix()
                    full = f"{prefix}/{rel}" if prefix else rel
                    claimed[full.lower()] = ""
        except Exception:  # noqa: BLE001 - 扫描失败时还有旧 manifest 的占用信息
            pass
        for fid, old in old_files.items():
            if isinstance(old, dict) and old.get("target"):
                claimed[str(old["target"]).replace("\\", "/").strip("/").lower()] = str(fid)
        return claimed

    def _perform_sync(self) -> dict[str, Any]:
        with self._lock:
            self._current = "扫描 WPS 云文档…"
        drive_id, files, folders, shortcuts = self._scan_remote()
        # 目录列举失败（限流/分页异常等）不是「远端删除」：记录这些目录前缀，
        # 本轮保留其中旧 manifest 条目并跳过删除计数（2026-12-23 B-10）。
        unreadable_prefixes = [
            str(item.get("path") or "").strip("/")
            for item in shortcuts
            if item.get("type") == "unreadable-folder" and str(item.get("path") or "").strip("/")
        ]

        def _in_unreadable(path: Any) -> bool:
            value = str(path or "").strip("/")
            return any(value == prefix or value.startswith(prefix + "/") for prefix in unreadable_prefixes)

        with self._lock:
            self._current = f"写入 WPSDCS（发现 {len(files)} 个文件，{len(folders)} 个目录）…"
            self._manifest["drive_id"] = drive_id
            self._manifest["target_dir"] = self._target_dir_rel()
            self._manifest["updated_at"] = _fmt_ts(_now_ts())
        old_files = self._manifest.get("files")
        if not isinstance(old_files, dict):
            old_files = {}
        new_files: dict[str, Any] = {}
        claimed: dict[str, str] = self._initial_claimed(old_files)
        counts = {
            "files": len(files),
            "folders": len(folders),
            "new": 0,
            "updated": 0,
            "moved": 0,
            "unchanged": 0,
            "skipped": 0,
            "failed": 0,
            "deleted": 0,
            "written": 0,
            "unreadable": len(unreadable_prefixes),
        }
        processed = 0
        for file in files:
            fid = str(file.get("id") or "")
            if not fid:
                continue
            old = old_files.get(fid) if isinstance(old_files.get(fid), dict) else None
            ext = os.path.splitext(str(file.get("name") or ""))[1].lower()
            entry: dict[str, Any] = {
                "id": fid,
                "name": file.get("name"),
                "path": file.get("path"),
                "ext": ext,
                "version": file.get("version"),
                "mtime": file.get("mtime"),
                "size": file.get("size"),
                "updated_at": _fmt_ts(_now_ts()),
            }
            # 失败/空正文分支也要保住上一轮已落盘的 target：否则下一轮 _initial_claimed
            # 冲突，会写出 -<fid8> 副本而遗弃原文件（2026-12-23 B-11）。
            if old and old.get("target"):
                entry["target"] = old.get("target")
            if ext not in READABLE_EXTS:
                same_skipped = bool(
                    old
                    and old.get("status") == "skipped"
                    and old.get("version") == file.get("version")
                    and old.get("mtime") == file.get("mtime")
                    and old.get("path") == file.get("path")
                )
                if same_skipped:
                    counts["unchanged"] += 1
                    new_files[fid] = old
                    continue
                counts["skipped"] += 1
                entry["status"] = "skipped"
                entry["error"] = (
                    "该类型 WPS 内容接口不支持读取正文（仅保留在线原件）"
                    if ext in WPS_UNSUPPORTED_EXTS else
                    "该类型没有可读取的正文"
                )
                if ext in WPS_UNSUPPORTED_EXTS:
                    entry["skipped_reason"] = "unsupported_format"
                new_files[fid] = entry
                processed += 1
                continue
            try:
                rel = self._target_rel(file, claimed)
                target = self._abs_target(rel)
            except WpsError as exc:
                counts["failed"] += 1
                entry["status"] = "failed"
                entry["error"] = str(exc)
                new_files[fid] = entry
                continue
            old_target = None
            if old and old.get("target"):
                try:
                    old_target = self._abs_target(str(old.get("target")))
                except WpsError:
                    old_target = None
            remote_same = bool(
                old
                and old.get("version") == file.get("version")
                and old.get("mtime") == file.get("mtime")
                and old.get("size") == file.get("size")
                and old.get("path") == file.get("path")
            )
            old_unchanged = bool(old and old.get("status") == "synced" and remote_same)
            if old and old.get("status") == "failed" and remote_same:
                # 失败后按 retry 窗口重试，不让单个坏文件每 10 分钟刷一遍。
                try:
                    failed_at = float(old.get("failed_ts") or 0)
                except (TypeError, ValueError):
                    failed_at = 0.0
                if failed_at and (_now_ts() - failed_at) < RETRY_FAILED_SECONDS:
                    counts["failed"] += 1
                    new_files[fid] = old
                    continue
            need_fetch = True
            if old_unchanged and target.is_file():
                if old_target and old_target != target:
                    if self._move_old_target(old_target, target):
                        counts["moved"] += 1
                        new_files[fid] = dict(old, **{
                            "name": file.get("name"),
                            "path": file.get("path"),
                            "target": rel,
                            "version": file.get("version"),
                            "mtime": file.get("mtime"),
                            "size": file.get("size"),
                            "ext": ext,
                            "updated_at": _fmt_ts(_now_ts()),
                        })
                        processed += 1
                        continue
                    else:
                        # 目标路径不存在且旧文件也没搬成功，就重新拉一次。
                        need_fetch = True
                else:
                    counts["unchanged"] += 1
                    new_files[fid] = dict(old, **{
                        "name": file.get("name"),
                        "path": file.get("path"),
                        "target": rel,
                        "version": file.get("version"),
                        "mtime": file.get("mtime"),
                        "size": file.get("size"),
                        "ext": ext,
                        "updated_at": _fmt_ts(_now_ts()),
                    })
                    processed += 1
                    continue
            if need_fetch:
                try:
                    try:
                        payload = self.cli.read_file(fid)
                    except WpsError as first:
                        if first.auth_required or first.rate_limit:
                            raise
                        # 某些文档 Markdown 转换失败但纯文本可读（实测 .doc）；
                        # 只在「抽取/转换失败」类错误上再试一次 plain，普通读取失败
                        # 仍按原逻辑退避重试，避免每次失败都多打一次接口。
                        text_first = str(first)
                        if not any(token in text_first for token in (
                                "抽取失败", "读取文件内容失败", "deadline exceeded", "超时")):
                            raise
                        try:
                            payload = self.cli.read_file(fid, fmt="plain")
                        except WpsError as second:
                            if second.auth_required or second.rate_limit:
                                raise
                            if ("文档内容抽取失败" in str(first)
                                    or "文档内容抽取失败" in str(second)):
                                raise WpsError(
                                    f"WPS 内容接口无法抽取该文件（markdown/plain 均失败）："
                                    f"{str(second)[:180]}",
                                    permanent=True,
                                ) from second
                            raise
                    text, warnings = self._content_from_payload(payload)
                    if not text.strip():
                        counts["skipped"] += 1
                        entry["status"] = "empty"
                        entry["error"] = "WPS 文档正文为空"
                        new_files[fid] = entry
                        continue
                    if old_target and old_target != target:
                        if self._move_old_target(old_target, target):
                            counts["moved"] += 1
                            old_target = target
                    # 换路径后目标已被占用（或本来就有未知文件）：拒绝覆盖，按失败计数。
                    if target.exists() and not (old_target and old_target == target):
                        raise WpsError(f"目标已存在且不属于当前文档，拒绝覆盖：{rel}")
                    self._write_target(target, text)
                    counts["written"] += 1
                    if old is None:
                        counts["new"] += 1
                    else:
                        counts["updated"] += 1
                    entry.update(
                        {
                            "target": rel,
                            "status": "synced",
                            "sha256": _sha256_text(text),
                            "warnings": warnings,
                            "error": "",
                        }
                    )
                    new_files[fid] = entry
                except WpsError as exc:
                    if exc.auth_required or exc.rate_limit:
                        raise
                    if getattr(exc, "permanent", False):
                        counts["skipped"] += 1
                        entry["status"] = "skipped"
                        entry["error"] = str(exc)[:240]
                        entry["skipped_reason"] = "wps_extract_failed"
                        new_files[fid] = entry
                    else:
                        counts["failed"] += 1
                        entry["status"] = "failed"
                        entry["error"] = str(exc)[:240]
                        entry["failed_ts"] = _now_ts()
                        new_files[fid] = entry
                except Exception as exc:  # noqa: BLE001
                    counts["failed"] += 1
                    entry["status"] = "failed"
                    entry["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
                    entry["failed_ts"] = _now_ts()
                    new_files[fid] = entry
            processed += 1
            if processed % 5 == 0:
                # 检查点只写「已处理的新条目 + 尚未处理的旧条目」。
                # 只写 new_files 会把排在后面的文件（以及它们的 failed_ts/删除记录）
                # 从磁盘清单抹掉；限流/授权异常会直接跳出循环，根本走不到末尾的写盘。
                checkpoint = {
                    old_fid: old_entry
                    for old_fid, old_entry in old_files.items()
                    if old_fid not in new_files
                }
                checkpoint.update(new_files)
                self._manifest["files"] = checkpoint
                self._manifest["updated_at"] = _fmt_ts(_now_ts())
                _atomic_write_json(self.manifest_path, self._manifest)
                with self._lock:
                    self._current = f"已处理 {processed}/{len(files)} 个文件…"

        for fid, old_entry in old_files.items():
            if fid in new_files:
                continue
            # 该条目所在目录本轮没读成：保留旧条目，不能当作云端已删除。
            if isinstance(old_entry, dict) and _in_unreadable(old_entry.get("path")):
                new_files[fid] = old_entry
                continue
            counts["deleted"] += 1
        # 远程删除只记录，不删本地内容；清单移除后下次再出现按新增处理。
        self._manifest["files"] = new_files
        self._manifest["updated_at"] = _fmt_ts(_now_ts())
        _atomic_write_json(self.manifest_path, self._manifest)
        if counts.get("written") or counts.get("moved"):
            try:
                from kb_core.knowledge import docupload

                docupload.trigger_compile("wps-sync")
            except Exception as exc:  # noqa: BLE001 - 编译信号失败不影响同步结果
                LOG.warning("WPS 同步后写编译信号失败: %s", exc)
        keys = ("files", "folders", "new", "updated", "moved", "unchanged", "skipped",
                "failed", "deleted", "written", "unreadable")
        return {key: int(counts.get(key) or 0) for key in keys}

    # ------------------------------------------------------------------ 守护线程
    def start_scheduler(self) -> None:
        with self._lock:
            if self._scheduler_thread is not None and self._scheduler_thread.is_alive():
                return
            self._stop.clear()
            thread = threading.Thread(target=self._scheduler_loop, name="wps-scheduler", daemon=True)
            self._scheduler_thread = thread
            thread.start()

    def stop_scheduler(self) -> None:
        self._stop.set()
        self._wake.set()

    def _scheduler_loop(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                cfg = dict(self._config)
                last_finished = float(self._state.get("last_finished_ts") or 0)
            if not cfg.get("enabled"):
                self._wait(60)
                continue
            interval = max(MIN_INTERVAL, int(cfg.get("interval_minutes") or DEFAULT_INTERVAL)) * 60
            now = _now_ts()
            if last_finished and now < last_finished + interval:
                self._wait(min(60, max(1, last_finished + interval - now)))
                continue
            auth = self._auth_state_now(force=False)
            if auth.get("state") == "authorized":
                result = self.trigger_sync("auto")
                if result.get("started"):
                    thread = self._sync_thread
                    if thread is not None:
                        thread.join(timeout=12 * 60 * 60)
                self._wait(30)
            elif auth.get("state") == "waiting":
                self._wait(2)
            else:
                self._wait(60)

    def _wait(self, seconds: float) -> None:
        self._wake.wait(timeout=max(1.0, seconds))
        self._wake.clear()

    # ------------------------------------------------------------------ 对外状态
    def status(self) -> dict[str, Any]:
        auth = self._auth_state_now(force=False)
        with self._lock:
            cfg = dict(self._config)
            state = dict(self._state)
            running = self._sync_running
            current = self._current
            started_at = self._sync_started_at
            next_run_at = ""
            if cfg.get("enabled") and not running:
                last = float(state.get("last_finished_ts") or 0)
                if last:
                    interval_s = max(MIN_INTERVAL, int(cfg.get("interval_minutes") or DEFAULT_INTERVAL)) * 60
                    next_run_at = _fmt_ts(last + interval_s)
            counts = dict(state.get("last_counts") or {})
        return {
            "ok": True,
            "config": cfg,
            "auth": auth,
            "sync": {
                "running": running,
                "current": current,
                "started_at": _fmt_ts(started_at) if started_at else "",
                "last_run_at": state.get("last_run_at") or "",
                "last_finished_at": state.get("last_finished_at") or "",
                "last_status": state.get("last_status") or "never",
                "last_error": state.get("last_error") or "",
                "last_reason": state.get("last_reason") or "",
                "next_run_at": next_run_at,
                "counts": counts,
            },
            "target": {
                "label": cfg.get("target_dir") or "WPSDCS",
                "relative": (
                    f"原件库/我的文档/{cfg.get('target_dir') or 'WPSDCS'}"
                    if self._knowledge_root
                    else f"sources/workdocs/{cfg.get('target_dir') or 'WPSDCS'}"
                ),
            },
            "rules": {
                "min_interval_minutes": MIN_INTERVAL,
                "max_interval_minutes": MAX_INTERVAL,
                "retry_failed_seconds": RETRY_FAILED_SECONDS,
                "readable_extensions": sorted(READABLE_EXTS),
            },
        }

    # ------------------------------------------------------------------ 日志
    def _log(self, message: str) -> None:
        line = f"[{_fmt_ts(_now_ts())}] {message}\n"
        LOG.info(message)
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(line)
            try:
                if self.log_path.stat().st_size > 2 * 1024 * 1024:
                    shutil.move(str(self.log_path), str(self.log_path) + ".1")
            except OSError:
                pass
        except OSError:
            pass


__all__ = [
    "DEFAULT_CONFIG",
    "KdocsCli",
    "WpsError",
    "WpsSyncManager",
    "READABLE_EXTS",
    "clean_markdown",
]
