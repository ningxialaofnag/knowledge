# 第三方组件与许可

本产品包含并修改了上游 LangBot 代码。产品自身许可见 `LICENSE`（CC BY-NC 4.0，禁止商用；方志宁）。

## 直接带入的第三方组件

| 组件 | 版本 | 来源 | 许可 | 许可文本 |
|---|---|---|---|---|
| LangBot | v4.12.3（`df40f3d9e209f8bd3f2ad08bc26d296103fa6da8`） | https://github.com/langbot-app/LangBot | Apache-2.0 | `LICENSES/LangBot-Apache-2.0.txt` |
| LangBot Plugin SDK（`langbot-plugin`） | 0.7.36 | 同上，`sdk/` | Apache-2.0 | `LICENSES/LangBot-Plugin-SDK-Apache-2.0.txt` |
| LocalAgent | 0.2.22 | 同上，`plugins/Runner/LocalAgent` | Apache-2.0（随 LangBot 仓库） | 同 LangBot |
| 写作需求访谈 Skill（Grill Me / grilling） | 上游 main（按 2026-12-20 抓取） | https://github.com/mattpocock/skills/tree/main/skills/productivity/grilling | MIT | `LICENSES/mattpocock-skills-MIT.txt` |

我们对 LangBot 源树的改动记录在 `docs/UPSTREAM.md`，包括版本元数据适配、云/遥测/市场默认值断开、新增 `pkg/product` 与 V0A 原型迁入。

写作需求访谈 Skill 按 Matt Pocock 的 `grilling` 做了中文写作化改编，保留 MIT 许可和版权声明；原文见仓库 `skills/productivity/grilling/SKILL.md`，本项目内置版本位于 `builtin/skills/grilling/SKILL.md`。

## 当前 Python 依赖

截至第 2 步，`kb-next` 的 venv 有 78 个第三方包（含本地 SDK 与开发/测试包）。逐包清单位于：

- `docs/THIRD-PARTY-INVENTORY.md`（表格）
- `docs/evidence/step-2/third-party.json`（机器可读，含版本/许可/上游主页）

清单由 `tools/scan_third_party.py` 从已安装包的 METADATA / LICENSE 生成；没有未知许可项（`unknown_license=0`）。其中 `langbot-plugin` 是本地 SDK（Apache-2.0），`protobuf-py-ext` 元数据缺许可字段，按同项目 `protobuf-py` 记为 Apache-2.0，V11 再逐项复核许可证文本。

## 说明

- 本文件不是完整许可证汇编；完整许可证文本与逐项复核在第 12/19 步的 V11 执行并留证。
- 新增第三方 Skill/插件必须逐项登记 SPDX 许可；没有明确开源许可或授权的包不得安装。
- 产品不使用 LangBot 商标/Logo/市场名；保留 LangBot 署名与许可文本。

## 扩展中心的开源扩展登记

静态目录 `builtin/extensions.json` 中的非内置条目必须写明来源、版本、SPDX 许可证、兼容范围、权限与组件类别；加载时逐项校验，未通过的不显示为可安装。

| 扩展 | 来源 | 版本 | 许可 | 说明 |
|---|---|---|---|---|
| GoogleSearch | https://github.com/langbot-app/langbot-plugins/releases/tag/0.0.1.alpha.1 | 0.1.2 | Apache-2.0 | 仅作为开源 GitHub Release 示例条目；许可证来自上游仓库，插件包不做改写 |
| HelloPlugin | https://github.com/langbot-app/langbot-plugins（`misc/HelloPlugin`） | 0.1.4 | Apache-2.0 | 仅作为开源仓库示例条目；许可证来自上游仓库 |

- 用户通过扩展中心安装的任何插件/Skill 保留其原有版权、许可证与 NOTICE；本地包缺少许可证时拒绝安装。
- 本产品不建设市场后台，不提供市场 API 或服务端上传；不在目录中收录市场、RAG、MCP 或页面机器人扩展。
- 扩展安装/启停/挂接/卸载记录在本地 `data/logs/settings-audit.jsonl`，只记动作、对象与字段名，不记字段值或密钥。
