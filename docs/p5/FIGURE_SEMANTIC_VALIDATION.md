# 执行证据语义核验

2026-11-19，配图规划 Skill v0.4.0 在开发环境加入主候选、实际数据依赖与条件结果核验。初稿和科学修订已有的图件审核会调用同一检查器，审阅包保存重新计算的语义结果。契约中的来源发生变化后，原审阅包的确认会失败。

## 证据契约

语义范围通过 blueprint 的 semantic_contract 材料随蓝图批准固定。已有历史资料可在宿主 intake 保存同样的路径和 SHA-256，并在验收记录中说明入口。后续正文及 figure_manifest 必须引用这个确切契约。模型不能通过改清单中的主条件或漏交契约改变已固定范围。

contract_ref 从批准的蓝图或 intake 读取，expected 依据原始计划及适配器支持的执行代码生成方法描述、主模型计算图和结果表。manuscript_figures.py evidence 将这些材料写为新候选。预检、初稿提交、结算以及审阅确认都重新校验文件字节与来源。

当前适配器 linear-context-abmil/1 覆盖已审计 AST 版本的线性上下文残差、AB-MIL 以及外层 OutcomeMIL 连续单目标回归。它按候选配置使用输入缩放、隐藏维和默认或显式查询模式，检查两个残差输入、Q/K/V、分子分母、汇聚的权重和特征输入、外层任务头及最终输出。底层 Identity 分类器的未采用备用路径不作为外层 head 的输入。

每个结果通过 round、condition 和实际 metric 列关联唯一数据行，条件另行关联候选索引与查询/模块模式。正文方法和定量结果使用工具生成的证据块，图注也采用同源材料；其余正文承载定性解释和限制。适配器未覆盖的模型代码或新的定量论证需要扩展对应支持并经过测试，不能自动认证通用自由文本的科学真实性。

操作契约与命令见 [Skill 语义核验参考](../../skills/pathology-manuscript-figure-planning/references/semantic-validation.md)。

## 开发验收

77 项相关工程测试通过。测试包含已渲染且几何合法的漏边与错变体、条件数值串行、实际 GoalCheckpoint 拒绝错误路径和错误数值后接受正确材料，以及确认时对来源修改的拒绝。已有呈现修订、科学修订路由与审核回合行为通过兼容回归。

真实引擎使用 OpenCode 与 DeepSeek V4 Pro，在独立 CESC 项目 prj_f63e5fc827424d9fa208fb04a71a2a8e 从空白起草。草稿目录初始为空，未复制历史稿件、图片或图 JSON。初始 intake 固定实例查询为本论文展示的主模型，并保留原始计划的四个比较候选。该入口是草稿验收夹具，蓝图批准没有伪造。

单次用户发起回合 turn_000643c2e9da4a3eac24abee7fea62fe 完成原始证据阅读、工具生成图件和方法/结果块、正文嵌图、预检、登记和正式待审提交。没有补充用户消息、作者决定、人工内容反馈或人工改图。待审包 mrv_turn_000643c2e9da4a3eac24abee7fea62fe 包含 14 个材料，19 个图节点、24 条可见 SVG 连线及端点、八行条件结果和八个直接绑定原始来源均已独立核验。

另在分离的验收副本中注入十一类错误，包括共享查询替换实例查询、归一化后跳连、丢失查询、丢失汇聚特征输入、任务头缺输入、底层 classifier 重复路径、错误跳过池化、错值、条件对调、摘要无绑定数值与漏交契约，全部被同一核验器拦下。正确副本通过。故障副本没有进入真实模型的项目。

服务为开发应用 8526、原生 OpenCode 8528。数据和原始回执位于 /data/bxn/PathoReason-dev/acceptance/cesc-semantic-20261119/，export/verification.json 保存真实回合与登记字节核验，export/fault-injection.json 保存故障测试。旧 CESC 原稿和历史验收成果保持原有版本。

## 2026-11-19 默认方法图路线修正

v0.4.1 恢复宿主原有的生成模型原始栅格路线。此前把 SVG 验收步骤固化为通用必经环节的处理已修正。方法图默认按已配置模型生成 PNG/JPEG，以内部图 JSON 绑定主候选和科学数据依赖，并对实际成图做视觉核查。只有用户显式开启 SVG 时，才运行 diagram --enable-svg-generation。该开关独立于图像生成。

PNG/JPEG 可通过同一初稿语义门禁；清单中的 diagram 是内部证据蓝图引用，成稿文件可为 kind=illustration 的原始栅格图。生成回执需绑定实际图片 SHA；视觉核查记录需绑定图片、蓝图和尺寸，并覆盖每个节点、连线、端点与图注。多模态模型或人工读取实际图片后填写观察，检查器负责版本、覆盖与坐标范围。它不会从像素中独立证明箭头正确。SVG 路线继续支持额外的可见几何核验。

