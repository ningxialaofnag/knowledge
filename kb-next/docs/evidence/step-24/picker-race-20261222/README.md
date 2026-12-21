# 文档管理慢网弹窗竞态修复（S-447，2026-12-22）

## 来源

- 2026-12-22 00:00 复跑生产 `docs_check.py` 时，在“上传目标切换”段落偶发失败：
  切换目标后的“回到文档库”被弹窗遮罩挡住；失败日志见 `docs-check-before-fix-failure.txt`。
- 进一步用 CDP 网络延迟 1800ms 稳定复现（远程手机慢网场景）：点进上传子目录后立即确认，
  弹窗会先关闭、目标正确切换，但之前发出的 `/api/fs/list` 响应返回后再次 `openModal()`，
  把弹窗重新打开；目标“当前选择”在加载期间也停留在旧值。
- 同类风险存在于“移动到…”目录选择：列表加载期间“移到这里”仍可点，可能按上一个目录移动。

## 修复

- `main.html` 增加 `modalReq` 请求序号；`openModal()` / `closeModal()` 以及进入子目录时递增，
  旧列表响应返回后直接丢弃，不能再重开或覆盖弹窗。
- `upPickTarget()` 点击目录后立即把 `UT_PATH` 与“当前选择”改成所选中文路径；加载失败时恢复旧值。
- `fsMovePicker()` 加载目录时禁用“移到这里”并显示“加载中…”，列表返回后才恢复可点。
- 这两处都仍是“只读浏览目录”，确认动作本身没有改变上传/移动接口。

## 验证

- 慢网复现（CDP 延迟 1800ms）修复前：`repro-before-fix.txt`（确认后 2.59 秒弹窗重新出现）。
- 同一复现修复后：`repro-after-fix.txt`（确认后 5 秒内弹窗始终不重开，当前选择立即显示目录名）。
- `tools/ui/docs_check.py` 新增 5 项慢网断言（立即显示中文名、确认后不重开、目标仍为所选目录、
  移动加载禁用、移动加载后可确认）；生产 127.0.0.1:8765 **63 项 ok，DOCS: OK**，
  见 `docs-check-after-fix.txt`。
- `kb-next/scripts/check.sh`：**820 + 73 passed，EXIT=0**，见 `check.txt`。
- `tools/ui/audit.py --pages docs`：**17 档全 ok，FAIL: 0**，见 `ui-audit-docs.txt`；
  `tools/ui/audit.py` 全量 **17 档 × 8 页，FAIL: 0**，见 `ui-audit-full.txt`。
- 生产四个服务 active；版本仍 **1.1.0**，未升版、未推镜像、未打正式包。

## 备份与回退

- 改前模板备份：`backups/kb-next-docs-picker-pre-20261222-0010/files/main.html`（`git show bba8ff5:…`）。
- 本页模板由 `templates.py` 按 mtime 缓存热读，保存后下一次请求即生效，无需重启 `kb-next`；
  回退时把备份文件拷回 `kb-next/src/langbot/templates_user/main.html` 即可。
- 代码提交：`6b074ac`（Issue: ISSUES#S-447）；交接见仓库 `git log`。
