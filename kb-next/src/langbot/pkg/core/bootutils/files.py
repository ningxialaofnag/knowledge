from __future__ import annotations

import os
import shutil
from pathlib import Path


required_files = {
    'config.yaml': 'templates/config.yaml',
}

required_paths = [
    'temp',
    'metadata',
    'logs',
    'labels',
]


async def generate_files() -> list[str]:
    from ...utils import paths as path_utils

    data_root = Path(path_utils.get_data_root())
    data_root.mkdir(parents=True, exist_ok=True)
    for rel in required_paths:
        (data_root / rel).mkdir(parents=True, exist_ok=True)

    generated_files = []
    for name, template in required_files.items():
        target = data_root / name
        if not target.exists():
            template_path = path_utils.get_resource_path(template)
            shutil.copyfile(template_path, target)
            generated_files.append(str(target))
    return generated_files
