# 第20步后：按用户纠偏恢复“智能写作”页与输入框下方模型选择（S-399）

- 时间：2026-12-20 17:40–18:00 CST
- 代码提交：`73e40f4`（恢复旧页、改名、模型选择、流式口径）、`4241f52`（设置/文档/管理模型链接改走 `_parent`）
- 生产：应用代码 `73e40f4` + `4241f52`，重启于 `4241f52`；之后只有文档/证据提交，`/api/about` 会随仓库 HEAD 变化；`kb-next` / `kb-next-gw` active；`appcenter-cli status trim.knowledgehub` = `running`
- 状态：**已实施并上线；站在这里写“待用户验收”，不写成用户已确认。** 5b2f8c1 的浅色“智能体”页已撤回，当前页是恢复后的“智能写作”页。

## 1. 用户纠偏（17:40）

用户指出三件事：

1. 产品入口/页面不能擅自改叫“智能体”，原名叫**智能写作**；“智能体”只是对它的俗称。
2. 整个对话框不要我们新做的那种浅色大改版、顶部堆字；要么照原来的样子，要么照 LangBot 的样子。
3. 模型选择应放在**输入框下面**，用户可选；主模型继承知识中枢系统设置，其他模型可在系统设置里再添加，用于对话和写作。

## 2. 根因

- S-397 为替换旧窗口，另做了 1284 行的浅色 `writing.html`；没有按开发手册 §12.1“复用旧 `agent.html`、先保持页面结构和配色”执行。用户 17:00 要的是“新对话窗口”，不是“换一张脸并改名”。
- 后端已有 `GET/POST /api/chat/models` 与 `/api/chat/stream` 的 `model_uuid` / `writing_model_uuid`，但写作页没有接模型选择；`/api/chat/stream` 还无法区分“没传”与“显式选回默认”，导致不能清掉会话级覆盖。
- 飞牛桌面 > 产品主壳 > 写作 iframe 的三层嵌套下，链接使用 `target="_top"` 会把飞牛桌面顶层替换成产品页；设置/管理模型链接应只让父级主壳导航。

## 3. 改动

| 项 | 做法 |
|---|---|
| 页面 | 从 `5b2f8c1^` 恢复原 `agent.html` 内容为 `writing.html`；恢复 `agent-light.css` / `agent-embed.css` / `agent-premium.css`；删除 S-397 做的浅色新页 |
| 名称 | 主壳导航、面包屑、iframe title、页面 title、消息角色、系统设置分组、消息提示统一“智能写作”；页面/主壳/设置正文不再出现“智能体” |
| 减字 | 去掉旧页上的“更新 Gitee”按钮和陈旧“第17步接入”提示；ready 时隐藏 readiness（只有模型/知识未就绪或入库未完成才显示提示）；hero/样例卡/继续上次保持原样 |
| 模型栏 | 输入框下方加一行：`模型` + 下拉 + `对话记住 · 写作仅本次`（选中非默认时出现）+ `管理模型` |
| 下拉内容 | 默认项“默认（继承系统设置）”；其余从 `GET /api/chat/models` 读取系统设置里已有的模型；名称为模型名，重名时附 Provider；默认项 title 显示当前系统默认模型 |
| 新建/切换会话 | 页面加载、点“新对话”、打开历史会话时刷新模型列表；打开会话读取 `session_model_uuid` 回填；模型列表失败时禁用下拉且不发送覆盖字段 |
| 流式请求 | 选模型后发送 `model_uuid` 和 `writing_model_uuid`：chat 分支用它写会话模型，writing 分支只用 `writing_model_uuid`，不写回角色；选回默认时两个字段发空串 |
| 后端清空 | `ProductWebChatService.stream_events` 的 `model_uuid` 改为 `None` 表示没带该字段、空串表示显式清空会话覆盖；HTTP 路由按 key 是否存在传入 |
| 设置入口 | `管理模型` 链接到 `/?page=settings#agent_model`，`target="_parent"`；设置这个分组已叫“智能写作”，里面仍有“添加 / 编辑 Provider”和“添加模型” |
| 外部能力 | 前端只读模型列表，不改系统默认/角色模型；模型管理仍在系统设置“智能写作 → 模型”完成（保持 D15/4.7 口径） |

