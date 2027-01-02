"""Behavioral regression tests for ui/static/app.js (Node unit + Chrome CDP E2E)."""

from __future__ import annotations

from collections import defaultdict, deque
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request

import pytest

from degree.catalog import load_corpus_catalog
from ui.server import DISCONNECT_ERRORS, PlannerHTTPServer, PlannerRequestHandler
from ui.service import PlannerUIService

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_JS_PATH = REPO_ROOT / "ui" / "static" / "app.js"
CHROME_EXE = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def _run_node_json(script: str, payload: dict | list | None = None):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    stdin_data = json.dumps(payload) if payload is not None else ""
    proc = subprocess.run(
        ["node", "-e", script],
        input=stdin_data,
        text=True,
        capture_output=True,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, f"node failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    return json.loads(proc.stdout)


class TestFrontendPureHelpersNode:
    def test_normalize_code_handles_no_space_and_unicode_dashes(self):
        script = f"""
        const app = require({json.dumps(str(APP_JS_PATH))});
        const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));
        const out = cases.map((c) => app.normalizeCode(c));
        console.log(JSON.stringify(out));
        """
        inputs = [
            "CMPT395",
            "cmpt395",
            "cmpt   395",
            "MATH030-1",
            "MATH 030\u20131",
            "MATH 030\u00ad-1",
            "OADM131A",
            "HLST0106",
            "BADCODE",
        ]
        expected = [
            "CMPT 395",
            "CMPT 395",
            "CMPT 395",
            "MATH 030-1",
            "MATH 030-1",
            "MATH 030-1",
            "OADM 131A",
            "HLST 0106",
            "BADCODE",
        ]
        assert _run_node_json(script, inputs) == expected

    def test_parse_bulk_paste_never_fabricates_grades_for_any_catalog_course(self):
        catalog = load_corpus_catalog()
        all_courses = sorted(catalog.known_courses)
        assert len(all_courses) == 2195

        script = f"""
        const app = require({json.dumps(str(APP_JS_PATH))});
        const courses = JSON.parse(require('fs').readFileSync(0, 'utf8'));
        const falseAccepts = [];
        for (const code of courses) {{
          const res = app.parseBulkPaste(code);
          if (!res.error) {{
            falseAccepts.push({{ input: code, entries: res.entries }});
          }}
        }}
        console.log(JSON.stringify({{ count: falseAccepts.length, sample: falseAccepts.slice(0, 10) }}));
        """
        result = _run_node_json(script, all_courses)
        assert result["count"] == 0, f"False accepts: {result['sample']}"

    def test_parse_bulk_paste_accepts_non_standard_codes_with_explicit_separators(self):
        catalog = load_corpus_catalog()
        non_standard = [
            c for c in sorted(catalog.known_courses)
            if not re.fullmatch(r"[A-Z]{3,4} \d{3}", c)
        ]
        assert len(non_standard) == 30

        script = f"""
        const app = require({json.dumps(str(APP_JS_PATH))});
        const payload = JSON.parse(require('fs').readFileSync(0, 'utf8'));
        const failures = [];
        const seps = [' ', ': ', '=', ' - '];
        for (let i = 0; i < payload.nonStandard.length; i++) {{
          const code = payload.nonStandard[i];
          const sep = seps[i % seps.length];
          const line = `${{code}}${{sep}}A-`;
          const res = app.parseBulkPaste(line);
          if (res.error || res.entries[code] !== 'A-') {{
            failures.push({{ line, res }});
          }}
        }}
        const extra = {{
          noSpace: app.parseBulkPaste('CMPT395 A-'),
          unicodeDash: app.parseBulkPaste('MATH 030\u20131 A'),
          conflict: app.parseBulkPaste('CMPT 101 A, cmpt101 B'),
          explicitBad: app.parseBulkPaste('OADM 131A'),
          hyphenOnly: app.parseBulkPaste('MATH 030-1'),
          fourDigitOnly: app.parseBulkPaste('HLST 0106'),
          trailingHyphen: app.parseBulkPaste('CMPT 395 -'),
        }};
        console.log(JSON.stringify({{ failures, extra }}));
        """
        out = _run_node_json(script, {"nonStandard": non_standard})
        assert out["failures"] == []
        assert out["extra"]["noSpace"] == {"entries": {"CMPT 395": "A-"}}
        assert out["extra"]["unicodeDash"] == {"entries": {"MATH 030-1": "A"}}
        assert "Conflicting" in out["extra"]["conflict"]["error"]
        assert "error" in out["extra"]["explicitBad"]
        assert "error" in out["extra"]["hyphenOnly"]
        assert "error" in out["extra"]["fourDigitOnly"]
        assert "error" in out["extra"]["trailingHyphen"]

    def test_read_json_response_handles_non_json_error_and_valid_json(self):
        script = f"""
        const app = require({json.dumps(str(APP_JS_PATH))});
        function fakeResp(ok, status, text) {{
          return {{ ok, status, text: async () => text }};
        }}
        (async () => {{
          const okJson = await app.readJsonResponse(fakeResp(true, 200, '{{"status":"ok"}}'));
          let err400 = '';
          try {{
            await app.readJsonResponse(fakeResp(false, 400, '{{"error":"Bad stream"}}'));
          }} catch (e) {{ err400 = e.message; }}
          let err502 = '';
          try {{
            await app.readJsonResponse(fakeResp(false, 502, '<html>Bad Gateway</html>'));
          }} catch (e) {{ err502 = e.message; }}
          let err200Html = '';
          try {{
            await app.readJsonResponse(fakeResp(true, 200, '<html>oops</html>'));
          }} catch (e) {{ err200Html = e.message; }}
          console.log(JSON.stringify({{ okJson, err400, err502, err200Html }}));
        }})().catch((e) => {{ console.error(e); process.exit(1); }});
        """
        out = _run_node_json(script)
        assert out["okJson"] == {"status": "ok"}
        assert out["err400"] == "Bad stream"
        assert out["err502"] == "Request failed (HTTP 502)"
        assert out["err200Html"] == "Invalid JSON response (HTTP 200)"


class _FaultController:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hooks: dict[str, deque[dict]] = defaultdict(deque)

    def enqueue(
        self,
        path: str,
        *,
        delegate: bool = False,
        status: int = 500,
        content_type: str = "application/json; charset=utf-8",
        body: bytes = b'{"error":"Injected error"}',
        started: threading.Event | None = None,
        release: threading.Event | None = None,
    ) -> None:
        with self._lock:
            self._hooks[path].append(
                {
                    "delegate": delegate,
                    "status": status,
                    "content_type": content_type,
                    "body": body,
                    "started": started,
                    "release": release,
                }
            )

    def pop(self, path: str) -> dict | None:
        with self._lock:
            q = self._hooks.get(path)
            if q:
                return q.popleft()
            return None

    def clear(self) -> None:
        with self._lock:
            self._hooks.clear()


class _FaultyRequestHandler(PlannerRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        from urllib.parse import urlsplit

        path = urlsplit(self.path).path
        hook = self.server.faults.pop(path)  # type: ignore[attr-defined]
        if hook is None:
            super().do_POST()
            return

        if hook["started"] is not None:
            hook["started"].set()
        if hook["release"] is not None:
            hook["release"].wait(timeout=10.0)

        try:
            if hook["delegate"]:
                super().do_POST()
            else:
                self._send_bytes(
                    hook["status"],
                    hook["content_type"],
                    hook["body"],
                    no_store=True,
                )
        except DISCONNECT_ERRORS:
            return


class _FaultyHTTPServer(PlannerHTTPServer):
    def __init__(self, server_address: tuple[str, int], *, service: PlannerUIService):
        self.faults = _FaultController()
        self.service = service
        self.quiet = True
        super(PlannerHTTPServer, self).__init__(server_address, _FaultyRequestHandler)


class _CDPClient:
    def __init__(self, ws_url: str) -> None:
        from websockets.sync.client import connect

        self.ws = connect(ws_url, max_size=50 * 1024 * 1024, proxy=None)
        self.msg_id = 0
        self.console_errors: list[str] = []
        self.exceptions: list[str] = []
        self.network_errors: list[str] = []

    def _record_event(self, event: dict) -> None:
        method = event.get("method", "")
        params = event.get("params", {})
        if method == "Runtime.exceptionThrown":
            detail = params.get("exceptionDetails", {})
            self.exceptions.append(detail.get("text", str(detail)))
        elif method == "Runtime.consoleAPICalled":
            if params.get("type") == "error":
                args = [
                    a.get("value", a.get("description", str(a)))
                    for a in params.get("args", [])
                ]
                self.console_errors.append(" ".join(str(x) for x in args))
        elif method == "Log.entryAdded":
            entry = params.get("entry", {})
            if entry.get("level") == "error":
                self.console_errors.append(f"{entry.get('source')}: {entry.get('text')}")
        elif method == "Network.responseReceived":
            resp = params.get("response", {})
            if resp.get("status", 0) >= 400:
                self.network_errors.append(f"HTTP {resp.get('status')} {resp.get('url')}")
        elif method == "Network.loadingFailed":
            if not params.get("canceled"):
                self.network_errors.append(f"LOAD_FAIL {params.get('errorText')}")

    def call(self, method: str, params: dict | None = None, timeout: float = 15.0) -> dict:
        self.msg_id += 1
        req_id = self.msg_id
        payload: dict = {"id": req_id, "method": method}
        if params:
            payload["params"] = params
        self.ws.send(json.dumps(payload))
        deadline = time.time() + timeout
        while time.time() < deadline:
            raw = self.ws.recv(timeout=max(0.1, deadline - time.time()))
            msg = json.loads(raw)
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP error for {method}: {msg['error']}")
                return msg.get("result", {})
            self._record_event(msg)
        raise TimeoutError(f"Timed out waiting for CDP response to {method}")

    def drain_events(self, wait_s: float = 0.2) -> None:
        deadline = time.time() + wait_s
        while time.time() < deadline:
            try:
                raw = self.ws.recv(timeout=max(0.05, deadline - time.time()))
            except TimeoutError:
                break
            self._record_event(json.loads(raw))

    def eval(self, expression: str):
        res = self.call(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": True,
            },
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def wait_until(self, expression: str, *, desc: str, timeout: float = 15.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.eval(expression):
                return
            self.drain_events(0.08)
        raise AssertionError(f"Timed out waiting for: {desc}")

    def close(self) -> None:
        self.ws.close()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def cdp_env():
    if not CHROME_EXE.is_file():
        pytest.skip(f"Chrome not found at {CHROME_EXE}")
    pytest.importorskip("websockets.sync.client")

    service = PlannerUIService()
    server = _FaultyHTTPServer(("127.0.0.1", 0), service=service)
    srv_host, srv_port = server.server_address[:2]
    srv_url = f"http://{srv_host}:{srv_port}/"
    srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
    srv_thread.start()

    cdp_port = _free_port()
    user_data_dir = Path(tempfile.mkdtemp(prefix="degree_ui_cdp_test_"))
    chrome_proc = subprocess.Popen(
        [
            str(CHROME_EXE),
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--remote-allow-origins=*",
            "--no-proxy-server",
            f"--user-data-dir={user_data_dir}",
            f"--remote-debugging-port={cdp_port}",
            "--window-size=1440,1100",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    client: _CDPClient | None = None
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        targets = None
        deadline = time.time() + 15.0
        while time.time() < deadline:
            if chrome_proc.poll() is not None:
                break
            try:
                with opener.open(f"http://127.0.0.1:{cdp_port}/json", timeout=2) as resp:
                    targets = json.loads(resp.read().decode("utf-8"))
                    if any(t.get("type") == "page" for t in targets):
                        break
            except Exception:
                time.sleep(0.15)
        if not targets:
            raise RuntimeError("Chrome CDP targets did not become available.")
        page_target = next(t for t in targets if t.get("type") == "page")
        client = _CDPClient(page_target["webSocketDebuggerUrl"])
        client.call("Page.enable")
        client.call("Runtime.enable")
        client.call("Log.enable")
        client.call("Network.enable")
        yield client, server, srv_url
        assert not client.exceptions, f"Uncaught JS exceptions: {client.exceptions}"
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        chrome_proc.terminate()
        try:
            chrome_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            chrome_proc.kill()
        server.shutdown()
        server.server_close()
        srv_thread.join(timeout=5)
        shutil.rmtree(user_data_dir, ignore_errors=True)


def _load_ready(client: _CDPClient, srv_url: str) -> None:
    client.call(
        "Emulation.setDeviceMetricsOverride",
        {"width": 1440, "height": 1100, "deviceScaleFactor": 1, "mobile": False},
    )
    client.call("Page.navigate", {"url": srv_url})
    client.wait_until(
        "document.body && document.body.dataset.ready === 'true' && document.body.dataset.loading === 'false'",
        desc="initial demo load ready",
    )


class TestFrontendChromeRegressions:
    def test_happy_path_normalization_taken_grade_and_mobile(self, cdp_env):
        client, server, srv_url = cdp_env
        server.faults.clear()
        client.console_errors.clear()
        client.network_errors.clear()

        _load_ready(client, srv_url)
        client.drain_events(0.25)

        initial = client.eval(
            """(() => {
              const man = document.querySelector('.panel-manual');
              const elig = document.querySelector('.panel-eligible');
              return {
                credits: document.getElementById('kpi-credits').textContent,
                eligCount: document.getElementById('eligible-count').textContent,
                manualCount: document.getElementById('manual-count').textContent,
                manualBorder: getComputedStyle(man).borderTopStyle,
                eligBorder: getComputedStyle(elig).borderTopStyle,
              };
            })()"""
        )
        assert initial == {
            "credits": "42 / 120",
            "eligCount": "20",
            "manualCount": "5",
            "manualBorder": "dashed",
            "eligBorder": "solid",
        }

        # No-space normalization in Add Course and Checker
        client.eval(
            """(() => {
              document.getElementById('add-course-input').value = 'cmpt395';
              document.getElementById('add-grade-select').value = 'A-';
              document.getElementById('add-course-form').requestSubmit();
            })()"""
        )
        client.wait_until(
            "document.getElementById('kpi-credits').textContent === '45 / 120' && document.body.dataset.loading === 'false'",
            desc="cmpt395 normalized and added",
        )
        client.eval(
            """(() => {
              document.getElementById('check-course-input').value = 'cmpt496';
              document.getElementById('check-course-form').requestSubmit();
            })()"""
        )
        client.wait_until(
            "!document.getElementById('checker-result').hidden && document.getElementById('checker-result').dataset.courseCode === 'CMPT 496'",
            desc="cmpt496 normalized in checker",
        )

        # Already-completed course shows grade in checker
        client.eval(
            """(() => {
              document.getElementById('check-course-input').value = 'CMPT 101';
              document.getElementById('check-course-form').requestSubmit();
            })()"""
        )
        client.wait_until(
            "document.getElementById('checker-result').textContent.includes('Already completed (Grade: A)')",
            desc="checker displays already completed grade",
        )

        # Mobile viewport zero horizontal overflow
        client.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 390, "height": 844, "deviceScaleFactor": 2, "mobile": True},
        )
        client.drain_events(0.2)
        mobile = client.eval(
            "({ sw: document.documentElement.scrollWidth, iw: window.innerWidth })"
        )
        assert mobile["sw"] <= mobile["iw"] + 1, mobile

        client.drain_events(0.2)
        assert client.console_errors == [], client.console_errors
        assert client.network_errors == [], client.network_errors

    def test_checker_live_refresh_empty_clear_and_abort_race(self, cdp_env):
        client, server, srv_url = cdp_env
        server.faults.clear()
        _load_ready(client, srv_url)

        # Check CMPT 464 (INELIGIBLE initially), then add CMPT 395 A- -> auto-refreshes to ELIGIBLE
        client.eval(
            """(() => {
              document.getElementById('check-course-input').value = 'CMPT 464';
              document.getElementById('check-course-form').requestSubmit();
            })()"""
        )
        client.wait_until(
            "!document.getElementById('checker-result').hidden && document.getElementById('checker-result').textContent.includes('INELIGIBLE')",
            desc="CMPT 464 initially ineligible",
        )
        client.eval(
            """(() => {
              document.getElementById('add-course-input').value = 'CMPT 395';
              document.getElementById('add-grade-select').value = 'A-';
              document.getElementById('add-course-form').requestSubmit();
            })()"""
        )
        client.wait_until(
            "document.getElementById('kpi-credits').textContent === '45 / 120' && document.getElementById('checker-result').textContent.includes('ELIGIBLE') && !document.getElementById('checker-result').textContent.includes('INELIGIBLE')",
            desc="CMPT 464 checker auto-refreshed to ELIGIBLE",
        )

        # Slow /api/can-take abort race: start slow CMPT 360 check on demo transcript,
        # immediately Clear all, release slow check, verify INELIGIBLE wins.
        client.eval("document.getElementById('btn-reset-demo').click()")
        client.wait_until(
            "document.getElementById('kpi-credits').textContent === '42 / 120' && document.body.dataset.loading === 'false'",
            desc="demo reset",
        )
        started = threading.Event()
        release = threading.Event()
        server.faults.enqueue(
            "/api/can-take", delegate=True, started=started, release=release
        )
        client.eval(
            """(() => {
              document.getElementById('check-course-input').value = 'CMPT 360';
              document.getElementById('check-course-form').requestSubmit();
            })()"""
        )
        assert started.wait(timeout=5.0), "delayed /api/can-take did not start"
        client.eval("document.getElementById('btn-clear-all').click()")
        client.wait_until(
            "document.getElementById('kpi-credits').textContent === '0 / 120' && document.getElementById('checker-result').dataset.courseCode === 'CMPT 360' && document.getElementById('checker-result').textContent.includes('INELIGIBLE')",
            desc="CMPT 360 refreshed to INELIGIBLE after Clear all",
        )
        release.set()
        client.drain_events(0.35)
        checker_text = client.eval("document.getElementById('checker-result').textContent")
        assert "INELIGIBLE" in checker_text, checker_text

        # Empty check submission hides stale card and shows error
        client.eval(
            """(() => {
              document.getElementById('check-course-input').value = '   ';
              document.getElementById('check-course-form').requestSubmit();
            })()"""
        )
        empty_state = client.eval(
            """(() => ({
              resultHidden: document.getElementById('checker-result').hidden,
              errHidden: document.getElementById('checker-error').hidden,
            }))()"""
        )
        assert empty_state == {"resultHidden": True, "errHidden": False}

    def test_inline_grade_rollback_and_chained_abort_failure_permutations(self, cdp_env):
        client, server, srv_url = cdp_env
        server.faults.clear()
        _load_ready(client, srv_url)

        # 1. Inline <select> grade edit rollback on HTTP 500
        server.faults.enqueue(
            "/api/evaluate", status=500, body=b'{"error":"Injected grade 500"}'
        )
        client.eval(
            """(() => {
              const sel = document.querySelector(".transcript-row[data-course-code='CMPT 101'] .tx-grade-select");
              sel.value = 'F';
              sel.dispatchEvent(new Event('change'));
            })()"""
        )
        client.wait_until(
            "!document.getElementById('error-banner').hidden && document.body.dataset.loading === 'false'",
            desc="inline grade edit error shown",
        )
        rolled = client.eval(
            """(() => ({
              err: document.getElementById('error-banner').textContent,
              grade: document.querySelector(".transcript-row[data-course-code='CMPT 101'] .tx-grade-select").value,
              credits: document.getElementById('kpi-credits').textContent,
            }))()"""
        )
        assert rolled == {
            "err": "Injected grade 500",
            "grade": "A",
            "credits": "42 / 120",
        }

        # 2a. Delayed transcript add aborted by failing stream switch (500)
        s1 = threading.Event()
        r1 = threading.Event()
        server.faults.enqueue("/api/evaluate", delegate=True, started=s1, release=r1)
        server.faults.enqueue(
            "/api/evaluate", status=500, body=b'{"error":"Injected stream 500"}'
        )
        client.eval(
            """(() => {
              document.getElementById('add-course-input').value = 'CMPT 395';
              document.getElementById('add-grade-select').value = 'A-';
              document.getElementById('add-course-form').requestSubmit();
            })()"""
        )
        assert s1.wait(timeout=5.0)
        client.eval(
            """(() => {
              const sel = document.getElementById('stream-select');
              sel.value = 'systems_security';
              sel.dispatchEvent(new Event('change'));
            })()"""
        )
        client.wait_until(
            "document.getElementById('error-banner').textContent === 'Injected stream 500' && document.body.dataset.loading === 'false'",
            desc="stream failure banner shown",
        )
        r1.set()
        client.drain_events(0.3)
        # Toggle allow_in_progress to prove nothing was stranded in state.transcript or state.stream
        client.eval(
            """(() => {
              const cb = document.getElementById('allow-ip-prereq');
              cb.checked = true;
              cb.dispatchEvent(new Event('change'));
            })()"""
        )
        client.wait_until(
            "document.body.dataset.loading === 'false' && document.getElementById('error-banner').hidden",
            desc="follow-up evaluate succeeded",
        )
        after_2a = client.eval(
            """(() => ({
              stream: document.getElementById('stream-select').value,
              has395: !!document.querySelector(".transcript-row[data-course-code='CMPT 395']"),
              credits: document.getElementById('kpi-credits').textContent,
            }))()"""
        )
        assert after_2a == {"stream": "general", "has395": False, "credits": "42 / 120"}
        # Restore allow_in_progress back to false
        client.eval(
            """(() => {
              const cb = document.getElementById('allow-ip-prereq');
              cb.checked = false;
              cb.dispatchEvent(new Event('change'));
            })()"""
        )
        client.wait_until("document.body.dataset.loading === 'false'", desc="ip toggle restored")

        # 2b. Delayed stream switch aborted by failing transcript add (500)
        s2 = threading.Event()
        r2 = threading.Event()
        server.faults.enqueue("/api/evaluate", delegate=True, started=s2, release=r2)
        server.faults.enqueue(
            "/api/evaluate", status=500, body=b'{"error":"Injected add 500"}'
        )
        client.eval(
            """(() => {
              const sel = document.getElementById('stream-select');
              sel.value = 'gaming';
              sel.dispatchEvent(new Event('change'));
            })()"""
        )
        assert s2.wait(timeout=5.0)
        client.eval(
            """(() => {
              document.getElementById('add-course-input').value = 'CMPT 395';
              document.getElementById('add-grade-select').value = 'A-';
              document.getElementById('add-course-form').requestSubmit();
            })()"""
        )
        client.wait_until(
            "document.getElementById('error-banner').textContent === 'Injected add 500' && document.body.dataset.loading === 'false'",
            desc="add failure banner shown",
        )
        r2.set()
        client.drain_events(0.3)
        after_2b = client.eval(
            """(() => ({
              stream: document.getElementById('stream-select').value,
              has395: !!document.querySelector(".transcript-row[data-course-code='CMPT 395']"),
              addInput: document.getElementById('add-course-input').value,
              credits: document.getElementById('kpi-credits').textContent,
            }))()"""
        )
        assert after_2b == {
            "stream": "general",
            "has395": False,
            "addInput": "CMPT 395",
            "credits": "42 / 120",
        }

        # 2c. Delayed add #1 aborted by failing add #2 (500)
        s3 = threading.Event()
        r3 = threading.Event()
        server.faults.enqueue("/api/evaluate", delegate=True, started=s3, release=r3)
        server.faults.enqueue(
            "/api/evaluate", status=500, body=b'{"error":"Injected add2 500"}'
        )
        client.eval(
            """(() => {
              document.getElementById('add-course-input').value = 'CMPT 395';
              document.getElementById('add-grade-select').value = 'A-';
              document.getElementById('add-course-form').requestSubmit();
            })()"""
        )
        assert s3.wait(timeout=5.0)
        client.eval(
            """(() => {
              document.getElementById('add-course-input').value = 'ENGL 103';
              document.getElementById('add-grade-select').value = 'B';
              document.getElementById('add-course-form').requestSubmit();
            })()"""
        )
        client.wait_until(
            "document.getElementById('error-banner').textContent === 'Injected add2 500' && document.body.dataset.loading === 'false'",
            desc="add2 failure banner shown",
        )
        r3.set()
        client.drain_events(0.3)
        # Trigger a follow-up evaluate via checkbox to prove neither 395 nor 103 survived in state
        client.eval(
            """(() => {
              const cb = document.getElementById('allow-ip-prereq');
              cb.checked = true;
              cb.dispatchEvent(new Event('change'));
            })()"""
        )
        client.wait_until(
            "document.body.dataset.loading === 'false' && document.getElementById('error-banner').hidden",
            desc="post-2c follow-up evaluate succeeded",
        )
        after_2c = client.eval(
            """(() => ({
              has395: !!document.querySelector(".transcript-row[data-course-code='CMPT 395']"),
              has103: !!document.querySelector(".transcript-row[data-course-code='ENGL 103']"),
              addInput: document.getElementById('add-course-input').value,
              credits: document.getElementById('kpi-credits').textContent,
            }))()"""
        )
        assert after_2c == {
            "has395": False,
            "has103": False,
            "addInput": "ENGL 103",
            "credits": "42 / 120",
        }

    def test_bulk_paste_preserves_input_on_502_html_and_init_failure_sets_error(
        self, cdp_env
    ):
        client, server, srv_url = cdp_env
        server.faults.clear()
        _load_ready(client, srv_url)

        server.faults.enqueue(
            "/api/evaluate",
            status=502,
            content_type="text/html; charset=utf-8",
            body=b"<html>Bad Gateway</html>",
        )
        client.eval(
            """(() => {
              document.getElementById('bulk-input').value = 'CMPT 395 A-';
              document.getElementById('btn-bulk-apply').click();
            })()"""
        )
        client.wait_until(
            "!document.getElementById('error-banner').hidden && document.body.dataset.loading === 'false'",
            desc="502 banner shown on bulk paste",
        )
        bulk_state = client.eval(
            """(() => ({
              err: document.getElementById('error-banner').textContent,
              bulkVal: document.getElementById('bulk-input').value,
              credits: document.getElementById('kpi-credits').textContent,
            }))()"""
        )
        assert "HTTP 502" in bulk_state["err"]
        assert bulk_state["bulkVal"] == "CMPT 395 A-"
        assert bulk_state["credits"] == "42 / 120"

        # Initial /api/evaluate failure sets data-ready="error"
        server.faults.enqueue(
            "/api/evaluate", status=500, body=b'{"error":"Initial boom"}'
        )
        client.call("Page.navigate", {"url": srv_url})
        client.wait_until(
            "document.body && document.body.dataset.ready === 'error'",
            desc="initial evaluate failure sets data-ready=error",
        )
        init_err = client.eval(
            "({ err: document.getElementById('error-banner').textContent, hidden: document.getElementById('error-banner').hidden })"
        )
        assert init_err == {"err": "Initial boom", "hidden": False}

    def test_checker_version_staleness_and_inflight_check_during_failed_evaluate(
        self, cdp_env
    ):
        client, server, srv_url = cdp_env
        server.faults.clear()
        _load_ready(client, srv_url)

        # Scenario A: aborted checker refresh + failed evaluate clears stale v1 card
        client.eval(
            """(() => {
              document.getElementById('check-course-input').value = 'CMPT 464';
              document.getElementById('check-course-form').requestSubmit();
            })()"""
        )
        client.wait_until(
            "!document.getElementById('checker-result').hidden && document.getElementById('checker-result').textContent.includes('INELIGIBLE')",
            desc="CMPT 464 initially ineligible (v1)",
        )

        s_refresh = threading.Event()
        r_refresh = threading.Event()
        try:
            server.faults.enqueue(
                "/api/can-take", delegate=True, started=s_refresh, release=r_refresh
            )
            client.eval(
                """(() => {
                  document.getElementById('add-course-input').value = 'CMPT 395';
                  document.getElementById('add-grade-select').value = 'A-';
                  document.getElementById('add-course-form').requestSubmit();
                })()"""
            )
            client.wait_until(
                "document.getElementById('kpi-credits').textContent === '45 / 120'",
                desc="CMPT 395 committed (v2)",
            )
            assert s_refresh.wait(timeout=5.0), "refresh /api/can-take did not start"

            server.faults.enqueue(
                "/api/evaluate",
                status=500,
                body=b'{"error":"Stream switch failed"}',
            )
            client.eval(
                """(() => {
                  const sel = document.getElementById('stream-select');
                  sel.value = 'systems_security';
                  sel.dispatchEvent(new Event('change'));
                })()"""
            )
            client.wait_until(
                "document.getElementById('error-banner').textContent === 'Stream switch failed' && document.body.dataset.loading === 'false'",
                desc="stream switch failure banner shown",
            )
        finally:
            r_refresh.set()
        client.drain_events(0.3)

        after_a = client.eval(
            """(() => ({
              resultHidden: document.getElementById('checker-result').hidden,
              credits: document.getElementById('kpi-credits').textContent,
              stream: document.getElementById('stream-select').value,
            }))()"""
        )
        assert after_a == {
            "resultHidden": True,
            "credits": "45 / 120",
            "stream": "general",
        }

        # Scenario B: user check started during failing evaluate stays auto-synced
        client.eval("document.getElementById('btn-reset-demo').click()")
        client.wait_until(
            "document.getElementById('kpi-credits').textContent === '42 / 120' && document.body.dataset.loading === 'false'",
            desc="demo reset for scenario B",
        )

        s_eval = threading.Event()
        r_eval = threading.Event()
        s_chk = threading.Event()
        r_chk = threading.Event()
        try:
            server.faults.enqueue(
                "/api/evaluate",
                status=500,
                body=b'{"error":"Delayed eval 500"}',
                started=s_eval,
                release=r_eval,
            )
            server.faults.enqueue(
                "/api/can-take", delegate=True, started=s_chk, release=r_chk
            )
            client.eval(
                """(() => {
                  const sel = document.getElementById('stream-select');
                  sel.value = 'gaming';
                  sel.dispatchEvent(new Event('change'));
                })()"""
            )
            assert s_eval.wait(timeout=5.0), "delayed failing /api/evaluate did not start"

            client.eval(
                """(() => {
                  document.getElementById('check-course-input').value = 'CMPT 360';
                  document.getElementById('check-course-form').requestSubmit();
                })()"""
            )
            assert s_chk.wait(timeout=5.0), "in-flight /api/can-take did not start"

            r_eval.set()
            client.wait_until(
                "document.getElementById('error-banner').textContent === 'Delayed eval 500' && document.body.dataset.loading === 'false'",
                desc="delayed eval 500 shown",
            )

            r_chk.set()
            client.wait_until(
                "!document.getElementById('checker-result').hidden && document.getElementById('checker-result').dataset.courseCode === 'CMPT 360' && document.getElementById('checker-result').textContent.includes('ELIGIBLE') && !document.getElementById('checker-result').textContent.includes('INELIGIBLE')",
                desc="CMPT 360 check rendered ELIGIBLE after failed eval",
            )
        finally:
            r_eval.set()
            r_chk.set()

        client.eval("document.getElementById('btn-clear-all').click()")
        client.wait_until(
            "document.getElementById('kpi-credits').textContent === '0 / 120' && document.getElementById('checker-result').textContent.includes('INELIGIBLE')",
            desc="CMPT 360 auto-refreshed to INELIGIBLE after clear all",
        )

    def test_clear_all_preserves_abandoned_add_input_and_init_error_recovers(
        self, cdp_env
    ):
        client, server, srv_url = cdp_env
        server.faults.clear()
        _load_ready(client, srv_url)

        s_add = threading.Event()
        r_add = threading.Event()
        try:
            server.faults.enqueue(
                "/api/evaluate", delegate=True, started=s_add, release=r_add
            )
            client.eval(
                """(() => {
                  document.getElementById('add-course-input').value = 'CMPT 395';
                  document.getElementById('add-grade-select').value = 'A-';
                  document.getElementById('add-course-form').requestSubmit();
                })()"""
            )
            assert s_add.wait(timeout=5.0), "delayed add /api/evaluate did not start"

            client.eval("document.getElementById('btn-clear-all').click()")
            client.wait_until(
                "document.getElementById('kpi-credits').textContent === '0 / 120' && document.body.dataset.loading === 'false'",
                desc="clear all superseded delayed add",
            )
        finally:
            r_add.set()
        client.drain_events(0.3)

        assert client.eval("document.getElementById('add-course-input').value") == "CMPT 395"

        # Initial /api/evaluate failure recovers cleanly on Reset demo
        server.faults.enqueue(
            "/api/evaluate", status=500, body=b'{"error":"Init boom"}'
        )
        client.call("Page.navigate", {"url": srv_url})
        client.wait_until(
            "document.body && document.body.dataset.ready === 'error'",
            desc="initial evaluate failure sets data-ready=error",
        )
        client.eval("document.getElementById('btn-reset-demo').click()")
        client.wait_until(
            "document.body.dataset.ready === 'true' && document.getElementById('kpi-credits').textContent === '42 / 120' && document.getElementById('error-banner').hidden",
            desc="reset demo recovered from init error",
        )
