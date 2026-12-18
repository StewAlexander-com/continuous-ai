"""Private single-profile browser console. No external assets or remote listener."""
import base64
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import os
from pathlib import Path
import secrets
import tempfile
import threading
import webbrowser

import bootstrap
import memory_service as mem
import memory_transfer as transfer


class App:
    def __init__(self, cfg):
        self.cfg = dict(cfg, critic_backend="local")
        self.session = None
        self.guard = threading.Lock()

    def finish(self):
        if self.session:
            self.session.end()
            self.session = None

    def state(self):
        return mem.describe(mem.load())

    def call(self, body):
        action = body["action"]
        if action == "state":
            return self.state()
        if action == "doctor":
            return bootstrap.diagnostics(self.cfg)
        if action == "models":
            names = bootstrap.installed(self.cfg)
            if any(m not in names for m in (body["chat"],body["review"])):
                raise ValueError("Choose installed models.")
            self.finish()
            bootstrap.save_models(body["chat"],body["review"])
            self.cfg.update(model_name=body["chat"],base_model=body["review"])
            return bootstrap.diagnostics(self.cfg)
        if action == "finish":
            self.finish()
            return self.state()
        if action in ("add","edit","forget"):
            args = (action,body.get("index"),body.get("text",""),body["revision"])
            if self.session:
                mem.change(*args,validate_only=True)
                self.finish()
                if self.state()["revision"] != body["revision"]:
                    return dict(self.state(),retry=True)
            return mem.change(*args)
        if action == "preview":
            return transfer.preview(transfer.select(mem.load(), body["ids"],body["revision"]))
        if action == "export":
            data = transfer.select(mem.load(),body["ids"],body["revision"])
            return base64.b64encode(transfer.encrypt(data,body["key"])).decode()
        if action in ("inspect","import"):
            data = transfer.decrypt(base64.b64decode(body["file"],validate=True),body["key"])
            if action=="inspect":
                return transfer.preview(data)
            if body.get("confirmed") is not True:
                raise ValueError("Confirm import after reading the preview.")
            transfer.install(data,body["name"])
            return "Imported into a new profile. Launch with: python bootstrap.py web --profile "+body["name"]
        if action == "chat":
            from inputsafe import sanitize_input
            from seedling import build_chat_session
            text = sanitize_input(body["text"])[0].strip()
            if not text:
                raise ValueError("Enter a question.")
            if body.get("file"):
                import filereader
                filename = body["filename"]
                suffix = Path(filename).suffix.lower()
                if suffix not in (".txt",".csv",".md",".pdf",".docx",".json",".py",".log"):
                    raise ValueError("Choose a supported text, PDF or DOCX file.")
                raw = base64.b64decode(body["file"],validate=True)
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp)/("selection"+suffix)
                    path.write_bytes(raw)
                    ok, block = filereader.read_attachment(str(path))
                    if not ok:
                        raise ValueError(block)
                    name = sanitize_input(Path(filename).name)[0][:120]
                    text = block.replace(path.name,name,1)+"\n\nThe user attached "+name+" (shown above) and asks: "+text
            if not self.session:
                names = bootstrap.installed(self.cfg)
                for role in ("model_name","base_model"):
                    if not bootstrap.available(self.cfg[role],names):
                        raise ValueError("Select installed chat and review models in System.")
                session, _, _ = build_chat_session(self.cfg)
                session.start()
                self.session = session
            return self.session.chat(text)
        raise ValueError("Unknown operation")


def make_server(app):
    key = secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def reply(self,status,value,mime="application/json"):
            raw = value if isinstance(value,bytes) else json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type",mime+"; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header("Content-Length",str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            files={"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),
                   "/app.css":("app.css","text/css")}
            if self.headers.get("Host")!=host or self.path not in files:
                return self.reply(404,{})
            name,kind = files[self.path]
            self.reply(200,(bootstrap.ROOT/"local_ui"/name).read_bytes(),kind)

        def do_POST(self):
            if (self.path!="/api" or self.headers.get("Origin")!="http://"+host
                    or self.headers.get("Host")!=host
                    or not hmac.compare_digest(self.headers.get("X-Aida","").encode(),key.encode())):
                return self.reply(403,{})
            try:
                n = int(self.headers.get("Content-Length","0"))
                if not 0<n<8_000_000:
                    return self.reply(413,{"error":"File too large. Limit: 5 MB."})
                body=json.loads(self.rfile.read(n))
                if not app.guard.acquire(blocking=False):
                    return self.reply(409,{"error":"Aida is busy. Wait for the current task."})
                try:
                    result=app.call(body)
                finally:
                    app.guard.release()
                self.reply(200,{"data":result})
            except ValueError as e:
                self.reply(400,{"error":str(e)[:250]})
            except Exception as e:
                self.reply(500,{"error":"Operation did not finish ("+type(e).__name__+"). Check System or start Ollama."})
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    host="127.0.0.1:"+str(server.server_port)
    return server,"http://"+host+"/#"+key


def serve(cfg):
    import filelock
    try:
        with mem.lock():
            app=App(cfg)
            server,url=make_server(app)
            print("Aida is running locally. Keep this terminal open. Ctrl+C stops it.")
            print("Private address for this session only:",url,flush=True)
            if not os.environ.get("AIDA_NO_BROWSER"):
                webbrowser.open(url)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.server_close()
                with app.guard:
                    app.finish()
    except filelock.Timeout:
        raise ValueError("Close the other Aida session for this profile.") from None
