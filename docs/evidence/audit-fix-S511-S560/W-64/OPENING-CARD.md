# W-64 开工卡 — S-483 只读复核 + 新登记 S-577（commit-graph 缓存修复）（补卡）

- 时间：2026-12-26 05:57–06:00（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `6918e7a6`；版本 2.0.0。
- 依据：用户持续指示「继续按当前任务和既定计划往下做……遇到需要用户决定的事，先做完自己能做且不越界的部分」；ISSUES S-483（2026-12-24 登记，未修：「按铁律登记，不删除/改写 `.git` 内部 ref。后续需核对版本更新链路并单独处理」）。
- 批准范围（2026-12-25 21:05 用户指令）：唯一开发主线 = 本机 `/Users/kevin/知识中枢` 的 `sync-055`；NAS 只读部署环境、不改不动。
- 本次范围：**只读复核 S-483；修复 git 派生缓存 commit-graph（不删改任何 ref）；只改文档/证据**。不动产品代码、模板、服务、配置、端口、数据、版本号；不推送、不打包、不升级、不重写历史。
- 验收：`git show-ref refs/kb-update/tag` 指向有效对象；`git commit-graph verify` rc=0；`git fsck --full` rc=0 且 0 行输出；`git log --all`、`git status` 正常。
- 铁律提醒：只做已登记/已批准范围内的事；发现的新问题只登记不顺手改；涉及发布、生产、历史重写、密码等需用户明确确认。
- 备注：本轮为查 repack 是否可用执行了 `git repack -adn`；`-n` 在 git repack 里不是 dry-run（含义为「不运行 git-update-server-info」），实际完成了一次重打包并清理旧包内不可达对象，随后发现 04:12 的 split commit-graph 基座引用了其中 65 个提交 → 如实登记 S-577 并重建 commit-graph 缓存修复。详见 README。
