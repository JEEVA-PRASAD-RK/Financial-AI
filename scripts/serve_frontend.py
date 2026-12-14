"""Serve the Finace website for local use, telling browsers to always check
for a newer copy (plain `python -m http.server` lets them keep old pages and
scripts for hours, so updates don't show up).

    python scripts/serve_frontend.py [port]
"""
import functools
import http.server
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"


def _headers_from_nginx() -> list[tuple[str, str]]:
    """Read the add_header lines of deploy/security-headers.conf (one source of truth)."""
    headers = []
    conf = ROOT / "deploy" / "security-headers.conf"
    for line in conf.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line.startswith("add_header "):
            continue
        _, name, rest = line.split(" ", 2)
        value = rest.rsplit('"', 1)[0].lstrip('"')
        if name != "Strict-Transport-Security":  # HTTPS-only; pointless on http://localhost
            headers.append((name, value))
    return headers


SECURITY_HEADERS = _headers_from_nginx()


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".mjs": "text/javascript",
                      ".webmanifest": "application/manifest+json"}

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        # The same security headers production sends (deploy/security-headers.conf),
        # so anything they would break shows up while developing.
        for name, value in SECURITY_HEADERS:
            self.send_header(name, value)
        super().end_headers()


class Server(http.server.ThreadingHTTPServer):
    # Python's default lets only 5 requests wait. A page asks for more than that at
    # once, and Windows refuses the rest: a logo or script was missing now and then.
    request_queue_size = 256


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5517
    server = Server(("127.0.0.1", port), functools.partial(Handler, directory=str(FRONTEND)))
    print(f"Finace website on http://localhost:{port}  (Ctrl+C to stop)")
    server.serve_forever()
