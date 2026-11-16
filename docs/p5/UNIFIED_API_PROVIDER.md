# 统一 API 平台接入（2026-11-16）

0.6.52 新增接入方式“统一 API 平台”（gzfxyl-unified），地址固定授权范围为 https://ai-api.gzfxyl.cn/v1，模型 ID 原样使用 deepseek-v4.1-flash-1017 和 glm-5.3-flashx。原 DeepSeek 官方与百炼接入保留，不自动切换正式环境，不复制其他提供商的密钥。

## 使用

打开左下角“连接与模型设置”，选择“统一 API 平台”，地址已预填；选择默认模型、输入该平台 API Key，点击“保存并应用”。密钥按环境单独保存，不回传到浏览器；再次保存时留空保留已有 Key。开发与正式环境分别配置。成功提示只表示配置和原生引擎已加载，实际推理结果以对话回执为准。

应用后在对话输入框的“模型”菜单即可切换两个模型，无需重新填写 Key。新提供商不支持会话原先记住的旧模型时，界面采用当前提供商默认模型。历史目标/冻结配置不改写，也不自动恢复；若要继续原研究，应在输入框选择新模型并发送继续指令，沿用任务范围和已用额度。

输出继续默认 32K，并保留 8K/64K 选项。DeepSeek 提供关闭/低/高/最高思考；GLM 仅提供低/高/最高，后端也拒绝关闭思考。默认思考强度沿用平台 high。两者均继续使用最终答复展示与 reasoning 隔离规则。

## 参数来源与验证边界

- [DeepSeek 官方模型规格](https://api-docs.deepseek.com/quick_start/pricing/)：V4.1 Flash 1017，1M 上下文、384K 最大输出、图像和工具调用。
- [DeepSeek 思考参数](https://api-docs.deepseek.com/guides/thinking_mode/)：thinking.type enabled/disabled，以及 reasoning_effort low/high/max；工具对话保留 reasoning_content 连续性。
- [GLM 官方模型规格及参数](https://docs.z.ai/guides/vlm/glm-5.3-flash)：FlashX 的确切 ID、1M 上下文、128K 最大输出、thinking.type 仅支持 enabled；clear_thinking=false，支持工具流。
- [GLM 模型卡](https://huggingface.co/zai-org/GLM-5.3-Flash)：明确支持 reasoning_effort low/high/max。

以上为上游模型能力，用于有界本地配置，不代表该转发平台已完成长上下文、图像或付费推理验收。两模型使用 @ai-sdk/openai-compatible，经 /v1/chat/completions，隐藏输出 profile 在请求中映射回用户给定的模型 ID。原生输出天花板保持 65536，本轮未扩大项目额度。

服务器对平台 /v1/models 的无密钥只读探测返回 HTTP 401/new_api_error：地址和 TLS 可达，但无法确认模型授权与实际路由。目前没有新平台 Key，因此真实模型行为明确待验证，不使用旧提供商 Key 访问新域名。

## 配置与回退

旧 profiles.json 缺少新接入时只在内存补默认项；GET 不修改活动接入、版本号或文件。首次配置时新增独立 GZFXYL_API_KEY 文件，600 权限，父目录 700；原生配置只引用 PATHOREASON_PROVIDER_API_KEY 环境占位符，API/审计/快照不含密钥。失败回退恢复原 profiles.json 精确字节及原 Key，保留现有独占锁与版本检查。

切换仍要求无活动回合、上下文操作、训练、原生任务及工具审批。waiting_input 和 budget_exhausted 目标属于无执行等待，可以切换，但不改目标状态或请求模板，不自动继续。正式发布仅重启应用；新提供商在用户保存 Key 后由既有受控切换流程重载引擎。

## 验证

- 84 项相关工程回归通过：旧接入兼容、Key 分离与不回传、HTTPS 地址边界、旧文件无写迁移、失败精确回退、等待目标不恢复、模型能力/输出 profile、GLM 禁止 none、两个新模型的平台派发及冻结配置，以及既有服务/上下文/正文投影。
- 隔离 OpenCode 1.18.33 + localhost 模拟端点：11 组（全部思考档与三个输出档），22 次模拟请求、11 次无操作工具调用；验证确切模型 ID、路径、认证头、输出限制、thinking/reasoning_effort/tool_stream、reasoning_content 连续性与隐藏、最终正文。没有付费请求。
- 前端构建通过；1440/390/320 三屏宽覆盖平台/模型选择、密码字段、保存后 Key 清空、不存浏览器持久存储、32K 默认、GLM 无关闭选项、旧模型缓存兼容，以及非 JSON 500 的明确提示。浏览器写请求全部由夹具截获，没有真实配置变更。
- dev 应用重载前后已保存的提供商文件和原生 PID 保持不变。真实平台模型调用、付费计量和科研任务行为待用户配置 Key 后独立验证。

证据目录：dev acceptance/unified-api-20261116；交付 acceptance/unified-api-20261116 与 releases/v0.6.52-client.1。正式发布须备份并核验旧表、研究文件、私有配置和原生进程不变；不自动恢复当前胃癌目标。
