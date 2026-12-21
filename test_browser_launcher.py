"""Exercise actual process, profile lock and HTTP server without opening a desktop."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import httpx
import local_ui


OWNER = """
import bootstrap, webbrowser, hashlib
def opened(url):
    print('opened',hashlib.sha256(url.encode()).hexdigest(),flush=True)
    return True
webbrowser.open_new_tab=opened
bootstrap.main([])
"""


class Launch(unittest.TestCase):
    def test_browser_startup_does_not_need_reverse_dns(self):
        with patch("socket.getfqdn", side_effect=AssertionError("unexpected DNS lookup")):
            server, url = local_ui.make_server(local_ui.App({}))
        self.addCleanup(server.server_close)
        host, port = server.socket.getsockname()
        self.assertEqual(host, "127.0.0.1")
        self.assertEqual((server.server_name, server.server_port), (host, port))
        self.assertTrue(url.startswith(f"http://{host}:{port}/#"))

    def test_open_reopen_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, HOME=tmp, USERPROFILE=tmp,
                       SEEDLING_DB_PATH=str(Path(tmp)/"profile with spaces"))
            env.pop("AIDA_NO_BROWSER",None)
            previous = None
            for attempt in range(2):
                proc = subprocess.Popen([sys.executable,"-u","-c",OWNER], env=env,
                                        text=True,stdout=subprocess.PIPE)
                try:
                    for _ in range(3):
                        line = proc.stdout.readline()
                    self.assertTrue(line.startswith("Private address for this session only:"))
                    origin, key = line.strip().split()[-1].split("/#")
                    self.assertNotEqual(previous, key)
                    previous = key
                    opened = proc.stdout.readline()
                    self.assertTrue(opened.startswith("opened "))
                    if not attempt:
                        result = subprocess.run([sys.executable,"bootstrap.py"],env=env,
                                                capture_output=True,text=True,timeout=30)
                        self.assertEqual(result.returncode,0,result.stderr)
                        self.assertNotIn(key,result.stdout)
                        self.assertEqual(opened,proc.stdout.readline())
                        self.assertFalse(list((Path(tmp)/".aida-launch").rglob("open")))
                    with httpx.Client(base_url=origin,trust_env=False) as client:
                        page = client.get("/")
                        self.assertEqual(page.status_code, 200)
                        self.assertIn('src="/ribbon.js"', page.text)
                        self.assertIn("img-src 'self'", page.headers["Content-Security-Policy"])
                        for url, asset, mime in (
                            ("/favicon.ico", "docs/favicon.ico", "image/x-icon"),
                            ("/favicon.png", "docs/assets/favicon.png", "image/png"),
                            ("/apple-touch-icon.png", "docs/apple-touch-icon.png", "image/png"),
                        ):
                            self.assertIn(f'href="{url}"', page.text)
                            icon = client.get(url)
                            self.assertEqual(icon.status_code, 200)
                            self.assertEqual(icon.headers["Content-Type"], mime)
                            self.assertEqual(icon.content, (Path(__file__).parent / asset).read_bytes())
                            self.assertEqual(client.get("/" + asset).status_code, 404)
                        ribbon = client.get("/ribbon.js")
                        self.assertEqual(ribbon.status_code, 200)
                        self.assertTrue(ribbon.headers["Content-Type"].startswith("text/javascript"))
                        self.assertEqual(ribbon.content,
                                         (Path(__file__).parent/"docs/assets/ribbon.js").read_bytes())
                        self.assertEqual(client.get("/docs/assets/ribbon.js").status_code, 404)
                        headers={"Origin":origin,"X-Aida":key}
                        response=client.post("/api",headers=headers,json={"action":"state"})
                        self.assertEqual(response.status_code,200)
                        self.assertEqual(client.post("/api",json={"action":"state"}).status_code,403)
                finally:
                    proc.terminate()
                    proc.wait(timeout=10)
                    proc.stdout.close()

    def test_isolation_stale_request_and_unavailable_owner(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path,"home",return_value=Path(tmp)):
            with patch.object(local_ui.mem.storage,"_DB_PATH",Path(tmp)/"first"):
                folder = local_ui.launch_directory()
            with patch.object(local_ui.mem.storage,"_DB_PATH",Path(tmp)/"second"):
                self.assertNotEqual(folder,local_ui.launch_directory())
            request=folder/"request-abandoned"/"open"
            request.parent.mkdir()
            request.touch()
            old=time.time()-60
            os.utime(request,(old,old))
            with patch.object(local_ui,"open_tab") as browser:
                local_ui.handle_requests(folder,"unused")
                browser.assert_not_called()
            self.assertFalse(request.exists())
            with self.assertRaises(ValueError):
                local_ui.reopen(folder,timeout=.1)
            with patch.dict(os.environ,AIDA_NO_BROWSER="1"), self.assertRaises(ValueError):
                local_ui.reopen(folder)


if __name__=="__main__":
    unittest.main()
