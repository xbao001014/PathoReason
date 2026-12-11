# Tailscale 交付与后续开发

交付案例：胃间叶源性肿瘤探索实验。交付入口 `http://100.84.214.106:8520/`，使用者先连接已获访问授权的 Tailscale 网络。应用同时保留 `127.0.0.1:8520` 供内部工具及原 SSH 转发；只绑定这两个地址，不绑定 `0.0.0.0` 或局域网网卡。OpenCode 8522 仅监听本机。这里的 HTTP 运行在 Tailscale 加密网络内；本轮不修改 tailnet ACL，不开启公网 Funnel。

## 固定部署与开发位置

| 用途 | 代码 | 数据 | 分支 / 端口 |
|---|---|---|---|
| 稳定交付 | `/home/bxn/projects/PathoReason` | `/data/bxn/PathoReason` | `release/client-20261106`；应用 8520、引擎 8522 |
| 开发与验收 | `/home/bxn/worktrees/PathoReason-dev` | `/data/bxn/PathoReason-dev` | `PathoReason`；应用 8526、引擎 8528，仅本机 |

本次交付准备完成后，后续工程修改、依赖安装、构建与调试均在开发目录进行。交付目录禁止日常编辑、直接 pull 或覆盖 dist。`main` 继续保留原初始化基线；发布不依赖 main。交付标签 `v0.6.43-client.1`，功能基线 `15098cf`；交付补丁增加显式网络监听、配置化路径与运维脚本。

两个环境有独立 Python 环境、前端产物、数据库、项目目录、原生状态、控制锁和日志。既有共享工具/数据只读引用，不复制或重启旧实验。开发副本的私有 OpenCode 配置将 MCP、Skill 路径指向开发目录。研究模型、训练、生图的既有额度不因部署扩大；本次验收不发起研究推理。

这是同一 Unix 用户下的应用环境分离，不是操作系统级多租户沙箱；原生工具权限仍沿用平台原有语义。应用无新增多用户角色体系，访问范围由 Tailscale 网络访问策略控制。

## 案例保全

唯一交付项目 `prj_f07d49680a6b475d91f2451260ca2040`，保留 10 条对话记录（包含原归档/删除状态）、280 项登记成果，以及任务、训练、稿件审核、预算、来源链和原生会话标识。未重写研究内容、路径、批准或消耗。数据库导出逐表筛选，并验证保留行字节摘要、外键与 SQLite 完整性；其他项目不出现在交付数据库中。原研究文件不删除。

交付前完整保全目录：`/data/bxn/PathoReason-delivery-backups/20261106T071946Z/`，权限 700。`full.sqlite3` 是原全部项目一致性数据库，`client.sqlite3` 是交付初始化数据库，`client.receipt.json` 是逐表导出回执；关联项目、训练、成果、运行数据一并复制。`snapshot.json` 记录 280 项成果 SHA 校验。原生数据库分别做一致性备份；同服务器的外部只读数据集保留原引用。

## 日常运行与备份

当前账号 crontab 每分钟运行 `scripts/delivery_watchdog.py`，只启动身份核对后缺失的本部署服务；重启主机后也会执行。每晚服务器时间 03:15（CST / UTC+8）执行 `scripts/backup_delivery.py`。监护与备份日志位于 `runtime/control/delivery-watchdog.log`、`delivery-backup.log`。

备份位于 `/data/bxn/PathoReason-delivery-backups/nightly/`。SQLite 一致性备份、所有关联目录、原生数据库副本和登记成果 SHA 检查完成后才写 `complete.json`；研究活动中或复制期间平台发生变化则保留不完整目录并报错，不冒称成功。未变化的备份文件仅在不同备份之间使用硬链接，绝不与在线数据硬链接。没有自动删除历史备份的规则，应按磁盘容量安排后续留存策略。

维护前先创建 `/data/bxn/PathoReason/runtime/control/delivery-maintenance`，暂停监护自动启动。核对平台回合、目标、原生会话、训练、权限派发均无未决执行，再执行 `scripts/service.py stop-app`。正常上线后检查服务与数据，再移除维护标记。停止应用不代表训练停止，不对运行中的科研任务直接发布。

## 发布后续版本

