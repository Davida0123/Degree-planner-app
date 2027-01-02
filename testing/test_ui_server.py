"""Integration tests for ui.server HTTP routes, safety guards, and CLI args."""

from __future__ import annotations

import http.client
import importlib
import json
import threading
from typing import Any

import pytest

from ui.server import (
    MAX_BODY_BYTES,
    PlannerRequestHandler,
    browser_url_for_bind,
    create_server,
    parse_args,
)
from ui.service import DEMO_TRANSCRIPT, PlannerUIService


@pytest.fixture(scope="module")
def server_info():
    service = PlannerUIService()
    server = create_server(host="127.0.0.1", port=0, service=service, quiet=True)
    host, port = server.server_address[:2]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield host, port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _request(
    host: str,
    port: int,
    method: str,
    path: str,
    *,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        req_headers = dict(headers or {})
        conn.request(method, path, body=body, headers=req_headers)
        resp = conn.getresponse()
        data = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, data
    finally:
        conn.close()


def _post_json(
    host: str, port: int, path: str, payload: Any
) -> tuple[int, dict[str, str], dict[str, Any]]:
    raw = json.dumps(payload).encode("utf-8")
    status, headers, data = _request(
        host,
        port,
        "POST",
        path,
        body=raw,
        headers={"Content-Type": "application/json"},
    )
    return status, headers, json.loads(data.decode("utf-8"))


class TestStaticRoutesAndSafety:
    def test_index_route_and_query_string(self, server_info):
        host, port = server_info
        for path in ("/", "/?demo=1"):
            status, headers, data = _request(host, port, "GET", path)
            assert status == 200
            assert "text/html" in headers.get("content-type", "")
            assert headers.get("x-content-type-options") == "nosniff"
            text = data.decode("utf-8")
            assert "MacEwan BSc CS Degree Planner" in text
            assert "Manual-Check Required" in text

    def test_styles_route_contains_distinct_manual_styles(self, server_info):
        host, port = server_info
        status, headers, data = _request(host, port, "GET", "/static/styles.css")
        assert status == 200
        assert "text/css" in headers.get("content-type", "")
        assert headers.get("x-content-type-options") == "nosniff"
        css = data.decode("utf-8")
        assert ".panel-manual" in css
        assert "dashed" in css

    def test_app_js_route_avoids_inner_html(self, server_info):
        host, port = server_info
        status, headers, data = _request(host, port, "GET", "/static/app.js")
        assert status == 200
        assert "javascript" in headers.get("content-type", "")
        assert headers.get("x-content-type-options") == "nosniff"
        js = data.decode("utf-8")
        assert "innerHTML" not in js

    @pytest.mark.parametrize(
        "path",
        [
            "/.env",
            "/../.env",
            "/static/../../.env",
            "/config.js",
            "/static/nonexistent.js",
            "/static/%2e%2e/%2e%2e/.env",
        ],
    )
    def test_path_traversal_and_secret_paths_return_404(self, server_info, path: str):
        host, port = server_info
        status, _, _ = _request(host, port, "GET", path)
        assert status == 404


class TestAPIRoutes:
    def test_health_and_meta(self, server_info):
        host, port = server_info
        status, headers, data = _request(host, port, "GET", "/api/health")
        assert status == 200
        assert headers.get("cache-control") == "no-store"
        assert headers.get("x-content-type-options") == "nosniff"
        assert json.loads(data.decode("utf-8")) == {
            "status": "ok",
            "catalog_courses": 2195,
        }

        status, headers, data = _request(host, port, "GET", "/api/meta")
        assert status == 200
        assert headers.get("cache-control") == "no-store"
        meta = json.loads(data.decode("utf-8"))
        assert len(meta["streams"]) == 4
        assert meta["demo_transcript"] == DEMO_TRANSCRIPT

    def test_evaluate_demo_transcript(self, server_info):
        host, port = server_info
        status, headers, body = _post_json(
            host,
            port,
            "/api/evaluate",
            {
                "transcript": DEMO_TRANSCRIPT,
                "stream": "general",
                "next_scope": "major",
            },
        )
        assert status == 200
        assert headers.get("cache-control") == "no-store"
        assert body["credits"]["applicable"] == 42.0
        assert body["next_courses"]["counts"]["check_manually"] == 5
        elig_codes = {c["course_code"] for c in body["next_courses"]["eligible"]}
        manual_codes = {c["course_code"] for c in body["next_courses"]["check_manually"]}
        assert "CMPT 496" in manual_codes
        assert "CMPT 496" not in elig_codes

    @pytest.mark.parametrize(
        "raw_body",
        [
            b"{bad json",
            b"[]",
            json.dumps({"transcript": DEMO_TRANSCRIPT, "stream": "bad"}).encode("utf-8"),
            json.dumps(
                {"transcript": {"CMPT 101": "A", "cmpt  101": "B"}}
            ).encode("utf-8"),
            json.dumps(
                {"transcript": DEMO_TRANSCRIPT, "allow_in_progress": "true"}
            ).encode("utf-8"),
        ],
    )
    def test_evaluate_bad_requests_return_400(self, server_info, raw_body: bytes):
        host, port = server_info
        status, headers, data = _request(
            host,
            port,
            "POST",
            "/api/evaluate",
            body=raw_body,
            headers={"Content-Type": "application/json"},
        )
        assert status == 400
        assert headers.get("cache-control") == "no-store"
        parsed = json.loads(data.decode("utf-8"))
        assert isinstance(parsed.get("error"), str) and parsed["error"]

    def test_oversized_body_returns_413(self, server_info):
        host, port = server_info
        huge = b"{" + (b" " * (MAX_BODY_BYTES + 10)) + b"}"
        status, headers, data = _request(
            host,
            port,
            "POST",
            "/api/evaluate",
            body=huge,
            headers={"Content-Type": "application/json"},
        )
        assert status == 413
        assert headers.get("cache-control") == "no-store"
        parsed = json.loads(data.decode("utf-8"))
        assert "error" in parsed

    def test_can_take_route(self, server_info):
        host, port = server_info
        status, _, body = _post_json(
            host,
            port,
            "/api/can-take",
            {"course_code": "CMPT 360", "transcript": DEMO_TRANSCRIPT},
        )
        assert status == 200
        assert body["status"] == "eligible"

        status, _, body = _post_json(
            host,
            port,
            "/api/can-take",
            {"course_code": "CMPT 496", "transcript": DEMO_TRANSCRIPT},
        )
        assert status == 200
        assert body["status"] == "check_manually"
        assert body["check_manually"] is True

        status, _, body = _post_json(
            host,
            port,
            "/api/can-take",
            {"course_code": "FAKE 999", "transcript": DEMO_TRANSCRIPT},
        )
        assert status == 200
        assert body["status"] == "unknown"
        assert body["check_manually"] is True

        status, _, body = _post_json(
            host,
            port,
            "/api/can-take",
            {"course_code": "   ", "transcript": DEMO_TRANSCRIPT},
        )
        assert status == 400
        assert "error" in body

    def test_unknown_post_route_returns_404(self, server_info):
        host, port = server_info
        status, _, body = _post_json(host, port, "/api/does-not-exist", {})
        assert status == 404
        assert "error" in body


class TestCLIAndImportSafety:
    def test_parse_args_defaults_and_custom(self):
        defaults = parse_args([])
        assert defaults.host == "127.0.0.1"
        assert defaults.port == 8000
        assert defaults.open_browser is False

        custom = parse_args(["--host", "127.0.0.1", "--port", "8081", "--open"])
        assert custom.host == "127.0.0.1"
        assert custom.port == 8081
        assert custom.open_browser is True

    def test_import_main_module_has_no_side_effects(self):
        mod = importlib.import_module("ui.__main__")
        assert mod is not None

    @pytest.mark.parametrize(
        ("host", "port", "expected"),
        [
            ("127.0.0.1", 8000, "http://127.0.0.1:8000/"),
            ("localhost", 8081, "http://localhost:8081/"),
            ("0.0.0.0", 8000, "http://127.0.0.1:8000/"),
            ("", 8000, "http://127.0.0.1:8000/"),
            ("::", 8000, "http://[::1]:8000/"),
            ("::1", 9000, "http://[::1]:9000/"),
            ("[::1]", 9000, "http://[::1]:9000/"),
        ],
    )
    def test_browser_url_for_bind(self, host: str, port: int, expected: str):
        assert browser_url_for_bind(host, port) == expected

    @pytest.mark.parametrize(
        "exc_cls",
        [BrokenPipeError, ConnectionResetError, ConnectionAbortedError],
    )
    def test_send_bytes_ignores_client_disconnect(self, exc_cls):
        class _DummyWriter:
            def write(self, _data: bytes) -> None:
                raise exc_cls("client disconnected")

        handler = object.__new__(PlannerRequestHandler)
        handler.send_response = lambda _code: None
        handler.send_header = lambda _k, _v: None
        handler.end_headers = lambda: None
        handler.wfile = _DummyWriter()

        # Must return silently without propagating disconnect errors
        handler._send_bytes(200, "application/json; charset=utf-8", b"{}")

    @pytest.mark.parametrize(
        "exc_cls",
        [BrokenPipeError, ConnectionResetError, ConnectionAbortedError],
    )
    def test_do_post_ignores_mid_read_disconnect_without_500(self, exc_cls):
        class _DummyReader:
            def read(self, _n: int) -> bytes:
                raise exc_cls("aborted mid-body")

        sent_statuses: list[int] = []
        handler = object.__new__(PlannerRequestHandler)
        handler.path = "/api/evaluate"
        handler.headers = {"Content-Length": "10"}
        handler.rfile = _DummyReader()
        handler.server = type("Srv", (), {"service": PlannerUIService()})()
        handler._send_json = lambda status, _payload: sent_statuses.append(status)

        handler.do_POST()
        assert sent_statuses == []
