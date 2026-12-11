import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from lambda_shared.http import HttpError, ServiceUnavailable, call


def start_server(responses):
    """Servidor local que contesta con la lista de (código, cuerpo) en orden."""
    received = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            received.append((self.headers.get("X-Correlation-ID"), self.rfile.read(length)))
            code, body = responses.pop(0)
            self.send_response(code)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, received


def test_reintenta_si_el_servicio_devuelve_5xx():
    server, received = start_server([(503, {}), (200, {"ok": True})])
    url = f"http://127.0.0.1:{server.server_port}/x"
    assert call("POST", url, body={"a": 1}, correlation_id="c1", sleep=lambda s: None) == {"ok": True}
    assert len(received) == 2
    assert received[0][0] == "c1"
    server.shutdown()


def test_4xx_no_se_reintenta():
    server, received = start_server([(409, {"detail": "ya existe"})])
    with pytest.raises(HttpError) as exc:
        call("POST", f"http://127.0.0.1:{server.server_port}/x", body={}, sleep=lambda s: None)
    assert exc.value.status == 409
    assert len(received) == 1
    server.shutdown()


def test_servicio_caido_tras_los_reintentos():
    waits = []
    with pytest.raises(ServiceUnavailable):
        call("POST", "http://127.0.0.1:1/x", timeout=0.5, retries=2, sleep=waits.append)
    assert waits == [0.5, 1.0]  # espera creciente entre intentos
