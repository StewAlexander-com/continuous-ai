"""Offline acceptance checks for the local desktop paths. No real profiles or models."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch


def test_desktop():
    import bootstrap as b
    import filereader as f
    import local_ui
    import memory_service as m
    import memory_transfer as t
    import storage
    from schemas import DeliberatedBelief
    import httpx

    def rejected(fn):
        try:
            fn()
        except (ValueError, FileExistsError):
            return
        raise AssertionError("expected a rejected operation")

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        cfg = root / "config.yaml"
        cfg.write_text("model_name: big\nbase_model: small\ninference_backend: ollama\n")
        assert b.effective(path=cfg)["model_name"] == "big"
        b.save_models("chat","review",cfg)
        assert b.effective(path=cfg)["base_model"] == "review"
        assert b.effective("override",cfg)["base_model"] == "override"
        (root/"config.local.yaml").write_text("[")
        rejected(lambda:b.effective(path=cfg))
        with patch.object(b,"installed",return_value=["big","small"]), \
             patch("builtins.input",return_value=""),patch.object(b,"save_models") as save:
            b.prepare(dict(model_name="big",base_model="small",inference_backend="ollama"),True)
            save.assert_not_called()
        with patch.object(b,"installed",return_value=[]),patch("subprocess.run") as pull:
            with patch("builtins.input",return_value="q"):
                rejected(lambda:b.prepare(b.effective(),True))
            pull.assert_not_called()
        print("[PASS] config precedence, invalid YAML, cancellation, no silent saves")
        for label in ["A  B.md","A B.md","O'Brien.txt","café note.txt"]:
            p = root/label
            p.write_text(label,encoding="utf-8")
            assert f.parse_read_arg(str(p))[0]==str(p)
            path,q=f.parse_read_arg(f'"{p}" What\'s here?')
            assert path==str(p) and q=="What's here?"
            assert f.load_path(path)[2].strip()==label
        assert f.parse_read_arg(r'"\\server\share\My notes.txt" summarize')[0]==r"\\server\share\My notes.txt"
        print("[PASS] exact document bytes, spaces, Unicode, apostrophes, UNC syntax")
        storage._DB_PATH=root/"data"
        storage._db=None
        m.PROFILES=root/"profiles"
        app=local_ui.App(b.effective())
        with patch("corrigibility.record_correction_event") as audit:
            old=app.state()
            assert not storage._DB_PATH.exists()
            new=app.call(dict(action="add",text="Bullets",revision=old["revision"]))
            rejected(lambda:m.change("edit",0,"Other",old["revision"]))
            fixed=m.change("edit",0,"Short paragraphs",new["revision"])
            assert audit.called and fixed["facts"][0]["text"]=="Short paragraphs"
            env=dict(os.environ,SEEDLING_DB_PATH=str(storage._DB_PATH))
            out=subprocess.check_output([sys.executable,"bootstrap.py","memory","list"],env=env)
            assert b"Short paragraphs" in out and b"Bullets" not in out
            print("[PASS] offline correction, stale write rejection, reload in separate process")
            state=m.load()
            state.beliefs.beliefs.append(DeliberatedBelief(text="Working conclusion",basis="evidence",disconfirmers=["contrary observation"]))
            revision=m.describe(state)["revision"]
            payload=t.select(state,["f0","b0"],revision)
            rejected(lambda:t.select(state,["f0","f00"],revision))
            invalid=json.loads(json.dumps(payload))
            invalid["facts"][0]["text"]="a\nb"
            rejected(lambda:t.validate(invalid))
            key="synthetic example only"
            raw=t.encrypt(payload,key)
            assert b"paragraphs" not in raw
            rejected(lambda:t.decrypt(raw,key+"!"))
            rejected(lambda:t.decrypt(raw[:-8],key))
            t.install(t.decrypt(raw,key),"backup")
            rejected(lambda:t.install(payload,"backup"))
            assert storage._DB_PATH==root/"data"
            out=subprocess.check_output([sys.executable,"bootstrap.py","memory","why"],
                                        env=dict(env,SEEDLING_DB_PATH=str(m.profile_path("backup"))))
            assert b"contrary observation" in out
            print("[PASS] encrypted selected records, wrong key, corruption, restore and no overwrite")
            srv,url=local_ui.make_server(app)
            th=threading.Thread(target=srv.serve_forever,daemon=True)
            th.start()
            origin,key=url.split("/#")
            try:
                with httpx.Client(base_url=origin,trust_env=False) as client:
                    assert client.get("/").status_code==200
                    assert client.post("/api",json={"action":"state"}).status_code==403
                    headers={"Origin":origin,"X-Aida":key}
                    r=client.post("/api",json={"action":"state"},headers=headers)
                    assert r.json()["data"]==fixed
                    assert client.post("/api",headers=dict(headers,Origin="https://example.org"),
                                       json={"action":"state"}).status_code==403
                    r=client.post("/api",headers=headers,json=dict(action="forget",index=0,revision=fixed["revision"]))
                    assert r.status_code==200 and not m.load().persona.facts
            finally:
                srv.shutdown()
                srv.server_close()
                th.join()
            print("[PASS] loopback, request authorization, browser/terminal parity, forget")
        storage._db=None


if __name__=="__main__":
    test_desktop()
