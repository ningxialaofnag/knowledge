/**
 * WeChat QR login flow + token persistence.
 * Ported from wechat-opencode (MIT) — https://github.com/pan17/wechat-opencode
 */
import fs from "node:fs";
import path from "node:path";
import { getBotQrcode, getQrcodeStatus } from "./api.js";
import { ensurePrivateDir, writePrivateFile } from "../utils/secure-fs.js";
function getAuthDir(storageDir) {
    return path.join(storageDir, "auth");
}
function getTokenPath(storageDir) {
    return path.join(getAuthDir(storageDir), "token.json");
}
/** Login was cancelled on purpose (dispose / logout / a new flow). */
export class LoginCancelledError extends Error {
    code = "LOGIN_CANCELLED";
    constructor() {
        super("login cancelled");
        this.name = "LoginCancelledError";
    }
}
/**
 * One poll interval, cut short by `signal`. The timer is `unref`'d: a poll
 * cadence is never a reason to keep a shutting-down process alive.
 */
function sleepUnlessAborted(ms, signal) {
    return new Promise((resolve, reject) => {
        if (signal?.aborted) {
            reject(new LoginCancelledError());
            return;
        }
        const onAbort = () => {
            clearTimeout(timer);
            reject(new LoginCancelledError());
        };
        const timer = setTimeout(() => {
            signal?.removeEventListener("abort", onAbort);
            resolve();
        }, ms);
        timer.unref?.();
        signal?.addEventListener("abort", onAbort, { once: true });
    });
}
export function loadToken(storageDir) {
    const tokenPath = getTokenPath(storageDir);
    if (!fs.existsSync(tokenPath))
        return null;
    try {
        return JSON.parse(fs.readFileSync(tokenPath, "utf-8"));
    }
    catch {
        return null;
    }
}
export function saveToken(storageDir, data) {
    const authDir = getAuthDir(storageDir);
    ensurePrivateDir(authDir);
    const tokenPath = getTokenPath(storageDir);
    // 0o600 (dir 0o700): this file IS the bot credential — anyone who can read
    // it can send messages as the bot. On Windows Node ignores the mode and the
    // inherited `%USERPROFILE%` ACLs apply (see src/utils/secure-fs.ts).
    writePrivateFile(tokenPath, JSON.stringify(data, null, 2));
}
/**
 * 正在等确认的那张码。
 *
 * 为什么要落盘：扫码登录是「服务端出码 → 人拿手机扫 → 人点确认 → 我们轮询拿到
 * bot_token」的三段式，中间隔着人的动作（几十秒）。只要这段时间里通道进程被重启
 * （看护脚本探活失败、崩溃、升级），原进程手里的 qrcode 就没了——而微信那边已经把
 * 机器人建好了。2026-12-12 实测：用户扫码确认、手机上显示「登录成功」，服务端却
 * 一张 token 都没有，之后那条微信消息永远没人回。把 qrcode 存下来，重启后先拿它
 * 复查一次，确认过就直接取回登录态，不用让人重扫。
 */
