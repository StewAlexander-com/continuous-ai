"""Explicit, encrypted transfer of selected current records, never a DB clone."""
import base64
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from schemas import PersonaFact, DeliberatedBelief, ContextState, to_json
import memory_service as memory
import provenance as lineage

MAGIC = b"AIDA1\n"
LIMIT = 2_000_000
FACT = "text kind source_thread_id promoted_at reinforce_count".split()
BELIEF = ("id text kind source source_thread_id formed_at last_seen_at last_challenged "
          "dissent agreement contested basis boundary disconfirmers reinforce_count").split()


def select(state, ids, revision):
    if revision != memory.describe(state)["revision"]:
        raise ValueError("Selection changed; refresh before exporting.")
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("Choose one or more distinct records.")
    records = {"version":2, "facts":[], "beliefs":[]}
    for token in ids:
        if not isinstance(token, str) or len(token)<2 or token[0] not in "fb":
            raise ValueError("Invalid record selection")
        name, keys, source = (("facts",FACT,state.persona.facts) if token[0]=="f"
                              else ("beliefs",BELIEF,state.beliefs.beliefs))
        i = memory.resolve(source,token,name[:-1])
        obj = json.loads(to_json(source[i]))
        records[name].append({k:obj[k] for k in (*keys,"id","provenance")})
    validate(records)
    return records


def validate(data):
    if (not isinstance(data,dict) or set(data)!={"version","facts","beliefs"}
            or type(data["version"]) is not int or data["version"] not in (1,2)):
        raise ValueError("Unsupported transfer format")
    state = ContextState()
    for name,keys,cls,items,cap in [
            ("facts",FACT,PersonaFact,state.persona.facts,state.persona.cap),
            ("beliefs",BELIEF,DeliberatedBelief,state.beliefs.beliefs,state.beliefs.cap)]:
        if not isinstance(data[name],list) or len(data[name])>cap:
            raise ValueError("Invalid record count")
        for rec in data[name]:
            expected=set(keys)
            if data["version"]==2:
                expected.update(("id","provenance"))
            if not isinstance(rec,dict) or set(rec)!=expected:
                raise ValueError("Unrecognized record fields")
            obj = dict(rec)
            if "provenance" in obj:
                lineage.check(obj["provenance"])
            for k,v in rec.items():
                if k=="provenance":
                    obj[k]=dict(v,imported=True)
                elif k=="id":
                    if not isinstance(v,str) or not lineage.ID.fullmatch(v):
                        raise ValueError("Invalid transfer identity")
                elif k in ("formed_at","last_seen_at","last_challenged","promoted_at"):
                    if v is None and k=="last_challenged":
                        continue
                    if v is None and obj.get("provenance",{}).get("legacy"):
                        continue
                    if not isinstance(v,str) or not lineage.iso(v):
                        raise ValueError("Invalid timestamp")
                    obj[k] = datetime.fromisoformat(v)
                elif k=="disconfirmers":
                    if not isinstance(v,list) or not all(isinstance(s,str) for s in v):
                        raise ValueError("Invalid reopening evidence")
                elif k=="reinforce_count":
                    if type(v) is not int or v<1:
                        raise ValueError("Invalid count")
                elif k=="agreement":
                    if type(v) not in (int,float) or not 0<=v<=1:
                        raise ValueError("Invalid agreement")
                elif k=="contested":
                    if type(v) is not bool:
                        raise ValueError("Invalid flag")
                elif not isinstance(v,str):
                    raise ValueError("Invalid text")
            if not obj["text"].strip():
                raise ValueError("Empty record")
            if name == "facts":
                if len(obj["text"]) > 1000 or not obj["text"].isprintable():
                    raise ValueError("Invalid fact text")
                if any(memory.PersonaMemory._norm(f.text) == memory.PersonaMemory._norm(obj["text"]) for f in items):
                    raise ValueError("Duplicate fact")
            elif any(b.id == obj["id"] for b in items):
                raise ValueError("Duplicate belief")
            if data["version"]==1:
                ref=obj.get("source_thread_id")
                obj["provenance"]=dict(lineage.start("legacy" if ref else "unknown",ref,
                    obj.get("promoted_at") or obj.get("formed_at"),legacy=True),imported=True)
                if name=="facts":
                    obj["id"]=lineage.stable("v1-transfer",rec)
            items.append(cls(**obj))
    lineage.check_state(state)
    if not state.persona.facts and not state.beliefs.beliefs:
        raise ValueError("Empty selection")
    return state


def preview(data):
    validate(data)
    return ("Selected current records only. Review text for sensitive content. No settings, "
            "permissions, attachments, past versions, archived records or history logs.\n" +
            json.dumps(data,indent=2,ensure_ascii=False))


def cipher(key,salt):
    if len(key)<12:
        raise ValueError("Use a passphrase of at least 12 characters.")
    return Fernet(base64.urlsafe_b64encode(Scrypt(salt=salt,length=32,n=2**15,r=8,p=1)
                                           .derive(key.encode())))


def encrypt(data,key):
    validate(data)
    salt = os.urandom(16)
    raw = MAGIC + salt + cipher(key,salt).encrypt(json.dumps(data,allow_nan=False).encode())
    if len(raw)>LIMIT:
        raise ValueError("Transfer too large")
    return raw


def decrypt(raw,key):
    if len(raw)>LIMIT or not raw.startswith(MAGIC) or len(raw)<64:
        raise ValueError("Invalid Aida transfer")
    try:
        data = json.loads(cipher(key,raw[6:22]).decrypt(raw[22:]))
    except InvalidToken:
        raise ValueError("Incorrect passphrase or damaged transfer.") from None
    validate(data)
    return data


def install(data,name):
    from filelock import FileLock
    validate(data)
    target = memory.profile_path(name)
    target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with FileLock(str(target)+".import.lock",timeout=0):
        if target.exists():
            raise ValueError("Profile already exists; choose a new name.")
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            db = Path(tmp)/"db"
            check = ("import json,sys,storage,memory_transfer as t; "
                     "s=t.validate(json.load(sys.stdin)); storage.init_db(); "
                     "storage.save_context_state(s); actual=storage.load_latest(); "
                     "sys.exit(0 if actual and actual.persona==s.persona and actual.beliefs==s.beliefs else 1)")
            subprocess.run([sys.executable,"-c",check],input=json.dumps(data).encode(),
                           cwd=memory.ROOT,env=dict(os.environ,SEEDLING_DB_PATH=str(db)),
                           timeout=60,check=True)
            db.rename(target)
