#!/usr/bin/env python3
import hmac
import html
import os
import re
import secrets
import subprocess
import threading
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs


HOST = os.environ.get("SUB_HOST", "0.0.0.0")
PORT = int(os.environ.get("SUB_PORT", "8080"))

SCRIPT_DIR = Path(__file__).resolve().parent
SUB_PATH = Path(os.environ.get("SUB_PATH", "/home/ubuntu/clash-sub/sub.yaml"))

STATUS_ROUTE = os.environ.get("STATUS_ROUTE") or None
STATUS_PASSWORD = os.environ.get("STATUS_PASSWORD", "")
CF_DOMAIN = os.environ.get("CF_DOMAIN", "")
REFRESH_SCRIPT = os.environ.get("REFRESH_SCRIPT", str(SCRIPT_DIR / "refresh-sub.sh"))
REFRESH_TIMEOUT = float(os.environ.get("REFRESH_TIMEOUT", "20"))

SERVER_LINE_RE = re.compile(r'^\s*server:\s*"?([^"\s]+)"?\s*$')
SESSION_COOKIE = "clash_status_session"

_refresh_lock = threading.Lock()
_sessions = set()


def norm_route(route):
    if not route.startswith("/"):
        return "/" + route
    return route


if STATUS_ROUTE:
    STATUS_ROUTE = norm_route(STATUS_ROUTE)
    REFRESH_ROUTE = STATUS_ROUTE + "/refresh"
else:
    REFRESH_ROUTE = None


ROUTES = {
    norm_route(os.environ.get("SUB_ROUTE", "/sub.yaml")): SUB_PATH
}

extra_route = os.environ.get("SUB_CFA_ROUTE")
if extra_route:
    ROUTES[norm_route(extra_route)] = Path(
        os.environ.get("SUB_CFA_PATH", "/home/ubuntu/clash-sub/sub-cfa.yaml")
    )

EXTRA_ROUTES = []
for entry in os.environ.get("SUB_EXTRA_ROUTES", "").split(","):
    entry = entry.strip()
    if not entry or ":" not in entry:
        continue
    route_part, path_part = entry.split(":", 1)
    route_norm = norm_route(route_part.strip())
    path_obj = Path(path_part.strip())
    ROUTES[route_norm] = path_obj
    EXTRA_ROUTES.append((path_obj.stem, route_norm))


def current_server_ip():
    try:
        text = SUB_PATH.read_text()
    except OSError:
        return None
    for line in text.splitlines():
        match = SERVER_LINE_RE.match(line)
        if match:
            return match.group(1)
    return None


def subscription_links():
    host = CF_DOMAIN or current_server_ip() or "<unknown-ip>"
    sub_route = norm_route(os.environ.get("SUB_ROUTE", "/sub.yaml"))
    links = [("Clash", f"http://{host}:{PORT}{sub_route}")]
    if extra_route:
        links.append(("CFA", f"http://{host}:{PORT}{norm_route(extra_route)}"))
    for label, route in EXTRA_ROUTES:
        links.append((label, f"http://{host}:{PORT}{route}"))
    return links


