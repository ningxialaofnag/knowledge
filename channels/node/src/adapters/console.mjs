// channels/node/src/adapters/console.mjs — 控制台适配器。
//
// 它不是玩具：T3.1 的验收就是「Python 能投递消息并收到回复」，
// 有了它，真机接入微信之前就能把整条链路（投递/长轮询/切段/发件箱/补发）
// 用命令行跑通，不用每次扫码登录。
//
// 适配器契约（新渠道照这个实现即可）：
//   {
//     name: 'wechat',
//     async start({ onMessage })   // 收到用户消息就调 onMessage({userId,text,attachments,msgId})
//     async sendText(to, text, meta)
//     async sendFile(to, {path,name})
//     async stop()
//   }

import readline from 'node:readline';

export function createConsoleAdapter({ log, userId = 'console_user', once = null, echo = true } = {}) {
  let rl = null;

  return {
    name: 'console',

    async start({ onMessage }) {
      if (once) {
        await onMessage({ userId, text: once, attachments: [], msgId: `console_${Date.now()}` });
        return;
      }
      rl = readline.createInterface({ input: process.stdin, output: process.stdout, terminal: false });
      if (echo) {
        process.stdout.write('\n可以开始说话了（输入 q 退出）：\n');
      }
      rl.on('line', (line) => {
        const text = line.trim();
        if (!text) return;
        if (text === 'q' || text === 'quit' || text === 'exit') {
          process.stdout.write('再见。\n');
          rl.close();
          process.kill(process.pid, 'SIGTERM');
          return;
        }
        onMessage({
          userId, text, attachments: [], msgId: `console_${Date.now()}`,
        }).catch((e) => log.error(`处理失败: ${e.message}`));
      });
      rl.on('close', () => { /* 由 index 处理退出 */ });
    },

    async sendText(to, text, meta = {}) {
      const tag = meta.runId ? ` ${meta.runId.slice(-6)}` : '';
      process.stdout.write(`\n┌─ 回复 → ${to}${tag} ${'─'.repeat(Math.max(4, 40 - to.length))}\n`);
      for (const line of String(text || '').split('\n')) {
        process.stdout.write(`│ ${line}\n`);
      }
      process.stdout.write(`└${'─'.repeat(52)}\n`);
    },

    async sendFile(to, { path, name }) {
      process.stdout.write(`\n📎 文件 → ${to}: ${name}\n   ${path}\n`);
    },

    async stop() {
      if (rl) { try { rl.close(); } catch { /* ignore */ } rl = null; }
    },
  };
}

export default createConsoleAdapter;
