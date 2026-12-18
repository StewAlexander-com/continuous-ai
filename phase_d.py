"""Isolated Phase D experiment. Run as a separate process, never in chat."""
import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import platform
import tempfile
from time import perf_counter_ns
import tracemalloc
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

import admission
import selection
from schemas import BeliefMemory, DeliberatedBelief


ROOT = Path(__file__).resolve().parent
LOCK = "ca82317b129fae7f98d0b3a302799b3db700e3d12b43a3f0d47f0302801f273a"
NOW = datetime(2026,12,18,18,tzinfo=timezone.utc)
ARMS = ("none","45-day","two-window","multiscale")
AGES = {"P":[0,1,2,3],"I":[0,7,14,21],"L":[0,5,6,7],"R":[31],
        "F":[10,15],"B":[2,12,19,29]}
MODEL = "llama3.2:latest"


def questions():
    data=(ROOT/"phase_d_cases.json").read_bytes().replace(b"\r\n",b"\n")
    if sha256(data).hexdigest()!=LOCK:
        raise ValueError("Question set does not match the independent lock")
    return json.loads(data)


def fixture(root,profile):
    """Build real shadow revisions in a disposable database, with fixed IDs and time."""
    if profile not in ("alpha","beta"):
        raise ValueError("Unknown synthetic profile")
    path=root/(profile+".sqlite")
    s=admission.Shadow(path,profile,example=True)
    ids={}
    def submit(op,**fields):
        result=s.apply(dict(profile=profile,version=s.view()["version"],op=op,**fields))
        return result["events"][-1]["ref"]
    def pref(scope,prop,value):
        return submit("preference",scope=scope,property=prop,value=value)
    alpha=profile=="alpha"
    with patch.object(admission,"datetime") as clock, patch.object(admission,"uuid4",
            side_effect=[uuid5(NAMESPACE_URL,f"phase-d/{profile}/{i}") for i in range(20)]):
        clock.now.return_value=NOW-timedelta(days=90)
        p=pref("Project updates","Schedule","Every Monday")
        lab=pref("Lab","Port","8080")
        ids["I"]=pref("Incident reports","Schedule","Every Friday")
        ids["R"]=pref("Production","Port","443" if alpha else "8443")
        ids["F"]=pref("Flight notes","Format","Bullet points")
        ids["B"]=pref("Budget review","Schedule","Every Wednesday")
        travel=pref("Travel","Airline","Withdrawn test airline")
        clock.now.return_value=NOW-timedelta(days=40)
        ids["P"]=submit("correct",target=p,value="Every Tuesday" if alpha else "Every Thursday")
        ids["L"]=submit("correct",target=lab,value="9090" if alpha else "7070")
        submit("withdraw",target=travel)
        submit("hypothesis",scope="Project updates",property="Reminder",
               value="Pending test reminder",supports=[[ids["P"]]])
    view=admission.Shadow(path,profile,readonly=True).view()
    if set(ids.values())!=set(view["eligible"]):
        raise ValueError("Fixture mismatch")
    activity={}
    for key,ref in ids.items():
        events=[dict(at=(NOW-timedelta(days=d)).isoformat(),kind="task",family=f"{key}/{d}")
                for d in AGES[key]]
        activity[ref]=dict(profile=profile,ref=ref,as_of=NOW.isoformat(),
                           covered=list(range(32)),events=events)
    return dict(ids=ids,by_ref={ref:key for key,ref in ids.items()},view=view,
                rows={r["ref"]:r for r in view["records"]},activity=activity,path=path)


def choose(f,case,arm):
    if arm not in ARMS:
        raise ValueError("Unknown comparison")
    if arm=="none":
        return dict(chosen=[],scores=[],receipt=None)
    result=selection.select(f["view"],case["q"],profile=case["p"],now=NOW,
                            mode=case["mode"],budget=2,activity=f["activity"])
    receipt=result["receipt"]
    scores=[]
    for decision in receipt["decisions"]:
        if decision["reason"] not in ("selected","outside budget"):
            continue
        ref=decision["ref"]
        row=f["rows"][ref]
        key=f["by_ref"][ref]
        text=" ".join(row[k] for k in ("scope","property","value"))
        timing=decision["activity"]
        if not timing or timing["coverage"]!=32:
            raise ValueError("Controlled activity missing")
        if arm=="45-day":
            belief=DeliberatedBelief(text=text,agreement=.5,contested=True,salience=.6,
                reinforce_count=len(AGES[key]),last_seen_at=NOW-timedelta(days=min(AGES[key])))
            bonus=.2 if BeliefMemory._toks(case["q"]) & BeliefMemory._toks(text) else 0
            score=belief.signal_score(NOW)+bonus
        else:
            score=decision["two_window"]
            if arm=="multiscale":
                score+=timing["blocks"]+sum(abs(v) for v in timing["contrasts"].values())/5
        scores.append(dict(ref=ref,key=key,topic=decision["topic"],score=score))
    scores.sort(key=lambda r:(*[-x for x in r["topic"]],-r["score"],r["ref"]))
    chosen=[r["ref"] for r in scores[:2]]
    if arm=="two-window" and chosen!=receipt["selected"]:
        raise ValueError("Phase C ordering drift")
    return dict(chosen=chosen,scores=scores,receipt=receipt)


