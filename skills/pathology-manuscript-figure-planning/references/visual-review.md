# 独立视觉复核（方法图栅格）

生成正文 draft 的同一会话不得自己写 visual_review JSON 并标 passed。宿主脚本在一个新建的、只读的原生会话中实际盲读原图，再与已核对的图契约比对，并对完整评估 payload 签名，防止把 blocked 改成 passed、补造观察或伪造 reviewer。

## 宿主入口（默认流程可实际调用）

```sh
python scripts/manuscript_visual_review.py \
  --project PROJECT \
  --figure manuscript/figures/method-vN/generation/candidate/original.jpg \
  --blueprint manuscript/evidence-v1/graph.json \
  --candidate manuscript/figures/method-vN/generation/candidate/candidate.json \
  --output manuscript/figures/method-vN/audit \
  --source-conversation CONV_ID --source-turn TURN_ID
```

该脚本复用运行中的 OpenCode 运行时（认证 HTTP `POST /session`、`prompt_async`、`message`），不伪造 `vis_...` 会话 ID 传给不存在的 CLI。它：

- 用真实的 `msg_…` message ID 分两个隔离步骤：先盲读原图得到 `observations`（只读图，不给蓝图），再单独把 observation 与图契约比对得到 `comparison`；
- 复核调用显式使用 `variant:none`（关闭思考）并有有界输出，避免默认思考档耗掉大量推理 token 导致宿主等待超时；
- 每次阶段完成后持久化 `review-state.json`（native session/message IDs、phase、observations），超时后先核对该状态复用已返回的真实观察，不另开会话重费，也不丢失 native IDs；
- 附上原图字节作为 `{type:file,mime,filename,url:data:…;base64}` 的文件 part；
- 保留实际 native session/message IDs、模型、用量与原生附件（native 会把 JPEG 转成 PNG 预览，宿主同时绑定原始提交 SHA 与 native 附件 SHA/尺寸，坐标由宿主换算回原图空间，不让模型猜测缩放）；
- 对完整评估 payload（status、observations、comparison、finding、坐标、caption_status 等都参与）做 HMAC `host_attestation`；
- 失败/超时/解析错误都会先写出 `review-request.json` 与 `failure-receipt.json`，保留现场，绝不因 check_review 抛错而丢掉失败证据，也不输出已存在的版本目录。

签名密钥来自 `PATHOREASON_VISUAL_REVIEW_KEY`，未配置时回退到部署私有的 `runtime/control/opencode-password`；绝不把 secret 写入项目、日志或仓库。

## 门禁比对规则

`check_raster`（初稿语义门禁内）验证：

- 回执 schema 为 `pathoreason.raster-method-review/3`，`vision_capability=multimodal`，协议版本匹配；
- 回执 image_sha256/graph_sha256/prompt_sha256/image_dimensions 与清单及生成回执一致；
- 回执 nonce/review_session_id 与宿主 review-request 一致，且独立于起草会话/回合；
- 每个 passed 节点/边都引用真实盲读 observation，方向与 observation 一致，坐标落在原图范围；比对阶段不能凭蓝图补画盲读中不存在的节点或边；盲读观察到的未匹配/多余节点边、`uncertain` 与 `unresolved` 项都阻塞；
- 节点必须按维度转换核对 canonical 标签（如盲读成 `32→1556` 而 canonical 为 `32→1536` 会阻塞），不能只检查 observation_id 存在；
- 篡改 status/坐标/observation 任一字段都会使签名失效。

视觉提供商工程测试可模拟，但必须与真实视觉验收分开；生产 CLI 不接受 `--reviewer-output` 重放伪造回执。

## 方法图生图请求绑定

付费生图前，`study_io.py image` 会调用 `manuscript_generation.check_generation_request`：请求必须绑定宿主生成的 canonical graph（与冻结执行证据契约逐字节一致），`semantics` 块等于由蓝图确定性推导的语义摘要，prompt 由宿主从蓝图与受限样式/焦点枚举渲染并与请求逐字比对。`style`/`focus` 是受限枚举/节点 id，不存在自由文本样式串；样式不能被用来改线、改维度或改变体。错误的 instance/bag_shared、遗漏 V→S、缩放后同一 x 跳连、单 Add 等均在付费调用前被拦下。请求经 JSON 序列化/读回后语义结构保持可比较（边为 list-of-lists）。

