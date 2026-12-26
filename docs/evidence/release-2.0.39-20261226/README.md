# 知识中枢 2.0.39 发布与本机升级证据（S-630）

日期：2026-12-26 21:48（Asia/Shanghai）

## 根因

`fast_compile.py::candidates()` 中：

```python
try:
    if os.path.getsize(p) == 0:
        continue
except OSError:
    continue
    if p in done or attempts.get(p, 0) >= MAX_ATTEMPTS:
        continue
    out.append(p)
```

去重/失败次数过滤与 `out.append(p)` 被错误缩进到 `except OSError:` 之后，而 `except` 的首句已是 `continue`，所以正常文件成功取到大小后也永远走不到 `out.append(p)`，候选列表恒为空。界面「编译文档 30」「更新知识库」、`/api/run_task compile_docs` 看似启动，实际 0 篇送入模型；知识页 `kpages=0`、图谱 `nodes=0/edges=0`，nebula 全量 UI 巡检的 14 项失败也与空图/无数据相关。

## 修复与验证

- 将去重/失败次数过滤和 `out.append(p)` 恢复到 `for` 循环主体。
- 新增 `kb-next/tests/product/test_fast_compile_candidates.py`（抽取真实的 `candidates()` 函数逻辑）：先红 `assert [] == [small.docx, medium.pdf]`（1 failed）→ 修后 1 passed；覆盖非空入选、0 字节跳过、已编译跳过、失败 3 次跳过、非文档后缀跳过、按文件大小排序；`ruff` clean。
- 只读核对生产知识根（`KB_KNOWLEDGE_ROOT=/Users/kevin/知识中枢资料`）：修复前候选恒 0，**修复后 `candidate_count=229`**；最小候选 2,846 B PDF，见 `candidates-production.txt`。
- 完整门禁：`UV_NO_SYNC=1 hv kb-full-check-2039 bash kb-next/scripts/check.sh` → **1485 passed + 180 passed**，rc=0，62s，峰值 0.80 GB，峰值 CPU 99%。

## 发布物与本机

- 版本 `2.0.39`，提交 `631f469a9a096604c4c792fe9be3e7df76ef3922`，tag `v2.0.39`；壳 SHA-256 `6f270c2ad9292a1aefbde53345db4444e4d4302d4a13cf14212cf3be13b3caa1`（410,192 B）。
- FPK：`87,337,460 B`，SHA-256 `8d51b0b4fc72b02dcd2db820fbf025bc8e1327593237763fb487737c960515b8`；DMG：`52,834,024 B`，SHA-256 `452d92c6b44e169de00f7ae9d338c8107bf22ba8d82c2e1f4edee9eb8469b147`。DMG strict 验签 rc=0、dangling=[]、版本 2.0.39、payload `fast_compile.py` 含 `out.append(p)` 在正确层级。
- 发布遇到一次 GitHub DMG 上传 HTTP 000（FPK 已成功、旧 v2.0.38 保留），立即用 `kb_release.py --site github` 补传成功；最终 **GitHub、Gitee 都只剩 v2.0.39**（GitHub 498459145 / Gitee 1520312），各含 FPK+DMG；本地/远端 tag 只留 v2.0.39。
- 本机官方自升级操作 `20261226-214712-4b1a4e`：2.0.38→2.0.39，state=done；退旧壳清干净（3s）后重开，桌面壳 PID 58014，服务 58108/58109/58132/58255；三处壳 SHA 均为 `6f270c2a…`；`/api/about`=2.0.39 / `631f469a`。
- 清理：删除旧 2.0.38 FPK/DMG、构建缓存、4 个 tmp、161M 升级备份；`dist` 只剩 2.0.39 两包+用户手册，`系统数据/update/backups` 为空。

## 仍需下一步验证（新窗优先）

- 2.0.39 只完成了候选收集的离线回归与只读 229 篇核对；**尚未真实点「编译文档」跑模型产出知识页/图谱**。下一步建议先 `POST /api/run_task {"task":"compile_docs","limit":1}`（或界面点一次、limit 1），看 `logs/fast_compile.log` 是否出现成功行、`/api/kpages` 是否 total>0、`/api/nebula/meta` 是否 total_nodes/edges>0；注意调用真实 DeepSeek 模型、小批 1 篇，不要一次全跑 229 篇。
- NAS/Hnas 未动；旧版 2.0.38 包和备份已清理。
