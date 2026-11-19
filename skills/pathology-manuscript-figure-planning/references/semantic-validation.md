# 执行证据与稿件语义核验

当论文需要自动保证主候选、计算图与条件数值一致时，将证据契约作为 blueprint 的 semantic_contract 材料登记。契约记录主模型的 condition ID、候选索引、每个条件的模式、结果指标列和原始文件 SHA-256。初稿沿用已批准契约。历史材料接入可在宿主 intake 固定同一契约，记录其来源。改变主模型须更新科学范围并重新确认对应蓝图。

当前自动适配器 linear-context-abmil/1 覆盖正核线性上下文残差、AB-MIL 和外层 OutcomeMIL 的单一恒等变换连续回归。它静态核验已审计执行代码的 AST 版本，然后按实际候选的输入缩放、hidden_dim 和 context_mode 形成预期路径。默认 instance 与显式 bag_shared 分别处理。代码版本或模型结构超出适配器时返回明确缺口，按宿主提交阻塞材料。其他文章仍使用现有图件检查。

契约示例使用通用项目相对路径，所有引用都含 path 和 sha256。

{
  "schema_version": "pathoreason.manuscript-evidence/1",
  "adapter": "linear-context-abmil/1",
  "main_condition": "instance",
  "conditions": [
    {"id":"raw","candidate_index":0,"mode":"raw"},
    {"id":"removal","candidate_index":1,"mode":"scaled_removal"},
    {"id":"shared","candidate_index":2,"mode":"bag_shared"},
    {"id":"instance","candidate_index":3,"mode":"instance"}
  ],
  "metrics": ["mean_fold_seed_rmse", "mean_fold_seed_mae_at_rmse_selected_epoch"],
  "sources": {
    "plan": {"path":"inputs/plan.json","sha256":"..."},
    "architecture": {"path":"inputs/architecture_model.py","sha256":"..."},
    "architecture_spec": {"path":"inputs/architecture.py","sha256":"..."},
    "abmil": {"path":"inputs/ab_mil.py","sha256":"..."},
    "outcome": {"path":"inputs/outcome_tasks.py","sha256":"..."},
    "execution": {"path":"inputs/outcome_execution.py","sha256":"..."},
    "feature": {"path":"inputs/feature-description.json","sha256":"..."},
    "results": {"path":"inputs/performance.csv","sha256":"..."}
  }
}

feature 文件须提供 feature_dimension，来自已有特征过程记录。结果 CSV 须用 round 和 condition 组成唯一主键，指标列采用契约所列的实际估计量。候选索引从原始计划读取。主模型是论文选定的候选，计划中的 full、control 等历史角色与论文展示角色须明确对应。

运行以下命令，PROJECT 为当前项目 ID，OUTPUT 为新的项目相对目录。

python /PATHOREASON/scripts/manuscript_figures.py evidence --project PROJECT --output manuscript/evidence-v1

宿主生成 graph.json、method.md、results.md、caption.md 和 binding.json。从 binding.json 取 semantic_contract 及来源引用写入 figure_manifest。graph.json 是内部证据蓝图，保存节点、语义配置和数据依赖。默认把它与方法说明交给宿主已配置的生图模型，沿用 methodology-figures.md 与 raster-generation.md，保留原始 PNG/JPEG 和生成回执。内部 JSON 不要求转换成 SVG。
成稿图件可使用 kind=illustration 并通过 diagram 引用该蓝图，登记 generation 和 visual_review 的路径及 SHA-256。用 caption.md 原文作相邻图注。只有用户明确开启 SVG 时，才用 diagram 子命令及 --enable-svg-generation 生成可编辑图。

在正文 Methods 放入 method.md 的完整证据块，在 Results 放入 results.md 的完整证据块。数值表中条件、模式、候选与指标来自同一数据行。证据块外写研究背景、定性解释和限制；将数值结果、百分比及具体计算路径集中在这些可验证的块中。参考文献库单独登记，正文可使用引用键。若需要其他量化论证，先扩展对应估计量的支持，保留明确来源和变换。

再运行 check 子命令并登记 figure_audit 与完整性报告。正式审核会从已固定契约重新生成预期路径及条件表，逐项检查正文、图注、实际成图的核查记录、来源及版本。删图、漏边、把两个输入画成一个、共享查询混入实例查询、经备用 logits 支路重复连接外层任务头、修改表内条件数值、漏交契约都不能声明通过。错误回执用于 Agent 自行修复新版本。

适配器验证已支持的执行结构及受控证据块。科研解释、因果结论、文献支持强度和未结构化主张仍需科学审核。


栅格方法图的 visual_review 使用 pathoreason.raster-method-review/1，字段包括 status=passed、review_method（multimodal 或 human）、reviewer、image_sha256、graph_sha256、image_dimensions。nodes 按蓝图 ID 逐项记录 status 与具体 finding；edges 按 from、to 逐条记录 status、finding、实际成图中的 from_point 和 to_point 像素坐标；caption_status 记录图注对应情况。须先实际读取原图再出具报告。
检查器验证回执与原图哈希、报告覆盖范围、版本和坐标范围。箭头与图像内容的对应由视觉模型或人工核查，保留具体发现。SVG 路线可额外执行可见路径的确定性几何核验。
