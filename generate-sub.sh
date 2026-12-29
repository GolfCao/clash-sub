#!/usr/bin/env bash
set -Eeuo pipefail

SERVER="${1:-${SUB_SERVER:-127.0.0.1}}"
OUT="${2:-/home/ubuntu/clash-sub/sub.yaml}"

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
  "稳一点 - VLESS Reality"
  "稳一点 - VLESS gRPC Reality"
  "伪装强 - Trojan Reality"
  "UDP快 - Hysteria2"
  "兼容老客户端 - VMess WS"
  "UDP快+混淆 - Hysteria2 Obfs"
  "快但易被墙 - SS2022"
  "最快但易被墙 - SS"
  "新协议低延迟 - TUIC v5"
  "新协议备用 - AnyTLS"
  "WARP出口 - VLESS Reality"
  "WARP出口 - VLESS gRPC"
  "WARP出口 - Trojan Reality"
  "WARP出口 - Hysteria2"
  "WARP出口 - VMess WS"
  "WARP出口 - Hysteria2 Obfs"
  "WARP出口 - SS2022"
  "WARP出口 - SS"
  "WARP出口 - TUIC v5"
  "WARP出口 - AnyTLS"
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
    - https://dns.alidns.com/dns-query
    - https://doh.pub/dns-query
  fallback:
    - https://1.1.1.1/dns-query
    - https://8.8.8.8/dns-query
  fallback-filter:
    geoip: true
    geoip-code: CN

