# 开发任务文档索引

本页用于选择本次任务需要的资料。先读根 [AGENTS.md](../AGENTS.md) 与 [通用开发规则](DEVELOPMENT_PRINCIPLES.md)，再按任务读取相关专题章节；不默认读取整份历史交接或全部表格链接。

## 按任务查阅

| 任务 | 优先查阅 | 继续排查时按需读取 |
|---|---|---|
| 产品范围、阶段规划、能力边界 | [执行计划](../EXECUTION_PLAN.md) 中的阶段与进展索引 | [运行时规划修订](PLAN_REVISION_RUNTIME_20261030.md)、[P5 操作说明](p5/OPERATOR.md) |
| 前端布局、样式、交互 | [统一设计规范](../design.md) | [导航与滚动](p1/NAVIGATION_LAYOUT.md)、[视觉层级](p2/VISUAL_HIERARCHY.md)、[前端性能](p5/FRONTEND_PERFORMANCE.md)、[读取与缓存](p5/FRONTEND_READ_CACHE.md) |
| 项目空间、会话管理、命名 | [创建与查找体验](p5/PROJECT_SPACE_EXPERIENCE.md)、[北京时间证据](p5/TIME_EVIDENCE.md)、[项目生命周期](p5/PROJECT_LIFECYCLE.md)、[会话生命周期](p5/CONVERSATIONS.md) | [归档标签](p5/CONVERSATION_ARCHIVE_TABS.md)、[会话命名](p5/CONVERSATION_TITLES.md)、[项目研究目标](p5/PROJECT_CONTEXT.md) |
| 对话引导、等待输入、公开回复 | [任务节点引导](p5/TASK_GUIDANCE.md)、[等待回复入口](p5/WAITING_INPUT_ACTIONS.md) | [短句交互验证](p5/CONVERSATIONAL_INTERACTION.md)、[公开回复展示](p5/PUBLIC_REPLY_PRESENTATION.md)、[执行过程摘要](p5/PROCESS_SUMMARY.md) |
| 持续目标、额度、上下文恢复 | [目标控制](p5/GOAL_CONTROL.md)、[宿主进度与中断接续](p5/GOAL_PROGRESS_RECOVERY.md)、[额度体验](p5/BUDGET_EXPERIENCE.md) | [上下文恢复](p5/CONTEXT_RECOVERY.md)、[任务范围恢复](p5/GOAL_SCOPE_RECOVERY.md)、[执行计时](p5/PROCESS_BUDGET.md) |
| 模型连接、输出、工具权限 | [项目接口与并行派发](p5/PROJECT_PROVIDER_ROUTING.md)、[模型选择同步](p5/MODEL_SELECTION_SYNC.md)、[输出设置](p5/OUTPUT_SETTINGS.md) | [提供商配置](p5/PROVIDER_PROFILES.md)、[接口网络恢复](p5/PROVIDER_NETWORK_RECOVERY.md)、[权限模式](p5/PERMISSION_MODES.md)、[审批故障恢复](p5/PERMISSION_RESILIENCE.md)、[权限底层协议](p5/PERMISSIONS.md) |
| 训练准备、输入、预算和恢复 | [训练执行器](p5/TRAINING_EXECUTOR.md)、[训练输入绑定](p5/TRAINING_INPUT_BINDINGS.md) | [输入访问](p5/TRAINING_INPUT_ACCESS.md)、[审核重试窗口](p5/TRAINING_ATTEMPT_WINDOWS.md)、[预算与恢复](p5/TRAINING_BUDGET_RESUME.md)、[持续修复](p5/CONTINUOUS_TRAINING_REPAIR.md) |
| 训练性能、硬件、实时展示 | [训练性能与执行设置](p5/TRAINING_PERFORMANCE.md) | [硬件](p5/HARDWARE.md)、[训练进度界面](p5/TRAINING_PROGRESS_UI.md)、[工作台训练进度](p5/TRAINING_PROGRESS.md) |
| 自主研究循环、基线和任务代码 | [自主研究循环](p5/AUTONOMOUS_INNOVATION_LOOP.md) | [持续训练循环](p5/GENERIC_TRAINING_LOOP.md)、[基线链路](p5/BENCHMARK_CHAIN.md)、[任务代码与快照](p5/TASK_CODE_WORKSPACES.md)、[执行证据链](p5/EXECUTION_EVIDENCE.md) |
| 稿件审核、阶段交接、修订 | [作者审核](p5/MANUSCRIPT_AUTHOR_REVIEW.md)、[阶段交接](p5/RESEARCH_STAGE_HANDOFF.md) | [审核交互](p5/MANUSCRIPT_REVIEW_EXPERIENCE.md)、[修订路由](p5/MANUSCRIPT_REVISION_ROUTING.md)、[终审后呈现返修](p5/PRESENTATION_REVISIONS.md)、[初稿完整性](p5/MANUSCRIPT_DRAFT_INTEGRITY.md) |
| 配图、写作与科学语义检查 | [图件语义核验](p5/FIGURE_SEMANTIC_VALIDATION.md) | [配图规划](p5/PATHOLOGY_FIGURE_PLANNING.md)、[基线写作](p5/BASELINE_COMPARISON_WRITING.md)、[防御型写作执行](p5/ANTI_DEFENSIVE_EXECUTION.md) 及实际相关 Skill 正文 |
| 数据接口、成果工作台、预览 | [数据查询](p5/DATA_BROWSER.md)、[当前成果](p5/WORKBENCH_OUTCOMES.md) | [数据与图件能力匹配](p5/DATA_FIGURE_CAPABILITY_MATCHING.md)、[成果预览](p5/ARTIFACT_PREVIEW_SCROLL.md) |
| 部署、发布、案例迁入、回退 | [交付运维](p5/CLIENT_DELIVERY.md) | [发布恢复](p5/RELEASE_RECOVERY.md)、[Skill 生命周期](p5/SKILL_LIFECYCLE.md)、[Skill 迁移](p5/SKILL_MIGRATION.md) |
| 契约、迁移、跨环境兼容 | [P4 Schema 变化](p4/SCHEMA_CHANGES.md)、[P4 迁移](p4/MIGRATION.md) | [P3 Schema 影响](p3/SCHEMA_IMPACT.md)、[P5 入口验收](p5/ENTRY_VALIDATION.md) 及相关 contracts 快照 |

