#!/usr/bin/env bash
set -Eeuo pipefail

SERVER="${1:-${SUB_SERVER:-127.0.0.1}}"
OUT="${2:-/home/ubuntu/clash-sub/sub-cfa.yaml}"

SB_DIR="${SB_DIR:-/opt/sing-box}"

# shellcheck disable=SC1091
source "$SB_DIR/env.conf"
# shellcheck disable=SC1091
source "$SB_DIR/creds.env"
# shellcheck disable=SC1091
source "$SB_DIR/ports.env"

yq() {
  local s="${1:-}"
  s="${s//\\/\\\\}"
  s="${s//\"/\\\"}"
  printf '"%s"' "$s"
}

proxy_names=(
  "最快但易被墙 - SS"
  "兼容稳定 - VMess WS"
  "WARP出口 - SS"
  "WARP出口 - VMess WS"
)

write_group_names() {
  for name in "${proxy_names[@]}"; do
    printf '      - %s\n' "$(yq "$name")"
  done
}

umask 077
{
cat <<YAML
mixed-port: 7890
allow-lan: false
mode: rule
log-level: info
ipv6: true

dns:
  enable: true
  listen: 0.0.0.0:1053
  enhanced-mode: fake-ip
  fake-ip-range: 198.18.0.1/16
  default-nameserver:
    - 223.5.5.5
    - 119.29.29.29
  nameserver:
    - 223.5.5.5
    - 119.29.29.29
  fallback:
    - https://1.1.1.1/dns-query
    - https://8.8.8.8/dns-query
  fallback-filter:
    geoip: true
    geoip-code: CN

proxies:
  - name: $(yq "最快但易被墙 - SS")
    type: ss
    server: $(yq "$SERVER")
    port: $PORT_SS
    cipher: aes-256-gcm
    password: $(yq "$SS_PWD")
    udp: true

  - name: $(yq "兼容稳定 - VMess WS")
    type: vmess
    server: $(yq "$SERVER")
    port: $PORT_VMESS_WS
    uuid: $(yq "$UUID")
    alterId: 0
    cipher: auto
    udp: true
    tls: false
    network: ws
    ws-opts:
      path: $(yq "$VMESS_WS_PATH")

  - name: $(yq "WARP出口 - SS")
    type: ss
    server: $(yq "$SERVER")
    port: $PORT_SS_W
    cipher: aes-256-gcm
    password: $(yq "$SS_PWD")
    udp: true

  - name: $(yq "WARP出口 - VMess WS")
    type: vmess
    server: $(yq "$SERVER")
    port: $PORT_VMESS_WS_W
    uuid: $(yq "$UUID")
    alterId: 0
    cipher: auto
    udp: true
    tls: false
    network: ws
    ws-opts:
      path: $(yq "$VMESS_WS_PATH")

proxy-groups:
  - name: 节点选择
    type: select
    proxies:
      - 自动选择
      - DIRECT
YAML
write_group_names
cat <<YAML

  - name: 自动选择
    type: url-test
    url: http://www.gstatic.com/generate_204
    interval: 300
    tolerance: 50
    proxies:
YAML
write_group_names
cat <<YAML

rules:
  - IP-CIDR,127.0.0.0/8,DIRECT,no-resolve
  - IP-CIDR,10.0.0.0/8,DIRECT,no-resolve
  - IP-CIDR,172.16.0.0/12,DIRECT,no-resolve
  - IP-CIDR,192.168.0.0/16,DIRECT,no-resolve
  - GEOIP,LAN,DIRECT,no-resolve
  - GEOIP,CN,DIRECT
  - MATCH,节点选择
YAML
} > "$OUT"

chmod 600 "$OUT"
printf '%s\n' "$OUT"
