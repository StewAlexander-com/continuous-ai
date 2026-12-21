"""Private single-profile browser console. No external assets or remote listener."""
import base64
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import hashlib
import time
import os
from pathlib import Path
import secrets
import tempfile
import threading
import webbrowser

import bootstrap
import filereader
import memory_service as mem
import memory_transfer as transfer
import voicelayer as voice
import recall


class App:
    def __init__(self, cfg):
        self.cfg = dict(cfg, critic_backend="local")
        self.session = None
        self.guard = threading.Lock()
        self.prefs = voice.default_prefs()
        self.utterance = None
        self.has_document = False
        self.synth = threading.Lock()
        self.pdf_limit = filereader.max_attach_bytes(cfg.get("max_attach_mb"))
        self.pdf_cursor = None

    def voice_result(self, text, spoken=None, note=""):
        """Expose only an opaque handle to the last approved utterance."""
        self.utterance = (secrets.token_hex(16), spoken) if spoken else None
        return dict(text=text, enabled=self.prefs["enabled"], mode=self.prefs["verbosity"],
                    clip=self.utterance[0] if spoken else None, note=note)

    def voice_command(self, command):
        if command == "on":
            if os.getenv("AIDA_VOICE") == "0" or self.cfg.get("voice_enabled") is False:
                raise ValueError("Local voice is disabled in Aida settings.")
            if not voice.say_available() and not (
                    str(self.cfg.get("tts_engine", "say")).strip().lower() == "kokoro"
                    and voice.kokoro_available(
                        self.cfg.get("kokoro_model_path", voice.DEFAULT_KOKORO_MODEL),
                        self.cfg.get("kokoro_voices_path", voice.DEFAULT_KOKORO_VOICES))):
                raise ValueError("No local speech engine found. Install Kokoro with setup_voice.sh.")
            self.prefs["enabled"] = True
            return self.voice_result(voice.RESUME_CONFIRM, voice.RESUME_CONFIRM)
        if command == "off":
            self.prefs["enabled"] = False
        elif command in voice.VERBOSITY_PROFILES:
            self.prefs["verbosity"] = command
        elif command == "quiet":
            kind = self.prefs.get("_last_kind")
            if kind:
                voice.teach_mute(self.prefs, kind)
            return self.voice_result("Muted: " + kind if kind else "Nothing spoken yet.")
        elif command != "status":
            raise ValueError("Choose on, off, terse, normal or chatty.")
        status = "on · " + self.prefs["verbosity"] if self.prefs["enabled"] else "off"
        return self.voice_result("Voice " + status)

    def audio(self, clip):
        if not self.utterance or clip != self.utterance[0] or not self.prefs["enabled"]:
            raise ValueError("This voice clip is no longer available.")
        current = self.utterance
        if not self.synth.acquire(blocking=False):
            raise ValueError("Voice is still preparing. Try Replay in a moment.")
        try:
            raw, engine = voice.render_wav(current[1], self.cfg)
            if self.utterance is not current:
                raise ValueError("Playback cancelled.")
            self.prefs["_last_kind"] = voice.classify_kind(current[1])
            return dict(wav=base64.b64encode(raw).decode(), engine=engine)
        finally:
            self.synth.release()

    def finish(self):
        self.utterance = None
        if self.session:
            self.session.end()
            self.session = None
        self.pdf_cursor = None
        self.has_document = False

    def state(self):
        return mem.describe(mem.load())

    def pdf_turn(self, path, name, question, pdfs):
        if path is not None:
            if not name.lower().endswith(".pdf"):
                raise ValueError("Choose a PDF file.")
            ok, label, content = filereader.load_file(
                str(path), self.cfg.get("max_attach_mb"), pdf_options=self.cfg, pdfs=pdfs)
            if not ok:
                raise ValueError(label)
            from dataclasses import replace
            pdfs[0] = replace(pdfs[0], name=name)
            content = content.replace("File: " + label, "File: " + name, 1)
            offset, number = 0, 1
        elif self.pdf_cursor:
            name, content, offset, number = self.pdf_cursor
        else:
            raise ValueError("No more PDF text available.")
        ctx = (self.cfg.get("chat_options") or {}).get("num_ctx") or 4096
        chunk = filereader.read_chunk(content, name, char_offset=offset,
                                      budget=max(2000, (ctx - 2500) * 2), chunk_no=number)
        cursor = None if chunk["done"] else (name, content, chunk["next_offset"], number+1)
        turn = chunk["block"] + "\n\nThe user attached " + name + " (shown above) and asks: " + question
        return turn, cursor

    def call(self, body, *, pdf_path=None, progress=None):
        action = body["action"]
        if action == "verify_recall":
            return recall.verify(body["receipt"],mem.load())
        if action == "recall_excerpts":
            state = mem.load()
            if recall.verify(body["receipt"],state) != "match":
                raise ValueError("Records changed. Ask again before opening excerpts.")
            return recall.report(state,body["receipt"]["scope"],excerpts=True)
        if action == "voice":
            if body["command"] == "status":
                return dict(enabled=self.prefs["enabled"], mode=self.prefs["verbosity"], clip=None)
            return self.voice_command(body["command"])
        if action == "audio":
            return self.audio(body.get("clip"))
        if action == "state":
            return self.state()
        if action == "provenance":
            return list(mem.inventory(mem.load()))
        if action == "shadow":
            from admission import browser_review
            return browser_review(body)
        if action in ("selection","selection-check"):
            from selection import browser_select
            return browser_select(body)
        if action == "doctor":
            return dict(bootstrap.diagnostics(self.cfg), pdf_limit=self.pdf_limit,
                        pdf_review=self.cfg.get("document_osmosis_enabled", True),
                        active_session=self.session is not None,
                        selection_preview=os.getenv("AIDA_SELECTION_PREVIEW") == "1",
                        shadow_review=os.getenv("AIDA_SHADOW_REVIEW") == "1" and bool(os.getenv("SEEDLING_DB_PATH")))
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
            args = (action,body.get("record_id",body.get("index")),body.get("text",""),body["revision"])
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
            self.utterance = None
            attached = pdf_path is not None or "file" in body
            more = not attached and text.lower() == ":more"
            scope = recall.intent(text) if not attached else None
            if scope:
                # No chat session, model, transcript write or speech for a source check.
                receipt = recall.report(mem.load(),scope)
                if not body.get("voiceUI"):
                    return recall.text(receipt)
                return dict(self.voice_result(receipt["answer"],note="Local records · Text only"),
                            recall=receipt)
            if body.get("voiceUI") and not attached:
                low = text.lower()
                intent = voice.detect_voice_intent(text)
                if intent:
                    return self.voice_command("on" if intent == "speak" else "off")
                if low == ":quiet":
                    return self.voice_command("quiet")
                if low == ":voice" or low.startswith(":voice "):
                    return self.voice_command(low[6:].strip() or "status")
            pdfs = []
            cursor = None
            if more:
                text, cursor = self.pdf_turn(None, "", "Explain this next excerpt.", pdfs)
            elif attached:
                name = sanitize_input(Path(body["filename"]).name)[0]
                name = name.replace("\n", " ").replace("]", "_").replace("[", "_")
                suffix = Path(name).suffix.lower()
                if suffix not in (".txt",".csv",".md",".pdf",".docx",".json",".py",".log"):
                    raise ValueError("Choose a supported text, PDF or DOCX file.")
                if pdf_path is not None:
                    text, cursor = self.pdf_turn(pdf_path, name, text, pdfs)
                else:
                    raw = base64.b64decode(body["file"],validate=True)
                    limit = self.pdf_limit if suffix == ".pdf" else 5_000_000
                    if not 0 < len(raw) <= limit:
                        raise ValueError("Empty file or attachment limit exceeded.")
                    with tempfile.TemporaryDirectory() as tmp:
                        path = Path(tmp)/("selection"+suffix)
                        path.write_bytes(raw)
                        if suffix == ".pdf":
                            text, cursor = self.pdf_turn(path, name, text, pdfs)
                        else:
                            ok, block = filereader.read_attachment(str(path), pdf_options=self.cfg)
                            if not ok:
                                raise ValueError(block)
                            text = block.replace(path.name,name,1)+"\n\nThe user attached "+name+" (shown above) and asks: "+text
            if not self.session:
                names = bootstrap.installed(self.cfg)
                for role in ("model_name","base_model"):
                    if not bootstrap.available(self.cfg[role],names):
                        raise ValueError("Select installed chat and review models in System.")
                session, _, _ = build_chat_session(self.cfg)
                session.start()
                self.session = session
            self.has_document |= attached
            answer = (self.session.chat(text, pdfs=pdfs, progress=progress)
                      if pdfs else self.session.chat(text))
            if attached or more:
                self.pdf_cursor = cursor
                if cursor:
                    answer += (f"\n\nChat excerpt ends at character {cursor[2]:,} of "
                               f"{len(cursor[1]):,}. Send :more for the next part.")
            if not body.get("voiceUI"):
                return answer
            from seedling import route_final_voice
            spoken, note = route_final_voice(answer, self.session, self.prefs,
                                             {"text": self.has_document})
            return self.voice_result(answer, spoken, note)
        raise ValueError("Unknown operation")