1. 开发目录完成变更、合适的工程/集成验收与提交；真实模型验证另遵循已批准范围与预算。
2. 在开发环境准备候选发布包和独立前端构建，记录提交、锁文件及 SHA；不要让开发构建覆盖交付 assets。
3. 确认空闲、保存当前一致性备份、设置维护标记后，将通过验收的提交发布到交付分支。同步对应构建和经审阅的配置变更，涉及数据库结构变化先验证迁移兼容性。
4. 启动交付应用，验证 Tailscale 地址、案例、对话、稿件/图表下载和关键接口，生成新的交付标签，再移除维护标记。

回退优先恢复兼容代码和前端，不得用旧数据库覆盖甲方使用后产生的新数据。恢复完整数据快照属于单独的灾难恢复操作，须审阅差异及原生状态，不能直接运行备份中的旧 PID 控制文件。Git 推送仍通过已登录的本机 HTTPS 中转，服务器没有新增 GitHub 凭据。

## 验证范围

已完成网络白名单/同源限制、监听失败清理、数据库筛选与未知表拒绝、服务/权限/数据接口相关工程回归；真实案例保留数据与 280 项成果 SHA 校验。浏览器和开发实例的最终验证回执随交付存档。没有新增模型推理、付费生图、训练或作者批准；服务器及开发者 Tailscale 节点的访问通过不能替代甲方终端实际连通性确认。

### 2026-11-06 最终验收补充

- 120 项相关后端工程测试通过；TypeScript 与 Vite 构建通过。前端 UUID v4 改用 getRandomValues，修复 HTTP Tailscale 地址下 randomUUID 不可用导致的空白页；禁用原生 randomUUID 的开发浏览器和 1000 个格式/唯一性检查通过。
- 从开发者的另一台 Tailscale 节点访问真实交付地址，1440 与 390 宽度的工作台、数据查询通过，无页面异常、横向溢出或浏览器验收写请求。PDF、PNG、Markdown、JSON 的真实下载 SHA 匹配；280 项登记文件的 SHA 均匹配。
- 交付前已有案例行逐条保持原值。上线后另出现一条新建后删除的空会话及其删除记录，按新业务数据保留；未用初始化数据库覆盖它们。
- 开发应用 8526、独立原生引擎 8528 和空数据库已运行；23 项 Skill 的实际原生位置与正文匹配开发目录。核验工具已支持私有 OpenCode 配置路径。
- 首次夜间备份脚本实际运行通过，回执在 nightly/20261106T072513Z/complete.json；监护与每日 03:15 CST 备份已写入当前账号 crontab。交付引擎 PID 3293916 在本次发布期间未重启。
- 截图、下载及保全回执归档于交付前备份目录；发布源码、前端与 Git 标签另归档于 /data/bxn/PathoReason/releases/v0.6.43-client.1。

## 双提供商设置更新（0.6.44）

连接与模型设置现支持 DeepSeek 官方/阿里云百炼切换及 Key 更换，操作及验证边界见 [配置指南](PROVIDER_PROFILES.md)。模型凭据改为两个部署各自的 runtime/providers 私有目录；当前均保持官方，百炼 Key 待甲方填写。本次因凭据注入与提供商配置方式变化，在空闲确认后重新加载交付原生引擎，保留原会话和案例数据。v0.6.43-client.1 和上文原生 PID 属于前次发布记录；新交付标签为 v0.6.44-client.1。


## CESC 案例展示迁入（2026-11-09）

交付版现同时展示胃间叶源性肿瘤与 `prj_cesc_reading`「CESC 成果解读」。刷新页面，在左侧选择 CESC，再进入研究工作台。24 项成果包括原论文 PDF、方法图、结果图、5 份历史模型解读，以及新接入的真实切片总览/ROI、两轮性能汇总、120 单元完整结果、注册比较区间、论文正文/源码包、参考文献、作者清单与校验材料。可先打开「CESC 案例成果导览与交付说明」了解范围。新展示附件来自旧成果，不是本次新生成的科学成果。

