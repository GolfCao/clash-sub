# 固定域名订阅入口 + 手动刷新状态页

## 背景与问题

`clash-sub` 目前通过 `serve-sub.py`（systemd 用户服务）在公网 IP 的固定端口下，以带随机 token 的路径（例如 `/sub-e695dd42f31aa675b83f98af.yaml`）提供 Clash 订阅文件。`refresh-sub.sh` 负责检测当前公网 IP，在 IP 变化时调用 `generate-sub.sh` / `generate-cfa-sub.sh` 重新生成订阅内容。

问题：这台机器的公网 IP 会变化（无 Elastic/固定 IP）。目前必须 SSH 登录后手动运行 `refresh-sub.sh` 才能知道"最新订阅地址是什么"。用户希望能"直接访问一个网站"就拿到最新的订阅地址，而不必每次 SSH。

核心矛盾：如果这个"网站"本身架设在同一台会变 IP 的机器上，且只能通过 IP 访问，那么 IP 一变，用户就无法访问这个网站去查询"新的 IP/URL 是什么"（先有鸡还是先有蛋）。

## 方案：DuckDNS 固定域名 + 手动刷新状态页

采用 DuckDNS 免费动态域名服务，给这台机器绑定一个永久不变的域名（如 `cgfclash.duckdns.org`）。`refresh-sub.sh` 在检测/生成订阅时，顺带把 DuckDNS 的 DNS 记录同步为当前 IP。用户只需要收藏这个固定域名拼出来的订阅链接，正常情况下永远有效。

**明确不做自动定时刷新**（用户已确认接受这个取舍）：不引入 systemd timer/cron。IP 变化后，DNS 记录会短暂过时，此时用户需要：

1. 通过其他途径查到机器当前的公网 IP（例如云平台控制台）。
2. 用这个新 IP 直接访问状态页 `http://<当前IP>:8080<STATUS_ROUTE>`（域名此时还没同步，无法通过域名访问）。
3. 在状态页点击"刷新"，触发 `refresh-sub.sh`：重新探测 IP → 按需重新生成订阅内容 → 同步 DuckDNS 记录。
4. 刷新完成后，域名指向新 IP，之前收藏的域名订阅链接自动恢复可用。

### 为什么不做成完全自动

用户明确选择"手动刷新即可，不需要一直自动刷新"，权衡是：省去定时任务的运维/资源开销，代价是 IP 变化后需要一次人工介入。

## 安全模型

现状（本方案不改变）：`sub.yaml` / `sub-cfa.yaml` 仅靠 URL 路径中的随机 token 做访问控制，没有密码，这是 Clash 订阅链接的通用做法（客户端普遍不支持带认证的订阅拉取）。

新增的状态页/刷新接口风险更高：它不仅"读"（暴露订阅链接），还能"写"（触发探测 IP、调用 DuckDNS API 修改 DNS 记录）。因此状态页额外加一层 **HTTP Basic Auth**，在随机路径之上再加用户名密码校验：

- 随机路径 + Basic Auth 双重保护。
- Basic Auth 密码在纯 HTTP（无 TLS）下是明文传输的，存在同网络链路被抓包的理论风险，这与现有订阅文件本身也是明文传输属于同一量级的已知局限，本方案不引入 TLS（超出范围，后续如需要可单独立项）。

## 组件改动

### 1. 新增凭据文件（均 `chmod 600`，与 `/opt/sing-box/creds.env` 同等对待）

- `duckdns.env`：
  ```
  DUCKDNS_SUBDOMAIN=<用户在 duckdns.org 申请的子域名前缀>
  DUCKDNS_TOKEN=<duckdns token>
  ```
  文件不存在时，DuckDNS 同步功能自动跳过（不影响现有行为和现有测试）。

- `status-auth.env`：
  ```
  STATUS_USER=<自定义用户名>
  STATUS_PASSWORD=<自定义密码>
  ```

### 2. `refresh-sub.sh`

新增 `duckdns_update()`：

- 若 `$SCRIPT_DIR/duckdns.env` 存在则 source 之；否则跳过 DuckDNS 同步，打印提示。
- 调用 `https://www.duckdns.org/update?domains=$DUCKDNS_SUBDOMAIN&token=$DUCKDNS_TOKEN&ip=<ip>`。
- 失败仅打印警告到 stderr，不影响脚本整体退出码（订阅文件本身的生成/校验优先级更高）。
- 在 `main()` 的两条分支（"IP 未变，直接沿用"和"IP 变化，重新生成"）末尾都调用，确保 DNS 记录始终和当前生效的 IP 对齐。
- `print_urls` 增加一行基于 `DUCKDNS_DOMAIN`（由 `DUCKDNS_SUBDOMAIN` 拼出）的订阅地址展示，方便直接在终端里也能看到固定域名版链接。

