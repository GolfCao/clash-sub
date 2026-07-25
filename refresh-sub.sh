#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"

SUB_FILE="${SUB_FILE:-$SCRIPT_DIR/sub.yaml}"
SUB_CFA_FILE="${SUB_CFA_FILE:-$SCRIPT_DIR/sub-cfa.yaml}"
GEN_FULL_SCRIPT="${GEN_FULL_SCRIPT:-$SCRIPT_DIR/generate-sub.sh}"
GEN_CFA_SCRIPT="${GEN_CFA_SCRIPT:-$SCRIPT_DIR/generate-cfa-sub.sh}"
CLASH_SUB_SERVICE_FILE="${CLASH_SUB_SERVICE_FILE:-$HOME/.config/systemd/user/clash-sub.service}"

usage() {
  printf 'Usage: %s [public-ip]\n' "$(basename "$0")" >&2
}

is_ipv4() {
  local ip="$1"
  local a b c d octet

  [[ "$ip" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || return 1
  IFS=. read -r a b c d <<< "$ip"

  for octet in "$a" "$b" "$c" "$d"; do
    [[ "$octet" =~ ^[0-9]+$ ]] || return 1
    (( 10#$octet <= 255 )) || return 1
  done
}

detect_public_ip() {
  local endpoint ip
  local endpoints=(
    "https://api.ipify.org"
    "https://checkip.amazonaws.com"
    "https://ifconfig.me/ip"
  )

  for endpoint in "${endpoints[@]}"; do
    if ip="$(curl -fsSL --max-time 5 "$endpoint" 2>/dev/null | tr -d '[:space:]')" && is_ipv4 "$ip"; then
      printf '%s\n' "$ip"
      return 0
    fi
  done

  return 1
}

systemd_env_value() {
  local key="$1"
  local default="$2"
  local value=""

  if [[ -r "$CLASH_SUB_SERVICE_FILE" ]]; then
    value="$(
      awk -v key="$key" '
        /^[[:space:]]*Environment=/ {
          line = $0
          sub(/^[[:space:]]*Environment=/, "", line)
          n = split(line, fields, /[[:space:]]+/)
          for (i = 1; i <= n; i++) {
            gsub(/^"/, "", fields[i])
            gsub(/"$/, "", fields[i])
            if (index(fields[i], key "=") == 1) {
              print substr(fields[i], length(key) + 2)
              exit
            }
          }
        }
      ' "$CLASH_SUB_SERVICE_FILE"
    )"
  fi

  printf '%s\n' "${value:-$default}"
}

normalize_route() {
  local route="$1"
  if [[ "$route" == /* ]]; then
    printf '%s\n' "$route"
  else
    printf '/%s\n' "$route"
  fi
}

yaml_servers_match() {
  local file="$1"
  local expected_ip="$2"

  [[ -f "$file" ]] || return 1

  awk -v expected_ip="$expected_ip" '
    /^[[:space:]]*server:[[:space:]]*/ {
      value = $0
      sub(/^[[:space:]]*server:[[:space:]]*/, "", value)
      gsub(/^"/, "", value)
      gsub(/"$/, "", value)
      count++
      if (value != expected_ip) {
        exit 2
      }
    }
    END {
      if (count == 0) {
        exit 1
      }
    }
  ' "$file"
}

subscriptions_are_current() {
  local ip="$1"
  yaml_servers_match "$SUB_FILE" "$ip" && yaml_servers_match "$SUB_CFA_FILE" "$ip"
}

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

main() {
  local ip="${1:-}"

  if (( $# > 1 )); then
    usage
    exit 2
  fi

  if [[ -z "$ip" ]]; then
    if ! ip="$(detect_public_ip)"; then
      printf 'Could not detect public IP. Pass it manually: %s 1.2.3.4\n' "$0" >&2
      exit 1
    fi
  elif ! is_ipv4 "$ip"; then
    printf 'Invalid IPv4 address: %s\n' "$ip" >&2
    exit 2
  fi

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

main "$@"