def make_server(app):
    key = secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        streaming = False

        def progress(self, message):
            if not self.streaming:
                self.send_response(200)
                self.send_header("Content-Type","application/x-ndjson")
                self.send_header("Cache-Control","no-store")
                self.end_headers()
                self.streaming = True
            self.wfile.write(json.dumps({"progress":message}).encode()+b"\n")

        def reply(self,status,value,mime="application/json"):
            if self.streaming:
                self.wfile.write(json.dumps(value).encode()+b"\n")
                return
            raw = value if isinstance(value,bytes) else json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type",mime+"; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; media-src blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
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

        def upload_pdf(self, n):
            # One bounded JSON line, then the raw PDF. No base64 expansion or
            # user-supplied path on disk. Hold the app lock while receiving it.
            maximum = 64 * 1024
            if not 0 < n <= app.pdf_limit + maximum:
                return self.reply(413, {"error":"PDF request exceeds the size limit."})
            line = self.rfile.readline(min(n, maximum))
            if not line.endswith(b"\n"):
                raise ValueError("PDF message too long or incomplete.")
            meta = json.loads(line)
            if (not isinstance(meta, dict) or not isinstance(meta.get("text"), str)
                    or not isinstance(meta.get("filename"), str) or len(meta["filename"]) > 255):
                raise ValueError("Invalid PDF message or filename.")
            remaining = n - len(line)
            if not 0 < remaining <= app.pdf_limit:
                return self.reply(413, {"error":f"Choose a nonempty PDF up to {app.pdf_limit / 2**20:g} MB."})
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/"selection.pdf"
                with path.open("wb") as out:
                    while remaining:
                        data = self.rfile.read(min(remaining, 1024*1024))
                        if not data:
                            raise ValueError("Incomplete PDF upload.")
                        out.write(data)
                        remaining -= len(data)
                self.progress("Extracting PDF text…")
                body = dict(action="chat", text=meta["text"], filename=meta["filename"], voiceUI=True)
                result = app.call(body, pdf_path=path, progress=self.progress)
                self.reply(200, {"data":result})

        def do_POST(self):
            if (self.path not in ("/api", "/pdf") or self.headers.get("Origin")!="http://"+host
                    or self.headers.get("Host")!=host
                    or not hmac.compare_digest(self.headers.get("X-Aida","").encode(),key.encode())):
                return self.reply(403,{})
            try:
                n = int(self.headers.get("Content-Length","0"))
                if self.path == "/pdf":
                    if not app.guard.acquire(blocking=False):
                        return self.reply(409,{"error":"Aida is busy. Wait for the current task."})
                    try:
                        return self.upload_pdf(n)
                    finally:
                        app.guard.release()
                if not 0<n<8_000_000:
                    return self.reply(413,{"error":"Request too large. Use Attach file for PDFs."})
                body=json.loads(self.rfile.read(n))
                # Rendering runs separately so Stop, mute and text remain responsive.
                if body.get("action") == "audio":
                    return self.reply(200,{"data":app.audio(body.get("clip"))})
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


