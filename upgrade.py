"""Copy a stopped installation's local data into a fresh Aida download."""
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid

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
PENDING = ".aida-upgrade-pending"
JOURNAL = "transaction.json"
INTERRUPTED = "An upgrade is unfinished. Close Aida and run Upgrade Aida again in the new folder."
CONFLICT = "Cannot verify the interrupted upgrade. Keep both folders and retry in a fresh ZIP."


def check_ready(root):
    if os.path.lexists(root / PENDING):
        raise ValueError(INTERRUPTED)


@dataclass
class Plan:
    source: Path
    target: Path
    files: dict
    directories: list
    folders: list
    settings: dict
    profiles: list


def _plain(path):
    mode = path.lstat()
    if (stat.S_ISLNK(mode.st_mode) or getattr(mode, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(mode.st_mode) or stat.S_ISREG(mode.st_mode))):
        raise ValueError(f"Cannot safely copy a link or special file at {path}.")
    if stat.S_ISREG(mode.st_mode) and mode.st_nlink > 1:
        raise ValueError(f"Cannot safely copy a hard link at {path}.")
    return mode


def _config(path):
    _plain(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"Check the settings in {path.name}.")
    return data


ROUTING_MODELS = ("deep_model", "easy_model")


def _routing(base, local, target):
    """The old folder's routing settings that differ from the new defaults.

    Carrying only the differences keeps config.local.yaml a list of the user's
    own choices, so later releases can still change the shipped defaults."""
    old = {}
    for layer in (base, local):
        value = layer.get("routing")
        if value is None:
            continue
        if not isinstance(value, dict):
            raise ValueError("Check the old routing settings.")
        old.update(value)
    if not old:
        return {}
    for key in ROUTING_MODELS:
        tag = old.get(key)
        if tag in (None, ""):
            continue
        if not isinstance(tag, str) or tag.startswith("-") or any(c.isspace() for c in tag):
            raise ValueError("Check the old routing settings.")
    new = {}
    if os.path.lexists(target / "config.yaml"):
        new = _config(target / "config.yaml").get("routing") or {}
        if not isinstance(new, dict):
            new = {}
    return {k: v for k, v in old.items() if new.get(k) != v}


def _search_folders(settings):
    """Keep only allowed search folders that exist on this computer.

    Releases before v2.18.1 shipped search turned on with example folders from
    another machine. They must not follow anyone into a new installation."""
    paths = settings.get("rga_search_allowed_paths")
    if not isinstance(paths, list):
        return
    settings["rga_search_allowed_paths"] = kept = [
        p for p in paths if isinstance(p, str) and Path(p).expanduser().is_dir()]
    if paths and not kept:
        settings["rga_search_enabled"] = False


def _inventory(root, folders, *, skip_locks=False):
    files, directories = {}, []

    def visit(path):
        info = _plain(path)
        rel = path.relative_to(root)
        if stat.S_ISDIR(info.st_mode):
            directories.append(rel)
            for child in sorted(path.iterdir()):
                if skip_locks and rel == Path(".aida-profiles") and child.name.endswith(".lock"):
                    if not stat.S_ISREG(_plain(child).st_mode):
                        raise ValueError("Invalid profile lock.")
                    continue
                visit(child)
        else:
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            files[rel] = (info.st_size, info.st_mtime_ns, digest)
    for folder in folders:
        visit(root / folder)
    return files, directories


def _empty(target):
    if any(os.path.lexists(target / item) for item in (*FOLDERS, LOCAL)):
        raise ValueError("This folder already has Aida data or settings. Extract a fresh ZIP to another folder.")


