# 审计修复最终门交付清单（S-511～S-560 / W-01～W-50）

- 汇总时间：2026-12-26；主线 `sync-055`；汇总时 HEAD **562e39f3**（工作区干净）。
- 基线：`0c392a5a`（工作区干净）；开工前 `check.sh` = 1185 + 103 passed / RC=0（见 [BASELINE.md](BASELINE.md)）。
- 结论：**50/50 条修复完成、回归通过、一事一提交**；工程侧仍有一个**发布前闸门阻断项 S-566**（既有证据文件含内网地址），**是否发布仍待用户确认**。
- 本文仅汇总既有证据，不改产品代码/测试/配置/数据/服务/版本，未推送、未打包、未动 NAS。

> **2026-12-26 后续更新**：用户指示按既定计划继续后，已完成 **W-51～W-53**（S-565、S-564、S-562 的 1+2）与 **S-566 方案 A**（当前树证据脱敏）；全量 `check.sh` **1414+173 passed exit 0**，`secret_scan --rev HEAD` **阻断项 0/提示项 2**。详见 [NEXT-BATCH-RESULT.md](NEXT-BATCH-RESULT.md)。（2026-12-26 03:12 补记：W-53 第 3 条会话写入层 guard 已补完，全量 `check.sh` **1418+173 passed exit 0**，见 [W-53/README-step3.md](W-53/README-step3.md)。）（2026-12-26 03:13 补记：W-54/S-561 显式前进清洗入口已实现并验证，全量 `check.sh` **1426+173 passed exit 0**；本机已装数据只读干跑候选 0，未对其它部署执行，见 [W-54/README.md](W-54/README.md)。）（2026-12-26 03:20 补记：W-51～W-54 后在隔离空库实例上复跑实网 UI 门，`audit.py` **5 档 × 20 页 = 100 项 FAIL: 0**、写作输入条 **10/10 PASS**、`secret_scan --rev HEAD` 阻断项 0/提示项 2；见 [FINAL-RECHECK-20261226](FINAL-RECHECK-20261226/README.md)。）仍待用户决定：是否发布、S-561 其它部署清洗口径、S-566 历史重写（B）。

## 1. 结果一览

| 项 | 结果 | 证据 |
|---|---|---|
| 逐条修复 | W-01～W-50 **50/50** 已修，台账 S-511～S-560 全部「已修」 | [修复任务清单](../../修复任务清单-审计S511-S560.md)、docs/ISSUES.md |
| 逐条证据 | 50 个 W 证据目录、50 份 README 齐全 | docs/evidence/audit-fix-S511-S560/W-01..W-50 |
| 一事一提交 | 50/50 条各有唯一提交，四要素齐全、单亲、祖先链完整、0 违规 | [D-GATE/w-commit-chain-verify.txt](D-GATE/w-commit-chain-verify.txt) |
| 全量门禁 | `kb-next/scripts/check.sh`：**1403 passed + 173 passed**，RC=0（HEAD 78323e4e 复跑） | [D-GATE/final-gate-2nd-pass.txt](D-GATE/final-gate-2nd-pass.txt) |
| D 门实网补跑 | `tools/ui/audit.py` 5 档 × 20 页 = 100 项 **FAIL: 0**；`check_writing_composer.py` **10/10 PASS** | [D-GATE/README.md](D-GATE/README.md) |
| 版本与完整性 | `kb_ver --check` ✓ 2.0.0；`check_release_integrity.sh "$PWD" source` OK | [D-GATE/final-gate-preflight.txt](D-GATE/final-gate-preflight.txt) |
| 密钥闸门 | **阻断项=1（RC=1）**：既有证据文件内网地址 → 登记 S-566 | [D-GATE/final-gate-2nd-pass.txt](D-GATE/final-gate-2nd-pass.txt)、[D-GATE/S-566-assessment.md](D-GATE/S-566-assessment.md) |
| 发布 | **未发布**：未推送公开镜像、未打包、未升版本、未升级已安装生产 | 本轮全部提交为本地提交 |

补充数字：50 条 W 提交合计改动文件 746 个（含测试与证据）；涉及测试文件 58 个（按去重计）。D 门实网实例 `/api/about` = 2.0.0 / commit `e9446014`，`/api/skills` 24 条；实例已停、端口已释放、临时根已清（隔离空库，未动已安装生产 8765～8768）。

## 2. 50 条任务 → 提交对照

