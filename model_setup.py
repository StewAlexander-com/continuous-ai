"""Explicit local model changes. No prompts, history or files go into a download."""
import re
import threading

import bootstrap

_TAG = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]*(?::[a-zA-Z0-9][a-zA-Z0-9._-]*)?")


def _local(name):
    return (isinstance(name, str) and name and
            not name.lower().endswith(("-cloud", ":cloud")))


def models(cfg):
    try:
        return [m for m in bootstrap.installed(cfg) if _local(m)]
    except Exception as exc:
        raise ValueError("Cannot reach the local model server. Start it and recheck.") from exc


def require_pair(cfg, body):
    names = models(cfg)
    pair = body.get("chat"), body.get("review")
    if not all(m in names for m in pair):
        raise ValueError("Choose installed local models for both roles.")
    return pair


def require_routing(cfg, body):
    """(deep, easy) from the System page. Empty deep turns routing off; empty
    easy means the chat model answers easy turns. Both must be installed."""
    deep = (body.get("deep") or "").strip() if isinstance(body.get("deep") or "", str) else None
    easy = (body.get("easy") or "").strip() if isinstance(body.get("easy") or "", str) else None
    if deep is None or easy is None:
        raise ValueError("Choose installed local models for routing.")
    if not deep and not easy:
        return "", ""
    names = models(cfg)
    for tag in (deep, easy):
        if tag and tag not in names:
            raise ValueError("Choose installed local models for routing.")
    if deep and deep == cfg.get("model_name"):
        raise ValueError("Choose a deep model different from the chat model.")
    if easy and easy == cfg.get("model_name"):
        raise ValueError("Choose a quick-reply model different from the chat model, or none.")
    return deep, easy


def test_pair(cfg, body):
    from llm import create_backend_from_config
    pair = require_pair(cfg, body)
    backend = create_backend_from_config(cfg)
    for name in dict.fromkeys(pair):
        try:
            result = backend.chat(model=name, messages=[{"role": "user",
                "content": "Reply with only the word Ready. /no_think"}],
                options={"temperature": 0, "num_predict": 128})
            if not result["message"]["content"].strip():
                raise ValueError("Empty reply")
        except Exception as exc:
            raise ValueError(f"{name} did not return text. Check memory and model compatibility. "
                             "Your settings are unchanged.") from exc
    return "Received a test reply from " + " and ".join(dict.fromkeys(pair)) + ". Settings unchanged."


def download_name(cfg, body):
    from llm import _assert_local_ollama_host
    name = body.get("name")
    if cfg["inference_backend"] != "ollama" or body.get("confirmed") is not True:
        raise ValueError("Confirm the Ollama download first.")
    _assert_local_ollama_host()
    if not _local(name) or len(name) > 128 or not _TAG.fullmatch(name):
        raise ValueError("Enter a local Ollama library tag such as llama3.2:3b.")
    name = name.lower()
    if name.removesuffix(":latest") in {n.lower().removesuffix(":latest") for n in models(cfg)}:
        raise ValueError("Already installed. Select this model above or choose a different tag.")
    return name


class Download:
    """One stream per workspace. A reload can reattach to the same transfer."""
    def __init__(self, name):
        self.stop = threading.Event()
        self.state = dict(name=name, stage="Connecting to Ollama", completed=0, total=0, done=False)

    def run(self):
        name = self.state["name"]
        error = ""
        try:
            import ollama
            if self.stop.is_set():
                error = "Download stopped."
                return
            for part in ollama.Client(timeout=120).pull(name, stream=True):
                if self.stop.is_set():
                    error = "Download stopped. Ollama may keep partial files."
                    break
                self.state = dict(name=name, stage=part.status, completed=part.completed or 0,
                                  total=part.total or 0, done=False)
            else:
                if self.state["stage"] != "success":
                    error = "The download did not finish. Recheck installed models."
        except Exception:
            error = "Download failed. Check the tag, connection and free space on the Ollama machine."
        finally:
            self.state = dict(self.state, done=True, error=error)
