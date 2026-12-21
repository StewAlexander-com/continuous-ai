"""Local-only checks for the iPhone listener. Never touch the real Tailscale profile."""
import os
import plistlib
import subprocess
import sys
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import httpx
import aida_phone as phone
import local_ui
from scripts.macos import availability


class Gate(unittest.TestCase):
    def setUp(self):
        self.mac = dict(ID="mac", UserID=7, TailscaleIPs=["100.64.0.1"])
        self.peer = dict(ID="iphone", UserID=7, Online=True, OS="iOS", TailscaleIPs=["100.64.0.2"])
        self.file = Path(self.enterContext(tempfile.TemporaryDirectory())) / "iphone.json"
        self.net = self.enterContext(patch.object(phone, "network", return_value=(self.mac,[self.peer])))
        self.iface = self.enterContext(patch.object(phone, "tunnel", return_value=12))
        phone.pair(self.file, "100.64.0.2")

    def test_address_and_device_pinning(self):
        gate = phone.Phone(self.file)
        client = Mock()
        gate.bind(client)
        client.setsockopt.assert_called_once_with(socket.IPPROTO_IP, phone.IP_BOUND_IF, 12)
        for source in ("100.64.0.3", "127.0.0.1", "192.168.1.3"):
            self.assertFalse(gate.allow(client, (source, 1)))
        allowed = lambda: gate.allow(client, ("100.64.0.2", 1))
        self.assertTrue(allowed())
        for node, changes in ((self.peer,dict(ID="different")), (self.peer,dict(Expired=True)),
                            (self.peer,dict(UserID=42)), (self.mac,dict(ID="other")),
                            (self.peer,dict(OS="Linux")), (self.peer,dict(TailscaleIPs=["192.168.0.1"]))):
            with patch.dict(node,changes):
                self.assertFalse(allowed())
        self.iface.return_value=22
        self.assertFalse(allowed())
        self.iface.return_value=12
        self.file.unlink()
        self.assertFalse(allowed())

    def test_tailscale_down(self):
        gate = phone.Phone(self.file)
        self.net.side_effect=OSError()
        self.assertFalse(gate.allow(Mock(), ("100.64.0.2", 1)))

    def test_expired_device_cannot_pair(self):
        self.peer["Expired"]=True
        with self.assertRaises(ValueError):
            phone.pair(self.file,"100.64.0.2")


