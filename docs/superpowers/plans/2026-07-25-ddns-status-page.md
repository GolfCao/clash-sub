# DDNS 固定域名订阅入口 + 手动刷新状态页 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让用户能通过一个固定的 DuckDNS 域名 + Basic Auth 保护的状态页，随时查看/手动刷新最新的 Clash 订阅链接，而不必 SSH 登录运行脚本。

**Architecture:** `refresh-sub.sh` 新增 DuckDNS 同步（探测/生成订阅后，把 DNS 记录指向当前 IP）。`serve-sub.py` 新增一个由 `STATUS_ROUTE` 定义的 HTTP 路由，Basic Auth 校验后展示当前订阅链接，并支持 `POST` 触发同步执行 `refresh-sub.sh`。

**Tech Stack:** Bash（`refresh-sub.sh`）、Python 3 标准库（`serve-sub.py`，无第三方依赖）、systemd user service。

## Global Constraints

- 项目里没有 git 仓库（已确认不初始化），所以每个任务**不包含 commit 步骤**，只需要跑测试确认通过。
- 不引入任何第三方依赖（`pip install` 或额外 bash 工具）；只用 Python 标准库和已有的 `curl`/`awk`。
- `duckdns.env`、`status-auth.env` 已经由用户创建好并写入真实凭据（`chmod 600`），本计划的任务不会重新创建或读取它们的内容，只会依赖它们在文件系统中存在这件事。
- 现有 `sub.yaml` / `sub-cfa.yaml` 路由的行为（无 Basic Auth，纯路径 token）保持不变。
- 现有测试文件 `tests/refresh-sub-test.sh` 的三个已有用例必须继续通过，不能被破坏。

---

### Task 1: `refresh-sub.sh` 增加 DuckDNS 同步

**Files:**
- Modify: `refresh-sub.sh`
- Test: `tests/refresh-sub-test.sh`

**Interfaces:**
- Produces: `duckdns_update(ip)` — bash 函数，若 `$DUCKDNS_ENV_FILE` 存在则 source 之并调用 DuckDNS update API；否则静默跳过。调用后如果文件里定义了 `DUCKDNS_SUBDOMAIN`，该变量会保留在全局作用域，供 `print_urls` 使用。
- Produces: 新增环境变量 `DUCKDNS_ENV_FILE`（默认 `$SCRIPT_DIR/duckdns.env`），可被测试覆盖注入。
- Consumes: 无（本任务是最底层的改动，不依赖其他任务）。

- [ ] **Step 1: 在 `tests/refresh-sub-test.sh` 里补充两个新测试用例（预期会失败）**

先修改 `make_fixture` 里的 curl stub，让它能识别对 DuckDNS update API 的调用并记录到 `duckdns-calls` 文件，其余情况（IP 探测）行为不变：

把这一段：

```bash
  cat > "$dir/bin/curl" <<'SH'
#!/usr/bin/env bash
printf '203.0.113.9\n'
SH
  chmod +x "$dir/bin/curl"
```

替换为：

```bash
  cat > "$dir/bin/curl" <<'SH'
#!/usr/bin/env bash
for arg in "$@"; do
  case "$arg" in
    *duckdns.org/update*)
      printf '%s\n' "$arg" >> "$(dirname "$0")/duckdns-calls"
      printf 'OK\n'
      exit 0
      ;;
  esac
done
printf '203.0.113.9\n'
SH
  chmod +x "$dir/bin/curl"
```

再把 `run_refresh` 函数：

```bash
run_refresh() {
  local dir="$1"
  PATH="$dir/bin:$PATH" \
    CLASH_SUB_SERVICE_FILE="$dir/service" \
    SUB_FILE="$dir/sub.yaml" \
    SUB_CFA_FILE="$dir/sub-cfa.yaml" \
    GEN_FULL_SCRIPT="$dir/generate-sub.sh" \
    GEN_CFA_SCRIPT="$dir/generate-cfa-sub.sh" \
    "$ROOT_DIR/refresh-sub.sh"
}
```

