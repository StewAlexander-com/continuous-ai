"""Copy a stopped installation's local data into a fresh Aida download."""
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
import hashlib
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile

from filelock import FileLock, Timeout
import yaml
import localconfig

# Copy data only. Never run code, import modules or install packages from the old folder.
FOLDERS = (".seedling_db", ".aida-profiles", "logs", "snapshots",
           "deliberation_ledger", "collaborate_ledger", "corrigibility_ledger")
SETTINGS = ("model_name", "base_model", "inference_backend", "openai_compat_base_url",
            "openai_compat_api_key", "chat_options", "theme", "tts_engine", "tts_voice",
            "voice_enabled", "document_osmosis_enabled", "deliberation_enabled",
            "rga_search_allowed_paths", "rga_search_enabled", "security_scan_enabled")
LOCAL = localconfig.LOCAL_NAME


@dataclass
class Plan:
    source: Path
    target: Path
    files: dict
    folders: list
    settings: dict
    profiles: list


def _plain(path):
    mode = path.lstat()
    if (stat.S_ISLNK(mode.st_mode) or getattr(mode, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(mode.st_mode) or stat.S_ISREG(mode.st_mode))):
        raise ValueError(f"Cannot safely copy a link or special file at {path}.")
    return mode


def _config(path):
    _plain(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"Check the settings in {path.name}.")
    return data


def _inventory(root, folders):
    files = {}
    def visit(path):
        info = _plain(path)
        if stat.S_ISDIR(info.st_mode):
            for child in path.iterdir():
                if path.name == ".aida-profiles" and child.name.endswith(".lock"):
                    continue
                visit(child)
        else:
            files[path.relative_to(root)] = (info.st_size, info.st_mtime_ns)
    for folder in folders:
        visit(root / folder)
    return files


def _empty(target):
    if any(os.path.lexists(target / item) for item in (*FOLDERS, LOCAL)):
        raise ValueError("This folder already has Aida data or settings. Extract a fresh ZIP to another folder.")


def plan(source, target):
    source, target = Path(source).expanduser().resolve(), Path(target).resolve()
    if source.is_relative_to(target) or target.is_relative_to(source):
        raise ValueError("Choose separate folders for the old and new copies of Aida.")
    if not (source / "seedling.py").is_file() or not (source / "config.yaml").is_file():
        raise ValueError("Select the old Aida folder containing seedling.py and config.yaml.")
    _empty(target)
    try:
        base = _config(source / "config.yaml")
        local = _config(source / LOCAL) if os.path.lexists(source / LOCAL) else {}
        settings = localconfig.merge({k: base[k] for k in SETTINGS if k in base}, local)
        if "model_name" not in settings:
            raise ValueError("The old configuration has no chat model.")
        settings.setdefault("base_model", settings["model_name"])
        settings.setdefault("inference_backend", "ollama")
        if settings["inference_backend"] not in ("ollama", "openai_compat") or any(
                not isinstance(settings[k], str) or not settings[k].strip() or settings[k].startswith("-")
                for k in ("model_name", "base_model")):
            raise ValueError("Check the old chat model, review model and inference backend.")
    except (yaml.YAMLError, UnicodeError) as exc:
        raise ValueError("Check the old YAML settings before upgrading.") from exc
    folders = [name for name in FOLDERS if os.path.lexists(source / name)]
    for name in folders:
        if not stat.S_ISDIR(_plain(source / name).st_mode):
            raise ValueError(f"Expected {name} to be a directory.")
    profiles = [Path(".seedling_db")] if ".seedling_db" in folders else []
    if ".aida-profiles" in folders:
        profiles.extend(p.relative_to(source) for p in (source / ".aida-profiles").iterdir()
                        if p.is_dir() and not p.name.endswith(".shadow"))
    files = _inventory(source, folders)
    if sum(size for size, _ in files.values()) > shutil.disk_usage(target).free:
        raise ValueError("Not enough disk space for a separate copy of the old data.")
    return Plan(source, target, files, folders, settings, profiles)


