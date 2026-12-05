"""Serve the Finace website for local use, telling browsers to always check
for a newer copy (plain `python -m http.server` lets them keep old pages and
scripts for hours, so updates don't show up).

    python scripts/serve_frontend.py [port]
"""
import functools
import http.server
import pathlib
import sys

FRONTEND = pathlib.Path(__file__).resolve().parent.parent / "frontend"


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".mjs": "text/javascript",
                      ".webmanifest": "application/manifest+json"}

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5517
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Handler, directory=str(FRONTEND)))
    print(f"Finace website on http://localhost:{port}  (Ctrl+C to stop)")
    server.serve_forever()
