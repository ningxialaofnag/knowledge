// =============================================================================
// 知识中枢 · macOS 安装器（原生）
//
// 为什么是原生 App 而不是网页：
//   1. 冷启动时机器上什么都没有（Python 都没装），HTML 页面根本跑不起来；
//      用本地服务起页面会碰上端口占用、防火墙弹窗、服务一挂就是白屏。
//   2. 浏览器沙箱只给 UA / 语言 / CPU 核数，拿不到 Python 版本、拿不到依赖装没装、
//      拿不到磁盘剩余、写不了文件。检测环境这件事在 JS 里没有实现路径。
//   3. 安装要 mkdir / 解压 / pip / 改 PATH，浏览器一样都做不了。
//
// 设计原则（用户定的三条）：
//   ① 包里只装自己的代码 —— 模型 / 依赖 / Python 运行时一律现下现装
//   ② 环境检测必须做，检测完告诉用户缺什么、点哪个按钮
//   ③ 安装要能成功 —— 失败就地展开原因、给重试、给可复制的手工命令
//
// 与 install.sh 的关系：这里不重写任何安装逻辑，只当它的图形外壳。
// 所有步骤都调 install.sh --step xxx，检测调 install.sh --json。
// =============================================================================

import SwiftUI
import AppKit
import Foundation

// MARK: - 路径约定
enum KB {
    static let home = NSHomeDirectory()
    /// 程序根目录：同时是 install.sh 里的 $ROOT / env.mac.sh 里的 $KB_ROOT
    static let support = (home as NSString).appendingPathComponent("Library/Application Support/知识中枢")
    static var installSH: String { support + "/mac/install.sh" }
    static var kbctl: String { support + "/mac/kbctl" }
    static var logFile: String { support + "/安装日志.txt" }
    static var launcher: String {
        (home as NSString).appendingPathComponent("Applications/知识中枢.app")
    }
    static let webURL = "http://127.0.0.1:8765/"
}

// MARK: - 系统设置直达链接（已在 macOS 27.0.1 上实测）
enum SettingsPane {
    static let privacy = "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension"
    static let filesAndFolders = privacy + "?Privacy_FilesAndFolders"
    static let fullDisk = privacy + "?Privacy_AllFiles"

    static func open(_ target: String) {
        if let u = URL(string: target) { NSWorkspace.shared.open(u) }
    }
}

// MARK: - 把字节流按 UTF-8 边界切开（避免中文被劈成半个字符）
final class UTF8Stream {
    private var buf = Data()

    func feed(_ data: Data) -> String {
        buf.append(data)
        var cut = buf.count
        var k = 1
        while k <= min(4, buf.count) {
            let b = buf[buf.count - k]
            if b & 0xC0 == 0x80 { k += 1; continue }      // 续接字节，继续往前找
            let need = b < 0x80 ? 1 : ((b & 0xE0) == 0xC0 ? 2 : ((b & 0xF0) == 0xE0 ? 3 : 4))
            if need > k { cut = buf.count - k }            // 尾部序列不完整，留到下一块
            break
        }
        if cut < 0 { cut = 0 }
        let head = buf.subdata(in: 0..<cut)
        buf = buf.subdata(in: cut..<buf.count)
        return String(decoding: head, as: UTF8.self)
    }
}

// MARK: - 跑命令（边跑边吐输出）
final class CommandRunner {
    private var proc: Process?
    private let stream = UTF8Stream()

    @discardableResult
    func run(_ exe: String, _ args: [String], cwd: String?,
             env: [String: String] = [:],
             onText: @escaping (String) -> Void) -> Int32 {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: exe)
        p.arguments = args
        if let cwd { p.currentDirectoryURL = URL(fileURLWithPath: cwd) }
        var e = ProcessInfo.processInfo.environment
        for (k, v) in env { e[k] = v }
        p.environment = e

        let pipe = Pipe()
        p.standardOutput = pipe
        p.standardError = pipe
        pipe.fileHandleForReading.readabilityHandler = { h in
            let d = h.availableData
            if d.isEmpty { h.readabilityHandler = nil; return }
            let s = self.stream.feed(d)
            if !s.isEmpty { onText(s) }
        }

        proc = p
        do { try p.run() } catch {
            onText("无法启动 \(exe)：\(error.localizedDescription)\n")
            return -1
        }
        p.waitUntilExit()
        pipe.fileHandleForReading.readabilityHandler = nil
        if let rest = try? pipe.fileHandleForReading.readToEnd(), !rest.isEmpty {
            let s = stream.feed(rest)
            if !s.isEmpty { onText(s) }
        }
        proc = nil
        return p.terminationStatus
    }

    func cancel() { proc?.terminate() }
}

// MARK: - 日志（\r 当“重画这一行”，进度条才不会刷屏）
final class LogStore: ObservableObject {
    @Published private(set) var text = ""
    private var lines: [String] = []
    private var cur = ""
    private var afterCR = false
    private var dirty = false
    private var timer: Timer?
    private let maxLines = 1500

    init() {
        timer = Timer.scheduledTimer(withTimeInterval: 0.15, repeats: true) { [weak self] _ in
            self?.flush()
        }
    }

    func feed(_ s: String) {
        for ch in s {
            switch ch {
            case "\n":
                if afterCR { afterCR = false; break }   // \r\n 不额外多一行
                lines.append(cur); cur = ""
                if lines.count > maxLines { lines.removeFirst(lines.count - maxLines) }
            case "\r":
                cur = ""; afterCR = true
            default:
                cur.append(ch); afterCR = false
            }
        }
        dirty = true
    }

    func reset() { lines = []; cur = ""; dirty = true; flush() }

    private func flush() {
        guard dirty else { return }
        dirty = false
        var all = lines
        if !cur.isEmpty { all.append(cur) }
        text = all.suffix(600).joined(separator: "\n")
        // 落盘一份，出错时让用户能整份发过来
        try? text.write(toFile: KB.logFile, atomically: true, encoding: .utf8)
    }
}

// MARK: - 一行 = 一个要装的东西
struct Row: Identifiable {
    let id: String
    let title: String
    let size: String
    var ok = false
    var detail = "检测中…"
    var step: String?       // install.sh --step 的参数；nil = 系统自带
    var advice: [String] = []
    var failed = false
    var manual = ""
}

struct WbCandidate: Identifiable {
    let id: String
    let name: String
    let path: String
    let files: Int
    let ready: Bool
}

// MARK: - 主控制器
final class Model: ObservableObject {
    @Published var rows: [Row] = []
    @Published var summary = "正在展开程序文件…"
    @Published var busy = false
    @Published var activeStep: String? = nil
    @Published var allReady = false
    @Published var showPermHelp = false
    @Published var copied = false
    @Published var machine = ""
    @Published var launchable = false

    // ---------- 第 7 步：配置（模型服务 + 资料目录）----------
    // 用户 2026-12-13 两次纠正：
    //   ① “不是 DeepSeek 可配置，DeepSeek 只是其中一项……国内的任何模型、国外都可以，
    //      只要填入端点和 API Key，配一个测试，联通就可以保存。”
    //      → 不做服务商单选，主界面就是「端点 + Key + 模型名」，常见地址只作快捷填写。
    //   ② “目录它是选择目录，不是打开目录……选择它，然后确定，就是指定了这个目录。”
    //      → 用系统的选目录面板真选一个，选定即生效，写进启动器。
    enum Stage { case install, config }
    @Published var stage: Stage = .install
    @Published var endpoint = ""
    @Published var apiKey = ""
    @Published var modelName = ""
    @Published var dataRoot = ""
    @Published var cfgBusy = false
    @Published var cfgOK = false
    @Published var cfgMsg = ""
    @Published var cfgDetail = ""
    @Published var configured = false
    @Published var savedOK = false
    // 「测试」与「保存」是两件事（用户 2026-12-13 明确）：
    //   先测，测通了「保存」才亮；改了任何一项都要重新测。
    //   用签名比对，避免"测的是 A、存的是 B"。
    @Published var testPassed = false
    @Published var testedSig = ""
    @Published var testedModels: [String] = []
    var currentSig: String {
        "\(endpoint.trimmingCharacters(in: .whitespacesAndNewlines))|" +
        "\(apiKey.trimmingCharacters(in: .whitespacesAndNewlines))|" +
        "\(modelName.trimmingCharacters(in: .whitespacesAndNewlines))"
    }
    @Published var storageRoot = ""
    @Published var storageSaved = false
    @Published var storageOK = false
    @Published var storageMsg = ""
    @Published var legacyInstall = false
    @Published var wbCandidates: [WbCandidate] = []
    @Published var wbSelected: Set<String> = []
    @Published var wbSaved = false
    @Published var wbLoaded = false
    @Published var wbMsg = ""
    var needsStorageRoot: Bool { !legacyInstall && !storageSaved }
    var canSave: Bool { testPassed && testedSig == currentSig && !cfgBusy && !needsStorageRoot }
    @Published var cfgDiag = ""
    @Published var folderOK = false
    @Published var folderMsg = ""
    /// 待保存的目录清单。第一行=主目录（上传/新建/删除都在它里面），其余只读。
    /// 用户 2026-12-13：「这个目录是源文件，不影响知识库的库文件，
    /// 那我们就可以指定多个目录。」所以这里从"一个路径"改成"一串路径"。
    @Published var pendingRoots: [String] = []
    @Published var savedRoots: [String] = []
    @Published var folderSaved = false
    var canSaveFolder: Bool {
        !pendingRoots.isEmpty && pendingRoots != savedRoots
    }

