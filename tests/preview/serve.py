"""Serve site/ for a local preview: /js/fb.js is the stub, /__data/*.json come from a data dir outside the repo.
    python tests/preview/serve.py <data dir> [port]"""
import http.server
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "."


class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        p = path.split("?")[0].split("#")[0]
        if p == "/js/fb.js":
            return os.path.join(ROOT, "tests", "preview", "fb_stub.js")
        if p.startswith("/__data/"):
            return os.path.join(DATA, os.path.basename(p))
        return os.path.join(ROOT, "site", p.lstrip("/") or "index.html")

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8765
    http.server.ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
