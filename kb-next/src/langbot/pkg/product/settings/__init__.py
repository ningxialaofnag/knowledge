"""产品运行配置：只从环境变量解析，不读旧 0.0.109 的配置文件。"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from glob import glob
from pathlib import Path
from typing import Mapping

PROFILES = ("dev", "test", "prod")


def repo_root() -> Path:
    # src/langbot/pkg/product/settings/__init__.py -> kb-next
    return Path(__file__).resolve().parents[5]


def _default_dev_root() -> Path:
    return repo_root().parent / "kb-next-dev"


def _env(env: Mapping[str, str], name: str, default: str) -> str:
    value = env.get(name)
    return value if value not in (None, "") else default


def _configured_knowledge_root(env: Mapping[str, str]) -> str:
    """统一知识存储根（S-616），与 kb_core.config / 旧 config.py 同口径。

    设置根目录后，知识数据固定在「系统数据 / 原件库 / 导出」下；不能再让
    KB_SOURCES_DIR 等环境变量把同步目标带回旧的 @appdata/sources。
    """
    for name in ("KB_KNOWLEDGE_ROOT", "KB_STORAGE_ROOT"):
        value = str(env.get(name) or "").strip()
        if value:
            return os.path.realpath(os.path.abspath(os.path.expanduser(value)))
    pointer = str(env.get("KB_STORAGE_ROOT_FILE") or "").strip()
    if not pointer:
        pointer = str(repo_root().parent / "知识存储位置.txt")
    try:
        with open(pointer, encoding="utf-8") as f:
            for line in f:
                raw = line.strip()
                if raw and not raw.startswith("#"):
                    return os.path.realpath(os.path.abspath(os.path.expanduser(raw)))
    except OSError:
        pass
    return ""


def _shared_output_candidates() -> list[Path]:
    parents = [Path("/vol2/1000/输出文件")]
    try:
        for item in sorted(glob("/vol[0-9]*/*/输出文件")):
            path = Path(item)
            if path not in parents:
                parents.append(path)
    except OSError:
        pass
    return [path / "知识中枢输出文件" for path in parents]


def _default_output_dir(
    env: Mapping[str, str], kb_root: Path, kb_data_dir: Path, default: Path
) -> Path:
    """与旧应用共用输出目录解析，避免新智能体和旧站交付文件落在两个地方。"""
    for name in ("KB_OUTPUT_DIR", "KB_OUTPUT_ROOT", "RAG_OUTPUT_DIR", "RAG_EXPORT_DIR"):
        value = (env.get(name) or "").strip()
        if value:
            return Path(value).expanduser()
    chosen = ""
    output_file = (
        env.get("KB_OUTPUT_DIR_FILE")
        or env.get("RAG_OUTPUT_DIR_FILE")
        or str(kb_data_dir / "config" / "output_dir.txt")
    )
    try:
        chosen = Path(output_file).expanduser().read_text(encoding="utf-8").strip()
    except OSError:
        chosen = ""
    if chosen and Path(chosen).is_absolute():
        return Path(chosen)
    for candidate in _shared_output_candidates():
        if candidate.parent.is_dir():
            return candidate
    return kb_root / "exports"


@dataclass(frozen=True)
class ProductSettings:
    profile: str
    host: str
    port: int
    kb_root: Path
    kb_data_dir: Path
    kb_sources_dir: Path
    kb_output_dir: Path
    kb_materials_dir: Path
    langbot_data_root: Path
    repo_root: Path

    def ensure_directories(self) -> None:
        for path in (
            self.kb_root,
            self.kb_data_dir,
            self.kb_sources_dir,
            self.kb_output_dir,
            self.kb_materials_dir,
            self.langbot_data_root,
        ):
            path.mkdir(parents=True, exist_ok=True)

    def apply_to_env(self) -> dict[str, str]:
        """把产品设置投影到 kb_core 读取的环境变量。

        ``kb_core.config`` 在首次 import 时按环境变量计算路径，所以产品入口必须在
        导入产品 app / kb_core 之前调用本方法。模型路径（KB_MODEL_PATH/KB_ONNX_MODEL）
        不由这里覆盖：第 4 步真实检索可由调用方把模型指向只读的旧仓库模型目录。
        """
        values = {
            "KB_ROOT": str(self.kb_root),
            "KB_DATA_DIR": str(self.kb_data_dir),
            "KB_SOURCES_DIR": str(self.kb_sources_dir),
            "KB_OUTPUT_DIR": str(self.kb_output_dir),
            "KB_MATERIALS_DIR": str(self.kb_materials_dir),
        }
        os.environ.update(values)
        return values

    def validate(self) -> None:
        if self.profile not in PROFILES:
            raise ValueError(f"KB_PROFILE 必须是 {', '.join(PROFILES)} 之一：{self.profile}")
        if not 1 <= self.port <= 65535:
            raise ValueError(f"PRODUCT_PORT 越界：{self.port}")
        if self.profile != "prod":
            production_data = repo_root().parent / "data"
            dev_roots = (
                self.kb_root,
                self.kb_data_dir,
                self.kb_sources_dir,
                self.langbot_data_root,
                self.kb_materials_dir,
            )
            for path in dev_roots:
                if path.resolve() == production_data or production_data.resolve() in path.resolve().parents:
                    raise ValueError(f"{self.profile} 模式禁止把数据根指向生产数据：{path}")
        if self.profile == "prod" and not self.kb_output_dir.is_absolute():
            raise ValueError(f"生产输出目录必须是绝对路径：{self.kb_output_dir}")

    def public_status(self) -> dict:
        return {
            "edition": "kb-next",
            "profile": self.profile,
            "data_roots_configured": True,
            "kb_root_exists": self.kb_root.is_dir(),
            "kb_output_exists": self.kb_output_dir.is_dir(),
            "langbot_data_exists": self.langbot_data_root.is_dir(),
        }


def load_settings(
    env: Mapping[str, str] | None = None,
    *,
    profile: str | None = None,
    host: str | None = None,
    port: int | None = None,
) -> ProductSettings:
    env = os.environ if env is None else env
    chosen_profile = (profile or _env(env, "KB_PROFILE", "dev")).strip().lower()
    if chosen_profile not in PROFILES:
        raise ValueError(f"KB_PROFILE 必须是 {', '.join(PROFILES)} 之一：{chosen_profile}")

    dev = _default_dev_root()
    if chosen_profile == "prod":
        # 发布树里 kb-next/ 与旧知识中枢同级；打包安装后不能假定 NAS 的 /vol2 路径。
        default_kb_root = str(repo_root().parent)
        default_port = 8765
        default_host = "127.0.0.1"
        default_output = ""
    else:
        default_kb_root = str(dev / "kb-root")
        default_port = 18765
        default_host = "127.0.0.1"
        default_output = str(dev / "outputs")

    kb_root = Path(_env(env, "KB_ROOT", default_kb_root)).expanduser()
    knowledge_root = _configured_knowledge_root(env)
    if chosen_profile == "prod":
        kb_data_dir = Path(_env(env, "KB_DATA_DIR", str(kb_root / "data")))
        kb_sources_dir = Path(_env(env, "KB_SOURCES_DIR", str(kb_root / "sources")))
        langbot_data_root = Path(_env(env, "LANGBOT_DATA_ROOT", str(kb_root / "data" / "product")))
    else:
        kb_data_dir = Path(_env(env, "KB_DATA_DIR", str(kb_root / "data")))
        kb_sources_dir = Path(_env(env, "KB_SOURCES_DIR", str(kb_root / "sources")))
        langbot_data_root = Path(_env(env, "LANGBOT_DATA_ROOT", str(dev / "langbot-data")))

    kb_output_dir = (
        Path(default_output).expanduser()
        if chosen_profile != "prod"
        else _default_output_dir(env, kb_root, kb_data_dir, Path(default_kb_root) / "exports")
    )
    kb_materials_dir = Path(
        _env(env, "KB_MATERIALS_DIR", str(langbot_data_root / "materials"))
    ).expanduser()
    if chosen_profile == "prod" and knowledge_root:
        kb_data_dir = Path(knowledge_root) / "系统数据"
        kb_sources_dir = Path(knowledge_root) / "原件库"
        kb_output_dir = Path(knowledge_root) / "导出"
        kb_materials_dir = Path(knowledge_root) / "系统数据" / "agent_materials"

    settings = ProductSettings(
        profile=chosen_profile,
        host=host if host is not None else _env(env, "PRODUCT_HOST", default_host),
        port=port if port is not None else int(_env(env, "PRODUCT_PORT", str(default_port))),
        kb_root=kb_root,
        kb_data_dir=kb_data_dir,
        kb_sources_dir=kb_sources_dir,
        kb_output_dir=kb_output_dir,
        kb_materials_dir=kb_materials_dir,
        langbot_data_root=langbot_data_root,
        repo_root=repo_root(),
    )
    settings.validate()
    return settings


def with_overrides(settings: ProductSettings, **changes) -> ProductSettings:
    updated = replace(settings, **changes)
    updated.validate()
    return updated