export function getPendingQrcodePath(storageDir) {
    return path.join(getAuthDir(storageDir), "pending-qrcode.json");
}
export function loadPendingQrcode(storageDir) {
    const p = getPendingQrcodePath(storageDir);
    if (!fs.existsSync(p))
        return null;
    try {
        return JSON.parse(fs.readFileSync(p, "utf-8"));
    }
    catch {
        return null;
    }
}
export function savePendingQrcode(storageDir, data) {
    ensurePrivateDir(getAuthDir(storageDir));
    writePrivateFile(getPendingQrcodePath(storageDir), JSON.stringify(data, null, 2));
}
export function clearPendingQrcode(storageDir) {
    const p = getPendingQrcodePath(storageDir);
    try {
        if (fs.existsSync(p))
            fs.unlinkSync(p);
    }
    catch {
        // 删不掉不影响下一次出码，下次写入会覆盖
    }
}
export async function login(params) {
    const {
        baseUrl, botType, storageDir, log, renderQrUrl, abortSignal,
        // 一张码在服务端大约 2 分钟失效，这里留 5 分钟窗口就够复查了：真过期了
        // 也只是多花一次状态查询，然后照常出新码。
        resumeWindowMs = 5 * 60_000,
        // 不是「一张码的超时」，是「这轮扫码最多陪人耗多久」。通道是常驻服务，
        // 人可能半小时后才来扫，退出去只能靠外层重启——那正是 2026-12-12 的
        // 崩溃循环：每 6 分钟一次「QR code expired multiple times」把进程打挂。
        maxRuntimeMs = 6 * 60 * 60_000,
        pollIntervalMs = 1500,
        onPhase,
    } = params;
    const startedAt = Date.now();
    let lastPhase = "";
    const phase = (p) => {
        if (p === lastPhase)
            return;
        lastPhase = p;
        try { onPhase?.(p); } catch { /* 观察者不许影响登录 */ }
    };

    const tokenFrom = (resp) => {
        const tokenData = {
            token: resp.bot_token,
            baseUrl: resp.baseurl || baseUrl,
            accountId: resp.ilink_bot_id,
            userId: resp.ilink_user_id,
            savedAt: new Date().toISOString(),
        };
        saveToken(storageDir, tokenData);
        clearPendingQrcode(storageDir);
        log(`Bot ID: ${tokenData.accountId}`);
        log(`Token saved to ${getTokenPath(storageDir)}`);
        phase("confirmed");
        return tokenData;
    };

    /** 出新码：落盘 pending + 交给渲染方（网页端画成 PNG）。 */
    const issueQr = async (prefix) => {
        const resp = await getBotQrcode({ baseUrl, botType, abortSignal });
        savePendingQrcode(storageDir, {
            qrcode: resp.qrcode,
            url: resp.qrcode_img_content,
            botType,
            at: Date.now(),
        });
        log(prefix || "Please scan the QR code with WeChat:");
        if (renderQrUrl) {
            await renderQrUrl(resp.qrcode_img_content, resp.qrcode);
        }
        else {
            log(`QR URL: ${resp.qrcode_img_content}`);
        }
        phase("waiting");
        return resp.qrcode;
    };

    let currentQrcode = null;

    // ① 断点续登：上一个进程可能已经出了码、人也许已经扫过并确认，只是没等到
    //    token 就被重启了。先拿存下来的那张码复查一次——确认过就直接取回，
    //    现场只需重扫的才重扫。
    const pending = loadPendingQrcode(storageDir);
    if (pending?.qrcode) {
        const age = Date.now() - Number(pending.at || 0);
        if (age >= 0 && age <= resumeWindowMs) {
            log(`发现 ${Math.round(age / 1000)} 秒前那张还没走完的码，先复查它是否已被确认`);
            currentQrcode = pending.qrcode;
            if (pending.url && renderQrUrl) {
                try { await renderQrUrl(pending.url, pending.qrcode); } catch { /* 画不出来不影响轮询 */ }
            }
            try {
                const st = await getQrcodeStatus({ baseUrl, qrcode: currentQrcode, abortSignal });
                if (st.status === "confirmed") {
                    log("上次的扫码已经确认过了，直接取回登录态（不用重扫）");
                    return tokenFrom(st);
                }
                if (st.status === "scaned") {
                    log("上次的码已经扫过，继续等确认");
                    phase("scaned");
                }
                else if (st.status === "expired") {
                    log("上次的码已过期，重新出码");
                    clearPendingQrcode(storageDir);
                    currentQrcode = null;
                }
            }
            catch (e) {
                if (e?.name === "AbortError" || abortSignal?.aborted)
                    throw new LoginCancelledError();
                log(`复查上次的码失败（${e.message}），重新出码`);
                clearPendingQrcode(storageDir);
                currentQrcode = null;
            }
        }
        else {
            clearPendingQrcode(storageDir);
        }
    }

    if (!currentQrcode) {
        log("Starting WeChat QR login...");
        currentQrcode = await issueQr("Please scan the QR code with WeChat:");
    }

    let refreshCount = 0;
    while (Date.now() - startedAt < maxRuntimeMs) {
        if (abortSignal?.aborted)
            throw new LoginCancelledError();
        const statusResp = await getQrcodeStatus({ baseUrl, qrcode: currentQrcode, abortSignal });
        switch (statusResp.status) {
            case "wait":
                break;
            case "scaned":
                // 1.5 秒轮询一次，这行只在第一次扫到时打（否则日志会被刷满）
                if (lastPhase !== "scaned")
                    log("QR scanned, please confirm in WeChat...");
                phase("scaned");
                break;
            case "expired": {
                refreshCount++;
                log(`QR expired, refreshing (第 ${refreshCount} 次换码，进程不退出)...`);
                currentQrcode = await issueQr("请用微信扫下面这张新码：");
                break;
            }
            case "confirmed": {
                log("Login successful!");
                return tokenFrom(statusResp);
            }
            default:
                break;
        }
        await sleepUnlessAborted(pollIntervalMs, abortSignal);
    }
    throw new Error("login still waiting after 6 hours (someone should have scanned)");
}
//# sourceMappingURL=auth.js.map