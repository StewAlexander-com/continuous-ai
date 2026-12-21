"""Supervise one foreground Aida web process. No login service or stored URLs."""
import os
import shutil
import signal
import socket
import subprocess
import sys
import time


class Retries:
    """Four restarts per crash streak. A minute of stability resets the budget."""
    def __init__(self):
        self.failures = 0

    def delay(self, uptime):
        if uptime >= 60:
            self.failures = 0
        self.failures += 1
        return 2 ** (self.failures - 1) if self.failures <= 4 else None


class LocalOllama:
    """Use an existing loopback server, or supervise the one we start."""
    def __init__(self, binary):
        self.binary = binary
        self.child = None
        self.next_check = 0
        self.failures = 0

    def check(self, now):
        if now < self.next_check:
            return
        self.next_check = now + 5
        if self.child and self.child.poll() is None:
            return
        try:
            with socket.create_connection(("127.0.0.1", 11434), timeout=0.5):
                self.failures = 0
                return
        except ConnectionRefusedError:
            pass
        except OSError:
            return  # A timeout isn't evidence that the port is free.
        try:
            self.child = subprocess.Popen([self.binary, "serve"], stdin=subprocess.DEVNULL,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.child = None
        self.failures = min(5, self.failures + 1)
        self.next_check = now + min(60, 5 * 2 ** (self.failures - 1))

    def close(self):
        if self.child and self.child.poll() is None:
            self.child.terminate()


def supervise(command, model=None, parent=None):
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)

    def finished():
        return stopping or (parent is not None and parent != os.getppid())

    retries = Retries()
    child = None
    try:
        while not finished():
            started = time.monotonic()
            if model:
                model.check(started)
            if finished():
                break
            # Only the supervisor handles terminal signals. Forward one
            # interrupt so Aida can finish its session and release the lock.
            child = subprocess.Popen(command, start_new_session=True)
            while child.poll() is None:
                if finished():
                    return 0
                if model:
                    model.check(time.monotonic())
                time.sleep(0.2)
            if finished() or child.returncode in (0, -signal.SIGINT):
                return 0  # Includes opening an already-running profile.
            delay = retries.delay(time.monotonic() - started)
            if delay is None:
                print("Aida stopped repeatedly. Check setup before restarting.", file=sys.stderr)
                return 1
            print(f"Aida exited unexpectedly. Restarting in {delay}s.", file=sys.stderr, flush=True)
            deadline = time.monotonic() + delay
            while not finished() and time.monotonic() < deadline:
                time.sleep(0.1)
        return 0
    finally:
        if child and child.poll() is None:
            child.send_signal(signal.SIGINT)
            child.wait()
        if model:
            model.close()


def main(args):
    parent = None
    model = None
    if args == ["--dock"]:
        # The app sets its working directory to the installation selected
        # when the user built it. The watchdog itself lives inside the app.
        parent = os.getppid()
        if parent == 1:
            return 0
        sys.path.insert(0, os.getcwd())
        import bootstrap
        binary = shutil.which("ollama")
        if binary and bootstrap.effective()["inference_backend"] == "ollama":
            model = LocalOllama(binary)
        args = ["web"]
    return supervise([sys.executable, "-B", "bootstrap.py", *args], model, parent)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
