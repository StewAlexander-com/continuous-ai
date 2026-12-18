"""Check exported shadow metadata offline. Does not open a profile or call a model."""
import json
from pathlib import Path
import sys

from admission import POLICY, verify_events


def verify(package):
    if (not isinstance(package,dict) or set(package)!={"profile","version","policy","events"}
            or package["policy"]!=POLICY or not isinstance(package["profile"],str)
            or not package["profile"] or not isinstance(package["events"],list)
            or type(package["version"]) is not int or len(package["events"])!=package["version"]):
        raise ValueError("Incomplete package")
    latest=verify_events(package["events"],package["profile"])
    return {"events":len(package["events"]), "versions":len(latest),
            "eligible":sorted(ref for ref,item in latest.items() if item["status"]=="eligible"),
            "last_checksum":package["events"][-1]["checksum"] if package["events"] else None}


if __name__=="__main__":
    if len(sys.argv)!=2:
        sys.exit("Usage: python verify_shadow.py aida-shadow-receipts.json")
    try:
        report=verify(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        sys.exit("Invalid or unreadable shadow receipts.")
    print(json.dumps(report,indent=2))
    print("Internal consistency only. No independent signature or truth verification.")
