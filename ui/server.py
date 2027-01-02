"""Local stdlib HTTP server for the MacEwan Degree Planner minimal UI."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from typing import Any, Sequence
from urllib.parse import urlsplit
import webbrowser

from ui.service import PlannerUIService

MAX_BODY_BYTES = 1_048_576  # 1 MiB
STATIC_DIR = Path(__file__).resolve().parent / "static"

STATIC_ROUTES: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
}


DISCONNECT_ERRORS = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)


def browser_url_for_bind(host: str, port: int) -> str:
    """Return a browser-navigable URL for a server bound to host:port."""
    if host in {"0.0.0.0", ""}:
        return f"http://127.0.0.1:{port}/"
    if host == "::":
        return f"http://[::1]:{port}/"
    if ":" in host and not host.startswith("["):
        return f"http://[{host}]:{port}/"
    return f"http://{host}:{port}/"


class PayloadTooLargeError(Exception):
    """Raised when an HTTP request body exceeds MAX_BODY_BYTES."""


class PlannerHTTPServer(ThreadingHTTPServer):
    """Threaded HTTP server carrying a shared PlannerUIService instance."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        *,
        service: PlannerUIService,
        quiet: bool = False,
    ) -> None:
        self.service = service
        self.quiet = quiet
        super().__init__(server_address, PlannerRequestHandler)


class PlannerRequestHandler(BaseHTTPRequestHandler):
    """Serve allowlisted static assets and JSON planner API endpoints."""

    server: PlannerHTTPServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        if not self.server.quiet:
            super().log_message(format, *args)

    def _send_bytes(
        self,
        status: int,
        content_type: str,
        body: bytes,
        *,
        no_store: bool = False,
    ) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            if no_store:
                self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except DISCONNECT_ERRORS:
            return

    def _send_json(self, status: int, payload: Any) -> None:
        encoded = json.dumps(payload).encode("utf-8")
        self._send_bytes(
            status,
            "application/json; charset=utf-8",
            encoded,
            no_store=True,
        )

    def _read_json_body(self) -> Any:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise ValueError("Missing Content-Length header.")
        try:
            content_length = int(raw_length.strip())
        except ValueError as exc:
            raise ValueError("Invalid Content-Length header.") from exc
        if content_length < 0:
            raise ValueError("Content-Length must be non-negative.")
        if content_length > MAX_BODY_BYTES:
            raise PayloadTooLargeError(
                f"Request body exceeds limit of {MAX_BODY_BYTES} bytes."
            )
        raw_bytes = self.rfile.read(content_length)
        if not raw_bytes:
            raise ValueError("Request body is empty.")
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("Request body must be valid UTF-8.") from exc
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON payload: {exc.msg}.") from exc

    def do_GET(self) -> None:  # noqa: N802
        try:
            path = urlsplit(self.path).path

            if path in STATIC_ROUTES:
                filename, content_type = STATIC_ROUTES[path]
                target = (STATIC_DIR / filename).resolve()
                if target.parent != STATIC_DIR.resolve() or not target.is_file():
                    self._send_json(404, {"error": "Not found"})
                    return
                self._send_bytes(200, content_type, target.read_bytes())
                return

            if path == "/api/health":
                self._send_json(
                    200,
                    {
                        "status": "ok",
                        "catalog_courses": len(self.server.service.catalog.known_courses),
                    },
                )
                return

            if path == "/api/meta":
                self._send_json(200, self.server.service.get_meta())
                return

            if path.startswith("/api/"):
                self._send_json(404, {"error": "Not found"})
                return

            self._send_bytes(
                404,
                "text/plain; charset=utf-8",
                b"Not found",
            )
        except DISCONNECT_ERRORS:
            return

    def do_POST(self) -> None:  # noqa: N802
        try:
            path = urlsplit(self.path).path

            handlers = {
                "/api/evaluate": self.server.service.evaluate,
                "/api/can-take": self.server.service.can_take,
            }
            handler = handlers.get(path)
            if handler is None:
                self._send_json(404, {"error": "Not found"})
                return

            try:
                payload = self._read_json_body()
                result = handler(payload)
            except PayloadTooLargeError as exc:
                self._send_json(413, {"error": str(exc)})
                return
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except DISCONNECT_ERRORS:
                return
            except Exception:
                self._send_json(500, {"error": "Internal server error"})
                return

            self._send_json(200, result)
        except DISCONNECT_ERRORS:
            return


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    *,
    service: PlannerUIService | None = None,
    quiet: bool = False,
) -> PlannerHTTPServer:
    """Create a configured PlannerHTTPServer bound to host:port."""
    svc = service if service is not None else PlannerUIService()
    return PlannerHTTPServer((host, port), service=svc, quiet=quiet)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the local UI server."""
    parser = argparse.ArgumentParser(
        prog="python -m ui",
        description="Run the MacEwan Degree Planner minimal local web UI.",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host interface to bind (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="TCP port to listen on (default: 8000).",
    )
    parser.add_argument(
        "--open",
        dest="open_browser",
        action="store_true",
        help="Open the local UI URL in the default browser after startup.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Start the local degree planner UI server and serve until interrupted."""
    args = parse_args(argv)
    server = create_server(host=args.host, port=args.port)
    host, port = server.server_address[:2]
    bind_host = f"[{host}]" if ":" in host and not host.startswith("[") else host
    bind_url = f"http://{bind_host}:{port}/"
    open_url = browser_url_for_bind(host, port)
    print(f"MacEwan Degree Planner UI running at {bind_url}", flush=True)
    if open_url != bind_url:
        print(f"Open locally at {open_url}", flush=True)
    print("Demo fixture preloaded (no auth, offline golden corpus). Press Ctrl+C to stop.", flush=True)
    if args.open_browser:
        webbrowser.open(open_url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        server.server_close()
    return 0
