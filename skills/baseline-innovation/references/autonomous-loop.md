# 受总时间约束的自主研究委托

仅在当前可信回合上下文含 HOST AUTONOMOUS INNOVATION DELEGATION 时使用。委托由用户选定基线并提交总运行时间创建，覆盖服务端冻结范围内的新实验及必要 GPU 预实验。普通基线完成、工具自动批准、旧实验授权和本文均不能创建委托。

使用 `pathoreason_dialogue_innovation`，复制当前 turn_id/grant，不输出 grant。`inspect` 返回实际委托、基线指标、目标、轮次和剩余时间。用户建议优先评估；direction_constraint 是明确的方向限制。阅读原始基线实现、证据和历史失败，保持已停止实验停止，不将其自动恢复。

## 每轮推进

1. 使用 baseline-innovation 形成有依据的竞争假设和最小判别实验，由 Agent 自己实现、核验并冻结源码。保持患者名单、特征及评价边界；不需要用户重新选择每个范围内方向。
2. 通过现有 training 工具准备具体新实验，随后 innovation `propose`，绑定 experiment_id、当前实验 expected_revision、hypothesis、rationale、可选 parent_round_id。单实验含对照或多个候选时，用 comparison_unit_ids 明确本候选的比较单元；禁止混合不同候选的分数取均值。来源、参数规律、公平性和实际机制读数继续按创新证据契约记录。
3. 调用 innovation `execute`。服务端检查范围并从剩余总时间派生独立子额度，不调用用户 Training authorize，也不自己修改预算。支持 GPU 预实验的正式草案先 training `pilot_prepare`；再对父正式实验调用 innovation execute，实际派发其受限预实验。按真实回执 waiting。预实验完成后 training `pilot_freeze`，inspect 父实验最新修订，再 execute 父实验。已有冻结检查、FP32 与数据隔离规则保留。
4. 训练等待使用普通目标检查点 `waiting`，wait_for.kind=training_run，run_id 必须取实际派发回执。结束当前模型回合，禁止轮询。失败由 Agent 诊断；技术问题仍在原实验使用 training repair，不换实验刷新尝试。假设不获支持进入负结果复盘和新方向。
5. 终态后使用 innovation-checkpoint，核对实际运行、全部必要单元、曲线、指标和原始产物。调用 innovation `review`，提交 conclusion 和 next_action；宿主读取所冻结指标文件并校验运行归属和 SHA，不接受仅用文字给出一个分数。参数或实现变化需说明其科学影响；工程检查和效果分别解释。

## 选择和结束

筛选、对照与确认都使用训练/验证信息，不能读取封存测试选择下一方向。主指标的 file/path/direction 和参照基线在委托中固定。确认实验需有已复盘的筛选父轮次，沿用同一候选代码、环境和参数，另开实际运行，匹配原基线的划分与种子单元。单划分或单种子复核仍保留其证据限制，不声称统计显著或独立泛化。

未设目标时，可在已有真实复盘证据、结果充分且缺少有价值的下一动作时总结。设置目标但未达标时，completed 会被拒绝；继续一个有判别价值的方向，或报告真正无法自主解除的具体阻塞。不能因单轮无提升、短期平台期或候选工程失败把整个目标标完成。

总时间包含规划、环境、排队、训练和分析，不能用新实验、修复、换窗或重复启动重置。规划时利用实际单元耗时，预留确认及总结；`innovation_loop_finalize_with_remaining_time` 表示剩余时间应收尾，不再安排训练。保存报告、最佳可比模型来源、所有失败及限制后，通过原 goal checkpoint 完成。不要进入论文阶段，不把数值阈值通过当作科学审核。

同项目上下文换窗可以由宿主在既有范围内完成，沿用委托、目标和历史消耗。暂停、终止、时间耗尽及未知执行由宿主管理，不靠模型的自述恢复。新数据、患者划分、特征、测试访问或资源扩张交用户决定；不要用自然语言或 shell 绕过委托工具。