proxies:
  - name: $(yq "稳一点 - VLESS Reality")
    type: vless
    server: $(yq "$SERVER")
    port: $PORT_VLESSR
    uuid: $(yq "$UUID")
    udp: true
    tls: true
    servername: $(yq "$RS_VR")
    client-fingerprint: chrome
    flow: xtls-rprx-vision
    network: tcp
    reality-opts:
      public-key: $(yq "$REALITY_PUB")
      short-id: $(yq "$REALITY_SID")

  - name: $(yq "稳一点 - VLESS gRPC Reality")
    type: vless
    server: $(yq "$SERVER")
    port: $PORT_VLESS_GRPCR
    uuid: $(yq "$UUID")
    udp: true
    tls: true
    servername: $(yq "$RS_GR")
    client-fingerprint: chrome
    network: grpc
    reality-opts:
      public-key: $(yq "$REALITY_PUB")
      short-id: $(yq "$REALITY_SID")
    grpc-opts:
      grpc-service-name: $(yq "$GRPC_SERVICE")

  - name: $(yq "伪装强 - Trojan Reality")
    type: trojan
    server: $(yq "$SERVER")
    port: $PORT_TROJANR
    password: $(yq "$UUID")
    udp: true
    sni: $(yq "$RS_TR")
    client-fingerprint: chrome
    network: tcp
    reality-opts:
      public-key: $(yq "$REALITY_PUB")
      short-id: $(yq "$REALITY_SID")

  - name: $(yq "UDP快 - Hysteria2")
    type: hysteria2
    server: $(yq "$SERVER")
    port: $PORT_HY2
    password: $(yq "$HY2_PWD")
    sni: $(yq "$REALITY_SERVER")
    skip-cert-verify: true

  - name: $(yq "兼容老客户端 - VMess WS")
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

  - name: $(yq "UDP快+混淆 - Hysteria2 Obfs")
    type: hysteria2
    server: $(yq "$SERVER")
    port: $PORT_HY2_OBFS
    password: $(yq "$HY2_PWD2")
    sni: $(yq "$REALITY_SERVER")
    skip-cert-verify: true
    alpn:
      - h3
    obfs: salamander
    obfs-password: $(yq "$HY2_OBFS_PWD")

  - name: $(yq "快但易被墙 - SS2022")
    type: ss
    server: $(yq "$SERVER")
    port: $PORT_SS2022
    cipher: 2022-blake3-aes-256-gcm
    password: $(yq "$SS2022_KEY")
    udp: true

  - name: $(yq "最快但易被墙 - SS")
    type: ss
    server: $(yq "$SERVER")
    port: $PORT_SS
    cipher: aes-256-gcm
    password: $(yq "$SS_PWD")
    udp: true

  - name: $(yq "新协议低延迟 - TUIC v5")
    type: tuic
    server: $(yq "$SERVER")
    port: $PORT_TUIC
    uuid: $(yq "$TUIC_UUID")
    password: $(yq "$TUIC_PWD")
    sni: $(yq "$REALITY_SERVER")
    alpn:
      - h3
    skip-cert-verify: true
    udp-relay-mode: native
    congestion-controller: bbr

  - name: $(yq "新协议备用 - AnyTLS")
    type: anytls
    server: $(yq "$SERVER")
    port: $PORT_ANYTLS
    password: $(yq "$ANYTLS_PWD")
    client-fingerprint: chrome
    udp: true
    sni: $(yq "$REALITY_SERVER")
    skip-cert-verify: true

  - name: $(yq "WARP出口 - VLESS Reality")
    type: vless
    server: $(yq "$SERVER")
    port: $PORT_VLESSR_W
    uuid: $(yq "$UUID")
    udp: true
    tls: true
    servername: $(yq "$RS_VRW")
    client-fingerprint: chrome
    flow: xtls-rprx-vision
    network: tcp
    reality-opts:
      public-key: $(yq "$REALITY_PUB")
      short-id: $(yq "$REALITY_SID")

  - name: $(yq "WARP出口 - VLESS gRPC")
    type: vless
    server: $(yq "$SERVER")
    port: $PORT_VLESS_GRPCR_W
    uuid: $(yq "$UUID")
    udp: true
    tls: true
    servername: $(yq "$RS_GRW")
    client-fingerprint: chrome
    network: grpc
    reality-opts:
      public-key: $(yq "$REALITY_PUB")
      short-id: $(yq "$REALITY_SID")
    grpc-opts:
      grpc-service-name: $(yq "$GRPC_SERVICE")

  - name: $(yq "WARP出口 - Trojan Reality")
    type: trojan
    server: $(yq "$SERVER")
    port: $PORT_TROJANR_W
    password: $(yq "$UUID")
    udp: true
    sni: $(yq "$RS_TRW")
    client-fingerprint: chrome
    network: tcp
    reality-opts:
      public-key: $(yq "$REALITY_PUB")
      short-id: $(yq "$REALITY_SID")

  - name: $(yq "WARP出口 - Hysteria2")
    type: hysteria2
    server: $(yq "$SERVER")
    port: $PORT_HY2_W
    password: $(yq "$HY2_PWD")
    sni: $(yq "$REALITY_SERVER")
    skip-cert-verify: true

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

  - name: $(yq "WARP出口 - Hysteria2 Obfs")
    type: hysteria2
    server: $(yq "$SERVER")
    port: $PORT_HY2_OBFS_W
    password: $(yq "$HY2_PWD2")
    sni: $(yq "$REALITY_SERVER")
    skip-cert-verify: true
    alpn:
      - h3
    obfs: salamander
    obfs-password: $(yq "$HY2_OBFS_PWD")

  - name: $(yq "WARP出口 - SS2022")
    type: ss
    server: $(yq "$SERVER")
    port: $PORT_SS2022_W
    cipher: 2022-blake3-aes-256-gcm
    password: $(yq "$SS2022_KEY")
    udp: true

  - name: $(yq "WARP出口 - SS")
    type: ss
    server: $(yq "$SERVER")
    port: $PORT_SS_W
    cipher: aes-256-gcm
    password: $(yq "$SS_PWD")
    udp: true

  - name: $(yq "WARP出口 - TUIC v5")
    type: tuic
    server: $(yq "$SERVER")
    port: $PORT_TUIC_W
    uuid: $(yq "$TUIC_UUID")
    password: $(yq "$TUIC_PWD")
    sni: $(yq "$REALITY_SERVER")
    alpn:
      - h3
    skip-cert-verify: true
    udp-relay-mode: native
    congestion-controller: bbr

  - name: $(yq "WARP出口 - AnyTLS")
    type: anytls
    server: $(yq "$SERVER")
    port: $PORT_ANYTLS_W
    password: $(yq "$ANYTLS_PWD")
    client-fingerprint: chrome
    udp: true
    sni: $(yq "$REALITY_SERVER")
    skip-cert-verify: true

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
