# 微信通道切换手册（T3.5 联调前置）

> 这份文档解决一个问题：**怎么把微信从 DSH 插件迁到知识中枢，而不丢东西、不会两边抢消息。**

---

## 一、为什么必须二选一

微信 iLink 的机器人长连接，**同一个 bot token 只允许一个客户端在拉消息**。
两个进程同时 `getUpdates` 会互相抢：A 拿到的消息 B 就永远收不到，
表现是「有时候机器人不回话」，而且极难排查。

所以：

| 状态 | 结果 |
|---|---|
| DSH 插件在线 + 通道服务在线（同一 token） | ❌ 消息随机丢一半 |
| 只有 DSH 插件在线 | ✅ 现状（`~/.dsh-wechat/auth/token.json` 有效时） |
| 只有通道服务在线 | ✅ 目标状态 |

**切换前必须先停一侧。** 这不是配置问题，是协议约束。

---

## 二、两条路，选一条

### 路线 A：换一个新机器人（推荐，零风险）

通道服务自己扫码，拿到一个**独立的** bot 身份，和 DSH 那个互不影响。
好处是随时能退回，坏处是手机上多一个机器人联系人。

```bash
cd /vol2/@appdata/trim.openclaw/rag-stack

# 1) 起通道（没有登录态会自己弹二维码）
./channels/channel.sh start wechat

# 2) 看日志里这两行，用微信扫第二行的链接（5 分钟内有效）
#    请用微信扫码：https://liteapp.weixin.qq.com/q/xxxxx?qrcode=...&bot_type=3
#    二维码已存到 data/agent/channel/wechat/auth/qrcode.png   ← 也可以直接打开这张图
./channels/channel.sh logs 40
```

扫完登录态落在 `data/agent/channel/wechat/auth/token.json`，
手机上会出现一个新的机器人，**加它，然后说话**。

### 路线 B：接管现有机器人（不新增联系人）

沿用 DSH 那个 bot，把 token 搬过来。**必须先停 DSH 插件**，否则抢消息。

```bash
cd /vol2/@appdata/trim.openclaw/rag-stack

# 1) 停 DSH 的微信插件（在 DSH 里关掉，或停掉 DSH 服务）
#    确认它不再拉消息：这个文件的修改时间应该停住
watch -n 5 stat -c '%y' ~/.dsh-wechat/sync-buf.json

# 2) 把登录态搬过来（复制，不移动，方便回退）
mkdir -p data/agent/channel/wechat/auth
cp ~/.dsh-wechat/auth/token.json data/agent/channel/wechat/auth/token.json
chmod 600 data/agent/channel/wechat/auth/token.json

# 3) 起通道
./channels/channel.sh start wechat
./channels/channel.sh status
```

注意：路线 B 之后，DSH 那边的微信会**彻底不回话**（token 被我们用了）。
要回退就把插件重新打开、`./channels/channel.sh stop`。

---

## 三、切换后怎么验（10 分钟）

按顺序发这几条，每条都要看结果：

| # | 发什么 | 期望 |
|---|---|---|
| 1 | `你好` | 10 秒内回一句话 |
| 2 | `知识库里有多少资料` | 回出真实规模（不是「无法访问」） |
| 3 | `写一份 300 字的档案归档通知，用 Word` | 先回「在写文档」，然后**收到 .docx 文件** |
| 4 | 发一张截图 + `这个表格里第三行是什么` | 能识别图片内容（OCR/多模态） |
| 5 | 发一份 .docx + `把落款改成办公室` | 收到改稿文件 |
| 6 | 连发 `写一份 2000 字的活动方案` | 长文本被切成多条，不超过 4000 字/条 |
| 7 | 隔 2 分钟不动，再发 `还在吗` | 长连接没断（不需要重新扫码） |

然后在本机看状态：

```bash
./channels/channel.sh status          # 通道在线、队列积压 0
./venv/bin/python channels/watchdog.py --status
./venv/bin/python agent/kb_sync.py --stats
```

**还要验「回灌」**：微信里说过的话，回到网页对话框问「我刚才在微信里让你写过什么」，
它应该能检索到（`source` 形如 `对话/微信/2026-12-05#xxxx-00`）。

---

## 四、已知限制（切换前先知道）

| 限制 | 说明 | 影响 |
|---|---|---|
| 10 条/分钟 | 微信外发限频，超了 `ret=-2`，通道会自动等 25 秒重试 | 长文分段多时要等一会儿 |
| 4000 字/条 | 单条上限，超了自动切（保护代码块/表格不被切断） | 长文会收到多条「（1/3）」 |
| 20MB/文件 | 发文件上限，超了会回一句提示（不重试） | 大附件发不出去 |
| 非官方接口 | iLink 是腾讯未公开协议，可能变 | 变了只影响 `src/vendor/weixin/`，可整体替换 |
| 图片不能发给别人 | 只支持回复当前会话 | 正常用法无感 |
| 语音 | 有转写文本就照文本处理，没有就提示「收到语音」 | 少数情况 |

---

## 五、回滚

```bash
cd /vol2/@appdata/trim.openclaw/rag-stack
./channels/channel.sh stop                 # 停通道
# 重新启用 DSH 微信插件（或重启 DSH 服务）
```

数据不会丢：对话都在 `data/agent/agent.db`，回灌的都在知识库。
token 文件我们没有删，只是复制了过去。
