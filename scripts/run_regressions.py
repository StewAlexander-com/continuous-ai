"""Execute the tracked offline inventory in temporary source trees."""
import contextlib
import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
GATE = "test_gate_baseline.py"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def tracked():
    return git("ls-files", "-z").rstrip("\0").split("\0")


def inventory():
    return sorted(name for name in tracked() if Path(name).match("test*.py")
                  or name in {"schemas.py", "eval.py"})


@contextlib.contextmanager
def disposable():
    with tempfile.TemporaryDirectory(prefix="gate1-") as temp:
        base = Path(temp)
        tree = base / "src"
        home = base / "home"
        home.mkdir()
        for name in tracked():
            dst = tree / name
            dst.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / name, dst)
        # These legacy fixtures hard-code shared ledgers.
        for name in ("test_rga_search.py", "test_filereader.py",
                     "test_deliberation.py", "test_live_deliberation.py"):
            path = tree / name
            code = path.read_text(encoding="utf-8")
            code = code.replace("/tmp/_", base.as_posix() + "/_")
            path.write_text(code, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL"}}
        for var in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TMP",
                    "TEMP", "TMPDIR", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
            env[var] = str(home)
        env.update(SEEDLING_DB_PATH=str(base / "db"), PYTHONNOUSERSITE="1",
                   PYTHONUTF8="1", PYTHONUNBUFFERED="1")
        yield tree, env


def run(fixture, *args):
    tree, env = fixture
    return subprocess.run([sys.executable, *args], cwd=tree, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          encoding="utf-8", errors="replace", timeout=300)


def metadata():
    system = {"Darwin": "macOS", "Windows": "Windows"}.get(platform.system())
    if not system and platform.freedesktop_os_release()["ID"] == "ubuntu":
        system = "Ubuntu"
    assert system, "unsupported platform"
    return dict(sha=git("rev-parse", "HEAD"), os=system, arch=platform.machine(),
                clean=not git("status", "--porcelain", "--untracked-files=no"),
                os_version=platform.platform(), python=platform.python_version(),
                shell=os.getenv("GATE_SHELL") or os.getenv("SHELL", "unknown").split("/")[-1],
                backend="offline", model="none", reviewer="pending",
                dependencies={d.name.lower(): d.version for d in importlib.metadata.distributions()})


def record(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("Recorded", path)


OPTIONAL = {
    "test_filereader.py": ("permission denied — process can read mode-0 file",
                           "soft absolute — sample path not on this machine",
                           "index stem suggest — sample dir not on this machine",
                           "literal '*' filename cannot exist on Windows"),
    "test_rga_search.py": ("outside-allowlist live check needs rga",
                           "zero-match live check needs rga", "live hit check needs rga",
                           "desktop+seedling speed check needs rg + those dirs"),
    "test_security_scan.py": ("true-positive scan needs rga", "placeholder scan needs rga"),
}


def optional(name, reason):
    if name == "test_rga_capability_harness.py":
        name, _, reason = reason.partition(": ")
    return reason in OPTIONAL.get(name, ())


def skip_reasons(name, output):
    child = None
    for line in output.splitlines():
        line = line.strip()
        if name == "test_rga_capability_harness.py" and line.startswith("--- ") and line.endswith(" ---"):
            child = line[4:-4]
        elif line.startswith("[SKIP]"):
            yield (f"{child}: " if child else "") + line[6:].strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "evidence/offline.json")
    args = parser.parse_args()
    data = metadata()
    data["cases"] = []
    names = inventory()
    assert GATE in names and {"schemas.py", "eval.py"} <= set(names)
    modules = [name for name in tracked() if name.endswith(".py")]
    print(f"{len(modules)} tracked Python files, {len(names)} offline scripts; live smoke_test.py excluded")
    for name in ["compileall", *names]:
        with disposable() as fixture:
            if name == "compileall":
                result = run(fixture, "-m", "compileall", "-q", *modules)
            elif name == GATE:
                # Focused already makes its own isolated checkout from the Git index.
                result = run(fixture, str(ROOT / GATE), "--focused")
            else:
                result = run(fixture, name)
        gaps = list(skip_reasons(name, result.stdout))
        required = [gap for gap in gaps if not optional(name, gap)]
        ok = result.returncode == 0 and not required
        status = "pass" if ok else "fail"
        data["cases"].append(dict(id=name, expected="pass", actual=result.returncode,
                                  status=status, skips=len(gaps), gaps=gaps))
        print(status, name, "skips:", len(gaps), *gaps, flush=True)
        if not ok:
            print(result.stdout[-1800:], flush=True)
    record(args.output, data)
    failed = [case["id"] for case in data["cases"] if case["status"] != "pass"]
    if failed:
        print(len(failed), "failed:", ", ".join(failed))
        return 1
    print(len(names), "scripts passed; internal optional skips:",
          sum(c["skips"] for c in data["cases"]))
    return 0


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Assertions must be enabled")
    sys.exit(main())
