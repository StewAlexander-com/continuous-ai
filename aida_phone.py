"""Private Mac-only listener for a single paired Tailscale iPhone."""
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import sys
import subprocess
import tempfile
import threading

CLI = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
PORT = 8765
# Darwin netinet/in.h. Python 3.12 does not export this constant.
IP_BOUND_IF = getattr(socket, "IP_BOUND_IF", 25)
RANGE = ipaddress.ip_network("100.64.0.0/10")
ACTIONS = frozenset(("chat", "voice", "audio", "doctor", "review-status", "review-stop", "finish"))


def network():
    data = json.loads(subprocess.check_output(
        [CLI, "status", "--json"], stderr=subprocess.DEVNULL, timeout=5,
        # Dock and login processes have no TERM. Ask the Mac app for CLI output.
        env=dict(os.environ, TAILSCALE_BE_CLI="1")))
    mac = data.get("Self") or {}
    if data.get("BackendState") != "Running" or not mac.get("ID") or not mac.get("UserID") or mac.get("Expired"):
        raise ValueError("Connect Tailscale on this Mac.")
    return mac, (data.get("Peer") or {}).values()


def ipv4(node):
    for addr in node.get("TailscaleIPs") or ():
        if ipaddress.ip_address(addr) in RANGE:
            return addr
    raise ValueError("Missing Tailscale IPv4 address.")


def identity(mac, peer):
    if (peer.get("OS") != "iOS" or peer.get("Expired") or not peer.get("ID")
            or peer.get("UserID") != mac["UserID"] or peer["ID"] == mac["ID"]):
        raise ValueError("Choose your own signed-in iPhone.")
    return dict(mac=mac["ID"], device=peer["ID"], user=mac["UserID"],
                address=ipv4(mac), phone=ipv4(peer))


def pair(file, address):
    mac, peers = network()
    if not address:
        raise ValueError("Run bash run.sh iphone pair with the iPhone's Tailscale IPv4 address.")
    peer = next((p for p in peers if address in (p.get("TailscaleIPs") or ())), None)
    if not peer or not peer.get("Online"):
        raise ValueError("Connect this iPhone to Tailscale first.")
    data = identity(mac, peer)
    tunnel(data["address"])
    with tempfile.TemporaryDirectory(dir=file.parent) as tmp:
        path = Path(tmp) / "pair"
        path.write_text(json.dumps(data))
        path.chmod(0o600)
        os.replace(path, file)
    return data


def tunnel(address):
    # Fail closed if the address is not assigned to a Mac VPN interface.
    info = subprocess.check_output(["/sbin/ifconfig", "-a"], text=True, timeout=4)
    for block in re.split(r"\n(?=\w+:)", info):
        name = block.partition(":")[0]
        if re.fullmatch(r"utun\d+", name) and re.search(
                r"\binet " + re.escape(address) + r"\s", block):
            return socket.if_nametoindex(name)
    raise ValueError("Tailscale tunnel not available.")


class Phone:
    def __init__(self, file):
        self.file = file
        self.pairing = json.loads(file.read_text())
        self.address = (self.pairing["address"], PORT)
        self.interface = tunnel(self.address[0])
        if not self.valid():
            raise ValueError("Tailscale device changed or expired.")

    def valid(self):
        mac, peers = network()
        peer = next((p for p in peers if p.get("ID") == self.pairing["device"]), None)
        return (peer is not None and identity(mac, peer) == self.pairing
                and json.loads(self.file.read_text()) == self.pairing
                and self.interface == tunnel(self.address[0]))

    def bind(self, sock):
        sock.setsockopt(socket.IPPROTO_IP, IP_BOUND_IF, self.interface)

    def allow(self, sock, source):
        if source[0] != self.pairing["phone"]:
            return False
        try:
            sock.settimeout(60)
            return self.valid()
        except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
            return False


def start(app, folder, make_server):
    """Reconnect after VPN loss or a delayed login. Never change the desktop listener."""
    file = folder / "iphone.json"
    stop = threading.Event()
    if sys.platform != "darwin" or not file.is_file():
        return stop

    def supervise():
        while not stop.is_set() and file.is_file():
            try:
                phone = Phone(file)
                server, _ = make_server(app, phone=phone)
                with server:
                    server.timeout = 0.5
                    while not stop.is_set() and phone.valid():
                        for _ in range(40):
                            if stop.is_set():
                                return
                            server.handle_request()
            except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
                pass  # VPN unavailable, configuration changed, or port occupied.
            stop.wait(5)

    threading.Thread(target=supervise, name="Aida iPhone", daemon=True).start()
    return stop


def main():
    import argparse
    import platform

    parser = argparse.ArgumentParser(description="Private iPhone access for Aida on Mac")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pair", help="Allow one iPhone").add_argument("address", metavar="IPHONE_IP")
    commands.add_parser("off", help="Revoke the pairing")
    commands.add_parser("status", help="Show the paired address")
    for cmd in ("login", "lid"):
        commands.add_parser(cmd).add_argument("mode", choices=("on", "off"))
    args = parser.parse_args()
    if sys.platform != "darwin" or int(platform.mac_ver()[0].split(".")[0]) < 14:
        raise ValueError("iPhone access requires macOS 14 or later.")
    if args.command in ("login", "lid"):
        from scripts.macos.availability import configure
        return configure(args.command, args.mode == "on", Path.home())

    import local_ui
    file = local_ui.launch_directory() / "iphone.json"
    if args.command == "off":
        file.unlink(missing_ok=True)
        print("iPhone access disabled. New connections are blocked.")
        return
    if args.command == "pair":
        pair(file, args.address)
        print("Pairing saved. Quit and reopen Aida on this Mac.")
    if not file.is_file():
        print("No iPhone paired for this profile.")
        return
    phone = Phone(file)
    print(f"Paired iPhone {phone.pairing['phone']} · http://{phone.address[0]}:{PORT}/")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc))