55 项相关测试通过，包含原始 PNG 无需 SVG 即可通过主模型、结果和来源绑定的用例，以及过期回执、过期视觉审核、遗漏连线、未解决问题和越界端点的拒绝。栅格用例使用合成夹具；本次没有重新调用付费生图模型。前节真实 CESC 记录属于修正之前的 SVG 验收路线。

## 2026-11-19 门禁加固（栅格图与正文语义）

针对一组失败真实验收包暴露的漏检，补齐三个可复用的公共层改进并挂到实际入口：

1. **蓝图→生图请求绑定**（`manuscript_generation.py`）。付费前由 `study_io.py image` 校验：请求必须绑定冻结执行证据契约的 canonical graph（`--graph` 逐字节等于 `expected()` 生成的图），`semantics` 块由蓝图确定性推导（边为 list-of-lists，JSON 往返稳定），prompt 由宿主从蓝图 + 受限样式/焦点枚举渲染并逐字比对。样式/焦点是枚举或 canonical 节点 id，不存在自由文本样式串，因此“把 Q/K 各连到 S 和 mean(K)”“把加法节点直连最终输出”之类的中文改线在付费调用前就被拒。错误 instance/bag_shared、遗漏 V→S、缩放后同一 x 跳连、单 Add 等反例被覆盖。

2. **独立视觉复核**（`manuscript_visual_review.py` / `manuscript_raster_review.py` / `scripts/manuscript_visual_review.py`）。起草同一会话不得自写 visual_review。宿主入口在隔离原生会话中用 `variant:none` 分两步：先盲读原图得到 `observations`，再逐节点/边与图契约比对；门禁验证每个 passed 节点/边引用真实盲读 observation、维度转换与 canonical 一致（如 `32→1556` vs `32→1536` 直接阻塞）、方向与坐标一致、多余/未匹配节点边与 uncertain/unresolved 都阻塞。回执对整个评估 payload（含 observations/comparison/坐标/caption）做 HMAC，密钥来自私有 `opencode-password`/环境引用，不进仓库/日志。超时后写 `review-state.json` 保留 native session/message IDs 与 observations，先核对复用再续 compare，不另开会话重费。

3. **正文派生数值**（`manuscript_derived.py`）。宿主 `evidence` 命令从冻结原始结果 CSV（原始十进制，非显示舍入）逐条生成绑定轮次/指标/比较双方/分母/精度的可粘贴派生句（`derived.md`/`derived.json`）。摘要/正文/图注中的任何百分比（中文百分之、个百分点、阿拉伯数字与百分号、换种说法）都必须逐字落在某条派生句内，否则 `derived_unregistered_percentage`；中文普通小数（如 MAE 为零点一三）也被全文数值检查覆盖，但不以“例/实例/样本”等普通词误伤。

门禁中配图规划 Skill 版本 0.5.0。相关工程回归见 `tests/test_manuscript_guard_hardening.py`、`tests/test_raster_method_review.py`（各反例含真实错提示词、旧 forged passed 原图、伪独立、篡改凭证、错误维度/缺线、混用分母、中文数字，及正确 PNG/JPEG 与正确派生句可通过）。真实独立视觉负例（历史错图）在 `/data/bxn/PathoReason-dev/acceptance/cesc-guard-hardening-20261119/` 完成：盲读模型独立读出上投影为 `32→1556`（canonical `32→1536`），比对阶段标 blocked，门禁确定性阻止通过。正确空白 CESC 验收留待外层审查与部署后另开窗口；付费生图与完整真实视觉验收未在本次重跑。

## 2026-11-19 多面板方法图、三处数值与可复算请求档案

针对上一轮 CESC 真实验收暴露的问题，补齐并可挂到实际入口：

1. **确定性分面板契约**（`manuscript_panels.py`）。冻结契约新增可选 `method_figure_layout`（`panels` 或 `single`，缺省 `single`）；仅已支持 `linear-context-abmil/1` 按语义角色切四块（输入缩放与 QKV、上下文统计与分母、残差与 Add、AB-MIL 池化与回归头）。每条真实有向边（含 `source`/`locator`）恰好属于一个面板，整组 union 严格等于 full graph；跨面板节点作桥保留相同 id 与标签，不新增虚拟边。统计面板 B 用显式行序消除交叉（`bag_shared` 把 `query` 放 `shared_query` 左侧同一行）。helper `panel_mode_enabled(root, ref)` 统一读取冻结契约，evidence/付费/门禁共用。每面板图带 `panel`/`tag`/`parent_graph_sha256` 与 mode/main_condition。

