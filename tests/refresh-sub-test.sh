#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

assert_contains() {
  local haystack="$1"
  local needle="$2"
  [[ "$haystack" == *"$needle"* ]] || fail "expected output to contain: $needle"
}

assert_not_exists() {
  local path="$1"
  [[ ! -e "$path" ]] || fail "expected path not to exist: $path"
}

make_fixture() {
  local dir="$1"

  mkdir -p "$dir/bin"

  cat > "$dir/service" <<'UNIT'
[Service]
Environment=SUB_PATH=/tmp/sub.yaml
Environment=SUB_HOST=0.0.0.0
Environment=SUB_PORT=9999
Environment=SUB_ROUTE=/sub-secret.yaml
Environment=SUB_CFA_PATH=/tmp/sub-cfa.yaml
Environment=SUB_CFA_ROUTE=/sub-cfa-secret.yaml
UNIT

  cat > "$dir/bin/curl" <<'SH'
#!/usr/bin/env bash
root="$(dirname "$(dirname "$0")")"
url=""
for arg in "$@"; do
  case "$arg" in
    http*) url="$arg" ;;
  esac
done

case "$url" in
  https://api.cloudflare.com/client/v4/zones/*/dns_records\?*)
    printf '%s\n' "$*" >> "$root/cloudflare-calls"
    if [[ -f "$root/cf-record-id" ]]; then
      printf '{"success":true,"result":[{"id":"%s"}]}\n' "$(cat "$root/cf-record-id")"
    else
      printf '{"success":true,"result":[]}\n'
    fi
    exit 0
    ;;
  https://api.cloudflare.com/client/v4/zones/*/dns_records/* | https://api.cloudflare.com/client/v4/zones/*/dns_records)
    printf '%s\n' "$*" >> "$root/cloudflare-calls"
    printf '{"success":true}\n'
    exit 0
    ;;
esac
printf '203.0.113.9\n'
SH
  chmod +x "$dir/bin/curl"
}

run_refresh() {
  local dir="$1"
  PATH="$dir/bin:$PATH" \
    CLASH_SUB_SERVICE_FILE="$dir/service" \
    SUB_FILE="$dir/sub.yaml" \
    SUB_CFA_FILE="$dir/sub-cfa.yaml" \
    GEN_FULL_SCRIPT="$dir/generate-sub.sh" \
    GEN_CFA_SCRIPT="$dir/generate-cfa-sub.sh" \
    CLOUDFLARE_ENV_FILE="$dir/cloudflare.env" \
    "$ROOT_DIR/refresh-sub.sh"
}

test_prints_existing_urls_without_regenerating() {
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

  local output
  output="$(run_refresh "$dir")"

  assert_contains "$output" "Already generated for 203.0.113.9"
  assert_contains "$output" "http://203.0.113.9:9999/sub-secret.yaml"
  assert_contains "$output" "http://203.0.113.9:9999/sub-cfa-secret.yaml"
  assert_not_exists "$dir/calls"
}

test_regenerates_when_ip_changed_then_prints_urls() {
  local dir
  dir="$(mktemp -d)"
  make_fixture "$dir"

  cat > "$dir/sub.yaml" <<'YAML'
proxies:
  - name: old
    server: "198.51.100.10"
YAML
  cat > "$dir/sub-cfa.yaml" <<'YAML'
proxies:
  - name: old cfa
    server: "198.51.100.10"
YAML

  cat > "$dir/generate-sub.sh" <<'SH'
#!/usr/bin/env bash
set -Eeuo pipefail
printf 'full %s %s\n' "$1" "$2" >> "$(dirname "$0")/calls"
cat > "$2" <<YAML
proxies:
  - name: full
    server: "$1"
YAML
SH
  cat > "$dir/generate-cfa-sub.sh" <<'SH'
#!/usr/bin/env bash
set -Eeuo pipefail
printf 'cfa %s %s\n' "$1" "$2" >> "$(dirname "$0")/calls"
cat > "$2" <<YAML
proxies:
  - name: cfa
    server: "$1"
YAML
SH
  chmod +x "$dir/generate-sub.sh" "$dir/generate-cfa-sub.sh"

  local output
  output="$(run_refresh "$dir")"

  assert_contains "$output" "Generated subscriptions for 203.0.113.9"
  assert_contains "$output" "http://203.0.113.9:9999/sub-secret.yaml"
  assert_contains "$output" "http://203.0.113.9:9999/sub-cfa-secret.yaml"
  assert_contains "$(cat "$dir/calls")" "full 203.0.113.9 $dir/sub.yaml"
  assert_contains "$(cat "$dir/calls")" "cfa 203.0.113.9 $dir/sub-cfa.yaml"
  grep -q 'server: "203.0.113.9"' "$dir/sub.yaml" || fail "full subscription was not updated"
  grep -q 'server: "203.0.113.9"' "$dir/sub-cfa.yaml" || fail "cfa subscription was not updated"
}

