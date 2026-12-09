# 图件自动核验

初稿和科学修订有图时，使用 `pathoreason.figure-manifest/2`。每图提供 `artifact_id`、`figure_number`、`file`（项目相对路径）、`kind`、`caption`、`sha256` 和非空的 `sources`（每项为 `{"path":"…","sha256":"…"}`）。`kind` 使用 `plot`、`diagram`、`tissue`、`illustration` 或 `composite`。总清单保留 `artifact_ids`，与图件材料逐项对应。无图时用空列表并说明原因。

正文在实际使用处以独立 Markdown 段落内嵌相对路径，例如 `![说明](figures/figure-1.svg)`。在图片上一段或下一段放完整图注，中间只留空行。图注用 `Figure 1.`、`Figure S1.` 或 `图 1.` 等开头。清单填写正文同一图注。使用具体项目源文件及实际字节的 SHA-256，每幅图单独绑定。登记前运行：

```sh
python scripts/manuscript_figures.py check --project PROJECT --manuscript manuscript/draft.md --manifest manuscript/figure_manifest.json
```

预检无写入。修正返回的具体错误再登记；平台会从正式审核材料和项目文件重新核验。已登记的候选保留其字节，返工使用新路径。

## 方法图的结构证据与成图

逐条从实际执行方案、模型代码和必要的过程产物提取连接。分支点分别写出来源和去向，沿着每个输入核对缩放、归一化、残差相加、汇聚与最终输出。核对包装层是否替换底层分类器或改变输出单位。记录连线对应的源文件和具体行、字段或步骤。边的科学依据仍需按源文件审查。 比较独立训练的模型时，分开绘制各自的聚合器、预测头和输出；只有执行证据明确共享同一个模块时才汇入同一节点。逐项核对图注所说的分支与节点数量。

创建图 JSON。设置 `"layout":"compact"` 按实际节点宽度压缩空列。每个节点提供短标签和整数网格坐标 `[列, 行]`，相邻节点之间可跨列或跨行，坐标范围为 0–12。节点 ID 用小写字母、数字和单下划线。每条边分别提供 `from`、`to`、`source` 和 `locator`：

```json
{
  "layout": "compact",
  "nodes": {
    "features": {"label":"Input features","at":[0,0]},
    "pool": {"label":"Aggregate\ninstances","at":[1,0]}
  },
  "edges": [
    {"from":"features","to":"pool","source":"inputs/executed_model.py","locator":"forward, lines 30–34"}
  ]
}
```

方法图默认按宿主配置调用生图模型并保留原始 PNG/JPEG。graph.json 作为蓝图绑定主模型及连线语义，按 [语义核验](semantic-validation.md) 绑定生成回执与实际成图视觉核查。生图请求必须绑定宿主生成的 canonical graph（与冻结执行证据契约一致），由 study_io.py image 在付费调用前校验 prompt 中的确定性语义简报；样式说明只能包裹简报、不得复述任何节点维度/变体/边/公式。用户明确开启 SVG 后，可用 `python scripts/manuscript_figures.py diagram --enable-svg-generation --graph PATH --svg PATH` 生成可编辑 SVG。图件清单中设 `kind: "diagram"`，并添加 `"diagram":{"path":"…","sha256":"…"}` 绑定该 JSON。所有边的 `source` 必须出现在该图的 `sources`。SVG 必须是渲染器的原始输出。核验会复算绘制树，逐条验证实际箭杆、箭头、起点和终点；透明辅助线的 ID 无法替代可见几何。若版面拥挤，调整图 JSON 的网格与换行，然后重出新版本。

栅格方法图的独立视觉复核由宿主入口生成，见 [独立视觉复核](visual-review.md)。生成正文的同一会话不得自行编写并放行 visual_review JSON；回执须绑定原图字节、图契约、生成提示词、复核协议/模型/上下文版本，并对完整评估 payload 做宿主签名。视觉模型先盲读原图得到 observation，再独立与图契约比对，未匹配/缺失/多余边或看不到的节点都必须阻塞。

