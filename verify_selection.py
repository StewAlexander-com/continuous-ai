"""Replay one exported browser selection against an authorized read-only shadow ledger."""
import argparse
from getpass import getpass
import json
from pathlib import Path
import sqlite3

from admission import Shadow, digest
from selection import check


def verify(path, receipt, question, scope=""):
    if not isinstance(receipt,dict):
        return "mismatch"
    snap=receipt.get("snapshot")
    if snap is None:
        # No-lookup decisions must not open a database, even on replay.
        if receipt.get("outcome") not in ("memory disabled","historical time required"):
            return "indeterminate"
        return check({"profile":"unread"},question,receipt,profile="unread",scope=scope)
    if not isinstance(snap,dict) or not isinstance(snap.get("profile"),str):
        return "mismatch"
    if any(d.get("activity") is not None for d in receipt.get("decisions",[]) if isinstance(d,dict)):
        return "indeterminate"  # offline activity fixtures are not part of the exported ledger
    try:
        view=Shadow(path,snap["profile"],readonly=True).view()
    except (sqlite3.Error,KeyError,TypeError,ValueError,OSError):
        return "indeterminate"
    return check(view,question,receipt,profile=view["profile"],scope=scope)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt",type=Path)
    parser.add_argument("--ledger",type=Path,default=Path(__file__).resolve().parent/
                        ".aida-test-db-phase-c-demo.shadow"/"decisions.sqlite")
    args=parser.parse_args()
    try:
        data=json.loads(args.receipt.read_text(encoding="utf-8"))
        if not isinstance(data,dict):
            raise ValueError("Invalid receipt")
        scope="" if data.get("scope_hash")==digest("") else getpass("Original scope: ")
        verdict=verify(args.ledger,data,getpass("Original question: "),scope)
    except (EOFError,ValueError,OSError,TypeError,KeyError):
        verdict="indeterminate"
    print("Receipt:",verdict)
    raise SystemExit({"match":0,"mismatch":1,"stale":2,"indeterminate":3}[verdict])
