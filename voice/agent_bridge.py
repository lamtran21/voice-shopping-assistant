"""Connect Streamlit to an agent already running in a local notebook kernel."""

import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread

import requests

from .conversation import Agent, Progress, accepts_option

log = logging.getLogger(__name__)
NDJSON = "application/x-ndjson"


def notebook_agent(url: str) -> Agent:
    def run(text: str, *, session_id: str, on_step: Progress | None = None,
            live_search_enabled: bool | None = None) -> dict:
        headers = {"Accept": NDJSON} if on_step else {}
        payload = {"text": text, "session_id": session_id}
        if live_search_enabled is not None:
            payload["live_search_enabled"] = live_search_enabled
        with requests.post(url, json=payload,
                           headers=headers, stream=bool(on_step), timeout=180) as response:
            response.raise_for_status()
            if on_step and response.headers.get("Content-Type", "").startswith(NDJSON):
                result = None
                for line in response.iter_lines(chunk_size=1):
                    event = json.loads(line)
                    if "step" in event:
                        on_step(event["step"])
                    elif "result" in event:
                        result = event["result"]
                        break
                    elif "error" in event:
                        raise RuntimeError(event["error"])
            else:
                result = response.json()
        if not isinstance(result, dict) or not isinstance(result.get("text"), str):
            raise ValueError("The agent returned an invalid response.")
        return result

    return run


def start_agent_server(agent: Agent, port: int = 8765) -> ThreadingHTTPServer:
    agent_lock = Lock()
    can_report_steps = accepts_option(agent, "on_step")
    can_control_live_search = accepts_option(agent, "live_search_enabled")

    class Handler(BaseHTTPRequestHandler):
        def send_json(self, status: int, result: dict) -> None:
            content = json.dumps(result, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def write_event(self, event: dict) -> None:
            self.wfile.write((json.dumps(event, allow_nan=False) + "\n").encode("utf-8"))
            self.wfile.flush()

        def do_POST(self) -> None:
            if self.path != "/ask":
                self.send_json(404, {"error": "Unknown route."})
                return
            if self.headers.get_content_type() != "application/json":
                self.send_json(415, {"error": "Send application/json."})
                return

            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 65536:
                    raise ValueError("Invalid body size")
                request = json.loads(self.rfile.read(size))
                text, session_id = request["text"], request["session_id"]
                if not all(isinstance(value, str) and value.strip() for value in (text, session_id)):
                    raise ValueError("Invalid text or session ID")
                live_search_enabled = request.get("live_search_enabled")
                if live_search_enabled is not None and not isinstance(live_search_enabled, bool):
                    raise ValueError("Invalid live search setting")
            except (KeyError, TypeError, ValueError):
                self.send_json(400, {"error": "Provide text, session_id, and an optional boolean live_search_enabled."})
                return

            streaming = self.headers.get("Accept") == NDJSON
            if streaming:
                self.send_response(200)
                self.send_header("Content-Type", f"{NDJSON}; charset=utf-8")
                self.end_headers()

            try:
                with agent_lock:
                    options = {}
                    if streaming and can_report_steps:
                        options["on_step"] = lambda step: self.write_event({"step": step})
                    if live_search_enabled is not None and can_control_live_search:
                        options["live_search_enabled"] = live_search_enabled
                    result = agent(text, session_id=session_id, **options)
                if streaming:
                    self.write_event({"result": result})
                else:
                    self.send_json(200, result)
            except (BrokenPipeError, ConnectionResetError):
                log.info("The Streamlit request disconnected.")
            except Exception:
                log.exception("Notebook agent failed")
                error = {"error": "The notebook agent could not complete this request."}
                if streaming:
                    self.write_event(error)
                else:
                    self.send_json(500, error)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    Thread(target=server.serve_forever, name="voice-agent-server", daemon=True).start()
    return server