## 数据图布局

定量图先按 [源结果到正文与成图的复核](../../baseline-comparison-writing/references/source-to-display-review.md)
检查源定位、实际估计量、分区/分母、对照及差值/区间方向，再核对绘图输入、代码、
实际点位和轴变换。不等距数值不能按数组位置等距画成连续线性轴；对数/断轴/分类轴
按其声明的变换检查。图注说明已有误差条和重复单位。低维点表、绘图过程及科学
内容核查记录沿用当前 figure_audit；几何、文件预检和科学核查的覆盖范围分别说明。

在实际输出尺寸用渲染器测量文字边界。曲线配在险表时，让图表共享时间轴、范围与刻度，按真实时间定位计数。逐列检查计数中心与刻度的像素位置，给首末列留空。为标题、全局图例和分面标题分配独立高度，测量它们的边界是否相交。把布局检查结果和对应图件 SHA-256 纳入 `figure_audit`，再检查实际成图。Matplotlib 图可调用 `pathoreason.figure_layout.check_at_risk` 与 `check_text_clearance`，用实际渲染对象得到检查记录。来源核验与布局核验各自记录。

模型计算图与结果条件自动核验见 [执行证据语义核验](semantic-validation.md)。在已有版本、链接和几何核验基础上，按宿主固定的语义契约核对主候选、必要输入、任务头、结果主键和估计量。

## 多面板方法图的门禁

当冻结证据契约设置 `method_figure_layout: panels`（仅 `linear-context-abmil/1` 等已支持适配器）时，初稿/科学门禁按面板组核验：

- 每面板一张独立 raster 原图、独立图注与独立 artifact，正文以图 1A–D 呈现；每幅图为独立 Markdown 图片段落，后接相邻、编号匹配（`图 1A.`）且与清单原文一致的图注。门禁只验同父图（`parent_graph_sha256` 一致）、精确全覆盖（每面板恰好一次、无多余/重复）、编号稳定，不强制共享一段图注。
- 每面板 `diagram` 子图必须与派生 canonical 面板图**精确相等**（节点 id/标签/几何 + 每条边 `source`/`locator`），而非仅比对端点集合。
- 面板原图的生成回执须绑定宿主不可变请求档案：`candidate.request_sha256` 直接定位 `generation-requests/<project>/requests/<sha>.json`，核验请求原字节哈希、候选 `candidate.json` 字节哈希、候选图 `sha256`、绑定 blueprint（面板图）哈希、父图与 panel identity、请求 prompt 与候选 prompt、规范化 `config.provider`/`config.model`、且请求与候选 provider/model 一致。provider 实际读取的 `sources` 必须与请求来源逐项同哈希；必须恰有一个 `role=reference_image`、`reference_image_count=1`，其 SHA 等于请求绑定的 `reference_receipt.png_sha256`，并能从宿主 `references/<sha>.png` 档案解析。缺参考回执、缺 provider sources、reference 数量/哈希不符、缺档/换档/错图注/候选字节或图为空都阻塞；项目侧请求被移动不影响验收。单幅全图在面板模式下被拒（`panel_figure_required`）。
- 面板默认通过宿主 `render-panels` 生成；它复用已独立通过的原始面板，只在已认证终端视觉阻断后按冻结的每面板上限和显式累积上限重试单个面板。未发现这些字段的历史冻结契约继续按 `single`/`canonical` 读取；新支持的复杂方法蓝图默认提案冻结 `panels` + `lanes-v2`。
- 未设置该键的契约保持旧单图/显式 SVG 回读，不新增约束。

普通读取/检索用原生 read/glob/grep。初稿阶段优先用 typed `pathoreason_dialogue_preflight operation=check`（manuscript 与 manifest 均须在 `manuscript/` 内）；数值文本用 `operation=numeric`（可带 `manuscript/` 内 manifest 以校验图注），摘要/正文/图注各自独立，未登记即 blocked。宿主 CLI 的 `check`/`numeric` 与正式门禁共用同一验证实现，便于离线复验。
