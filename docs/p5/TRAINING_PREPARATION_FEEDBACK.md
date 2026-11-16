# 训练准备与模型额度反馈（2026-11-16）

## 失败证据

交付胃部任务 4 次 prepare 均传项目相对路径。canonical 同时将“非绝对路径 / 父目录跳转 / 符号链接”报成 training_path_must_not_traverse_links，Agent 因而错误归因执行器。只读重放确认：plans/training-plan-v2.json 被拒，同一文件的完整项目路径通过路径检查。该计划还引用未登记的完整 snapshot_id，并在 36 个单元中使用不支持的 {inputs:config}。这些都是准备契约问题，不能从先前 preflight 或模型总结推断完整矩阵已经可执行。

2026-11-16 09:08（CST）百炼返回 “You exceeded your current quota”，平台此前仅记录 runtime_retry_blocked。随后出现成功调用；本次没有访问账单账户，不判断当前余额或具体限额种类。

## 公共修复

- plan_path 接受项目内绝对路径或相对当前项目 workspace 的路径。先保留词法路径检查，再检查项目边界、父目录跳转、所有父目录/文件符号链接和文件字节。输入文件仍需绝对路径。不 resolve 链接后掩盖原路径。
- 区分 training_absolute_path_required、training_parent_traversal_forbidden 和 training_path_must_not_traverse_links。
- prepare 在读取环境大树或创建实验之前拦截未知参数占位符，仅支持 {inputs}/{output}/{device}。错误绑定单元 ID，工具反馈明确 manifest 包含 files/dependencies/parameters，参数不会自动合并到模型配置。
- 快照未登记时提示从真实 task inspect/freeze 回执复制完整 ID；不根据前缀猜测。更新 training-execution Skill 的恢复步骤和输入说明，不代改研究文件。
- 原生 retry 状态和终态错误分类为提供商额度超限、请求限流或原有通用错误。只保存安全错误码，不展示原生响应、Key、请求体。仍停止自动重试，保留已产生输出和消耗。
- 前端及目标阻塞摘要说明提供商控制台处理入口，以及提供商额度与项目回合/工作时间的区别。历史 runtime_retry_blocked 未保存具体原因，展示限定说明，不改写历史错误为已确认的额度类型。

## 验证

- 99 项相关工程检查通过；1 项需显式 PATHOREASON_TEST_TORCH_PYTHON 的 Torch 集成检查跳过。覆盖相对/绝对路径幂等、目录跳转和链接拒绝、无效占位符不创建实验、失败反馈、原生错误分类、停止重试、目标阻塞原因和敏感信息不落入公开记录。
- TypeScript/Vite 构建通过，9 组浏览器夹具覆盖 1440/390/320px × 额度超限/限流/历史通用错误，无横向溢出、页面异常或真实写请求。
- 隔离 OpenCode + 本机模拟提供商接口分别返回 quota/rate-limit 429；各仅收到 1 次请求，原生 retry 状态分类正确，零付费调用。隔离进程已退出。
- 19 个 dev 原生目录中的 Skill 缓存核对通过；源码存在、原生缓存生效与模型行为分别记录。
- dev 真实 DeepSeek 官方 V4 Pro 验收通过：1 回合，132.587 秒 Agent 时间；草稿 exp_842c4749ad844e66a43f48225a47cba6，2 单元、未授权、零执行尝试。见 acceptance/training-feedback-20261116/live-result.json。合成项目、最多4回合/480秒 Agent 时间/420秒单回合历时；模型创建标准库任务，先故意提交不支持的占位符，再依工具反馈修订，通过相对路径 prepare。没有真实患者输入、训练执行或批准。前序环境调用漏传幂等键的失败也保留。

## 发布与恢复

版本 0.6.50-p5-training-feedback，交付标签 v0.6.50-client.1。开发验证后挑入独立交付候选，核对构建；确认交付空闲、完整备份并设置维护标记后发布，刷新原生 Skill 缓存并重启应用。模型引擎进程不重启。发布前后核对数据库及研究文件，源码与静态包可独立回退，禁止用旧数据库覆盖新使用记录。

真实研究计划通过原项目的正常 Agent 消息进行后续修订，沿用已有预算和数据/科学边界；不由开发助手改写研究材料，不自动批准或启动训练。实际接续结果以交付 acceptance/training-feedback-20261116 的回执为准。
