// =============================================================================
// 知识中枢 · 桌面壳（AppShell）
//
// 为什么要有这个壳（用户 2026-12-13 明确）：
//   「不要在浏览器里打开 127.0.0.1，要在壳里打开。浏览器打开就不可控了，
//     还会跟别的地方发生冲突。」
//
// 所以：双击「知识中枢.app」→ 它在自己的窗口里起服务、等健康、用 WKWebView 显示界面。
//   1. 端口自动挑：8765 被别的程序占了就换一个，绝不跟人抢
//   2. 服务跟着窗口走：关掉窗口就把自己起的服务停掉，不留后台进程
//   3. 起不来时给的是**可以照着做**的页面（日志在哪、怎么重试），不是白屏
// =============================================================================

import Cocoa
import WebKit

let SUP = (NSHomeDirectory() as NSString).appendingPathComponent("Library/Application Support/知识中枢")
let STORAGE_POINTER = SUP + "/知识存储位置.txt"

func kbNormPath(_ raw: String) -> String {
    let expanded = (raw as NSString).expandingTildeInPath
    return URL(fileURLWithPath: expanded).standardizedFileURL.resolvingSymlinksInPath().path
}

/// S-616：应用级知识存储根指针（环境变量优先，其次 Application Support 下的文本文件）。
/// 没配置返回空串：旧安装继续走原来的目录，不因升级偷偷换位置。
func readStorageRoot() -> String {
    let env = ProcessInfo.processInfo.environment
    for name in ["KB_KNOWLEDGE_ROOT", "KB_STORAGE_ROOT"] {
        if let v = env[name]?.trimmingCharacters(in: .whitespacesAndNewlines), !v.isEmpty {
            return kbNormPath(v)
        }
    }
    guard let s = try? String(contentsOfFile: STORAGE_POINTER, encoding: .utf8) else { return "" }
    for ln in s.split(separator: "\n") {
        let v = ln.trimmingCharacters(in: .whitespacesAndNewlines)
        if v.isEmpty || v.hasPrefix("#") { continue }
        return kbNormPath(v)
    }
    return ""
}

func storageLogDir() -> String {
    let root = readStorageRoot()
    if !root.isEmpty {
        return root + "/日志"
    }
    return SUP + "/logs"
}

// MARK: - 端口
/// 能不能读这个目录（macOS 对「文稿/桌面/下载」有隐私保护：没授权会卡在 scandir）
func canReadDir(_ path: String) -> Bool {
    (try? FileManager.default.contentsOfDirectory(atPath: path)) != nil
}

/// 用户在安装器里选的原文件目录：一行一个，第一个是主目录（2026-12-13 起支持多个）。
/// 这份文件是唯一来源——安装器写，壳和 Python 侧（docroots）都读它。
func workdocsDirs() -> [String] {
    let root = readStorageRoot()
    let f = root.isEmpty ? (SUP + "/知识库位置.txt") : (root + "/知识库位置.txt")
    var out: [String] = []
    if let s = try? String(contentsOfFile: f, encoding: .utf8) {
        for ln in s.split(separator: "\n") {
            let v = ln.trimmingCharacters(in: .whitespacesAndNewlines)
            if v.isEmpty || v.hasPrefix("#") { continue }
            if !out.contains(v) { out.append(v) }
        }
    }
    if !out.isEmpty { return out }
    return root.isEmpty ? [SUP + "/sources/workdocs"] : [root + "/原件库/我的文档"]
}

/// 主目录：网页上传的新文档落到这里，也是旧版"只有一个目录"时的那一个
func workdocsDir() -> String { workdocsDirs()[0] }

func portIsFree(_ port: Int) -> Bool {
    let fd = socket(AF_INET, SOCK_STREAM, 0)
    if fd < 0 { return false }
    defer { close(fd) }
    var yes: Int32 = 1
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, socklen_t(MemoryLayout<Int32>.size))
    var addr = sockaddr_in()
    addr.sin_family = sa_family_t(AF_INET)
    addr.sin_port = in_port_t(UInt16(port).bigEndian)
    addr.sin_addr.s_addr = inet_addr("127.0.0.1")
    let r = withUnsafePointer(to: &addr) {
        $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
            bind(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
        }
    }
    if r != 0 { return false }
    if listen(fd, 1) != 0 { return false }
    return true
}

