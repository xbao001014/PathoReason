# 图谱驱动的串行研究策略

普通研究对话与宿主自主委托均可使用。普通对话使用项目方案树；`strategy=graph` 的自主委托保留原循环中的结构化选择和执行流程。图谱保存公开研究记录，训练授权和科学审核独立。

## 普通对话：构思与草案

用户要求构思、复用结果或只登记草案时，先调用 innovation `planning_inspect`。该入口返回项目方案树、随本轮提供的报告身份、已有结果支持的父模型/单元/任务 ID，以及旧循环的只读状态。不恢复旧循环、不加时，无需搜索底层数据库或重新冻结训练环境。

把新的 `innovation-proposal/1` 文件按已有成果发布协议登记，以 `adapted_from` 等关系标明真实来源。再用 `graph_update`、`graph_scope=project` 登记假设/计划/选择；计划的 `proposal_artifact_ids` 填入新候选 artifact ID。新项目图为空时可直接以报告或原实验作为 source_refs，不必先创建占位基线或强制凑齐一套节点。父模型使用 inspect 返回的确切 experiment 和 unit_ids；成本是未来设计估计，不是已获训练额度。

调用 `planning_draft`，传入当前 `graph_plan` 和稳定 `idempotency_key`，可选 `graph_decision`。宿主一次登记未授权实验草案、计划版本和候选来源；草案中的执行配置明确是父模型模板，创新实现仍待准备。无需在此阶段填写完整可执行训练清单，也不需要 prepare/pilot/execute。后续真正执行前才完成代码、正常 training prepare 和单独训练审核。该草案没有运行回执或新增结果。

已有结果的简短分析通过成果发布的 `analyses` 关联原实验、候选或计划版本；提及新草案时注明尚未执行。研究设计与选择理由写成连贯说明，机器身份放在登记元数据。普通对话的默认 graph_inspect/graph_update 指向项目方案树；自主委托仍默认指向原循环，显式 graph_scope=project 可选择项目方案树。

## 恢复与构思

先调用 innovation `graph_inspect`，读取主基线、全部分支概览、相关终态和累计记忆。全局摘要是有界导航，缺失部分回到原始记录。只读取有助于当前问题的证据，不重复整项 benchmark。区分训练失败、机制读数失效、比较不匹配及可信负结果。

用 innovation `graph_update` 保存公开记录：提供当前 turn_id/grant、稳定 idempotency_key 和 `graph.expected_graph_revision`；`graph.node` 包含 title、public_summary、source_refs、content，可选 parent、assessment、limitations、disposition。宿主生成新节点 ID；修订旧节点需 id 与 expected_revision，旧版保留。节点引用为 `{kind:node,id,revision}`；experiment/run/attempt/round 引用只接受本 loop（用户基线除外）。一般 artifact 需已有本目标检查点或确切节点来源登记；创建计划时显式引用的本项目 proposal/1 可按下述候选绑定入口直接核验，避免新旧阶段交接成为关联障碍。

构思保留少量互补候选，数量服务于判别价值，不把不同温度或种子包装成不同机制：

- `content.kind=hypothesis`：observation、explanation、competing_explanations、discriminating_question。
- `content.kind=plan`：baseline_relevance、differences、method_kind、parent_model（experiment 引用及 unit_ids，单一父模型）、changed、fixed、controls、readouts、expected_seconds、stop_conditions。method_kind 取 routine_optimization / known_mechanism_adaptation / mechanism_hypothesis。parent 通常为对应假设；source_refs 引用推动方案产生的真实证据。
- `content.kind=decision`：selected（计划节点及版本）、action、baseline_relevance、expected_information、expected_seconds、deferred（节点引用与暂缓原因）。action 为 deepen / add_control / repair_measurement / confirm / backtrack / explore。

选择依据依次核对证据有效性、主线关联、尚未解决的不确定性、信息价值／提升潜力和成本。研究较弱参照模型时明确它对用户主基线的价值。预算包含实现、预实验、训练和分析，估计基于实际单元耗时；不以调低估计来绕过范围或训练额度。首选完整候选超过剩余窗口时保存暂缓原因，改选仍有判别价值、成本可负担的方案或证据范围明确的筛选子集；缺少的种子／对照继续保留为限制，不能据此宣布确认达标。宿主收尾窗口取可信 resources 字段，不以某个大方案的成本代替。

