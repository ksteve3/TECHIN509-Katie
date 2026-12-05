"""Serve the private catalog UI on the local Windows laptop only."""

import sys
from pathlib import Path

from streamlit.web import cli


def guard(event, args):
    if event in ("socket.connect", "socket.sendto") and isinstance(args[1], tuple):
        host = args[1][0]
    elif event == "socket.getaddrinfo":
        host = args[0]
    else:
        return
    if host not in (None, "127.0.0.1", "::1", "localhost"):
        raise PermissionError("The catalog permits only local connections.")


if __name__ == "__main__":
    sys.addaudithook(guard)
    app = Path(__file__).resolve().parents[1] / "catalog_app.py"
    sys.path.insert(0, str(app.parent))
    sys.argv = ["streamlit","run",str(app),"--server.address","127.0.0.1",
                "--server.port","8762","--server.headless","true","--server.fileWatcherType","none",
                "--browser.gatherUsageStats","false"]
    cli.main()
