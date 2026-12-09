---
name: pathology-manuscript-figure-planning
description: Select and review evidence-backed main and supplementary figures for computational and digital pathology manuscripts. Use for figure plans and scientific figure revisions across MIL, clinical validation, reader studies, foundation models, multimodal and spatial studies, tissue atlases, imaging pipelines, benchmarks, and evidence syntheses.
metadata:
  version: "0.10.4"
---

# 病理论文配图规划

从作者确认的论文主张和已完成的研究设计出发，为每条核心主张找到可审阅的图、表或正文证据。用户只要求规划时，提交可执行的面板计划。稿件工作流要求出图时，再用已配置的图件能力制作、审查和登记。

## 决定配什么图

1. 读取当前稿件或蓝图、主张清单、研究方案、执行记录和可用结果。记录主要科学问题、研究设计、分析单位、主要终点、队列及划分、参考标准、目标期刊版面（如已知）。将作者计划、已执行流程和可用结果分别记录。用户给了多个研究类型时，按主要结论确定主线，按次要结论添加适用面板。
2. 按 [文章类型与终点](references/selection-rules.md) 选择能够支持各主张的图。研究设计决定叙事顺序，终点和观测单位决定统计编码。涉及定位或三维组织、域偏移与拒判、持续学习、阅片与仪器再现性、图像工程或报告评价时，再读 [专项构图与核查](references/panel-recipes.md) 的相应条目。想参照某类论文时，查阅 [文献图件观察](references/paper-patterns.md) 的图号与适用条件。
3. 逐面板核对科学输入和执行能力。输入至少记录来源、版本或哈希、适用队列/分区、统计单位与分母。图中涉及统计量时，记录估计方法、不确定性含义以及阈值来源（适用时）。将已准备好、缺证据和缺实现分开记录。只在有替代证据直接支持同一表述时改用图或表，否则把主张收窄或保留为限制。未执行的分析可写入缺口，按稿件范围和原有授权处理。
4. 在有证据的面板中，优先正文安排读者理解设计和判断主结论所需的信息。比较面板优先相邻摆放，只有两者共享单位和分析口径才共用坐标。组织案例尽量让读者沿着切片、ROI 和局部对照核验同一个发现。补充材料承载完整的分层、敏感性、更多病例或长表。可能改变主结论的阴性结果、失败条件和关键分母随主结果呈现。每幅图围绕一个读者问题，按正文首次引用顺序编号。按投稿版宽判断哪些面板适合合并、拆分或转成表格。
5. 使用合适的生成路线。定量数据用可复现代码，精确的队列流用代码原生对象。方法图默认由宿主配置的生图模型根据已核对的结构化蓝图生成，并保留原始 PNG/JPEG；显式开启 SVG 后才使用矢量生成或重建路线，病例面板用真实组织/ROI。仅在需要概念插图时采用配置的插图路线，明确标注示意。配图不得把示意像素、推测坐标或论文参考图当作项目证据。
6. 起草和修订时核对计划与成图、图注、正文主张及证据版本。按最终版宽检查面板顺序、字体、裁切、尺度、图例、颜色、统计标记和 PDF 效果。核对图注能说明每个面板、分析单位、缩写和统计量。发生科学内容变化时走宿主的科学修订流程。

涉及二分类决策曲线、概率校准、少量重复的基线比较或方法图中的 H&E 输入时，读取[临床预测图与真实切片示例](references/clinical-figure-design.md)。成图前先锁定各面板自己的比较组、分析单位、事件与分母。作者提供配图时在设计确认中说明借用哪些视觉元素；按需加载该指南中的对应 PNG 对照。病例证据面板使用可追溯的项目原像素。

通用单幅方法图默认采用**项目专属构图样张（方案 B）**。先依据本研究的标签、分析单位和真实连接绘制一张完整样张，再将它与适用的模态参照一起送入首轮生图。样张同时示范对象形态、标签位置、留白与箭头端点。按[样张制作、实测输入与提示词](references/method-composition.md)执行；涉及模态转换或融合时，按[模态参照与构图](references/modality-conditions.md)匹配外观。已冻结的 canonical 面板走下文的宿主路线。

## 图件计划交付

定量成图或审核时，读取 [源结果到正文与成图的复核](../baseline-comparison-writing/references/source-to-display-review.md)。
按真实源字段与估计量检查点位、数值轴、差值/区间方向、事件数及分母，核对实际
成图和相邻解释；来源绑定与几何通过各自记录，不能代替科学内容一致性检查。

沿用宿主现有格式。若没有指定格式，给出简短的研究类型与主线，然后逐面板填写以下信息。

| 图 / 面板 | 正文或补充 | 对应主张与读者问题 | 图型及编码 | 证据引用、单位和分析方法 | 状态与缺口处理 | 图注要点 |
| --- | --- | --- | --- | --- | --- | --- |

同一分析的多面板使用可比较的坐标、顺序和颜色。暂缓的面板保留在计划中，成稿仅引用实际生成并核查的图件。

在 PathoReason 中，按 [稿件工作流接入](references/pathoreason.md) 复用 `figure_plan`、现有生成路线和审阅材料。普通文件读取/检索用原生 read/glob/grep；稿件 numeric/check/status 用 typed `pathoreason_dialogue_preflight`（当前 turn_id/grant，不传 project_id），不要用 shell 做这些只读检查。出图和修订时，按 [图件自动核验](references/figure-validation.md) 绑定正文、图注及来源，并在登记前预检。

涉及主模型变体、残差路径和逐条件结果的自动审核时，按 [执行证据语义核验](references/semantic-validation.md) 固定候选与指标身份，并读取宿主生成的证据块。方法图生图请求按 [独立视觉复核](references/visual-review.md) 绑定 canonical 蓝图；视觉回执由宿主隔离会话生成，不得由起草会话自写放行。复杂方法图不再一次画全图。对受支持的 `linear-context-abmil/1` 新复杂方法蓝图，默认提案即冻结 `method_figure_layout: panels` 与 `method_panel_geometry: lanes-v2`；已经冻结且没有这些字段的历史契约继续表示 `single`/`canonical`，不追溯改写。面板模式默认用宿主 `scripts/manuscript_figures.py render-panels`：它按稳定 job 复用已独立通过的原始面板，只有在该面板收到已认证的终端视觉阻断后才按显式累积 `--max-image-calls` 与每面板上限追加新候选；付费范围必须事先由用户授权，CLI 确认只是确认不是提权。每面板独立原始 PNG/JPEG、独立签名复核、图 1A–D 分组呈现；付费入口与正式门禁逐面板精确校验 canonical 面板图、宿主请求档案、provider reference 哈希与来源。正文/摘要/图注三处百分比各自独立校验，逐字落在宿主派生句内；可用 `numeric` 子命令在无图时仍先检查全部文本。研究解释仍沿用科学审核。
