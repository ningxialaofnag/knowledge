# 第三方组件与许可

本产品包含并修改了上游 LangBot 代码。产品自身许可见 `LICENSE`（MIT，方志宁）。

## 直接带入的第三方组件

| 组件 | 版本 | 来源 | 许可 | 许可文本 |
|---|---|---|---|---|
| LangBot | v4.12.3（`df40f3d9e209f8bd3f2ad08bc26d296103fa6da8`） | https://github.com/langbot-app/LangBot | Apache-2.0 | `LICENSES/LangBot-Apache-2.0.txt` |
| LangBot Plugin SDK（`langbot-plugin`） | 0.7.36 | 同上，`sdk/` | Apache-2.0 | `LICENSES/LangBot-Plugin-SDK-Apache-2.0.txt` |
| LocalAgent | 0.2.22 | 同上，`plugins/Runner/LocalAgent` | Apache-2.0（随 LangBot 仓库） | 同 LangBot |

我们对 LangBot 源树的改动记录在 `docs/UPSTREAM.md`，包括版本元数据适配、云/遥测/市场默认值断开、新增 `pkg/product` 与 V0A 原型迁入。

## 当前 Python 依赖

截至第 2 步，`kb-next` 的 venv 有 78 个第三方包（含本地 SDK 与开发/测试包）。逐包清单位于：

- `docs/THIRD-PARTY-INVENTORY.md`（表格）
- `docs/evidence/step-2/third-party.json`（机器可读，含版本/许可/上游主页）

清单由 `tools/scan_third_party.py` 从已安装包的 METADATA / LICENSE 生成；没有未知许可项（`unknown_license=0`）。其中 `langbot-plugin` 是本地 SDK（Apache-2.0），`protobuf-py-ext` 元数据缺许可字段，按同项目 `protobuf-py` 记为 Apache-2.0，V11 再逐项复核许可证文本。

## 说明

- 本文件不是完整许可证汇编；完整许可证文本与逐项复核在第 12/19 步的 V11 执行并留证。
- 新增第三方 Skill/插件必须逐项登记 SPDX 许可；没有明确开源许可或授权的包不得安装。
- 产品不使用 LangBot 商标/Logo/市场名；保留 LangBot 署名与许可文本。