2. **付费入口与门禁精确绑定**（`study_io.py image`、`check_figures`、`check_semantics`）。面板子图在付费前与派生 canonical 面板图**精确比较**（非端点集合）；未进 panels 契约的面板被拒。门禁支持完整 group：每面板独立图片＋相邻编号图注，同父图、精确全覆盖、编号稳定；单幅全图在面板模式被拒；旧单图/显式 SVG 回读不变。

3. **面板宿主档案**（`check_raster → check_panel_generation_archive`）。面板原图须绑定可复算的付费请求：`candidate.request_sha256` 直接定位数据根 `generation-requests/<project>/requests/<sha>.json`，核验请求原字节哈希、候选 `candidate.json` 字节哈希、候选图 `sha256`、绑定 blueprint（面板图）哈希、父图与 panel identity、请求 prompt 与候选 prompt、provider/model，以及参考 PNG 经 `references/<sha>.png` 档案解析；`review.caption_sha256` 须等于当前面板图注。缺档/换档/错图注/候选字节不匹配均阻塞；项目侧请求移动不影响验收。

4. **三处派生数值**（`manuscript_derived.py`）。摘要、正文、图注各自独立对照同一原始 CSV Decimal 注册表逐字校验，正文正确不能掩盖摘要/图注裸值。`numeric` 子命令在无图时仍先检查全部文本并定位、给出合规提示；建议仅在数值唯一匹配某条 canonical 句时给出完整宿主句（附“请按该原句的轮次/条件确认”），多义或不在任何句内时不猜条件。

5. **请求留存**（`manuscript_generation_archive.py`）。付费前把 bound `request.json` 精确原字节按 SHA 排他原子存档（永不覆盖；同输出编号已付费后拒绝重复付费，不同输出的合法新生图各自成档）；生命周期追加写入 `events/<sha>.jsonl`，失败记录保留；未登记项目原流程不变。

工程回归见 `tests/test_manuscript_panels.py`（真实 CLI `panels`/`numeric` 路径、完整 group 通过、单图/漏面板/多面板/错桥维度/串用复核/错图注/缺档/换档失败、旧 v1 回读、三处数值定位）。本轮为合成夹具，未调用付费生图或模型；真实验收由外层另行发起。

## 2026-11-19 面板几何 lanes-v2（冻结选项，旧默认保持可验证）

针对 CESC 真实首图复盘中暴露的布局问题（A 首图盲审把同行近邻误判为边、B 构图参考因 `_pinned_rows` 把 kmean/kv/Q 横排出现回向与交叉、C 两个入 Add 箭头紧邻、D 的 `encode→pool` 直箭杆被框外重复维度字打断），仅优化已支持 `linear-context-abmil/1` 的面板布局，不改科学方向/终点/标签或门禁等级：

1. **冻结几何选项**（`manuscript_panels.py`）。契约新增可选 `method_panel_geometry`：缺省/`"canonical"` 完全保留旧 `_pinned_rows` 几何（实例面板逐字节不变，历史面板组可复验），`"lanes-v2"` 为显式 opt-in。`method_panel_geometry(contract)` 在 `canonical_panels`（evidence/付费 genrequest/正式门禁共用）单一读取；未知值拒绝，非受支持适配器用 lanes-v2 拒绝。每面板图仅在 lanes-v2 下带 `semantics.panel_geometry="lanes-v2"`，`verify_panel_graph` 要求面板几何与派生面板一致，跨几何面板被拒。

2. **lanes-v2 显式坐标**（仅移动节点，id/label/边/`source`/`locator` 全部逐字保留）。A：`features/scale/norm` 在中行 `[0,1]/[1,1]/[2,1]`，`K/V/Q` `[3,0]/[3,1]/[3,2]`，`kmean/kv` `[4,0]/[4,1]`，Q 无同行下游。B（instance）：`kmean/query/kv` `[0,0]/[0,1]/[0,2]`，`denominator/numerator` `[1,0]/[1,2]`，`divide` `[2,1]`。B（bag_shared）：`query/shared_query` 同中行 `[0,1]/[1,1]`，`kmean/kv` `[1,0]/[1,2]`，`denominator/numerator` `[2,0]/[2,2]`，`divide` `[3,1]`——`query→shared_query` 为短水平折入，不穿越 S。C：`scale` 置于 Add 同列下方 `[2,2]`，scaled x 自下向上进入 Add，`project/residual_scale` 主线自左进入 Add 不同边框。D：`attention` 在 `encode/pool` 之间上方 `[2,0]`，`add/encode/pool/head/output` 保持下排主线，`encode→pool` 直接水平。

