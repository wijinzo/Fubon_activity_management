"""Disposable browser fixture server. Stops and cleans its own temporary data on exit."""
import sys
import tempfile
from pathlib import Path
from wsgiref.simple_server import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
from workbook_fixture import make_workbook


if __name__ == "__main__":
    root = server.ROOT / ".test-runs"
    root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as directory:
        server.DATA = Path(directory)
        server.init_db()
        control = {"running": True}
        def application(environ, start_response):
            if environ.get("PATH_INFO") == "/__test_workbook":
                start_response("200 OK", [("Content-Type", "application/octet-stream")])
                return [make_workbook(extra_columns=[("Unmapped detail", "Retain original"), ("Empty field", ""), ("Zero field", 0)])]
            if environ.get("PATH_INFO") == "/__test_stop":
                control["running"] = False
                start_response("200 OK", [("Content-Type", "text/plain")])
                return [b"Stopped"]
            return server.application(environ, start_response)
        try:
            with make_server("127.0.0.1", 8777, application) as httpd:
                print("Browser fixture ready: http://127.0.0.1:8777", flush=True)
                while control["running"]:
                    httpd.handle_request()
        except KeyboardInterrupt:
            pass
