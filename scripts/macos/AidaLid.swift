import AppKit
import IOKit
import IOKit.ps
import IOKit.pwr_mgt

let base = FileManager.default.homeDirectoryForCurrentUser
let folder = base.appendingPathComponent("Library/Application Support/Aida Launcher/Closed Lid")
let marker = folder.appendingPathComponent(".active")
let pause = folder.appendingPathComponent("Paused")
let status = folder.appendingPathComponent("Status.txt")
let appPath = base.appendingPathComponent("Applications/Aida.app").standardizedFileURL.path
let files = FileManager.default

func onAC() -> Bool {
    guard let list = IOPSCopyPowerSourcesInfo()?.takeRetainedValue(),
          let type = IOPSGetProvidingPowerSourceType(list)?.takeUnretainedValue() else { return false }
    return (type as String) == "AC Power"
}
func running() -> Bool {
    NSWorkspace.shared.runningApplications
        .contains { !$0.isTerminated && $0.bundleURL?.standardizedFileURL.path == appPath }
}
func externalScreen() -> Bool {
    var list = [CGDirectDisplayID](repeating:0, count:32)
    var n: UInt32 = 0
    guard CGGetOnlineDisplayList(32,&list,&n) == .success else { return false }
    return list.prefix(Int(n)).contains { CGDisplayIsBuiltin($0) == 0 }
}
func policy(ac: Bool, aida: Bool, paused: Bool, thermal: ProcessInfo.ThermalState) -> String? {
    if paused { return "Paused" }
    if !ac { return "Battery power or no AC reading" }
    if !aida { return "Aida is closed" }
    if thermal == .critical { return "Critical thermal state" }
    return nil
}
func check() -> String? {
    policy(ac:onAC(), aida:running(), paused:files.fileExists(atPath:pause.path),
           thermal:ProcessInfo.processInfo.thermalState)
}

// macOS SDK IOPMLibDefs.h, kPMSetClamshellSleepState. A transient lid
// policy, separate from pmset's persistent SleepDisabled preference.
func holdLid(_ hold: Bool) -> Bool {
    let root = IOServiceGetMatchingService(kIOMainPortDefault, IOServiceMatching("IOPMrootDomain"))
    guard root != 0 else { return false }
    defer { IOObjectRelease(root) }
    var port: io_connect_t = 0
    guard IOServiceOpen(root, mach_task_self_, 0, &port) == KERN_SUCCESS else { return false }
    defer { IOServiceClose(port) }
    var value: UInt64 = hold ? 1 : 0
    return IOConnectCallScalarMethod(port, 12, &value, 1, nil, nil) == KERN_SUCCESS
}

var last = ""
func report(_ message: String) {
    if last == message { return }
    last = message
    try? ("\(Date())  \(message)\n").write(to:status, atomically:true, encoding:.utf8)
}
var idle: IOPMAssertionID = 0
// A lid override can outlive a process crash. launchd restarts this helper
// and the marker makes an outstanding override recoverable after a crash.
var held = files.fileExists(atPath:marker.path)
func release(_ reason: String) {
    if idle != 0 {
        IOPMAssertionRelease(idle)
        idle = 0
    }
    if held {
        // Leave Apple's own external-display mode alone on AC.
        if !(onAC() && externalScreen()) && !holdLid(false) {
            report("Could not restore lid policy. Retrying.")
            return
        }
        held = false
        try? files.removeItem(at:marker)
    }
    report("Normal sleep · " + reason)
}
func update() {
    if let reason = check() { release(reason); return }
    if idle == 0 {
        let result = IOPMAssertionCreateWithName(kIOPMAssertionTypePreventUserIdleSystemSleep as CFString,
                       IOPMAssertionLevel(kIOPMAssertionLevelOn),
                       "Aida · iPhone access while plugged in" as CFString, &idle)
        guard result == kIOReturnSuccess else { release("Idle assertion unavailable"); return }
    }
    if !held {
        guard files.createFile(atPath:marker.path, contents:Data()) else {
            release("Cannot record restore state"); return
        }
        held = true
    }
    // Power transitions and wakes can reset this flag. Never hold on battery.
    guard onAC(), holdLid(true) else { release("Lid override unavailable"); return }
    report("Active · Aida running on AC · display sleep allowed")
}

if CommandLine.arguments.contains("--test") {
    for ac in [false,true] {
        for app in [false,true] {
            for paused in [false,true] {
                for heat in [ProcessInfo.ThermalState.nominal, .critical] {
                    let allowed = policy(ac:ac,aida:app,paused:paused,thermal:heat) == nil
                    precondition(allowed == (ac && app && !paused && heat != .critical))
                }
            }
        }
    }
    print("16 power policy cases passed.")
    exit(0)
}

let signals = [SIGTERM,SIGINT,SIGHUP].map { sig -> DispatchSourceSignal in
    signal(sig,SIG_IGN)
    let source = DispatchSource.makeSignalSource(signal:sig,queue:.main)
    source.setEventHandler { release("Helper stopped"); exit(0) }
    source.resume()
    return source
}
let powerEvents = IOPSNotificationCreateRunLoopSource({ _ in update() },nil)?.takeRetainedValue()
if let powerEvents { CFRunLoopAddSource(CFRunLoopGetMain(),powerEvents,.commonModes) }
let center = NSWorkspace.shared.notificationCenter
let observers = [NSWorkspace.didLaunchApplicationNotification,NSWorkspace.didTerminateApplicationNotification,
                 NSWorkspace.didWakeNotification].map { name in
    center.addObserver(forName:name,object:nil,queue:.main) { _ in update() }
}
let timer = Timer.scheduledTimer(withTimeInterval:3,repeats:true) { _ in update() }
timer.tolerance = 0.25
update()
RunLoop.main.run()
