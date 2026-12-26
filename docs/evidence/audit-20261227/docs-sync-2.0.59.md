# 2.0.59 Windows 说明对齐（仅文档，2026-12-27）

起点：2.0.59 已发布，但 README / 下载页 / 英文 README 仍有“Windows 未实机、无卸载器、无登录启动”的旧文案，与 2.0.54–2.0.59 的实机结果和已提供入口矛盾。

变更：README.md、README.en.md、docs/下载.md、docs/安装-Windows.md、CHANGELOG.md 对齐到 2.0.59；保留“仍无 Windows 原生桌面壳 / Windows 10、ARM64、32 位、真实 PaddleOCR、普通交互用户完整流程未验收 / A-10 未关闭”的边界。未改产品代码、版本、安装包或生产服务。

## 核对命令与输出
```text
$ PATH="$PWD/venv/bin:$PATH" ./scripts/kb_ver.sh --check
  ✓ kb-next/docs/UPSTREAM.md（回退文案）: 2.0.59
  ✓ CHANGELOG 顶部: 2.0.59
✓ 版本一致：2.0.59

$ ./venv/bin/python scripts/kb_download_page.py --check-docs
下载页已是最新，无需改动

$ ./venv/bin/python scripts/kb_release.py --check-docs
✓ 文档里没有陈旧的版本下载链接（当前 2.0.59）

$ git diff --check
rc=0
```
