"""Shared entry for native launchers. No model access for memory administration."""
from pathlib import Path
import argparse
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
import time
import yaml
import localconfig

ROOT = Path(__file__).resolve().parent
BASE = ROOT / "config.yaml"


def effective(model=None, path=BASE):
    for file in (path, localconfig.local_path(path)):
        if file.exists():
            try:
                raw = yaml.safe_load(file.read_text(encoding="utf-8"))
            except yaml.YAMLError:
                raise ValueError(f"Invalid YAML in {file.name}; no settings changed.") from None
            if raw is not None and not isinstance(raw, dict):
                raise ValueError(f"Expected settings in {file.name}")
    cfg = localconfig.load(path)
    if model:
        cfg["model_name"] = cfg["base_model"] = model
    if cfg.get("inference_backend") not in ("ollama", "openai_compat"):
        raise ValueError("Unknown inference backend")
    for key in ("model_name", "base_model"):
        if not isinstance(cfg.get(key), str) or not cfg[key].strip() or cfg[key].startswith("-"):
            raise ValueError("Check " + key + " in local settings")
    return cfg


def installed(cfg):
    from llm import create_backend_from_config, _assert_local_ollama_host
    if cfg["inference_backend"] == "ollama":
        _assert_local_ollama_host()
        import ollama
        return [m.model for m in ollama.Client(timeout=3).list().models
                if not getattr(m, "remote_host", None)
                and not m.model.lower().endswith(("-cloud", ":cloud"))]
    backend = create_backend_from_config(cfg)
    with backend._client() as client:
        r = client.get(backend.base_url + "/models", headers=backend._headers(), timeout=3)
        r.raise_for_status()
        return [item["id"] for item in r.json()["data"]]


ROUTING_MIN_GIB = 32


def total_memory_gib():
    """Total memory in GiB, or None if it cannot be read."""
    try:
        import psutil
        return psutil.virtual_memory().total / 2**30
    except (ImportError, OSError):
        return None


def routing_summary(cfg):
    r = cfg.get("routing") or {}
    deep, easy = (r.get("deep_model") or "").strip(), (r.get("easy_model") or "").strip()
    if not deep:
        return "off"
    return "on (deep " + deep + (", quick replies " + easy if easy else "") + ")"


