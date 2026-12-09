# PathoReason 稿件工作流接入

本 Skill 处理从科学主张到面板选择的决策。在 PathoReason 中由 `method-results-to-manuscript` 的阶段指引调用，并把出图交给 `pathology-figures` 及其适用的生成能力。执行前读取当前 checkout 的 `AGENTS.md`、稿件状态和相应 Skill 正文。以下接入依据是公开 `PathoReason` 分支的实现，具体能力以当前研究环境为准。

| 阶段 | 使用方法和现有产物 |
| --- | --- |
| 蓝图 `blueprint` | 根据事实、论文计划和主张编写现有 `figure_plan` 材料。给出主图、补图、对应证据和缺口。把改变核心主张的缺口交给现有蓝图审核处理。 |
| 初稿 `draft` | 先用简短文字列出拟采用的主图/补图及证据缺口，登记当前版本设计文档，并在实际出图或付费生图前发布一次 `kind=figure_design` 引导（单一“按当前设计继续”与自由输入“补充或调整图件”）。作者确认或补充后再使用批准范围和现有图件路由，将证据足够且具备实现能力的候选制成实际图件。通过现有接口登记 `figure`、`figure_manifest` 与 `figure_audit`（有图时），在 `skill_usage` 和 `integrity` 记录实际读取、生成和核验结果。提交前执行 [图件自动核验](figure-validation.md)。 |
| 审稿和科学修订 | 核对最新主张和结果，保留原版本。新增分析、统计口径、队列、组织证据或科学图注的改变走现有科学修订。交付阶段的纯呈现调整沿用现有 `presentation_audit`。 |
| 交付 | 使用科学审核所绑定的稿件、图件和源证据，检查 PDF 版面、编号、相对链接、实际嵌入图件及图注。 |

## 初稿图件设计确认

选择主图/补图时读取 [结果解释与报告取舍](../../baseline-comparison-writing/references/outcome-reporting.md)。
按科学问题与信息价值合并相关变体和复验；关键阴性/矛盾结果与有利结果采用同一
选图标准，主要结论未获支持也可以是主图。不按内部轮次逐一制图，不把无效对照
画成有效阴性证据；标签使用可读方法名，原运行号映射留在现有溯源材料。

`figure_design` 是初稿阶段的一次图件设计交互，不是新增作者审核门。只在稿件归属会话的 `draft`/`preparing` 状态、尚未出图或付费生图时发布；绑定 `manuscript/` 下当前版本设计文档或同一设计的已批准 `figure_plan`，由平台核对登记所有权和不可变字节。选项只有一个“按当前设计继续”：活跃持续目标使用 `continue` 继承原执行范围，单次选择使用 `plan`；自由输入“补充或调整图件”走同一继承范围。作者回复、点击和随后自动接续都保留原始反馈与设计引用，不重复询问同一设计。作者已确认、明确无需交互、无图或已在作者审核时不补发；未支持的图件记录为证据缺口或后续工作。作者反馈不等于内容批准、科学冻结，也不授予新的付费、训练或数据权限。

## 生成和登记

- 先读 `pathology-figures` 与当前输入所需的下游 Skill。定量、真实组织、精确结构和概念插图采用各自的宿主路线。用户要求概念插图且运行环境配置支持时，按 `methodology-figures.md`、`raster-generation.md` 和 `scripts/study_io.py image` 的已配置流程处理，并核查候选实际图像和回执。
- 在当前工作区确认注册的 provider、证据类型和依赖。临床曲线、病灶检测、体积渲染、拒判、配对分析、Meta 分析与多模态面板按宿主可用工具和已验证产物登记。核对输入类型与统计口径是否匹配当前 provider。缺 provider 时将其标为实现缺口，保留有证据的图表与正文。单独的规划建议无需触发模型调用或统计重跑。
- 正式审核以 PathoReason 宿主的材料角色和 schema 为准。图件清单的 `artifact_ids` 与同包 `figure` 材料一一对应，无图时填写实际的 `no_figures_reason`。若当前生成器还有内部 `asset_bindings.json`，沿用其源文件/图注/版本绑定，并将宿主清单按现有接口发布。保留每个图件的版本、来源引用和哈希。
- 按宿主要求检查可读文字、标签、图注与几何。计划图中缺少证据时在相应主张和图件计划里记录。作者决策、版本推进、现有审批和预算由宿主接管。

## 将本候选接入项目

在 PathoReason 开发分支把本目录作为项目自有 `skills/pathology-manuscript-figure-planning/`。参考 `baseline-comparison-writing` 的项目自有 Skill 接法，在现有蓝图和图件修订指引中增加显式调用。使用现有 Skill 注册/导航配置和稿件材料角色。验收时先确认 OpenCode 能发现并加载正文与必要参考，再在独立样例的蓝图节点检查不同论文类型、缺证据和缺 provider 时的实际输出。用一份已登记图件验证成稿绑定，分别记录工程检查、模型行为和科学审阅结果。

公开源码与文档

- [稿件阶段与材料角色](https://github.com/xbao001014/PathoReason/blob/PathoReason/src/pathoreason/manuscript.py)
- [稿件 Skill 的分阶段执行指引](https://github.com/xbao001014/PathoReason/blob/PathoReason/.agents/skills/method-results-to-manuscript/references/stage-execution.md)
- [现有病理图件路由](https://github.com/xbao001014/PathoReason/blob/PathoReason/.agents/skills/pathology-figures/SKILL.md)
- [项目自有 Skill 接入先例](https://github.com/xbao001014/PathoReason/blob/PathoReason/docs/p5/BASELINE_COMPARISON_WRITING.md)
- [终审后的图表呈现修订](https://github.com/xbao001014/PathoReason/blob/PathoReason/docs/p5/PRESENTATION_REVISIONS.md)