改成（新增一行 `DUCKDNS_ENV_FILE`）：

```bash
run_refresh() {
  local dir="$1"
  PATH="$dir/bin:$PATH" \
    CLASH_SUB_SERVICE_FILE="$dir/service" \
    SUB_FILE="$dir/sub.yaml" \
    SUB_CFA_FILE="$dir/sub-cfa.yaml" \
    GEN_FULL_SCRIPT="$dir/generate-sub.sh" \
    GEN_CFA_SCRIPT="$dir/generate-cfa-sub.sh" \
    DUCKDNS_ENV_FILE="$dir/duckdns.env" \
    "$ROOT_DIR/refresh-sub.sh"
}
```

最后在文件末尾（`test_prints_clear_error_when_ip_detection_fails` 函数定义之后、调用测试函数列表之前）加两个新测试函数：

```bash
test_duckdns_updated_when_configured() {
  local dir
  dir="$(mktemp -d)"
  make_fixture "$dir"

  cat > "$dir/sub.yaml" <<'YAML'
proxies:
  - name: existing
    server: "203.0.113.9"
YAML
  cat > "$dir/sub-cfa.yaml" <<'YAML'
proxies:
  - name: existing cfa
    server: "203.0.113.9"
YAML
  cat > "$dir/generate-sub.sh" <<'SH'
#!/usr/bin/env bash
exit 99
SH
  cat > "$dir/generate-cfa-sub.sh" <<'SH'
#!/usr/bin/env bash
exit 99
SH
  chmod +x "$dir/generate-sub.sh" "$dir/generate-cfa-sub.sh"

  cat > "$dir/duckdns.env" <<'ENV'
DUCKDNS_SUBDOMAIN=testsub
DUCKDNS_TOKEN=testtoken
ENV

  local output
  output="$(run_refresh "$dir")"

  assert_contains "$output" "DuckDNS updated: testsub.duckdns.org -> 203.0.113.9"
  assert_contains "$output" "http://testsub.duckdns.org"
  assert_contains "$(cat "$dir/duckdns-calls")" "domains=testsub"
  assert_contains "$(cat "$dir/duckdns-calls")" "token=testtoken"
  assert_contains "$(cat "$dir/duckdns-calls")" "ip=203.0.113.9"
}

test_duckdns_skipped_when_not_configured() {
  local dir
  dir="$(mktemp -d)"
  make_fixture "$dir"

  cat > "$dir/sub.yaml" <<'YAML'
proxies:
  - name: existing
    server: "203.0.113.9"
YAML
  cat > "$dir/sub-cfa.yaml" <<'YAML'
proxies:
  - name: existing cfa
    server: "203.0.113.9"
YAML
  cat > "$dir/generate-sub.sh" <<'SH'
#!/usr/bin/env bash
exit 99
SH
  cat > "$dir/generate-cfa-sub.sh" <<'SH'
#!/usr/bin/env bash
exit 99
SH
  chmod +x "$dir/generate-sub.sh" "$dir/generate-cfa-sub.sh"

  run_refresh "$dir" >/dev/null

  assert_not_exists "$dir/duckdns-calls"
}
```

并把文件末尾的测试调用列表：

```bash
test_prints_existing_urls_without_regenerating
test_regenerates_when_ip_changed_then_prints_urls
test_prints_clear_error_when_ip_detection_fails

printf 'refresh-sub tests passed\n'
```

改成：

```bash
test_prints_existing_urls_without_regenerating
test_regenerates_when_ip_changed_then_prints_urls
test_prints_clear_error_when_ip_detection_fails
test_duckdns_updated_when_configured
test_duckdns_skipped_when_not_configured

printf 'refresh-sub tests passed\n'
```

- [ ] **Step 2: 运行测试，确认新用例失败**