def launch_directory():
    """Same user and profile only. Never store a browser URL or API key."""
    profile = os.path.normcase(str(mem.storage._DB_PATH.resolve()))
    folder = Path.home()/".aida-launch"/hashlib.sha256(os.fsencode(profile)).hexdigest()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


def open_tab(url):
    try:
        return bool(webbrowser.open_new_tab(url))
    except (OSError, webbrowser.Error):
        return False


def reopen(folder, timeout=6):
    """Ask the lock owner to open its own URL. No extra HTTP endpoint."""
    if os.environ.get("AIDA_NO_BROWSER"):
        raise ValueError("This profile is already running. Automatic opening is disabled.")
    deadline = time.monotonic()+timeout
    with tempfile.TemporaryDirectory(dir=folder, prefix="request-") as tmp:
        request = Path(tmp)/"open"
        request.touch()
        while time.monotonic()<deadline:
            if (request.parent/"opened").exists():
                print("Opened the running Aida workspace. Its model and profile are unchanged.")
                return
            if (request.parent/"manual").exists():
                raise ValueError("Use the private address in the original Aida window. Check your default browser.")
            time.sleep(.1)
    raise ValueError("No browser response. Check the original Aida window. If terminal chat or an older version is running, close it and launch Aida again.")


def handle_requests(folder, url):
    # Coalesce simultaneous launches. Only rename existing signals, never
    # accept a destination, command, or URL from the requesting process.
    requests = []
    for signal in folder.glob("request-*/open"):
        try:
            if time.time()-signal.stat().st_mtime > 6:
                signal.unlink(missing_ok=True)
            else:
                requests.append(signal)
        except OSError:
            continue
    if not requests:
        return
    opened = not os.environ.get("AIDA_NO_BROWSER") and open_tab(url)
    for request in requests:
        try:
            request.rename(request.with_name("opened" if opened else "manual"))
        except OSError:
            pass  # requester exited


def serve(cfg):
    import filelock
    folder = launch_directory()
    lock = mem.lock()
    try:
        lock.acquire()
    except filelock.Timeout:
        return reopen(folder)
    try:
        app=App(cfg)
        server,url=make_server(app)
        server.service_actions = lambda: handle_requests(folder, url)
        try:
            print("Aida is running locally. Keep this window open. Ctrl+C stops it.")
            print("Closed the tab? Launch Aida again to reopen it.")
            print("Private address for this session only:",url,flush=True)
            if not os.environ.get("AIDA_NO_BROWSER") and not open_tab(url):
                print("Could not open a browser. Copy the private address above into your browser.",flush=True)
            server.serve_forever(poll_interval=.25)
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
            with app.guard:
                app.finish()
    finally:
        lock.release()