    /// 常见地址只用来一键填写端点，不限定用户只能用这几家（任何 OpenAI 兼容服务都行）
    static let quickEndpoints: [(name: String, url: String)] = [
        ("DeepSeek", "https://api.deepseek.com"),
        ("OpenAI", "https://api.openai.com/v1"),
        ("通义千问（DashScope）", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
        ("Kimi（月之暗面）", "https://api.moonshot.cn/v1"),
        ("智谱 GLM", "https://open.bigmodel.cn/api/paas/v4"),
        ("硅基流动 SiliconFlow", "https://api.siliconflow.cn/v1"),
        ("本地 Ollama", "http://127.0.0.1:11434/v1"),
    ]

    let log = LogStore()
    private var runner: CommandRunner?

    let stepOrder = ["python", "venv", "deps", "model", "app"]

    // ---------- 启动 ----------
    func bootstrap() {
        busy = true
        let wasInstalled = FileManager.default.fileExists(atPath: KB.installSH)
        let payload = Bundle.main.resourceURL?.appendingPathComponent("payload").path
        // 老实现：只要 KB.installSH 在就直接跳过，导致「升级」时新包里的代码永远铺不进去，
        // 0.0.51 装过的人再开 0.0.85 安装器也还是 0.0.51（文档里的升级路径因此不成立）。
        // 现在不论首装还是升级都铺一遍：打包时 payload 已排除 data/sources/logs/exports/
        // shots/runtime/models/venv 等数据与运行时目录，只替换程序代码；升级后再把
        // ~/Applications/知识中枢.app 的启动壳与 Info.plist 版本号一起刷新。
        guard let payloadPath = payload, FileManager.default.fileExists(atPath: payloadPath) else {
            if wasInstalled {
                finishBootstrap()
                return
            }
            summary = "安装包里的程序文件不见了，请重新下载安装包。"
            busy = false
            return
        }
        DispatchQueue.global().async {
            try? FileManager.default.createDirectory(atPath: KB.support, withIntermediateDirectories: true)
            let r = CommandRunner()
            let code = r.run("/usr/bin/ditto", [payloadPath, KB.support], cwd: nil) { _ in }
            DispatchQueue.main.async {
                if code != 0 {
                    self.summary = "展开程序文件失败（ditto 退出码 \(code)）。"
                    self.busy = false
                } else {
                    if wasInstalled && !Self.writeLauncherFile(root: KB.support) {
                        self.summary = "程序文件已展开，但刷新「知识中枢.app」启动器失败。"
                        self.busy = false
                        return
                    }
                    self.finishBootstrap()
                }
            }
        }
    }

    private func finishBootstrap() {
        machine = Self.machineLine()
        busy = false
        probe()
    }

    static func machineLine() -> String {
        let v = ProcessInfo.processInfo.operatingSystemVersion
        let fm = FileManager.default
        var free = "—"
        if let a = try? fm.attributesOfFileSystem(forPath: NSHomeDirectory()),
           let n = a[.systemFreeSize] as? NSNumber {
            free = String(format: "%.1f GB 可用", n.doubleValue / 1e9)
        }
        let arch = ProcessInfo.processInfo.machineHardwareName
        return "macOS \(v.majorVersion).\(v.minorVersion) · \(arch) · \(free)"
    }

    // ---------- 检测：真跑 install.sh --json ----------
    func probe() {
        busy = true
        summary = "正在检测这台机器…"
        DispatchQueue.global().async {
            let r = CommandRunner()
            var out = ""
            let code = r.run("/bin/bash", [KB.installSH, "--json"], cwd: KB.support,
                             env: ["KB_FORCE_PROGRESS": "0",
                                   "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]) { s in out += s }
            DispatchQueue.main.async { self.applyProbe(code: code, json: out) }
        }
    }

    private func applyProbe(code: Int32, json: String) {
        defer { busy = false }
        guard let d = json.data(using: .utf8),
              let o = try? JSONSerialization.jsonObject(with: d) as? [String: Any] else {
            summary = "检测失败：安装脚本没有返回可读结果。"
            if rows.isEmpty { buildEmptyRows() }
            return
        }

        let python = o["python"] as? [String: Any] ?? [:]
        let venv = o["venv"] as? [String: Any] ?? [:]
        let deps = o["deps"] as? [String: Any] ?? [:]
        let model = o["model"] as? [String: Any] ?? [:]

        let pyOK = python["ok"] as? Bool ?? false
        let venvOK = venv["ok"] as? Bool ?? false
        let depsOK = deps["ok"] as? Bool ?? false
        let modelOK = model["ok"] as? Bool ?? false

        let pyVer = python["version"] as? String ?? ""
        let missing = deps["missing"] as? [String] ?? []

        let launcherOK = FileManager.default.fileExists(atPath: KB.launcher + "/Contents/MacOS/知识中枢")
        let dbOK = FileManager.default.fileExists(atPath: KB.support + "/data")

        var newRows: [Row] = []
        newRows.append(Row(id: "sys", title: "这台电脑的环境", size: "自带",
                           ok: true, detail: machine, step: nil))

        newRows.append(Row(id: "python", title: "Python 3.12 运行时", size: "23 MB",
                           ok: pyOK,
                           detail: pyOK ? "已就绪 \(pyVer)（独立安装，不动系统 Python）"
                                        : "未安装。系统自带的是 3.9.6，装不了本项目依赖",
                           step: "python",
                           advice: ["检查网络：南大镜像 mirror.nju.edu.cn 能不能打开",
                                    "关掉 shell 里的 HTTP_PROXY / HTTPS_PROXY 再试",
                                    "磁盘至少留 1 GB"],
                           manual: cmd("python")))

        newRows.append(Row(id: "venv", title: "虚拟环境", size: "—",
                           ok: venvOK,
                           detail: venvOK ? (venv["path"] as? String ?? "已创建") : "未创建",
                           step: "venv",
                           advice: ["先确认上一步「Python 运行时」已经装好",
                                    "磁盘至少留 1 GB"],
                           manual: cmd("venv")))

        newRows.append(Row(id: "deps", title: "Python 依赖（旧站 + 新智能体）", size: "约 1.4 GB",
                           ok: depsOK,
                           detail: depsOK ? "旧站与新智能体依赖都能正常导入"
                                          : (missing.isEmpty ? "未安装" : "缺：" + missing.joined(separator: ", ")),
                           step: "deps",
                           advice: ["换源：镜像不可达时安装器会自动换下一个",
                                    "关掉代理再试（代理会打断 pip 的 TLS）",
                                    "磁盘至少留 2.5 GB（旧站 + 新智能体两套依赖）"],
                           manual: cmd("deps")))

        newRows.append(Row(id: "model", title: "BGE 向量模型", size: "91 MB",
                           ok: modelOK,
                           detail: modelOK ? "已就位，能按意思搜" : "未下载。没有它只能按关键词搜",
                           step: "model",
                           advice: ["modelscope.cn 能不能打开；打不开就换手机热点试",
                                    "手工下载：modelscope.cn/models/Xenova/bge-small-zh-v1.5/files",
                                    "下好的 onnx/model.onnx 改名为 bge-small-zh-v1.5.onnx 放进 runtime/models/onnx/"],
                           manual: cmd("model")))

        newRows.append(Row(id: "app", title: "知识中枢程序", size: "本机 · 不下载",
                           ok: launcherOK && dbOK,
                           detail: (launcherOK && dbOK)
                                   ? "已生成「知识中枢.app」，知识库已初始化"
                                   : "还没做成可双击启动的应用",
                           step: "app",
                           advice: ["确认「应用程序」文件夹可写（一般都在自己家目录下，没问题）"],
                           manual: ""))

        self.rows = newRows
        let notOK = newRows.filter { !$0.ok && $0.step != nil }.count
        self.allReady = notOK == 0
        self.launchable = allReady
        self.summary = allReady
            ? "装好了。点右下角「下一步：配置」，填模型服务就能用。"
            : "检测出 \(notOK) 项待安装。从第一项开始，装完自动往下走。"
    }

    private func buildEmptyRows() {
        rows = [Row(id: "sys", title: "这台电脑的环境", size: "自带", ok: true, detail: machine, step: nil)]
    }

    private func cmd(_ step: String) -> String {
        "cd ~/Library/Application\\ Support/知识中枢 && ./mac/install.sh --step \(step) --yes"
    }

    // ---------- 锁定：前面没装好，后面的按钮就是灰的 ----------
    func lockedIndex() -> Int? {
        guard let i = rows.firstIndex(where: { !$0.ok && $0.step != nil }) else { return nil }
        return i
    }

    func state(of index: Int) -> RowState {
        let row = rows[index]
        if activeStep != nil, activeStep == row.step { return .running }
        if row.failed { return .failed }
        if row.ok { return .ok }
        if let lock = lockedIndex(), index > lock { return .locked }
        return .todo
    }

    // ---------- 装 ----------
    func install(step: String) {
        guard !busy else { return }
        busy = true
        activeStep = step
        setFailed(step, false)
        summary = "正在安装：\(titleOf(step))…"

        var args = [KB.installSH]
        if step != "all" { args += ["--step", step] }
        args += ["--yes"]

        let r = CommandRunner()
        runner = r
        let env = ["KB_FORCE_PROGRESS": "1",
                   "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
                   "PIP_INDEX_URL": "https://pypi.tuna.tsinghua.edu.cn/simple"]

        DispatchQueue.global().async {
            self.onMain { self.log.feed("\n──────────────────────────────────────\n") }
            let code = r.run("/bin/bash", args, cwd: KB.support, env: env) { s in
                self.onMain { self.log.feed(s) }
            }
            self.onMain {
                self.log.feed("\n[退出码 \(code)]\n")
                self.activeStep = nil
                self.runner = nil
                if code != 0 {
                    self.setFailed(step, true)
                    self.summary = "「\(self.titleOf(step))」这一步没成功 —— 下面展开了原因和处理办法。"
                    self.busy = false
                    self.probe()
                } else {
                    self.probe()
                }
            }
        }
    }

    /// 最后一步：把程序做成能双击启动的 App（本机完成，不下载）
    func installApp() {
        guard !busy else { return }
        busy = true
        activeStep = "app"
        log.feed("\n正在生成本机应用…\n")

        DispatchQueue.global().async {
            var okAll = true
            let fm = FileManager.default
            for d in ["data", "sources", "logs", "exports"] {
                do {
                    try fm.createDirectory(atPath: KB.support + "/" + d, withIntermediateDirectories: true)
                } catch {
                    self.onMain { self.log.feed("建目录失败 \(d)：\(error.localizedDescription)\n") }
                    okAll = false
                }
            }

            // 启动器只在一个地方生成（writeLauncherFile）：安装、改资料目录都走它，
            // 免得两处模板各改一半。
            let wd = self.dataRoot.isEmpty ? Self.defaultWorkdocs() : self.dataRoot
            do {
                try fm.createDirectory(atPath: wd, withIntermediateDirectories: true)
                // 这里**不写**「知识库位置.txt」：写了就等于替用户"选过了"，
                // 配置页的「保存」会一直是灰的（2026-12-13 实测踩到）。
                // 壳在文件不存在时就按默认目录启动，缺的那一步由用户在配置页自己点。
            } catch {
                self.onMain { self.log.feed("建资料目录失败：\(error.localizedDescription)\n") }
                okAll = false
            }
            if !Self.writeLauncherFile(root: KB.support) {
                self.onMain { self.log.feed("写启动器失败\n") }
                okAll = false
            }

            // 自检：装完必须真跑一次编码，不能只看“装上了”
            let r = CommandRunner()
            let code = r.run("/bin/bash", [KB.installSH, "--step", "verify", "--yes"],
                             cwd: KB.support,
                             env: ["PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]) { s in
                self.onMain { self.log.feed(s) }
            }

            self.onMain {
                self.activeStep = nil
                self.busy = false
                if code != 0 || !okAll {
                    self.setFailed("app", true)
                    self.summary = "生成应用时出问题了，看下面的输出。"
                } else {
                    self.setFailed("app", false)
                }
                self.probe()
            }
        }
    }

    private func setFailed(_ step: String, _ v: Bool) {
        if let i = rows.firstIndex(where: { $0.step == step }) { rows[i].failed = v }
    }

    func titleOf(_ step: String) -> String {
        rows.first(where: { $0.step == step })?.title ?? step
    }

    // ---------- 一键全装：按顺序，一步失败就停 ----------
    func installAll() {
        guard !busy else { return }
        runNextInSequence()
    }

    private func runNextInSequence() {
        guard let lock = lockedIndex(), let step = rows[lock].step else {
            summary = allReady ? "全部就绪。" : "检查完成。"
            return
        }
        if step == "app" { installApp(); return }
        install(step: step)
        // install() 结束时会把 busy 置回 false 并 probe()；用一个轻量轮询接上下一棒
        scheduleSequenceContinue()
    }

    private var seqPoll: Timer?
    private func scheduleSequenceContinue() {
        seqPoll?.invalidate()
        var ticks = 0
        seqPoll = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] t in
            guard let self else { t.invalidate(); return }
            ticks += 1
            if self.busy { return }
            t.invalidate()
            if ticks > 0, self.lockedIndex() != nil, !self.allReady, self.rows.contains(where: { $0.failed }) == false {
                self.runNextInSequence()
            }
        }
    }

    func cancelCurrent() {
        runner?.cancel()
        summary = "已中断。已经装好的部分不会白费，下次从没装的接着来。"
    }

    func launchApp() {
        NSWorkspace.shared.open(URL(fileURLWithPath: KB.launcher))
    }

    // MARK: 第 7 步 · 配置（模型服务 + 资料目录）
    /// Python 解释器：正式安装布局在 runtime/venv，旧布局/开发布局在 venv。
    /// 2026-12-13 实测踩过：写死 support/venv，改布局后「测试连接」直接跑不起来。
    private var venvPy: String {
        let rt = KB.support + "/runtime/venv/bin/python"
        if FileManager.default.fileExists(atPath: rt) { return rt }
        let dev = KB.support + "/venv/bin/python"
        if FileManager.default.fileExists(atPath: dev) { return dev }
        return rt
    }

    static func defaultWorkdocs() -> String { KB.support + "/sources/workdocs" }
    /// 用户选的原文件目录写在这一份文件里：壳启动时读它。
    /// 用纯文本而不是 plist/环境变量 —— 用户自己也能打开看、改，出问题好查。
    static var workdocsFile: String { KB.support + "/知识库位置.txt" }
    static var storageFile: String { KB.support + "/知识存储位置.txt" }

    func openConfig() {
        stage = .config
        cfgMsg = "正在读取这台机器已有的配置…"
        readInstalledState()
        loadConfig()
        loadWorkbuddySources()
    }

    static func readStoragePointer() -> String {
        guard let s = try? String(contentsOfFile: storageFile, encoding: .utf8) else { return "" }
        for ln in s.split(separator: "\n") {
            let v = ln.trimmingCharacters(in: .whitespacesAndNewlines)
            if v.isEmpty || v.hasPrefix("#") { continue }
            return URL(fileURLWithPath: (v as NSString).expandingTildeInPath)
                .standardizedFileURL.resolvingSymlinksInPath().path
        }
        return ""
    }

    /// 区分三种安装：全新（必须先选知识存储根）；旧版未迁移（沿用旧目录，不静默切换）；
    /// 已选知识根（读根内文档清单）。
    func readInstalledState() {
        storageRoot = Self.readStoragePointer()
        let oldList = FileManager.default.fileExists(atPath: Self.workdocsFile)
        legacyInstall = storageRoot.isEmpty && oldList
        storageSaved = !storageRoot.isEmpty
        storageOK = storageSaved
        if legacyInstall {
            readLauncherRoot()
            return
        }
        pendingRoots = []
        savedRoots = []
        folderSaved = false
        if !storageRoot.isEmpty {
            let list = storageRoot + "/知识库位置.txt"
            let docs = Self.firstListedDir(list) ?? (storageRoot + "/原件库/我的文档")
            dataRoot = docs
            pendingRoots = [docs]
            savedRoots = [docs]
            folderSaved = true
            if !FileManager.default.fileExists(atPath: storageRoot) {
                storageOK = false
                storageMsg = "这个知识存储目录现在不可用（移动盘可能没接上）：\(storageRoot)"
            } else {
                storageMsg = "已保存：知识中枢的全部资料都会存放这个根目录下。"
            }
        } else {
            dataRoot = ""
            storageMsg = ""
        }
    }

    static func firstListedDir(_ path: String) -> String? {
        guard let s = try? String(contentsOfFile: path, encoding: .utf8) else { return nil }
        for ln in s.split(separator: "\n") {
            let v = ln.trimmingCharacters(in: .whitespacesAndNewlines)
            if v.isEmpty || v.hasPrefix("#") { continue }
            return URL(fileURLWithPath: (v as NSString).expandingTildeInPath)
                .standardizedFileURL.resolvingSymlinksInPath().path
        }
        return nil
    }

    /// 原文件目录只认这一份文件（唯一来源，改别处都不算数）：
    /// 一行一个目录，第一行是主目录。空行/以 # 开头的行忽略。
    func readLauncherRoot() {
        var roots: [String] = []
        if let s = try? String(contentsOfFile: Self.workdocsFile, encoding: .utf8) {
            for ln in s.split(separator: "\n") {
                let v = ln.trimmingCharacters(in: .whitespacesAndNewlines)
                if v.isEmpty || v.hasPrefix("#") { continue }
                if !roots.contains(v) { roots.append(v) }
            }
        }
        if roots.isEmpty { roots = [Self.defaultWorkdocs()] }
        let hasFile = FileManager.default.fileExists(atPath: Self.workdocsFile)
        pendingRoots = roots
        savedRoots = hasFile ? roots : []      // 没保存过时留空，否则「保存」永远是灰的
        dataRoot = roots[0]
        folderSaved = hasFile
    }

    // ---------- 模型服务：读已有 ----------
    func loadConfig() {
        let py = venvPy
        guard FileManager.default.fileExists(atPath: py) else { cfgMsg = ""; return }
        DispatchQueue.global().async {
            let r = CommandRunner()
            var out = ""
            _ = r.run(py, ["-c", Self.probePy], cwd: KB.support,
                      env: ["KB_ROOT": KB.support, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]) { out += $0 }
            let obj = Self.jsonAfter(out, marker: "KBJSON")
            self.onMain {
                guard let o = obj else { self.cfgMsg = ""; return }
                self.configured = (o["configured"] as? Bool) ?? false
                self.freshSetup = !self.configured        // 配过的人回来改，不替他关窗口
                if let b = o["baseUrl"] as? String, !b.isEmpty { self.endpoint = b }
                if let m2 = o["model"] as? String, !m2.isEmpty { self.modelName = m2 }
                if self.configured {
                    self.cfgOK = true
                    self.cfgMsg = "已经配置过，可以直接启动；要换服务商或 Key，改完再保存一次。"
                } else {
                    self.cfgOK = false
                    self.cfgMsg = ""
                }
            }
        }
    }

    // ---------- 模型服务：① 测试（不落盘）----------
    func testConnection() {
        guard !cfgBusy else { return }
        var base = endpoint.trimmingCharacters(in: .whitespacesAndNewlines)
        let key = apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        let model = modelName.trimmingCharacters(in: .whitespacesAndNewlines)
        if base.isEmpty { cfgOK = false; cfgMsg = "先填接口地址（端点）"; return }
        if !base.lowercased().hasPrefix("http") { base = "https://" + base }
        endpoint = base
        if key.isEmpty && !configured {
            cfgOK = false; cfgMsg = "先把 API Key 填上，再点测试"; return
        }
        cfgBusy = true; cfgOK = false; testPassed = false; savedOK = false; cfgDiag = ""
        cfgMsg = "正在向这个地址真实请求一次…"
        cfgDetail = ""
        let sig = currentSig
        let env = ["KB_ROOT": KB.support, "KB_BASE": base, "KB_KEY": key,
                   "KB_MODEL": model, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]
        let py = venvPy
        DispatchQueue.global().async {
            let r = CommandRunner()
            var out = ""
            _ = r.run(py, ["-c", Self.testPy], cwd: KB.support, env: env) { s in out += s }
            Self.feedDiag(&out, self)
            let obj = Self.jsonAfter(out, marker: "KBJSON")
            self.onMain {
                self.cfgBusy = false
                guard let o = obj else {
                    self.cfgMsg = "测试失败：程序没返回结果，看下面「安装过程」的输出。"
                    return
                }
                if (o["connected"] as? Bool) == true {
                    self.testPassed = true
                    self.testedSig = sig
                    self.testedModels = (o["models"] as? [String]) ?? []
                    let ms = (o["latency_ms"] as? Int) ?? 0
                    self.cfgOK = true
                    self.cfgMsg = "测试通过 · \(ms)ms · 可用模型 \(self.testedModels.count) 个，现在可以点「保存」"
                    self.cfgDetail = self.testedModels.prefix(4).joined(separator: "、")
                } else {
                    self.testPassed = false
                    self.cfgOK = false
                    let err = (o["error"] as? String) ?? "连接失败"
                    self.cfgMsg = "测试没通过：\(err)"
                    self.cfgDetail = Self.hintFor(err)
                }
            }
        }
    }

    // ---------- 模型服务：② 保存（测通了才允许）----------
    func saveConfig() {
        guard canSave else { return }
        let base = endpoint.trimmingCharacters(in: .whitespacesAndNewlines)
        let key = apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        var model = modelName.trimmingCharacters(in: .whitespacesAndNewlines)
        if model.isEmpty, let first = testedModels.first { model = first }
        cfgBusy = true; savedOK = false; cfgDiag = ""
        let env = ["KB_ROOT": KB.support, "KB_BASE": base, "KB_KEY": key,
                   "KB_MODEL": model, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]
        let py = venvPy
        DispatchQueue.global().async {
            let r = CommandRunner()
            var out = ""
            _ = r.run(py, ["-c", Self.savePy], cwd: KB.support, env: env) { s in out += s }
            Self.feedDiag(&out, self)
            let obj = Self.jsonAfter(out, marker: "KBJSON")
            self.onMain {
                self.cfgBusy = false
                guard let o = obj, (o["ok"] as? Bool) == true else {
                    let err = (obj?["error"] as? String) ?? "保存失败，看下面的输出"
                    self.cfgMsg = "保存失败：\(err)"
                    self.cfgOK = false
                    return
                }
                self.savedOK = true
                self.configured = true
                self.cfgOK = true
                self.cfgMsg = "已保存。以后要改，随时回来；现在可以直接启动。"
                self.cfgDetail = ""
                self.apiKey = ""          // 已加密落盘，界面不再留明文
                self.testPassed = false   // 再次修改要重新测
                self.testedSig = ""
                self.finishIfReady()      // 目录已经保存过的话，这里直接开始提取并打开主页
            }
        }
    }

    /// 把 python 的真实报错放进「安装过程」，KBJSON 那一行留给解析、不给用户看
    static func feedDiag(_ out: inout String, _ m: Model) {
        let keep = out.split(separator: "\n")
            .filter { !$0.hasPrefix("KBJSON") && !$0.trimmingCharacters(in: .whitespaces).isEmpty }
            .joined(separator: "\n")
        if !keep.isEmpty {
            m.onMain {
                m.cfgDiag = keep
                m.log.feed(keep + "\n")
            }
        }
    }

    static func hintFor(_ err: String) -> String {
        let s = err.lowercased()
        if s.contains("401") || s.contains("invalid") || s.contains("unauthorized") {
            return "Key 不对或已失效。回申请页重新复制一次，注意别带空格、别只复制一半。"
        }
        if s.contains("403") { return "这个 Key 没有权限，或者该地址在你的网络下被挡住。" }
        if s.contains("402") || s.contains("quota") || s.contains("balance") || s.contains("insufficient") {
            return "账户余额不足，去服务商后台充值后再试。"
        }
        if s.contains("404") { return "地址不对：一般要填到 /v1 这一层，别把 /chat/completions 也贴进来。" }
        if s.contains("timed out") || s.contains("timeout") || s.contains("getaddrinfo")
            || s.contains("ssl") || s.contains("connection") || s.contains("refused") {
            return "连不上这个地址。检查网络；开着 VPN/代理就先关掉再试。"
        }
        return "把这句报错发我；也可以确认地址是不是要带 /v1、模型名是否正确。"
    }

    static func jsonAfter(_ text: String, marker: String) -> [String: Any]? {
        for line in text.split(separator: "\n").reversed() {
            guard let r = line.range(of: marker) else { continue }
            let payload = String(line[r.upperBound...])
            if let d = payload.data(using: .utf8),
               let o = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any] { return o }
        }
        return nil
    }

    // ---------- S-616：先选知识存储根目录 ----------
    func chooseStorageRoot() {
        if storageSaved { return }
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = true
        panel.prompt = "选择这个文件夹"
        panel.message = "选一个以后长期使用、方便备份的可写文件夹，作为知识中枢全部资料的根目录。"
        let start = storageRoot.isEmpty ? (NSHomeDirectory() + "/Documents") : storageRoot
        panel.directoryURL = URL(fileURLWithPath: start)
        guard panel.runModal() == .OK, let u = panel.urls.first else { return }
        storageRoot = u.path
        storageSaved = false
        storageOK = false
        storageMsg = "已选择：\(u.path)。点「保存这个目录」确定；确定后才会进入模型配置。"
    }

    func saveStorageRoot() {
        guard !storageRoot.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, !cfgBusy else { return }
        let chosen = storageRoot.trimmingCharacters(in: .whitespacesAndNewlines)
        cfgBusy = true
        storageOK = false
        storageMsg = "正在校验并建立固定的知识子目录…"
        let py = venvPy
        DispatchQueue.global().async {
            let r = CommandRunner()
            var out = ""
            _ = r.run(py, [KB.support + "/storage_root.py", "--init", chosen, "--json"],
                      cwd: KB.support,
                      env: ["KB_VERSION": KBBuild.version,
                            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]) { s in out += s }
            let obj = Self.jsonAfter(out, marker: "KBJSON")
            self.onMain {
                self.cfgBusy = false
                guard let o = obj, (o["ok"] as? Bool) == true else {
                    let err = (obj?["error"] as? String) ?? "目录不可用，或写入配置失败。"
                    self.storageOK = false
                    self.storageSaved = false
                    self.storageMsg = "保存失败：\(err)"
                    return
                }
                self.storageRoot = (o["root"] as? String) ?? chosen
                self.storageSaved = true
                self.storageOK = true
                let paths = (o["paths"] as? [String: Any]) ?? [:]
                let docs = (paths["workdocs"] as? String) ?? (self.storageRoot + "/原件库/我的文档")
                self.dataRoot = docs
                self.pendingRoots = [docs]
                self.savedRoots = [docs]
                self.folderSaved = true
                self.storageMsg = "知识存储目录已保存。此后原件、整理结果、外部采集、对话、索引、配置、导出和日志都存放这里。"
                self.finishIfReady()
            }
        }
    }

    func migrateStorageRoot() {
        let chosen = storageRoot.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !chosen.isEmpty, !cfgBusy else { return }
        cfgBusy = true
        storageOK = false
        storageMsg = "正在复制旧数据并逐文件校验（不移动、不删除旧数据）；旧资料较多时要等一会儿…"
        let py = venvPy
        let oldBase = KB.support
        let pointer = Self.storageFile
        DispatchQueue.global().async {
            let r = CommandRunner()
            var out = ""
            _ = r.run(py, [KB.support + "/storage_migrate.py", "--to", chosen,
                           "--apply", "--json", "--old-base", oldBase, "--pointer", pointer],
                      cwd: KB.support,
                      env: ["KB_VERSION": KBBuild.version,
                            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]) { s in out += s }
            let obj = Self.jsonAfter(out, marker: "KBJSON")
            self.onMain {
                self.cfgBusy = false
                guard let o = obj, (o["ok"] as? Bool) == true else {
                    self.storageOK = false
                    self.storageMsg = "迁移未完成：" + ((obj?["error"] as? String)
                        ?? "可能有旧版知识中枢正在运行，请先完全退出后再试。旧数据没有改动。")
                    return
                }
                self.storageRoot = (o["root"] as? String) ?? chosen
                self.storageSaved = true
                self.storageOK = true
                self.legacyInstall = false
                let paths = (o["paths"] as? [String: Any]) ?? [:]
                let docs = (paths["workdocs"] as? String) ?? (self.storageRoot + "/原件库/我的文档")
                self.dataRoot = docs
                self.pendingRoots = [docs]
                self.savedRoots = [docs]
                self.folderSaved = true
                self.storageMsg = "迁移完成：已复制并校验 \(o["source_files"] as? Int ?? 0) 个知识文件，旧数据原样保留；以后全部知识资料都在这个根目录。现在可以启动知识中枢。"
            }
        }
    }

    // ---------- WorkBuddy 本机版本/目录选择（可选但推荐）----------
    func loadWorkbuddySources() {
        let py = venvPy
        DispatchQueue.global().async {
            let r = CommandRunner()
            var out = ""
            _ = r.run(py, [KB.support + "/wb_conv_export.py", "--list-sources"],
                      cwd: KB.support,
                      env: ["PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]) { s in out += s }
            let obj = Self.jsonAfter(out, marker: "KBJSON")
            let raw = (obj?["candidates"] as? [[String: Any]]) ?? []
            let selected = Set((obj?["selected"] as? [String]) ?? [])
            let saved = (obj?["selection_saved"] as? Bool) ?? false
            let cands = raw.map { c in
                WbCandidate(id: (c["path"] as? String) ?? UUID().uuidString,
                            name: (c["name"] as? String) ?? "WorkBuddy",
                            path: (c["path"] as? String) ?? "",
                            files: (c["jsonl_files"] as? Int) ?? 0,
                            ready: (c["has_projects"] as? Bool) ?? false)
            }
            self.onMain {
                self.wbCandidates = cands
                self.wbSelected = selected
                self.wbSaved = saved
                self.wbLoaded = true
                if cands.isEmpty {
                    self.wbMsg = "这台电脑没有检测到 WorkBuddy 本机会话目录。先继续安装；以后打开过 WorkBuddy，再到「系统设置 → 对话记录」里选择本机版本即可。"
                } else if saved {
                    self.wbMsg = "已保存，只读选中的本机 WorkBuddy 目录；不接云端 API。"
                } else {
                    self.wbMsg = "检测到本机 WorkBuddy。请勾选要同步的版本/目录（老版和新版可都选），再点保存；不勾选 = 暂不同步。"
                }
                self.finishIfReady()
            }
        }
    }

    func saveWorkbuddySelection() {
        let py = venvPy
        let picked = Array(wbSelected).sorted()
        cfgBusy = true
        wbMsg = "正在保存 WorkBuddy 本机选择…"
        DispatchQueue.global().async {
            let r = CommandRunner()
            var out = ""
            var args = [KB.support + "/wb_conv_export.py", "--select"]
            args.append(contentsOf: picked)
            _ = r.run(py, args, cwd: KB.support,
                      env: ["PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]) { s in out += s }
            let obj = Self.jsonAfter(out, marker: "KBJSON")
            self.onMain {
                self.cfgBusy = false
                guard let o = obj, (o["ok"] as? Bool) == true else {
                    self.wbMsg = "保存失败：" + ((obj?["error"] as? String) ?? "看安装过程输出")
                    return
                }
                self.wbSaved = true
                self.wbMsg = picked.isEmpty ? "已保存：暂不同步 WorkBuddy 本机目录（以后可在设置里再选）。"
                    : "已保存：以后只同步选中的 \(picked.count) 个本机 WorkBuddy 目录；不接云端 API。"
                self.finishIfReady()
            }
        }
    }

    // ---------- 资料目录：选一个 ----------
    func chooseDataRoot() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = true           // 一次可以选好几个目录
        panel.canCreateDirectories = true
        panel.prompt = "添加"
        panel.message = "选择存放你文档的文件夹，可以一次选多个。知识中枢只读取、只提取，不改名、不删除。"
        let cur = pendingRoots.first ?? Self.defaultWorkdocs()
        panel.directoryURL = URL(fileURLWithPath: cur)
        guard panel.runModal() == .OK, !panel.urls.isEmpty else { return }
        var added = 0, skipped = 0
        for u in panel.urls {
            let p = u.path
            if pendingRoots.contains(p) { skipped += 1; continue }
            // 父子目录同时加：同一份文件会被提取两遍，所以后加的跳过（主目录永远保留）
            if pendingRoots.contains(where: { p.hasPrefix($0 + "/") || $0.hasPrefix(p + "/") }) {
                skipped += 1
                continue
            }
            pendingRoots.append(p)
            added += 1
        }
        folderSaved = false
        folderOK = false
        if added > 0 {
            folderMsg = "已添加 \(added) 个目录，点「保存」生效。"
        } else {
            folderMsg = skipped > 0 ? "没加进去：它已经在清单里，或者和已选目录是父子关系。" : ""
        }
    }

    /// 移除清单里的某个目录（第一个是主目录，移掉后第二个自动接任）
    func removeRoot(_ path: String) {
        pendingRoots.removeAll { $0 == path }
        folderSaved = false
        folderOK = false
        folderMsg = pendingRoots.isEmpty ? "至少留一个目录。" : "已移除，点「保存」生效。"
    }

    func saveDataRoot() {
        guard canSaveFolder else { return }
        let roots = pendingRoots
        for p in roots {
            do {
                try FileManager.default.createDirectory(atPath: p, withIntermediateDirectories: true)
            } catch {
                folderOK = false
                folderMsg = "这个目录建不了：\(error.localizedDescription)。换一个试试。"
                return
            }
        }
        dataRoot = roots[0]
        do {
            try FileManager.default.createDirectory(atPath: KB.support, withIntermediateDirectories: true)
            let text = roots.joined(separator: "\n") + "\n"
            try text.write(toFile: Self.workdocsFile, atomically: true, encoding: .utf8)
        } catch {
            folderOK = false
            folderMsg = "写「知识库位置.txt」失败：\(error.localizedDescription)"
            return
        }
        if Self.writeLauncherFile(root: KB.support) {
            folderOK = true
            folderSaved = true
            savedRoots = roots
            let extra = roots.count > 1 ? "（\(roots.count) 个目录，第一个是主目录）" : ""
            folderMsg = "已保存\(extra)。启动后它们就是这个知识库的原文件目录。"
            finishIfReady()
        } else {
            folderOK = false
            folderMsg = "保存失败（写启动器出错）。再点一次；还不行就回清单点「重建」。"
        }
    }

    // ---------- 收尾：目录一保存就开始提取，安装随即结束、打开主页 ----------
    // 用户 2026-12-13 明确：不要单独的「开始提取」按钮，用户不理解；
    // 选目录→保存→后台开始提取→安装结束→打开主页，提取跟前台无关。
    static var pendingIngestFile: String { KB.support + "/.待提取" }
    /// 只有"第一次配置"才自动收尾；已经用起来的人回来改目录，不替他关窗口
    @Published var freshSetup = true

    func finishIfReady() {
        guard freshSetup else { return }
        guard !needsStorageRoot else {
            storageMsg = "先选择知识存储目录并点「保存这个目录」。保存后才会进入模型配置。"
            return
        }
        guard configured || savedOK else {
            let msg = legacyInstall
                ? "目录已保存。还差上面的 ① 模型服务——把它也保存了，就会开始提取并打开主页。"
                : "知识存储目录已保存。还差模型服务——测试通过并保存后，就会开始提取并打开主页。"
            if legacyInstall { folderMsg = msg } else { storageMsg = msg }
            return
        }
        // 模型存了但目录还没保存过：不能替用户按默认目录开工，等他选
        guard legacyInstall || storageSaved else {
            storageMsg = "模型服务已保存。还差知识存储目录——选好后点保存，就会开始提取并打开主页。"
            return
        }
        guard !legacyInstall || folderSaved else {
            folderMsg = "模型服务已保存。还差 ② 原文件目录——选好后点「保存」，就会开始提取并打开主页。"
            return
        }
        // 全新安装：检测到本机 WorkBuddy 时，先让用户明确选择版本/目录（也可“都不选”）。
        if !legacyInstall {
            guard wbLoaded else { return }
            guard wbSaved || wbCandidates.isEmpty else {
                wbMsg = "还差 WorkBuddy 选择：勾选要同步的本机版本/目录后点保存；不勾选也可以（暂不同步）。"
                return
            }
        }
        do {
            try (dataRoot + "\n").write(toFile: Self.pendingIngestFile, atomically: true, encoding: .utf8)
        } catch {
            folderMsg = "目录已保存，但写「待提取」标记失败：\(error.localizedDescription)"
            return
        }
        let done = "已保存。正在把这里的文档提取入库（后台进行，不挡你用软件），马上打开主页。"
        if legacyInstall { folderMsg = done } else { storageMsg = done }
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.2) {
            NSWorkspace.shared.open(URL(fileURLWithPath: KB.launcher))
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.8) { NSApp.terminate(nil) }
        }
    }

    // ---------- 启动器：一个真正的 App 壳 ----------
    // 用户 2026-12-13：「不要在浏览器里打开 127.0.0.1，要做一个壳，在壳里打开。」
    // 所以这里不再写 shell 脚本去 open 浏览器，而是把编好的 WBWebView 壳拷进 .app。
    // 版权一行：「© 年 作者 · 知识中枢」，配了微信才追加「· 微信 xxx」。
    // 空微信曾印出「· 微信 」（2026-12-13 验收时发现），两个包都受影响，统一收在这里。
    static func copyrightLineText() -> String {
        let base = "© \(KBBuild.year) \(KBBuild.owner) · 知识中枢"
        return KBBuild.wechat.isEmpty ? base : base + " · 微信 \(KBBuild.wechat)"
    }

    @discardableResult
    static func writeLauncherFile(root: String) -> Bool {
        let fm = FileManager.default
        let macosDir = KB.launcher + "/Contents/MacOS"
        let resDir = KB.launcher + "/Contents/Resources"
        do {
            try fm.createDirectory(atPath: macosDir, withIntermediateDirectories: true)
            try fm.createDirectory(atPath: resDir, withIntermediateDirectories: true)
        } catch { return false }

        let shellSrc = root + "/mac/KBShell"
        guard fm.fileExists(atPath: shellSrc) else { return false }
        let shellDst = macosDir + "/知识中枢"
        try? fm.removeItem(atPath: shellDst)
        do {
            try fm.copyItem(atPath: shellSrc, toPath: shellDst)
            try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: shellDst)
        } catch { return false }

        // 应用图标：以前 Info.plist 里没有 CFBundleIconFile，Finder/Dock 里就是个
        // 白板占位图标（用户 2026-12-18 指出）。拷贝 payload 里那份同一来源的 icns。
        let iconSrc = root + "/mac/AppIcon.icns"
        let iconDst = resDir + "/AppIcon.icns"
        if fm.fileExists(atPath: iconSrc) {
            try? fm.removeItem(atPath: iconDst)
            try? fm.copyItem(atPath: iconSrc, toPath: iconDst)
        }

        let plist = """
        <?xml version="1.0" encoding="UTF-8"?>
        <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
        <plist version="1.0"><dict>
          <key>CFBundleName</key><string>知识中枢</string>
          <key>CFBundleDisplayName</key><string>知识中枢</string>
          <key>CFBundleIdentifier</key><string>trim.knowledgehub.app</string>
          <key>CFBundleExecutable</key><string>知识中枢</string>
          <key>CFBundlePackageType</key><string>APPL</string>
          <key>CFBundleIconFile</key><string>AppIcon</string>
          <key>CFBundleShortVersionString</key><string>\(KBBuild.version)</string>
          <key>CFBundleVersion</key><string>\(KBBuild.version)</string>
          <key>CFBundleDevelopmentRegion</key><string>zh_CN</string>
          <key>CFBundleLocalizations</key><array><string>zh_CN</string><string>en</string></array>
          <key>LSMinimumSystemVersion</key><string>13.0</string>
          <key>NSHighResolutionCapable</key><true/>
          <key>NSAppTransportSecurity</key><dict>
            <key>NSAllowsLocalNetworking</key><true/>
          </dict>
          <key>NSHumanReadableCopyright</key><string>\(Self.copyrightLineText())</string>
        </dict></plist>
        """
        guard (try? plist.write(toFile: KB.launcher + "/Contents/Info.plist", atomically: true, encoding: .utf8)) != nil else { return false }
        // 升级后不能留着旧版本的 .kb-release.json：否则 /api/version 的 commit 仍是旧值，
        // 自动更新还会把相同版本号误判成“同版本补发”，反复提示更新。
        guard Self.writeReleaseMarker(root: root) else { return false }
        return true
    }

    /// 本地安装包没有 .git；版本与提交号写在这里，供 /api/version 和更新检查读取。
    static func writeReleaseMarker(root: String) -> Bool {
        let marker: [String: Any] = [
            "version": KBBuild.version,
            "tag": "v\(KBBuild.version)",
            "commit": KBBuild.commit,
            "installed_at": Date().timeIntervalSince1970,
        ]
        guard JSONSerialization.isValidJSONObject(marker),
              let data = try? JSONSerialization.data(
                withJSONObject: marker, options: [.prettyPrinted, .sortedKeys]
              ) else { return false }
        return (try? data.write(
            to: URL(fileURLWithPath: root + "/.kb-release.json"), options: .atomic
        )) != nil
    }

    static let probePy = """
    import os, sys, json
    sys.path.insert(0, os.environ.get('KB_ROOT', '.'))
    import model_manager as mm
    d = mm.list_providers()
    row = None
    for p in d.get('providers', []):
        if p.get('apiKeySet'):
            row = p
            break
    out = {'configured': bool(row),
           'baseUrl': (row or {}).get('baseUrl', ''),
           'model': (((row or {}).get('models') or [''])[0])}
    print('KBJSON' + json.dumps(out, ensure_ascii=False))
    """

    // 只测不写：带上 baseUrl/apiKey 的 test_provider 是"临时参数"，不会落盘
    static let testPy = """
    import os, sys, json, re
    sys.path.insert(0, os.environ['KB_ROOT'])
    import model_manager as mm
    base = os.environ.get('KB_BASE', '').strip()
    key = os.environ.get('KB_KEY', '').strip()
    model = os.environ.get('KB_MODEL', '').strip()
    if base and not re.match(r'^https?://', base, re.I):
        base = 'https://' + base
    pid = ''
    for p in mm.list_providers().get('providers', []):
        if p.get('apiKeySet'):
            pid = p.get('id') or ''
            break
    payload = {'baseUrl': base, 'type': 'custom', 'model': model}
    if pid:
        payload['id'] = pid
    if key:
        payload['apiKey'] = key
    try:
        out = mm.test_provider(payload)
    except Exception as e:
        out = {'ok': False, 'connected': False, 'error': str(e)[:300]}
    print('KBJSON' + json.dumps(out, ensure_ascii=False))
    """

    // 只写不测：测试已经在上一步做过，这里只负责加密落盘
    static let savePy = """
    import os, sys, json, re
    sys.path.insert(0, os.environ['KB_ROOT'])
    import model_manager as mm
    base = os.environ.get('KB_BASE', '').strip()
    key = os.environ.get('KB_KEY', '').strip()
    model = os.environ.get('KB_MODEL', '').strip()
    if base and not re.match(r'^https?://', base, re.I):
        base = 'https://' + base
    host = base.split('://', 1)[-1].split('/')[0]
    pid = re.sub(r'[^a-z0-9_-]+', '-', host.lower()).strip('-') or 'custom'
    payload = {'id': pid, 'type': 'custom', 'name': host or '模型服务',
               'enabled': True, 'baseUrl': base}
    if model:
        payload['models'] = [model]
    if key:
        payload['apiKey'] = key
    try:
        mm.upsert(payload)
        # model_manager 第一次读配置会种一个空的 deepseek（没 Key），而 active_provider
        # 会挑第一个「模型名匹配」的启用服务商 —— 那个空壳会挡在前面，导致"配好了却报没配"。
        # 所以：把没 Key 的服务商关掉，并把「当前模型」指到刚配的这一个。
        d = mm.load()
        changed = False
        for pid2, p2 in d.get('providers', {}).items():
            if pid2 != pid and p2.get('enabled', True):
                if not (p2.get('apiKeyEnc') or p2.get('apiKey') or p2.get('apiKeyRef')):
                    p2['enabled'] = False
                    changed = True
        if changed:
            mm.save(d)
        if model:
            try:
                import config_manager as cm
                cm.set('ai.model', model)
            except Exception:
                pass
        out = {'ok': True, 'id': pid, 'model': model}
    except Exception as e:
        out = {'ok': False, 'error': str(e)[:300]}
    print('KBJSON' + json.dumps(out, ensure_ascii=False))
    """

    func copyToPasteboard(_ s: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(s, forType: .string)
        copied = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.6) { self.copied = false }
    }