Run: `bash tests/refresh-sub-test.sh`
Expected: 输出里能看到 `FAIL:`，因为 `duckdns_update` 函数还不存在（`refresh-sub.sh` 目前不会产生 `DuckDNS updated: ...` 这行输出，也不会调用 duckdns.org 的 URL），断言 `assert_contains` 会失败。

- [ ] **Step 3: 在 `refresh-sub.sh` 里实现 DuckDNS 同步**

把这一行：

```bash
CLASH_SUB_SERVICE_FILE="${CLASH_SUB_SERVICE_FILE:-$HOME/.config/systemd/user/clash-sub.service}"
```

改成（新增一行）：

```bash
CLASH_SUB_SERVICE_FILE="${CLASH_SUB_SERVICE_FILE:-$HOME/.config/systemd/user/clash-sub.service}"
DUCKDNS_ENV_FILE="${DUCKDNS_ENV_FILE:-$SCRIPT_DIR/duckdns.env}"
```

在 `subscriptions_are_current()` 函数之后、`print_urls()` 函数之前，插入新函数：

```bash
duckdns_update() {
  local ip="$1"

  if [[ ! -f "$DUCKDNS_ENV_FILE" ]]; then
    return 0
  fi

  # shellcheck disable=SC1090
  source "$DUCKDNS_ENV_FILE"

  if [[ -z "${DUCKDNS_SUBDOMAIN:-}" || -z "${DUCKDNS_TOKEN:-}" ]]; then
    printf 'DuckDNS update skipped (DUCKDNS_SUBDOMAIN/DUCKDNS_TOKEN not set in %s)\n' "$DUCKDNS_ENV_FILE" >&2
    return 0
  fi

  local response
  if response="$(curl -fsS --max-time 10 "https://www.duckdns.org/update?domains=${DUCKDNS_SUBDOMAIN}&token=${DUCKDNS_TOKEN}&ip=${ip}" 2>/dev/null)" && [[ "$response" == OK* ]]; then
    printf 'DuckDNS updated: %s.duckdns.org -> %s\n' "$DUCKDNS_SUBDOMAIN" "$ip"
  else
    printf 'DuckDNS update failed (response: %s)\n' "${response:-<no response>}" >&2
  fi
}
```

把 `print_urls()` 函数：

```bash
print_urls() {
  local ip="$1"
  local port route cfa_route

  port="$(systemd_env_value SUB_PORT 8080)"
  route="$(normalize_route "$(systemd_env_value SUB_ROUTE /sub.yaml)")"
  cfa_route="$(systemd_env_value SUB_CFA_ROUTE "")"

  printf 'Clash URL: http://%s:%s%s\n' "$ip" "$port" "$route"
  if [[ -n "$cfa_route" ]]; then
    cfa_route="$(normalize_route "$cfa_route")"
    printf 'CFA URL: http://%s:%s%s\n' "$ip" "$port" "$cfa_route"
  fi
}
```

改成（新增末尾的 DuckDNS 展示部分）：

```bash
print_urls() {
  local ip="$1"
  local port route cfa_route

  port="$(systemd_env_value SUB_PORT 8080)"
  route="$(normalize_route "$(systemd_env_value SUB_ROUTE /sub.yaml)")"
  cfa_route="$(systemd_env_value SUB_CFA_ROUTE "")"

  printf 'Clash URL: http://%s:%s%s\n' "$ip" "$port" "$route"
  if [[ -n "$cfa_route" ]]; then
    cfa_route="$(normalize_route "$cfa_route")"
    printf 'CFA URL: http://%s:%s%s\n' "$ip" "$port" "$cfa_route"
  fi

  if [[ -n "${DUCKDNS_SUBDOMAIN:-}" ]]; then
    printf 'Clash URL (DuckDNS): http://%s.duckdns.org:%s%s\n' "$DUCKDNS_SUBDOMAIN" "$port" "$route"
    if [[ -n "$cfa_route" ]]; then
      printf 'CFA URL (DuckDNS): http://%s.duckdns.org:%s%s\n' "$DUCKDNS_SUBDOMAIN" "$port" "$cfa_route"
    fi
  fi
}
```

