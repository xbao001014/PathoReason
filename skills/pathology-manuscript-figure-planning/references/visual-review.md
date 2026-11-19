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
