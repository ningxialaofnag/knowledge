# 2.0.82（2026-12-29）：文件夹/拖拽上传只收知识库支持的文档类型

## 现象
用户选择「上传整个文件夹」准备上传文档时，文件夹里的压缩包与其他无关文件也会一并被上传，不符合「只上传知识库支持的文件类型」的既有要求。

## 根因
`templates_user/main.html` 的 `fsUploadFolder` / `fsUploadFiles` / 拖拽入口把 files 全量交给 `fsPost`；后端 `kb_core/knowledge/docupload.py::save_upload_stream` 也没有扩展名白名单（旧 `upload_handler.py` 的 2026-12-11 注释还明确改成「任何类型都先收下归档」），导致不支持的类型真实落盘进文档库。

## 修法
- 前端新增 `UP_EXTS`（`.doc .docx .pdf .ppt .pptx .xls .xlsx .wps .md .markdown .txt .csv .html .htm`）与 `upSupported()`；`fsUploadFiles`、`fsUploadFolder`、`fsPost`（覆盖拖拽）统一过滤，跳过的不上传并提示数量；文件夹确认弹窗显示「支持 X 个 / 已跳过 Y 个」；单文件输入加 `accept` 白名单。
- 后端 `docupload.UPLOAD_EXTS` + `is_upload_supported()` 在 `save_upload_stream` 入口强制校验，非法扩展名抛 `ValueError('不支持的文件类型，已跳过…')`，不创建目录/临时文件/历史。
- 白名单与 `stats.CANDIDATE_EXTS` / `dirsync.DOC_EXTS` / `kb_core.docindex.EXTS` 保持一致。

## 验证
- `kb-next/tests/kb_core/test_upload_history.py`：4 passed（新增 `test_upload_rejects_unsupported_file_types`：`.zip/.jpg/.exe/.rtf/.json/.py/.DS_Store` 全部被拒且不落盘；`.docx/.pdf/.pptx/.xlsx/.md/.txt/.wps` 正常保存）。
- `py_compile` 通过。
- 飞牛实机：部署 2.0.82 文件后按上述接口验证。

## 飞牛实机（2.0.82，2026-12-29 11:41）
- 用 2.0.82 正式 FPK 载荷整体覆盖 `/vol1/@appcenter/kb-agent/kb` 并重启；`/api/version` → `2.0.82`；主页 HTML 含 `UP_EXTS`/`上传整个文件夹` 新脚本。
- 直传实测（经 8765，带 X-KB-Shell:1）：
  - 上传 `坏文件.zip` → `ok=false`，`rejected=[{path:坏文件.zip, error:不支持的文件类型，已跳过（仅支持 DOC/DOCX/PDF/PPT/PPTX/XLS/XLSX/WPS/MD/TXT/CSV/HTML）}]`，未落盘。
  - 上传 `上传白名单自检.txt` → `ok=true`，写入 `/vol1/知识中枢资料/原件库/我的文档/上传白名单自检.txt`；验证后已删除该临时文件。
- `/api/update/status`（应用中心版）→ `mode=unsupported, supported=false, can_apply=false, reason=飞牛应用中心版请通过应用中心更新 FPK 安装包（不支持应用内自升级）`，误判已消除。
- Gitee/GitHub 发行版均回读 `v2.0.82` 三附件（FPK 83.7MB / DMG 56.0MB / Windows ZIP 51.8MB），旧 v2.0.81 发行版已清理；下载页已更新为 2.0.82。
