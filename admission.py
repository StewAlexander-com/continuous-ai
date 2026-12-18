"""Phase B. Isolated, owner-operated shadow decisions. Never a chat context provider."""
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from pathlib import Path
import sqlite3
from uuid import uuid4

import provenance

POLICY = "shadow-1"
PENDING = "pending"
ELIGIBLE = "eligible"


def field(value, limit=500):
    if not isinstance(value, str) or not value.strip() or not value.isprintable() or len(value) > limit:
        raise ValueError("Enter a nonempty, single-line review field.")
    return value.strip()


def digest(value):
    return sha256(provenance.canonical(value).encode()).hexdigest()


def claim_hash(row):
    return digest({k:v for k,v in row.items() if k not in {"review","reason","status","hash"}})


def slot(row):
    return tuple(" ".join(row[k].casefold().split()) for k in ("scope","property"))


def verify_events(events, profile):
    """Replay metadata only. A local chain detects drift, not malicious rewrites."""
    transitions = {None:{PENDING}, PENDING:{PENDING,ELIGIBLE,"duplicate","disputed","restricted",
                    "suspended","withdrawn","superseded"},
                   ELIGIBLE:{"disputed","withdrawn","superseded","suspended"},
                   "disputed":{"withdrawn","superseded"}, "suspended":{"withdrawn"}}
    latest = {}
    parent = None
    for seq, item in enumerate(events,1):
        event = dict(item)
        checksum = event.pop("checksum",None)
        last = latest.get(event["ref"],{})
        if (event["seq"] != seq or event["profile"] != profile or event["policy"] != POLICY
                or event["parent"] != parent or digest(event) != checksum
                or not provenance.iso(event["at"]) or last.get("status") != event["prior"]
                or event["status"] not in transitions.get(event["prior"],set())
                or (event["status"] == ELIGIBLE and not event["review_hash"])
                or any(last and last[k]!=event[k] for k in
                       ("source","supports","kind","claim_hash","replaces"))):
            raise ValueError("Invalid review history.")
        latest[event["ref"]] = item
        parent = checksum
    return latest


def grounded(rows):
    """Least fixed point: all links in one support group must remain valid.

    Multiple groups are alternative justifications. Cycles cannot bootstrap
    themselves. Links name exact versions, never an unqualified successor.
    """
    valid = set()
    while True:
        before = len(valid)
        for ref, row in rows.items():
            if row["status"] != ELIGIBLE or ref in valid:
                continue
            if row["kind"] == "preference" or any(
                    group and all(parent in valid for parent in group) for group in row["supports"]):
                valid.add(ref)
        if len(valid) == before:
            return valid


def review(candidate, challenge=None):
    """Only an explicit owner operation can create a scoped self-report.
    A reviewed inference is a hypothesis, never a user preference or external fact.
    """
    if candidate["kind"] == "preference":
        return dict(reviewer="owner + scope rule", reason="Owner explicitly stated this preference.",
                    alternative="This is not a general fact or a preference for another scope.",
                    reopen="Owner corrects or withdraws it, or another value conflicts.")
    if candidate["kind"] != "hypothesis" or not isinstance(challenge, dict):
        raise ValueError("No applicable review.")
    answers = {k: field(challenge.get(k)) for k in ("reason","alternative","reopen")}
    values = {" ".join(re.findall(r"\w+",v.casefold())) for v in answers.values()}
    if len(values) != 3 or any(len(set(v.split())) < 3 or re.match(
            r"^(no (objection|alternative|reason|reopening|evidence|challenge)|none|unknown|"
            r"not applicable|not available|review unavailable|deliberation unavailable)\b",v)
            for v in values):
        raise ValueError("Supply distinct reasons, a real objection and a reopening condition.")
    return dict(answers, reviewer="owner challenge")


