"""产品运行配置：只从环境变量解析，不读旧 0.0.109 的配置文件。"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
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
            production_data = Path("/vol2/@appdata/trim.knowledgehub/rag-stack/data")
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
        if self.profile == "prod":
            expected_output = Path("/vol2/1000/输出文件/知识中枢输出文件")
            if self.kb_output_dir.resolve() != expected_output.resolve():
                raise ValueError(f"生产输出目录必须是 {expected_output}，实际 {self.kb_output_dir}")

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
        default_kb_root = "/vol2/@appdata/trim.knowledgehub/rag-stack"
        default_port = 8765
        default_host = "127.0.0.1"
        default_output = "/vol2/1000/输出文件/知识中枢输出文件"
    else:
        default_kb_root = str(dev / "kb-root")
        default_port = 18765
        default_host = "127.0.0.1"
        default_output = str(dev / "outputs")

    kb_root = Path(_env(env, "KB_ROOT", default_kb_root)).expanduser()
    if chosen_profile == "prod":
        kb_data_dir = Path(_env(env, "KB_DATA_DIR", str(kb_root / "data")))
        kb_sources_dir = Path(_env(env, "KB_SOURCES_DIR", str(kb_root / "sources")))
        langbot_data_root = Path(_env(env, "LANGBOT_DATA_ROOT", str(kb_root / "data" / "product")))
    else:
        kb_data_dir = Path(_env(env, "KB_DATA_DIR", str(kb_root / "data")))
        kb_sources_dir = Path(_env(env, "KB_SOURCES_DIR", str(kb_root / "sources")))
        langbot_data_root = Path(_env(env, "LANGBOT_DATA_ROOT", str(dev / "langbot-data")))

    settings = ProductSettings(
        profile=chosen_profile,
        host=host if host is not None else _env(env, "PRODUCT_HOST", default_host),
        port=port if port is not None else int(_env(env, "PRODUCT_PORT", str(default_port))),
        kb_root=kb_root,
        kb_data_dir=kb_data_dir,
        kb_sources_dir=kb_sources_dir,
        kb_output_dir=Path(_env(env, "KB_OUTPUT_DIR", default_output)).expanduser(),
        kb_materials_dir=Path(
            _env(env, "KB_MATERIALS_DIR", str(langbot_data_root / "materials"))
        ).expanduser(),
        langbot_data_root=langbot_data_root,
        repo_root=repo_root(),
    )
    settings.validate()
    return settings


def with_overrides(settings: ProductSettings, **changes) -> ProductSettings:
    updated = replace(settings, **changes)
    updated.validate()
    return updated