def plan(source, target, *, check_space=True):
    source, target = Path(source).expanduser().resolve(), Path(target).resolve()
    if source.is_relative_to(target) or target.is_relative_to(source):
        raise ValueError("Choose separate folders for the old and new copies of Aida.")
    if not (source / "seedling.py").is_file() or not (source / "config.yaml").is_file():
        raise ValueError("Select the old Aida folder containing seedling.py and config.yaml.")
    check_ready(source)
    check_ready(target)
    _empty(target)
    try:
        base = _config(source / "config.yaml")
        local = _config(source / LOCAL) if os.path.lexists(source / LOCAL) else {}
        settings = localconfig.merge({k: base[k] for k in SETTINGS if k in base}, local)
        _search_folders(settings)
        if "model_name" not in settings:
            raise ValueError("The old configuration has no chat model.")
        settings.setdefault("base_model", settings["model_name"])
        settings.setdefault("inference_backend", "ollama")
        if settings["inference_backend"] not in ("ollama", "openai_compat") or any(
                not isinstance(settings[k], str) or not settings[k].strip() or settings[k].startswith("-")
                for k in ("model_name", "base_model")):
            raise ValueError("Check the old chat model, review model and inference backend.")
        routing = _routing(base, local, target)
        if routing:
            settings["routing"] = routing
    except (yaml.YAMLError, UnicodeError) as exc:
        raise ValueError("Check the old YAML settings before upgrading.") from exc
    folders = [name for name in FOLDERS if os.path.lexists(source / name)]
    for name in folders:
        if not stat.S_ISDIR(_plain(source / name).st_mode):
            raise ValueError(f"Expected {name} to be a directory.")
    profiles = [Path(".seedling_db")] if ".seedling_db" in folders else []
    if ".aida-profiles" in folders:
        profiles.extend(p.relative_to(source) for p in sorted((source / ".aida-profiles").iterdir())
                        if p.is_dir() and not p.name.endswith(".shadow"))
    files, directories = _inventory(source, folders, skip_locks=True)
    # Allow for block rounding, directories, settings and journal writes.
    required = sum(size + 4096 for size, _, _ in files.values()) + 4096 * len(directories) + 2**20
    if check_space and required > shutil.disk_usage(target).free:
        raise ValueError("Not enough disk space for a separate copy of the old data.")
    return Plan(source, target, files, directories, folders, settings, profiles)


