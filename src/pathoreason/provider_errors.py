"""Classify native provider failures into safe codes; never expose raw error bodies."""
import json


def provider_error_code(error):
    text=(error if isinstance(error,str) else json.dumps(error,ensure_ascii=False,default=str))[:32768].lower()
    if any(term in text for term in ('insufficient_quota','exceeded your current quota','quota_exceeded','quota exceeded','allocationquota','arrearage')):
        return 'runtime_provider_quota_exceeded'
    if any(term in text for term in ('rate_limit_exceeded','rate limit','too many requests','throttling','requests per minute','tokens per minute')):
        return 'runtime_provider_rate_limited'
    return None


PROVIDER_MESSAGES={
    'runtime_provider_quota_exceeded':'模型提供商返回额度超限，已停止自动重试。请核对当前模型提供商的账户余额、可用额度及模型调用额度；若使用阿里云百炼，请在百炼控制台核对。具体额度类型以提供商记录为准。PathoReason 项目回合/工作时间与提供商额度独立，追加项目额度不能解除此错误。处理后可继续任务，已有成果和消耗保留。',
    'runtime_provider_rate_limited':'模型提供商返回请求限流，已停止自动重试。请稍后继续，或在提供商控制台核对请求频率、每分钟 token 与并发限制。追加 PathoReason 项目额度不能解除限流；已有成果和消耗保留。',
    'runtime_retry_blocked':'模型提供商请求失败，已停止自动重试。此历史记录未保存具体原因，可能涉及提供商额度、限流或服务异常。请按报错时间核对提供商控制台；百炼额度超限需检查账户及模型调用额度，追加 PathoReason 项目回合/工作时间不能解除。已有成果和消耗保留。',
}