### 3. `serve-sub.py`

新增环境变量：

- `STATUS_ROUTE`：状态页路径（含随机 token，如 `/status-<token>`）。未设置则整个状态页功能不开启，其余行为与现状完全一致。
- `STATUS_USER` / `STATUS_PASSWORD`：Basic Auth 凭据，通过 systemd `EnvironmentFile=` 注入。
- `DUCKDNS_DOMAIN`：展示用的完整域名（如 `cgfclash.duckdns.org`）。
- `REFRESH_SCRIPT`：默认 `$SCRIPT_DIR/refresh-sub.sh`。

行为：

- 所有对 `STATUS_ROUTE` 的请求先做 Basic Auth 校验（用 `hmac.compare_digest` 防时序攻击），未授权返回 `401` + `WWW-Authenticate` 头。
- `GET STATUS_ROUTE`：渲染一个极简 HTML 页面，内容包括：
  - 当前 `sub.yaml` 中记录的公网 IP（从 `server:` 字段解析）。
  - 基于 `DUCKDNS_DOMAIN` + 现有 `SUB_ROUTE` / `SUB_CFA_ROUTE` / `SUB_PORT` 拼出的完整订阅链接（可点击/可复制）。
  - 一个 `<form method="POST">` 的"刷新"按钮。
- `POST STATUS_ROUTE`：加锁（`threading.Lock`，避免并发刷新互相干扰）后，用 `subprocess.run` 同步执行 `REFRESH_SCRIPT`（设超时，如 20s），把 stdout/stderr 结果连同刷新后的最新信息一起渲染到返回页面。

### 4. systemd unit（`~/.config/systemd/user/clash-sub.service`）

新增：

```
Environment=STATUS_ROUTE=/status-<token>
Environment=DUCKDNS_DOMAIN=<subdomain>.duckdns.org
EnvironmentFile=/home/ubuntu/clash-sub/status-auth.env
```

`duckdns.env` 不需要出现在 systemd unit 里——它只被 `refresh-sub.sh` 自己 source，无论是被状态页的 `POST` 触发（子进程继承 python 进程环境后再自行 source 文件）还是像现在一样被人工 SSH 直接运行，行为一致。

## 测试

延续现有"纯脚本、无第三方测试框架、用环境变量/夹具目录做依赖注入"的风格：

- `tests/refresh-sub-test.sh` 新增用例：
  - `duckdns.env` 存在时，stub 的 `curl` 记录到对 DuckDNS update API 的调用，参数（subdomain/token/ip）正确。
  - `duckdns.env` 不存在时，完全不发起该调用，且原有测试断言（`assert_not_exists "$dir/calls"` 等）不受影响。
- 新增 `tests/serve-sub-test.py`（纯 stdlib：`http.server` / `urllib.request` / `threading`）：
  - 在临时目录+随机端口起测试服务器，`REFRESH_SCRIPT` 指向一个假脚本（写入固定输出、更新 fixture 的 `sub.yaml`）。
  - 断言：无 Basic Auth 访问状态页返回 `401`；带正确 Basic Auth 的 `GET` 返回 `200` 且包含基于 `DUCKDNS_DOMAIN` 拼出的链接；`POST` 触发刷新后返回内容包含刷新脚本的输出与更新后的 IP。

## 上线步骤（人工操作）

1. 用户在 duckdns.org 注册并申请子域名，获取 token（浏览器手动完成，本方案不涉及自动化登录）。
2. 创建 `duckdns.env`、`status-auth.env` 并 `chmod 600`（内容由用户提供或用户自行填写）。
3. 应用代码改动（`refresh-sub.sh`、`serve-sub.py`）并跑测试。
4. 更新 systemd unit，`systemctl --user daemon-reload && systemctl --user restart clash-sub.service`。
5. 用当前公网 IP 直连状态页验证一遍完整链路：Basic Auth 弹窗 → 查看链接 → 点刷新 → 确认 `sub.yaml` 和 DuckDNS 记录都已更新 → 确认固定域名订阅链接可用。

## 范围之外（明确不做）

- 不引入 systemd timer / cron 做自动定时刷新。
- 不引入 TLS/HTTPS（现有系统本就是明文 HTTP，本方案不改变这一前提）。
- 不改变现有 `sub.yaml` / `sub-cfa.yaml` 路由的访问控制模型（仍是纯随机路径，无 Basic Auth）。
