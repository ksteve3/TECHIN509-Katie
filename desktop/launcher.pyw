"""Windows desktop entry point. Run with pythonw.exe from the RIBOT environment."""

import ctypes
import json
import logging
import msvcrt
import os
import shutil
import socket
import subprocess
import sys
import time
from contextlib import ExitStack
from http.client import HTTPConnection, HTTPException
from logging.handlers import RotatingFileHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ribot.private_paths import private_path
from ribot.desktop_edition import DEVELOPMENT_FOLDER, EDITION, RELEASE_FOLDER

RELEASE = "--edition-2.3" in sys.argv[1:]
RUNTIME = private_path(RELEASE_FOLDER if RELEASE else DEVELOPMENT_FOLDER)
WINDOW_TITLE = EDITION if RELEASE else "RIBOT Intelligence Preview"
MODEL = "qwen3.5:2b"
LOCAL = "127.0.0.1"


def fetch(port, path):
    connection = HTTPConnection(LOCAL, port, timeout=0.8)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        if response.status == 200:
            return response.read(32768)
    except (OSError, HTTPException):
        pass
    finally:
        connection.close()
    return None


def stop_child(child):
    if child.poll() is None:
        child.terminate()
        child.wait(timeout=8)


def start_child(stack, command, env):
    child = subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=subprocess.CREATE_NO_WINDOW)
    stack.callback(stop_child, child)
    return child


def model_available(stack, env):
    tags = fetch(11434, "/api/tags")
    if tags is None:
        program = shutil.which("ollama") or str(
            Path(os.environ["LOCALAPPDATA"]) / "Programs/Ollama/ollama.exe"
        )
        if Path(program).is_file():
            try:
                service = start_child(stack, [program, "serve"], env)
                for _ in range(40):
                    tags = fetch(11434, "/api/tags")
                    if tags or service.poll() is not None:
                        break
                    time.sleep(0.2)
            except OSError:
                logging.info("Ollama startup unavailable")
    try:
        return any(item.get("name") == MODEL for item in json.loads(tags or b"{}")["models"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def serve():
    def local_only(event, args):
        if event in ("socket.connect", "socket.sendto"):
            address = args[1]
            if isinstance(address, tuple) and address[0] not in (LOCAL, "::1", "localhost"):
                raise PermissionError("RIBOT desktop permits only local connections.")
        if event == "socket.getaddrinfo" and args[0] not in (None, LOCAL, "::1", "localhost"):
            raise PermissionError("External DNS disabled.")

    sys.addaudithook(local_only)
    from streamlit.web import cli
    sys.path.insert(0, str(ROOT))
    sys.argv = ["streamlit", "run", str(ROOT / "studio.py"), "--server.port", sys.argv[2],
                "--server.address", LOCAL, "--server.headless", "true",
                "--server.fileWatcherType", "none", "--browser.gatherUsageStats", "false"]
    cli.main()


def chrome_path():
    for location in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        path = Path(os.environ[location]) / "Google/Chrome/Application/chrome.exe"
        if path.is_file():
            return str(path)
    raise RuntimeError("Chrome could not be found. Check your existing Chrome installation.")


def run():
    RUNTIME.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        lock = stack.enter_context((RUNTIME / "session.lock").open("a+b"))
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            # Activate an existing window only if its title matches our application.
            ctypes.windll.user32.SetForegroundWindow(
                ctypes.windll.user32.FindWindowW(None, WINDOW_TITLE)
            )
            return
        handler = RotatingFileHandler(RUNTIME / "launcher.log", maxBytes=100000, backupCount=1)
        logging.basicConfig(level=logging.INFO, handlers=[handler],
                            format="%(asctime)s %(message)s")
        executable = chrome_path()
        env = dict(os.environ, OLLAMA_HOST=f"http://{LOCAL}:11434", OLLAMA_NO_CLOUD="1",
                   PYTHON_DOTENV_DISABLED="1", OPENAI_API_KEY=" ", RIBOT_EMBED="fake",
                   STREAMLIT_BROWSER_GATHER_USAGE_STATS="false")
        env["RIBOT_DESKTOP_EDITION"] = "2.3" if RELEASE else "development"
        ready = model_available(stack, env)
        env["RIBOT_DESKTOP_BACKEND"] = "ollama" if ready else "fake"
        with socket.socket() as reservation:
            reservation.bind((LOCAL, 0))
            port = reservation.getsockname()[1]
        server = start_child(stack, [sys.executable, "-B", __file__, "--serve", str(port)], env)
        for _ in range(75):
            if server.poll() is not None:
                raise RuntimeError("The local interface stopped during startup. Reopen RIBOT to retry.")
            if fetch(port, "/_stcore/health") == b"ok":
                break
            time.sleep(0.2)
        else:
            raise RuntimeError("The local interface did not become ready. Reopen RIBOT to retry.")
        browser_flags = []
        # The private one-use marker enables loopback-only test instrumentation.
        rehearsal = RUNTIME / "rehearsal.once"
        if RELEASE and rehearsal.is_file():
            rehearsal.unlink()
            browser_flags.extend(["--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0"])
        browser = start_child(stack, [
            executable, f"--app=http://{LOCAL}:{port}", f"--user-data-dir={RUNTIME / 'chrome'}",
            "--no-first-run", "--no-default-browser-check", "--disable-sync",
            "--disable-extensions", "--disable-background-mode", "--disable-background-networking",
            "--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=localhost;127.0.0.1;[::1]",
            "--disable-quic",
            "--window-size=1240,900",
        ] + browser_flags, env)
        stack.callback((RUNTIME / "rendered.pid").unlink, missing_ok=True)
        state = RUNTIME / "session.json"
        state.write_text(json.dumps(dict(launcher=os.getpid(), chrome=browser.pid,
                                         streamlit=server.pid, port=port, ollama=ready)))
        stack.callback(state.unlink, missing_ok=True)
        logging.info("Opened desktop window. Local model available: %s", ready)
        while browser.poll() is None:
            if server.poll() is not None:
                raise RuntimeError("The local interface stopped. Close this message and reopen RIBOT.")
            time.sleep(0.4)
        logging.info("Desktop window closed. Releasing owned services.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve"]:
        serve()
    else:
        try:
            run()
        except Exception as error:
            logging.error("Startup or shutdown failed (%s)", type(error).__name__)
            message = str(error) if isinstance(error, RuntimeError) else "Check the local installation and try again."
            ctypes.windll.user32.MessageBoxW(None, message, "RIBOT Desktop", 0x10)