def run_refresh():
    with _refresh_lock:
        try:
            result = subprocess.run(
                [REFRESH_SCRIPT],
                capture_output=True,
                text=True,
                timeout=REFRESH_TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            return "刷新超时"
        except OSError as exc:
            return f"刷新失败: {exc}"
        output = (result.stdout or "") + (result.stderr or "")
        if result.returncode != 0:
            return f"刷新失败 (exit {result.returncode}):\n{output}"
        return f"刷新成功:\n{output}"


PAGE_STYLE = """
<style>
  :root {
    color-scheme: dark;
    --bg-1: #0a0e27;
    --bg-2: #1a1040;
    --accent-1: #22d3ee;
    --accent-2: #a855f7;
    --accent-3: #f472b6;
    --text: #e2e8f0;
    --text-dim: #94a3b8;
    --card-bg: rgba(15, 23, 42, 0.65);
    --border: rgba(148, 163, 184, 0.15);
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0;
    min-height: 100vh;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    color: var(--text);
    background: radial-gradient(circle at 20% 20%, var(--bg-2), transparent 45%),
                radial-gradient(circle at 80% 0%, #0f2f4a, transparent 40%),
                radial-gradient(circle at 50% 100%, #2a0a3d, transparent 45%),
                var(--bg-1);
    overflow-x: hidden;
  }
  .wrap { min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 24px; }
  .card {
    width: 100%;
    max-width: 560px;
    background: var(--card-bg);
    border: 1px solid var(--border);
    border-radius: 20px;
    padding: 32px 28px;
    backdrop-filter: blur(10px);
    -webkit-backdrop-filter: blur(10px);
    box-shadow: 0 20px 60px rgba(0,0,0,0.45), 0 0 0 1px rgba(255,255,255,0.03) inset;
    animation: rise 0.5s ease-out;
  }
  @keyframes rise {
    from { opacity: 0; transform: translateY(12px); }
    to { opacity: 1; transform: translateY(0); }
  }
  h1 {
    margin: 0 0 4px;
    font-size: 22px;
    font-weight: 700;
    background: linear-gradient(90deg, var(--accent-1), var(--accent-2) 60%, var(--accent-3));
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
    letter-spacing: 0.3px;
  }
  .subtitle { margin: 0 0 24px; color: var(--text-dim); font-size: 13px; }
  .ip-badge {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 6px 14px;
    border-radius: 999px;
    background: rgba(34, 211, 238, 0.1);
    border: 1px solid rgba(34, 211, 238, 0.3);
    color: var(--accent-1);
    font-family: "SFMono-Regular", Consolas, Menlo, monospace;
    font-size: 13px;
    margin-bottom: 20px;
  }
  .dot {
    width: 7px; height: 7px; border-radius: 50%;
    background: #4ade80; box-shadow: 0 0 8px #4ade80;
    animation: pulse 1.6s ease-in-out infinite;
  }
  @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.4; } }
  .links { list-style: none; margin: 0 0 24px; padding: 0; display: flex; flex-direction: column; gap: 10px; }
  .link-item {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 12px 14px;
    background: rgba(255,255,255,0.03);
    border: 1px solid var(--border);
    border-radius: 12px;
    transition: border-color 0.2s, background 0.2s;
  }
  .link-item:hover { border-color: rgba(168, 85, 247, 0.5); background: rgba(168, 85, 247, 0.06); }
  .link-label {
    flex-shrink: 0;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.5px;
    padding: 3px 8px;
    border-radius: 6px;
    background: linear-gradient(90deg, var(--accent-1), var(--accent-2));
    color: #0a0e27;
  }
  .link-url {
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
    font-family: "SFMono-Regular", Consolas, Menlo, monospace;
    font-size: 12.5px;
    color: var(--text-dim);
    text-decoration: none;
  }
  .link-url:hover { color: var(--text); }
  .copy-btn {
    flex-shrink: 0;
    border: 1px solid var(--border);
    background: rgba(255,255,255,0.04);
    color: var(--text-dim);
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12px;
    cursor: pointer;
    transition: all 0.15s;
  }
  .copy-btn:hover { color: var(--accent-1); border-color: var(--accent-1); }
  button[type="submit"] {
    width: 100%;
    padding: 13px;
    border: none;
    border-radius: 12px;
    background: linear-gradient(90deg, var(--accent-1), var(--accent-2));
    color: #0a0e27;
    font-size: 15px;
    font-weight: 700;
    cursor: pointer;
    transition: transform 0.15s, box-shadow 0.15s;
    box-shadow: 0 8px 24px rgba(168, 85, 247, 0.35);
  }
  button[type="submit"]:hover { transform: translateY(-1px); box-shadow: 0 12px 28px rgba(168, 85, 247, 0.5); }
  button[type="submit"]:active { transform: translateY(0); }
  input[type="password"] {
    width: 100%;
    padding: 13px 14px;
    margin-bottom: 14px;
    border-radius: 12px;
    border: 1px solid var(--border);
    background: rgba(255,255,255,0.04);
    color: var(--text);
    font-size: 15px;
    outline: none;
    transition: border-color 0.2s, background 0.2s;
  }
  input[type="password"]:focus { border-color: var(--accent-1); background: rgba(34, 211, 238, 0.06); }
  .error { color: #fb7185; font-size: 13px; margin: -6px 0 14px; }
  .msg-box {
    margin-top: 20px;
    padding: 14px;
    border-radius: 12px;
    background: rgba(0,0,0,0.35);
    border: 1px solid var(--border);
    font-family: "SFMono-Regular", Consolas, Menlo, monospace;
    font-size: 12px;
    color: #86efac;
    white-space: pre-wrap;
    word-break: break-word;
    max-height: 240px;
    overflow-y: auto;
  }
  .msg-box.fail { color: #fca5a5; }
</style>
"""


def render_page(body_html):
    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Clash Sub Status</title>
{PAGE_STYLE}
</head>
<body>
<div class="wrap"><div class="card">
{body_html}
</div></div>
</body>
</html>"""


def render_status_page(message=""):
    ip = current_server_ip() or "unknown"
    links_html = "".join(
        f'<li class="link-item"><span class="link-label">{html.escape(label)}</span>'
        f'<a class="link-url" href="{html.escape(url)}" id="link-{i}">{html.escape(url)}</a>'
        f'<button type="button" class="copy-btn" onclick="copyLink(\'link-{i}\', this)">复制</button></li>'
        for i, (label, url) in enumerate(subscription_links())
    )
    is_fail = "失败" in message or "超时" in message
    message_html = (
        f'<div class="msg-box{" fail" if is_fail else ""}">{html.escape(message)}</div>'
        if message
        else ""
    )
    body = f"""
<h1>⚡ Clash Sub Status</h1>
<p class="subtitle">固定域名订阅入口</p>
<div class="ip-badge"><span class="dot"></span>{html.escape(ip)}</div>
<ul class="links">{links_html}</ul>
{message_html}
<form method="POST" action="{html.escape(REFRESH_ROUTE)}"><button type="submit">⚡ 刷新</button></form>
<script>
function flashButton(btn, label) {{
  var old = btn.textContent;
  btn.textContent = label;
  setTimeout(function() {{ btn.textContent = old; }}, 1200);
}}
function fallbackCopy(text) {{
  var ta = document.createElement('textarea');
  ta.value = text;
  ta.style.position = 'fixed';
  ta.style.top = '0';
  ta.style.left = '-9999px';
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  ta.setSelectionRange(0, text.length);
  var ok = false;
  try {{ ok = document.execCommand('copy'); }} catch (err) {{ ok = false; }}
  document.body.removeChild(ta);
  return ok;
}}
function copyLink(id, btn) {{
  var text = document.getElementById(id).textContent;
  if (navigator.clipboard && window.isSecureContext) {{
    navigator.clipboard.writeText(text).then(
      function() {{ flashButton(btn, '已复制'); }},
      function() {{ flashButton(btn, fallbackCopy(text) ? '已复制' : '复制失败'); }}
    );
  }} else {{
    flashButton(btn, fallbackCopy(text) ? '已复制' : '复制失败');
  }}
}}
</script>
"""
    return render_page(body).encode("utf-8")


def render_login_page(error=False):
    error_html = '<p class="error">密码错误，请重试</p>' if error else ""
    body = f"""
<h1>⚡ Clash Sub Status</h1>
<p class="subtitle">输入密码解锁订阅信息</p>
{error_html}
<form method="POST">
<input type="password" name="password" placeholder="密码" autofocus autocomplete="current-password" autocapitalize="off" autocorrect="off" spellcheck="false">
<button type="submit">登录</button>
</form>
"""
    return render_page(body).encode("utf-8")


def parse_form_body(handler):
    length = int(handler.headers.get("Content-Length", 0) or 0)
    raw = handler.rfile.read(length).decode("utf-8", errors="replace")
    return parse_qs(raw)


def has_valid_session(handler):
    header = handler.headers.get("Cookie", "")
    cookie = SimpleCookie()
    cookie.load(header)
    if SESSION_COOKIE not in cookie:
        return False
    return cookie[SESSION_COOKIE].value in _sessions


def set_session_cookie(handler):
    token = secrets.token_hex(32)
    _sessions.add(token)
    handler.send_header(
        "Set-Cookie", f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax"
    )


class Handler(BaseHTTPRequestHandler):
    server_version = "ClashSubHTTP/1.0"

    def do_GET(self):
        if STATUS_ROUTE and urlparse(self.path).path == STATUS_ROUTE:
            self._serve_status_get()
            return
        self._serve(head_only=False)

    def do_HEAD(self):
        self._serve(head_only=True)

    def do_POST(self):
        path = urlparse(self.path).path
        if STATUS_ROUTE and path == STATUS_ROUTE:
            self._serve_login()
            return
        if REFRESH_ROUTE and path == REFRESH_ROUTE:
            self._serve_refresh()
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def _serve_status_get(self):
        if not STATUS_PASSWORD:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if not has_valid_session(self):
            body = render_login_page()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        body = render_status_page()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_login(self):
        if not STATUS_PASSWORD:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        form = parse_form_body(self)
        password = form.get("password", [""])[0]
        if hmac.compare_digest(password, STATUS_PASSWORD):
            body = render_status_page()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            set_session_cookie(self)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        body = render_login_page(error=True)
        self.send_response(HTTPStatus.UNAUTHORIZED)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_refresh(self):
        if not STATUS_PASSWORD:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if not has_valid_session(self):
            body = render_login_page()
            self.send_response(HTTPStatus.UNAUTHORIZED)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        message = run_refresh()
        body = render_status_page(message)
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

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
