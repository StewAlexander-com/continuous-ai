"""Local, explicit memory operations shared by Aida's terminal and browser."""
from pathlib import Path
import hashlib
import json
import os
import re
import sys
from dataclasses import asdict
from filelock import FileLock
from schemas import ContextState, PersonaFact, PersonaMemory, to_json
import storage
import provenance as lineage
import source_quality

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
    lineage.check_state(state)
    facts = [dict(text=f.text, kind=f.kind, source=f.source_thread_id or "Not recorded",
                  at=f.provenance["current"]["at"],id=f.id,
                  provenance=lineage.inspect(f,"fact",state.profile_id,"active"))
             for f in state.persona.facts]
    beliefs = [dict(text=b.text, why=(state.beliefs.document_status(b, for_model=False)
                                      + "\n\n" + format_belief_inspection(b)).strip(), id=b.id,
                    provenance=lineage.inspect(b,"belief",state.profile_id,"active"))
               for b in state.beliefs.beliefs]
    for row, belief in zip(beliefs, state.beliefs.beliefs):
        if belief.source.startswith("document:"):
            row["source_check"] = source_quality.report(
                belief.source_profile, state.beliefs, disputed=state.beliefs.document_disputed(belief))
            row["source_check"]["location"] = belief.basis if belief.kind == "insight" else ""
    data = dict(facts=facts, beliefs=beliefs)
    # Bind selections to the full transferable state, not just visible strings.
    selection = [to_json(x) for x in (*state.persona.facts,*state.beliefs.beliefs)]
    data["revision"] = hashlib.sha256(lineage.canonical([state.profile_id,selection]).encode()).hexdigest()
    return data


def inventory(state):
    """Read-only local provenance inventory; no transcript contents or model calls."""
    lineage.check_state(state)
    for f in state.persona.facts:
        yield lineage.inspect(f,"fact",state.profile_id,"active")
    for pool,status in ((state.beliefs.beliefs,"active"),(state.beliefs.archived,"archived")):
        for b in pool:
            yield lineage.inspect(b,"belief",state.profile_id,status)
    for d in state.thread_deltas:
        status="quarantined" if d.quarantined else "emergent" if d.emergent else "completed"
        yield lineage.inspect(d,"thread",state.profile_id,status)


def resolve(items, token, family):
    """Exact typed IDs, plus legacy f0/b0 shorthands under a revision check."""
    if not isinstance(token,str):
        raise ValueError("Invalid record selection")
    if token.startswith(family+":"):
        matches = [i for i,x in enumerate(items) if family+":"+x.id==token]
        if len(matches)==1:
            return matches[0]
    elif re.fullmatch(family[0]+r"(?:0|[1-9][0-9]{0,8})",token):
        n=int(token[1:])
        if n<len(items):
            return n
    raise ValueError("Unknown or ambiguous record. Refresh the list.")


def change(action, index, text, revision, *, validate_only=False):
    state = load()
    if describe(state)["revision"] != revision:
        raise ValueError("Memory has changed. Refresh and try again.")
    facts = state.persona.facts
    if isinstance(index,str):
        index = resolve(facts,index,"fact")
    if action not in ("add", "edit", "forget"):
        raise ValueError("Unknown action")
    if action != "add" and (type(index) is not int or not 0 <= index < len(facts)):
        raise ValueError("Select an existing fact.")
    target_id = facts[index].id if action!="add" else None
    if action == "forget":
        del facts[index]
    else:
        text = text.strip()
        if not text or len(text) > 1000 or not text.isprintable():
            raise ValueError("Enter one line of 1–1000 printable characters.")
        if any(PersonaMemory._norm(text) == PersonaMemory._norm(f.text) for f in facts):
            raise ValueError("That fact already exists.")
        if action == "add":
            if len(facts) >= state.persona.cap:
                raise ValueError("Memory full. Choose which fact to replace first.")
            facts.append(PersonaFact(text=text, kind="preference", source_thread_id="user:direct"))
        else:
            facts[index] = facts[index].corrected(text,facts[index].kind,"user:correction")
    if validate_only:
        return
    storage.init_db()
    storage.save_context_state(state)
    if action != "add":
        from corrigibility import record_correction_event
        record_correction_event(target="persona", target_id=target_id,
                                signal_received=True, state_changed=True, note=action)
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
                            "recall","verify-recall","provenance"])
    p.add_argument("--json",action="store_true",help="Print a recall receipt as JSON")
    p.add_argument("--last",action="store_true",help="Check only the latest completed thread")
    p.add_argument("--excerpts",action="store_true",help="Include eligible question text; may be private")
    p.add_argument("items", nargs="*")
    p.add_argument("--select", help="Comma-separated fact:ID,belief:ID or f0,b0 from list")
    p.add_argument("--profile-name")
    a = p.parse_args(args if args[0] == "forget" and len(args)>1 else args[1:])
    state = load()
    if a.action=="provenance":
        rows=list(inventory(state))
        if a.items:
            rows=[r for r in rows if r["record_id"] in a.items]
            if len(rows)!=len(set(a.items)):
                p.error("Supply a complete fact:ID, belief:ID or thread:ID")
        print(json.dumps(rows,indent=None if a.json else 2,sort_keys=True))
        return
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
                print(f"[f{i}] {f['text']} ({f['kind']}; source: {f['source']}; fact:{f['id']})")
            if not data["facts"]:
                print("No persona facts stored.")
        for i,b in enumerate(data["beliefs"]):
            print(f"[b{i}] belief:{b['id']}", b["why"] if a.action=="why" else b["text"])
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
    index = None if a.action=="add" else a.items.pop(0)
    if index is not None and index.isdecimal():
        index="f"+index
    try:
        with lock():
            change(a.action,index," ".join(a.items),data["revision"])
    except Timeout:
        raise ValueError("Close the other Aida session for this profile first.") from None
    print("Saved:", a.action)
