#!/usr/bin/env python3
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse


DEFAULT_OUT = Path("/home/ubuntu/clash-sub/sub-taiwan.yaml")


def yq(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def parse_vless_uri(uri: str) -> dict:
    parsed = urlparse(uri.strip())
    if parsed.scheme.lower() != "vless":
        raise ValueError(f"仅支持 vless:// 链接，收到: {parsed.scheme!r}")
    if not parsed.username or not parsed.hostname or not parsed.port:
        raise ValueError("vless:// 链接缺少 uuid、server 或 port")

    params = {k: v[0] for k, v in parse_qs(parsed.query, keep_blank_values=True).items()}
    name = unquote(parsed.fragment) if parsed.fragment else f"{parsed.hostname}:{parsed.port}"
    return {
        "name": name,
        "uuid": parsed.username,
        "server": parsed.hostname,
        "port": parsed.port,
        "params": params,
    }


def render_clash_yaml(node: dict) -> str:
    p = node["params"]
    name = node["name"]
    network = p.get("type", "tcp") or "tcp"
    security = p.get("security", "")
    sni = p.get("sni", "")
    fp = p.get("fp", "")
    flow = p.get("flow", "")
    pbk = p.get("pbk", "")
    sid = p.get("sid", "")
    pq = p.get("support-x25519mlkem768", "").lower() == "true"

    proxy_lines = [
        f"  - name: {yq(name)}",
        "    type: vless",
        f"    server: {yq(node['server'])}",
        f"    port: {node['port']}",
        f"    uuid: {yq(node['uuid'])}",
        "    udp: true",
        f"    tls: {'true' if security in ('tls', 'reality') else 'false'}",
    ]
    if sni:
        proxy_lines.append(f"    servername: {yq(sni)}")
    if fp:
        proxy_lines.append(f"    client-fingerprint: {fp}")
    if flow:
        proxy_lines.append(f"    flow: {flow}")
    proxy_lines.append(f"    network: {network}")

    if security == "reality":
        proxy_lines.append("    reality-opts:")
        if pbk:
            proxy_lines.append(f"      public-key: {yq(pbk)}")
        if sid:
            proxy_lines.append(f"      short-id: {yq(sid)}")
        if pq:
            proxy_lines.append("      support-x25519mlkem768: true")

    if network == "grpc" and p.get("serviceName"):
        proxy_lines.append("    grpc-opts:")
        proxy_lines.append(f"      grpc-service-name: {yq(p['serviceName'])}")
    elif network == "ws":
        proxy_lines.append("    ws-opts:")
        proxy_lines.append(f"      path: {yq(p.get('path', '/'))}")
        if p.get("host"):
            proxy_lines.append("      headers:")
            proxy_lines.append(f"        Host: {yq(p['host'])}")

    proxy_block = "\n".join(proxy_lines)
    return f"""mixed-port: 7890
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
{proxy_block}

proxy-groups:
  - name: 节点选择
    type: select
    proxies:
      - {yq(name)}
      - DIRECT

rules:
  - IP-CIDR,127.0.0.0/8,DIRECT,no-resolve
  - IP-CIDR,10.0.0.0/8,DIRECT,no-resolve
  - IP-CIDR,172.16.0.0/12,DIRECT,no-resolve
  - IP-CIDR,192.168.0.1/16,DIRECT,no-resolve
  - GEOIP,LAN,DIRECT,no-resolve
  - GEOIP,CN,DIRECT
  - MATCH,节点选择
"""


def main() -> int:
    if len(sys.argv) < 2 or len(sys.argv) > 3:
        print(f"用法: {sys.argv[0]} '<vless://...>' [输出文件路径]", file=sys.stderr)
        return 2

    uri = sys.argv[1]
    out_path = Path(sys.argv[2]) if len(sys.argv) == 3 else DEFAULT_OUT

    node = parse_vless_uri(uri)
    content = render_clash_yaml(node)

    out_path.write_text(content, encoding="utf-8")
    os.chmod(out_path, 0o600)
    print(f"已生成: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
