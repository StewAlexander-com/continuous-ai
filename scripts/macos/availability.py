"""Opt-in login and closed-lid helpers for the installed Aida Dock app."""
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
import time

from scripts.macos.install import BUNDLE_ID, ROOT

LAUNCHCTL = "/bin/launchctl"


def configure(feature, enabled, home):
    app = home / "Applications/Aida.app"
    folder = home / "Library/Application Support/Aida Launcher/Closed Lid"
    binary = folder / "AidaLid"
    pause = folder / "Paused"
    lid = feature == "lid"
    label = BUNDLE_ID.removesuffix(".launcher") + ("-closed-lid" if lid else "-at-login")
    path = home / "Library/LaunchAgents" / (label + ".plist")
    job = dict(Label=label, RunAtLoad=True, LimitLoadToSessionType="Aqua",
               ProgramArguments=[str(binary)] if lid else ["/usr/bin/open", "-g", str(app)])
    if lid:
        job.update(KeepAlive=True, ThrottleInterval=5, ProcessType="Background")
    if path.is_symlink() or (path.exists() and plistlib.loads(path.read_bytes()) != job):
        raise ValueError(f"Existing launch agent differs. Left {path} untouched.")
    domain = f"gui/{os.getuid()}"
    service = f"{domain}/{label}"
    if not enabled:
        if not path.exists():
            print("Already disabled.")
            return
        if lid and folder.is_dir():
            pause.touch()
            for _ in range(24):
                if not (folder / ".active").exists():
                    break
                time.sleep(.25)
            else:
                raise ValueError("Could not confirm release. Keep the lid open and check Status.txt.")
        if subprocess.run([LAUNCHCTL, "print", service], capture_output=True).returncode == 0:
            subprocess.run([LAUNCHCTL, "bootout", service], check=True)
        path.unlink()
        print("Disabled", feature)
        return

    info = app / "Contents/Info.plist"
    if not info.is_file():
        raise ValueError("Install the Aida Dock app first with bash run.sh dock.")
    bundle = plistlib.loads(info.read_bytes())
    if bundle.get("CFBundleIdentifier") != BUNDLE_ID or bundle.get("AidaRoot") != str(ROOT):
        raise ValueError("The Dock app must point to this installation.")
    if path.exists():
        print("Already configured. To reinstall, turn this option off first.")
        return
    if lid:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if (folder / ".active").exists():
            raise ValueError("An existing lid helper is active. Disable it before continuing.")
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            build = Path(tmp) / "AidaLid"
            subprocess.run(["/usr/bin/swiftc", "-O", Path(__file__).with_name("AidaLid.swift"),
                            "-o", build], check=True)
            subprocess.run([build, "--test"], check=True)
            build.replace(binary)
        pause.unlink(missing_ok=True)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("xb") as stream:
        plistlib.dump(job, stream)
    if lid:
        try:
            subprocess.run([LAUNCHCTL, "bootstrap", domain, path], check=True)
        except (OSError, subprocess.CalledProcessError):
            path.unlink()
            raise
        print("Enabled AC-only closed-lid mode. Lock before closing. Unplug before packing.")
        print("Check", folder / "Status.txt")
    else:
        print("Aida will open at your next Mac login.")