/// 从 preferred 开始找一个空闲端口；都不行就让系统给一个
func pickPort(_ preferred: Int) -> Int {
    if portIsFree(preferred) { return preferred }
    for p in (preferred + 1)..<(preferred + 200) where portIsFree(p) { return p }
    let fd = socket(AF_INET, SOCK_STREAM, 0)
    if fd < 0 { return preferred }
    defer { close(fd) }
    var addr = sockaddr_in()
    addr.sin_family = sa_family_t(AF_INET)
    addr.sin_port = 0
    addr.sin_addr.s_addr = inet_addr("127.0.0.1")
    var len = socklen_t(MemoryLayout<sockaddr_in>.size)
    _ = withUnsafePointer(to: &addr) {
        $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(fd, $0, len) }
    }
    _ = withUnsafeMutablePointer(to: &addr) {
        $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
            getsockname(fd, $0, &len)
        }
    }
    return Int(UInt16(bigEndian: addr.sin_port))
}

// MARK: - 探活
func httpJSON(_ url: String, timeout: TimeInterval = 2) -> [String: Any]? {
    guard let u = URL(string: url) else { return nil }
    var req = URLRequest(url: u)
    req.timeoutInterval = timeout
    let sem = DispatchSemaphore(value: 0)
    var out: [String: Any]?
    URLSession.shared.dataTask(with: req) { data, _, _ in
        if let d = data, let o = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any] {
            out = o
        }
        sem.signal()
    }.resume()
    _ = sem.wait(timeout: .now() + timeout + 1)
    return out
}

/// 这个端口上是不是「我们」的服务（不是别人占着）
func isOurService(_ port: Int) -> Bool {
    guard let o = httpJSON("http://127.0.0.1:\(port)/api/health") else { return false }
    return o["owner"] != nil && o["version"] != nil
}

func healthOK(_ port: Int) -> Bool {
    guard let o = httpJSON("http://127.0.0.1:\(port)/health") else { return false }
    return (o["status"] as? String) == "ok"
}

// MARK: - 壳
final class Shell: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, NSWindowDelegate {
    var win: NSWindow!
    var web: WKWebView!
    var port = 8765
    var apiPort = 8766
    var legacyPort = 8770
    var agentPort = 8771
    var ownsService = false
    var splashShown = false
    // 豆包官方网页登录窗口：仅在用户点「用豆包官方网页登录」时出现，登录成功后
    // 只把 doubao.com 的会话 Cookie 交回本机服务，不写日志、不打开外部浏览器。
    var doubaoWindow: NSWindow?
    var doubaoWeb: WKWebView?
    var doubaoPoll: Timer?
    var doubaoImporting = false

    func applicationDidFinishLaunching(_ n: Notification) {
        buildMenu()
        buildWindow()
        showSplash("正在启动知识中枢…", detail: "第一次启动要热身，通常 1~3 秒。")
        DispatchQueue.global().async { self.boot() }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ n: Notification) {
        stopOwnService()
    }

