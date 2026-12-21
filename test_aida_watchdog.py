"""Offline process tests. Use disposable profiles and never change the real Dock."""
from pathlib import Path
import os
import plistlib
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from scripts import aida_watchdog as watchdog
from scripts.macos import install

ROOT = Path(__file__).resolve().parent
WATCH = ROOT / "scripts/aida_watchdog.py"


def wait_for(fn, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(0.1)
    raise AssertionError("Timed out waiting for launch or shutdown")


class Policy(unittest.TestCase):
    def test_retry_limit_and_stability_reset(self):
        streak = watchdog.Retries()
        self.assertEqual([streak.delay(1) for _ in range(5)], [1, 2, 4, 8, None])
        self.assertEqual(streak.delay(60), 1)

    def test_ollama_external_or_owned(self):
        model = watchdog.LocalOllama("ollama")
        with patch("socket.create_connection") as connect, patch("subprocess.Popen") as start:
            model.check(1)
            model.close()
            start.assert_not_called()
            connect.side_effect = ConnectionRefusedError
            model.check(6)
            first = start.return_value
            first.poll.return_value = None
            model.check(11)
            self.assertEqual(start.call_count, 1)
            first.poll.return_value = 1
            model.check(16)
            self.assertEqual(start.call_count, 2)
            first.poll.return_value = None
            model.close()
            first.terminate.assert_called_once()

    def test_dock_match_and_no_duplicate(self):
        app = ROOT / "Home with spaces/Applications/Aida.app"
        settings = {"persistent-apps": [{"tile-data": {"file-data": {"_CFURLString": app.as_uri()+"/"}}}]}
        with patch("subprocess.check_output", return_value=plistlib.dumps(settings)), patch.object(install,"run") as run:
            install.pin(app)
            run.assert_not_called()

    @unittest.skipUnless(sys.platform == "darwin", "Mac app bundle")
    def test_build_and_verify_local_app(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            root = stage / "Install with spaces"
            app = install.build(stage, root)
            info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
            self.assertEqual(info["AidaRoot"], str(root))
            self.assertEqual(info["CFBundleIdentifier"], install.BUNDLE_ID)
            self.assertEqual((app / "Contents/Resources/aida_watchdog.py").read_bytes(), WATCH.read_bytes())
            self.assertTrue((app / "Contents/Resources/Aida.icns").stat().st_size)


@unittest.skipUnless(os.name == "posix", "POSIX launchers")
class Server(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.env = dict(os.environ, HOME=str(self.root), AIDA_NO_BROWSER="1",
                        SEEDLING_DB_PATH=str(self.root / "memory"), PYTHONUNBUFFERED="1")
        self.err = self.root / "diagnostics"

    def launch(self, *command):
        with self.err.open("wb") as err:
            self.proc = subprocess.Popen(command, env=self.env, cwd=self.root,
                                         stderr=err, stdout=subprocess.DEVNULL)
        self.addCleanup(self.stop)

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=15)

    def test_real_workspace_recovers_and_ctrl_c_stops(self):
        # Use the real run script, profile lock and HTTP server. Store only
        # the PID, loopback port and a digest of the ephemeral session key.
        import httpx
        import filelock
        (self.root / "scripts").mkdir()
        shutil.copyfile(WATCH, self.root / "scripts/aida_watchdog.py")
        shutil.copyfile(ROOT / "run.sh", self.root / "run.sh")
        python = self.root / ".venv/bin/python"
        python.parent.mkdir(parents=True)
        python.write_text('#!/bin/sh\nexec ' + shlex.quote(sys.executable) + ' "$@"\n')
        python.chmod(0o700)
        (self.root / "bootstrap.py").write_text(f"""
import os, sys, hashlib
sys.path.insert(0, {str(ROOT)!r})
import bootstrap, local_ui
make = local_ui.make_server
def capture(app):
    server, url = make(app)
    with open({str(self.root / "ready")!r}, "a") as f:
        print(os.getpid(), server.server_port, hashlib.sha256(url.encode()).hexdigest(), file=f)
    return server, url
local_ui.make_server = capture
bootstrap.main(sys.argv[1:])
""")
        self.launch("bash", "run.sh")
        ready = self.root / "ready"

        def worker(n):
            wait_for(lambda: ready.exists() and len(ready.read_text().splitlines()) >= n)
            pid, port, digest = ready.read_text().splitlines()[n-1].split()
            with httpx.Client(trust_env=False) as client:
                self.assertEqual(client.get("http://127.0.0.1:" + port + "/").status_code, 200)
            return int(pid), digest

        old, key = worker(1)
        os.kill(old, signal.SIGKILL)
        new, replacement = worker(2)
        self.assertNotEqual(old, new)
        self.assertNotEqual(key, replacement)
        self.proc.send_signal(signal.SIGINT)
        self.assertEqual(self.proc.wait(timeout=15), 0)
        self.assertEqual(len(ready.read_text().splitlines()), 2)
        with filelock.FileLock(self.env["SEEDLING_DB_PATH"]+".lock", timeout=0):
            pass

    def test_phone_finish_exits_watchdog_and_allows_relaunch(self):
        # Both HTTP listeners and the watchdog are real. Substitute a local
        # transport for the paired phone, isolated from the user's tailnet.
        import httpx
        import filelock
        ready = self.root / "ports"
        (self.root / "bootstrap.py").write_text(f"""
import sys, threading
from unittest.mock import Mock
sys.path.insert(0, {str(ROOT)!r})
import aida_phone, local_ui
def start(app, folder, make):
    gate = Mock(address=("127.0.0.1",0))
    gate.allow.return_value = True
    app.session = Mock()
    app.session.end.side_effect = lambda: open("saved","a").write("s")
    server, url = make(app, phone=gate)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    with open("ports","a") as f:
        print(url, file=f)
    return threading.Event()
aida_phone.start = start
local_ui.serve(dict(model_name="test",inference_backend="test"))
""")
        for n in (1,2):
            self.launch(sys.executable, WATCH, "web")
            wait_for(lambda:ready.exists() and len(ready.read_text().splitlines()) == n)
            url = ready.read_text().splitlines()[-1].rstrip("/")
            with httpx.Client(base_url=url,trust_env=False,
                              headers={"Origin":url,"X-Aida":"paired-iphone"}) as client:
                self.assertEqual(client.post("/api",json={"action":"doctor"}).status_code,200)
                self.assertTrue(client.post("/api",json={"action":"finish"}).json()["data"]["quitting"])
            self.assertEqual(self.proc.wait(timeout=12),0)
            self.assertEqual((self.root/"saved").read_text(),"s"*n)
            self.assertEqual(len(ready.read_text().splitlines()),n)
            with filelock.FileLock(self.env["SEEDLING_DB_PATH"]+".lock", timeout=0):
                pass

    def test_quit_during_backoff(self):
        (self.root / "bootstrap.py").write_text("open('started','a').write('x')\nraise SystemExit(9)")
        self.launch(sys.executable, WATCH, "web")
        wait_for(lambda: b"Restarting" in self.err.read_bytes())
        self.stop()
        self.assertEqual(self.proc.returncode, 0)
        self.assertEqual((self.root / "started").read_text(), "x")

    def test_clean_exit_never_restarts(self):
        (self.root / "bootstrap.py").write_text("open('started','a').write('x')")
        self.launch(sys.executable, WATCH, "web")
        self.assertEqual(self.proc.wait(timeout=8), 0)
        self.assertEqual((self.root / "started").read_text(), "x")


if __name__ == "__main__":
    unittest.main()