| W | 审计 | 提交 | 标题 |
|---|---|---|---|
| W-01 | S-526 | `312f885b` | 技能安装固定已校验 IP，关闭 DNS rebinding SSRF |
| W-02 | S-527 | `75cf0b13` | 旧 zip 上传统一安全校验并补全安装元数据 |
| W-03 | S-543 | `d021ad83` | 安装 URL 落库审计响应统一脱敏 |
| W-04 | S-533 | `d494cf49` | 会话meta统一单写者并隔离旧run事件 |
| W-05 | S-536 | `2cba9672` | 损坏meta_json显式告警保留原文并拒绝覆盖 |
| W-06 | S-534 | `bb70ba47` | 访谈方案失败回滚本轮并保留可重试回答 |
| W-07 | S-511 | `43ef63f9` | 换包失效旧契约并按新路线重建确认与运行 |
| W-08 | S-512 | `a6df8fee` | 成稿前失败回确认卡且版本只取明确正文 |
| W-09 | S-513 | `9930198c` | writing租约对账恢复、finish幂等与取消写作 |
| W-10 | S-514 | `92748be3` | 请求幂等键、并发去重重放与旧客户端兼容 |
| W-11 | S-515 | `e19508b6` | A1硬约束贯通brief/方案/证据/写手与确认卡 |
| W-12 | S-517 | `1438e898` | 本次运行解析模型贯通A5/A6并发审校并断言payload |
| W-13 | S-518 | `befe68ad` | A5/A6高强度问题逐条闭环，未闭环阻断终审与交付 |
| W-14 | S-516 | `694a6c94` | 长原稿全文入case、无损分段处理与全文校验 |
| W-15 | S-528 | `03824baa` | 显式跨年ISO日期区间按两年解析，反序拒绝 |
| W-16 | S-523 | `e0179c8c` | 时间窗默认严格、补料显著标注并修正清单声明 |
| W-17 | S-524 | `01fca350` | 标准号按基础号与年代核对，正确年代不再误报 |
| W-18 | S-519 | `21bf475b` | 逐句依据检查、收窄引用剥离、自检重算未依据集合 |
| W-19 | S-520 | `d2f00cff` | 数字核查按指标跨全部相关素材句汇总 |
| W-20 | S-521 | `5e1e48c2` | 模型自检严重度契约化，强制遗漏进入终审阻断 |
| W-21 | S-522 | `b053bf77` | 章节完整性只看标题行，正文泛词不再假命中 |
| W-22 | S-525 | `eabb3570` | 真v2迁移补齐prepare参数与A5/A6清单输入后再校验骨架 |
| W-23 | S-529 | `40b8cac8` | 检索异常汇总为retrieval_errors并由产品与清单披露 |
| W-24 | S-530 | `183f4051` | 无依据句占比统一句/句并让终审使用真实ungrounded |
| W-25 | S-531 | `9caa0a59` | 模型自检分块覆盖全文并分离失败坏JSON与通过 |
| W-26 | S-532 | `6e6ae6f1` | 忽略回显取最后根对象/数组，严重度未知按blocker阻断 |
| W-27 | S-535 | `35d60013` | skills=None保留手工选择，[]才回自动并关闭S-563回滚残余 |
| W-28 | S-537 | `35d0a1b4` | 换包同步重置writing_pipeline，历史不再把旧件当当前下载 |
| W-29 | S-538 | `88bd7794` | 写后rewrite到审校修订润色必须有新原稿，不得取请求句 |
| W-30 | S-539 | `808477c7` | 合规核查XLSX不可信文本强制字符串单元格 |
| W-31 | S-540 | `3df2796c` | docx/xlsx回退md/csv使用真实键并醒目提示 |
| W-32 | S-541 | `2bd44538` | 待确认清单收齐未闭环warning/audit行，版式失败不可交付 |
| W-33 | S-542 | `ed4d1149` | 仅LICENSE文件包识别SPDX或记录包内LICENSE未识别并落库展示 |
| W-34 | S-544 | `5c396f79` | 技能excludes经归一目录le路由保留并生效 |
| W-35 | S-545 | `4cbcc694` | 换包确认断流恢复使用实际发送label |
| W-36 | S-546 | `b51170b8` | 写作readiness与安装技能链接统一_parent留在嵌入壳 |
| W-37 | S-547 | `be48f6fa` | 新对话清附件并中止/忽略旧流，防串写新页 |
| W-38 | S-548 | `e30babaf` | 方案失败流补发回滚后的writing_prep视图 |
| W-39 | S-549 | `71134d1a` | 历史切换成功才改SID，失败保旧会话并报错 |
| W-40 | S-550 | `c7fe7301` | 写作UI巡检迁到真实技能DOM并纳入静态门禁 |
| W-41 | S-551 | `be552372` | 归档旧六步pipeline并对建议替换fail-closed |
| W-42 | S-552 | `776d8f98` | 工具授权与调用审计传播case_id |
| W-43 | S-553 | `122a1468` | 导出使用唯一临时名并原子发布，防同秒碰撞 |
| W-44 | S-554 | `ebc0428b` | kbx_audit_log按workspace/instance隔离并迁移旧行 |
| W-45 | S-555 | `b0be64f7` | /api/skills空缓存重载真实目录，异常显式报错 |
| W-46 | S-556 | `53fc580d` | 多任务包保留A1任务判断不取首项覆盖 |
| W-47 | S-557 | `d29d29bf` | confirm带skills时校验一致，不一致明确拒绝 |
| W-48 | S-558 | `6d6182bb` | 写后换包技能集合比较忽略顺序仍检测增删 |
| W-49 | S-559 | `0cc535a4` | 访谈历史保留32条与max_rounds8轮对齐 |
| W-50 | S-560 | `e9446014` | 五项对齐写作页文档/真实UI并清理vol2路径 |

