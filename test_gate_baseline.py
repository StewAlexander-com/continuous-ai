"""Gate 1 offline probes and evidence validation. See docs/platform-matrix.md."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from scripts.run_regressions import disposable, inventory, metadata, optional, record, run, git

EDITORS = {"macOS": "gnureadline", "Windows": "pyreadline3", "Ubuntu": "readline"}
MATRIX = {(os, "3.12") for os in EDITORS} | {("Ubuntu", "3.11"), ("Ubuntu", "3.13")}
PROBES = ["pip_check", "runtime", "editor", "persona_write", "persona_reload",
          "missing_module_blocks", "required_skip_blocks"]
WRITE = """
import storage
from schemas import ContextState
storage.init_db()
state = ContextState()
assert state.persona.add_or_reinforce("synthetic-blue", "preference", "gate") == "added"
storage.save_context_state(state)
"""
READ = """
import storage
facts = storage.load_latest().persona.facts
assert [(f.text, f.kind, f.source_thread_id) for f in facts] == [
    ("synthetic-blue", "preference", "gate")], "persona_reload mismatch"
"""


def require(result):
    assert result.returncode == 0, result.stdout[-1500:]
    assert "[SKIP]" not in result.stdout, "required skip"


def blocked(result, reason):
    try:
        require(result)
    except AssertionError as exc:
        assert reason in str(exc), str(exc)
        return
    raise AssertionError("control did not block: " + reason)


def focused(output):
    data = metadata()
    data["cases"] = []

    def passed(name):
        print("[PASS]", name, flush=True)
        data["cases"].append(dict(id=name, expected="pass", actual="pass", status="pass", skips=0))

    with disposable() as fixture:
        for name, args in zip(PROBES[:5], [
            ("-m", "pip", "check"),
            ("-c", "import seedling, storage, session, ollama, yaml, httpx, fitz, docx"),
            ("-c", "import " + EDITORS[data["os"]]),
            ("-c", WRITE), ("-c", READ)
        ], strict=True):
            require(run(fixture, *args))
            passed(name)
        (fixture[0] / "storage.py").unlink()
        blocked(run(fixture, "-c", READ), "ModuleNotFoundError: No module named 'storage'")
        passed("missing_module_blocks")
        blocked(run(fixture, "-c", "print('[SKIP] editor')"), "required skip")
        passed("required_skip_blocks")
    match("focused", PROBES, [case["id"] for case in data["cases"]])
    print(len(PROBES), "focused cases, 0 required skips")
    if output:
        record(output, data)


def match(case, expected, actual):
    assert expected == actual, f"{case} mismatch: expected {expected}, got {actual}"


def fields(row, names):
    assert isinstance(row, dict), "expected object"
    for key in names.split():
        if not isinstance(row.get(key), str) or row[key].strip().lower() in {
                "", "pending", "unknown", "tbd"}:
            raise KeyError(key)


def check_cases(row, ids, kind):
    cases = row["cases"]
    assert isinstance(cases, list)
    actual = [case["id"] for case in cases]
    if set(ids) - set(actual):
        raise KeyError("missing cases: " + str(sorted(set(ids) - set(actual))))
    if kind == "human":
        match("task order", ids, actual)
    else:
        match("case inventory", sorted(ids), sorted(actual))
    blocked_by_prior_task = False
    for case in cases:
        name = case["id"]
        match(name, "pass", case["expected"])
        assert type(case["skips"]) is int
        if kind == "human":
            fields(case, "actual status")
            assert case["status"] in {"pass", "fail", "blocked"}
            match(name + " blocked by prior task", blocked_by_prior_task,
                  case["status"] == "blocked")
            match(name, int(blocked_by_prior_task), case["skips"])
            blocked_by_prior_task = case["status"] != "pass"
        else:
            match(name, "pass", case["status"])
            if kind == "offline":
                assert type(case["actual"]) is int and case["actual"] == 0, name
                gaps = case["gaps"]
                assert isinstance(gaps, list) and all(optional(name, g) for g in gaps), name
                match(name, len(gaps), case["skips"])
            else:
                match(name, "pass", case["actual"])
                match(name, 0, case["skips"])


def human(rows):
    assert isinstance(rows, list)
    if len(rows) < 9:
        raise KeyError("need nine testers")
    match("testers", sorted(list(EDITORS) * 3), sorted(r["os"] for r in rows))
    match("aliases", [f"T0{i}" for i in range(1, 10)], sorted(r["tester"] for r in rows))
    for row in rows:
        fields(row, "arch shell backend model reviewer")
        match("release", "v2.15.13", row["release"])
        match("release sha", "a28388dbaa52aa52b353c3c37d81dfa9ec0b688a", row["sha"])
        for flag in ("new_tester", "unassisted", "signed_off"):
            if row[flag] is not True:
                raise KeyError(flag)
        check_cases(row, HUMAN_TASKS, "human")


HUMAN_TASKS = ["install", "first_reply", "first_correction"]


def check_observation_rules():
    def check(statuses, ids=HUMAN_TASKS):
        cases = [dict(id=k, expected="pass", actual="fixture", status=v,
                      skips=int(v == "blocked")) for k, v in zip(ids, statuses, strict=True)]
        check_cases({"cases": cases}, HUMAN_TASKS, "human")

    check(["fail", "blocked", "blocked"])
    check(["pass", "fail", "blocked"])
    check(["pass"] * 3)
    for statuses, ids in [(["blocked"] * 3, HUMAN_TASKS),
                          (["fail", "pass", "pass"], HUMAN_TASKS),
                          (["pass"] * 3, HUMAN_TASKS[::-1])]:
        try:
            check(statuses, ids)
        except AssertionError:
            continue
        raise AssertionError("invalid observation sequence accepted")


def machine(row, os, version, offline):
    fields(row, "os arch shell python os_version backend model sha reviewer")
    match("sha", git("rev-parse", "HEAD"), row["sha"])
    assert row["clean"] is True, "dirty measurement"
    match("os", os, row["os"])
    match("python", version, ".".join(row["python"].split(".")[:2]))
    match("backend", "offline", row["backend"])
    match("model", "none", row["model"])
    deps = "ollama lancedb pyarrow pyyaml httpx pymupdf python-docx"
    fields(row["dependencies"], deps + (" " + EDITORS[os] if os != "Ubuntu" else ""))
    if offline:
        check_cases(row, ["compileall", *inventory()], "offline")
    else:
        check_cases(row, PROBES, "focused")


def accept(directory):
    assert not git("status", "--porcelain", "--untracked-files=no"), "dirty candidate"
    missing = []
    for name, os, version in [("human", None, None), ("offline", "macOS", "3.12"),
                              *((f"{o}-{v}", o, v) for o, v in sorted(MATRIX))]:
        try:
            row = json.loads((directory / (name + ".json")).read_text(encoding="utf-8"))
            if name == "human":
                human(row)
                counts = Counter(c["status"] for r in row for c in r["cases"])
            else:
                machine(row, os, version, name == "offline")
        except (FileNotFoundError, KeyError) as exc:
            missing.append(f"{name}: {exc}")
    if missing:
        print("Indeterminate:", *missing, sep="\n")
        sys.exit(2)
    print("Baseline records complete, not product acceptance. Task outcomes:", dict(counts))


def main():
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--negative-control", action="store_true")
    modes.add_argument("--focused", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--evidence", type=Path, default=Path("evidence"))
    args = parser.parse_args()
    if args.negative_control:
        match("persona_reload", "synthetic-blue", "synthetic-red")
    elif args.focused:
        check_observation_rules()
        focused(args.output)
    else:
        accept(args.evidence)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Assertions must be enabled")
    try:
        main()
    except (AssertionError, TypeError, ValueError, AttributeError) as exc:
        print("FAIL:", exc)
        sys.exit(1)