最后把 `main()` 函数里的这一段：

```bash
  if subscriptions_are_current "$ip"; then
    printf 'Already generated for %s\n' "$ip"
    print_urls "$ip"
    return 0
  fi

  "$GEN_FULL_SCRIPT" "$ip" "$SUB_FILE" >/dev/null
  "$GEN_CFA_SCRIPT" "$ip" "$SUB_CFA_FILE" >/dev/null

  printf 'Generated subscriptions for %s\n' "$ip"
  print_urls "$ip"
}
```

改成（统一两条分支，最后都调用 `duckdns_update`）：

```bash
  if subscriptions_are_current "$ip"; then
    printf 'Already generated for %s\n' "$ip"
  else
    "$GEN_FULL_SCRIPT" "$ip" "$SUB_FILE" >/dev/null
    "$GEN_CFA_SCRIPT" "$ip" "$SUB_CFA_FILE" >/dev/null
    printf 'Generated subscriptions for %s\n' "$ip"
  fi

  duckdns_update "$ip"
  print_urls "$ip"
}
```

- [ ] **Step 4: 运行测试，确认全部通过**

Run: `bash tests/refresh-sub-test.sh`
Expected: 最后一行输出 `refresh-sub tests passed`，没有任何 `FAIL:`。

---

### Task 2: `serve-sub.py` 增加状态页 + Basic Auth + 手动刷新

**Files:**
- Modify: `serve-sub.py`（整体重写）
- Test: `tests/serve-sub-test.py`（在 Task 3 里编写；本任务先只改实现，Task 3 补测试后再一起验证）

**Interfaces:**
- Consumes: `refresh-sub.sh` 作为外部子进程被调用（Task 1 产出），不关心其内部实现，只关心退出码和 stdout/stderr。
- Produces: HTTP 路由 `STATUS_ROUTE`（`GET` 展示状态页，`POST` 触发刷新后展示状态页），供 Task 3 的测试和最终用户使用。
- Produces: 环境变量 `STATUS_ROUTE`、`STATUS_USER`、`STATUS_PASSWORD`、`DUCKDNS_DOMAIN`、`REFRESH_SCRIPT`、`REFRESH_TIMEOUT`（均可选，`STATUS_ROUTE` 未设置时该功能整体关闭，其余行为与现状完全一致）。

- [ ] **Step 1: 用下面的完整内容覆盖 `serve-sub.py`**

