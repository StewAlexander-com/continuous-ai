"""Read-only English owner-preference lookup. Not part of the live chat path."""
from functools import lru_cache
import re
import unicodedata

from admission import digest, field
from selection import restricted, utc, _snapshot, WEEKDAYS

POLICY="grounded-v2"
LIMIT=2
ALIASES={
    "schedule":"when day weekday days weekdays often frequency timing cadence due scheduled schedules timetable weekly recurring regularly recurrence deadline deadlines",
    "format":"formatting layout structure styling style organized organise organize arrangement paragraphs bullets",
    "port":"ports",
    "production":"prod",
    "lab":"labs laboratory laboratories",
    "review":"reviews reviewing reviewed",
    "report":"reports reporting",
    "project":"projects",
    "update":"updates updating",
    "flight":"flights",
    "note":"notes",
    "incident":"incidents",
    "budget":"budgets",
}
MAP={v:k for k,values in ALIASES.items() for v in values.split()}
MAP.update({v:"schedule" for v in WEEKDAYS})
MAP.update({v+"s":"schedule" for v in WEEKDAYS})
PHRASES=[
    (r"\b(?:lay|laid|laying)\s+out\b","format"),
    (r"\b(?:lay|laid) (.{1,60}?) out\b",r"format \1"),
    (r"\b(?:review|reviewing|reviewed) (?:the|our|my|a) (\w+)\b",r"\1 review"),
    (r"\b(?:status|progress) (?:update|updates|report|reports|bulletins?)\b","update"),
    (r"\b(?:day of (?:the )?week|how frequently|what time)\b","schedule"),
    (r"\b(?:bullet points?|numbered lists?)\b","format"),
]
# If only a property is named, distinguish genuine underspecification from an
# unrelated subject. An unknown content word must not authorize a lookup.
FUNCTION=set(("a an the my mine your our for from and both or of to with at in on is are were was "
              "i we which what how do does did should would could can you tell me give remind "
              "please about it this that those these have has saved use using choose set again "
              "supposed number numbers send sends sent need usually usual current currently "
              "normal preferred prefer preference preferences recall remember show list confirm "
              "time weekly next go out each apply configured default selected value values one "
              "still now correct new wanted want going between enter input set choose setting "
              "configuration configure connection network server connect address environment "
              "send submit publish filing file update pick need meant weekly regular").split())


@lru_cache(maxsize=1)
def english():
    import snowballstemmer
    return snowballstemmer.stemmer("english")


def normalize(text,engine):
    text=unicodedata.normalize("NFKC",text).casefold().replace("’","'")
    for pattern,value in PHRASES:
        text=re.sub(pattern,value,text)
    raw=re.findall(r"[\w]+(?:[+#]+)?",re.sub(r"'s\b","",text))
    result=[]
    for token in raw:
        word=MAP.get(token,token)
        if engine=="snowball" and word.isalpha():
            word=english().stemWord(word)
        result.append(word)
    return tuple(result)


def contains(query,phrase):
    return bool(phrase) and any(query[n:n+len(phrase)]==phrase for n in range(len(query)))


def mentions(query,phrase):
    """Recognize modifier + head and head + prepositional complement, not arbitrary token overlap."""
    if contains(query,phrase):
        return True
    if len(phrase)<2:
        return False
    for i,word in enumerate(query[:-1]):
        if word!=phrase[-1] or query[i+1] not in {"about","on","for","from","of","regarding"}:
            continue
        j=i+2
        while j<len(query) and query[j] in {"the","our","my","a","an"}:
            j+=1
        if query[j:j+len(phrase)-1]==phrase[:-1]:
            return True
    return False


def incompatible(question,prop):
    """Strong alternate senses veto an otherwise literal slot match."""
    if prop=="port":
        return bool(re.search(r"\b(usb|hdmi|thunderbolt|charging|charger|serial|displayport|"
                              r"connector|socket wrench|harbou?r|seaport|cruise|cargo|dock|wine)\b",question))
    if prop=="format":
        return bool(re.search(r"\b(format|erase|wipe)\s+(?:(?:the|my|a|an)\s+)?(?:disk|drive|usb|card)\b",question))
    return False


