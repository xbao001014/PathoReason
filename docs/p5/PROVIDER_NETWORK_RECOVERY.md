# 模型接口网络故障与进程内 DNS 恢复

2026-12-08，开发版本 `0.6.97-p5-provider-network`。

## 失败与根因

开发环境两个项目在 18:27–18:30（香港时间）的三个回合均以 `runtime_retry_blocked` 结束。原生 OpenCode 日志对应记录为 `Cannot connect to API: Unable to connect`，请求未取得 HTTP 响应。重新保存连接后仍复现。

只读网络检查确认系统解析返回 `EAI_AGAIN`：本地 stub 指向系统 resolved；路由器 DNS 超时，Tailscale DNS 返回 SERVFAIL。统一 API 平台与官方 DeepSeek 域名均受影响。直接查询可达的备用解析器成功，HTTPS DNS 查询亦成功。此证据支持 DNS 故障，不能把该故障解释成账户余额或并发上限。

## 修复

私有部署配置可显式设置 `native_dns_fallback_servers`，默认空列表。启用后仅在 OpenCode 的独立 Linux 用户、挂载命名空间内绑定只读 resolver 文件，保留系统解析器和搜索域在前，再添加备用解析器；总数限制为三项。使用有界的 DNS 重试，保留正常系统解析和内部域名路径。

启动器保留原 UID/GID；完成绑定后清除有效、允许、继承及 ambient capabilities，再 exec 原生引擎。引擎及其子进程获得备用解析，主机 resolver 文件、网络命名空间及稳定环境保持原状态。无额外代理、固定模型 IP 或 TLS 校验绕过。宿主 DNS 仍需网络运维恢复，其他主机进程不会自动获得该备用路径。

无 namespace 能力的环境拒绝启用，不尝试写系统 DNS 文件。关闭此配置并在任务空闲时重启引擎即可回退；研究数据库、旧失败、消耗与冻结配置继续保留。

公共错误分类新增域名解析失败和接口连接失败。原生回合及 retry 状态会保存具体安全代码，界面和目标控制使用相应说明，失败仍只停止一次，不保存原始 Key、请求正文或供应商敏感错误。旧回合的 `runtime_retry_blocked` 不根据当前诊断改写。

## 验证

- 113 项服务侧检查通过，覆盖 resolver 配置验证、命名空间拒绝、DNS 顺序、用户身份、错误分类与脱敏、单次停止、既有提供商与项目路由。
- 实际服务器验证进程 UID/GID 保持 1001，四类 capability 均为零；备用域名解析成功，主机 resolver 字节不变。
- 实际 OpenCode 在隔离目录和独立 namespace 中通过 HTTPS 查询当前统一 API 平台的模型目录，HTTP 200，当前模型存在；保留 TLS 校验，未发送模型生成请求。
- 前端 TypeScript/Vite 构建通过。现有错误展示布局沿用，仅增加两类故障文案。

首次隔离探针因新 XDG 目录初始化及配置加载超时未完成；保留失败目录。复用部署已有依赖目录、通过隔离空会话触发插件初始化后完成原生网络验证。探针没有研究提示词或成果，未启动研究、训练、生图或额外付费推理。

证据位于开发数据目录 `acceptance/provider-network-20261208`，包含 namespace 身份与权限回执、原生模型目录查询、pytest、构建及最终发布保全记录。
