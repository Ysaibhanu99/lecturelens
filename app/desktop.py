"""Run the local workspace in a persistent Windows WebView2 profile."""

from contextlib import closing, contextmanager
import ctypes
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from threading import Thread

from filelock import FileLock, Timeout
from werkzeug.serving import make_server

from app.api import create_app
from core.settings import DATABASE

ICON = Path(__file__).resolve().parents[1] / "ui" / "static" / "brand" / "LectureLens.ico"


@contextmanager
def workspace():
    """Reuse the development server or shut down only the server we start."""
    host, port = "127.0.0.1", 5000
    url = f"http://{host}:{port}"
    try:
        with closing(HTTPConnection(host, port, timeout=5)) as probe:
            probe.request("GET", "/api/health")
            response = probe.getresponse()
            if response.status != 200 or response.read(32) != b"LectureLens":
                raise RuntimeError("Port 5000 is in use. Close the other server and try again.")
    except ConnectionRefusedError:
        pass
    else:
        yield url
        return
    server = make_server(host, port, create_app(), threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def launch() -> None:
    """Keep one window open and remember preferences across launches."""
    import webview

    root = DATABASE.parent
    root.mkdir(exist_ok=True)
    with FileLock(root / "desktop.lock", timeout=0), workspace() as url:
        webview.create_window("LectureLens", url, width=1280, height=840, min_size=(680, 520),
                              text_select=True)
        webview.start(gui="edgechromium", private_mode=False, storage_path=str(root / "webview"),
                      icon=str(ICON))


if __name__ == "__main__":
    try:
        launch()
    except Timeout:
        ctypes.windll.user32.MessageBoxW(0, "LectureLens is already open.", "LectureLens", 64)
    except (OSError, RuntimeError, ImportError, HTTPException, SystemExit) as error:
        ctypes.windll.user32.MessageBoxW(0, f"Could not open LectureLens. {error}", "LectureLens", 16)
