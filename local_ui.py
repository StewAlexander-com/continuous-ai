"""Private browser console with an optional, separately authorized iPhone listener."""
import base64
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import hashlib
import time
import os
from pathlib import Path
import secrets
import socket
from socketserver import TCPServer
import tempfile
import threading
import webbrowser

import bootstrap
import model_setup
import filereader
import attachment_formats
import document_review
from dataclasses import replace
import memory_service as mem
import memory_transfer as transfer
import voicelayer as voice
import recall


_FORMATS = attachment_formats.FORMATS


class ReviewJob:
    """One in-memory job per workspace. A tab can reconnect without resubmitting."""
    def __init__(self, filename):
        self.id = secrets.token_hex(16)
        self.filename = filename
        self.started = time.monotonic()
        self.lock = threading.Lock()
        self.cancelled = False
        self.committing = False
        self.result = None
        self.progress("Extracting text")

    def progress(self, stage, completed=0, total=0, unit=""):
        with self.lock:
            if self.cancelled:
                raise document_review.Cancelled
            if stage in ("Saving document memories", "Preparing reply"):
                self.committing = True
            self.updated = time.monotonic()
            self.position = dict(stage=stage, completed=completed, total=total, unit=unit)

    def status(self, cancel=False):
        with self.lock:
            if self.result is not None:
                return dict(id=self.id, done=True, **self.result)
            if cancel and not self.committing:
                self.cancelled = True
            now = time.monotonic()
            return dict(id=self.id, done=False, filename=self.filename,
                        cancellable=not self.committing, stopping=self.cancelled,
                        elapsed=int(now-self.started), idle=int(now-self.updated), **self.position)

    def run(self, app, tmp, path, meta):
        result = dict(error="Review interrupted.")
        try:
            with tmp:
                body = dict(action="chat", text=meta["text"], filename=self.filename, voiceUI=True,
                            ask=meta.get("ask") is True)
                result = dict(answer=app.call(body, document_path=path, progress=self.progress))
        except document_review.Cancelled:
            result = dict(error="Review stopped. Your draft is still available.")
        except ValueError as exc:
            result = dict(error=str(exc)[:350])
        except Exception as exc:
            result = dict(error=f"Review incomplete ({type(exc).__name__}). Check the local models and Memory.")
        finally:
            with self.lock:
                self.result = result
            app.guard.release()


def _plain(question):
    """Her question without the terminal's indentation."""
    return "\n".join(line.strip() for line in question.strip().strip("()").splitlines())


