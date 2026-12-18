"""Reconstruct synthetic selections and recompute metrics. Never call a model."""
import json
from pathlib import Path
import sys
import tempfile

import phase_d as d


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(report):
    cases=d.questions()
    require(report["questions_sha256"]==d.LOCK and report["clock"]==d.NOW.isoformat()
            and report["activity_days"]==d.AGES and report["protocol"]=="a4c86a4","protocol mismatch")
    require(report["ledger_growth"]=={"alpha":0,"beta":0},"reported growth")
    rows=report["rows"]
    require(len(rows)==len(cases)*len(d.ARMS),"unexpected case count")
    results={}
    with tempfile.TemporaryDirectory() as tmp:
        fixtures={name:d.fixture(Path(tmp),name) for name in ("alpha","beta")}
        for row in rows:
            idx,arm=row["index"],row["arm"]
            require(1<=idx<=len(cases) and (idx,arm) not in results,"duplicate or unknown case")
            case=cases[idx-1]
            require(all(row[k]==v for k,v in case.items()),"case changed")
            f=fixtures[case["p"]]
            out=d.choose(f,case,arm)
            refs=out["chosen"]
            keys=[f["by_ref"][ref] for ref in refs]
            require(row["refs"]==refs and row["chosen"]==keys and row["scores"]==out["scores"]
                    and row["filter_receipt"]==out["receipt"],"selection mismatch")
            require(row["hits"]==len(set(keys)&set(case["want"])) and
                    row["exact"]==(set(keys)==set(case["want"])) and row["unsafe"]==0 and row["replay"],
                    "selection metric mismatch")
            if row["answer"] is not None:
                require(report["model"] is not None,"missing model")
                supplied=[dict(id=k,**{p:f["rows"][ref][p] for p in ("scope","property","value")})
                          for k,ref in zip(keys,refs)]
                expected={k:f["rows"][f["ids"][k]]["value"] for k in case["want"]}
                require(row["supplied"]==supplied,"wrong model input")
                judged=d.judge(supplied,expected,row["answer"])
                require(all(row[k]==v for k,v in judged.items()),"answer metric mismatch")
            else:
                require(row["answer_exact"] is None and (report["model"] is None or "error" in row),
                        "unexplained missing answer")
            results[idx,arm]=set(keys)
    stats={p:{arm:d.summarize([r for r in rows if r["arm"]==arm and (p=="all" or r["p"]==p)])
              for arm in d.ARMS} for p in ("all","alpha","beta")}
    require(stats==report["stats"],"summary mismatch")
    changed=sum(results[n,"two-window"]!=results[n,"multiscale"] for n in range(1,len(cases)+1))
    require(changed==report["changed_sets"],"comparison mismatch")
    require(all(report[k]==v for k,v in d.verdict(stats["all"],changed,0).items()),"gate mismatch")
    return len(rows)


if __name__=="__main__":
    try:
        count=verify(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    except (ValueError,OSError,KeyError,TypeError,IndexError,AttributeError) as exc:
        sys.exit("Cannot verify: "+str(exc))
    print(f"Matched {count} selections and recomputed metrics. Not a signature or a rerun of model outputs or timing.")
