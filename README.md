# PathoReason

PathoReason 以 Agent 对话驱动病理研究，以研究工作台追踪阶段、展示成果与来源。

- 执行操作台承载对话、任务推进、训练与稿件审核；固定导航、可折叠项目空间、主内容保持三列结构。
- 研究工作台展示当前成果、分析、稿件图件、实验与历史证据。
- 服务器以 OpenCode + 用户选择的基模运行，DeepSeek 为既有验收主线；Codex 开发验收在本机进行。

## 开发入口

| 需要做什么 | 从哪里开始 |
|---|---|
| 核对长期规则与环境边界 | [AGENTS.md](AGENTS.md)、[开发与能力验证规则](docs/DEVELOPMENT_PRINCIPLES.md) |
| 查找本次任务资料 | [开发任务文档索引](docs/DEVELOPMENT_INDEX.md) |
| 查看产品目标、阶段与验收范围 | [执行计划](EXECUTION_PLAN.md) |
| 修改界面或交互 | [设计规范](design.md) |
| 发布、维护或核对交付环境 | [交付运维](docs/p5/CLIENT_DELIVERY.md) |
| 追溯旧计划、设计与交接 | [历史索引](docs/history/README.md) |

服务器开发源码为 `/home/bxn/worktrees/PathoReason-dev`，开发数据为 `/data/bxn/PathoReason-dev`；稳定交付目录 `/home/bxn/projects/PathoReason` 独立维护。实际访问地址、服务版本与就绪状态从目标部署核对，不沿用历史端口或某次交接快照。

工程实现、原生集成、模型行为与科学审核分别记录。某项功能已实现或某次实验已完成，不代表真实科研端到端验收、独立科学审核或投稿授权通过。