class Startup(unittest.TestCase):
    def test_launchd_without_terminal(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(
                phone.subprocess, "check_output",
                return_value=b'{"BackendState":"Running","Self":{"ID":"mac","UserID":7}}') as call:
            mac, peers = phone.network()
            self.assertEqual(mac["ID"], "mac")
            self.assertEqual(call.call_args.kwargs["env"]["TAILSCALE_BE_CLI"], "1")

    def test_unpaired_has_no_listener(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(phone, "network") as network:
            make_server = Mock()
            phone.start(None, Path(folder), make_server).set()
            network.assert_not_called()
            make_server.assert_not_called()

    def test_fixed_phone_address_even_when_desktop_changes(self):
        app = local_ui.App({})
        gate = Mock(address=("127.0.0.1",0))
        gate.allow.return_value = True
        with local_ui.make_server(app)[0] as first, local_ui.make_server(app)[0] as second:
            self.assertNotEqual(first.server_port, second.server_port)
            with local_ui.make_server(app, phone=gate)[0] as mobile:
                gate.address = mobile.server_address
                self.assertTrue(mobile.server_port)
            server, url = local_ui.make_server(app, phone=gate)
            with server:
                self.assertEqual(server.server_address, gate.address)
                self.assertNotIn("#",url)


@unittest.skipUnless(sys.platform == "darwin", "Mac login items")
class Availability(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        info = self.home / "Applications/Aida.app/Contents/Info.plist"
        info.parent.mkdir(parents=True)
        info.write_bytes(plistlib.dumps(dict(CFBundleIdentifier=availability.BUNDLE_ID,
                                             AidaRoot=str(availability.ROOT))))
        self.agents = self.home / "Library/LaunchAgents"
        self.run = self.enterContext(patch.object(availability.subprocess, "run"))
        self.run.return_value.returncode = 0

    def test_login_runs_once_and_leaves_custom_items_alone(self):
        availability.configure("login", True, self.home)
        path, = self.agents.glob("*.plist")
        job = plistlib.loads(path.read_bytes())
        self.assertTrue(job["RunAtLoad"])
        self.assertNotIn("KeepAlive", job)
        self.assertEqual(job["ProgramArguments"][-1], str(self.home / "Applications/Aida.app"))
        self.run.assert_not_called()
        original = path.read_bytes()
        path.write_bytes(plistlib.dumps(dict(job, KeepAlive=True)))
        for enabled in (True, False):
            with self.assertRaises(ValueError):
                availability.configure("login", enabled, self.home)
        path.write_bytes(original)
        availability.configure("login", False, self.home)
        self.assertFalse(path.exists())

    def test_helper_install_failure_and_removal(self):
        def run(command, **kwargs):
            if command[0] == "/usr/bin/swiftc":
                Path(command[-1]).touch()
            if "bootstrap" in command and fail:
                raise subprocess.CalledProcessError(1, command)
            return Mock(returncode=0)
        self.run.side_effect = run
        fail = True
        with self.assertRaises(subprocess.CalledProcessError):
            availability.configure("lid", True, self.home)
        self.assertEqual(list(self.agents.glob("*.plist")), [])
        fail = False
        availability.configure("lid", True, self.home)
        path, = self.agents.glob("*.plist")
        job = plistlib.loads(path.read_bytes())
        self.assertTrue(job["KeepAlive"])
        self.assertEqual(len(job["ProgramArguments"]), 1)
        self.assertEqual(Path(job["ProgramArguments"][0]).name, "AidaLid")
        availability.configure("lid", False, self.home)
        self.assertFalse(path.exists())


class Chat(unittest.TestCase):
    def setUp(self):
        self.app = local_ui.App(dict(model_name="a",inference_backend="test"))
        self.gate = Mock(address=("127.0.0.1",0))
        self.gate.allow.return_value = True
        self.server, url = local_ui.make_server(self.app, phone=self.gate)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.client = self.enterContext(httpx.Client(base_url=url,trust_env=False,
            headers={"Origin":url.rstrip("/"),"X-Aida":"paired-iphone"}))

    def test_only_chat(self):
        self.assertIn("data-phone",self.client.get("/").text)
        self.assertEqual(self.client.get("/apple-touch-icon.png").status_code,200)
        for op in ("import","export","models","state","provenance","model-download",
                   "preview","edit","forget","add","shadow","selection","recall_excerpts","future"):
            self.assertEqual(self.client.post("/api",json={"action":op}).status_code,403)
        self.assertEqual(self.client.post("/api",json={"action":"chat","file":""}).status_code,403)
        status=self.client.post("/api",json={"action":"doctor"}).json()["data"]
        self.assertNotIn("models",status)
        self.assertEqual(status["chat"],"a")
        self.assertEqual(self.client.post("/api",json={"action":"voice","command":"status"}).status_code,200)
        with patch.object(self.app,"call",return_value="Hello"):
            self.assertEqual(self.client.post("/api",json={"action":"chat","text":"Hi"}).json()["data"],"Hello")
            response=self.client.post("/document",content=b'{"filename":"test.txt","text":"Read"}\nabc')
            self.assertEqual(response.status_code,202)
            with self.app.guard:
                self.assertTrue(self.app.review_job.status()["done"])
        self.assertFalse(self.app.quit_requested.is_set())

    def test_end_saves_once_and_blocks_late_requests(self):
        session = self.app.session = Mock()
        self.assertEqual(self.client.post("/api",json={"action":"finish"}).json()["data"], {"quitting":True})
        self.assertTrue(self.app.quit_requested.wait(1))
        session.end.assert_called_once_with()
        for action in ("chat", "finish", "doctor"):
            self.assertEqual(self.client.post("/api",json={"action":action}).status_code,503)
        self.assertEqual(self.client.post("/document",content=b'{}').status_code,503)
        session.end.assert_called_once_with()

    def test_conflict_or_failed_save_does_not_quit(self):
        session = self.app.session = Mock()
        finish = lambda: self.client.post("/api",json={"action":"finish"})
        with self.app.guard:
            self.assertEqual(finish().status_code,409)
        self.app.download = Mock(state={"done":False})
        self.assertEqual(finish().status_code,409)
        self.app.download = None
        session.end.assert_not_called()
        session.end.side_effect = OSError("save failed")
        self.assertEqual(finish().status_code,500)
        self.assertFalse(self.app.quit_requested.is_set())
        self.assertIs(self.app.session,session)

    def test_lost_acknowledgement_after_save_still_exits(self):
        session = self.app.session = Mock()
        with patch.object(self.server.RequestHandlerClass, "reply", side_effect=BrokenPipeError):
            with self.assertRaises(httpx.TransportError):
                self.client.post("/api",json={"action":"finish"})
        self.assertTrue(self.app.quit_requested.wait(1))
        session.end.assert_called_once_with()

    def test_spoofed_browser_headers(self):
        for headers in ({"Origin":"https://example.com"},{"Host":"localhost"},{"X-Aida":""}):
            for path in ("/api","/document"):
                self.assertEqual(self.client.post(path,json={"action":"doctor"},headers=headers).status_code,403)

    def test_desktop_key_is_separate(self):
        with local_ui.make_server(self.app)[0] as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            url = "http://127.0.0.1:"+str(server.server_port)
            try:
                self.assertNotIn("data-phone",self.client.get(url+"/").text)
                self.assertEqual(self.client.post(url+"/api",headers={"Origin":url},json={"action":"doctor"}).status_code,403)
                self.assertEqual(self.client.post(url+"/api",headers={"Origin":url},json={"action":"finish"}).status_code,403)
                self.assertFalse(self.app.quit_requested.is_set())
            finally:
                server.shutdown()


if __name__ == "__main__":
    unittest.main()