恢复源为交付前的完整一致性备份 `20261106T071946Z/full.sqlite3` 中仅属于 CESC 的记录：6 条历史会话（含原删除/归档状态）、6 个回合（5 完成、1 中断）及其上下文、事件、预算和来源。通常可见两条未删除会话；不把已删除会话重新展示。原 10 项成果保持索引与内容不变，追加 14 项来源可核验的展示附件。所有原始 ID、原生会话绑定、历史失败、消耗和审核状态保留。没有重新启动旧训练、调用模型、访问封存测试集或批准稿件。

研究口径：正向案例指开发集上的平均误差下降及实例上下文最低开发准入通过。保留原 `goal_achieved_dev=false`、未完成独立科学审核、稿件待最终确认及 `submission_ready=false`。工作台原「已完成开发单元 60」对应其绑定的一轮复验；新增汇总表覆盖 A/B 两轮共 120 单元，两者统计范围不同。没有把旧 showcase 的模拟推进状态移植为真实任务状态。

工程方式：`scripts/export_client_database.py` 先筛选单项目；新增 `scripts/import_project_database.py` 对同构数据库做单事务增量导入，已有同主键行仅允许完全相同，冲突整批回滚；不使用 REPLACE，不覆盖交付数据库。先在交付数据库副本上演练，再检查业务/原生任务空闲，设置维护标记并停止应用，备份后导入；完成后启动应用并移除维护标记。模型引擎与双方模型配置未改动。

导入工具默认只演练并回滚，`--apply` 才实际写入；仅用于离线目标，使用前必须按本手册核对原生任务、研究目标、训练及应用状态。工具不迁移文件或原生会话，不能将数据库导入成功等同于所有依赖就绪。新增 6 项导入测试及原导出 2 项测试通过；实际数据库副本演练、旧行逐条保全、来源哈希/原生会话/旧流程修订核对、24 项 HTTP 下载 SHA 校验与桌面/手机工作台预览检查通过。

迁入前完整备份：`/data/bxn/PathoReason-delivery-backups/nightly/20261109T083413Z`。详细证据在 `/data/bxn/PathoReason/acceptance/cesc-delivery-20261109/`，包括导出、演练、迁入前数据库、导入回执、旧行摘要、文件清单及浏览器检查。已有甲方数据逐行保留。

展示继续通过原有只读来源路径及 SHA 检查访问旧成果。另在 `/data/bxn/PathoReason/artifacts/prj_cesc_reading/import-20261109/` 保存全部 24 项附件字节、来源清单、CESC 导出数据库及旧实验定义快照，随现有夜间备份一起保全。不要删除或修改原引用目录；未来迁到另一台服务器时，需要恢复相应来源路径或显式迁移引用，不能仅复制数据库。原始大切片、训练特征和检查点未重复复制。

### CESC 新工作台格式