3. **bag_shared 分割缺陷修复**。`shared_query` 加入 B 的 sink 集（仅在该节点存在时生效，instance 无此节点故实例分图不变）；真实 derived canonical bag_shared 现覆盖全部 25 条边，`query→shared_query` 不再 `panel_edge_unassigned`；lanes-v2/canonical 两种几何下 bag_shared 均无单元格碰撞。

4. **盲读与提示词约束**（`manuscript_visual_review.py`、`manuscript_generation.py`）。盲读明确：只在沿连续箭杆追到箭头时才报告有向边，同一行近邻不算连线，纯近似转折/坐标不确定不等于边不确定；方向、箭头终点或标签归属的疑问仍判不确定。lanes-v2 面板的比较提示额外声明不要因同行近邻或框外文字/近线当作新节点/新标签/新连接。lanes-v2 面板生成 brief 不再打印框外“仅本面板出现的量”维度行（各节点标签已自含维度），并要求不得把维度当作框外新文字或新连接；canonical 默认 brief 逐字不变。

工程回归见 `tests/test_manuscript_panels.py` 新增：默认即 canonical 且未知几何拒绝、lanes-v2 实例逐坐标、lanes-v2 与 canonical 结构互等、真实 bag_shared 25 边全覆盖与路由零穿越（`query→shared_query` 不穿 kv 框）、bag_shared 在两种几何下自验、lanes-v2 面板 brief 去框外维度行、lanes-v2 整组正式门禁通过。合成参考样图 `/tmp/opencode/refs/*.png`（程序渲染，非付费生成）用于人工核对 A–D 与 bag_shared-B。本轮为隔离 worktree 合成夹具，未改运行配置/研究材料，未调用付费生图或模型，未提交；是否冻结部署由当前验收结果决定。


## 2026-11-19 默认面板渲染、无 shell 预检与生产档案收紧

针对 CESC 实际运行中反复出现的只读 shell 权限中断和逐面板手工编排问题，新增两项默认入口并收紧面板付费档案：

1. **无 shell 只读预检**。普通读取/检索回到原生 read/glob/grep。稿件 `check`、`numeric` 与面板 job `status` 通过既有 dialogue bridge 的 typed `pathoreason_dialogue_preflight` 提供，只接受当前 turn_id/grant 与 `manuscript/` 内的 manuscript/manifest/caption/output；项目、阶段和执行范围全部取自当前 turn，不能传 project_id、任意命令或路径。`dialogue` scope、显式 read deny、非 manuscript 阶段和 symlink/traversal 均拒绝；numeric 可从 manifest 图注做同一三处数值检查，不读取无关项目文件。普通 CLI 与正式门禁共用同一验证函数。

2. **宿主面板渲染 job**。`scripts/manuscript_figures.py render-panels` 复用 `panels` 的 canonical 图/图注/请求准备、`study_io.generate_image` 与 `manuscript_visual_review.py`。job 与锁位于部署可信数据根的 `panel-renders/<project>/<冻结组哈希>/`，绑定唯一项目相对稿件输出；不持久化运行时 cfg、provider 或凭据。首次 job 冻结累积 `--max-image-calls` 与每面板上限（默认 5），重跑只能省略或重复相同值，不能用新输出重置；CLI 付费确认只是对既有用户范围的确认，不是提权。已独立通过的原始面板字节直接复用；只有 `blocked` 且签名/档案/图注均已认证的终端视觉阻断，才为该面板追加候选。未知/歧义派发、provider failed、缺参考或损坏档案保持 blocked/reconcilable，绝不自动重付；review transport 失败只恢复同一 review 状态。初始 review 身份由第一次派发固定，CLI resume 不改成新调用 turn。

3. **生产档案严格绑定**。面板 route 现在必须同时具备：请求 `reference_receipt.png_sha256`、唯一 `reference_images` 与宿主 reference 档案、provider candidate 的完整 `sources`、恰一个 `role=reference_image` 且 `reference_image_count=1`、reference SHA 一致、每个请求来源在 provider sources 中同路径同哈希、规范化 `config.provider/model` 与候选一致，以及请求/candidate/原图/图注/父图/panel identity 绑定。缺任一字段不再被 legacy 省略绕过；单图/显式 SVG 历史路径保持原检查。`study_io.generate_image` 在建档后把不可变归档 request 交给 provider（路径已绝对化），使门禁验证的字节就是实际消费的字节；既有 CESC 档案无需改写即可继续复验。

工程回归新增 `tests/test_manuscript_panel_render.py` 与 `tests/test_manuscript_preflight.py`，并扩展 `tests/test_manuscript_panels.py` 的生产形状 reference/source 用例。全部使用合成夹具与 fake provider，不调用付费生图或视觉模型；真实空白 CESC 验收仍留待部署后另开窗口。