```python
#!/usr/bin/env python3
import base64
import hmac
import html
import os
import re
import subprocess
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


HOST = os.environ.get("SUB_HOST", "0.0.0.0")
PORT = int(os.environ.get("SUB_PORT", "8080"))

SCRIPT_DIR = Path(__file__).resolve().parent
SUB_PATH = Path(os.environ.get("SUB_PATH", "/home/ubuntu/clash-sub/sub.yaml"))

STATUS_ROUTE = os.environ.get("STATUS_ROUTE") or None
STATUS_USER = os.environ.get("STATUS_USER", "")
STATUS_PASSWORD = os.environ.get("STATUS_PASSWORD", "")
DUCKDNS_DOMAIN = os.environ.get("DUCKDNS_DOMAIN", "")
REFRESH_SCRIPT = os.environ.get("REFRESH_SCRIPT", str(SCRIPT_DIR / "refresh-sub.sh"))
REFRESH_TIMEOUT = float(os.environ.get("REFRESH_TIMEOUT", "20"))

SERVER_LINE_RE = re.compile(r'^\s*server:\s*"?([^"\s]+)"?\s*$')

_refresh_lock = threading.Lock()


def norm_route(route):
    if not route.startswith("/"):
        return "/" + route
    return route


if STATUS_ROUTE:
    STATUS_ROUTE = norm_route(STATUS_ROUTE)


ROUTES = {
    norm_route(os.environ.get("SUB_ROUTE", "/sub.yaml")): SUB_PATH
}

extra_route = os.environ.get("SUB_CFA_ROUTE")
if extra_route:
    ROUTES[norm_route(extra_route)] = Path(
        os.environ.get("SUB_CFA_PATH", "/home/ubuntu/clash-sub/sub-cfa.yaml")
    )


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
    host = DUCKDNS_DOMAIN or current_server_ip() or "<unknown-ip>"
    sub_route = norm_route(os.environ.get("SUB_ROUTE", "/sub.yaml"))
    links = [("Clash", f"http://{host}:{PORT}{sub_route}")]
    if extra_route:
        links.append(("CFA", f"http://{host}:{PORT}{norm_route(extra_route)}"))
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


def render_status_page(message=""):
    ip = current_server_ip() or "unknown"
    links_html = "".join(
        f'<li><a href="{html.escape(url)}">{html.escape(label)}</a>: {html.escape(url)}</li>'
        for label, url in subscription_links()
    )
    message_html = f"<pre>{html.escape(message)}</pre>" if message else ""
    body = f"""<!doctype html>
<html>
<head><meta charset="utf-8"><title>Clash Sub Status</title></head>
<body>
<h1>Clash Subscription Status</h1>
<p>Detected public IP: {html.escape(ip)}</p>
<ul>{links_html}</ul>
{message_html}
<form method="POST"><button type="submit">刷新</button></form>
</body>
</html>"""
    return body.encode("utf-8")


def check_auth(handler):
    if not STATUS_USER or not STATUS_PASSWORD:
        return False
    header = handler.headers.get("Authorization", "")
    if not header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header[len("Basic "):]).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return False
    user, _, password = decoded.partition(":")
    return hmac.compare_digest(user, STATUS_USER) and hmac.compare_digest(
        password, STATUS_PASSWORD
    )


def send_unauthorized(handler):
    handler.send_response(HTTPStatus.UNAUTHORIZED)
    handler.send_header("WWW-Authenticate", 'Basic realm="clash-sub status"')
    handler.send_header("Content-Length", "0")
    handler.end_headers()


class Handler(BaseHTTPRequestHandler):
    server_version = "ClashSubHTTP/1.0"

    def do_GET(self):
        if STATUS_ROUTE and urlparse(self.path).path == STATUS_ROUTE:
            self._serve_status(do_refresh=False)
            return
        self._serve(head_only=False)

    def do_HEAD(self):
        self._serve(head_only=True)

    def do_POST(self):
        if STATUS_ROUTE and urlparse(self.path).path == STATUS_ROUTE:
            self._serve_status(do_refresh=True)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def _serve_status(self, do_refresh):
        if not check_auth(self):
            send_unauthorized(self)
            return
        message = run_refresh() if do_refresh else ""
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
```

- [ ] **Step 2: 手动语法检查**

Run: `python3 -m py_compile serve-sub.py`
Expected: 无输出、退出码 0（说明没有语法错误）。此步骤只做静态检查；功能验证在 Task 3 写好测试后进行。

---

### Task 3: 为 `serve-sub.py` 新功能编写测试

**Files:**
- Create: `tests/serve-sub-test.py`

**Interfaces:**
- Consumes: `serve-sub.py`（Task 2 产出）的环境变量接口：`SUB_HOST`、`SUB_PORT`、`SUB_PATH`、`SUB_ROUTE`、`STATUS_ROUTE`、`STATUS_USER`、`STATUS_PASSWORD`、`DUCKDNS_DOMAIN`、`REFRESH_SCRIPT`。

- [ ] **Step 1: 创建 `tests/serve-sub-test.py`**