    // ---------- 菜单 ----------
    func buildMenu() {
        let main = NSMenu()

        let appItem = NSMenuItem()
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "关于知识中枢", action: #selector(showAbout), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "打开程序文件夹", action: #selector(openSupport), keyEquivalent: "")
        appMenu.addItem(withTitle: "打开日志", action: #selector(openLog), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "退出知识中枢", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        main.addItem(appItem)

        let viewItem = NSMenuItem()
        let viewMenu = NSMenu(title: "显示")
        viewMenu.addItem(withTitle: "重新载入", action: #selector(reload), keyEquivalent: "r")
        viewMenu.addItem(withTitle: "重启服务", action: #selector(restartService), keyEquivalent: "R")
        viewItem.submenu = viewMenu
        main.addItem(viewItem)

        NSApplication.shared.mainMenu = main
    }

    @objc func showAbout() {
        let a = NSAlert()
        a.messageText = "知识中枢 \(KBBuild.version)"
        // 微信默认为空（开源版不留联系方式）；空着时不要留下「微信 」这一行。
        let contact = KBBuild.wechat.isEmpty ? "" : "\n微信 \(KBBuild.wechat)"
        a.informativeText = """
        © \(KBBuild.year) \(KBBuild.owner) · 知识中枢\(contact)

        资料目录：\(workdocsDirs().joined(separator: "\n                 "))
        服务地址：http://127.0.0.1:\(port)/（只监听本机）
        """
        a.addButton(withTitle: "好")
        a.runModal()
    }

    @objc func openSupport() { NSWorkspace.shared.open(URL(fileURLWithPath: SUP)) }
    @objc func openLog() { NSWorkspace.shared.open(URL(fileURLWithPath: SUP + "/logs/app.log")) }

    @objc func reload() {
        if healthOK(port) { loadUI() } else { restartService() }
    }

    @objc func restartService() {
        showSplash("正在重启服务…", detail: "稍等。")
        DispatchQueue.global().async {
            self.stopOwnService()
            self.boot()
        }
    }

    // ---------- 窗口 ----------
    func buildWindow() {
        let rect = NSRect(x: 0, y: 0, width: 1280, height: 840)
        win = NSWindow(contentRect: rect,
                       styleMask: [.titled, .closable, .miniaturizable, .resizable],
                       backing: .buffered, defer: false)
        win.title = "知识中枢"
        win.minSize = NSSize(width: 900, height: 600)
        // 让窗口和浅色界面是一体的（用户 2026-12-21：顶部仍是原来的黑色，与浅色框架不一致）：
        // 浅色外观 + 透明标题栏 + 与页面顶部一致的暖白底色，红绿灯与标题保持原生位置。
        // 不用 fullSizeContentView：那会让红绿灯压到页面左上角的侧栏标题上（试过）。
        win.appearance = NSAppearance(named: .aqua)
        win.backgroundColor = NSColor(srgbRed: 0xF8 / 255.0, green: 0xF6 / 255.0,
                                      blue: 0xF2 / 255.0, alpha: 1.0)
        win.titlebarAppearsTransparent = true
        win.titlebarSeparatorStyle = .none
        win.isOpaque = true
        win.center()

        let cfg = WKWebViewConfiguration()
        cfg.preferences.setValue(true, forKey: "developerExtrasEnabled")
        web = WKWebView(frame: win.contentView!.bounds, configuration: cfg)
        web.autoresizingMask = [.width, .height]
        web.navigationDelegate = self
        web.uiDelegate = self
        win.contentView = web
        win.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func showSplash(_ title: String, detail: String) {
        let html = """
        <!doctype html><meta charset="utf-8">
        <style>
          html,body{height:100%;margin:0;background:#f8f6f2;color:#202d3a;
            font:14px/1.6 -apple-system,"PingFang SC";display:flex;align-items:center;justify-content:center}
          .box{text-align:center}
          .spin{width:26px;height:26px;margin:0 auto 16px;border:3px solid #e3ddd1;
            border-top-color:#3e6c93;border-radius:50%;animation:s 1s linear infinite}
          @keyframes s{to{transform:rotate(360deg)}}
          h1{font-size:17px;font-weight:600;margin:0 0 6px}
          p{color:#5c6b7a;margin:0;font-size:12px}
        </style>
        <div class="box"><div class="spin"></div><h1>\(title)</h1><p>\(detail)</p></div>
        """
        web.loadHTMLString(html, baseURL: nil)
        splashShown = true
    }

    func showPermissionPage(_ path: String, denied: Bool = false) {
        let html = """
        <!doctype html><meta charset="utf-8">
        <style>
          html,body{height:100%;margin:0;background:#f8f6f2;color:#202d3a;
            font:14px/1.8 -apple-system,"PingFang SC";display:flex;align-items:center;justify-content:center}
          .box{max-width:620px;padding:30px}
          h1{font-size:18px;margin:0 0 12px}
          p{color:#526273;margin:0 0 12px;font-size:13px}
          code{background:#ece8df;padding:2px 6px;border-radius:4px;font-size:12px;word-break:break-all}
          .k{color:#8a5a14}
        </style>
        <div class="box">
          <h1>\(denied ? "还没拿到这个文件夹的权限" : "系统正在问你要权限")</h1>
          <p>知识中枢要读你的原文件目录：</p>
          <p><code>\(path)</code></p>
          <p>\(denied
              ? "刚才没等到授权。到「系统设置 → 隐私与安全性 → 文件与文件夹」，把「知识中枢」勾上；或者换一个不在「文稿/桌面/下载」里的文件夹。"
              : "如果屏幕上弹出「知识中枢想访问『文稿』文件夹」，请点<span class=\"k\">允许</span>。允许之后会自动继续。")</p>
          <p>菜单「显示 → 重启服务」可以再试一次。</p>
        </div>
        """
        web.loadHTMLString(html, baseURL: nil)
    }

    func showError(_ msg: String) {
        let html = """
        <!doctype html><meta charset="utf-8">
        <style>
          html,body{height:100%;margin:0;background:#f8f6f2;color:#202d3a;
            font:14px/1.7 -apple-system,"PingFang SC";display:flex;align-items:center;justify-content:center}
          .box{max-width:560px;padding:28px}
          h1{font-size:18px;margin:0 0 10px}
          p{color:#526273;margin:0 0 14px;font-size:13px}
          code{background:#ece8df;padding:2px 6px;border-radius:4px;font-size:12px}
          a{color:#2e5d86;text-decoration:none}
        </style>
        <div class="box">
          <h1>没能启动</h1>
          <p>\(msg)</p>
          <p>日志：<code>\(storageLogDir())/app.log</code></p>
          <p>改好以后，菜单「显示 → 重启服务」再试一次。</p>
        </div>
        """
        web.loadHTMLString(html, baseURL: nil)
    }

    func loadUI() {
        splashShown = false
        web.load(URLRequest(url: URL(string: "http://127.0.0.1:\(port)/")!))
    }

    // ---------- 启动流程 ----------
    func workdocsPath() -> String { workdocsDir() }

    /// 清掉上次异常退出留下的服务进程（只认我们自己 logs/ 里的 pid 文件）
    func stopStale() {
        let fm = FileManager.default
        var seen = Set<String>()
        for dir in [SUP + "/logs", storageLogDir()] where seen.insert(dir).inserted {
            guard let files = try? fm.contentsOfDirectory(atPath: dir) else { continue }
            for f in files where f.hasSuffix(".pid") {
                let path = dir + "/" + f
                if let s = try? String(contentsOfFile: path, encoding: .utf8),
                   let pid = Int32(s.trimmingCharacters(in: .whitespacesAndNewlines)), pid > 1 {
                    kill(pid, SIGTERM)
                }
                try? fm.removeItem(atPath: path)
            }
        }
        Thread.sleep(forTimeInterval: 0.6)
    }

    func boot() {
        // 只起"我们自己的"服务：先清残留，再挑空闲端口（8765 被别的程序占着也照跑，不去抢）
        stopStale()
        // S-616：知识根必须先可用。根不存在/不可写就停在这里，绝不回落写程序目录。
        let fm = FileManager.default
        let storageRoot = readStorageRoot()
        if !storageRoot.isEmpty {
            var isDir: ObjCBool = false
            let exists = fm.fileExists(atPath: storageRoot, isDirectory: &isDir) && isDir.boolValue
            if !exists {
                DispatchQueue.main.async {
                    self.showError("还没有找到知识存储目录（\(storageRoot)）。移动盘可能没接上；请接回后重启，或重新运行安装器。不会把资料写回程序目录。")
                }
                return
            }
            if !fm.isWritableFile(atPath: storageRoot) {
                DispatchQueue.main.async {
                    self.showError("知识存储目录不可写（\(storageRoot)）。请换一个可写位置或修正权限后重启；不会把资料写回程序目录。")
                }
                return
            }
            let required = ["原件库/我的文档", "原件库/对话", "外部采集/files", "对话记录",
                            "系统数据/config", "系统数据/agent", "系统数据/product",
                            "系统数据/wiki", "收件箱", "导出", "日志", "整理库/待确认"]
            do {
                for rel in required {
                    try fm.createDirectory(atPath: storageRoot + "/" + rel,
                                           withIntermediateDirectories: true)
                }
                let listPath = storageRoot + "/知识库位置.txt"
                if !fm.fileExists(atPath: listPath) {
                    try (storageRoot + "/原件库/我的文档\n").write(
                        toFile: listPath, atomically: true, encoding: .utf8)
                }
            } catch {
                DispatchQueue.main.async {
                    self.showError("知识存储目录里建不了固定子目录：\(error.localizedDescription)。目录：\(storageRoot)")
                }
                return
            }
        } else if !fm.fileExists(atPath: SUP + "/知识库位置.txt") {
            // 全新安装不能绕过“先选知识存储目录”。旧安装（有旧工作目录清单）保持原行为。
            DispatchQueue.main.async {
                self.showError("还没有选择知识存储目录。请先打开安装器，在配置模型之前选好用于存放全部知识资料的文件夹，再启动知识中枢。现在不会往程序目录里写资料。")
            }
            return
        }
        port = pickPort(8765)
        // 必须从 port+1 开始挑：两个 pickPort 各自从 8765/8766 往上找，当这两个端口
        // 都被别的程序占着时会**同时**挑到同一个端口，结果 app 绑不上、壳显示的是
        // API 的 JSON（2026-12-13 在开着开发实例的机器上实测踩到）。
        apiPort = pickPort(port + 1)
        legacyPort = pickPort(apiPort + 1)
        agentPort = pickPort(legacyPort + 1)
        ownsService = true

        DispatchQueue.main.async {
            self.showSplash("正在启动知识中枢…", detail: "服务端口 \(self.port)，只监听本机。")
        }

        let p = Process()
        p.executableURL = URL(fileURLWithPath: SUP + "/mac/kbctl")
        p.arguments = ["start"]
        let wd = workdocsDir()
        try? FileManager.default.createDirectory(atPath: wd, withIntermediateDirectories: true)
        // macOS 的「文稿/桌面/下载」是受保护目录。必须在 GUI 进程里先读一次，
        // 系统才会把授权弹窗弹给用户；让后台服务去读，只会卡死在 scandir（实测）。
        // 多个目录时逐个要：任何一个没拿到权限，服务扫到它也会卡住。
        for d in workdocsDirs() {
            if canReadDir(d) { continue }
            DispatchQueue.main.async { self.showPermissionPage(d) }
            for _ in 0..<30 {
                Thread.sleep(forTimeInterval: 2)
                if canReadDir(d) { break }
            }
            if !canReadDir(d) {
                DispatchQueue.main.async { self.showPermissionPage(d, denied: true) }
                return
            }
        }
        var env = ProcessInfo.processInfo.environment
        env["KB_HTTP_PORT"] = "\(port)"
        env["KB_LEGACY_PORT"] = "\(legacyPort)"
        env["RAG_PORT"] = "\(legacyPort)"
        env["KB_AGENT_PORT"] = "\(agentPort)"
        env["RAG_API_PORT"] = "\(apiPort)"
        if !storageRoot.isEmpty {
            env["KB_KNOWLEDGE_ROOT"] = storageRoot
            env["KB_STORAGE_ROOT"] = storageRoot
            env["KB_STORAGE_ROOT_FILE"] = STORAGE_POINTER
            env["RAG_WORKDOCS_LIST"] = storageRoot + "/知识库位置.txt"
        } else {
            env["RAG_WORKDOCS_LIST"] = SUP + "/知识库位置.txt"
        }
        env["RAG_WORKDOCS_DIR"] = wd
        p.environment = env
        let startLog = storageLogDir() + "/启动.log"
        if !fm.fileExists(atPath: startLog) {
            fm.createFile(atPath: startLog, contents: nil)
        }
        let log = FileHandle(forWritingAtPath: startLog)
        if let l = log { l.seekToEndOfFile(); p.standardOutput = l; p.standardError = l }
        do { try p.run() } catch {
            DispatchQueue.main.async { self.showError("服务脚本起不来：\(error.localizedDescription)") }
            return
        }

        // 3) 等健康（最多 90 秒）
        //    认的是"我们自己的主站"：/health 只说明端口上有人应答，API 进程也满足；
        //    /api/health 里带 owner/version，那是 app.py 独有的。
        for _ in 0..<180 {
            if healthOK(port) && isOurService(port) {
                DispatchQueue.main.async {
                    // 界面先出来，提取在后台跑（用户 2026-12-13：提取跟前台没关系）
                    self.startIngestIfNeeded()
                    self.loadUI()
                }
                return
            }
            Thread.sleep(forTimeInterval: 0.5)
        }
        let tail = (try? String(contentsOfFile: storageLogDir() + "/app.log", encoding: .utf8))?
            .split(separator: "\n").suffix(6).joined(separator: "\n") ?? "（没有日志）"
        DispatchQueue.main.async {
            self.showError("等了 90 秒服务还没准备好。日志最后几行：\n\(tail)")
        }
    }

    // ---------- 后台提取 ----------
    /// 安装器保存目录后写下这个标记：壳看到就开始提取（一次），然后删掉。
    static var pendingIngestFile: String { SUP + "/.待提取" }
    /// 上次"看一眼有没有新文件"的时间；8 小时内不重复扫，免得每次开软件都吃 CPU
    static var lastIngestFile: String { storageLogDir() + "/.last_ingest" }

    func startIngestIfNeeded() {
        let fm = FileManager.default
        let pending = fm.fileExists(atPath: Self.pendingIngestFile)
        var due = pending
        if !due {
            if let a = try? fm.attributesOfItem(atPath: Self.lastIngestFile),
               let d = a[.modificationDate] as? Date {
                due = Date().timeIntervalSince(d) > 8 * 3600
            } else {
                due = true                 // 从来没跑过
            }
        }
        guard due else { return }

        let p = Process()
        p.executableURL = URL(fileURLWithPath: SUP + "/mac/kbctl")
        p.arguments = ["ingest"]           // kbctl 自己会 nohup 出后台进程后退出
        var env = ProcessInfo.processInfo.environment
        env["RAG_WORKDOCS_DIR"] = workdocsDir()
        let root = readStorageRoot()
        if !root.isEmpty {
            env["KB_KNOWLEDGE_ROOT"] = root
            env["KB_STORAGE_ROOT"] = root
            env["KB_STORAGE_ROOT_FILE"] = STORAGE_POINTER
            env["RAG_WORKDOCS_LIST"] = root + "/知识库位置.txt"
        } else {
            env["RAG_WORKDOCS_LIST"] = SUP + "/知识库位置.txt"
            env["RAG_DATA_DIR"] = SUP + "/data"
        }
        p.environment = env
        let logPath = storageLogDir() + "/提取.log"
        if !fm.fileExists(atPath: logPath) { fm.createFile(atPath: logPath, contents: nil) }
        if let h = FileHandle(forWritingAtPath: logPath) {
            h.seekToEndOfFile()
            p.standardOutput = h
            p.standardError = h
        }
        do {
            try p.run()
            if pending { try? fm.removeItem(atPath: Self.pendingIngestFile) }
            try? "\(Date().timeIntervalSince1970)"
                .write(toFile: Self.lastIngestFile, atomically: true, encoding: .utf8)
        } catch {
            // 拉不起来就留着标记，下次启动再试；绝不因为提取失败挡住用户用软件
        }
    }

    func stopOwnService() {
        guard ownsService else { return }
        // 直接按端口找 pid 杀掉，别走 kbctl stop（它每个服务最多等 30 秒，退个程序不该卡这么久）
        let targets: [(String, Int)] = [
            ("gateway", port), ("agent", agentPort), ("app", legacyPort), ("api", apiPort)
        ]
        for (name, p) in targets {
            let f = storageLogDir() + "/\(name)-\(p).pid"
            if let s = try? String(contentsOfFile: f, encoding: .utf8),
               let pid = Int32(s.trimmingCharacters(in: .whitespacesAndNewlines)) {
                kill(pid, SIGTERM)
            }
        }
        ownsService = false
    }

    // ---------- WKWebView ----------
    private func isDoubaoDomain(_ domain: String) -> Bool {
        let d = domain.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "."))
        return d == "doubao.com" || d.hasSuffix(".doubao.com")
    }

    func openDoubaoWebLogin() {
        if let existing = doubaoWindow {
            existing.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
            if doubaoPoll == nil {
                doubaoPoll = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in
                    self?.checkDoubaoLogin()
                }
            }
            return
        }
        let rect = NSRect(x: 0, y: 0, width: 980, height: 760)
        let w = NSWindow(contentRect: rect,
                         styleMask: [.titled, .closable, .miniaturizable, .resizable],
                         backing: .buffered, defer: false)
        w.title = "登录豆包（官方网页）"
        w.minSize = NSSize(width: 560, height: 500)
        w.center()
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .default()
        let wv = WKWebView(frame: w.contentView!.bounds, configuration: cfg)
        wv.autoresizingMask = [.width, .height]
        wv.navigationDelegate = self
        wv.uiDelegate = self
        w.contentView = wv
        w.delegate = self
        doubaoWindow = w
        doubaoWeb = wv
        doubaoImporting = false
        w.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        guard let u = URL(string: "https://www.doubao.com/chat/") else { return }
        wv.load(URLRequest(url: u))
        doubaoPoll?.invalidate()
        doubaoPoll = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in
            self?.checkDoubaoLogin()
        }
    }

