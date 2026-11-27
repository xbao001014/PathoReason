# 创新构思证据链增强（2026-11-27）

## 改动依据与边界

增量修订现有 baseline-innovation、innovation-experiments、innovation-checkpoint 和 Formal.instructions 创新路由，没有重建选型或训练链路。设计依据为 [论文 §4.1–4.3](https://arxiv.org/html/2610.28763v1) 和已核读的 [Research Skill 固定版本](https://github.com/maszhongming/agent4sci/blob/74b0e8c4dc55610072bed4326b6bfac24dc77377/agent4sci/skills/agents/skills/research/SKILL.md)。仅迁移四格文献综合、构思校准和可观察实验记录；不迁移多 Agent、满载 GPU、夸张人格、强制高风险替换或“永不调基线”。

新增独立 innovation-evidence/1 附件契约、合成示例、JSON Schema 和只读 CLI；proposal/1 严格 Schema 不改，新材料经既有 evidence_artifact_ids 关联。记录四格实际查询与原文访问层级、竞争解释、六维优先级、判别实验/读数、公平性、参数规律和回执后的假设更新。已选候选模式不要求重开方向；同范围技术修复复用证据，只更新受影响部分，不新增审批节点。

检查器验证声明结构、跨记录引用、卡片 ID/revision/task 绑定与显式标注的推断越界，报告 unknown/different。它不认证文献确被阅读、不理解全部自然语言暗示、不证明参数公式或科学结论正确，也不增加执行权限；不能以填对字段冒充研究质量。公式与方法需另附独立检查；效果需后续受控 Agent 评估和科学实验。

## 当前案例的只读审计

证据在 `/data/bxn/PathoReason-dev/acceptance/ideation-evidence-20261127/`。`audit.json`/`calls.json` 保存原生工具调用 ID、query、实际 Skill 加载与输出哈希，`frozen-formula-fairness-audit.json` 保存冻结源码 SHA、CPU 合成 forward/手算核对及配置比较。脚本由开发者执行，使用合成张量，不调用研究模型，不读患者特征，不创建优化器或启动训练；不是 Agent 自主修复或研究成果。

- 创新构思回合 `turn_08fb54f3d89840529b53c462c678f62c` 确实加载 baseline-innovation，检索一次，query 围绕 sparse lesion/top-k/small cohort/overfitting。准备回合 `turn_3b60535a0a8c4d5fbac465932103f1c5` 加载 innovation-experiments。当前所核记录未见该阶段 webfetch 原文核读或 innovation-checkpoint 原生加载；报告自身明确摘要/节选。此结论不排除其他本地读取/历史上下文，不把投影缺失当作全部行为不存在。
- 原始候选文案的“小 β 偏 max”与冻结实现相反。对实际归一化 LSE forward 的合成核对显示 β→0 趋近 mean、β 增大趋近 max；相同权重下大 β 与原始 max 的最大差约 `1.10e-5`。注意力实现是 `softmax(τ·A)`，τ 增大锐化；最大注意力实例与最大分类得分实例不必相同，不能把两个端点混为一谈。log N 一类尺度须核对适用公式和得分尺度。
- 单次留出领先仅是该设置的观察，不能识别病理稀疏性；有限网格未胜出不能证明全局最优；少量 patch 保留预测力不等同病理因果识别。原文已列部分替代解释，但判据仍有上述越界，不因有“假设”标签就视为问题已解决。
- 两侧环境、CSV 摘要及 seed/epoch/lr/weight_decay/dropout/in_dim 等声明字段一致；这不是完整公平证明。锚定方法各一次 fit，对应候选分别有 5 和 3 次配置选择机会；单种子和同一验证集反复选择需保留限制。CPU 实例核对显示同 seed 不等于逐参数初值配对，模块注册/初始化遍历顺序不同；不是据此宣布预测比较无效，但不能声称严格隔离了唯一池化因素。
- 冻结训练入口读取 lse_beta/attn_temp 模型属性，而实现属性为 beta/attn_tau（forward 字典键另有这些名称），存在最终机制读数缺失风险；不得凭初值或源代码宣称已观测收敛。这里仅记录源码层缺口，不改在跑快照、不替 Agent 计算或发布机制结果。

已选候选、旧卡片、历史方案、失败、原始结果、预算和在跑授权全部保留。当前实际训练继续按其冻结版本执行；审计没有作停止、重启、追补对照、重开模型选择或发布交付版的决定。解释缺口在后续复盘中应按原始设置限定结论；必要新增对照仍须走既有范围/预算机制。

## 验证与后续生效

离线回归覆盖摘要冒充全文、单次划分→机制、有限搜索→全局最优、保留实例→因果、GPU 性能→机制、竞争解释/多样性说明缺失、公平矩阵与参数检查缺失、选择保留、无可靠机制、回执更新、旧 Schema 禁止额外顶层字段、旧卡片版本错配和 CLI 输入不变。语法、相对链接、frontmatter、示例与导出 Schema 一致性也检查。结果以验收目录日志为准，静态检查不宣称研究质量提升。

新旧流程的同冻结输入、同模型/档位、同额度配对评估方案见 `skills/baseline-innovation/references/skill-evaluation.md`。对照是本次修改前已适配 Skill 的 fa975c3，不是“没有 Skill”；禁止分支结果互泄、数据库复制重置额度或用户消息假装系统路由隔离。真实调用本次未执行，后续沿用原有预算授权和账本，信息不足则标不可执行。

文件和路由源码更新不等于运行进程及原生缓存已经更新。活动任务期间不重启应用或原生实例、不强制中断回合、不修改当前项目 AGENTS.md 或已有成果。当前项目的已生成方案/已冻结运行不追溯改写；新材料应在下一次实质复盘由研究 Agent 按 selected_candidate_review 补齐，并保留旧版本。新建实验在加载更新后的 Skill 时使用同一契约。Formal.instructions 路由强化在应用下次安全加载源码后适用于既有项目的新回合；已缓存的 Skill 需核验正文，必要刷新留到任务空闲的既有维护窗口。本次不安装自动刷新守护或定时重启。

补充：注意力实现采用 softmax(τ·A)，τ 是锐度乘子/逆温度，增大使权重更集中；不等同通常的 softmax(A/T)，也不保证其硬注意力极限等同逐类得分取 max。CPU 独立反例与熵方向检查保存在公式审计中。“少量 patch 保留性能”的判据来自未执行的候选规划，回归防止未来误判，不是已有 patch 因果实验结论。

当前部署核对：文件已更新；现有项目三个原生 Skill 的缓存正文仍是旧版，Formal 路由增强亦未在应用进程中重新加载。为遵守不中断当前活动训练，本次未刷新实例或重启应用。新目录可在首次读取时发现新文件；现有缓存及完整新路由需待空闲维护窗口重载，不能将落盘等同于已生效或模型已采用。

本次最终离线验证：`final-tests.log` 记录 85 项通过（契约、路由、旧 proposal/workbench、不可变发布及既有推进回归）；`offline_checks.py` 检查 Python 语法、相对链接、frontmatter、合成示例和导出 Schema 一致性。原生只读核对在 `installed-readonly.json`：78 个受保护文件 SHA 一致，原在跑 plan/scope/budget/run 绑定不变，应用及 OpenCode 未重启，三个 Skill 的旧正文缓存仍待安全刷新。全文/公式真实性及科研效果不由这些工程结果认证。
