"""--stop-after-slow-probes: a too slow endpoint ends the run, any other endpoint is unaffected."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from benchlocal_cli import runner as runner_module
from benchlocal_cli.cli import main


@pytest.fixture
def endpoint(monkeypatch):
    """A chat endpoint decoding at `state["tps"]`; the first `slow_probes` probes hang past the limit."""
    monkeypatch.setattr(runner_module, "DECODE_PROBE_TIMEOUT_S", 0.3)
    monkeypatch.setattr(runner_module, "SLOW_MEASURE_TIMEOUT_S", 2.0)
    state = {"tps": 20.0, "slow_probes": 10**6, "probes": 0, "other": 0, "stream": True, "silent": False}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _json(self, payload):
            body = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self._json({"data": [{"id": "m"}]})

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            answer = {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                      "usage": {"prompt_tokens": 1, "completion_tokens": 20, "total_tokens": 21}}
            try:
                if request.get("stream"):
                    if state["silent"]:
                        time.sleep(2.5)
                        return
                    if not state["stream"]:
                        time.sleep(20 / state["tps"])
                        return self._json(answer)
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    for _ in range(20):
                        time.sleep(1 / state["tps"])
                        self.wfile.write(b'data: {"choices":[{"delta":{"reasoning_content":"x"}}]}\n\n')
                        self.wfile.flush()
                    self.wfile.write(b"data: [DONE]\n\n")
                elif request["max_tokens"] == 200:
                    state["probes"] += 1
                    if state["probes"] <= state["slow_probes"]:
                        time.sleep(0.6)
                    self._json(answer)
                else:
                    state["other"] += 1
                    self._json(answer)
            except OSError:
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{server.server_port}/v1"
    yield state
    server.shutdown()


def run(state, tmp_path, *extra):
    return main(["run", "--scenario", "toolcall-15/TC-01", "--endpoint", state["url"], "--model", "m",
                 "--save-json", str(tmp_path / "out.json"), *extra])


def test_slow_endpoint_ends_the_run_with_its_speed(endpoint, tmp_path, capsys):
    assert run(endpoint, tmp_path, "--stop-after-slow-probes", "4") == 6
    line = next(x for x in capsys.readouterr().err.splitlines() if x.startswith("[too-slow] "))
    assert 14 < float(line.split()[1]) < 22 and "4 speed probes in a row" in line
    assert endpoint["probes"] == 4 and endpoint["other"] == 0
    assert not (tmp_path / "out.json").exists()


def test_slow_endpoint_that_ignores_streaming_still_reports_its_speed(endpoint, tmp_path, capsys):
    endpoint["stream"] = False
    assert run(endpoint, tmp_path, "--stop-after-slow-probes", "3") == 6
    assert "tok/s; 3 speed probes" in capsys.readouterr().err


def test_endpoint_without_any_token_invents_no_speed(endpoint, tmp_path, capsys):
    endpoint["silent"] = True
    assert run(endpoint, tmp_path, "--stop-after-slow-probes", "3") == 6
    err = capsys.readouterr().err
    assert "[too-slow] no token within 2 s" in err and "tok/s" not in err


def test_slow_probes_that_recover_do_not_end_the_run(endpoint, tmp_path):
    endpoint["slow_probes"] = 3
    assert run(endpoint, tmp_path, "--stop-after-slow-probes", "4") == 0
    assert endpoint["probes"] == 6 and endpoint["other"] >= 1  # 3 timeouts, then the usual 3 samples


def test_endpoint_that_was_only_loading_continues(endpoint, tmp_path):
    endpoint["slow_probes"], endpoint["tps"] = 4, 5000.0
    assert run(endpoint, tmp_path, "--stop-after-slow-probes", "4") == 0
    assert endpoint["other"] >= 1


def test_off_by_default(endpoint, tmp_path):
    assert run(endpoint, tmp_path) == 0
    assert endpoint["other"] >= 1
