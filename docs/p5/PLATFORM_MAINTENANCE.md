# 平台修复后的受控维护与原目标接续

2026-12-01：用户要求修复“Agent 已修复公共基线能力，却仍需人工转述重启/继续”的流程缺口。原因是源码修改、当前 API 已加载版本和持久目标恢复之间没有可验证的交接；原目标因此合理保留平台阻塞，但例行维护缺少自主执行能力。

## 实现与边界

`PlatformMaintenance` 为正式研究的 standard 连续目标提供 `maintenance` 原生工具及 CLI，要求当前运行回合的真实 grant。工具只接受宿主注册的组件、幂等键与理由，不接受命令、任意测试路径、训练授权或预算。公共恢复 API 可按目标 revision 将已结束回合的既有平台阻塞纳入维护；不能恢复暂停/取消或检查范围目标。

维护请求把项目、对话、目标、来源回合、全部公共 Python 源码及测试摘要、组件注册表、固定测试配置和截止时间绑定为签名回执。只有注册组件路径内的未加载修改允许请求。固定 CPU 回归通过后，独立确定性进程等待原回合结束、模型与训练任务空闲，再通过进程身份检查和数据库写锁仅重载应用。保存候选源码归档和一致数据库备份，原生 OpenCode 进程及会话保持。维护本身不调用模型，不运行 GPU，不修改研究产物或训练预算。

应用启动缓存加载摘要；worker 从实际 API 核对候选摘要、应用 PID 和原生进程身份后签名完成。目标控制器核对当前目标/回合、签名、测试证明及当前加载版本，才解除维护等待并按原预算自动接续。等待阶段不消耗模型回合；真正续行仍计入原正式研究预算。暂停、取消、目标更换、超时、源码漂移或验证失败均阻止自动接续。重载结果未知仅核对回执，不盲目重启。

配置默认关闭。仅在经核对的开发部署私有 `pathoreason.local.json` 设置 `platform_maintenance_enabled: true`。公开 `config/platform-maintenance.json` 注册可维护组件及回归配置；新增组件须先审查路径和固定测试。维护框架、服务管理脚本及组件注册表的修改不允许借已有组件绕过审核，需要受控部署。初次接入需要空闲时部署应用并刷新原生 MCP；后续已注册组件维护不需人工中转。

## 接口与审计

- `maintenance` request/inspect；CLI `scripts/platform_maintenance.py` 使用同一当前回合协议。
- `POST /api/v2/conversations/{cid}/platform-maintenance`：revision、幂等键、组件和理由；只恢复实际平台阻塞。
- `GET /api/v2/conversations/{cid}/platform-maintenance/{id}`：对话作用域的安全状态。
- `GET /api/v2/platform-maintenance/runtime`：进程、开关、加载摘要和注册组件。
- 私有 `data/runtime/platform-maintenance/` 保存签名请求、事件、候选归档、CPU 测试日志、重载前数据库与进程证明；不入 Git。历史契约不改写，新快照见 `contracts/p5-platform-maintenance`。

失败保留原研究、消耗及证据；需要排查时检查维护日志和实际服务身份。启动失败保留交付维护标记，避免 watchdog 反复启动未知版本。回退公共源码后受控重载，不用旧数据库覆盖新证据。原生进程身份变更或完成证明对应另一应用进程时不会自动恢复。

## GPU pilot 公共修复来源

`training_gpu_pilot.py` 的混合 fit/evaluate 父计划支持由本次真实研究 Agent 首先修复；开发助手审查、补回归并纳入受控部署。子预实验仅含 fit、evaluation=development_only，父计划的完整评估矩阵及独立 holdout 保留；冻结只比较父计划的 fit 子集。此补丁不代表已批准预实验或正式训练。研究脚本和结果仍由原研究 Agent 生成。

## 验证记录

本机 20 项维护工程回归通过，包括真实隔离子 API 的进程重载、数据库备份、固定测试子进程及 HTTP 加载摘要核验；暂停/取消/目标更换、重复请求、伪造或变更回执、源码漂移、超时和未知重载结果均覆盖。它不等于目标基模已自主选用维护工具或完成科学实验。服务器回归、实际部署及原目标接续结果待目标环境验证，原始证据目录 `/data/bxn/PathoReason-dev/acceptance/platform-maintenance-20261201/`。
