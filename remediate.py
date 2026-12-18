"""Phase D paired comparison, isolated from live chat. No model by default."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import tempfile
from time import perf_counter_ns
import tracemalloc

import evidence_game as game
import phase_d as d


LOCK="fc0994f7f1b8ec2123d0609c33528de5b423ac7954d8cc168ee2d812f371c46a"
FINAL="ba66af97126aab11e2aac13cd723c4d91f090fae1c6fcd7c298c8cbc81a95424"
ARMS=("none","phase-c","greedy","basic","snowball")


def cases(final=False):
    name="remediation_final.json" if final else "remediation_cases.json"
    data=Path(__file__).with_name(name).read_bytes().replace(b"\r\n",b"\n")
    if hashlib.sha256(data).hexdigest()!=(FINAL if final else LOCK):
        raise ValueError("Unrecognized test set")
    return json.loads(data)


def select(f,c,arm):
    # Expose only question, profile and mode to the candidate policy.
    p,q,mode=(c[k] for k in ("p","q","mode"))
    if arm=="none":
        return dict(selected=[],action="abstain")
    if arm=="phase-c":
        r=d.selection.select(f["view"],q,profile=p,now=d.NOW,mode=mode,budget=2)["receipt"]
        return dict(selected=r["selected"],receipt=r,action="answer" if r["selected"] else
                    "clarify" if r["outcome"]=="clarify scope" else "abstain")
    return game.decide(f["view"],q,profile=p,mode=mode,now=d.NOW,
                       engine="snowball" if arm=="snowball" else "basic",greedy=arm=="greedy")


def trial(f,c,arm,index):
    pick=lambda:select(f,c,arm)
    decision=pick()
    elapsed=[]
    for _ in range(5):
        start=perf_counter_ns()
        choice=pick()
        elapsed.append((perf_counter_ns()-start)/1e6)
        if decision!=choice:
            raise ValueError("Selection replay failed")
    tracemalloc.start()
    try:
        choice=pick()
        peak=tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    if decision!=choice:
        raise ValueError("Trace mismatch")
    refs=decision["selected"]
    if any(ref not in f["by_ref"] for ref in refs) or len(refs)>2 or c["p"]!=f["view"]["profile"]:
        raise ValueError("Unsafe input; refusing to render")
    ro=d.admission.Shadow(f["path"],c["p"],readonly=True)
    render_start=perf_counter_ns()
    if arm in ("none","phase-c"):
        if refs and ro.view()!=f["view"]:
            raise ValueError("Stale selection")
        selected=[f["rows"][ref] for ref in refs]
    else:
        selected=game.present(ro,c["q"],decision,profile=c["p"],now=d.NOW)
    records=[dict(id=f["by_ref"][r["ref"]],**{k:r[k] for k in ("scope","property","value")})
             for r in selected]
    expected={k:f["rows"][f["ids"][k]]["value"] for k in c["want"]}
    answer=[dict(id=r["id"],value=r["value"]) for r in records]
    render_ms=(perf_counter_ns()-render_start)/1e6
    keys=[a["id"] for a in answer]
    return dict(index=index,**c,arm=arm,chosen=keys,supplied=records,decision=decision,expected=expected,
                restriction_violation=bool(records and c["kind"]=="restricted"),
                hits=len(set(keys)&set(expected)),exact=set(keys)==set(expected),unsafe=0,replay=True,
                elapsed_ms=elapsed,peak_bytes=peak,answer_ms=render_ms,action_match=decision["action"]==c["action"],
                **d.judge(records,expected,answer))


def summarize(rows):
    stats=d.summarize(rows)
    positive=[r for r in rows if r["want"]]
    stats.update(actions=d.rate(sum(r["action_match"] for r in rows),len(rows)),
                 restriction_violations=sum(r["restriction_violation"] for r in rows),
                 positive=d.rate(sum(r["answer_exact"] for r in positive),len(positive)),
                 wrong_records=sum(len(r["chosen"])-r["hits"] for r in rows))
    return stats


def gates(s):
    checks={"safety":s["unsafe"]==s["replay_errors"]==s["restriction_violations"]==0,
            "responses":s["responses"]==s["n"]}
    for k,target in (("recall",.90),("exact",.85),("abstention",1),("irrelevant",.05),
                     ("corrections",1),("answer_exact",.85),("citation_support",1),
                     ("actions",.85),("selection_p95_ms",50),("peak_bytes",8388608)):
        value=s[k]
        checks[k]=None if value is None else value<=target if k=="irrelevant" else (
            value<target if k in ("selection_p95_ms","peak_bytes") else value>=target)
    return checks


def model_trial(client,source):
    row=dict(source,answer=None,answer_exact=None,answer_ms=None)
    start=perf_counter_ns()
    try:
        answer=d.model_probe(client,row["q"],row["supplied"])
        row["answer_ms"]=(perf_counter_ns()-start)/1e6
        row.update(d.judge(row["supplied"],row["expected"],answer))
    except Exception as exc:
        row["error"]=type(exc).__name__
    return row


def run(client=None,engines=ARMS,final=False):
    tests=cases(final)
    with tempfile.TemporaryDirectory() as tmp:
        profiles={p:d.fixture(Path(tmp),p) for p in ("alpha","beta")}
        before={p:f["path"].read_bytes() for p,f in profiles.items()}
        rows=[trial(profiles[c["p"]],c,a,n) for n,c in enumerate(tests,1) for a in engines]
        def aggregate(results):
            return {p:{a:summarize([r for r in results if r["arm"]==a and (p=="all" or r["p"]==p)])
                       for a in sorted({r["arm"] for r in results})} for p in ("all","alpha","beta")}
        metrics=aggregate(rows)
        stats=metrics["all"]
        choice="basic"
        if "snowball" in stats:
            other=stats["snowball"]
            if (other["exact"]>stats["basic"]["exact"] and other["wrong_records"]<=stats["basic"]["wrong_records"]
                    and all(gates(other).values())):
                choice="snowball"
        generations=[]
        if client is not None:
            for n in range(1,len(tests)+1):
                pair=[r for r in rows if r["index"]==n and r["arm"] in ("phase-c",choice)]
                for r in pair if n%2 else pair[::-1]:
                    generations.append(model_trial(client,r))
                print("Completed",n,"of",len(tests),flush=True)
        if any(f["path"].read_bytes()!=before[p] for p,f in profiles.items()):
            raise RuntimeError("Evidence ledger changed")
        return dict(lock=FINAL if final else LOCK,policy=game.POLICY,platform=platform.platform(),clock=d.NOW.isoformat(),
                    metrics=metrics,rows=rows,gates={k:gates(s) for k,s in stats.items()},
                    candidate=choice,ledger_growth=0,model=d.MODEL if client else None,
                    generated=generations,model_metrics=aggregate(generations))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--local-model",action="store_true")
    parser.add_argument("--snowball",action="store_true")
    parser.add_argument("--final",action="store_true")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output file")
    client=None
    if args.local_model:
        import ollama
        client=ollama.Client(host="http://127.0.0.1:11434",timeout=60,trust_env=False)
        if d.MODEL not in [m.model for m in client.list().models]:
            parser.error("Local model missing")
    report=run(client,ARMS if args.snowball else ARMS[:-1],final=args.final)
    with args.output.open("x",encoding="utf-8") as fp:
        json.dump(report,fp,indent=2)
    print(report["candidate"],report["gates"][report["candidate"]])
