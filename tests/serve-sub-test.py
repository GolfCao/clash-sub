#!/usr/bin/env python3
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SERVE_SCRIPT = ROOT_DIR / "serve-sub.py"


def fail(message):
    print(f"FAIL: {message}", file=sys.stderr)
    sys.exit(1)


def assert_contains(haystack, needle, message):
    if needle not in haystack:
        fail(f"{message}: expected to find {needle!r} in {haystack!r}")


def assert_not_contains(haystack, needle, message):
    if needle in haystack:
        fail(f"{message}: expected NOT to find {needle!r} in {haystack!r}")


def assert_equal(actual, expected, message):
    if actual != expected:
        fail(f"{message}: expected {expected!r}, got {actual!r}")


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for_port(host, port, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    fail(f"server did not start listening on {host}:{port}")


class Server:
    def __init__(self, fixture_dir, extra_env):
        self.port = free_port()
        env = os.environ.copy()
        env.update(
            {
                "SUB_HOST": "127.0.0.1",
                "SUB_PORT": str(self.port),
                "SUB_PATH": str(fixture_dir / "sub.yaml"),
                "SUB_ROUTE": "/sub-secret.yaml",
            }
        )
        env.update(extra_env)
        self.proc = subprocess.Popen(
            [sys.executable, str(SERVE_SCRIPT)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        wait_for_port("127.0.0.1", self.port)

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def close(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=5)


def request(url, method="GET", cookie=None, form=None):
    data = urlencode(form).encode("utf-8") if form is not None else None
    req = urllib.request.Request(url, method=method, data=data)
    if cookie:
        req.add_header("Cookie", cookie)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8"), resp.headers
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8"), exc.headers


def session_cookie_from(headers):
    set_cookie = headers.get("Set-Cookie")
    if not set_cookie:
        fail("expected Set-Cookie header on successful login")
    return set_cookie.split(";", 1)[0]


def make_fixture_dir():
    d = Path(tempfile.mkdtemp())
    (d / "sub.yaml").write_text(
        'proxies:\n  - name: test\n    server: "203.0.113.9"\n'
    )
    refresh_script = d / "fake-refresh.sh"
    sub_yaml_path = d / "sub.yaml"
    refresh_script.write_text(
        "#!/usr/bin/env bash\n"
        "set -e\n"
        f'printf \'proxies:\\n  - name: test\\n    server: "198.51.100.42"\\n\' > "{sub_yaml_path}"\n'
        "printf 'refresh ok\\n'\n"
    )
    refresh_script.chmod(0o755)
    return d, refresh_script


DEFAULT_ENV = {
    "STATUS_ROUTE": "/status-secret",
    "STATUS_PASSWORD": "gfdashuaibi",
    "CF_DOMAIN": "clash.634848121.xyz",
}


def test_status_shows_login_form_without_session():
    fixture_dir, refresh_script = make_fixture_dir()
    env = dict(DEFAULT_ENV, REFRESH_SCRIPT=str(refresh_script))
    server = Server(fixture_dir, env)
    try:
        status, body, _ = request(server.url("/status-secret"))
        assert_equal(status, 200, "status route without session")
        assert_contains(body, 'name="password"', "login form has single password field")
        assert_not_contains(body, "clash.634848121.xyz", "login form hides links")
    finally:
        server.close()


def test_wrong_password_rejected():
    fixture_dir, refresh_script = make_fixture_dir()
    env = dict(DEFAULT_ENV, REFRESH_SCRIPT=str(refresh_script))
    server = Server(fixture_dir, env)
    try:
        status, body, headers = request(
            server.url("/status-secret"), method="POST", form={"password": "wrong"}
        )
        assert_equal(status, 401, "wrong password rejected")
        assert_equal(headers.get("Set-Cookie"), None, "no session cookie on failed login")
    finally:
        server.close()


def test_correct_password_logs_in_and_shows_cloudflare_link():
    fixture_dir, refresh_script = make_fixture_dir()
    env = dict(DEFAULT_ENV, REFRESH_SCRIPT=str(refresh_script))
    server = Server(fixture_dir, env)
    try:
        status, body, headers = request(
            server.url("/status-secret"),
            method="POST",
            form={"password": "gfdashuaibi"},
        )
        assert_equal(status, 200, "correct password accepted")
        assert_contains(
            body, "http://clash.634848121.xyz", "login response shows cloudflare link"
        )
        cookie = session_cookie_from(headers)

        status, body, _ = request(server.url("/status-secret"), cookie=cookie)
        assert_equal(status, 200, "status route with session cookie")
        assert_contains(
            body, "http://clash.634848121.xyz", "status page shows cloudflare link"
        )
    finally:
        server.close()


def test_refresh_requires_session():
    fixture_dir, refresh_script = make_fixture_dir()
    env = dict(DEFAULT_ENV, REFRESH_SCRIPT=str(refresh_script))
    server = Server(fixture_dir, env)
    try:
        status, _, _ = request(server.url("/status-secret/refresh"), method="POST")
        assert_equal(status, 401, "refresh without session rejected")
    finally:
        server.close()


def test_refresh_runs_script_and_shows_result():
    fixture_dir, refresh_script = make_fixture_dir()
    env = dict(DEFAULT_ENV, REFRESH_SCRIPT=str(refresh_script))
    server = Server(fixture_dir, env)
    try:
        _, _, headers = request(
            server.url("/status-secret"),
            method="POST",
            form={"password": "gfdashuaibi"},
        )
        cookie = session_cookie_from(headers)

        status, body, _ = request(
            server.url("/status-secret/refresh"), method="POST", cookie=cookie
        )
        assert_equal(status, 200, "refresh POST with session")
        assert_contains(body, "refresh ok", "refresh output shown")
        assert_contains(body, "198.51.100.42", "status page shows updated ip")
    finally:
        server.close()


def test_yaml_route_still_works_without_auth():
    fixture_dir, refresh_script = make_fixture_dir()
    env = dict(DEFAULT_ENV, REFRESH_SCRIPT=str(refresh_script))
    server = Server(fixture_dir, env)
    try:
        status, body, _ = request(server.url("/sub-secret.yaml"))
        assert_equal(status, 200, "yaml route unaffected")
        assert_contains(body, "203.0.113.9", "yaml content served as before")
    finally:
        server.close()


test_status_shows_login_form_without_session()
test_wrong_password_rejected()
test_correct_password_logs_in_and_shows_cloudflare_link()
test_refresh_requires_session()
test_refresh_runs_script_and_shows_result()
test_yaml_route_still_works_without_auth()

print("serve-sub tests passed")
