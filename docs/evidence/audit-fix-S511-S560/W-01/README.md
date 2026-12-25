# W-01 / S-526：固定已校验 IP，关闭 DNS rebinding SSRF

- 结论：**已修**（定向/相关/全量回归通过；未动生产服务、NAS、版本或发布）。
- 改动：`kb-next/src/langbot/pkg/product/skill_install.py`、`kb-next/tests/product/test_skill_install.py`。

## 现象与根因

旧 `_download` 先用 `validate_public_https` 调 `socket.getaddrinfo` 校验域名为公网地址，随后把原域名交给 `httpx` 连接；`httpx`/连接层会再次解析，攻击者可让第二次解析回答 `127.0.0.1`/内网。重定向的每一跳同样是“校验一次、再解析一次”。另外，按 URL 访问字面 IP 时旧代码直接 `return url`，未留下可用于固定连接的解析结果。

## 修法

- 新增 `_validated_https_target`：**只解析一次**，校验所有地址均为公网，返回原 URL、域名、端口与这组已校验 IP；`validate_public_https` 保持原公开行为和返回值。
- `_download` 每一跳把实际连接 URL 的 host 改成该跳已验证 IP，保持原路径/query；显式设置 `Host: <原域名>`，并通过 `extensions={'sni_hostname': '<原域名>'}` 让 TLS SNI/证书主机名验证仍针对原域名，未关闭证书校验。
- 重定向：`urljoin` 基于原 URL；下一跳重新执行一次校验并固定到该跳自己的 IP；私网/非 HTTPS 目标仍返回 `redirect_blocked`（`details.reason` 保留）。
- 多地址：对校验通过的地址列表顺序回退连接失败（`ConnectError`/`ConnectTimeout`），**不会重新查 DNS**；中途读流失败不换地址、不重复下载。
- 未改：公网准入/端口/长度/重定向次数/大小/超时上限、许可/脚本校验、响应和元数据、外部依赖与服务边界。

## 复现与验证

- 先红（新增回归，旧实现）：`test-red.txt`，2 failed；失败事实：`下载重新解析域名并连到了 127.0.0.1`，重定向路径同样落到 127.0.0.1。
- 修复后新增 3 条回归：首次解析公网后改答回环仍连已校验 IP；重定向每跳固定该跳 IP；多地址回退只使用同一组已验证 IP 且不重查 DNS。同时断言 `Host`/`sni_hostname` 仍是原域名。
- 定向与相关：`cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_skill_install.py tests/product/test_skill_auto_install.py tests/product/test_skill_route_install_chain.py tests/product/test_skill_search_tool.py -q` → **52 passed**（`targeted-green.txt`）。
- Lint：`ruff check src/langbot/pkg/product/skill_install.py tests/product/test_skill_install.py` → **All checks passed**。
- 全量：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1188 passed + 103 passed，CHECK_RC=0**（`full-check.txt`；基线 1185+103，新增 3 条）。

## 边界

- 未对真实外部域名执行下载/安装，未改生产数据；验证采用内存 mock transport + DNS 重绑定序列。
- 已按 `kb-next/AGENTS.md` 写 `OPENING-CARD.md`；未改下一条 W-02 的内容。
- 下一步：W-02 / S-527（旧 zip 上传统一安全校验与安装元数据）。
