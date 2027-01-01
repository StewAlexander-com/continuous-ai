"""Release gate: install the release archive as a brand-new user would.

A developer's checkout is not a new user's computer. This script builds the
same archive GitHub publishes as "Source code (zip)", unpacks it in a temporary
folder, and runs setup and a first conversation with:

  * a synthetic home folder and a scrubbed environment (nothing inherited),
  * no config.local.yaml, database, logs or profiles from the checkout,
  * a stand-in model server on 127.0.0.1 that records every prompt it is sent.

It then fails if anything specific to the machine that built the release shows
up: the builder's home folder, the checkout path, or a private term supplied in
AIDA_PRIVATE_TERMS (one per line; never commit that list).

Run:  python scripts/clean_install.py
      python scripts/clean_install.py --negative-control   # must exit 1

No real model runs, so this says nothing about answer quality.
"""
import argparse
import http.server
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MODEL = "llama3.2"
PLANTED = "Zebulon Quarrington"

# Runtime state that must never be inside a release archive.
FORBIDDEN = re.compile(
    r"(^|/)(config\.local[^/]*|\.env|\.seedling_db|\.aida-profiles|\.aida-launch|logs|snapshots|"
    r"training_data|adapters|deliberation_ledger|collaborate_ledger|corrigibility_ledger|"
    r"evidence)(/|$)|\.(aida|key|shadow)$")
PASS_THROUGH = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL"}
HOME_VARS = ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR",
             "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME")


class Failed(Exception):
    pass


def check(ok, message):
    if not ok:
        raise Failed(message)
    print("ok  ", message, flush=True)


def archive():
    """The bytes GitHub serves as the tag's source zip: tracked files only."""
    return subprocess.check_output(
        ["git", "archive", "--format=zip", "--prefix=continuous-ai/", "HEAD"], cwd=ROOT)


class ModelStub(http.server.BaseHTTPRequestHandler):
    """Answers like a local Ollama with one small model, and keeps every request."""
    seen = []

    def _send(self, body):
        data = (json.dumps(body) + "\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        entry = {"name": MODEL + ":latest", "model": MODEL + ":latest", "size": 1,
                 "digest": "0" * 64, "modified_at": "2026-01-01T00:00:00Z", "details": {}}
        if self.path == "/api/version":
            return self._send({"version": "0.0.0-stub"})
        self._send({"models": [entry]})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        ModelStub.seen.append((self.path, raw.decode("utf-8", "replace")))
        if "embed" in self.path:
            return self._send({"model": MODEL, "embeddings": [[0.0] * 8], "embedding": [0.0] * 8})
        self._send({"model": MODEL, "created_at": "2026-01-01T00:00:00Z", "done": True,
                    "done_reason": "stop", "response": "Hello.", "status": "success",
                    "message": {"role": "assistant", "content": "Hello."}})

    def log_message(self, *args):
        pass


def text_of(path):
    try:
        return path.read_bytes().decode("utf-8", "replace")
    except OSError:
        return ""