def _validate(path):
    # Isolate LanceDB connections so Windows can move the staged copy afterwards.
    code = """
import memory_service as mem
db = mem.storage._get_db()
tables = db.table_names()
if 'context_states' not in tables and any(mem.storage._DB_PATH.iterdir()):
    raise ValueError('Missing context table')
mem.load()
"""
    check = subprocess.run([sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parent,
                           env=dict(os.environ, SEEDLING_DB_PATH=str(path)),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if check.returncode:
        raise ValueError(f"Could not validate the copied profile {path.name}. Your original is unchanged.")


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def apply(preview):
    source, target = preview.source, preview.target
    with ExitStack() as locks:
        try:
            for root in (target, source):
                for profile in set(preview.profiles) | {Path(".seedling_db")}:
                    # Only lock the destination's default profile. Named profiles
                    # cannot be opened until they exist there.
                    if root == target and profile != Path(".seedling_db"):
                        continue
                    path = root / (str(profile) + ".lock")
                    if os.path.lexists(path):
                        _plain(path)
                    elif root == source and not (source / "bootstrap.py").exists():
                        # Earlier versions do not participate in profile locks.
                        # Do not create a lock file in a legacy installation.
                        continue
                    locks.enter_context(FileLock(str(path), timeout=0))
        except Timeout as exc:
            raise ValueError("Close both Aida launchers before upgrading.") from exc
        if plan(source, target) != preview:
            raise ValueError("The old files changed. Close Aida and preview the upgrade again.")
        with tempfile.TemporaryDirectory(prefix=".aida-upgrade-", dir=target) as tmp:
            stage = Path(tmp)
            for name in preview.folders:
                (stage / name).mkdir(mode=0o700)
            for rel in preview.files:
                src, dst = source / rel, stage / rel
                _plain(src)
                dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                shutil.copyfile(src, dst)
                dst.chmod(0o600)
                if _digest(src) != _digest(dst):
                    raise ValueError("Verification failed while copying the old profile.")
            for profile in preview.profiles:
                if (stage / profile).is_dir() and any((stage / profile).iterdir()):
                    _validate(stage / profile)
            if _inventory(source, preview.folders) != preview.files:
                raise ValueError("Files changed while copying. Close Aida and try again.")
            config = stage / LOCAL
            config.write_text(localconfig.HEADER + "\n" + yaml.safe_dump(preview.settings,
                              allow_unicode=True, sort_keys=False), encoding="utf-8")
            config.chmod(0o600)
            _empty(target)
            moved = []
            try:
                for name in [*preview.folders, LOCAL]:
                    if os.path.lexists(target / name):
                        raise ValueError("The destination changed. Use a fresh folder.")
                    (stage / name).rename(target / name)
                    moved.append(name)
            except BaseException:
                for name in reversed(moved):
                    (target / name).rename(stage / name)
                raise


def choose(target):
    print("Close the old Aida launcher before continuing. Keep its folder as your backup.")
    choices = sorted(p for p in target.parent.iterdir() if p != target and not p.is_symlink()
                     and (p / "seedling.py").is_file() and (p / "config.yaml").is_file())
    for i, path in enumerate(choices, 1):
        print(f"  {i}  {path}")
    raw = input("Choose a number or paste the old Aida folder path (Enter cancels) > ").strip()
    if raw.isdecimal() and 1 <= int(raw) <= len(choices):
        return choices[int(raw)-1]
    if not raw:
        raise ValueError("Upgrade cancelled.")
    if os.name != "nt" and ("\\ " in raw or raw.startswith(("'", '"'))):
        parts = shlex.split(raw)
        if len(parts) == 1:
            return Path(parts[0])
    return Path(raw.strip('"'))


def run(target, source=None, dry_run=False):
    if os.getenv("SEEDLING_DB_PATH"):
        raise ValueError("A custom SEEDLING_DB_PATH is active. Use the standard launcher to copy a folder profile.")
    preview = plan(source or choose(target), target)
    print(f"From {preview.source}\nInto {preview.target}")
    total = sum(s for s, _ in preview.files.values()) / 2**20
    print(f"Copy {len(preview.files)} files ({total:.2f} MB) and local settings.")
    print("Profiles:", ", ".join(p.name for p in preview.profiles) or "none")
    print("Folders:", ", ".join(preview.folders) or "none (settings only)")
    print("Chat model:", preview.settings["model_name"], "  Review model:", preview.settings["base_model"])
    print("The copy can include private history and local API keys. No models will be downloaded.")
    if dry_run:
        return
    if input("Copy from this trusted folder? [y/N] ").strip().lower() not in ("y", "yes"):
        raise ValueError("Upgrade cancelled. No data copied.")
    print("Copying and verifying your data…", flush=True)
    apply(preview)
    print("Upgrade complete. Keep the old folder. Open Aida from the new one and check Memory.")
    print("To change or install a model, open System in Aida.")
