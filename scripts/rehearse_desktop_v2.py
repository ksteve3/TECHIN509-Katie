"""Exercise an isolated demo profile through the real Chrome window on Windows.

Run with the project's Python environment. The temporary browser-control port is
enabled for this rehearsal only. Screenshots are written to the explicit output dir.
"""

import argparse
import base64
import json
import os
from contextlib import closing
import shutil
import subprocess
import sys
import tempfile
import time
from http.client import HTTPConnection
from pathlib import Path

import psutil
import websocket

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "desktop/launcher.pyw"


def wait(operation, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = operation()
        if value:
            return value
        time.sleep(.2)
    raise TimeoutError(operation.__name__)


class Window:
    def __init__(self, port):
        conn = HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            conn.request("GET", "/json/list")
            pages = json.loads(conn.getresponse().read(64000))
        finally:
            conn.close()
        target = next(p for p in pages if p["type"]=="page" and p["url"].startswith("http://127.0.0.1:"))
        self.socket = websocket.create_connection(target["webSocketDebuggerUrl"], suppress_origin=True, timeout=5)
        self.sequence = 0
        self.external = set()
        self.call("Network.enable")

    def call(self, method, params=None):
        self.sequence += 1
        self.socket.send(json.dumps({"id":self.sequence,"method":method,"params":params or {}}))
        while True:
            message = json.loads(self.socket.recv())
            if message.get("method") == "Network.requestWillBeSent":
                url = message["params"]["request"]["url"]
                if url.startswith(("http:", "https:")) and not url.startswith("http://127.0.0.1:"):
                    self.external.add(url.partition("://")[2].partition("/")[0])
            if message.get("id") == self.sequence:
                if "error" in message:
                    raise RuntimeError(message["error"]["message"])
                return message.get("result", {})

    def evaluate(self, expression):
        output = self.call("Runtime.evaluate", {"expression":expression,"returnByValue":True})
        if "exceptionDetails" in output:
            raise RuntimeError("Browser interaction failed.")
        return output["result"].get("value")

    def see(self, label, seconds=20):
        try:
            wait(lambda: self.evaluate("document.body?.innerText.includes("+json.dumps(label)+")"),seconds)
        except TimeoutError:
            raise AssertionError("Interface did not show "+label) from None

    def click(self, label, index=0):
        expression = ("Array.from(document.querySelectorAll('button,summary')).filter(e => "
                      "(e.querySelector('p')?.innerText || e.innerText).trim()==="+json.dumps(label)+f")[{index}]")
        wait(lambda:self.evaluate(f"!!({expression})"))
        self.evaluate(f"({expression}).click()")

    def picture(self, dest):
        data = self.call("Page.captureScreenshot", {"format":"png"})["data"]
        dest.write_bytes(base64.b64decode(data))


def main(output, visuals=False):
    sys.path.insert(0, str(ROOT))
    from ribot.private_paths import private_path
    allowed = private_path("benchmarks")
    if not output.resolve().is_relative_to(allowed):
        raise ValueError("Store rehearsal artifacts in Local AppData's RIBOT benchmarks folder.")
    output.mkdir(parents=True, exist_ok=True)
    local = Path(os.environ["LOCALAPPDATA"])
    inventory = next(iter(sorted((local/"RIBOT").glob("zim-library-*.json"),reverse=True)))
    with tempfile.TemporaryDirectory(prefix="ribot-rehearsal-",dir=allowed) as temp:
        folder = Path(temp)
        private = folder/"RIBOT"
        private.mkdir()
        shutil.copyfile(inventory, private/inventory.name)
        runtime = private/"desktop-intelligence"
        sys.path.insert(0, str(ROOT))
        from ribot.local_library import LibraryStore
        inventory_rows = json.loads(inventory.read_text(encoding="utf-8-sig"))["archives"]
        ids = [r["uuid"] for r in inventory_rows if r.get("language") == "eng"
               and (r.get("title"), r.get("publication_date")) in
               {("Appropedia","2026-02-26"), ("Vikidia","2026-03-12")}]
        assert len(ids) == 2
        LibraryStore(runtime).set("approved_archives",ids)
        env = dict(os.environ, LOCALAPPDATA=temp, PYTHONDONTWRITEBYTECODE="1")
        # Inject a loopback debugging port exclusively into this temporary Chrome profile.
        harness = ("import runpy,sys; d=runpy.run_path(sys.argv[1]); "
                   "f=d['run']; scope=f.__globals__; start=scope['start_child']; "
                   "scope['start_child']=lambda s,c,e:start(s,c+(['--remote-debugging-port=0'] "
                   "if any(str(v).startswith('--app=') for v in c) else []),e); f()")
        child = subprocess.Popen([sys.executable,"-B","-c",harness,str(LAUNCHER)],
                                 cwd=ROOT,env=env,creationflags=subprocess.CREATE_NO_WINDOW)
        window = None
        owned = []
        try:
            state = runtime/"session.json"
            wait(lambda: state.is_file(),30)
            session = json.loads(state.read_text())
            owned = [psutil.Process(session[k]) for k in ("chrome","streamlit")]
            active_port = runtime/"chrome/DevToolsActivePort"
            wait(active_port.is_file)
            window = Window(int(active_port.read_text().splitlines()[0]))
            window.see("Knowledge without a connection.")
            print("Desktop rendered; Ollama ready:",session["ollama"],flush=True)
            assert session["ollama"]
            marker = runtime/"rendered.pid"
            wait(marker.is_file)
            owned.append(psutil.Process(int(marker.read_text())))
            duplicate = subprocess.run([sys.executable,"-B",str(LAUNCHER)],cwd=ROOT,env=env,
                                       creationflags=subprocess.CREATE_NO_WINDOW,timeout=8)
            assert duplicate.returncode == 0 and json.loads(state.read_text()) == session
            window.picture(output/"welcome.png")
            window.click("Emergency preparedness")
            window.see("Ollama evidence check",45)
            if visuals:
                window.evaluate("document.querySelector('[data-testid=stChatInputTextArea]').focus()")
                window.call("Input.insertText", {"text":
                    "What electrical conversion allows household appliances to use electricity from solar panels?"})
                window.evaluate("document.querySelector('[data-testid=stChatInputSubmitButton]').click()")
                window.see("doe_solar_pv.md:1",45)
                window.click("Sources and evidence",1)
                window.see("Locally generated conceptual illustration",10)
                window.evaluate("""Array.from(document.querySelectorAll('p')).find(
                    e=>e.innerText.includes('Locally generated conceptual illustration')).scrollIntoView({block:'center'})""")
                window.picture(output / "visual-diagram.png")
            window.see("water",5)
            window.click("Archive manager")
            window.see("Verify archive search")
            window.click("Verify archive search")
            window.see("Verified this session · 2",65)
            window.click("New chat")
            window.see("Renewable energy")
            window.click("Renewable energy")
            window.see("Appropedia · Solar energy")
            window.see("Vikidia · Sun")
            window.picture(output/"archive-answer.png")
            window.click("Sources and evidence")
            if visuals:
                window.click("Show source illustration", 1)
                window.see("The Sun as viewed by a satellite.")
                window.see("Retrieved source image")
                window.evaluate("""Array.from(document.querySelectorAll('img')).find(
                    e=>e.closest('[data-testid=stImage]') && e.width>200).scrollIntoView({block:'center'})""")
                window.picture(output / "visual-archive.png")
            window.click("Read local article")
            window.see("Local article text")
            window.click("Offline tools")
            window.click("Calculate")
            window.see("12 US gallons")
            print("External hosts observed after attachment:",sorted(window.external),flush=True)
            assert not window.external
            from sqlite3 import connect
            with closing(connect(runtime/"library.sqlite3")) as db:
                turns = db.execute("SELECT question,details FROM turns ORDER BY id").fetchall()
                assert len(turns)==(3 if visuals else 2)
                for question, details in turns:
                    data = json.loads(details)
                    print("Saved:",question,data["backend"],
                          [h.get("path",h.get("chunk_id")) for h in data["evidence"]],flush=True)
            window.click("What is solar energy?")
            window.see("Vikidia · Sun")
        finally:
            if window:
                try:
                    window.call("Browser.close")
                except (OSError,websocket.WebSocketException):
                    pass
                window.socket.close()
            if child.poll() is None and not window and owned and owned[0].is_running():
                owned[0].terminate()
            child.wait(timeout=22)
        assert child.returncode == 0 and not state.exists() and not any(p.is_running() for p in owned)
        listener = HTTPConnection("127.0.0.1", session["port"],timeout=1)
        try:
            listener.request("GET","/_stcore/health")
        except OSError:
            pass
        else:
            raise AssertionError("Streamlit still accepts connections after the window closed.")
        finally:
            listener.close()
        print("Duplicate launch, reopened conversation, window shutdown and child cleanup passed.")


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    parser.add_argument("--visuals", action="store_true")
    args = parser.parse_args()
    main(args.output, args.visuals)