```python
#!/usr/bin/env python3
import base64
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SERVE_SCRIPT = ROOT_DIR / "serve-sub.py"


def fail(message):
    print(f"FAIL: {message}", file=sys.stderr)
    sys.exit(1)


def assert_contains(haystack, needle, message):
    if needle not in haystack:
        fail(f"{message}: expected to find {needle!r} in {haystack!r}")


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


def request(url, method="GET", auth=None):
    req = urllib.request.Request(url, method=method)
    if auth:
        token = base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode()
        req.add_header("Authorization", f"Basic {token}")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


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
    "STATUS_USER": "dashuaibi",
    "STATUS_PASSWORD": "shuabi666",
    "DUCKDNS_DOMAIN": "huoquzuixinmima.duckdns.org",
}


def test_status_requires_auth():
    fixture_dir, refresh_script = make_fixture_dir()
    env = dict(DEFAULT_ENV, REFRESH_SCRIPT=str(refresh_script))
    server = Server(fixture_dir, env)
    try:
        status, _ = request(server.url("/status-secret"))
        assert_equal(status, 401, "status route without auth")
    finally:
        server.close()


def test_status_shows_duckdns_link_with_auth():
    fixture_dir, refresh_script = make_fixture_dir()
    env = dict(DEFAULT_ENV, REFRESH_SCRIPT=str(refresh_script))
    server = Server(fixture_dir, env)
    try:
        status, body = request(
            server.url("/status-secret"), auth=("dashuaibi", "shuabi666")
        )
        assert_equal(status, 200, "status route with auth")
        assert_contains(
            body,
            "http://huoquzuixinmima.duckdns.org",
            "status page shows duckdns link",
        )
    finally:
        server.close()


def test_refresh_runs_script_and_shows_result():
    fixture_dir, refresh_script = make_fixture_dir()
    env = dict(DEFAULT_ENV, REFRESH_SCRIPT=str(refresh_script))
    server = Server(fixture_dir, env)
    try:
        status, body = request(
            server.url("/status-secret"),
            method="POST",
            auth=("dashuaibi", "shuabi666"),
        )
        assert_equal(status, 200, "refresh POST")
        assert_contains(body, "refresh ok", "refresh output shown")
        assert_contains(body, "198.51.100.42", "status page shows updated ip")
    finally:
        server.close()


def test_yaml_route_still_works_without_auth():
    fixture_dir, refresh_script = make_fixture_dir()
    env = dict(DEFAULT_ENV, REFRESH_SCRIPT=str(refresh_script))
    server = Server(fixture_dir, env)
    try:
        status, body = request(server.url("/sub-secret.yaml"))
        assert_equal(status, 200, "yaml route unaffected")
        assert_contains(body, "203.0.113.9", "yaml content served as before")
    finally:
        server.close()


test_status_requires_auth()
test_status_shows_duckdns_link_with_auth()
test_refresh_runs_script_and_shows_result()
test_yaml_route_still_works_without_auth()

print("serve-sub tests passed")
```

- [ ] **Step 2: 运行测试，确认全部通过**

Run: `python3 tests/serve-sub-test.py`
Expected: 最后一行输出 `serve-sub tests passed`，没有 `FAIL:`。如果 Task 2 的实现有问题，这一步会先暴露出来，回到 Task 2 修正后再重跑。

---

### Task 4: 更新 systemd unit 并上线验证

**Files:**
- Modify: `~/.config/systemd/user/clash-sub.service`

**Interfaces:**
- Consumes: Task 1/2/3 已经跑通的 `refresh-sub.sh` 和 `serve-sub.py`。
- Produces: 一个实际对公网生效的、可通过 DuckDNS 域名访问的状态页。

- [ ] **Step 1: 生成一个随机的 status 路径 token**

Run: `python3 -c "import secrets; print(secrets.token_hex(8))"`

记录输出（例如 `a1b2c3d4e5f6a7b8`），下一步里 `<TOKEN>` 用这个值替换。

- [ ] **Step 2: 编辑 `~/.config/systemd/user/clash-sub.service`**