class App:
    def __init__(self, cfg):
        self.cfg = dict(cfg, critic_backend="local")
        self.session = None
        self.guard = threading.Lock()
        self.quit_requested = threading.Event()
        self.prefs = voice.default_prefs()
        self.utterance = None
        self.has_document = False
        self.synth = threading.Lock()
        self.document_limit = filereader.max_attach_bytes(cfg.get("max_attach_mb"))
        self.review_job = None
        self.download = None
        # The question Aida may put to the user when she is stuck (see
        # session.wall_question). state: idle, weighing or asking.
        self.ask = dict(state="idle", id=0, question="")

    def ask_view(self):
        return dict(self.ask)

    def weigh(self, text, answer):
        """After a reply, decide off the request whether Aida should ask for
        the user's view. The cheap check runs here; the model calls run on a
        worker that yields to any new message, so the reply is never delayed."""
        session = self.session
        if self.ask["state"] != "idle" or session is None:
            return
        candidate = session.wall_candidate(text, answer)
        if not candidate:
            return
        turn = self.ask["id"] + 1
        self.ask = dict(state="weighing", id=turn, question="")

        def work():
            question = session.wall_question(candidate, background=True)
            if session is not self.session or self.ask["id"] != turn:
                return                 # the conversation ended while she weighed
            self.ask = (dict(state="asking", id=turn, question=_plain(question))
                        if question else dict(state="idle", id=turn, question=""))
        threading.Thread(target=work, daemon=True, name="ask-when-stuck").start()

    def answer_ask(self, body):
        """The user's answer to the open question, or a skip."""
        if (self.ask["state"] != "asking" or body.get("id") != self.ask["id"]
                or self.session is None):
            raise ValueError("This question is no longer open.")
        from inputsafe import sanitize_input
        text = "" if body.get("skip") else sanitize_input(str(body.get("text", "")))[0].strip()
        if not body.get("skip") and not text and not body.get("as_is"):
            raise ValueError("Write your view, or choose Skip.")
        if len(text) > 4000:
            raise ValueError("Keep your view under 4,000 characters.")
        if body.get("skip"):
            self.session.wall_dismiss()
            out = {}
        else:
            out = self.session.wall_reply(text)
        if out.get("ask"):
            self.ask = dict(state="asking", id=self.ask["id"] + 1,
                            question=_plain(out["ask"]), followup=True)
        else:
            self.ask = dict(state="idle", id=self.ask["id"], question="")
        return dict(self.ask, say=out.get("say", ""))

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
        self.ask = dict(state="idle", id=self.ask["id"] + 1, question="")
        if self.session:
            self.session.end()
            self.session = None
        self.review_job = None
        self.has_document = False

    def state(self):
        return mem.describe(mem.load())

    def load_document(self, path, name, sources, progress):
        ok, label, content = filereader.load_file(
            str(path), self.cfg.get("max_attach_mb"), pdf_options=self.cfg,
            sources=sources, progress=progress)
        if not ok:
            raise ValueError(label)
        if sources:
            sources[0] = replace(sources[0], name=name)
        if name.lower().endswith((".pdf", ".docx")):
            content = content.replace("File: " + label, "File: " + name, 1)
        return document_review.Document(name, content)

    def call(self, body, *, document_path=None, progress=None):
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
            info = bootstrap.diagnostics(self.cfg)
            previous = self.cfg.get("previous_models")
            if not (isinstance(previous, list) and len(previous) == 2
                    and all(isinstance(m, str) for m in previous)):
                previous = None
            routing = self.cfg.get("routing") or {}
            memory = bootstrap.total_memory_gib()
            return dict(info, previous_models=previous,
                        routing=dict(deep_model=(routing.get("deep_model") or "").strip(),
                                     easy_model=(routing.get("easy_model") or "").strip()),
                        memory_GiB=round(memory) if memory else None,
                        routing_min_GiB=bootstrap.ROUTING_MIN_GIB,
                        download=self.download.state if self.download else None,
                        document_limit=self.document_limit, document_formats=_FORMATS,
                        review_id=self.review_job.id if self.review_job else None,
                        document_review_enabled=self.cfg.get("document_osmosis_enabled", True),
                        active_session=self.session is not None,
                        ask=self.ask_view(),
                        selection_preview=os.getenv("AIDA_SELECTION_PREVIEW") == "1",
                        shadow_review=os.getenv("AIDA_SHADOW_REVIEW") == "1" and bool(os.getenv("SEEDLING_DB_PATH")))
        if action == "model-test":
            return model_setup.test_pair(self.cfg, body)
        if action == "model-download":
            if self.download and not self.download.state["done"]:
                raise ValueError("Another model download is running.")
            job = model_setup.Download(model_setup.download_name(self.cfg, body))
            threading.Thread(target=job.run, daemon=True, name="model-download").start()
            self.download = job
            return job.state
        if action in ("download-status", "download-stop"):
            if not self.download or body.get("name") != self.download.state["name"]:
                raise ValueError("Download unavailable. Recheck installed models.")
            if action == "download-stop":
                self.download.stop.set()
            return self.download.state
        if action == "models":
            chat, review = model_setup.require_pair(self.cfg, body)
            if self.session and body.get("confirmed") is not True:
                raise ValueError("End the current conversation before changing models.")
            previous = bootstrap.save_models(chat, review, on_saved=self.finish)
            self.cfg.update(model_name=chat, base_model=review, previous_models=previous)
            return self.call({"action": "doctor"})
        if action == "routing":
            deep, easy = model_setup.require_routing(self.cfg, body)
            if self.session and body.get("confirmed") is not True:
                raise ValueError("End the current conversation before changing routing.")
            routing = {"deep_model": deep, "easy_model": easy}
            bootstrap.save_models(self.cfg["model_name"], self.cfg["base_model"],
                                  on_saved=self.finish, routing=routing)
            self.cfg["routing"] = dict(self.cfg.get("routing") or {}, **routing)
            return self.call({"action": "doctor"})
        if action == "ask-answer":
            return self.answer_ask(body)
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
            import time_context
            received_at = time_context.now()
            from inputsafe import sanitize_input
            from seedling import build_chat_session
            text = sanitize_input(body["text"])[0].strip()
            if not text:
                raise ValueError("Enter a question.")
            self.utterance = None
            attached = document_path is not None or "file" in body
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
            sources = []
            if attached:
                name = sanitize_input(Path(body["filename"]).name)[0]
                name = name.replace("\n", " ").replace("]", "_").replace("[", "_")
                suffix = attachment_formats.suffix(name)
                if suffix not in _FORMATS:
                    raise ValueError("Unsupported file. Choose a listed document, text, mail or image format.")
                if document_path is not None:
                    document = self.load_document(document_path, name, sources, progress)
                else:
                    raw = base64.b64decode(body["file"], validate=True)
                    if not 0 < len(raw) <= self.document_limit:
                        raise ValueError("Empty file or attachment limit exceeded.")
                    with tempfile.TemporaryDirectory() as tmp:
                        path = Path(tmp)/("selection"+suffix)
                        path.write_bytes(raw)
                        document = self.load_document(path, name, sources, progress)
            if not self.session:
                names = bootstrap.installed(self.cfg)
                for role in ("model_name","base_model"):
                    if not bootstrap.available(self.cfg[role],names):
                        raise ValueError("Select installed chat and review models in System.")
                session, _, _ = build_chat_session(self.cfg)
                session.start()
                self.session = session
            if self.ask["state"] == "asking":
                # A new message instead of an answer: the question is skipped.
                self.session.wall_dismiss()
                self.ask = dict(state="idle", id=self.ask["id"], question="")
            answer = (self.session.chat(text, document=document, sources=sources, progress=progress,
                                        received_at=received_at)
                      if attached else self.session.chat(text))
            # [EMERGENT] is a runtime-only audit marker: the transcript keeps
            # it for session-end review, the screen never shows it.
            from session import strip_emergent_markers_for_display
            # Only a page that says it can show her question gets one.
            if body.get("ask") is True:
                self.weigh(text, answer)
            answer = strip_emergent_markers_for_display(answer)
            self.has_document |= attached
            if not body.get("voiceUI"):
                return answer
            from seedling import route_final_voice
            spoken, note = route_final_voice(answer, self.session, self.prefs,
                                             {"text": self.has_document})
            return dict(self.voice_result(answer, spoken, note),
                        weighing=self.ask["state"] == "weighing")
        raise ValueError("Unknown operation")


