"""S-657：Box 原生文件工具不能在 Windows 上把合法工作区路径判成越界。

旧脚本用 ``path.startswith(allowed_root + '/')`` 做前缀判断；Windows 下
分隔符是反斜杠，且 abspath 会变成 ``C:\\...``，所以连 Workspace 根下的
文件也会被拒绝。脚本运行在 Box 内部，必须使用 Box 环境的 os.path。
"""
from __future__ import annotations

import asyncio
import ntpath
import posixpath
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
KB_SRC = ROOT / "kb-next" / "src"
SDK_SRC = ROOT / "kb-next" / "sdk" / "src"
for entry in (str(ROOT), str(KB_SRC), str(SDK_SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)


def _helper_for(path_module):
    from langbot.pkg.provider.tools.loaders import native

    namespace = {
        "os": types.SimpleNamespace(
            path=path_module,
            sep=path_module.sep,
            altsep=path_module.altsep,
        )
    }
    exec(native._BOX_PATH_HELPER, namespace)
    return namespace["_kb_path_allowed"]


def test_box_path_helper_accepts_windows_workspace_paths():
    allowed = _helper_for(ntpath)
    assert allowed(r"C:\Workspace\docs\a.txt", r"C:\workspace")
    assert allowed(r"C:\workspace", r"C:\workspace")
    assert not allowed(r"C:\workspace2\a.txt", r"C:\workspace")
    assert not allowed(r"D:\workspace\a.txt", r"C:\workspace")
    assert not allowed(r"C:\workspace\..\secret.txt", r"C:\workspace")


def test_box_path_helper_keeps_posix_boundary():
    allowed = _helper_for(posixpath)
    assert allowed("/workspace/docs/a.txt", "/workspace")
    assert allowed("/workspace", "/workspace")
    assert not allowed("/workspace2/a.txt", "/workspace")
    assert not allowed("/workspace/../secret.txt", "/workspace")


def test_native_box_scripts_compile_and_use_cross_platform_guard():
    from langbot.pkg.provider.tools.loaders import native

    class Loader(native.NativeToolLoader):
        def __init__(self):
            self.ap = None

    loader = Loader()
    loader._box_file_path = lambda path, query: (path, "/workspace")

    async def capture(script, query):
        compile(script, "<box-script>", "exec")
        return {"ok": True, "script": script}

    loader._run_workspace_file_script = capture
    query = object()
    scripts = [
        asyncio.run(loader._read_workspace_via_box("/workspace/a.txt", {}, query)),
        asyncio.run(loader._glob_workspace_via_box("/workspace", "*", query)),
        asyncio.run(loader._grep_workspace_via_box("/workspace", "x", None, query)),
    ]
    for result in scripts:
        script = result["script"]
        assert "def _kb_path_allowed(path, root):" in script
        assert "if not _kb_path_allowed(path, allowed_root):" in script
        assert "allowed_root + '/'" not in script