## 绑定与执行

已有独立候选报告时，在创建 `plan` 节点的 `proposal_artifact_ids` 填入确切报告 artifact ID，或在该节点 source_refs 中显式引用该报告。宿主核验项目、文件字节和 proposal/1 身份后，同时保存节点来源与报告上的版本化 `informs` 关联；不必等待下轮 checkpoint 才能绑定。后续修订保留原来源并追加新版本记录。未有对应报告的树内想法可直接保存为候选节点，不为凑齐展示而另造一份报告。

按 innovation-experiments 自行实现、检查和冻结任务源码；通过 training 准备真实计划。innovation propose 另带 `graph_plan` 和 `graph_decision` 的节点引用及版本，再使用已有 execute / pilot / waiting 流程。图谱候选及其语义边不能替代冻结训练依赖或批准；技术修复不制造新机制方向。

propose 回执对应的 round 会保存所选节点/决策版本及已核对的 proposal artifact/SHA；实验投影沿用该绑定。分析发布时用 study_io publish 的 `--research-context` 传递 `analyses` 和实际实验/节点版本；分析交付的 stage_handoff 也可提供同一 research_context，宿主会固定来源摘要并附到交付报告。正文可用易读方法名，编号与版本保存在登记信息中。

宿主记录的是明确的已选版本。科学改变、新假设或改变已绑定候选时保存新候选和新决策；不要编辑旧记录后继续派发旧计划。图谱状态、节点位置及“所有分支暂缓”不会修改原委托结束条件。

## 结果、复盘与记忆

读取真实终态、全部必要单元、原指标和失败。保存 `content.kind=review`：observations、evidence_validity、hypothesis_change、missing_controls、next_questions，以及 claim_scope、attribution、matched_controls。source_refs 必须包含实际候选 experiment，或其宿主实验节点。

- evidence_validity 为 valid / engineering_failure / measurement_failure / comparison_mismatch / incomplete。测量失败或工程失败保留 indeterminate，不能据此反证机制。
- assessment 为 not_assessed / preliminary_support / not_supported / indeterminate / needs_confirmation。任何已作科研判断都写 limitations，限定模型、配置和协议。
- claim_scope 默认 configuration。只有研究效应或机制的证据充分时才使用 method_effect / mechanism；attribution 默认 none。不能因改进模型 seed43/44 低于 seed42 就填写 seed_noise。
- 对 seed_noise、method_effect、mechanism 的归因，matched_controls 需给出真实 experiment 引用和 unit_ids，并覆盖候选的匹配种子及划分。对照的模型身份还需与候选声明的 parent_model 一致；科研参数、训练预算与解释是否公平仍需逐项核对。宿主只核验这些必要结构，不证明因果、显著性或解释正确。缺匹配对照时保留 attribution=none、缺口及不确定性，下一步可补对照。

然后 innovation review 带 `graph_review` 节点引用保存平台复盘。复盘文字解释观测和局限，不能把宿主验过来源当作科学审核通过。

需要更新认识时保存 `content.kind=knowledge`：level（experiment / branch / cumulative）、statement、category、applicability；配套真实 source_refs、assessment 和 limitations。category 为 observation / implementation_issue / comparison_limit / mechanism_hypothesis。新条目通过 supersedes 指向旧知识确切版本，保留反例和修订史；摘要压缩不能把推测改写成事实。

再恢复全局图谱，选择补对照、修复测量、确认、深化或转向等下一动作。只输出简短公开决策依据，不记录私有思考。图谱编辑、同义节点、重复总结不算科研进展，等待真实运行时使用 waiting，不轮询。

## 状态与恢复

图谱使用独立 graph_revision；冲突后 inspect 并仅修订原意图。未知写入结果先读取已保存记录，不换幂等键重造同一节点。换窗沿用同 loop，来源和知识不会丢失。证据变化保留原文及提示，不回写历史结果。

到期后关闭新运行和模型接续，已启动实验按冻结训练上限完成；图谱如实显示待复盘。用户暂停／取消优先，不因图谱或记忆更新恢复旧任务。