把现有内容：

```ini
[Unit]
Description=Clash/Mihomo subscription HTTP server
After=network.target

[Service]
Type=simple
WorkingDirectory=/home/ubuntu/clash-sub
Environment=SUB_PATH=/home/ubuntu/clash-sub/sub.yaml
Environment=SUB_HOST=0.0.0.0
Environment=SUB_PORT=8080
Environment=SUB_ROUTE=/sub-e695dd42f31aa675b83f98af.yaml
Environment=SUB_CFA_PATH=/home/ubuntu/clash-sub/sub-cfa.yaml
Environment=SUB_CFA_ROUTE=/sub-cfa-e695dd42f31aa675b83f98af.yaml
ExecStart=/usr/bin/python3 /home/ubuntu/clash-sub/serve-sub.py
Restart=always
RestartSec=2
NoNewPrivileges=true

[Install]
WantedBy=default.target
```

改成（新增三行，`<TOKEN>` 替换成 Step 1 生成的值，域名替换成实际的 `huoquzuixinmima.duckdns.org`）：

```ini
[Unit]
Description=Clash/Mihomo subscription HTTP server
After=network.target

[Service]
Type=simple
WorkingDirectory=/home/ubuntu/clash-sub
Environment=SUB_PATH=/home/ubuntu/clash-sub/sub.yaml
Environment=SUB_HOST=0.0.0.0
Environment=SUB_PORT=8080
Environment=SUB_ROUTE=/sub-e695dd42f31aa675b83f98af.yaml
Environment=SUB_CFA_PATH=/home/ubuntu/clash-sub/sub-cfa.yaml
Environment=SUB_CFA_ROUTE=/sub-cfa-e695dd42f31aa675b83f98af.yaml
Environment=STATUS_ROUTE=/status-<TOKEN>
Environment=DUCKDNS_DOMAIN=huoquzuixinmima.duckdns.org
EnvironmentFile=/home/ubuntu/clash-sub/status-auth.env
ExecStart=/usr/bin/python3 /home/ubuntu/clash-sub/serve-sub.py
Restart=always
RestartSec=2
NoNewPrivileges=true

[Install]
WantedBy=default.target
```

- [ ] **Step 3: 重新加载并重启服务（会短暂中断现有订阅服务，需要用户确认再执行）**

Run:
```bash
systemctl --user daemon-reload
systemctl --user restart clash-sub.service
systemctl --user status clash-sub.service --no-pager
```
Expected: `Active: active (running)`，日志里没有 Python traceback。

- [ ] **Step 4: 用当前公网 IP 直连状态页验证完整链路**

先拿到当前公网 IP：`curl -fsS https://api.ipify.org`

然后用浏览器或 `curl` 访问（把 `<CURRENT_IP>` 和 `<TOKEN>` 换成实际值）：

```bash
curl -u dashuaibi:shuabi666 -i "http://<CURRENT_IP>:8080/status-<TOKEN>"
```

Expected: HTTP 200，响应体里能看到 `http://huoquzuixinmima.duckdns.org:8080/...` 格式的订阅链接。

再验证刷新功能：

```bash
curl -u dashuaibi:shuabi666 -i -X POST "http://<CURRENT_IP>:8080/status-<TOKEN>"
```

Expected: HTTP 200，响应体里出现 `refresh-sub.sh` 的输出（包含 `DuckDNS updated: ...` 或 `Already generated for ...`）。

- [ ] **Step 5: 验证 DuckDNS 域名生效**

Run: `dig +short huoquzuixinmima.duckdns.org`
Expected: 输出的 IP 和 `<CURRENT_IP>` 一致。再用域名直接访问一次状态页确认可达：

```bash
curl -u dashuaibi:shuabi666 -i "http://huoquzuixinmima.duckdns.org:8080/status-<TOKEN>"
```

Expected: HTTP 200，和 Step 4 内容一致。