    /// 隐藏而不销毁第二个 WKWebView。2.0.20 现场证明在登录成功回调里
    /// close()/释放该窗口会触发主进程 autorelease 崩溃；保留到本应用退出。
    func hideDoubaoWebLogin() {
        doubaoPoll?.invalidate()
        doubaoPoll = nil
        doubaoImporting = false
        doubaoWindow?.orderOut(nil)
    }

    func checkDoubaoLogin() {
        guard let wv = doubaoWeb, !doubaoImporting else { return }
        wv.configuration.websiteDataStore.httpCookieStore.getAllCookies { [weak self] cookies in
            DispatchQueue.main.async {
                guard let self = self, self.doubaoWeb === wv, !self.doubaoImporting else { return }
                let mine = cookies.filter { self.isDoubaoDomain($0.domain) }
                guard let sid = mine.first(where: { $0.name == "sessionid" }), !sid.value.isEmpty else { return }
                self.doubaoImporting = true
                let rows: [[String: String]] = mine.map {
                    ["name": $0.name, "value": $0.value, "domain": $0.domain]
                }
                self.submitDoubaoCookies(rows)
            }
        }
    }

    func submitDoubaoCookies(_ rows: [[String: String]]) {
        guard let url = URL(string: "http://127.0.0.1:\(port)/api/conv/sync/doubao/login/import-browser") else {
            doubaoImporting = false
            return
        }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 40
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("1", forHTTPHeaderField: "X-KB-Shell")
        guard let body = try? JSONSerialization.data(withJSONObject: ["cookies": rows]) else {
            doubaoImporting = false
            return
        }
        req.httpBody = body
        URLSession.shared.dataTask(with: req) { [weak self] _, resp, _ in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.doubaoImporting = false
                guard let code = (resp as? HTTPURLResponse)?.statusCode, code == 200 else {
                    if let w = self.doubaoWindow {
                        let a = NSAlert()
                        a.messageText = "登录状态还没保存"
                        a.informativeText = "请确认页面显示已登录后稍等几秒；如果仍不行，请关闭此窗口，在知识中枢里重新点「登录豆包」。"
                        a.addButton(withTitle: "好")
                        a.beginSheetModal(for: w) { _ in }
                    }
                    return
                }
                // 页面自己的 1.5 秒轮询会读到 done 后关闭登录弹窗并刷新；
                // 这里只把官方网页窗口藏起来，不能 close/释放（会触发崩溃）。
                self.doubaoImporting = false
                self.doubaoPoll?.invalidate()
                self.doubaoPoll = nil
                self.doubaoWindow?.orderOut(nil)
            }
        }.resume()
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        guard sender === doubaoWindow else { return true }
        hideDoubaoWebLogin()
        return false
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        guard webView === self.web else { return }
        if splashShown { return }
        showError("页面加载失败：\(error.localizedDescription)")
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard webView === self.web else { return }
        // 2.0.20 的 WKUserContentController 注入在 WebContent 重启后导致主进程
        // autorelease 崩溃（2.0.20 现场两次 EXC_BAD_ACCESS）；改为页面加载完再设
        // 本机页面的能力标记，不替换 WebView 的 contentController。
        if let h = webView.url?.host, h == "127.0.0.1" || h == "localhost" {
            webView.evaluateJavaScript("window.__KB_NATIVE_SHELL__=true;", completionHandler: nil)
        }
        if let t = webView.title, !t.isEmpty { win.title = "知识中枢 · \(t)" }
    }

    // 页面里 target=_blank / window.open 的链接，留在同一个窗口里开；豆包的
    //「官方网页登录」是唯一例外：它打开同一应用里的第二个 WEB 窗口，完成官方
    // 安全验证后由壳把登录 Cookie 交给本机服务，不读取其它浏览器或其它站点。
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction,
                 windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = navigationAction.request.url {
            if webView === self.web && u.path == "/doubao-web-login" {
                openDoubaoWebLogin()
            } else {
                webView.load(URLRequest(url: u))
            }
        }
        return nil
    }

    // 页面里的 alert/confirm/prompt 需要 WKUIDelegate 才会显示；缺失时 confirm()
    // 会静默返回、按钮看起来毫无反应（S-598：更换工作目录「保存并复制资料」）。
    func webView(_ webView: WKWebView,
                 runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping () -> Void) {
        let a = NSAlert()
        a.messageText = "知识中枢"
        a.informativeText = message
        a.addButton(withTitle: "好")
        if win != nil {
            a.beginSheetModal(for: win) { _ in completionHandler() }
        } else {
            a.runModal()
            completionHandler()
        }
    }

    func webView(_ webView: WKWebView,
                 runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert()
        a.messageText = "请确认"
        a.informativeText = message
        a.addButton(withTitle: "确定")
        a.addButton(withTitle: "取消")
        if win != nil {
            a.beginSheetModal(for: win) { r in
                completionHandler(r == .alertFirstButtonReturn)
            }
        } else {
            completionHandler(a.runModal() == .alertFirstButtonReturn)
        }
    }

    func webView(_ webView: WKWebView,
                 runJavaScriptTextInputPanelWithPrompt prompt: String,
                 defaultText: String?,
                 initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (String?) -> Void) {
        let a = NSAlert()
        a.messageText = "请输入"
        a.informativeText = prompt
        a.addButton(withTitle: "确定")
        a.addButton(withTitle: "取消")
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 260, height: 24))
        field.stringValue = defaultText ?? ""
        a.accessoryView = field
        let finish: (NSApplication.ModalResponse) -> Void = { r in
            completionHandler(r == .alertFirstButtonReturn ? field.stringValue : nil)
        }
        if win != nil {
            a.beginSheetModal(for: win, completionHandler: finish)
        } else {
            finish(a.runModal())
        }
    }
}

// MARK: - 入口
@main
struct KBShellApp {
    static func main() {
        let app = NSApplication.shared
        let delegate = Shell()
        app.delegate = delegate
        app.setActivationPolicy(.regular)
        app.run()
    }
}