class Shadow:
    """One SQLite database per isolated review profile. No write to Phase A."""
    def __init__(self, path, profile, *, example=False, readonly=False):
        self.path = Path(path)
        self.profile = field(profile, 128)
        self.example = example
        self.readonly = readonly
        if readonly:
            return
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS owner (id INTEGER PRIMARY KEY CHECK(id=1), profile TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS claims (ref TEXT PRIMARY KEY, body TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, body TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO owner VALUES(1,?)", (self.profile,))
            self._check(db)

    def _check(self, db):
        if db.execute("SELECT profile FROM owner WHERE id=1").fetchone() != (self.profile,):
            raise ValueError("Review belongs to another profile.")

    @contextmanager
    def _transaction(self, expected=None):
        if self.readonly and expected is not None:
            raise ValueError("Read-only preview.")
        path = self.path.resolve().as_uri()+"?mode=ro" if self.readonly else self.path
        with closing(sqlite3.connect(path, timeout=4, uri=self.readonly)) as db, db:
            db.execute("BEGIN IMMEDIATE" if expected is not None else "BEGIN")
            self._check(db)
            seq = db.execute("SELECT COALESCE(MAX(seq),0) FROM events").fetchone()[0]
            if expected is not None and (type(expected) is not int or seq != expected):
                raise ValueError("Review changed. Refresh before trying again.")
            rows = {key: json.loads(body) for key, body in db.execute("SELECT ref,body FROM claims")}
            self._validate(db, rows)
            yield db, rows, seq

    def _validate(self, db, rows):
        """Check replay against the projection, not against a generated explanation."""
        latest = verify_events([dict(json.loads(body),seq=n) for n,body in
                                db.execute("SELECT seq,body FROM events ORDER BY seq")],self.profile)
        if latest.keys() != rows.keys():
            raise ValueError("Incomplete review history.")
        for ref,row in rows.items():
            e = latest[ref]
            if (row["ref"] != ref or row["hash"] != claim_hash(row)
                    or any(row[k] != e[k] for k in ("source","kind","supports","replaces"))
                    or row["hash"] != e["claim_hash"] or row["status"] != e["status"]
                    or row["reason"] != e["reason"]
                    or (digest(row["review"]) if row["review"] else None) != e["review_hash"]
                    or (row["status"] == ELIGIBLE and not row["review"])):
                raise ValueError("Shadow record does not match its decision.")

    def _record(self, db, rows, row, status, reason):
        previous = rows.get(row["ref"], {}).get("status")
        updated = dict(row, status=status, reason=reason)
        rows[row["ref"]] = updated
        db.execute("INSERT OR REPLACE INTO claims VALUES(?,?)",
                   (row["ref"], provenance.canonical(updated)))
        actor = "example setup" if self.example else "local review"
        if row["kind"] == "observation" and status != "withdrawn":
            actor = "snapshot comparison"
        event = dict(profile=self.profile, policy=POLICY, actor=actor, ref=row["ref"], prior=previous,
                     status=status, reason=reason, at=datetime.now(timezone.utc).isoformat(),
                     kind=row["kind"], source=row["source"], replaces=row["replaces"],
                     supports=row["supports"], claim_hash=row["hash"],
                     review_hash=digest(row["review"]) if row["review"] else None)
        last = db.execute("SELECT seq,body FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        event["parent"] = json.loads(last[1])["checksum"] if last else None
        event["checksum"] = digest(dict(event,seq=last[0]+1 if last else 1))
        db.execute("INSERT INTO events(body) VALUES(?)", (provenance.canonical(event),))

    def _invalidate(self, db, rows):
        valid = grounded(rows)
        for ref, row in list(rows.items()):
            waiting = (row["kind"] == "hypothesis" and row["status"] == PENDING
                       and not any(all(p in valid for p in group) for group in row["supports"]))
            if waiting or (row["status"] == ELIGIBLE and ref not in valid):
                self._record(db, rows, row, "suspended", "Required support changed or was withdrawn.")

    def observe(self, state, *, expected):
        """Compare a Phase A snapshot on demand. No trust upgrade or text copy.

        A Phase A source label is not a completed review. A changed or missing
        source closes its old observation. Owner withdrawal survives refresh.
        """
        import memory_service
        if state.profile_id != self.profile:
            raise ValueError("Cannot inspect a different profile.")
        items = []
        for meta in memory_service.inventory(state):
            origin = ("import" if meta["imported"] else "legacy" if meta["legacy"]
                      else meta["current"]["kind"])
            items.append((meta["record_id"],meta["revision"],origin,meta["claim_sha256"],
                          meta["status"],digest(meta["current"])))
        # Style and priors are also derived material, not owner instructions.
        from schemas import to_json
        for key in ("cognitive_style","persistent_priors"):
            items.append((key,1,"derived",digest(to_json(getattr(state,key))),"derived",None))
        if type(expected) is not int:
            raise ValueError("Capture the review version before reading the source.")
        with self._transaction(expected) as (db, rows, _):
            newest = {}
            for row in rows.values():
                if row["kind"] == "observation":
                    newest[row["id"]] = max(newest.get(row["id"],0),row["revision"])
            seen = set()
            for key,rev,origin,fingerprint,status,source_hash in items:
                if rev < newest.get(key,0):
                    raise ValueError("Stale source revision. Reload the profile.")
                ref = "obs:"+digest([self.profile,key,rev,origin,fingerprint,status,source_hash])
                seen.add(ref)
                if ref in rows:
                    continue
                row = dict(id=key,revision=rev,ref=ref,scope="Phase A",property=key,
                           value=None,subject="unverified",kind="observation",source=origin,
                           source_status=status,source_hash=source_hash,fingerprint=fingerprint,
                           supports=[],review=None,replaces=None)
                row["hash"] = claim_hash(row)
                self._record(db,rows,row,PENDING,"No applicable review. Attribution alone is not evidence of approval.")
                if status in ("archived","quarantined","emergent"):
                    self._record(db,rows,row,"restricted","Source is not active.")
            for ref,row in list(rows.items()):
                if row["kind"] == "observation" and row["status"] == PENDING and ref not in seen:
                    self._record(db,rows,row,"restricted","Source changed or disappeared.")
            self._invalidate(db,rows)
        return self.view()

    def view(self):
        with self._transaction() as (db, rows, seq):
            events = [dict(json.loads(body), seq=n) for n, body in db.execute(
                "SELECT seq,body FROM events ORDER BY seq")]
            valid = grounded(rows)
            if valid != {r for r,v in rows.items() if v["status"] == ELIGIBLE}:
                raise ValueError("Review integrity check failed. No preview available.")
            return dict(profile=self.profile, version=seq, policy=POLICY,
                        records=list(rows.values()), eligible=sorted(valid), events=events)

    def apply(self, command):
        """The public boundary accepts no client-supplied status, authority or reviewer."""
        if not isinstance(command, dict) or command.get("profile") != self.profile:
            raise ValueError("Wrong review profile.")
        if type(command.get("version")) is not int:
            raise ValueError("Refresh the review first.")
        action = command.get("op")
        fields = {
            "preference":{"scope","property","value"},
            "correct":{"target","value"},
            "resolve":{"target"},
            "withdraw":{"target"},
            "hypothesis":{"scope","property","value","supports"},
            "review":{"target","challenge"},
        }
        if not isinstance(action,str) or action not in fields or set(command) != fields[action] | {"profile","version","op"}:
            raise ValueError("Invalid review operation.")
        with self._transaction(command["version"]) as (db, rows, _):
            target = rows.get(field(command["target"],128)) if "target" in command else None
            if "target" in command and (not target or target["status"] in ("withdrawn","superseded","restricted","duplicate")):
                raise ValueError("Target no longer available.")
            if action == "withdraw":
                self._record(db, rows, target, "withdrawn", "Owner withdrew this version.")
            elif action == "review":
                if target["kind"] != "hypothesis" or target["status"] != PENDING:
                    raise ValueError("Only pending hypotheses can be challenged.")
                self._decide(db, rows, target, command["challenge"])
            else:
                if target and target["kind"] != "preference":
                    raise ValueError("Only an owner's preference can be corrected here.")
                if action == "resolve":
                    if target["status"] != "disputed":
                        raise ValueError("No dispute to resolve.")
                    for peer in list(rows.values()):
                        if (peer["status"]=="disputed" and slot(peer)==slot(target)
                                and peer["ref"] != target["ref"] and peer["kind"]=="preference"):
                            self._record(db,rows,peer,"superseded","Owner chose the competing version.")
                elif target and target["status"] == "disputed":
                    raise ValueError("Choose the applicable value before correcting it.")
                if target:
                    for other in rows.values():
                        if other["id"] == target["id"] and other["revision"] > target["revision"]:
                            raise ValueError("A newer revision exists.")
                hypothesis = action == "hypothesis"
                scope = target["scope"] if target else field(command["scope"],80)
                prop = target["property"] if target else field(command["property"],80)
                value = target["value"] if action == "resolve" else field(command["value"])
                groups = command.get("supports", [])
                if hypothesis:
                    if not isinstance(groups,list) or not 1 <= len(groups) <= 12:
                        raise ValueError("Name one or more support groups.")
                    for group in groups:
                        if not isinstance(group,list) or not 1 <= len(group) <= 12:
                            raise ValueError("Missing evidence.")
                        for parent in group:
                            if (not isinstance(parent,str) or parent not in rows
                                    or rows[parent]["status"] != ELIGIBLE
                                    or rows[parent]["scope"].casefold() != scope.casefold()):
                                raise ValueError("Evidence must be eligible and in the same scope.")
                rid = target["id"] if target else uuid4().hex
                revision = target["revision"]+1 if target else 1
                row = dict(id=rid,revision=revision,ref=f"{rid}:{revision}",scope=scope,
                           property=prop,value=value,subject="proposal" if hypothesis else "owner",
                           kind="hypothesis" if hypothesis else "preference",
                           source="derived" if hypothesis else "explicit owner input",
                           supports=groups,review=None,replaces=target["ref"] if target else None)
                if self.example:
                    row["source"] = "simulated "+row["source"]
                row["hash"] = claim_hash(row)
                if target:
                    self._record(db, rows, target, "superseded", "Owner corrected this version.")
                self._record(db, rows, row, PENDING, "Awaiting review.")
                if not hypothesis:
                    self._decide(db, rows, row)
            self._invalidate(db, rows)
        return self.view()

    def _decide(self, db, rows, row, challenge=None):
        try:
            result = review(row,challenge)
            if not isinstance(result,dict) or set(result) != {"reviewer","alternative","reason","reopen"}:
                raise ValueError("Incomplete review.")
            for value in result.values():
                field(value)
            if self.example:
                result["reviewer"] = "simulated "+result["reviewer"]
                result["reason"] = "Example only: "+result["reason"]
        except Exception:
            self._record(db,rows,row,PENDING,"Review missing or incomplete; not eligible.")
            return
        peers = [v for v in rows.values() if v["ref"] != row["ref"]
                 and v["status"] in (ELIGIBLE,"disputed") and slot(v) == slot(row)]
        if row["kind"] == "hypothesis" and any(v["kind"]=="preference" for v in peers):
            self._record(db,rows,row,PENDING,"An owner preference controls this property. A hypothesis cannot replace it.")
            return
        if row["kind"] == "preference":
            for peer in peers:
                if peer["kind"] == "hypothesis" and peer["status"] == ELIGIBLE:
                    self._record(db,rows,peer,"suspended","Owner preference takes precedence.")
            peers=[v for v in peers if v["kind"]=="preference"]
        conflict = any(v["value"] != row["value"] or v["status"] == "disputed" for v in peers)
        result["conflicts"] = [v["ref"] for v in peers] if conflict else []
        reviewed = dict(row, review=result)
        if conflict:
            for peer in peers:
                if peer["status"] != "disputed":
                    self._record(db,rows,peer,"disputed","Conflicting value in the same scope.")
            self._record(db,rows,reviewed,"disputed","Conflicting value in the same scope.")
        elif peers:
            self._record(db,rows,reviewed,"duplicate","Repeated value is not independent evidence.")
        else:
            self._record(db,rows,reviewed,ELIGIBLE,result["reason"])


def browser_review(body):
    """Read Phase A only inside the explicit local preview. No ordinary database fallback."""
    import os
    import memory_service
    import storage
    if os.getenv("AIDA_SHADOW_REVIEW") != "1" or not os.getenv("SEEDLING_DB_PATH"):
        raise ValueError("Shadow review is not enabled.")
    state = memory_service.load()
    if not state.profile_id:
        raise ValueError("Start with a saved, isolated preview profile.")
    ledger = Shadow(storage._DB_PATH.parent/(storage._DB_PATH.name+".shadow")/"decisions.sqlite",
                    state.profile_id)
    version = ledger.view()["version"]
    result = ledger.observe(memory_service.load(),expected=version)
    if "command" in body:
        result = ledger.apply(body["command"])
    return result