    func onMain(_ b: @escaping () -> Void) { DispatchQueue.main.async(execute: b) }
}

enum RowState { case ok, todo, running, failed, locked }

// MARK: - 界面
struct ContentView: View {
    @StateObject var m = Model()
    @State private var showRawLog = true

    var body: some View {
        Group {
            if m.stage == .config { configView } else { installView }
        }
        .frame(width: 700, height: 720)
    }

    // 第 1~6 步：装
    private var installView: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            Divider()
            ScrollView {
                VStack(spacing: 7) {
                    ForEach(Array(m.rows.enumerated()), id: \.element.id) { i, row in
                        rowView(i, row)
                    }
                }
                .padding(.horizontal, 18).padding(.vertical, 12)
            }
            .frame(minHeight: 280)
            Divider()
            logArea
            Divider()
            footer
        }
        .onAppear { m.bootstrap() }
    }

    // 头部
    private var header: some View {
        VStack(alignment: .leading, spacing: 5) {
            Text("知识中枢 · 安装向导").font(.system(size: 19, weight: .semibold))
            Text(m.summary).font(.system(size: 12)).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 20).padding(.top, 18).padding(.bottom, 13)
    }

    // 一行
    @ViewBuilder
    private func rowView(_ i: Int, _ row: Row) -> some View {
        let st = m.state(of: i)
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 12) {
                Text("\(i + 1)")
                    .font(.system(size: 11, weight: .semibold, design: .monospaced))
                    .foregroundStyle(.tertiary).frame(width: 16)

                VStack(alignment: .leading, spacing: 2) {
                    Text(row.title).font(.system(size: 13, weight: .medium))
                    Text(row.detail).font(.system(size: 11))
                        .foregroundStyle(.secondary).lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 6)

                Text(row.size).font(.system(size: 10.5, design: .monospaced))
                    .foregroundStyle(.tertiary).frame(width: 76, alignment: .trailing)

                badge(st).frame(width: 52)

                actionButton(st, row).frame(width: 62)
            }
            .padding(.horizontal, 14).padding(.vertical, 10)
            .contentShape(Rectangle())

            if st == .failed, !row.advice.isEmpty {
                failurePanel(row)
            }
        }
        .background(RoundedRectangle(cornerRadius: 10).fill(bg(st)))
    }

    private func bg(_ st: RowState) -> Color {
        switch st {
        case .ok:      return Color.green.opacity(0.07)
        case .failed:  return Color.red.opacity(0.09)
        case .running: return Color.accentColor.opacity(0.13)
        case .todo:    return Color.orange.opacity(0.08)
        case .locked:  return Color.gray.opacity(0.06)
        }
    }

    @ViewBuilder
    private func badge(_ st: RowState) -> some View {
        switch st {
        case .ok:      Text("已就绪").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(.green)
        case .todo:    Text("待安装").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(.orange)
        case .failed:  Text("失败").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(.red)
        case .running: Text("安装中").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(Color.accentColor)
        case .locked:  Text("待解锁").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(.tertiary)
        }
    }

    @ViewBuilder
    private func actionButton(_ st: RowState, _ row: Row) -> some View {
        switch st {
        case .ok:
            // 第 1 行是「这台电脑的环境」，系统自带、没有安装动作，不该有按钮
            if row.step == nil {
                Text("—").font(.system(size: 11)).foregroundStyle(.tertiary)
            } else {
                Button(row.step == "app" ? "重建" : "重装") { act(row) }
                    .controlSize(.small).disabled(m.busy)
            }
        case .todo:
            Button("安装") { act(row) }
                .buttonStyle(.borderedProminent).controlSize(.small).disabled(m.busy)
        case .running:
            ProgressView().controlSize(.small)
        case .failed:
            Button("重试") { act(row) }
                .buttonStyle(.borderedProminent).controlSize(.small).disabled(m.busy)
        case .locked:
            Text("先完成上一步").font(.system(size: 9.5)).foregroundStyle(.tertiary)
        }
    }

    private func act(_ row: Row) {
        guard let step = row.step else { return }
        if step == "app" { m.installApp() } else { m.install(step: step) }
    }

    // 失败面板：原因 + 办法 + 手工命令
    @ViewBuilder
    private func failurePanel(_ row: Row) -> some View {
        VStack(alignment: .leading, spacing: 7) {
            Divider().padding(.horizontal, 14)
            VStack(alignment: .leading, spacing: 4) {
                Text("这一步没成功。按顺序试：").font(.system(size: 11, weight: .semibold))
                ForEach(Array(row.advice.enumerated()), id: \.offset) { _, a in
                    HStack(alignment: .top, spacing: 5) {
                        Text("·").font(.system(size: 11)).foregroundStyle(.secondary)
                        Text(a).font(.system(size: 11)).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            if !row.manual.isEmpty {
                HStack(spacing: 8) {
                    Text(row.manual)
                        .font(.system(size: 10, design: .monospaced))
                        .lineLimit(1).truncationMode(.middle)
                        .padding(5)
                        .background(RoundedRectangle(cornerRadius: 5).fill(Color.black.opacity(0.30)))
                    Button(m.copied ? "已复制" : "复制命令") { m.copyToPasteboard(row.manual) }
                        .controlSize(.small)
                    Text("粘进「终端」回车，装完点上面的「重试」")
                        .font(.system(size: 10)).foregroundStyle(.tertiary)
                }
            }
            HStack(spacing: 8) {
                Button("打开安装日志") { NSWorkspace.shared.open(URL(fileURLWithPath: KB.logFile)) }
                    .controlSize(.small)
                Spacer()
            }
        }
        .padding(.horizontal, 16).padding(.bottom, 11)
    }

    // 输出
    private var logArea: some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack {
                Text("安装过程").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(.secondary)
                Spacer()
                Button(showRawLog ? "收起" : "展开") { showRawLog.toggle() }
                    .buttonStyle(.plain).font(.system(size: 10.5)).foregroundStyle(.secondary)
            }
            if showRawLog {
                ScrollViewReader { proxy in
                    ScrollView {
                        Text(m.log.text.isEmpty ? "（还没有输出）" : m.log.text)
                            .font(.system(size: 10, design: .monospaced))
                            .foregroundStyle(m.log.text.isEmpty ? .tertiary : .primary)
                            .textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .id("tail")
                    }
                    .frame(height: 116)
                    .padding(7)
                    .background(RoundedRectangle(cornerRadius: 7).fill(Color.black.opacity(0.30)))
                    .onChange(of: m.log.text) { _ in
                        proxy.scrollTo("tail", anchor: .bottom)
                    }
                }
            }
        }
        .padding(.horizontal, 20).padding(.vertical, 10)
    }

    // 底部
    private var footer: some View {
        VStack(spacing: 9) {
            if m.showPermHelp { permHelp }
            HStack(spacing: 9) {
                Button("重新检测") { m.probe() }.disabled(m.busy)
                if m.busy {
                    Button("中断") { m.cancelCurrent() }.controlSize(.small)
                }
                Spacer()
                Button("安装遇到问题？") { m.showPermHelp.toggle() }
                    .buttonStyle(.plain).font(.system(size: 11)).foregroundStyle(.secondary)
                if m.launchable {
                    Button {
                        m.openConfig()
                    } label: { Text("下一步：配置").frame(width: 96) }
                        .buttonStyle(.borderedProminent)
                } else {
                    Button {
                        m.installAll()
                    } label: { Text("一键全部安装").frame(width: 96) }
                        .buttonStyle(.borderedProminent).disabled(m.busy)
                }
            }
            copyrightLine
        }
        .padding(.horizontal, 20).padding(.top, 10).padding(.bottom, 13)
    }

    // 版权 / 作者 / 微信（2026-12-13 用户：「这个下面要带点版权信息……作者微信号」）
    // 名字与微信号只认 config.py，由 build.sh 生成 KBBuild，不在代码里另抄一份。
    private var copyrightLine: some View {
        HStack(spacing: 8) {
            Text("© \(KBBuild.year) \(KBBuild.owner) · 知识中枢 v\(KBBuild.version)")
            Spacer(minLength: 8)
            // 微信默认为空（开源版不留联系方式），空着就别在底栏留一个「微信 」。
            if !KBBuild.wechat.isEmpty {
                Text("微信 \(KBBuild.wechat)")
            }
        }
        .font(.system(size: 10))
        .foregroundStyle(.secondary)
        .textSelection(.enabled)
    }

    // MARK: 第 7 步界面 · 第一次配置
    private var configView: some View {
        VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: 5) {
                Text("知识中枢 · 第一次配置").font(.system(size: 19, weight: .semibold))
                Text(m.legacyInstall
                     ? "检测到旧版知识中枢的目录配置。现有数据和目录保持原样；本机可继续使用，不会在升级时偷偷搬走或改写。"
                     : (m.storageSaved
                        ? "知识存储目录已经保存。它是知识中枢全部资料的根目录：原件、整理结果、外部采集、对话、索引、配置、导出和日志都在里面。"
                        : "程序装好了。第一步先选知识存储目录——它比配置模型更重要：以后你上传、采集、同步、整理出来的所有资料都保存到这个根目录里，方便查找和整盘备份。保存目录后才显示模型配置。"))
                    .font(.system(size: 12)).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 20).padding(.top, 18).padding(.bottom, 13)

            Divider()
            ScrollView {
                VStack(spacing: 12) {
                    if m.legacyInstall { legacyStorageCard } else { storageCard }
                    if m.legacyInstall || m.storageSaved { modelCard }
                    if (m.legacyInstall || m.storageSaved) && (m.configured || m.savedOK) {
                        workbuddyCard
                    }
                    if m.legacyInstall { folderCard }
                }
                .padding(.horizontal, 18).padding(.vertical, 14)
            }
            if !m.cfgDiag.isEmpty {
                Divider()
                logArea
            }
            Divider()
            configFooter
        }
    }

    private func field<C: View>(_ label: String, @ViewBuilder _ content: () -> C) -> some View {
        HStack(alignment: .center, spacing: 10) {
            Text(label).font(.system(size: 11.5))
                .foregroundStyle(.secondary)
                .frame(width: 116, alignment: .trailing)
            content()
        }
    }

    private var legacyStorageCard: some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack(spacing: 8) {
                Text("知识存储目录（旧版数据尚未迁移）").font(.system(size: 13, weight: .semibold))
                Spacer()
                Text("旧版安装").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(.orange)
            }
            Text("检测到这台机器已有旧版知识中枢的目录配置。可以继续使用旧位置，也可以现在选择新的知识存储根目录：会把旧数据只复制、不删除，逐文件校验通过后才切换。压缩包、程序文件、INI 等知识中枢不认识的格式不会复制。")
                .font(.system(size: 10.5)).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 8) {
                TextField("选择新的知识存储根目录（完整路径）", text: $m.storageRoot)
                    .textFieldStyle(.roundedBorder)
                    .disabled(m.cfgBusy)
                Button("选择文件夹…") { m.chooseStorageRoot() }
                    .disabled(m.cfgBusy)
            }
            HStack(spacing: 10) {
                Button {
                    m.migrateStorageRoot()
                } label: {
                    Text("复制迁移旧数据").frame(minWidth: 120)
                }
                .buttonStyle(.borderedProminent)
                .disabled(m.cfgBusy || m.storageRoot.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                Text("迁移前请先退出正在运行的知识中枢；旧目录保留不删。")
                    .font(.system(size: 10)).foregroundStyle(.tertiary)
            }
            if !m.storageMsg.isEmpty {
                Text(m.storageMsg).font(.system(size: 11))
                    .foregroundStyle(m.storageOK ? Color.green : Color.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 9).fill(Color.orange.opacity(0.10)))
    }

    private var storageCard: some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack(spacing: 8) {
                Text("① 知识存储目录（最重要）").font(.system(size: 13, weight: .semibold))
                Spacer()
                if m.storageSaved && m.storageOK {
                    Text("已保存").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(.green)
                } else if !m.storageRoot.isEmpty {
                    Text("待保存").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(.orange)
                }
            }
            Text("请为知识中枢选一个长期使用、方便备份的可写文件夹。这个目录就是全部资料的「知识存储根目录」：原件、整理结果、外部采集、对话、索引、配置、导出和日志都会保存进去，不再散落在程序目录或临时位置。未保存这个目录，不能继续配模型或启动。")
                .font(.system(size: 10.5)).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: 8) {
                TextField("选择或填写知识存储目录的完整路径", text: $m.storageRoot)
                    .textFieldStyle(.roundedBorder)
                    .disabled(m.storageSaved || m.cfgBusy)
                Button("选择文件夹…") { m.chooseStorageRoot() }
                    .disabled(m.storageSaved || m.cfgBusy)
            }
            if !m.storageMsg.isEmpty {
                Text(m.storageMsg)
                    .font(.system(size: 11))
                    .foregroundStyle(m.storageOK ? Color.green : Color.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !m.storageSaved {
                HStack(spacing: 10) {
                    Button {
                        m.saveStorageRoot()
                    } label: {
                        Text("保存这个目录").frame(minWidth: 110)
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(m.cfgBusy || m.storageRoot.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    Text("保存后才会显示模型配置。目录不存在时会新建；已有其他内容不会被删除。")
                        .font(.system(size: 10)).foregroundStyle(.tertiary)
                }
            } else {
                Text("旧位置的数据不会被自动移动或删除。需要迁移旧资料时请使用迁移功能（只复制、保留旧件）。")
                    .font(.system(size: 10)).foregroundStyle(.tertiary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 9).fill(Color.orange.opacity(0.10)))
    }

    private var modelCard: some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack(spacing: 8) {
                Text(m.legacyInstall ? "① 模型服务" : "② 模型服务").font(.system(size: 13, weight: .semibold))
                Spacer()
                if m.configured {
                    Text("已配置，可直接用").font(.system(size: 10.5, weight: .semibold))
                        .foregroundStyle(.green)
                }
            }
            Text("DeepSeek、通义、Kimi、智谱、OpenAI、本地 Ollama……只要服务商给的是 OpenAI 兼容接口，把地址和 Key 填进来就行。")
                .font(.system(size: 10.5)).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)

            field("接口地址") {
                HStack(spacing: 6) {
                    TextField("https://api.deepseek.com", text: $m.endpoint)
                        .textFieldStyle(.roundedBorder)
                    Menu("常见地址") {
                        ForEach(Model.quickEndpoints, id: \.url) { p in
                            Button(p.name) {
                                m.endpoint = p.url
                                m.cfgMsg = ""; m.cfgDetail = ""
                            }
                        }
                    }
                    .controlSize(.small)
                    .frame(width: 84)
                }
            }

            field("API Key") {
                SecureField(m.configured ? "已保存（留空表示不修改）" : "粘贴服务商给你的 Key", text: $m.apiKey)
                    .textFieldStyle(.roundedBorder)
            }

            field("模型名") {
                TextField("留空则自动用服务商返回的第一个模型", text: $m.modelName)
                    .textFieldStyle(.roundedBorder)
            }

            HStack(alignment: .top, spacing: 10) {
                Button {
                    m.testConnection()
                } label: {
                    Text(m.cfgBusy ? "测试中…" : "测试连接")
                        .frame(width: 86)
                }
                .buttonStyle(.bordered)
                .disabled(m.cfgBusy)

                Button {
                    m.saveConfig()
                } label: {
                    Text("保存").frame(width: 56)
                }
                .buttonStyle(.borderedProminent)
                .disabled(!m.canSave)

                VStack(alignment: .leading, spacing: 3) {
                    let stale = m.testPassed && m.testedSig != m.currentSig
                    Text(stale
                         ? "参数改过了，请重新点「测试连接」；不然存下去的会是没测过的配置。"
                         : (m.cfgMsg.isEmpty
                            ? "先点「测试连接」——它会真的请求一次这个地址，通过了「保存」才亮。"
                            : m.cfgMsg))
                        .font(.system(size: 11))
                        .foregroundStyle(m.cfgOK && !stale ? Color.green : Color.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                    if !m.cfgDetail.isEmpty {
                        Text(m.cfgDetail)
                            .font(.system(size: 10.5)).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            Text("Key 加密存在本机（文件权限 0600），界面上不再回显，也不写进日志。")
                .font(.system(size: 10)).foregroundStyle(.tertiary)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 9).fill(Color.gray.opacity(0.07)))
    }

    private var workbuddyCard: some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack(spacing: 8) {
                Text("③ WorkBuddy（本机，可选但建议选）").font(.system(size: 13, weight: .semibold))
                Spacer()
                if m.wbSaved {
                    Text("已确认").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(.green)
                } else if !m.wbCandidates.isEmpty {
                    Text("待选择").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(.orange)
                }
            }
            Text("WorkBuddy 的普通本地任务和生成文件只在这台电脑，云端只保存“云电脑（BETA）”任务与记忆，不是整份聊天云备份。这里只读选中的本机版本/目录，不接云端 API。勾选后同步；也可一个都不选（暂不同步）。")
                .font(.system(size: 10.5)).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            if m.wbCandidates.isEmpty {
                Text("这台电脑目前没有检测到 WorkBuddy 本机会话目录（老版通常是 ~/.workbuddy，新版 WorkBuddy AI 是 ~/.workbuddy-ai）。安装后打开过 WorkBuddy，可再到「系统设置 → 对话记录」里选择。")
                    .font(.system(size: 10.5)).foregroundStyle(.tertiary)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                VStack(alignment: .leading, spacing: 7) {
                    ForEach(m.wbCandidates) { c in
                        Toggle(isOn: Binding(
                            get: { m.wbSelected.contains(c.path) },
                            set: { v in
                                if v { m.wbSelected.insert(c.path) } else { m.wbSelected.remove(c.path) }
                            }
                        )) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(c.name).font(.system(size: 11.5, weight: .medium))
                                Text(c.path).font(.system(size: 10.5, design: .monospaced))
                                    .foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
                                Text(c.ready ? "本机会话文件 \(c.files) 个" : "还没有发现 projects 会话目录")
                                    .font(.system(size: 10)).foregroundStyle(.tertiary)
                            }
                        }
                        .toggleStyle(.checkbox)
                    }
                }
                HStack(spacing: 10) {
                    Button("重新检测") { m.loadWorkbuddySources() }
                        .controlSize(.small)
                    Button("保存 WorkBuddy 选择") { m.saveWorkbuddySelection() }
                        .buttonStyle(.borderedProminent)
                        .disabled(m.cfgBusy)
                    Text("不勾选 = 暂不同步")
                        .font(.system(size: 10)).foregroundStyle(.tertiary)
                }
            }
            if !m.wbMsg.isEmpty {
                Text(m.wbMsg).font(.system(size: 11)).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 9).fill(Color.gray.opacity(0.07)))
    }

    private var folderCard: some View {
        let roots = m.pendingRoots
        return VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Text("② 原文件目录（你自己的文档放这里）").font(.system(size: 13, weight: .semibold))
                Spacer()
                if m.folderSaved && m.pendingRoots == m.savedRoots {
                    Text("已保存").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(.green)
                } else if !m.pendingRoots.isEmpty {
                    Text("待保存").font(.system(size: 10.5, weight: .semibold)).foregroundStyle(.orange)
                }
            }
            Text("把文档整理好放在这些文件夹里——可以加多个（点「＋ 添加目录」）。知识中枢只读取、只提取，不改名、不删除、不搬走；以后新放进来的文件也会被提取。")
                .font(.system(size: 10.5)).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)

            VStack(spacing: 6) {
                if roots.isEmpty {
                    Text("还没有选目录。")
                        .font(.system(size: 11)).foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.vertical, 8)
                }
                ForEach(Array(roots.enumerated()), id: \.element) { idx, path in
                    HStack(spacing: 8) {
                        Text(idx == 0 ? "主目录" : "只读")
                            .font(.system(size: 10, weight: .semibold))
                            .foregroundStyle(idx == 0 ? Color.white : Color.secondary)
                            .padding(.horizontal, 7).padding(.vertical, 2)
                            .background(RoundedRectangle(cornerRadius: 5)
                                .fill(idx == 0 ? Color.accentColor : Color.black.opacity(0.10)))
                        Text(path)
                            .font(.system(size: 11.5, design: .monospaced))
                            .lineLimit(1).truncationMode(.middle)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .textSelection(.enabled)
                        Button {
                            m.removeRoot(path)
                        } label: {
                            Image(systemName: "minus.circle.fill")
                                .font(.system(size: 14))
                                .foregroundStyle(Color.secondary)
                        }
                        .buttonStyle(.plain)
                        .help(idx == 0 && roots.count > 1 ? "移除后，下一个目录成为主目录" : "从清单里移除")
                    }
                    .padding(.vertical, 6).padding(.horizontal, 8)
                    .background(RoundedRectangle(cornerRadius: 6).fill(Color.black.opacity(0.06)))
                }
            }

            HStack(spacing: 10) {
                Button {
                    m.chooseDataRoot()
                } label: {
                    Label("添加目录…", systemImage: "plus")
                        .frame(minWidth: 108)
                }
                .controlSize(.large)
                Button {
                    m.saveDataRoot()
                } label: {
                    Text("保存").frame(minWidth: 84)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(!m.canSaveFolder)
                Spacer()
                Text("第一个是主目录（网页上传的新文档进这里）；其余是只读来源")
                    .font(.system(size: 10)).foregroundStyle(.tertiary)
            }

            if !m.folderMsg.isEmpty {
                Text(m.folderMsg)
                    .font(.system(size: 10.5))
                    .foregroundStyle(m.folderOK ? Color.green : Color.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Text("索引和检索数据不放在这些文件夹里，它们在程序自己的目录：\(KB.support)/data —— 所以你的文件夹里只有你自己的文档。")
                .font(.system(size: 10)).foregroundStyle(.tertiary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 9).fill(Color.gray.opacity(0.07)))
    }

    private var configFooter: some View {
        VStack(spacing: 9) {
            HStack(spacing: 9) {
                Button("返回清单") { m.stage = .install }.disabled(m.cfgBusy)
                Button("重新检测") { m.openConfig() }.disabled(m.cfgBusy)
                Spacer()
                Button {
                    m.launchApp()
                } label: { Text("启动知识中枢").frame(width: 96) }
                    .buttonStyle(.borderedProminent)
                    .disabled(m.cfgBusy || m.needsStorageRoot)
            }
            copyrightLine
        }
        .padding(.horizontal, 20).padding(.top, 10).padding(.bottom, 13)
    }


    // 权限 / 打不开 —— 用户不该自己去翻设置
    private var permHelp: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("关于「权限」和「打不开」")
                .font(.system(size: 11.5, weight: .semibold))
            Text("安装本身不需要你改任何系统设置：全部写在你自己家目录，服务只听 127.0.0.1，不装系统级服务、不弹防火墙。")
                .font(.system(size: 10.5)).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Text("唯一会拦的是——安装包没做苹果签名，第一次双击可能提示「无法验证开发者」。点下面这个按钮直接到那个设置页，往下滚到「安全性」，点「仍要打开」即可。")
                .font(.system(size: 10.5)).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 8) {
                Button("打开「隐私与安全性」") { SettingsPane.open(SettingsPane.privacy) }
                    .controlSize(.small)
                Button("文字识别的文件夹访问") { SettingsPane.open(SettingsPane.filesAndFolders) }
                    .controlSize(.small)
            }
            Text("另外：装完后生成的「知识中枢.app」是本机生成的，不带隔离标记，以后双击直接开，不会再拦。")
                .font(.system(size: 10)).foregroundStyle(.tertiary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(11)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 9).fill(Color.blue.opacity(0.09)))
    }
}

// MARK: - 入口
@main
struct InstallerApp: App {
    init() {
        DispatchQueue.main.async {
            NSApp.setActivationPolicy(.regular)
            NSApp.activate(ignoringOtherApps: true)
        }
    }
    var body: some Scene {
        Window("知识中枢 安装器", id: "main") {
            ContentView()
        }
        .windowResizability(.contentSize)
    }
}

extension ProcessInfo {
    var machineHardwareName: String {
        var sysinfo = utsname()
        uname(&sysinfo)
        let m = withUnsafePointer(to: &sysinfo.machine) {
            $0.withMemoryRebound(to: CChar.self, capacity: 1) { String(cString: $0) }
        }
        return m
    }
}