## 构图参考（canonical 方法图）

仅凭提示词生图时，即使标签正确，Q/K/V、分母分子和残差→AB-MIL→回归头的边仍会被反复错接。当请求绑定 canonical 方法图时，宿主在付费前从同一 graph 确定性生成一张 **PNG 构图参考**（`manuscript_raster_reference`，复用 `manuscript_diagram` 的布局/路由原语），作为唯一 `reference_image` 发送：

- 参考由宿主统一建立绑定，写入 `<输出>/reference/composition-reference.png` 和 `reference/receipt.json`（graph/PNG SHA-256、尺寸、逐字 prompt）。它是布局辅助，绝不是最终图，也不是 SVG。
- canonical 路径拒绝调用方自带的 `reference_images`（`raster_reference_images_host_managed`）；通用未绑定概念图仍保留手动参考图路线。
- 请求 prompt 仍是宿主 `render_prompt` 的正文（样式前导、主变体标题、全部节点与有向边），只追加一条固定的“逐字保留附图连线/端点/标签，样式仅作修饰”约束；不要手改、不要另造丢失变体的提示。
- Seedream 原始 PNG/JPEG 仍是唯一正文候选，仍须通过真实独立视觉复核；构图参考不能替代它。任何失败都不得绕开该复核，也不得把参考当作成图打包。
- 若参考本身有连线/标签错误，应修正 canonical graph 与证据后重生成，不得直接改 PNG。

请求与输出目录分离：所有可在付费前失败的校验（语义、参考图拒绝、参考渲染）都在分配输出目录之前完成，失败不留半成品目录。

## 正文派生数值

`derived.json`/`derived.md` 由 `evidence` 命令依据冻结原始结果 CSV（原始十进制，非显示舍入）生成逐条绑定轮次/指标/比较双方/分母/精度的可粘贴派生句。任何摘要/正文/图注中的百分比（中文百分之、百分点、阿拉伯数字与百分号、换种说法）都必须逐字落在某条派生句内；用“例/实例/样本”等普通词叙述不会误伤，但不注册或分母混用会阻塞。不要靠删除所有定量叙述来规避。

## 多面板方法图（确定性分面板契约）

复杂方法图不再交给模型一次画全图，而是由宿主把**同一份** canonical graph 确定性地拆成多个逻辑面板，每面板各自生成一张 Seedream 原始 PNG/JPEG，各自独立复核，稿件以图 1A–D 分组呈现。拆分由冻结契约决定，不可由 Agent 拼写：

- **契约开关**：冻结证据契约（`pathoreason.manuscript-evidence/1`）新增可选 `method_figure_layout`，取值 `panels` 或 `single`；缺省为 `single`（历史单图/显式 SVG 仍可回读）。仅已支持的 `linear-context-abmil/1` 适配器可按语义角色切成四块：输入缩放与 QKV、上下文统计与分母、残差与 Add、AB-MIL 池化与回归头。`panel_mode_enabled` 由同一 helper 通过 root/ref 读取，evidence、付费 genrequest、正式门禁共用同一判断。
- **精确分配**：每条真实有向边（含 `source`/`locator`）恰好属于一个面板，整组 union 严格等于 full graph；跨面板节点作为“桥”保留相同 id 与相同 canonical 标签，不新增虚拟数据边。拥挤统计面板的 B 面板用显式行序 `kmean / query(, shared_query) / kv` 在同一输入行、`denominator` 在 `numerator` 下方、merge 居中，从源头避免交叉；`bag_shared` 变体把 `query` 放在 `shared_query` 左侧同一行。行序只改垂直摆放，不改边和来源。
- **面板图身份**：每张面板图仍为普通 graph，其 `semantics` 至少保留 `mode`/`main_condition` 与 `panel`/`tag`/`parent_graph_sha256`。宿主、`genrequest` 与付费入口对面板子图做**精确 canonical 面板图比较**（节点 id/标签/几何 + 每条边 `source`/`locator`），而非仅比对端点集合；漏/重复/改接/错桥维度/父图哈希不符均在付费前拦下。
- **逐面板审核**：每张面板原图单独生成、单独盲审、单独带 `caption`/`graph`/`receipt`/`hash`，登记为独立 artifact。
- **门禁**：面板模式下稿件须呈现完整 group——每面板一个 Markdown 图片＋相邻、编号匹配（图 1A…D）、原文一致的独立图注；正文可按同一分组章节呈现。门禁只验同父图、精确全覆盖、编号稳定，不强制共享一段图注。单幅全图在面板模式下被拒（`panel_figure_required`）。

