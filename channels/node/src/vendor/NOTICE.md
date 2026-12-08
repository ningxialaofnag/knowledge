# vendor/ — 第三方协议层（原样复制，勿改）

## 来源

`weixin/` 与 `utils/` 取自 **dsh-wechat 0.17.1** 的 `dist/`，MIT 许可（见 `LICENSE-dsh-wechat.txt`）。
dsh-wechat 本身又移植自：

- `@tencent-weixin/openclaw-weixin`（微信官方 iLink 机器人）
- `wechat-opencode`（https://github.com/pan17/wechat-opencode，MIT）

## 文件

| 文件 | 行数 | 职责 |
|---|---|---|
| `weixin/api.js` | ~380 | iLink HTTP 接口：长轮询、发消息、上传地址、扫码、`notifystart` |
| `weixin/auth.js` | ~130 | 扫码登录流程 + token 持久化 |
| `weixin/media.js` | ~120 | 微信 CDN 媒体的 AES-128-ECB 加解密、上传、下载 |
| `weixin/monitor.js` | ~330 | 长轮询主循环：游标持久化、`-14` 会话失效检测、指数退避 |
| `weixin/send.js` | ~700 | 发文本/图片/文件/视频/语音，含 4000 字分段与不合法字符清理 |
| `weixin/types.js` | ~30 | 协议枚举与类型 |
| `utils/network.js` | ~50 | 判断哪些网络错误值得重试 |
| `utils/secure-fs.js` | ~160 | 私有目录/文件写入（0600/0700） |

## 改动清单

**无改动，逐字节复制。** 唯一约束：必须保持 `weixin/` 与 `utils/` 的相对目录结构，
因为文件之间用 `../utils/network.js` 这样的相对路径互相引用。

## 为什么不改

1. 这层是**协议实现**，改了就失去「上游更新可直接对比」的能力。
2. 腾讯改协议时，需要替换的面被限定在这两个目录，整体覆盖即可。
3. 与宿主的耦合（DSH 的 `ctx.get()`）一行都没有，所以能直接搬。

`vendor/` 里的代码只在 `src/adapters/wechat.mjs` 里被引用；不要在别处直接 import。

## 升级方法

```bash
p=~/.dsh/profiles/web/node_modules/dsh-wechat/dist
cp $p/weixin/*.js src/vendor/weixin/ && cp $p/utils/{network,secure-fs}.js src/vendor/utils/
```

然后跑 `node test/run.mjs` 与真机收发各一次。
