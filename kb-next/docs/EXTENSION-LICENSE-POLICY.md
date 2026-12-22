# 扩展与插件许可证准入策略

本文件说明「系统设置 → 智能写作 → 插件与技能」扩展中心的准入口径；
它对应产品口径：LangBot 原生插件协议保留、知识库已替换为知识中枢，
**不启用在线插件市场后台/市场 API**，其它开源插件从 GitHub/Gitee Release
或本地 `.lbpkg` 安装。

## 1. 静态目录

- `builtin/extensions.json` 当前包含 **5 个内置核心扩展**（随产品提供）和
  **2 个开源示例插件**（GoogleSearch、HelloPlugin）。
- 静态条目在加载时逐项校验：`license` 必须在产品内置的 SPDX 标识白名单内、`core` 兼容当前
  上游版本、`permissions` 必须在允许的能力表内、`components` 必须是已支持的
  组件类型；校验失败条目不进入可安装列表，并记入 `invalid_catalog`。
- 静态条目可以指向 GitHub/Gitee Release 包或固定 commit 的仓库子目录；
  其它开源插件不在目录中预置，先下载 Release `.lbpkg`（或本地构建）后在
  「插件与技能」本地上传安装。

## 2. 插件安装准入

| 条件 | 规则 | 拒绝 code |
|---|---|---|
| 许可证 | 插件 `metadata.license`（本地/上传包）或静态目录 `license` 必须是有效 SPDX 标识；`UNKNOWN`、`NOASSERTION`、`NONE`、`PROPRIETARY`、`CUSTOM` 与空值拒绝 | `extension_license_missing` |
| 兼容性 | `core` 范围必须与当前上游版本兼容 | `extension_incompatible` |
| 权限 | 只允许已声明的 LangBot 能力；越权声明拒绝 | `extension_permission_*` |
| 组件 | 只允许已支持的 SDK 组件类别（Command/EventListener/Tool/Webhook/Runner/Page）；知识引擎/解析器组件随自带 RAG 下线 | `extension_component_invalid` |
| 来源 | 仅内置、GitHub/Gitee Release/仓库静态条目、本地 `.lbpkg`；不接受任意市场/服务端地址 | `extension_source_invalid` |

SPDX 允许示例：`MIT`、`Apache-2.0`、`BSD-3-Clause`、`GPL-3.0-only`；
复合表达式（如 `MIT OR Apache-2.0`）当前按单个标识校验，解析失败即拒绝。

## 3. 技能包

- 内置 12 个写作/办公技能 + 1 个迁入用户技能，随产品提供，不可卸载。
- 上传技能 `.zip` 时：`SKILL.md` frontmatter 的 `license` 或包内 `LICENSE`
  文件至少有一个；缺许可证拒绝（`extension_license_missing`）。
- 上传包不覆盖内置技能，源标记为 `local`/`user`。

## 4. 代码与界面位置

- 准入实现：`src/langbot/pkg/product/extensions.py`（`valid_license`、
  `load_catalog`、`ExtensionCenter.inspect_plugin`/`_prepare_skill_zip`）。
- 接口说明：`GET /api/product/settings/extensions` 的 `note` 字段
  （`EXTENSION_POLICY_NOTE`）。
- 页面说明：`templates_user/main.html`「插件与技能」扩展中心提示。
- 回归：`tests/product/test_extension_policy_text.py` 与
  `tests/product/test_step18_extensions.py`。
