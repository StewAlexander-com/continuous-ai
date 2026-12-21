"""Build the personal Dock app locally, retaining the user's other Dock items."""
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile

BUNDLE_VERSION = "4"
BUNDLE_ID = "com.stewalexander.aida.launcher"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def run(*command):
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)


def build(stage, root):
    app = stage / "Aida.app"
    contents = app / "Contents"
    resources = contents / "Resources"
    resources.mkdir(parents=True)
    (contents / "MacOS").mkdir()
    info = dict(CFBundleIdentifier=BUNDLE_ID, CFBundleName="Aida", CFBundleDisplayName="Aida",
                CFBundleExecutable="Aida", CFBundleIconFile="Aida.icns", CFBundlePackageType="APPL",
                CFBundleVersion=BUNDLE_VERSION, CFBundleShortVersionString="1.2", LSMinimumSystemVersion="14.0",
                LSMultipleInstancesProhibited=True, NSHighResolutionCapable=True, AidaRoot=str(root))
    office = os.environ.get("AIDA_SOFFICE") or shutil.which("soffice")
    if office and os.path.isabs(office) and os.access(office, os.X_OK):
        info["AidaOffice"] = office
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    shutil.copyfile(HERE.parent / "aida_watchdog.py", resources / "aida_watchdog.py")
    icons = stage / "Aida.iconset"
    icons.mkdir()
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            pixels = str(size * scale)
            suffix = "@2x" if scale == 2 else ""
            target = icons / f"icon_{size}x{size}{suffix}.png"
            run("/usr/bin/sips", "-z", pixels, pixels, ROOT / "docs/assets/aida-ribbon.png",
                "--out", target)
    run("/usr/bin/iconutil", "-c", "icns", "-o", resources / "Aida.icns", icons)
    run("/usr/bin/swiftc", "-target", platform.machine() + "-apple-macosx14.0",
        "-O", HERE / "main.swift", "-o", contents / "MacOS/Aida")
    run("/usr/bin/codesign", "--force", "--sign", "-", app)
    run("/usr/bin/codesign", "--verify", "--strict", app)
    return app


def pinned(settings, app):
    return any(tile.get("tile-data", {}).get("file-data", {}).get("_CFURLString", "").rstrip("/")
               == app.as_uri() for tile in settings.get("persistent-apps", []))


def pin(app):
    defaults = "/usr/bin/defaults"
    settings = plistlib.loads(subprocess.check_output([defaults, "export", "com.apple.dock", "-"]))
    if pinned(settings, app):
        return
    tile = {"tile-type": "file-tile", "tile-data": {
        "file-data": {"_CFURLString": app.as_uri() + "/", "_CFURLStringType": 15},
        "file-label": "Aida", "file-type": 41, "bundle-identifier": BUNDLE_ID}}
    run(defaults, "write", "com.apple.dock", "persistent-apps", "-array-add", plistlib.dumps(tile).decode())
    import pwd
    run("/usr/bin/killall", "-u", pwd.getpwuid(os.getuid()).pw_name, "Dock")


def install(app, root):
    if app.is_symlink():
        raise ValueError("Move the link at ~/Applications/Aida.app before installing.")
    if app.exists():
        if plistlib.loads((app / "Contents/Info.plist").read_bytes()).get("CFBundleIdentifier") != BUNDLE_ID:
            raise ValueError("Another app already uses ~/Applications/Aida.app.")
        if subprocess.run(["/usr/bin/pgrep", "-fx", re.escape(str(app / "Contents/MacOS/Aida"))],
                          stdout=subprocess.DEVNULL).returncode == 0:
            raise ValueError("Quit Aida from its Dock menu before updating the launcher.")
    app.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=app.parent, prefix=".aida-build-") as tmp:
        stage = Path(tmp)
        built = build(stage, root)
        if not app.exists():
            built.rename(app)
            return
        # Keep the fallback outside the temporary build tree so a second
        # failure during rollback cannot delete the previous launcher.
        fallback = Path(tempfile.mkdtemp(dir=app.parent, prefix=".aida-previous-"))
        old = fallback / app.name
        app.rename(old)
        try:
            built.rename(app)
        except BaseException:
            old.rename(app)
            raise
        finally:
            if not old.exists():
                fallback.rmdir()
        shutil.rmtree(fallback, ignore_errors=True)


def refresh_existing(app, source, target):
    """Follow an upgraded installation without opening, pinning or claiming another app."""
    if app.is_symlink() or not app.is_dir():
        return
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    if info.get("CFBundleIdentifier") != BUNDLE_ID or info.get("AidaRoot") != str(source):
        return
    if source == target and info.get("CFBundleVersion") == BUNDLE_VERSION:
        return
    install(app, target)
    print("Updated the Aida Dock app for", target)


def main():
    if sys.platform != "darwin" or int(platform.mac_ver()[0].split(".")[0]) < 14:
        raise ValueError("The Dock app needs macOS 14 or newer. Use bash run.sh web for terminal startup.")
    if os.environ.get("SEEDLING_DB_PATH"):
        raise ValueError("The Dock app uses the default profile. Use bash run.sh web for a custom profile.")
    if not os.access(ROOT / ".venv/bin/python", os.X_OK):
        raise ValueError("Run bash setup.sh in this folder first.")
    if subprocess.run(["/usr/bin/xcrun", "--find", "swiftc"], stdout=subprocess.DEVNULL).returncode:
        raise ValueError("Install Apple's command line tools with xcode-select --install and retry.")
    os.umask(0o077)
    app = Path.home() / "Applications/Aida.app"
    install(app, ROOT)
    try:
        pin(app)
    except (OSError, plistlib.InvalidFileException, subprocess.CalledProcessError):
        print("Drag ~/Applications/Aida.app into the Dock to pin it.", file=sys.stderr)
    print(f"Opening {app} for {ROOT}")
    run("/usr/bin/open", app)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, plistlib.InvalidFileException, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
