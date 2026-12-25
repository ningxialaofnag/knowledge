# W-61 / S-576：e2b 上传发布测试在 macOS 的 /tmp 符号链接下误报（只改测试桩）

- 时间：2026-12-26 05:41–05:44（Asia/Shanghai）
- 范围：仅 `kb-next/sdk/tests/box/test_e2b_backend.py` 中 `test_upload_publishes_bytes_with_private_staging` 的测试桩（新增 6 行、改 2 行）；不改产品代码、不改版本、不发布/推送、不重写历史、不动凭据/服务/NAS。

## 现象

`kb-next/.venv/bin/python -m pytest sdk/tests/box/test_e2b_backend.py::test_upload_publishes_bytes_with_private_staging -q`

```
FAILED ... - langbot_plugin.box.errors.BoxError: Failed to publish workspace upload:
  File "<string>", line 193, in read_workspace_file
  File "<string>", line 180, in _parent_directory
NotADirectoryError: [Errno 20] Not a directory: 'tmp'
1 failed in 0.47s
```

W-60 记录：整个 `test_e2b_backend.py` 为 **1 failed, 132 passed**；干净 HEAD worktree 同样失败 → 既有失败，非注释改动引入。

## 根因

- `e2b_backend._file_transfer_once` 把上传暂存路径固定为 Linux 沙箱路径 `/tmp/langbot-file-transfer-<uuid>`；`file_io._parent_directory` 逐段用 `os.open(part, O_RDONLY|O_DIRECTORY|O_NOFOLLOW, dir_fd=...)` 打开路径。
- 该测试用宿主 Python **仿真**沙箱脚本（`_adapt_path_for_e2b` 被 monkeypatch 到 `tmp_path/workspace`），但暂存前缀 `/tmp/...` 没被映射。
- macOS 的 `/tmp` 是指向 `private/tmp` 的符号链接；`O_DIRECTORY|O_NOFOLLOW` 打开它返回 ENOTDIR（`NotADirectoryError: 'tmp'`）。真实 E2B 沙箱是 Linux，`/tmp` 是普通目录，所以这是**测试仿真环境的路径差异**，不是产品代码缺陷；`_parent_directory` 的 `O_NOFOLLOW` 防护不能放松。

## 修法（测试桩）

- 在测试里建 `staging_root = tmp_path / "staging"`，定义 `host_staging(text)` 把 `/tmp/langbot-file-transfer-` 前缀替换成 `str(staging_root) + "/"`；
- 假 `files.write(path, ...)` 写入 `host_staging(path)`；假 `commands.run(command, ...)` 在执行前对命令文本做同一替换（覆盖 `mkdir`、`python3 -c` 脚本与 `rm -rf` 清理）。
- 产品代码零改动；断言（含符号链接越界拒绝）原样保留。

## 证据（先红后绿）

```
修复前（HEAD 8ef48bd2）：test_e2b_backend.py → 1 failed, 132 passed
  （W-60/sdk-edited-tests.txt; sdk-base-HEAD-failure.txt）
同文件单测修复后：133 passed in 4.56s                    （targeted-e2b.txt）
W-60 的 5 个 SDK 测试文件：312 passed, 4 skipped（W-60 时 311 / 4 / 1 failed）
                                                          （five-sdk-files.txt）
$ cd kb-next && UV_NO_SYNC=1 bash scripts/check.sh
1448 passed, 15 warnings ...   /   173 passed, 7 warnings ...   RC=0
                                                          （full-check.txt）
$ ./scripts/secret_scan.sh → 阻断项=0 提示项=2，rc=0        （scan-worktree.txt）
$ git diff --check → DIFFCHECK_OK
```

`ruff check` 该文件 9 条均为既有（与 HEAD 版本一致），本次未新增。

## 边界

未改 `e2b_backend.py` / `file_io.py` 等产品代码；未改其它测试；未升版本（仍 2.0.0）、未发布/推送/访问远端、未重写历史、未换密码、未动服务/数据/NAS。S-571、S-566 B、S-573、S-561 其它部署清洗、发布 2.0.1 仍待用户。