2026-11-09 后续更新（0.6.45）：CESC 已由旧成果卡片页切入当前新版工作台，入口不变。七个页签及历史结果矩阵、论文/四图预览和原审阅历史已接入；详情见 [新工作台适配](WORKBENCH_OUTCOMES.md#历史案例使用新版工作台2026-11-09)。原24项文件及数据库研究记录保持不变。


## 开发案例副本（2026-11-12）

用户要求将 CESC 也复制到 dev。开发数据 `/data/bxn/PathoReason-dev` 中新增 `prj_cesc_reading`，保留 6 条历史对话（含归档/删除状态）、6 个历史回合、24 项成果及原研究/审核状态。入口是开发应用 8526，本机 SSH 转发可用 `http://localhost:18526/`。通常可见两条未删除对话。

从交付库一致性快照筛选单项目，先在 dev 库副本演练。首次严格 Schema 校验拒绝写入：来源含一个空的旧迁移表 `goal_context_recoveries_legacy`，另有 `goal_context_recoveries` 同结构不同 DDL 文本。仅在导出副本移除空旧表并按目标 DDL 重建空表，所有业务行不变，在线库结构不改；之后演练及实际增量导入均通过，新增404行。

复制项目目录与成果目录（独立 inode，不与交付可写目录共用）；同服务器旧 auto-research 证据仍只读引用，全部24项附件字节的既有快照随成果目录一并复制。6条会话的实时工作目录改到 dev。原生会话按单会话范围复制 session/message/part/event_sequence/event 等相关行，不复制交付凭据或其他项目；仅 session 当前 directory/path 映射到 dev，历史消息/事件字节保留原样（历史路径仍是当时记录）。开发原生引擎独立重启，17条原生消息读取及目录绑定核对通过；交付服务未重启。

空闲检查后暂停开发应用/引擎，备份两库，再导入；离线失败恢复机制保留。既有开发库记录、双方提供商配置、交付 CESC 各表行均核对保全。24项成果通过开发 HTTP 下载逐一校验 SHA；新版工作台与交付成果投影一致，120单元、四图、零缺失提示。未新增模型调用、训练、作者批准或预算。

本地浏览器经 Tailscale 转发的首次首页加载18秒超时；延长等待后桌面概览、轮次/指标、120→15单元筛选及候选/图件入口通过，ROI 图片加载时再次发生转发超时。服务器本地完整附件 HTTP 校验通过，网络浏览失败如实保留，不能宣称三宽度全流程通过。验收目录 `/data/bxn/PathoReason-dev/acceptance/cesc-copy-20261112/` 保存源/目标备份、原生范围快照、结构适配、导入和验证回执。


## 交付版代码同步回开发版（2026-11-26）

按用户要求，将交付分支 `release/client-20261106` 的 `f7d1c267af7b104e84983aa4250ab7bc740b0b85` 合并到开发分支 `PathoReason`。开发原 HEAD `d582047` 保存在 `backup/dev-before-client-sync-20261126`。源码、Skill、脚本、契约、依赖锁与前端源文件对齐交付版，保留开发环境独立配置、模型凭据和研究数据。

开发应用 8526 更新为 `0.6.69-p5-training-goal-handoff`，本机已有 SSH 转发入口 `http://localhost:18526/`。前端重新构建，36 个原生工作目录刷新后核对通过。开发数据库在同步前一致性备份，启动后逐表核对无变化；交付应用、引擎和正在运行的训练保持原进程。本次同步代码，不导入交付研究账本，不恢复研究任务或调整额度。

验证日志、数据库备份和进程核对回执：`/data/bxn/PathoReason-dev/acceptance/client-sync-20261126/`。工程回归结果以其中 `pytest.log` 为准；首页、静态资源、项目列表及 CESC 成果接口已通过现有转发进行只读 HTTP 检查。

最终相关工程回归：56 通过、1 跳过；前端 TypeScript/Vite 构建通过。无新增模型行为或科学验收。


## 2026-12-11 development delivery

Release source follows the committed PathoReason branch; deployment config, credentials, native identities and delivery data stay isolated. No development projects are imported. The pre-release delivery database, files and native databases are backed up, then the new schema is rehearsed on a database copy. Existing rows and registered artifact SHA values are checked after startup.

`historical_project_notices` is an optional deployment-only map from pre-existing project IDs to explicit compatibility notices. It annotates the project list, conversation and workbench/map projections without changing historical workflow, training, approvals, budgets or scientific evidence. Missing typed task/graph history is marked unavailable; no history is fabricated or retroactively executed. Newly created projects do not inherit the marker.

The backup helper now recognizes `budget_exhausted` as a terminal training-attempt state. Running and unknown attempts continue to block backup. Rollback uses the retained source/build and config backup, never replaces the live database with an older snapshot. Browser acceptance results and the delivery tag are recorded in the release receipt after deployment.


### 2026-12-11 candidate verification

The original full run recorded 1443 passing tests, six skips and 18 failures. PDF extraction depended on application PYTHONPATH in its child process; it now runs the exact extractor file with Python isolation. Digest and reasoning mocks were stale after task/provider routing; their expectations were updated while preserving the legacy creation digest. Segmentation fixtures require the adapter-pinned shapely 2.2.0, installed only in the development validation environment. The production fast-cache reserve remains unchanged; final tests used a fresh /dev/shm temporary directory instead of assuming more than 64 GiB free on the root filesystem.

Final affected regression: 121 passed, one environmental skip. TypeScript/Vite build passed. A consistent copy of delivery data accepted 19 new tables while all rows in its 61 existing tables stayed byte-equivalent; the five visible historical projects rendered workbench/map projections with scoped notices. This proves engineering compatibility, not a new scientific or model-behavior acceptance. Actual delivery UI acceptance is recorded separately after deployment. Candidate tag: v2026.12.11-client.1.