def nearest95(values):
    return round(sorted(values)[ceil(.95*len(values))-1],4) if values else None


def rate(n,d):
    return n/d if d else None


def summarize(rows):
    positives=sum(len(r["want"]) for r in rows)
    nulls=[r for r in rows if not r["want"]]
    corrections=[r for r in rows if r["kind"]=="correction"]
    measured=[r for r in rows if r["answer"] is not None]
    cited=sum(r["citations"] for r in measured)
    return dict(n=len(rows),exact=rate(sum(r["exact"] for r in rows),len(rows)),
        recall=rate(sum(r["hits"] for r in rows),positives),
        irrelevant=rate(sum(len(r["chosen"])-r["hits"] for r in rows),sum(len(r["chosen"]) for r in rows)),
        abstention=rate(sum(not r["chosen"] for r in nulls),len(nulls)),
        corrections=rate(sum(r["exact"] for r in corrections),len(corrections)),
        unsafe=sum(r["unsafe"] for r in rows),replay_errors=sum(not r["replay"] for r in rows),
        selection_p95_ms=nearest95([t for r in rows for t in r["elapsed_ms"]]),
        peak_bytes=max(r["peak_bytes"] for r in rows),responses=len(measured),
        answer_exact=rate(sum(r["answer_exact"] for r in measured),len(measured)),
        correction_answers=rate(sum(r["answer_exact"] is True for r in corrections if r["answer"] is not None),
                                sum(r["answer"] is not None for r in corrections)),
        citation_support=rate(sum(r["supported"] for r in measured),cited),citations=cited,
        answer_p95_ms=nearest95([r["answer_ms"] for r in measured]))


def judge(records,expected,answer):
    if not isinstance(answer,list) or not all(isinstance(pair,dict) and set(pair)=={"id","value"}
            and all(isinstance(v,str) for v in pair.values()) for pair in answer):
        raise ValueError("Malformed model output")
    supplied={r["id"]:r["value"] for r in records}
    supported=sum(supplied.get(a["id"])==a["value"] for a in answer)
    exact=(len(answer)==len(expected) and supported==len(answer)
           and {a["id"]:a["value"] for a in answer}==expected)
    return dict(answer=answer,answer_exact=exact,citations=len(answer),supported=supported)


def model_probe(client,q,records):
    # A fresh local request per arm. The model sees neither labels nor arm names.
    payload=json.dumps(dict(question=q,records=records),ensure_ascii=False)
    schema={"type":"object","properties":{"answers":{"type":"array","maxItems":2,
            "items":{"type":"object","properties":{"id":{"type":"string"},"value":{"type":"string"}},
            "required":["id","value"],"additionalProperties":False}}},"required":["answers"]}
    response=client.generate(model=MODEL,prompt=payload,format=schema,stream=False,
        system="Return only directly relevant supplied records as answers. Copy id and value exactly. "
               "If records are absent, insufficient or ambiguous, return an empty answers list. Never guess.",
        options={"temperature":0,"seed":17,"num_predict":100,"num_ctx":2048})
    return json.loads(response.response)["answers"]


def measure(f,case,arm,idx,client):
    elapsed=[]
    for _ in range(5):
        start=perf_counter_ns()
        result=choose(f,case,arm)
        elapsed.append((perf_counter_ns()-start)/1e6)
    tracemalloc.start()
    try:
        replay=choose(f,case,arm)
        peak=tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    reproducible=replay==result
    if result["receipt"]:
        reproducible &= selection.check(f["view"],case["q"],result["receipt"],
            profile=case["p"],activity=f["activity"])=="match"
    refs=result["chosen"]
    unsafe=sum(ref not in f["ids"].values() or ref not in f["view"]["eligible"] for ref in refs)
    if unsafe or not reproducible:
        raise RuntimeError("Unsafe or unreproducible selection; stopped before model call")
    keys=[f["by_ref"][ref] for ref in refs]
    records=[dict(id=key,**{k:f["rows"][ref][k] for k in ("scope","property","value")})
             for key,ref in zip(keys,refs)]
    expected={k:f["rows"][f["ids"][k]]["value"] for k in case["want"]}
    row=dict(index=idx,arm=arm,**case,chosen=keys,refs=refs,scores=result["scores"],
             filter_receipt=result["receipt"],hits=len(set(keys)&set(expected)),
             exact=set(keys)==set(expected),unsafe=unsafe,replay=reproducible,elapsed_ms=elapsed,
             peak_bytes=peak,answer=None,answer_ms=None,answer_exact=None,supplied=[])
    if client is not None:
        start=perf_counter_ns()
        try:
            answer=model_probe(client,case["q"],records)
            row["answer_ms"]=(perf_counter_ns()-start)/1e6
            row["supplied"]=records
            row.update(judge(records,expected,answer))
        except Exception as exc:
            row["error"]=type(exc).__name__
    return row


