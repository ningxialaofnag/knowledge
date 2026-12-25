# W-43 / S-553 证据说明：导出唯一临时文件 + 原子发布，避免同秒碰撞

范围：仅 **W-43 / S-553**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未启动服务；未真实调用模型。

- 开工 HEAD：`776d8f98`（W-42 / S-552，`sync-055`），工作区干净。
- 根因：`pack._docx`/`_xlsx` 把固定标题传给全局 `EXPORT_DIR` 的 `doc_write`/`xlsx_write`（文件名秒级时间戳）；同秒同标题多任务会先写同一个全局导出文件，后写覆盖先写，再 `shutil.move` 导致串包/覆盖；`_into` 也不是同目录原子替换且失败无临时件清理。

## 修法

- `_docx` 导出文件名改为 `{safe(title)[:100]}_定稿_{uuid12}.docx`；`_xlsx` 改为 `合规差异核查表_{uuid12}`（传 `force_text=True` 保持 W-30 安全）。UUID 隔离共享导出目录，避免同秒同标题碰撞。
- `_into`：目标 run 目录中先生成唯一同目录临时件 `target.tmp-{uuid12}`，`shutil.copy2` 后 `os.replace(tmp_target,target)` 原子换名；成功后删除共享导出源；失败时清理临时目标并保留源文件（沿用原“挪不动留在原地不丢文件”的降级返回）。
- 目标路径与单任务输出内容不变（仍 move 到 `out_dir/want_name.ext`）；未改 `doc_write`/`xlsx_write` 工具本身/其它调用。
- 新增测试：同一秒/同标题连续导出 docx 和 xlsx，断言传给工具的导出名互不相同、各自目标内容分别来自各自导出文件（不串）；模拟 `copy2` 失败，断言返回源文件且 run 目录无 `.tmp-*` 残留。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行 `tests/kb_core/test_pack_export_unique.py` → **2 failed**，exit 1；旧固定文件名碰撞/串内容、旧 `_into` 无临时清理。
- `targeted-green.txt`：`tests/kb_core/test_pack_export_unique.py` → **2 passed**，exit 0。
- `ruff.txt`：`ruff check src/kb_core/writing/pack.py tests/kb_core/test_pack_export_unique.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1391 passed + 173 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1391+171，本项新增 2 个用例即 1391+173）。

## 行为边界

- 同秒同标题的不同任务：共享导出目录文件名唯一，不互相覆盖；各自最终 run 目录文件内容来自各自导出，不串包。
- 发布失败：同目录唯一临时件被清理，源文件保留并返回原路径（降级不丢内容）；成功：`os.replace` 原子替换后清理源；单任务导出目标/正文/格式不变。
- 未改 W-30 XLSX 单元格文本安全、W-31 格式回退、W-32 清单/版式、W-42 审计 case_id 等；未改导出命名全局配置或工具其它调用；计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/kb_core/writing/pack.py`、新增 `kb-next/tests/kb_core/test_pack_export_unique.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