## 历史与当前状态

- P0–P4 的 IMPLEMENTATION、DEVELOPMENT、VALIDATION 等文件留在各阶段目录；仅在涉及对应基线、兼容或历史验收时读取。
- 原根指令中的全部发布日志、验收数量、案例和预算快照保存在 [历史索引](history/README.md)，不要求启动时读取。
- 专题也可能包含多个日期的记录。结合相关代码、最新有效要求及实际接口核对；历史“未接通”“已发布”“当前待审”不能直接代表现在。
- 当前授权、预算余额、项目/稿件状态从目标部署的接口及账本核对；不能根据历史交接推断恢复、批准或增额。
- 排版环境与可选依赖查阅 P5 入口验收、工具链配置和目标部署；不要照搬历史工具版本或端口。

## 本次整理与维护

2026-11-28 第一轮：原 AGENTS.md 按原字节归档，根文件提炼长期规则，历史细节改为按任务检索。

2026-11-28 第一批文档整理：README、执行计划和设计规范提炼为有效入口，三份原文及五份旧交接/方案/原型进入 [归档说明](history/20261128/README.md)。未修改科研材料、代码、服务或预算。

后续功能记录写入对应专题；阶段变化同步执行计划。根文件只更新长期规则和入口，避免重新累积日志；归档文件不追加新记录。

研究图谱与分层研究策略：见 [设计](p5/INNOVATION_RESEARCH_GRAPH.md) 和 [实施与验收](p5/INNOVATION_RESEARCH_GRAPH_IMPLEMENTATION.md)。

普通对话的候选、项目方案树及未授权实验草案：见 [项目方案登记](p5/PROJECT_PLANNING.md)。
任务类型、版本化适配器与可选创新流程：见 [研究任务与流程扩展](p5/RESEARCH_TASK_ROUTING.md)。

项目流程与图谱导航：见 [研究脉络展示](p5/RESEARCH_MAP_UI.md)。

加载、读取失败与重试反馈：见 [读取状态与重试展示](p5/READ_STATES_UI.md)。

研究图谱的流向、上下游聚焦与分支阅读：见 [图谱流向与聚焦](p5/RESEARCH_GRAPH_FOCUS.md)。

研究图谱 P4 真实行为验证：见 [场景、预算与验收](p5/INNOVATION_RESEARCH_GRAPH_P4.md)。

研究循环报错分类、影响及公共修复：见 [错误排查](p5/RESEARCH_ERROR_HARDENING.md)。

自主研究到期后的选择、收口与进入分析：见 [预算结束后的下一步](p5/RESEARCH_BUDGET_NEXT_STEP.md)。

分析证据缺口、补充实验批次与自动返回新版分析：见 [补充实验往返](p5/SUPPLEMENTAL_EXPERIMENTS.md)。

研究项目新建入口与论文起点模式：见 [创建体验](p5/PROJECT_SPACE_EXPERIENCE.md#2026-11-30统一新建研究项目) 和 [论文驱动研究设计与 P0 实施](p5/PAPER_GUIDED_RESEARCH.md)。

平台公共修复、应用受控重载与原目标自动接续：见 [平台维护闭环](p5/PLATFORM_MAINTENANCE.md)。

阶段成果消化、有限创新论文的适度论证与内部评议：见 [交接与写作范围审计](p5/RESEARCH_SYNTHESIS_SCOPE.md)。
