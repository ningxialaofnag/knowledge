# W-45 / S-555 证据说明：/api/skills 空缓存重载真实目录，失败显式报错

范围：仅 **W-45 / S-555**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未启动服务；未真实调用模型。

- 开工 HEAD：`ebc0428b`（W-44 / S-554，`sync-055`），工作区干净。
- 根因：`routes_shell._skills_payload` 只读 `product_skills.cached_catalog()`，空缓存时直接回退 `builtin_skill_specs()`，已安装外部技能消失且接口仍 `ok:true`；`skills.update_skill/write_skill_file` 清空 `_catalog` 后只刷新管理器、不重建快照，启动预热异常也只 warning，外部目录异常被静默种子掩盖。

## 修法

- `routes_shell` 新增 async `_skills_payload_for_api(ap)`：
  - `ap.product_skills` 存在且 `cached_catalog()` 为空时，调用 `await skills.catalog(force=True)` 重载真实仓库目录；重载后仍空则抛错（不退回种子）。
  - 非空缓存正常直接复用，不额外重载；无 `product_skills` 的最小开发核心仍走原种子展示（ap=None 场景不受影响）。
- `/api/skills` 与 `/api/skills/get` 改为 await 该 helper；重载/目录异常捕获后返回 HTTP 503 + `{ok:false,error:'技能目录暂时不可用：…'}`，不再静默返回只有种子且 ok 的响应；get 同样先确保目录。
- `skills.update_skill` / `write_skill_file` 清 `_signature/_catalog` 后 `_refresh_manager` 完再 `await self.catalog(force=True)` 重建真实目录快照；重建失败只 warning（缓存保持空，下一次 API 会再次重载或显式报错），不阻断保存结果。
- 新增 `tests/product/test_skill_catalog_refresh.py`：空缓存首次 `/api/skills` 调 catalog 一次并返回外部技能（非种子）；catalog 异常返回 503 `ok:false` 无 skills；非空缓存不调用 catalog 且原样返回。
- 未改 `_skills_payload` 同步种子回退、安装/仓库接口、W-44 作用域；未新增依赖/服务。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行新接口测试 → **2 failed, 1 passed**，exit 1；旧 `/api/skills` 空缓存返回种子 `ok:true` 未重载，异常目录也仍 `200` 种子响应。
- `targeted-green.txt`：`test_skill_catalog_refresh.py test_step16_user_shell.py test_skill_meta.py test_skill_naming.py` → **31 passed**，exit 0。
- `ruff.txt`：变更的 `routes_shell.py`/`skills.py`/新测试 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1395 passed + 173 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1392+173，本项新增 3 个用例即 1395+173）。

## 行为边界

- 空缓存：`/api/skills` 会重载真实目录，外部已装技能出现在返回中（测试断言 ext-skill），不再只剩种子；重载异常/结果仍空 → HTTP 503 `ok:false` 明确错误，不静默假绿。
- 正常非空缓存：不额外 catalog 调用、返回原记录；minimal core `ap=None` 的种子只读 fallback 保留；`/api/skills/get` 同样受益。
- 保存技能/写技能文件后缓存重建；预览/安装等原流程测试通过；未改 W-44 隔离、W-46 多任务等后续项；计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/langbot/pkg/product/web_user/routes_shell.py`、`kb-next/src/langbot/pkg/product/skills.py`、新增 `kb-next/tests/product/test_skill_catalog_refresh.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
