#!/usr/bin/env python3
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
import os


HOST = os.environ.get("SUB_HOST", "0.0.0.0")
PORT = int(os.environ.get("SUB_PORT", "8080"))


def norm_route(route):
    if not route.startswith("/"):
        return "/" + route
    return route


ROUTES = {
    norm_route(os.environ.get("SUB_ROUTE", "/sub.yaml")): Path(
        os.environ.get("SUB_PATH", "/home/ubuntu/clash-sub/sub.yaml")
    )
}

extra_route = os.environ.get("SUB_CFA_ROUTE")
if extra_route:
    ROUTES[norm_route(extra_route)] = Path(
        os.environ.get("SUB_CFA_PATH", "/home/ubuntu/clash-sub/sub-cfa.yaml")
    )


class Handler(BaseHTTPRequestHandler):
    server_version = "ClashSubHTTP/1.0"

    def do_GET(self):
        self._serve(head_only=False)

    def do_HEAD(self):
        self._serve(head_only=True)

    def _serve(self, head_only=False):
        path = urlparse(self.path).path
        sub_path = ROUTES.get(path)
        if sub_path is None:
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        try:
            data = sub_path.read_bytes()
        except OSError:
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/yaml; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if not head_only:
            self.wfile.write(data)


if __name__ == "__main__":
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    httpd.serve_forever()