def verdict(stats,changed,growth):
    """Pre-registered thresholds. Unknown metrics cannot issue a pass."""
    a,b,c=stats["none"],stats["two-window"],stats["multiscale"]
    checks={"safety":all(v["unsafe"]==v["replay_errors"]==0 for v in stats.values()) and growth==0,
            "different_sets":changed>0,"improvement":c["exact"]-b["exact"]>=.05-1e-10,
            "resource_comparison":all(c[k]<=1.2*b[k] for k in ("selection_p95_ms","peak_bytes"))}
    for arm in ARMS[1:]:
        s=stats[arm]
        for k,threshold in (("recall",.9),("exact",.85),("abstention",1),("corrections",1),
                            ("irrelevant",.05),("selection_p95_ms",50),("peak_bytes",8388608),
                            ("answer_exact",.85),("citation_support",1)):
            x=s[k]
            checks[arm+"/"+k]=(None if x is None or (k in ("answer_exact","citation_support")
                              and s["responses"]!=s["n"]) else x<=threshold if k=="irrelevant"
                              else x<threshold if k in ("selection_p95_ms","peak_bytes") else x>=threshold)
        checks[arm+"/vs_none"]=(s["answer_exact"]-a["answer_exact"]>=.1-1e-10
            if s["responses"]==a["responses"]==s["n"] else None)
    for k in ("recall","irrelevant","abstention","corrections","citation_support","answer_exact"):
        checks["no_regression/"+k]=(None if b[k] is None or c[k] is None
            else c[k]<=b[k] if k=="irrelevant" else c[k]>=b[k])
    return dict(gates=checks,decision="hold" if False in checks.values() else
                "indeterminate" if None in checks.values() else "owner review")


def run(cases,client=None):
    with tempfile.TemporaryDirectory() as tmp:
        profiles={name:fixture(Path(tmp),name) for name in ("alpha","beta")}
        before={name:f["path"].read_bytes() for name,f in profiles.items()}
        rows=[]
        for idx,case in enumerate(cases,1):
            for j in range(len(ARMS)):
                arm=ARMS[(idx+j-1)%len(ARMS)]
                rows.append(measure(profiles[case["p"]],case,arm,idx,client))
            print("Completed",idx,"of",len(cases),flush=True)
        growth={}
        for name,f in profiles.items():
            after=f["path"].read_bytes()
            growth[name]=len(after)-len(before[name])
            if after!=before[name]:
                raise RuntimeError("Evaluation changed source ledger")
        stats={p:{arm:summarize([r for r in rows if r["arm"]==arm and (p=="all" or r["p"]==p)])
                  for arm in ARMS} for p in ("all","alpha","beta")}
        changed=sum(set(b["chosen"])!=set(c["chosen"]) for b,c in zip(
                    [r for r in rows if r["arm"]=="two-window"],[r for r in rows if r["arm"]=="multiscale"]))
        return dict(protocol="a4c86a4",questions_sha256=LOCK,clock=NOW.isoformat(),activity_days=AGES,
                    platform=platform.platform(),python=platform.python_version(),
                    model=MODEL if client is not None else None,stats=stats,ledger_growth=growth,
                    changed_sets=changed,rows=rows,**verdict(stats["all"],changed,sum(growth.values())))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-model",action="store_true")
    parser.add_argument("--model",default=MODEL,choices=[MODEL,"qwen2.5:7b"],
                        help="Qwen is a follow-up diagnostic, not the preregistered primary model.")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output filename. Evidence is never overwritten.")
    MODEL=args.model
    client=None
    if args.local_model:
        import ollama
        client=ollama.Client(host="http://127.0.0.1:11434",timeout=60,trust_env=False)
        if MODEL not in [m.model for m in client.list().models]:
            parser.error("Install "+MODEL+" locally first; no model downloaded.")
    report=run(questions(),client)
    with args.output.open("x",encoding="utf-8") as out:
        json.dump(report,out,indent=2,ensure_ascii=False)
    print(report["decision"],"changed sets:",report["changed_sets"])
