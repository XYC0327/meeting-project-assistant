import json
from urllib.parse import urlsplit
from openai import AsyncOpenAI, AuthenticationError, RateLimitError, APITimeoutError, APIConnectionError, APIStatusError
from app.core.config import settings
from app.core.errors import AppError
from app.schemas.minutes import Minutes
from .prompt import RULES

def provider_options(base_url, model):
    # Apply vendor parameters only to the official DeepSeek endpoint.
    if urlsplit(base_url).hostname != 'api.deepseek.com':
        return {}
    options = {'response_format': {'type': 'json_object'}, 'max_tokens': 8192}
    if model in ('deepseek-flash', 'deepseek-v4-pro'):
        options['extra_body'] = {'thinking': {'type': 'disabled'}}
    return options

async def extract(segments, meeting_date):
    if not settings.llm_api_key or settings.llm_api_key == 'your-api-key' or not settings.llm_model:
        raise AppError('缺少模型配置，请填写 backend/.env 的 LLM_API_KEY、LLM_MODEL（及服务需要的 LLM_BASE_URL），然后重启后端。', 503)
    try:
        async with AsyncOpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url,
                               timeout=settings.llm_timeout_seconds, max_retries=0) as client:
            response = await client.chat.completions.create(
                model=settings.llm_model,
                **provider_options(settings.llm_base_url, settings.llm_model),
                messages=[{'role': 'system', 'content': RULES},
                          {'role': 'system', 'content': '输出 JSON，必须符合以下 JSON Schema：' + json.dumps(Minutes.model_json_schema(), ensure_ascii=False)
                           + '\n空结果 JSON 示例（仅用于展示结构，不得代替实际分析）：'
                           + '{"summary":"会议讨论内容概括","decisions":[],"open_questions":[],"action_items":[]}'},
                          {'role': 'user', 'content': json.dumps({'data': {'meeting_date': meeting_date, 'segments': segments}}, ensure_ascii=False)}])
        reason = getattr(response.choices[0], 'finish_reason', None) if response.choices else None
        if reason == 'length':
            raise AppError('模型输出超过长度限制，结果不完整。请缩短会议原文后重试；旧结果已保留。', 502)
        if reason in ('content_filter', 'insufficient_system_resource', 'aborted'):
            raise AppError('模型服务未完成本次输出，请检查输入或稍后重试；旧结果已保留。', 502)
        content = response.choices[0].message.content if response.choices else None
        if not content or not content.strip():
            raise AppError('模型返回空内容，请重试或检查模型配置。', 502)
        return Minutes.model_validate_json(content)
    except AuthenticationError:
        raise AppError('模型鉴权失败，请检查 backend/.env 的密钥与地址。', 502)
    except RateLimitError:
        raise AppError('模型限流或额度不足，请稍后重试并检查账户额度。', 429)
    except APITimeoutError:
        raise AppError('模型请求超时，旧结果已保留，请重试。', 504)
    except APIConnectionError:
        raise AppError('无法连接模型服务，请检查网络及 LLM_BASE_URL。', 502)
    except APIStatusError:
        raise AppError('模型服务拒绝请求，请检查模型名称、接口地址和服务能力。', 502)
    except (ValueError, IndexError, TypeError):
        raise AppError('模型返回的 JSON 或字段不符合契约，请重试或更换模型。', 502)
