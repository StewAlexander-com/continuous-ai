"""Local, explicit memory operations shared by Aida's terminal and browser."""
from pathlib import Path
import hashlib
import json
import os
import re
import sys
from dataclasses import asdict
from filelock import FileLock
from schemas import ContextState, PersonaFact, to_json
import storage

ROOT = Path(__file__).resolve().parent
PROFILES = ROOT / ".aida-profiles"


def profile_path(name):
    if not re.fullmatch("[a-z][a-z0-9_-]{0,31}", name) or name in {
            "default", "con", "nul", "prn", "aux"} or re.fullmatch("(com|lpt)[0-9]", name):
        raise ValueError("Use a new lowercase profile name starting with a letter (1–32 characters).")
    return PROFILES / name


def lock():
    return FileLock(str(storage._DB_PATH) + ".lock", timeout=0)


def load():
    if not storage._DB_PATH.exists():
        return ContextState()
    if "context_states" not in storage._get_db().table_names():
        return ContextState()
    state = storage.load_latest()
    if state is None and storage._get_db().open_table("context_states").count_rows():
        raise ValueError("Cannot read current memory. Nothing was changed.")
    return state or ContextState()


def describe(state):
    from corrigibility import format_belief_inspection
    facts = [dict(text=f.text, kind=f.kind, source=f.source_thread_id or "Not recorded",
                  at=str(f.promoted_at)) for f in state.persona.facts]
    beliefs = [dict(text=b.text, why=format_belief_inspection(b), id=b.id)
               for b in state.beliefs.beliefs]
    data = dict(facts=facts, beliefs=beliefs)
    data["revision"] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return data


def change(action, index, text, revision, *, validate_only=False):
    state = load()
    if describe(state)["revision"] != revision:
        raise ValueError("Memory has changed. Refresh and try again.")
    facts = state.persona.facts
    if action not in ("add", "edit", "forget"):
        raise ValueError("Unknown action")
    if action != "add" and (type(index) is not int or not 0 <= index < len(facts)):
        raise ValueError("Select an existing fact.")
    if action == "forget":
        del facts[index]
    else:
        text = text.strip()
        if not text or len(text) > 1000 or not text.isprintable():
            raise ValueError("Enter one line of 1–1000 printable characters.")
        if any(text.casefold() == f.text.casefold() for f in facts):
            raise ValueError("That fact already exists.")
        if action == "add":
            if len(facts) >= state.persona.cap:
                raise ValueError("Memory full. Choose which fact to replace first.")
            facts.append(PersonaFact(text=text, kind="preference", source_thread_id="user:direct"))
        else:
            facts[index] = PersonaFact(text=text, kind=facts[index].kind,
                                       source_thread_id="user:correction")
    if validate_only:
        return
    storage.init_db()
    storage.save_context_state(state)
    if action != "add":
        from corrigibility import record_correction_event
        record_correction_event(target="persona", target_id=str(index),
                                signal_received=True, state_changed=True)
    return describe(state)


def cli(args):
    import argparse
    from getpass import getpass
    from filelock import Timeout
    if args[0] == "status":
        state = load()
        print("Local memory:", len(state.persona.facts), "facts,",
              len(state.beliefs.beliefs), "beliefs,", len(state.thread_deltas), "threads")
        return
    p = argparse.ArgumentParser(prog="aida memory")
    p.add_argument("action", nargs="?", default="list",
                   choices=["list","why","add","edit","forget","export","inspect","import",
                            "recall","verify-recall"])
    p.add_argument("--json",action="store_true",help="Print a recall receipt as JSON")
    p.add_argument("--last",action="store_true",help="Check only the latest completed thread")
    p.add_argument("--excerpts",action="store_true",help="Include eligible question text; may be private")
    p.add_argument("items", nargs="*")
    p.add_argument("--select", help="Comma-separated f0,b0 identifiers from list")
    p.add_argument("--profile-name")
    a = p.parse_args(args if args[0] == "forget" and len(args)>1 else args[1:])
    state = load()
    if a.action in ("recall","verify-recall"):
        import recall
        if a.action == "recall":
            receipt = recall.report(state, "last" if a.last else "recent", excerpts=a.excerpts)
            print(json.dumps(receipt,sort_keys=True) if a.json else recall.text(receipt))
            return
        if len(a.items) != 1:
            p.error("Provide one saved recall JSON file")
        with Path(a.items[0]).expanduser().open("rb") as file:
            raw = file.read(131073)
        if len(raw)>131072:
            raise ValueError("Receipt too large")
        result = recall.verify(json.loads(raw),state)
        print("Recall check:",result)
        return {"match":0,"invalid":1,"changed":2,"unsupported":2}[result]
    data = describe(state)
    if a.action in ("list","why"):
        if a.action == "list":
            for i,f in enumerate(data["facts"]):
                print(f"[f{i}] {f['text']} ({f['kind']}; source: {f['source']})")
            if not data["facts"]:
                print("No persona facts stored.")
        for i,b in enumerate(data["beliefs"]):
            print(f"[b{i}]", b["why"] if a.action=="why" else b["text"])
        return
    if not a.items:
        p.error("Supply a file, index or text.")
    if a.action in ("export","inspect","import"):
        import memory_transfer as transfer
        path = Path(a.items[0]).expanduser()
        if a.action == "export":
            if not a.select:
                p.error("Select records explicitly with --select f0,b0")
            payload = transfer.select(state, a.select.split(","), data["revision"])
            print(transfer.preview(payload))
            if input("Write only these records? [y/N] ").lower() != "y":
                return
            key = getpass("New passphrase: ")
            if getpass("Repeat passphrase: ") != key:
                raise ValueError("Passphrases differ")
            encrypted = transfer.encrypt(payload, key)
            with path.open("xb") as file:
                file.write(encrypted)
            print("Exported:", path)
        else:
            with path.open("rb") as file:
                payload = transfer.decrypt(file.read(transfer.LIMIT+1), getpass("Passphrase: "))
            print(transfer.preview(payload))
            if a.action == "import" and input("Import into a new profile? [y/N] ").lower()=="y":
                transfer.install(payload, a.profile_name or "")
                print("New profile:", a.profile_name)
        return
    index = None if a.action=="add" else int(a.items.pop(0).removeprefix("f"))
    try:
        with lock():
            change(a.action,index," ".join(a.items),data["revision"])
    except Timeout:
        raise ValueError("Close the other Aida session for this profile first.") from None
    print("Saved:", a.action)
