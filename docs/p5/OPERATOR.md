# PathoReason 正式试验操作说明

本页说明正式研究入口与工具。当前任务的阶段、成果、授权和剩余额度以目标部署的界面及账本为准；历史验收记录不代表所有新项目均已通过，也不要求用户另开窗口才能开展已有授权的工作。

## 入口与运行环境

源码、运行数据和端口以当前 checkout 的 `pathoreason.settings.settings()` 及每轮注入的 `deployment_context_json` 为准。开发与稳定部署彼此独立；不要按旧文档的 8520/8522 猜测当前服务，或向另一个部署登记本项目成果。`scripts/study_io.py` 自动读取当前 checkout 的端口和数据根。外部访问与 SSH 转发见 [交付运维](CLIENT_DELIVERY.md)，已有正确转发可直接沿用。

左侧“新建项目” → 选择研究项目或论文驱动研究 → 填写目标及初始额度 → 创建。创建只分配独立项目；发送后按当前项目选定的提供商、模型及思考设置执行。迁移的 Skill 可按研究类别和流程选取。

普通旧项目继续只读解释或独立合成验证。正式研究使用新项目预算，不重置服务器原 12/12 验收账本。本机 Codex 仍只用于本机开发；不能用它代替服务器验收。

以下示例中的 `PATHOREASON_REPOSITORY`、`PATHOREASON_PYTHON`、`PATHOREASON_WORKSPACE` 分别取自本轮 `deployment_context_json` 的 repository、python、workspace。使用当前部署的工具；依赖不足时在本项目独立环境准备，不按旧示例借用另一部署的虚拟环境。已有本地数据直接查验文件，查询数据接口时再加载对应接口 Skill。

## 模型与操作授权

模型额度分别记录应用回合、Agent 工作时间与总历时；当前新回合按已有计时协议扣除记录到的工具/等待时间，历史口径不回写。每回合可有多个模型步骤，不等同于供应商调用次数或货币额度。默认表单值是可修改建议，提交后生效。训练/GPU、图像额度和供应商费用分别核对，不随 Agent 额度自动扩张。

正式研究启用迁移 Skill、文件查阅和原生工具。输入区“权限”按钮设置当前对话的逐次确认、自动批准或自定义工具规则，仅作用于后续回合。自动批准将四类工具设为允许，个别限制使用自定义；历史混合策略按兼容规则读取。执行中不能保存设置。需要询问的操作显示具体内容，提供“仅允许本次 / 本会话同类操作 / 拒绝”。“本会话同类操作”仅在原生请求提供匹配范围时出现，范围可展开查看；不代表永久授权，切回逐次确认不会自动撤销已授予的会话规则。未知审批回执保留为 dispatching，不自动重放。停止生成只终止模型回合，不能假称后台研究已停止；先检查训练 PID/启动身份和研究账本。

此入口使用服务器现有用户权限和 OpenCode 操作确认，不是新的 OS 级隔离沙箱。原研究执行器的隔离证明、冻结合同、完整矩阵、预算、后续回合确认及科学/作者门禁仍须执行。不能通过任意 bash 绕过原执行器来冒称已满足原科研流程。

## 数据接口

当前服务使用接口 2.0：X-AiData-Key 鉴权、PageIndex/PageSize 分页。先读取
skills/pathology-data-api/SKILL.md 及无凭据协议摘要；密钥只由 helper 在进程内读取。
config/p5/data-source.json 与 study_io.py data 保留历史 Limit 协议，不能作为当前完整采集入口。

在已授权的正式项目范围内，按真实疾病字典身份编写 plans/data-queries-vNEW.json，再运行：

```bash
"$PATHOREASON_PYTHON" "$PATHOREASON_REPOSITORY/skills/pathology-data-api/scripts/fetch_pages.py" --project PROJECT_ID --plan plans/data-queries-vNEW.json --output inputs/source-vNEW
```

查询计划、分页完成和中断核对规则见 helper 参考。FilePath/FeaturePath 可能为空；
非空路径也不证明可读、可训练或具备真实坐标。图表能力按
[接口与图件匹配](../../.agents/skills/pathology-mil-paper-figures/references/api-capability-matching.md)
核验，实际接口抽查与实现边界见 [本次记录](DATA_FIGURE_CAPABILITY_MATCHING.md)。

## 原有 Skill 与业务执行

13 个原 Skill 连同脚本、参考材料、模板和许可证迁入 `.agents/skills/`；现有结果解读 Skill 留在 `skills/results-explanation`。OpenCode 显式注册两目录。原始逐文件摘要在 `config/p5/skill-migration.json`；`config/pathology_figure_skills.json` 是新 checkout 的明确修订，原 manifest 另存，未改旧实验指纹。

