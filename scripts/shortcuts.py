"""Per-user launcher artwork. Updates never create new pins or start Aida."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def linux_entry(root):
    # Quoted Exec tokens have two escaping layers. Percent introduces a field code.
    path = str(root / "run.sh")
    if any(c in path for c in "\n\r\t"):
        raise ValueError("Use a folder without tabs or line breaks for a desktop launcher.")
    token = "".join("\\" + c if c in '\\"$`' else c for c in path)
    token = token.replace("\\", "\\\\").replace("%", "%%")
    icon = str(root / "docs/assets/aida-ribbon.png").replace("\\", "\\\\")
    return ("[Desktop Entry]\nType=Application\nName=Aida\n"
            f'Exec=bash "{token}"\nIcon={icon}\nTerminal=true\nCategories=Utility;\n')


def linux_shortcut(source, target, create=False):
    data = Path(os.environ.get("XDG_DATA_HOME", ""))
    if not data.is_absolute():
        data = Path.home() / ".local/share"
    path = data / "applications/ai.honest-aida.Aida.desktop"
    if path.is_symlink() or (path.exists() and (
            not path.is_file() or path.read_bytes() != linux_entry(source).encode())):
        if create:
            raise ValueError(f"An unrelated or customized launcher exists at {path}.")
        return
    if not create and not path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / path.name
        staged.write_text(linux_entry(target), encoding="utf-8")
        staged.replace(path)
    print("Updated", path)


def windows_shortcut(source, target, create=False):
    script = Path(__file__).with_name("windows-shortcut.ps1")
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                    str(script), str(source), str(target), *(["-Create"] if create else [])],
                   check=True, timeout=30)


def create(root):
    if sys.platform == "win32":
        windows_shortcut(root, root, create=True)
    elif sys.platform.startswith("linux"):
        linux_shortcut(root, root, create=True)
    else:
        raise ValueError("Use bash run.sh dock on macOS 14 or later.")


def refresh(source, target):
    """Only run after a completed copy or in-place setup. Never fail the upgrade."""
    try:
        if sys.platform == "darwin":
            from scripts.macos.install import refresh_existing
            refresh_existing(Path.home() / "Applications/Aida.app", source, target)
        elif sys.platform == "win32":
            windows_shortcut(source, target)
        elif sys.platform.startswith("linux"):
            linux_shortcut(source, target)
    except Exception as exc:
        print(f"Setup succeeded, but Aida could not refresh the shortcut ({exc}). "
              "Open Aida from the new folder.", file=sys.stderr)