## 3. 残余与计划外发现

| 编号 | 状态 | 说明 | 证据 |
|---|---|---|---|
| S-561 | 已提供工具（W-54） | W-03 残余：历史已落库 URL 原文未清。**本机只读盘点**：已安装 2.0.0 数据 install / version / audit 各 24 行、敏感 query/fragment/userinfo 残留 0、旧 manifest 0。**W-54**：显式前进清洗入口已实现并验证（默认干跑；`--apply` 备份原值 + 规范化 + 审计；幂等；可回滚；本机只读干跑候选 0 未改数据）；**其它部署（NAS，未访问）是否执行待用户口径** | [W-03/legacy-url-inventory-20261226.txt](W-03/legacy-url-inventory-20261226.txt)、[W-54/README.md](W-54/README.md) |
| S-562 | 待评估 | W-04 残余：旧写作 run 收尾与迟到助手消息残余窗口；建议固定 confirm run_id + 会话层当前 run 校验（触及 conversations 写入边界） | [RESIDUALS-ASSESSMENT.md](RESIDUALS-ASSESSMENT.md) |
| S-563 | 已修 | W-06 残余：失败回滚保留旧路由/手工技能（W-27 一并关闭） | [W-27/README.md](W-27/README.md) |
| S-564 | 待评估 | W-07 残余：换包重算丢请求 body 临时 materials；方案 A 存 prep state 快照 / B 提示重附 | [RESIDUALS-ASSESSMENT.md](RESIDUALS-ASSESSMENT.md) |
| S-565 | 待评估 | W-07 残余：首轮显式技能与文本关键词冲突时档案未对齐 | [RESIDUALS-ASSESSMENT.md](RESIDUALS-ASSESSMENT.md) |
| S-566 | 待评估（闸门阻断） | 最终门复扫新发现：`docs/evidence/docs-embed-all-tabs-1.6.6/measure-gateway.txt` 第 1/7/13/19 行含内网地址；1.6.6 提交 `fc44f8f3` 引入，已在 v1.6.6 / v2.0.0 / gitee main 公开历史。方案 A 只脱敏当前树 1 文件（推荐候选）/ B 重写历史（28 首父提交、89 文件、153 标签，不建议）/ C 不处理 | [D-GATE/S-566-assessment.md](D-GATE/S-566-assessment.md) |

## 4. 风险与未验证面

- **修复验证以离线/桩为主**：全量与 D 门均未真实调模型成稿、未做真实 WPS 授权同步、未做真实外部渠道入站；相关链路只保证既有契约与回归。
- **已安装生产未升级**：本机已安装 2.0.0 仍是发布时版本，本轮 50 条修复只在主线 `sync-055`；未重启/切换生产服务。只读观察当前 8765～8768 无监听（与 02:26 预检一致，本轮未启停）。
- **公开镜像未更新**：`gitee/main` 仍为 `8336186f`（接管时点），本轮修复未推送；GitHub 跟踪引用同为 `8336186f`。
- **S-566 闸门**：在用户决定前，`secret_scan --rev HEAD` 保持阻断项=1，不能宣称「最终门全过」或按正常流程推送。
- 版本号未变（仍 2.0.0）；本轮没有升版本、没有打包。

## 5. 待用户决定

1. S-566 选 **A / B / C**；
2. 是否**发布**（当前被 S-566 闸门阻断；发布含推送、打包、部署，需用户确认）；
3. ~~是否把 4 条残余排为下一批 W-51～W-54~~ **已排并完成（W-51～W-54 均已修，W-53 第 3 条、W-54 清洗入口均落地）**；
4. **W-54 残余待决**：是否对其它部署（NAS，未访问）或旧备份执行 S-561 清洗、审计原值备份的保留期限（工具默认干跑，不自动执行）；
5. ~~若排 S-562：是否接受改会话写入边界~~ **已补完**（见 W-53/README-step3.md）。

## 6. 相关证据索引

- [修复任务清单](../../修复任务清单-审计S511-S560.md) · [BASELINE.md](BASELINE.md) · [RESIDUALS-ASSESSMENT.md](RESIDUALS-ASSESSMENT.md)
- [D-GATE/README.md](D-GATE/README.md) · [D-GATE/final-gate-preflight.txt](D-GATE/final-gate-preflight.txt) · [D-GATE/final-gate-2nd-pass.txt](D-GATE/final-gate-2nd-pass.txt) · [D-GATE/w-commit-chain-verify.txt](D-GATE/w-commit-chain-verify.txt) · [D-GATE/S-566-assessment.md](D-GATE/S-566-assessment.md) · [D-GATE/cleanup.txt](D-GATE/cleanup.txt)
- [docs/HANDOFF.md](../../HANDOFF.md) · [docs/ISSUES.md](../../ISSUES.md)
