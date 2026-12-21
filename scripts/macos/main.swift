// A user-installed launcher. The local workspace, never the Dock, owns its URL.
import AppKit
import Darwin

final class Launcher: NSObject, NSApplicationDelegate {
    private var workspace: Process?
    private var reopening: Process?
    private var closing = false
    private var lastRequest = Date.distantPast

    func applicationDidFinishLaunching(_ notification: Notification) {
        let menu = NSMenu()
        let item = menu.addItem(withTitle: "Aida", action: nil, keyEquivalent: "")
        let options = NSMenu(title: "Aida")
        options.addItem(withTitle: "Open Aida", action: #selector(showWorkspace), keyEquivalent: "o").target = self
        options.addItem(.separator())
        options.addItem(withTitle: "Quit Aida", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        item.submenu = options
        NSApp.mainMenu = menu
        showWorkspace()
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showWorkspace()
        return false
    }

    @objc private func showWorkspace() {
        guard !closing, Date().timeIntervalSince(lastRequest) > 1.5, reopening == nil else { return }
        lastRequest = Date()
        guard let path = Bundle.main.object(forInfoDictionaryKey: "AidaRoot") as? String,
              let watchdog = Bundle.main.path(forResource: "aida_watchdog", ofType: "py") else {
            alert("Reinstall the Dock app from the Aida folder with bash run.sh dock.")
            NSApp.terminate(nil)
            return
        }
        let first = workspace == nil
        let root = URL(fileURLWithPath: path, isDirectory: true)
        let child = Process()
        child.currentDirectoryURL = root
        child.executableURL = root.appendingPathComponent(".venv/bin/python")
        // A reopen must never become a second server during a crash or restart.
        child.arguments = first ? ["-B", watchdog, "--dock"] :
            ["-B", "-c", "import local_ui as ui; ui.reopen(ui.launch_directory())"]
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/Applications/Ollama.app/Contents/Resources:/usr/bin:/bin:/usr/sbin:/sbin"
        env["OLLAMA_HOST"] = "127.0.0.1:11434"
        env["OLLAMA_MAX_LOADED_MODELS"] = "2"
        env["OLLAMA_KEEP_ALIVE"] = "30m"
        for key in ["SEEDLING_DB_PATH", "AIDA_NO_BROWSER", "PYTHONPATH", "PYTHONHOME", "BROWSER"] {
            env[key] = nil
        }
        if let office = Bundle.main.object(forInfoDictionaryKey: "AidaOffice") as? String {
            env["AIDA_SOFFICE"] = office
        }
        child.environment = env
        child.standardInput = FileHandle.nullDevice
        child.standardOutput = FileHandle.nullDevice
        child.standardError = FileHandle.nullDevice
        child.terminationHandler = { process in
            DispatchQueue.main.async {
                if first { self.workspace = nil } else { self.reopening = nil }
                if self.closing {
                    if first { NSApp.reply(toApplicationShouldTerminate: true) }
                    return
                }
                if process.terminationStatus != 0 {
                    self.alert(first
                        ? "Aida stopped. Close any terminal chat using this profile. Run bash run.sh web in the Aida folder for details."
                        : "Aida is still starting or recovering. Try opening it again in a moment.")
                }
                if first { NSApp.terminate(nil) }
            }
        }
        do {
            try child.run()
            if first { workspace = child } else { reopening = child }
        } catch {
            alert("Check the installation in \(path). If it moved, run bash run.sh dock in its new folder.")
            if first { NSApp.terminate(nil) }
        }
    }

    private func alert(_ message: String) {
        NSApp.activate(ignoringOtherApps: true)
        let dialog = NSAlert()
        dialog.messageText = "Aida"
        dialog.informativeText = message
        dialog.runModal()
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        closing = true
        if let child = workspace, child.isRunning {
            child.terminate()
            return .terminateLater
        }
        return .terminateNow
    }
}

umask(0o077)
let app = NSApplication.shared
let launcher = Launcher()
app.delegate = launcher
app.setActivationPolicy(.regular)
app.run()