def find_leaks(markers, sources, own=()):
    """Return (label, marker index, context) triples.

    `own` lists the temporary folders this run created. The system temp folder
    often sits inside the builder's home (Windows), so those paths are masked
    first: the installation naming its own folder is not a leak."""
    def flat(text):  # one spelling for backslash, JSON-escaped backslash and forward-slash paths
        return re.sub(r"\\+", "/", text)

    masks = sorted({flat(str(path)) for path in own}, key=len, reverse=True)
    hits = []
    for label, body in sources:
        body = flat(body)
        for mask in masks:
            body = re.sub(re.escape(mask), "<clean-install>", body, flags=re.I)
        for index, marker in enumerate(markers):
            found = re.search(r"(?<!\w)" + re.escape(flat(marker)) + r"(?!\w)", body, re.I)
            if found:
                context = body[max(0, found.start() - 60):found.end() + 60]
                hits.append((label, index, " ".join(context.split())))
    return hits


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--negative-control", action="store_true",
                        help="Plant a private term in the conversation; the gate must exit 1")
    parser.add_argument("--output", type=Path, help="Write a JSON record of the run")
    args = parser.parse_args()

    builder_home = str(Path.home())
    private = [t.strip() for t in re.split(r"[\r\n]+", os.environ.get("AIDA_PRIVATE_TERMS", ""))
               if len(t.strip()) >= 3]
    if args.negative_control:
        private.append(PLANTED)
    # Path markers come first so a report can name them; private terms are
    # reported by position only.
    paths = {builder_home: "builder home folder", str(ROOT): "source checkout path"}
    paths = {m: kind for m, kind in paths.items() if len(m) > 3}
    markers = list(paths) + private
    kinds = list(paths.values()) + [f"private term #{i + 1}" for i in range(len(private))]

    blob = archive()
    names = zipfile.ZipFile(io.BytesIO(blob)).namelist()
    shipped_state = sorted(n for n in names if FORBIDDEN.search(n.split("/", 1)[1]))
    check(not shipped_state, "release archive holds no runtime state or local settings"
          + (": " + ", ".join(shipped_state[:5]) if shipped_state else ""))

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ModelStub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    outputs = []
    record = {"model": "stand-in (no inference)", "private_terms": len(private), "steps": []}
    with tempfile.TemporaryDirectory(prefix="clean-install-") as temp:
        base = Path(temp).resolve()
        own = (base, Path(temp))  # long and short (8.3) spellings can differ on Windows
        zipfile.ZipFile(io.BytesIO(blob)).extractall(base)
        install, home = base / "continuous-ai", base / "home"
        home.mkdir()
        shipped = {p.relative_to(install).as_posix() for p in install.rglob("*") if p.is_file()}
        env = {k: v for k, v in os.environ.items() if k.upper() in PASS_THROUGH}
        env.update({var: str(home) for var in HOME_VARS})
        env.update(OLLAMA_HOST=f"127.0.0.1:{server.server_address[1]}", NO_PROXY="127.0.0.1",
                   AIDA_NO_BROWSER="1", AIDA_VOICE="0", NO_COLOR="1", PYTHONNOUSERSITE="1",
                   PYTHONUTF8="1", PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1")

        def aida(label, *argv, stdin=""):
            result = subprocess.run(
                [sys.executable, "bootstrap.py", *argv], cwd=install, env=env, input=stdin,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8",
                errors="replace", timeout=600)
            outputs.append((label + " output", result.stdout))
            record["steps"].append({"id": label, "exit": result.returncode})
            if result.returncode:
                print(result.stdout[-2000:])
            check(result.returncode == 0, label)
            return result.stdout

        aida("setup with the lightweight model", "setup", stdin="1\n")
        local = install / "config.local.yaml"
        import yaml
        settings = yaml.safe_load(text_of(local)) or {}
        check(set(settings) <= {"model_name", "base_model", "previous_models"},
              "setup writes only the model choice to local settings")

        status = aida("memory status before the first conversation", "status")
        check(re.search(r"\b0 facts, 0 beliefs, 0 threads\b", status),
              "a new installation starts with empty memory")
        rows = aida("memory provenance before the first conversation",
                    "memory", "provenance", "--json")
        check(json.loads(rows[rows.index("["):]) == [], "no memory records exist before first use")

        before = len(ModelStub.seen)
        said = f"Hello. My name is {PLANTED}." if args.negative_control else "Hello."
        aida("first conversation in terminal chat", "chat", stdin=said + "\nexit\n")
        prompts = ModelStub.seen[before:]
        check(any(said in body or json.dumps(said)[1:-1] in body for _, body in prompts),
              f"the stand-in model received the first message ({len(prompts)} requests)")
        check(not any(re.search(r"[Tt]he user is [A-Z]", body) for _, body in prompts),
              "no prompt names a user before the user has given a name")

        sources = [(f"prompt {i + 1} ({path})", body) for i, (path, body) in enumerate(prompts)]
        sources += outputs
        for folder, label in ((install, "created in the installation"), (home, "written to the home folder")):
            for path in sorted(p for p in folder.rglob("*") if p.is_file()):
                rel = path.relative_to(folder).as_posix()
                if folder is install and rel in shipped:
                    continue
                sources.append((f"{label}: {rel}", text_of(path)))
        record["files_scanned"] = sum(1 for label, _ in sources if ": " in label)
        leaks = find_leaks(markers, sources, own)
        server.shutdown()

    # Context is shown for paths only. A private term is never printed or recorded.
    record["leaks"] = [dict({"where": where, "marker": kinds[index]},
                            **({"context": context} if index < len(paths) else {}))
                       for where, index, context in leaks]
    if args.output:
        args.output.parent.mkdir(exist_ok=True, parents=True)
        args.output.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for item in record["leaks"]:
        print("LEAK", item["marker"], "in", item["where"], *filter(None, ["| " + item["context"]] if "context" in item else []))
    check(not leaks, "nothing from the build machine reached the prompts, output or saved files")
    print("Clean install passed. No model ran; this does not measure answer quality.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Failed as exc:
        print("FAIL:", exc)
        sys.exit(1)