def _validate(path):
    # Isolate LanceDB connections so Windows can move the staged copy afterwards.
    code = """
import memory_service as mem
db = mem.storage._get_db()
tables = db.table_names()
if 'context_states' not in tables and any(mem.storage._DB_PATH.iterdir()):
    raise ValueError('Missing context table')
mem.lineage.check_state(mem.load())
"""
    try:
        check = subprocess.run([sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parent,
                               env=dict(os.environ, SEEDLING_DB_PATH=str(path)), timeout=120,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise ValueError(f"Validation timed out for {path.name}. Your original is unchanged.") from None
    if check.returncode:
        raise ValueError(f"Could not validate the copied profile {path.name}. Your original is unchanged.")


def _lock(locks, path):
    if os.path.lexists(path):
        info = _plain(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size:
            raise ValueError(f"Unexpected contents in {path.name}. Close Aida and check the lock file.")
    try:
        locks.enter_context(FileLock(str(path), timeout=0))
    except Timeout:
        raise ValueError("Close both Aida launchers before upgrading.") from None


def _write(path, content):
    with path.open("xb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    path.chmod(0o600)


def _fingerprint(root, name, preview=None):
    # Re-read every staged byte after database validation. The same check
    # identifies our own unchanged files during recovery, including empty dirs.
    files, dirs = _inventory(root, [name])
    if preview is not None:
        expected = {p: v[2] for p, v in preview.files.items() if p.parts[0] == name}
        if (expected != {p: v[2] for p, v in files.items()} or
                dirs != [p for p in preview.directories if p.parts[0] == name]):
            raise ValueError("Verification failed while copying the old profile.")
    entries = [[str(p), *v] for p, v in files.items()] + [[str(p)] for p in dirs]
    return [_plain(root / name).st_ino, hashlib.sha256(json.dumps(entries).encode()).hexdigest()]


def _rollback(target, stage):
    """Caller holds the destination lock. Infer completed moves from both trees.

    Check the entire transaction before moving anything. A second interruption
    during rollback leaves the same journal usable on the next run.
    """
    pending = target / PENDING
    if (not stat.S_ISDIR(_plain(pending).st_mode) or
            not os.path.lexists(pending / JOURNAL) or
            not stat.S_ISREG(_plain(pending / JOURNAL).st_mode) or
            (pending / JOURNAL).stat().st_size > 4096):
        raise ValueError(CONFLICT)
    try:
        manifest = json.loads((pending / JOURNAL).read_bytes())
    except (ValueError, RecursionError):
        raise ValueError(CONFLICT) from None
    if (not isinstance(manifest, dict) or LOCAL not in manifest or
            set(manifest).difference((*FOLDERS, LOCAL)) or
            any(p.name not in manifest and p.name != JOURNAL for p in pending.iterdir())):
        raise ValueError(CONFLICT)
    moved = []
    for name, fingerprint in manifest.items():
        root = pending if os.path.lexists(pending / name) else target
        if not os.path.lexists(root / name) or _fingerprint(root, name) != fingerprint:
            raise ValueError(CONFLICT)
        if root == target:
            moved.append(name)
    for name in reversed(moved):
        (target / name).rename(pending / name)
    pending.rename(stage)


def recover(target):
    target = Path(target).resolve()
    with ExitStack() as locks:
        _lock(locks, target / ".seedling_db.lock")
        if os.path.lexists(target / PENDING):
            # Preserve an interrupted process's files for manual inspection.
            # Never recursively delete a directory from a previous process.
            backup = target / (".aida-upgrade-recovered-" + uuid.uuid4().hex)
            _rollback(target, backup)
            print(f"Rolled back the interrupted upgrade. Private copy retained in {backup}.")


def _publish(preview, stage):
    target = preview.target
    pending = target / PENDING
    manifest = {name: _fingerprint(stage, name, preview) for name in preview.folders}
    manifest[LOCAL] = _fingerprint(stage, LOCAL)
    journal = json.dumps(manifest).encode()
    _write(stage / JOURNAL, journal)
    if (stage / JOURNAL).read_bytes() != journal:
        raise ValueError("Could not verify the recovery journal.")
    if plan(preview.source, target, check_space=False) != preview:
        raise ValueError("Files changed while copying. Close Aida and try again.")
    # Publish the complete journal in one rename before exposing any data.
    # Moving it away after the last file is the commit point.
    stage.rename(pending)
    try:
        for name in manifest:
            if os.path.lexists(target / name):
                raise ValueError("The destination changed. Use a fresh folder.")
            (pending / name).rename(target / name)
        pending.rename(stage)
    except BaseException:
        if os.path.lexists(pending):
            try:
                _rollback(target, stage)
            except OSError as exc:
                raise ValueError(INTERRUPTED) from exc
        raise


def apply(preview):
    source, target = preview.source, preview.target
    with ExitStack() as locks:
        _lock(locks, target / ".seedling_db.lock")
        # Check parents before accessing named lock files in the old folder.
        if ".aida-profiles" in preview.folders:
            _plain(source / ".aida-profiles")
        for profile in sorted(set(preview.profiles) | {Path(".seedling_db")}):
            path = source / (str(profile) + ".lock")
            if os.path.lexists(path) or (source / "bootstrap.py").exists():
                _lock(locks, path)
        if plan(source, target) != preview:
            raise ValueError("The old files changed. Close Aida and preview the upgrade again.")
        with tempfile.TemporaryDirectory(prefix=".aida-upgrade-", dir=target,
                                         ignore_cleanup_errors=True) as tmp:
            stage = Path(tmp)
            for rel in preview.directories:
                (stage / rel).mkdir(mode=0o700)
            for rel in preview.files:
                src, dst = source / rel, stage / rel
                _plain(src)
                shutil.copyfile(src, dst)
                dst.chmod(0o600)
                with dst.open("rb+") as stream:
                    os.fsync(stream.fileno())
            for profile in preview.profiles:
                if any((stage / profile).iterdir()):
                    _validate(stage / profile)
            settings = localconfig.HEADER + "\n" + yaml.safe_dump(preview.settings,
                              allow_unicode=True, sort_keys=False)
            _write(stage / LOCAL, settings.encode())
            if (stage / LOCAL).read_bytes() != settings.encode():
                raise ValueError("Could not verify copied settings.")
            _publish(preview, stage)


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
    target = Path(target).resolve()
    if os.getenv("SEEDLING_DB_PATH"):
        raise ValueError("A custom SEEDLING_DB_PATH is active. Use the standard launcher to copy a folder profile.")
    if not dry_run and os.path.lexists(target / PENDING):
        recover(target)
    preview = plan(source or choose(target), target)
    print(f"From {preview.source}\nInto {preview.target}")
    total = sum(s for s, _, _ in preview.files.values()) / 2**20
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
    try:
        apply(preview)
    except OSError as exc:
        raise ValueError(f"Upgrade stopped ({exc.strerror or type(exc).__name__}). "
                         "Check free space and permissions, close Aida and retry.") from exc
    print("Upgrade complete. Keep the old folder. Open Aida from the new one and check Memory.")
    print("To change or install a model, open System in Aida.")
    return preview.source
