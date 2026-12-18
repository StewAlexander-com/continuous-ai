"""Phase A: stable claim handles and attributed origins, not an admission verdict."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from uuid import NAMESPACE_URL, uuid5

SCHEMA = 1
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
KINDS = {"user-entry", "user-directive", "user-correction", "model-summary",
         "deliberation", "inferred", "reflection", "collaborative", "document",
         "conflict-resolution", "unknown", "legacy"}


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def stable(*parts):
    return uuid5(NAMESPACE_URL, "aida/phase-a/" + canonical(parts)).hex


def iso(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value))
        if dt.tzinfo is not None:
            return dt.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def event(kind, ref, when):
    return {"kind":kind if kind in KINDS else "unknown",
            "ref":ref or None, "at":iso(when)}


def start(kind, ref, when, *, legacy=False):
    source = event(kind,ref,when)
    return {"schema":SCHEMA, "legacy":legacy, "imported":False, "revision":1,
            "origin":source, "current":dict(source), "last_support":None}


def fact_kind(ref):
    if ref=="user:direct":
        return "user-entry"
    if ref in ("user:correction","persona-correction"):
        return "user-correction"
    return "user-directive" if ref else "unknown"


def belief_kind(source):
    if source.startswith("document:"):
        return "document"
    return source if source in {"deliberation","inferred","reflection","collaborative"} else "unknown"


def revise(record, kind, ref, when):
    p = record.provenance
    record.provenance = dict(p, revision=p["revision"]+1, current=event(kind,ref,when),
                             last_support=None)


def support(record, kind, ref, when):
    record.provenance = dict(record.provenance, last_support=event(kind,ref,when))


def check(p):
    if (not isinstance(p,dict) or set(p)!={"schema","revision","legacy","imported",
            "origin","current","last_support"} or type(p["schema"]) is not int
            or p["schema"]!=SCHEMA or type(p["revision"]) is not int or p["revision"]<1
            or type(p["legacy"]) is not bool or type(p["imported"]) is not bool):
        raise ValueError("Invalid memory provenance header")
    for key in ("origin","current","last_support"):
        v=p[key]
        if key=="last_support" and v is None:
            continue
        if (not isinstance(v,dict) or set(v)!={"kind","ref","at"}
                or not isinstance(v["kind"],str) or v["kind"] not in KINDS
                or (v["ref"] is not None and (not isinstance(v["ref"],str)
                    or len(v["ref"])>200 or not v["ref"].isprintable()))
                or (v["at"] is not None and (not isinstance(v["at"],str) or not iso(v["at"])))):
            raise ValueError("Invalid memory source")
    if p["revision"]==1 and p["current"]!=p["origin"]:
        raise ValueError("Unexplained source change")


def upgrade(raw, family, scope, duplicates):
    """Old records: assign repeatable IDs before dataclass clock/UUID defaults.
    Only truly indistinguishable copies need an occurrence counter. No DB write.
    """
    item=dict(raw)
    ref_key="thread_id" if family=="thread" else "source_thread_id"
    label={"thread":"timestamp","fact":"promoted_at","belief":"formed_at"}[family]
    id_key="thread_id" if family=="thread" else "id"
    if "provenance" not in item:
        ref=item.get(ref_key) or ""
        when=iso(item.get(label))
        if family=="belief" and "source" not in item:
            item["source"]="unknown"
        if not item.get(id_key):
            if family=="thread":
                raise ValueError("Missing thread identifier")
            seed=stable(scope,family,ref,item.get(label),item.get("kind"),item.get("text"))
            count=duplicates.get(seed,0)
            duplicates[seed]=count+1
            item[id_key]=stable(seed,count)
        item["provenance"]=start("legacy" if ref else "unknown",ref,when,legacy=True)
    check(item["provenance"])
    if not isinstance(item.get(id_key),str) or not ID.fullmatch(item[id_key]):
        raise ValueError("Invalid memory identifier")
    # Never let dataclass defaults silently substitute the current time.
    item[label] = iso(item.get(label))
    if family=="belief":
        item["last_seen_at"]=iso(item.get("last_seen_at"))
    return item


def check_state(state):
    if state.profile_id and not re.fullmatch("[0-9a-f]{32}",state.profile_id):
        raise ValueError("Invalid profile identifier")
    seen=set()
    for family,pool in (("fact",state.persona.facts),
                        ("belief",state.beliefs.beliefs+state.beliefs.archived),
                        ("thread",state.thread_deltas)):
        for item in pool:
            mid=item.thread_id if family=="thread" else item.id
            if not isinstance(mid,str) or not ID.fullmatch(mid) or (family,mid.casefold()) in seen:
                raise ValueError("Duplicate or invalid "+family+" identity")
            seen.add((family,mid.casefold()))
            check(item.provenance)
            p = item.provenance
            origin = p["origin"]
            if p["legacy"]:
                expected = "legacy" if origin["ref"] else "unknown"
            elif family == "fact":
                expected = fact_kind(origin["ref"])
            elif family == "belief":
                expected = belief_kind(item.source)
            else:
                expected = "model-summary"
            if origin["kind"] != expected:
                raise ValueError("Inconsistent "+family+" source kind")
            if p["revision"] > 1:
                allowed = {"fact":{"user-correction"}, "thread":set(),
                           "belief":{"deliberation","inferred","reflection","collaborative",
                                     "document","conflict-resolution","unknown"}}
                if p["current"]["kind"] not in allowed[family]:
                    raise ValueError("Invalid "+family+" revision source")
            attribution = item.provenance["current" if family=="fact" else "origin"]
            ref = item.thread_id if family=="thread" else item.source_thread_id
            if attribution["ref"] != (ref or None):
                raise ValueError("Inconsistent "+family+" attribution")
            stamp = (item.thread_id and item.timestamp if family=="thread" else
                     item.promoted_at if family=="fact" else item.formed_at)
            if iso(stamp) != attribution["at"]:
                raise ValueError("Inconsistent "+family+" timestamp")


def inspect(item, family, scope, status):
    mid=item.thread_id if family=="thread" else item.id
    value=item.insight_gained if family=="thread" else item.text
    return dict(item.provenance, record_id=family+":"+mid, profile_id=scope or None,
                recorded_source=getattr(item,"source",None),
                source_status=("imported attribution" if item.provenance["imported"] else
                               "legacy attribution" if item.provenance["legacy"] else
                               "recorded" if item.provenance["current"]["ref"] else "unknown"),
                status=status, review="not established by provenance",
                claim_sha256=sha256(value.encode("utf-8")).hexdigest())
