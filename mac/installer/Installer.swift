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

    let log = LogStore()
    private var runner: CommandRunner?

    let stepOrder = ["python", "venv", "deps", "model", "app"]

    // ---------- 启动 ----------
    func bootstrap() {
        busy = true
        if FileManager.default.fileExists(atPath: KB.installSH) {
            finishBootstrap()
            return
        }
        guard let payload = Bundle.main.resourceURL?.appendingPathComponent("payload").path,
              FileManager.default.fileExists(atPath: payload) else {
            summary = "安装包里的程序文件不见了，请重新下载安装包。"
            busy = false
            return
        }
        DispatchQueue.global().async {
            try? FileManager.default.createDirectory(atPath: KB.support, withIntermediateDirectories: true)
            let r = CommandRunner()
            let code = r.run("/usr/bin/ditto", [payload, KB.support], cwd: nil) { _ in }
            DispatchQueue.main.async {
                if code != 0 {
                    self.summary = "展开程序文件失败（ditto 退出码 \(code)）。"
                    self.busy = false
                } else {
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

        newRows.append(Row(id: "deps", title: "Python 依赖（13 个）", size: "235 MB",
                           ok: depsOK,
                           detail: depsOK ? "13 个依赖都能正常导入"
                                          : (missing.isEmpty ? "未安装" : "缺：" + missing.joined(separator: ", ")),
                           step: "deps",
                           advice: ["换源：镜像不可达时安装器会自动换下一个",
                                    "关掉代理再试（代理会打断 pip 的 TLS）",
                                    "磁盘至少留 1.5 GB（装完约 865 MB）"],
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
            ? "全部就绪。点右下角「启动知识中枢」就能用。"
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

            let macosDir = KB.launcher + "/Contents/MacOS"
            do {
                try fm.createDirectory(atPath: macosDir, withIntermediateDirectories: true)
            } catch {
                self.onMain { self.log.feed("建应用目录失败：\(error.localizedDescription)\n") }
                okAll = false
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
              <key>CFBundleShortVersionString</key><string>0.0.51</string>
              <key>CFBundleVersion</key><string>51</string>
              <key>LSMinimumSystemVersion</key><string>13.0</string>
              <key>NSHighResolutionCapable</key><true/>
            </dict></plist>
            """
            try? plist.write(toFile: KB.launcher + "/Contents/Info.plist", atomically: true, encoding: .utf8)

            let script = """
            #!/bin/bash
            # 由安装器生成。作用：起服务 → 等健康 → 打开浏览器。
            # 这个 .app 是本机生成的，不带隔离标记，所以双击不会被 Gatekeeper 拦。
            SUP="$HOME/Library/Application Support/知识中枢"
            if [ ! -x "$SUP/mac/kbctl" ]; then
              osascript -e 'display dialog "找不到知识中枢的程序目录，请重新运行安装器。" buttons {"好"} default button 1 with icon stop'
              exit 1
            fi
            cd "$SUP" || exit 1
            mkdir -p "$SUP/logs"
            "$SUP/mac/kbctl" start >> "$SUP/logs/启动.log" 2>&1
            for i in $(seq 1 60); do
              if curl -fsS --max-time 1 "http://127.0.0.1:8765/health" >/dev/null 2>&1; then
                open "http://127.0.0.1:8765/"
                exit 0
              fi
              sleep 1
            done
            osascript -e "display dialog \\"知识中枢没能启动。日志在：$SUP/logs/app.log\\" buttons {\\"好\\"} default button 1 with icon caution"
            exit 1
            """
            try? script.write(toFile: macosDir + "/知识中枢", atomically: true, encoding: .utf8)
            try? fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: macosDir + "/知识中枢")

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
            .frame(minHeight: 300)
            Divider()
            logArea
            Divider()
            footer
        }
        .frame(width: 700, height: 740)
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
                    .frame(height: 132)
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
                        m.launchApp()
                    } label: { Text("启动知识中枢").frame(width: 96) }
                        .buttonStyle(.borderedProminent)
                } else {
                    Button {
                        m.installAll()
                    } label: { Text("一键全部安装").frame(width: 96) }
                        .buttonStyle(.borderedProminent).disabled(m.busy)
                }
            }
        }
        .padding(.horizontal, 20).padding(.top, 10).padding(.bottom, 16)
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