class _LoopbackServer(ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer resolves the bound address via socket.getfqdn(). Aida
        # already knows its numeric loopback address, and a resolver timeout
        # here blocks every browser launch before the first request.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def make_server(app, *, phone=None):
    # The phone is authenticated before HTTP by its paired Tailscale node
    # and interface. The custom request header and exact origin prevent CSRF.
    key = "paired-iphone" if phone else secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def reply(self,status,value,mime="application/json"):
            raw = value if isinstance(value,bytes) else json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime if mime.startswith("image/") else mime+"; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; media-src blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header("Content-Length",str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            self.refused = self.command == "POST" and status >= 400

        def finish(self):
            # A refusal can come before the upload has all arrived. Closing
            # then drops the connection, and the browser reports a lost
            # connection instead of the reason. The answer is already sent, so
            # say "done" and discard the rest, for a limited time.
            if getattr(self, "refused", False):
                try:
                    self.connection.shutdown(socket.SHUT_WR)
                    self.connection.settimeout(2)
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline and self.connection.recv(1024*1024):
                        pass
                except OSError:
                    pass
            super().finish()

        def do_GET(self):
            files={"/":("local_ui/index.html","text/html"),"/app.js":("local_ui/app.js","text/javascript"),
                   "/app.css":("local_ui/app.css","text/css"),
                   "/favicon.ico":("docs/favicon.ico","image/x-icon"),
                   "/favicon.png":("docs/assets/favicon.png","image/png"),
                   "/apple-touch-icon.png":("docs/apple-touch-icon.png","image/png"),
                   "/ribbon.js":("docs/assets/ribbon.js","text/javascript")}
            if self.headers.get("Host")!=host or self.path not in files:
                return self.reply(404,{})
            name,kind = files[self.path]
            raw = (bootstrap.ROOT/name).read_bytes()
            if phone and self.path == "/":
                raw = raw.replace(b'<html lang="en">', b'<html lang="en" data-phone>')
            self.reply(200,raw,kind)

        def upload_document(self, n):
            # A bounded JSON line and raw bytes. Only the validated suffix
            # influences the temporary path. The worker owns cleanup after start.
            maximum = 64 * 1024
            if not 0 < n <= app.document_limit + maximum:
                return self.reply(413, {"error":"Document exceeds the size limit."})
            line = self.rfile.readline(min(n, maximum))
            if not line.endswith(b"\n"):
                raise ValueError("Document message too long or incomplete.")
            meta = json.loads(line)
            if (not isinstance(meta, dict) or not isinstance(meta.get("text"), str)
                    or not isinstance(meta.get("filename"), str) or len(meta["filename"]) > 255):
                raise ValueError("Invalid document message or filename.")
            remaining = n - len(line)
            if not 0 < remaining <= app.document_limit:
                return self.reply(413, {"error":f"Choose a nonempty document up to {app.document_limit / 2**20:g} MB."})
            suffix = attachment_formats.suffix(meta["filename"])
            if suffix not in _FORMATS:
                raise ValueError("Unsupported file. Choose a listed document, text, mail or image format.")
            if not app.guard.acquire(blocking=False):
                return self.reply(409,{"error":"Aida is busy. Wait for the current task."})
            if app.quit_requested.is_set():
                app.guard.release()
                return self.reply(503, {"error":"Aida is quitting."})
            tmp = None
            try:
                tmp = tempfile.TemporaryDirectory()
                path = Path(tmp.name)/("selection"+suffix)
                with path.open("wb") as out:
                    while remaining:
                        data = self.rfile.read(min(remaining, 1024*1024))
                        if not data:
                            raise ValueError("Incomplete upload.")
                        out.write(data)
                        remaining -= len(data)
                job = ReviewJob(meta["filename"])
                app.review_job = job
                threading.Thread(target=job.run, args=(app, tmp, path, meta),
                                 name="document-review", daemon=True).start()
            except Exception:
                app.guard.release()
                if tmp:
                    tmp.cleanup()
                raise
            self.reply(202, {"data":job.status()})

        def do_POST(self):
            if (self.path not in ("/api", "/document") or self.headers.get("Origin")!="http://"+host
                    or self.headers.get("Host")!=host
                    or not hmac.compare_digest(self.headers.get("X-Aida","").encode(),key.encode())):
                return self.reply(403,{})
            if app.quit_requested.is_set():
                return self.reply(503, {"error":"Aida is quitting."})
            if phone and (self.headers.get("Transfer-Encoding")
                          or any(len(self.headers.get_all(h, [])) != 1
                                 for h in ("Host", "Origin", "Content-Length", "X-Aida"))):
                return self.reply(403,{})
            try:
                n = int(self.headers.get("Content-Length","0"))
                if self.path == "/document":
                    return self.upload_document(n)
                if not 0<n<8_000_000:
                    return self.reply(413,{"error":"Request too large. Use Attach file for documents."})
                body=json.loads(self.rfile.read(n))
                action = body.get("action")
                if phone:
                    from aida_phone import ACTIONS
                    if not isinstance(action,str) or action not in ACTIONS or "file" in body:
                        return self.reply(403,{})
                    if action == "doctor":
                        return self.reply(200, {"data":dict(
                            chat=app.cfg["model_name"], backend=app.cfg["inference_backend"],
                            document_limit=app.document_limit, document_formats=_FORMATS,
                            review_id=app.review_job.id if app.review_job else None,
                            document_review_enabled=app.cfg.get("document_osmosis_enabled", True),
                            active_session=app.session is not None)})
                if action in ("review-status", "review-stop"):
                    job = app.review_job
                    if not job or body.get("id") != job.id:
                        raise ValueError("This review is no longer available.")
                    return self.reply(200, {"data":job.status(cancel=action == "review-stop")})
                if action == "ask-status":
                    return self.reply(200, {"data":app.ask_view()})
                if action in ("doctor", "download-status", "download-stop") or (action == "voice" and body.get("command") == "status"):
                    return self.reply(200, {"data":app.call(body)})
                # Rendering runs separately so Stop, mute and text remain responsive.
                if body.get("action") == "audio":
                    return self.reply(200,{"data":app.audio(body.get("clip"))})
                if not app.guard.acquire(blocking=False):
                    return self.reply(409,{"error":"Aida is busy. Wait for the current task."})
                try:
                    if app.quit_requested.is_set():
                        return self.reply(503, {"error":"Aida is quitting."})
                    if phone and action == "finish":
                        if app.download and not app.download.state["done"]:
                            return self.reply(409, {"error":"Wait for the model download on your Mac to finish."})
                        # Save exactly once before confirming. A lost phone connection
                        # after saving must not leave the Dock app holding the Mac awake.
                        app.finish()
                        try:
                            self.reply(200, {"data":{"quitting":True}})
                        except OSError:
                            pass
                        finally:
                            app.quit_requested.set()
                        return
                    result=app.call(body)
                finally:
                    app.guard.release()
                self.reply(200,{"data":result})
            except ValueError as e:
                self.reply(400,{"error":str(e)[:250]})
            except Exception as e:
                self.reply(500,{"error":"Operation did not finish ("+type(e).__name__+"). Check System or start Ollama."})
    if phone:
        class PhoneServer(_LoopbackServer):
            def server_bind(self):
                phone.bind(self.socket)
                super().server_bind()

            def verify_request(self, request, client_address):
                return phone.allow(request, client_address)

        server = PhoneServer(phone.address, Handler)
        host = f"{server.server_name}:{server.server_port}"
        return server, "http://" + host + "/"
    server=_LoopbackServer(("127.0.0.1",0),Handler)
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
        from aida_phone import start as start_phone
        phone_stop = start_phone(app, folder, make_server)
        server.timeout = .25
        try:
            print("Aida is running locally. Keep this window open. Ctrl+C stops it.")
            print("Closed the tab? Launch Aida again to reopen it.")
            print("Private address for this session only:",url,flush=True)
            if not os.environ.get("AIDA_NO_BROWSER") and not open_tab(url):
                print("Could not open a browser. Copy the private address above into your browser.",flush=True)
            # Normal return tells the watchdog and the Dock launcher this
            # was an intentional quit. Neither listener owns the sleep hold.
            while not app.quit_requested.is_set():
                server.handle_request()
                if not app.quit_requested.is_set():
                    handle_requests(folder, url)
        except KeyboardInterrupt:
            pass
        finally:
            phone_stop.set()
            server.server_close()
            if app.review_job:
                app.review_job.status(cancel=True)
            with app.guard:
                if not app.quit_requested.is_set():
                    app.finish()
    finally:
        lock.release()