## 4. 验证

| 检查 | 结果 | 证据 |
|---|---|---|
| 全量 check（final） | **747 passed + 54 passed，EXIT=0** | `check-final.log` |
| smoke_step16（final 完整 boot） | **49 checks 全 True，RESULT PASS**；root/writing 不含“智能体”，含 `modelSelect` / `model_uuid` / `writing_model_uuid` | `smoke-step16-final.log` |
| UI audit（5×20 页） | **100 项，FAIL:0**；agent 页有模型选择、且模型栏在输入框下方 | `audit-full.log`、`audit.json` |
| matrix（5 档×20 页） | **100 行，FAIL:0，console 0** | `matrix-full.log`、`matrix.json` |
| 浏览器拦截（dev，mock SSE，不发真实模型） | 选 m-extra → 两个字段都 `m-extra`；选回默认 → 两个字段都为空串；`console/pageerror = []` | `ui-model-test.json`、`desktop-*.png`、`mobile-*.png` |
| 模型栏位置 | 桌面 input bottom 740.4 < modelBar top 796.4；手机 701 < 763；audit 的 `writing_model_below_input` 通过 | `ui-model-test.json`、`audit-full.log` |
| FnOS 生产实测（全新登录） | 桌面图标 1 个；“智能写作”主壳/iframe；正文无“智能体”；下拉 = 默认 + `deepseek-v4-flash`；readiness `display:none`；点“管理模型”后顶层仍是飞牛桌面，产品主壳 iframe 变成 `?page=settings#agent_model`；设置页无“智能体”、有“智能写作”分组和“添加模型”；console 0 | `fnos-production-check.json`、`fnos-production-new-page.png`、`fnos-production-settings-model.png` |
| 生产健康 | 重启时应用代码 `4241f52`（`/api/about` 反映仓库 HEAD，文档提交后会向前走）；两个服务 active；appcenter `running`；`/api/chat/models` 返回真实模型 `deepseek-v4-flash` 与默认 UUID | 现场命令记录、`fnos-production-check.json` |

说明：UI audit / matrix 在 `73e40f4` 上执行（17:51–17:53），之后 `4241f52` 只改了链接 `target="_top"`→`_parent` 和对应测试断言；该链接行为在 FnOS 生产实测（17:56）中单独验证。final check/smoke 在最后代码上重跑。

## 5. 截图

- 桌面空态：`desktop-empty.png`（dev，模型列表与就绪状态 mocked；readiness 已隐藏）
- 桌面选中模型：`desktop-model-selected.png`（显示“对话记住 · 写作仅本次”）
- 手机空态/选中：`mobile-empty.png`、`mobile-model-selected.png`
- 模拟对话：`desktop-chat-mocked.png`（mock SSE；无真实模型调用）
- FnOS 生产页：`fnos-production-new-page.png`；设置/模型页：`fnos-production-settings-model.png`

## 6. 边界

- 浏览器多模型场景用了 mock 的 `/api/chat/models`（两条模型）；生产当前只有系统设置里的一条真实模型，所以 FnOS 下拉是“默认 + deepseek-v4-flash”。新增模型后下拉会按列表显示；“管理模型”进入设置后的“添加模型”/“添加 Provider”入口已在生产页面核对存在，但本轮没有替用户真正新增模型或真实发模型消息。
- 写作用本次模型的语义由后端 `writing_model_uuid` 保证，不写回角色/Workflow；页面的可见提示只有选中模型时才出现。
- 用户仍需打开“智能写作”页验收；G6 独立复核 pass 是对切换状态的复核，本 S-399 是其后用户提出的界面/交互纠偏。
- 未打 fpk、未推镜像。