def ensure_routing_models(routing, names, cfg):
    """Offer to download configured routing models that are missing. Declining
    never stops setup: Aida answers with the chat model until they are
    installed, and says so."""
    if not (routing.get("deep_model") or "").strip():
        return
    for role, label in (("deep_model", "deep model"), ("easy_model", "quick-reply model")):
        tag = (routing.get(role) or "").strip()
        if not tag or available(tag, names):
            continue
        if tag.startswith("-") or any(c.isspace() for c in tag):
            raise ValueError("Check routing." + role + " in local settings")
        if cfg["inference_backend"] != "ollama":
            print("Load " + tag + " (" + label + ") on the configured server to use it.")
            continue
        print("Routing " + label + " " + tag + " is not installed. Free GiB:",
              shutil.disk_usage(ROOT).free // 2**30)
        if sys.stdin.isatty() and input("Download " + tag + "? [y/N] ").lower() == "y":
            subprocess.run(["ollama", "pull", tag], check=True)
        else:
            print("Not downloaded. Aida uses " + cfg["model_name"] + " for those turns until it is.")


def available(tag, names):
    return tag in names or (":" not in tag and tag + ":latest" in names)


def diagnostics(cfg):
    import inputsafe
    report = dict(system=platform.system(), python=platform.python_version(),
                  backend=cfg["inference_backend"], chat=cfg["model_name"],
                  review=cfg["base_model"], free_GiB=shutil.disk_usage(ROOT).free // 2**30,
                  input=inputsafe.format_readline_status_lines(),
                  readers={x: bool(importlib.util.find_spec(x)) for x in ("fitz", "docx")},
                  models=[])
    try:
        import psutil
        report["available_RAM_GiB"] = round(psutil.virtual_memory().available / 2**30, 1)
    except (ImportError, OSError):
        report["available_RAM_GiB"] = "Indeterminate"
    try:
        report["models"] = names = installed(cfg)
        missing = [m for m in dict.fromkeys([report["chat"], report["review"]])
                   if not available(m, names)]
        report["status"] = "Missing: " + ", ".join(missing) if missing else "Models available"
    except Exception as e:
        report["status"] = ("Model list indeterminate (" + type(e).__name__ +
                            "). Start Ollama locally or check the configured server.")
    return report


def save_models(chat, review, path=BASE, *, on_saved=None, routing=None):
    """Prepare both writes before ending chat, including a byte-exact fallback.

    routing, when given, is merged into the local routing settings
    (deep_model, easy_model)."""
    import tempfile
    from upgrade import _lock, _write
    from contextlib import ExitStack

    with ExitStack() as locks:
        _lock(locks, path.parent / ".aida-models.lock")
        current = effective(path=path)
        local = localconfig.local_path(path)
        if local.is_symlink():
            raise ValueError("Check the local settings link before changing models.")
        original = local.read_bytes() if local.exists() else None
        data = yaml.safe_load(original) if original else {}
        previous = [current["model_name"], current["base_model"]]
        data = dict(data or {}, model_name=chat, base_model=review)
        if routing:
            data["routing"] = dict(data.get("routing") or {}, **routing)
        if previous != [chat, review]:
            data["previous_models"] = previous
        body = (localconfig.HEADER + "\n" + yaml.safe_dump(data, sort_keys=False)).encode()
        tmp = Path(tempfile.mkdtemp(dir=local.parent, prefix=".aida-models-"))
        retain = False
        try:
            pending, backup = tmp / "settings", tmp / "original"
            _write(pending, body)
            if original is not None and on_saved:
                _write(backup, original)
            if (local.read_bytes() if local.exists() else None) != original:
                raise ValueError("Settings changed. Recheck the models before saving.")
            os.replace(pending, local)
            if on_saved:
                try:
                    on_saved()
                except BaseException:
                    try:
                        if local.read_bytes() != body:
                            raise OSError("Settings changed concurrently")
                        if original is None:
                            local.unlink()
                        else:
                            os.replace(backup, local)
                    except OSError as exc:
                        retain = original is not None
                        hint = f"Original settings are in {tmp.name}/original." if retain else "There was no prior override."
                        raise ValueError(f"Could not roll back the model change. {hint} "
                                         "Check config.local.yaml before restarting.") from exc
                    raise
        finally:
            if not retain:
                shutil.rmtree(tmp, ignore_errors=True)
        return data.get("previous_models")


def prepare(cfg, choose=False):
    if cfg["inference_backend"] == "ollama":
        from llm import _assert_local_ollama_host
        _assert_local_ollama_host()
        try:
            installed(cfg)
        except ConnectionError:
            if not shutil.which("ollama"):
                raise ValueError("Install Ollama or configure a local compatible server.")
            subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            for _ in range(30):
                try:
                    installed(cfg)
                    break
                except ConnectionError:
                    time.sleep(0.5)
    names = installed(cfg)
    chat, review = cfg["model_name"], cfg["base_model"]
    routing = None
    if choose:
        info = diagnostics(cfg)
        print("Available memory (GiB):", info["available_RAM_GiB"], " Free disk (GiB):", info["free_GiB"])
        print("Installed:", ", ".join(names) or "none")
        print("1  Lightweight: llama3.2 for both roles (lower resource use, may be less capable)")
        print("2  Standard: qwen3:30b-a3b + gemma3:4b (large download if missing)")
        total = total_memory_gib()
        if total is None or total >= ROUTING_MIN_GIB:
            print("2b Standard with routing: also qwen3.8:27b for hard questions, gemma3:4b for"
                  " quick replies (about 19 GB more; needs %d GB+ memory)" % ROUTING_MIN_GIB)
        print("3  Installed model    4  Custom pair    Enter  Keep current:", chat, review)
        print("   Routing:", routing_summary(cfg))
        answer = input("Choose 1–4, or q to cancel: ").strip()
        if answer == "1":
            chat = review = "llama3.2"
        elif answer == "2":
            chat, review = "qwen3:30b-a3b", "gemma3:4b"
        elif answer.lower() == "2b" and (total is None or total >= ROUTING_MIN_GIB):
            chat, review = "qwen3:30b-a3b", "gemma3:4b"
            routing = {"deep_model": "qwen3.8:27b", "easy_model": "gemma3:4b"}
        elif answer == "3":
            chat = review = input("Exact installed name: ").strip()
            if chat not in names:
                raise ValueError("Not installed. No changes.")
        elif answer == "4":
            chat = input("Chat model: ").strip()
            review = input("Review model (blank = same): ").strip() or chat
        elif answer:
            raise ValueError("Cancelled. No settings changed.")
    for tag in dict.fromkeys([chat, review]):
        if not tag or tag.startswith("-") or any(c.isspace() for c in tag):
            raise ValueError("Invalid model name")
        if not available(tag, names):
            if cfg["inference_backend"] != "ollama":
                raise ValueError("Load " + tag + " on the configured local server first.")
            print("Download size unknown; free GiB:", shutil.disk_usage(ROOT).free // 2**30)
            if not sys.stdin.isatty() or input("Download " + tag + "? [y/N] ").lower() != "y":
                raise ValueError("No download started. Run setup to choose another model.")
            subprocess.run(["ollama", "pull", tag], check=True)
    ensure_routing_models(dict(cfg.get("routing") or {}, **(routing or {})), names, cfg)
    if choose and answer:
        save_models(chat, review, routing=routing)


def main(argv):
    os.chdir(ROOT)
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--model")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--profile")
    p.add_argument("--upgrade", nargs="?", const="")
    args, rest = p.parse_known_args(argv)
    if args.upgrade is not None or rest[:1] == ["upgrade"]:
        from upgrade import run
        if (args.profile or args.model or
                (args.upgrade is not None and rest not in ([], ["setup"])) or len(rest) > 2):
            raise ValueError("Use setup --upgrade [old folder] or upgrade [old folder].")
        folder = args.upgrade if args.upgrade is not None else next(iter(rest[1:]), None)
        source = run(ROOT, folder, args.dry_run)
        if source is not None:
            from scripts.shortcuts import refresh
            refresh(source, ROOT)
        return
    from upgrade import check_ready
    check_ready(ROOT)
    if args.profile:
        from memory_service import profile_path
        selected = profile_path(args.profile)
        if not selected.is_dir():
            raise ValueError("Unknown profile; import into a new profile first.")
        os.environ["SEEDLING_DB_PATH"] = str(selected)
        import storage
        storage._DB_PATH = selected
    cmd = rest[0] if rest else "web"
    if cmd in ("help","--help","-h") and not args.dry_run:
        print("Aida: web (default, opens or reopens your browser) | shortcut | chat (terminal) | setup | upgrade [old folder] | doctor | status | memory [list|why|provenance|recall|verify-recall|add|edit|forget|export|inspect|import] | snapshot | fresh")
        print("Use --profile NAME for a separate imported memory database. Run memory -h for options.")
        return
    if cmd in ("memory", "status", "snapshot", "forget") and not args.dry_run:
        if cmd in ("memory", "status", "forget"):
            import memory_service
            return memory_service.cli(rest)
        return subprocess.call([sys.executable, "seedling.py", cmd])
    if cmd == "shortcut" and not args.dry_run:
        if args.profile or os.environ.get("SEEDLING_DB_PATH"):
            raise ValueError("Shortcuts use the default profile. Run without a custom profile.")
        from scripts.shortcuts import create
        return create(ROOT)
    cfg = effective(args.model)
    if args.dry_run:
        print(cfg["inference_backend"], cfg["model_name"], cfg["base_model"])
        return
    if cmd in ("doctor", "repair"):
        for key, value in diagnostics(cfg).items():
            print(key + ":", value)
        return
    if cmd == "setup":
        prepare(cfg, choose=True)
        if not os.environ.get("SEEDLING_DB_PATH"):
            from scripts.shortcuts import refresh
            refresh(ROOT, ROOT)
        return
    if cmd == "web":
        import local_ui
        return local_ui.serve(cfg)
    if cmd in ("smoke", "confab-eval") and cfg["inference_backend"] != "ollama":
        raise ValueError("These live tests require Ollama; results indeterminate.")
    if cmd in ("chat", "fresh", "bench", "smoke", "confab-eval"):
        prepare(cfg)
    if cmd == "fresh":
        rest = ["chat", "--fresh", *rest[1:]]
    if cmd in ("smoke", "confab-eval"):
        script = "smoke_test.py" if cmd == "smoke" else "eval_confabulation.py"
        return subprocess.call([sys.executable, script, "--model", cfg["model_name"]])
    from contextlib import nullcontext
    import memory_service
    from filelock import Timeout
    try:
        with memory_service.lock() if cmd in ("chat","fresh") else nullcontext():
            return subprocess.call([sys.executable, "seedling.py", *(rest or ["chat"]),
                                    *(["--model", args.model] if args.model else [])])
    except Timeout:
        raise ValueError("This profile is open elsewhere. Close that session first.") from None


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit("Cancelled.")
    except (ValueError, OSError, EOFError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc) or "Setup cancelled.")
