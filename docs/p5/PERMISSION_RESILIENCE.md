# 网页搜索审批故障与恢复（2026-11-13）

版本 `0.6.46-p5-permission-resilience`。范围为原生工具兼容、审批接口、错误展示和已有回合核对；不改研究材料、训练授权或额度。修复在开发环境验证，再以独立提交发布到交付分支，不包含开发分支尚未交付的配图功能。

## 原始故障与责任层

交付项目 `prj_aac5464d870c40bb85acccf4c069a754` 在基线准备阶段停于 `turn_85172368f1a34be597ed913a1eaddc21`，尚无登记训练。北京时间 11 月 13 日 08:58:16，OpenCode 1.18.33 的 `websearch` 以合法的最小参数 `query`、`numResults` 申请权限，直接将未提供的 `livecrawl`、`type`、`contextMaxCharacters` 放入审批元数据。`GET /permission` 对 undefined 的 JSON 编码失败，返回 400：`Expected JSON value, got undefined at [0]["metadata"]["livecrawl"]`。

平台 `formal.pending` 未捕获该错误，返回纯文本 500；前端直接调用 `response.json()`，产生 `Unexpected token 'I', "Internal S"...`。批准接口也先读取该失败列表，导致审批无法正常完成。引擎健康检查及消息/状态查询仍成功，会话保持 busy，模型没有收到工具失败结果。

此前约 14.6 小时的 `find` 工具时长主要是等待用户审批，11 月 13 日 08:57:18 批准后立即完成。模型曾误读 `/data/.../skills`，但随后自行找到 `/home/bxn/projects/PathoReason/skills`；这不是最终阻塞原因。目标 8/8 回合属于独立的后续接续限制。

## 公共层实现

- `plugins/websearch-permission.mjs` 在原生 `tool.execute.before` 钩子中，仅为未提供的四项可选参数补齐已声明默认值：8、fallback、auto、10000。保留显式参数及 ask/allow/deny 规则。属于当前 OpenCode 版本的部署内兼容层，不修改共享引擎二进制，不依赖模型自行补参数。
- `native_config()` 注册部署自身的插件文件。启动移除会禁止该钩子的 `--pure`，同时设置 `OPENCODE_DISABLE_DEFAULT_PLUGINS=true`，保留独立 XDG、禁用项目配置及外部 Skill 扫描。发布核对原生 `/config` 的插件列表仅包含本地兼容文件。
- 原生权限读取失败或结构不合法时抛出安全的 `runtime_permissions_unavailable`，API 返回结构化 503，不暴露原生错误正文或凭据。
- 前端支持 JSON、纯文本和 HTML 错误响应，使用明确错误文案；审批轮询串行执行，失败从 5 秒退避至最多 30 秒，成功清除过期错误。
- 正式回合在引擎 busy 时每 5 秒检查审批通道。连续三次失败后记为 `recovery_required`，目标标为 blocked，停止此观察器与自动接续；不自动批准、终止或重放原生动作。已有“核对并恢复”重新观察同一原生消息，正常中断仍可用。用户暂停/取消不会被恢复逻辑覆盖。

## 验证

- 全量工程回归：**680 passed / 3 skipped**，日志 `/data/bxn/PathoReason-dev/acceptance/permission-regression-20261113.log`。新增覆盖结构化 503、不泄露原始错误、连续故障/瞬时故障、同回合恢复不重发、停止保留暂停及额度。
- 原生插件单元检查 2 项通过；TypeScript/Vite 构建通过。
- 隔离真实 OpenCode + 本地模拟模型：旧配置重现 400；修复配置返回 200，拒绝结束等待，批准后真实公开软件查询成功（5173 字符）并完成回合。结果 `/data/bxn/PathoReason-dev/acceptance/permission-wire-20261113-4/`。无付费模型调用，独立于研究项目。
- 浏览器 1440/390/320 三宽度：纯文本 500 不再产生 SyntaxError、错误退避、恢复后审批可见且旧错误消失、批准一次、结构化 503、无页面异常及横向溢出。截图和回执在 `acceptance/permission-release-20261113/`。
- Dev 在线 OpenCode + 百炼 DeepSeek V4 Pro / none：独立合成项目 `prj_1544f6bd0e9e41f99a998c4256f29247`，新建预算 2 回合 / 180 Agent 秒 / 240 秒单回合墙钟；实际 **1 回合 / 6.889145 Agent 秒 / 12.785145 墙钟秒**。模型自行调用网页搜索，经测试操作者仅批准本次公开软件查询，正常返回链接并完成。`live-model.json` 保存回执。无研究文件修改或训练。

保留前期失败：首次专项测试未隔离应用锁；首次原生测试因 `--pure` 未加载插件；第二次隔离环境依赖初始化超时，随后复制既有版本锁定 SDK 缓存；第三次测试错误地要求拒绝后必须有最终模型回答（原生拒绝直接结束工具回合），修正断言后第四次通过。这些失败不计入通过证据。Dev 原应用由手工启动且服务记录过期；核对 cwd、命令及无活动回合后正常 SIGTERM，再通过标准服务脚本接管。

## 发布与恢复边界

按 [交付运维](CLIENT_DELIVERY.md) 保全原生及业务数据库、研究文件和静态资源，使用正常中断接口停止故障回合，核对无其他未决执行，再维护发布。不得直接写账本清除 running，不得用旧备份覆盖现有数据库，不得将本次维护记为研究 Agent 自主完成。

原胃癌项目的目标额度 8/8、项目额度和原生授权保持。发布后保留停止状态；新的研究接续须由用户在原范围和足够额度内发起。此次验证证明审批链路及恢复机制，不代表胃癌实验或科学验收完成。正式版发布回执及逐表/研究文件保全证据置于 `/data/bxn/PathoReason/acceptance/permission-release-20261113/`。

回退使用发布前源代码和前端包，恢复原启动方式后重载空闲引擎；数据库保留当前版本。插件为当前引擎兼容补丁，升级 OpenCode 时需重新跑原生最小参数、批准和拒绝验证后决定是否移除。