def worlds(rows,question,engine):
    """Competing complete citation bundles. Return no world without a topic."""
    query=normalize(question,engine)
    scopes={k:normalize(v["scope"],engine) for k,v in rows.items()}
    props={k:normalize(v["property"],engine) for k,v in rows.items()}
    named={r for r in rows if mentions(query,scopes[r])}
    q=question.casefold()
    requested={r for r in rows if contains(query,props[r]) and
               not incompatible(q,rows[r]["property"].casefold())}
    # A restrictive focus overrides entities mentioned as background, not
    # lifecycle gates or explicit instructions against a memory lookup.
    focus=re.split(r"\b(?:only|just|specifically|solely)\b",q)[-1]
    if focus!=q:
        focused=normalize(focus,engine)
        relevant={r for r in named if mentions(focused,scopes[r])}
        if relevant:
            named=relevant
    matches=sorted(named & requested)
    if named and not requested and re.search(r"\b(remember|recall|preferences|saved settings)\b",q):
        vocabulary=set(normalize(" ".join(sorted(FUNCTION)),engine))
        known={word for k in named for word in scopes[k]}
        if not set(query)-vocabulary-known and not any(incompatible(q,rows[k]["property"].casefold()) for k in named):
            matches=sorted(named)
    if not named and requested:
        vocabulary=set(normalize(" ".join(sorted(FUNCTION)),engine))
        known={word for k in requested for word in props[k]}
        tail=normalize(re.split(r"[.!?;]\s+",q)[-1],engine)
        if not set(query)-vocabulary-known or (set(tail)&known and not set(tail)-vocabulary-known):
            matches=sorted(requested)
    if not matches:
        return [()]
    plural=bool(named and re.search(r"\b(and|both|compare|versus|vs|each|respectively|all|list)\b",q)
                and not re.search(r"\b(either|one of|which one)\b",q))
    if plural:
        return [tuple(matches)]
    return [(ref,) for ref in matches]


def payoff(action,world):
    if action=="abstain":
        return 3 if not world else 0 if len(world)>LIMIT else -3
    if action=="clarify":
        return -2 if not world else 2 if len(world)>LIMIT else -1
    return 4 if world and action==world and len(world)<=LIMIT else -12


def solve(possible,greedy=False):
    """Pure maximin over plausible interpretations, not Bayesian confidence."""
    options=["abstain","clarify"]+[w for w in possible if 0<len(w)<=LIMIT]
    matrix=[dict(move=move,payoffs=[payoff(move,w) for w in possible]) for move in options]
    for row in matrix:
        row["floor"]=min(row["payoffs"])
    move=max(matrix,key=lambda row:row["floor"])["move"]
    if greedy:
        move=possible[0][:LIMIT] if possible[0] else "abstain"
    return move,matrix


def decide(view,question,*,profile,now,mode="auto",engine="basic",greedy=False):
    question=field(question,1000)
    if engine not in ("basic","snowball") or mode not in ("off","fresh","recall","auto"):
        raise ValueError("Unknown policy")
    rec=dict(policy=POLICY,engine=engine,greedy=greedy,mode=mode,clock=utc(now).isoformat(),
             question_hash=digest(question),snapshot=None,selected=[],sent_to_model=[])
    def finish(action,reason):
        rec.update(action=action,reason=reason)
        rec["digest"]=digest(rec)
        return rec
    if mode in ("off","fresh") or restricted(question) or re.search(
            r"\b(no lookup|don't remember|do not remember|memory disabled|no saved|skip recall)\b",question,re.I):
        return finish("abstain","memory disabled")
    if not profile or profile!=view["profile"]:
        return finish("abstain","foreign profile")
    if re.search(r"\b(formerly|previously|previous|last|ago|before|used to|historical|yesterday|prior|originally|as of|back then|in the past|(?:19|20)\d\d)\b",
                 question,re.I):
        return finish("abstain","no historical evidence in this preview")
    if view["events"] and utc(view["events"][-1]["at"])>utc(now):
        raise ValueError("Clock precedes ledger")
    rows,valid=_snapshot(view,utc(now))
    rec["snapshot"]=dict(profile=profile,version=view["version"],
                         tip=view["events"][-1]["checksum"] if view["events"] else None)
    allowed={r:rows[r] for r in valid if rows[r]["kind"]=="preference"}
    possible=worlds(allowed,question,engine)
    move,matrix=solve(possible,greedy)
    rec.update(worlds=possible,matrix=matrix)
    if move=="abstain":
        return finish(move,"no supported interpretation")
    if move=="clarify":
        return finish(move,"scope or evidence budget needs clarification")
    rec["selected"]=list(move)
    return finish("answer","current reviewed owner preferences")


def present(ledger,question,receipt,*,profile,now):
    """Revalidate before copying exact values. Never give a guessed value to the user."""
    if receipt.get("action")!="answer":
        return []
    view=ledger.view()
    expected=decide(view,question,profile=profile,now=now,mode=receipt["mode"],
                    engine=receipt["engine"],greedy=receipt["greedy"])
    if digest(expected)!=digest(receipt):
        raise ValueError("Decision changed. Withhold the answer and retry.")
    records={r["ref"]:r for r in view["records"]}
    return [{key:records[ref][key] for key in ("ref","scope","property","value","source","revision")}
            for ref in expected["selected"]]