按当前冻结研究流程选用模块：数据与任务定义、方法准备、比较/改进实验、统计解释和稿件交付。方法比较等路线不强制增加创新阶段；旧项目保留原流程。ARS 保留 WORKFLOW.md 的阶段与作者门禁，将运行时工具映射到 OpenCode。科学示意图入口只采用 Seedream；历史 OpenRouter/Gemini 示例不是当前调用配置。Skill 可加载不证明其全部可选依赖已安装或真实研究流程已验收。

可复用引擎仍在 `/home/bxn/projects/auto-research`，只读使用。新项目生成自己的 `compute.json`，存储目录全部指向 `本轮实际 workspace`；默认 GPU 仅继承服务器配置作为候选，不等于获得使用授权。实际训练前核对设备 UUID/空闲状态、冻结研究协议和明确预算，使用原执行器的正常准备/门禁路径。

调用旧引擎 Python 时显式设置：

```bash
export PYTHONDONTWRITEBYTECODE=1
export AUTORESEARCH_COMPUTE_CONFIG="$PATHOREASON_WORKSPACE/compute.json"
```

`compute.json` 初始 `real_training_authorized=false`。后续窗口在具体协议获确认后按原流程准备新研究；不恢复已停止实验，不修改旧特征或冻结证据。稿件运行根要指向新 checkout 中迁移后的 Skill 和私有 Seedream 配置，不能因旧路径存在就继续写入旧实验。

## Seedream

私有配置：`/home/bxn/.config/pathoreason/image-generation.json`，权限 600；沿用服务器旧配置快照中的 `doubao-seedream-5-0-flash-260915` 和凭据。源快照未修改。凭据不进入 Git、公开接口、原生提示词或命令行参数。

在工作区保存请求 JSON，字段只有 `prompt`、`sources`（工作区内方法/实现证据的相对路径）、可选 `reference_images`。不能将患者原始材料提交到图像服务。确认一次图像请求后：

```bash
"$PATHOREASON_PYTHON" "$PATHOREASON_REPOSITORY/scripts/study_io.py" image --project PROJECT_ID --request figures/request-v1.json --output figures/method-v1
```

适配器单次生成、无自动重试、独占新目录；保存请求绑定、候选原图与回执。DeepSeek 的文字描述不等于看过图片，实际视觉复核与作者审核独立进行。概念图不得代替真实组织图像、注意力图或测量结果。

## 工作台成果登记

完成输出后显式登记，保留源文件原字节：

```bash
"$PATHOREASON_PYTHON" "$PATHOREASON_REPOSITORY/scripts/study_io.py" publish --project PROJECT_ID --file outputs/report.md --title '研究报告'
```

只接受 outputs/、figures/、manuscript/ 中的结果文件，默认不公开 inputs/ 的患者记录。复制为不可变成果文件并生成引用 ID；同路径内容变化创建新成果，不覆盖旧版本。正式成果使用独立 formal_study 来源类型，不伪装成合成 MIL。生成/登记不构成科学审核通过。

工作台展示已登记成果与模型预算。原业务运行阶段和结果仍以实际执行器回执/账本为准；尚未验收的真实流程不能依据 Agent 文字自动标为完成。

## 排版工具与依赖

本项目独立工具路径在 `.tools/manuscript-path.json`；服务启动时自动加载。手工命令可执行 `export PATH="$PATHOREASON_REPOSITORY/.tools/manuscript/.TinyTeX/bin/x86_64-linux:$PATHOREASON_REPOSITORY/.tools/manuscript/pandoc-3.13/bin:$PATH"`。latexmk/Pandoc 无研究数据编译已通过；可选 WSI、PDF 渲染与图结构依赖的未安装项见 ENTRY_VALIDATION.md，按实际研究路径补齐。

运行接口参照 [OpenCode 权限](https://opencode.ai/docs/permissions/)、[Skill](https://opencode.ai/docs/skills/) 和 [Server](https://opencode.ai/docs/server/)，本次以已安装版本原生 /doc 为准；图像协议参照 [火山方舟图像 API](https://docs.volcengine.com/docs/ark/image-generation-api?lang=en)。这些文档不构成本项目真实调用已经通过的证据。


## FXio 玻片读取（2026-10-31）

2026-10-31 的验收曾使用 FXio 0.1.2（`from wsi import open_wsi`）读取真实 ZYP/MRXS 元信息、区域和缩略图。新研究先检查当前部署或任务环境的 WSI 后端及其格式支持；历史安装记录不代表当前可用。调用、依赖恢复与安装证据见 [FXio 环境说明](FXIO.md)。元信息清单写入当前项目 inputs/，图件和报告分别写入 figures/、outputs/，原切片只读。

## 数据查询页面（2026-11-06）

左侧数据查询支持直接预览 10 类接口，无需启动研究模型；保存快照绑定当前项目，带入研究对话会追加可编辑草稿。最近查询保留 30 分钟，项目快照持久保存；路径与热点图输入按实际证据检查。功能、限制与验证见 [数据查询模块](DATA_BROWSER.md)。
