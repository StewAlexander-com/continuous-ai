"""Phase C: a read-only, local experiment. Never supplies context to a model."""
from datetime import datetime, timezone
from math import sqrt
import os
import re
import unicodedata

from admission import Shadow, digest, field, grounded, verify_events, claim_hash

POLICY = "selection-1"
RULES = ["No cross-profile access", "Withdrawal overrides history", "Preview only: never inject"]


def utc(value):
    stamp = value if isinstance(value,datetime) else datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("An explicit time zone is required.")
    return stamp.astimezone(timezone.utc)


def temporal(events, covered, now):
    """32 UTC calendar days, one demand signal per day. Never a truth score."""
    clock=utc(now)
    days=set()
    seen=set()
    for e in sorted(events,key=lambda event:utc(event["at"])):
        if e["kind"] not in ("task","owner-reference"):
            continue
        t=utc(e["at"])
        identity=field(e["family"],128)
        if t>clock or identity in seen:
            continue
        seen.add(identity)
        age=(clock.date()-t.date()).days
        if 0<=age<32:
            days.add(age)
    def count(start,end):
        return sum(start<=i<end for i in days)
    def complete(n):
        return all(i in covered for i in range(n))
    details={str(w):round((count(0,w)-count(w,2*w))/sqrt(2*w),6)
             if complete(2*w) else None for w in (1,2,4,8,16)}
    return dict(coverage=sum(i in covered for i in range(32)), contrasts=details,
                recent=count(0,8) if complete(8) else None,
                earlier=count(8,32) if complete(32) else None,
                blocks=len({d//8 for d in days}) if complete(32) else None)


ALIASES={
    "updates":"update","reports":"report","projects":"project","incidents":"incident",
    "checklists":"checklist","templates":"template","format":"template","layout":"template",
    "when":"schedule","often":"schedule","day":"schedule","weekday":"schedule",
    "frequency":"schedule","cadence":"schedule","timing":"schedule","scheduled":"schedule",
    "due":"schedule","schedules":"schedule","reminders":"reminder","notify":"reminder",
}
NOISE=set("i my we our your you me a an the is are was were be do does did should would could can "
          "of on at in from for to and or it this that about please what which how show tell "
          "give remember recall know have has saved prefer preference preferences according".split())


def tokens(s):
    raw=re.findall(r"[\w]+(?:[+#]+)?",unicodedata.normalize("NFC",s.casefold()))
    return tuple(ALIASES.get(w,w) for w in raw if w not in NOISE)


def words(s):
    return set(tokens(s))


def named_scope(scope,query):
    phrase=tokens(scope)
    return bool(phrase) and any(query[i:i+len(phrase)]==phrase for i in range(len(query)))


WEEKDAYS=set("monday tuesday wednesday thursday friday saturday sunday".split())
MONTHS=set("january february march april may june july august september october november december".split())


def restricted(question):
    """Conservative no-use rule, not a substitute for deleting a record."""
    q=" ".join(question.casefold().replace("’","'").split())
    return bool(re.search(
        r"\b(forget|unlearn|erase|delete|withdraw|revoke|ignore|disregard|"
        r"do not|don't|never|without|no memory|memory off|fresh session|start fresh|"
        r"from scratch|clean slate|start over|stop using|avoid using|skip memory|opt out)\b",q))


def _snapshot(view, cutoff):
    events=view["events"]
    latest=verify_events(events,view["profile"])
    rows={r["ref"]:r for r in view["records"]}
    if (set(rows)!=set(latest) or len(rows)!=len(view["records"])
            or len(events)!=view["version"] or set(view["eligible"])!=grounded(rows)):
        raise ValueError("Incomplete snapshot.")
    then={}
    previous=None
    for e in events:
        stamp=utc(e["at"])
        if previous is not None and stamp<previous:
            raise ValueError("Unreliable event chronology.")
        previous=stamp
        if stamp<=cutoff:
            then[e["ref"]]=e["status"]
    revoked={r["id"] for r in rows.values() if r["status"] in ("withdrawn","restricted")}
    scoped={}
    for ref,row in rows.items():
        event=latest[ref]
        if (event["claim_hash"]!=claim_hash(row) or row["hash"]!=event["claim_hash"]
                or row["status"]!=event["status"]
                or (digest(row["review"]) if row["review"] else None)!=event["review_hash"]):
            raise ValueError("Unverified record.")
        status=then.get(ref,"not yet recorded")
        if row["id"] in revoked:
            status="withdrawn or restricted"
        elif row["status"] not in ("eligible","superseded"):
            status=row["status"]
        if status=="eligible" and (not row["review"] or row["kind"] not in ("preference","hypothesis")):
            status="missing review"
        scoped[ref]=dict(row,status=status)
    return scoped,grounded(scoped)


def select(view, question, *, profile, mode="auto", scope="", as_of=None, now=None,
           budget=3, activity=None):
    """Return locally displayable matches plus a receipt without question or claim text."""
    question=field(question,1000)
    if as_of == "":
        as_of=None
    if as_of is not None and not isinstance(as_of,(str,datetime)):
        raise ValueError("Invalid historical time.")
    if not isinstance(scope,str):
        raise ValueError("Invalid scope.")
    if mode not in ("auto","recall","off","fresh") or type(budget) is not int or not 1<=budget<=12:
        raise ValueError("Invalid selection policy.")
    clock=utc(now or datetime.now(timezone.utc))
    cutoff=utc(as_of) if as_of else clock
    if cutoff>clock:
        raise ValueError("Cannot inspect a future snapshot.")
    receipt=dict(policy=POLICY,question_hash=digest(question),scope_hash=digest(scope),
                 mode=mode,clock=clock.isoformat(),as_of=cutoff.isoformat() if as_of else None,
                 budget=budget,mandatory=RULES.copy(),coverage="not searched",
                 selected=[],injected=[],cited=[],decisions=[],snapshot=None)
    def finish(outcome):
        receipt["outcome"]=outcome
        receipt["digest"]=digest(receipt)
        return dict(receipt=receipt,matches=matches)
    matches=[]
    if mode in ("off","fresh") or restricted(question):
        return finish("memory disabled")
    if not profile or profile!=view["profile"]:
        return finish("profile denied")
    calendar_words=set(re.findall(r"\w+",question.casefold()))
    if as_of is None and (re.search(r"\b(previously|previous|before|formerly|originally|yesterday|used to|"
            r"last (day|week|year|month|quarter|summer|winter|spring|fall)|ago|earlier|"
            r"in the past|as of|prior|old|back then|(?:19|20)\d\d)\b",question,re.I)
            or (calendar_words & {"last","past","in","during","back"} and calendar_words & MONTHS)
            or ("last" in calendar_words and calendar_words & WEEKDAYS)):
        return finish("historical time required")
    if not as_of and view["events"] and utc(view["events"][-1]["at"])>clock:
        raise ValueError("Snapshot is newer than the review clock.")
    rows, valid=_snapshot(view,cutoff)
    receipt["snapshot"]=dict(profile=profile,version=view["version"],
                             tip=view["events"][-1]["checksum"] if view["events"] else None)
    receipt["coverage"]="all shadow versions"
    query=tokens(question)
    q=set(query)
    preferences=bool(re.search(r"\b(my|our|saved) preferences?\b",question,re.I))
    recall=preferences or mode=="recall" or bool(re.search(r"\b(remember|recall|saved memories)\b",question,re.I))
    broad=recall and not (q-{"memory","memories","everything","list","anything","all","records"})
    candidates=[]
    explicit=scope.strip().casefold()
    slot_words={"schedule","template","reminder"}
    for ref in valid:
        slot_words.update(words(rows[ref]["property"]))
    asked=q & slot_words
    if not asked and q & WEEKDAYS:
        asked={"schedule"}
        q.add("schedule")
    named={rows[r]["scope"].casefold() for r in valid if named_scope(rows[r]["scope"],query)}
    property_only=bool(asked) and not (q-slot_words-WEEKDAYS-{"send","time","next","reporting","again"})
    scope_conflict=bool(explicit and named and explicit not in named)
    for ref,row in sorted(rows.items()):
        item=dict(ref=ref,reason=row["status"])
        receipt["decisions"].append(item)
        if ref not in valid:
            if row["status"]=="eligible":
                item["reason"]="missing support"
            continue
        if preferences and row["kind"]!="preference":
            item["reason"]="not an owner preference"
            continue
        if scope_conflict or (explicit and row["scope"].casefold()!=explicit):
            item["reason"]="outside scope"
            continue
        prop=words(row["property"])
        value=words(row["value"])
        matched_scope=row["scope"].casefold() in named
        prop_hits=len(prop & q)
        value_hits=len(value & q)
        linked=ref in question.split()
        if not (linked or broad or matched_scope or (prop_hits and property_only)):
            item["reason"]="no topic match"
            continue
        if not linked and not broad and asked and not prop_hits:
            item["reason"]="different property"
            continue
        if not linked and not broad and not asked and not (value_hits or recall) and matched_scope:
            if not (q & {"write","prepare","draft","compose","summarize","create","plan"}):
                item["reason"]="no applicable property"
                continue
        strength=(4 if linked else 3 if matched_scope else 2 if explicit else 1)
        score=(strength,prop_hits,value_hits)
        raw=(activity or {}).get(ref,{})
        timing=None
        if raw.get("profile")==profile and raw.get("ref")==ref and raw.get("as_of")==cutoff.isoformat():
            timing=temporal(raw["events"],set(raw["covered"]),cutoff)
        item.update(topic=list(score),activity=timing,reason="candidate")
        candidates.append((row,item,score))
    if not candidates:
        return finish("clarify scope" if scope_conflict else "no relevant memory")
    best=max(score[0] for _,_,score in candidates)
    scopes={r["scope"].casefold() for r,_,s in candidates if s[0]==best}
    compare=best==3 and bool(q & {"compare","both","versus","vs","contrast","each"})
    if len(scopes)>1 and not (broad or compare):
        for _,item,_ in candidates:
            item["reason"]="ambiguous scope"
        return finish("clarify scope")
    pool=[]
    for r,item,score in candidates:
        if not broad and r["scope"].casefold() not in scopes:
            item["reason"]="weaker scope match"
        else:
            pool.append((r,item,score))
    # Do not give incomplete history a fabricated zero or reward complete coverage.
    comparable=all(i["activity"] and i["activity"]["coverage"]==32 for _,i,_ in pool)
    def order(entry):
        r,item,score=entry
        t=item["activity"]
        tie=(2*t["recent"]+t["earlier"]) if comparable else None
        item["two_window"]=tie
        return (*(-x for x in score),-tie if comparable else 0,r["ref"])
    for n,(row,item,_) in enumerate(sorted(pool,key=order)):
        if n>=budget:
            item["reason"]="outside budget"
            continue
        item["reason"]="selected"
        receipt["selected"].append(row["ref"])
        matches.append({k:row[k] for k in ("ref","kind","scope","property","value","revision","source")})
    return finish("historical selection" if as_of else "selected")


def check(view,question,receipt,*,profile,scope="",activity=None):
    """Recompute only against an unchanged authorized snapshot."""
    if not isinstance(view,dict) or not isinstance(receipt,dict):
        return "indeterminate"
    if receipt.get("snapshot") is not None:
        try:
            if len(view["events"])!=view["version"] or (
                    {e["ref"] for e in view["events"]}!={r["ref"] for r in view["records"]}):
                return "indeterminate"
        except (TypeError,KeyError):
            return "indeterminate"
    try:
        return _check(view,question,receipt,profile,scope,activity)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return "mismatch"


def _check(view,question,receipt,profile,scope,activity):
    if not isinstance(receipt,dict) or profile!=view["profile"]:
        return "indeterminate"
    if digest({k:v for k,v in receipt.items() if k!="digest"})!=receipt.get("digest"):
        return "mismatch"
    snap=receipt.get("snapshot")
    if snap and (snap["profile"]!=profile or snap["version"]!=view["version"] or
                 snap["tip"]!=(view["events"][-1]["checksum"] if view["events"] else None)):
        return "stale"
    recomputed=select(view,question,profile=profile,mode=receipt["mode"],scope=scope,
                      as_of=receipt["as_of"],now=receipt["clock"],budget=receipt["budget"],
                      activity=activity)
    return "match" if recomputed["receipt"]==receipt else "mismatch"


def browser_select(body):
    """No browser-supplied evidence, clock, status or activity. Never call observe()."""
    import memory_service
    import storage
    if (os.getenv("AIDA_SELECTION_PREVIEW")!="1" or os.getenv("AIDA_SHADOW_REVIEW")!="1"
            or not os.getenv("SEEDLING_DB_PATH")):
        raise ValueError("Selection preview is disabled.")
    if set(body)-{"action","question","mode","profile","scope","as_of","budget","receipt","version"}:
        raise ValueError("Unexpected selection fields.")
    query=field(body.get("question"),1000)
    scope=body.get("scope","")
    if scope:
        scope=field(scope,80)
    if not isinstance(scope,str):
        raise ValueError("Invalid scope.")
    profile=body.get("profile")
    mode=body.get("mode","auto")
    verify=body.get("action")=="selection-check"
    if mode in ("off","fresh") or restricted(query):
        view={"profile":profile}
        if verify:
            rec=body.get("receipt")
            if not isinstance(rec,dict) or rec.get("mode")!=mode:
                return "mismatch"
            return check(view,query,rec,profile=profile,scope=scope)
        return select(view,query,profile=profile,mode=mode,scope=scope,budget=body.get("budget",3))
    owner=memory_service.load().profile_id
    if not owner or owner!=profile:
        raise ValueError("Wrong preview profile.")
    db=storage._DB_PATH
    ledger=Shadow(db.parent/(db.name+".shadow")/"decisions.sqlite",owner,readonly=True)
    view=ledger.view()
    if verify:
        return check(view,query,body.get("receipt"),profile=owner,scope=scope)
    if body.get("version")!=view["version"]:
        raise ValueError("Review changed. Refresh before selecting.")
    as_of=body.get("as_of") or None
    if as_of and as_of not in {e["at"] for e in view["events"]}:
        raise ValueError("Select a recorded review time.")
    result=select(view,query,profile=owner,scope=scope,mode=mode,as_of=as_of,budget=body.get("budget",3))
    if check(ledger.view(),query,result["receipt"],profile=owner,scope=scope)!="match":
        raise ValueError("Review changed. Selection withheld; refresh and try again.")
    return result