默认宿主执行命令（PROJECT 为当前项目；OUTPUT 是稳定、项目相对的稿件目录，重跑不得换路径来重置计数；N 为用户已批准的累积付费图像调用上限）：

```sh
# 默认：宿主准备 canonical 面板组并在已授权付费范围内完成原始出图 + 独立签名复核。
python scripts/manuscript_figures.py render-panels --project PROJECT \
  --output manuscript/figures/method-panels-v1 \
  --max-image-calls N --per-panel-cap 5 --approve-paid-image-calls \
  --source-conversation CONV --source-turn TURN
```

只读状态、稿件检查和数值检查默认走 typed dialogue tool，不启动 shell：

```json
{"turn_id":"TURN","grant":"GRANT","operation":"status","output":"manuscript/figures/method-panels-v1"}
{"turn_id":"TURN","grant":"GRANT","operation":"check","manuscript":"manuscript/v1/draft.md","manifest":"manuscript/figure_manifest.json"}
{"turn_id":"TURN","grant":"GRANT","operation":"numeric","manuscript":"manuscript/v1/draft.md","manifest":"manuscript/figure_manifest.json"}
```

`render-panels` 复用已独立通过的面板原始字节；只有该面板已经收到签名认证的终端视觉阻断时，才会在每面板上限和显式累积 `--max-image-calls N` 内为这一个面板追加候选。缺失/歧义的付费派发或损坏的 provider 档案保持 blocked/reconcilable，绝不自动重付。job 与锁位于部署可信存储（按项目 + 冻结面板组哈希），绑定唯一稿件输出；已有 job 的上限冻结，重跑只能省略或重复相同上限，不能扩大或用新输出重置。CLI 确认只表示既有用户付费范围，不新增授权。

一次 render 命令可能运行数分钟。原生 bash 超时应设在已批准回合墙钟预算之内；若被中断，先调用 typed `operation=status` 核对并恢复同一 job，不要新建输出目录或再次付费。

普通读取/检索用原生 read/glob/grep；稿件 check/numeric/status 用 typed `pathoreason_dialogue_preflight`（当前 turn_id/grant，manuscript/manifest 须在 `manuscript/` 内），不要用 shell 跑这些只读预检。离线维护或诊断需要复验时，才使用同一实现的 CLI fallback：`scripts/manuscript_figures.py check|numeric` 或 `render-panels --status`；它们不是默认工作流。

旧的手工 `panels` → `study_io.py image` → `manuscript_visual_review.py` 路径仅用于兼容/诊断；它不是默认路线，也不能用来绕过 job 上限或重复付费。

历史 CESC 真实四面板档案已用当前严格门禁独立复验（四面板 24 条边、正文 SHA 一致），本轮不得再次调用 provider。

## 付费请求留存（真实产物回执）与三处数值

- `study_io.py image` 在**付费前**把实际发送的 bound `request.json` 精确原字节，按 SHA-256 排他原子复制到部署数据根 `generation-requests/<project>/requests/<sha>.json`（`archive_request_bytes`，永不覆盖；重试同一输出编号在已归档付费后拒绝以免重复付费，不同输出/提示的合法新生图各自成档）。该 SHA 等于 provider 记录的 `candidate.request_sha256`，正式门禁据此直接找档并核验 bytes、候选 SHA、prompt/graph/panel/来源及参考 PNG `reference/receipt` 哈希。生命周期（dispatched/failed/succeeded）写入追加式 `events/<sha>.jsonl`，失败记录保留且不改已归档请求。未登记项目保留原流程。
- 三处百分比（摘要、正文、图注）由同一原始 CSV Decimal 注册表派生；`numeric` 预检与门禁对三处**各自独立**校验，允许正文正确而摘要写裸值的情况被独立拦下。自动 suggestive 仅在数值唯一匹配某条 canonical 句时给出该完整宿主句并附“请按该原句的轮次/条件确认”；数值对应多条或不属于任何句时不猜条件、不推荐改分母。中文“百分之/百分点”与除比较百分比外的普通研究文本（例/实例/样本等）不会误伤。
