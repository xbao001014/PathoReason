# PathoReason 稿件工作流接入

本 Skill 处理从科学主张到面板选择的决策。在 PathoReason 中由 `method-results-to-manuscript` 的阶段指引调用，并把出图交给 `pathology-figures` 及其适用的生成能力。执行前读取当前 checkout 的 `AGENTS.md`、稿件状态和相应 Skill 正文。以下接入依据是公开 `PathoReason` 分支的实现，具体能力以当前研究环境为准。

| 阶段 | 使用方法和现有产物 |
| --- | --- |
| 蓝图 `blueprint` | 根据事实、论文计划和主张编写现有 `figure_plan` 材料。给出主图、补图、对应证据和缺口。把改变核心主张的缺口交给现有蓝图审核处理。 |
| 初稿 `draft` | 先用简短文字列出拟采用的主图/补图及证据缺口，登记当前版本设计文档，并在实际出图或付费生图前发布一次 `kind=figure_design` 引导（单一“按当前设计继续”与自由输入“补充或调整图件”）。作者确认或补充后再使用批准范围和现有图件路由，将证据足够且具备实现能力的候选制成实际图件。通过现有接口登记 `figure`、`figure_manifest` 与 `figure_audit`（有图时），在 `skill_usage` 和 `integrity` 记录实际读取、生成和核验结果。提交前执行 [图件自动核验](figure-validation.md)。 |
| 审稿和科学修订 | 核对最新主张和结果，保留原版本。新增分析、统计口径、队列、组织证据或科学图注的改变走现有科学修订。交付阶段的纯呈现调整沿用现有 `presentation_audit`。 |
| 交付 | 使用科学审核所绑定的稿件、图件和源证据，检查 PDF 版面、编号、相对链接、实际嵌入图件及图注。 |

## 图件职责与生成路线的执行闭环

在现有 `figure_plan` 或设计文档中，先逐面板说明读者问题、图件职责、生成路线及理由，再提交既有设计确认。按需要解释的内容分类，不能仅凭标题含“流程”、存在方框/箭头、没有新方法或不需真实组织像素，就把方法解释图归为代码流程图；也不要求每篇论文机械新增同一类图。

| 图件职责 | 默认路线与边界 |
| --- | --- |
| 定量结果、精确纳排/队列流、数据核算 | 用可复现代码或代码原生对象；数值、刻度、人数与流转来自实际证据。 |
| 方法原理、策略比较、训练/推断与表征转换解释 | 沿 Skill 既定路线，使用宿主配置的生图模型。把输入形态、分析单位、关键操作、共同起点、分支与终点画清，不能只用执行顺序方框或证据角色表替代解释。 |
| 同图兼有队列/定量信息与方法解释 | 按面板拆分职责，各走适用路线再按宿主规范登记组合；不能因其中一个面板适合代码就将整图统一降为代码框图。 |

用户明确指定绘制路线时遵循其要求；已冻结的 canonical/面板契约继续走原宿主路径。此处不改变病例原像素、定量图或显式 SVG 的现行边界。

方法解释图的设计应写出读者最需要看懂的一处关系及其视觉表达，先核对执行方案/实现，再按 [项目专属构图样张](method-composition.md) 或已冻结的 canonical 面板路线准备。代码绘制的结构蓝图/样张是后续生成的约束输入；采用生图路线时，不能将样张直接当作已经完成的生成成图。预算和权限核对复用原记录，设计确认不额外授予付费额度。

实际出图后，在现有 `skill_usage` 与图件审计中记录设计对应的实际路线、provider/model、生成回执与原图/来源哈希（适用时），并逐项核对结构、训练/推断边界、箭头、标签及最终版宽的可读性。受宿主签名视觉复核约束的图继续使用 [独立视觉复核](visual-review.md)，不自行填写放行回执。记录按宿主已有格式，不为此向严格 Schema 增加未支持字段。

提交前比较已确认设计与实际交付：路线变化须说明具体原因。模型或 provider 不可用、预算不足、返回失败时，保留失败与当前缺口，复用已有授权边界处理；不能静默换成代码框图并声称按原设计完成。仅要求规划时止于设计；当前稿件和原图保持，实际重画生成新版本并沿原作者审核链路推进。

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