test_prints_clear_error_when_ip_detection_fails() {
  local dir
  dir="$(mktemp -d)"
  make_fixture "$dir"

  cat > "$dir/bin/curl" <<'SH'
#!/usr/bin/env bash
exit 7
SH
  chmod +x "$dir/bin/curl"

  cat > "$dir/generate-sub.sh" <<'SH'
#!/usr/bin/env bash
exit 99
SH
  cat > "$dir/generate-cfa-sub.sh" <<'SH'
#!/usr/bin/env bash
exit 99
SH
  chmod +x "$dir/generate-sub.sh" "$dir/generate-cfa-sub.sh"

  local output status
  set +e
  output="$(run_refresh "$dir" 2>&1)"
  status=$?
  set -e

  [[ "$status" -ne 0 ]] || fail "expected refresh-sub.sh to fail"
  assert_contains "$output" "Could not detect public IP"
}

test_cloudflare_creates_record_when_none_exists() {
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

  cat > "$dir/cloudflare.env" <<'ENV'
CF_API_TOKEN=testtoken
CF_ZONE_ID=testzone
CF_RECORD_NAME=clash.634848121.xyz
ENV

  local output
  output="$(run_refresh "$dir")"

  assert_contains "$output" "Cloudflare DNS updated: clash.634848121.xyz -> 203.0.113.9"
  assert_contains "$output" "http://clash.634848121.xyz"
  assert_contains "$(cat "$dir/cloudflare-calls")" "zones/testzone/dns_records"
  assert_contains "$(cat "$dir/cloudflare-calls")" "Authorization: Bearer testtoken"
  assert_contains "$(cat "$dir/cloudflare-calls")" "clash.634848121.xyz"
  assert_contains "$(cat "$dir/cloudflare-calls")" "203.0.113.9"
  assert_not_contains_stub_patch "$dir"
}

assert_not_contains_stub_patch() {
  local dir="$1"
  [[ "$(cat "$dir/cloudflare-calls")" != *"-X PATCH"* ]] || fail "expected create (POST), not PATCH, when no record exists"
}

test_cloudflare_updates_existing_record() {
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

  cat > "$dir/cloudflare.env" <<'ENV'
CF_API_TOKEN=testtoken
CF_ZONE_ID=testzone
CF_RECORD_NAME=clash.634848121.xyz
ENV
  printf 'rec-123\n' > "$dir/cf-record-id"

  local output
  output="$(run_refresh "$dir")"

  assert_contains "$output" "Cloudflare DNS updated: clash.634848121.xyz -> 203.0.113.9"
  assert_contains "$(cat "$dir/cloudflare-calls")" "zones/testzone/dns_records/rec-123"
  assert_contains "$(cat "$dir/cloudflare-calls")" "-X PATCH"
}

test_cloudflare_skipped_when_not_configured() {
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

  assert_not_exists "$dir/cloudflare-calls"
}

test_prints_existing_urls_without_regenerating
test_regenerates_when_ip_changed_then_prints_urls
test_prints_clear_error_when_ip_detection_fails
test_cloudflare_creates_record_when_none_exists
test_cloudflare_updates_existing_record
test_cloudflare_skipped_when_not_configured

printf 'refresh-sub tests passed\n'
