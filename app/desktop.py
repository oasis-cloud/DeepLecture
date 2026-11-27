"""安装包入口：在本机打开 DeepLecture，并记住用户目录里的课程。"""

from __future__ import annotations

import os
import socket
import threading
import webbrowser
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8765


def _busy() -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.4)
        return sock.connect_ex((HOST, PORT)) == 0


def main() -> None:
    os.environ.setdefault("BILI_STUDY_DATA", str(Path.home() / "DeepLecture"))
    url = f"http://{HOST}:{PORT}"
    if _busy():
        webbrowser.open(url)
        return
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    import uvicorn

    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=False)


if __name__ == "__main__":
    main()
