"""LLM 调用封装（OpenAI SDK → DeepSeek 兼容接口）。

- 用 python-dotenv 加载 server/.env，再从 os.environ 读取：
  LLM_BASE_URL（默认 https://api.deepseek.com）、LLM_API_KEY、LLM_MODEL（默认 deepseek-chat）
- 未配置 LLM_API_KEY 时 is_llm_configured() 为 False，由 mock_engine 兜底
- chat_json：JSON 模式调用，接口不支持 response_format 时去掉该参数重试一次
- chat_stream：流式调用，逐段 yield delta.content
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Iterator

from dotenv import load_dotenv

SERVER_DIR = Path(__file__).resolve().parent.parent
load_dotenv(SERVER_DIR / ".env")

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"
REQUEST_TIMEOUT = 40

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)


def get_api_key() -> str:
    return (os.environ.get("LLM_API_KEY") or "").strip()


def get_base_url() -> str:
    return (os.environ.get("LLM_BASE_URL") or "").strip() or DEFAULT_BASE_URL


def get_model() -> str:
    return (os.environ.get("LLM_MODEL") or "").strip() or DEFAULT_MODEL


def is_llm_configured() -> bool:
    """是否配置了可用的 API Key（没有则走本地 mock 引擎）。"""
    return bool(get_api_key())


def source_name() -> str:
    """接口契约里的 llm / source 字段：mock 或配置的模型名。"""
    return get_model() if is_llm_configured() else "mock"


def _client():
    from openai import OpenAI

    return OpenAI(
        api_key=get_api_key(),
        base_url=get_base_url(),
        timeout=REQUEST_TIMEOUT,
        max_retries=1,
    )


def parse_json_loose(text: str) -> dict:
    """容错解析模型输出：取第一个 `{` 到最后一个 `}`，失败再试去围栏后的整段文本。"""
    if not isinstance(text, str):
        raise ValueError("模型返回内容为空")
    raw = text.strip()
    if not raw:
        raise ValueError("模型返回内容为空")

    candidates: list[str] = []
    m = _JSON_BLOCK_RE.search(raw)
    if m:
        candidates.append(m.group(0))
    unfenced = re.sub(r"^```[a-zA-Z0-9_-]*\s*|\s*```$", "", raw).strip()
    if unfenced and unfenced not in candidates:
        candidates.append(unfenced)
    if raw not in candidates:
        candidates.append(raw)

    for cand in candidates:
        try:
            data = json.loads(cand)
        except Exception:
            continue
        if isinstance(data, dict):
            return data
    raise ValueError("模型输出不是合法 JSON")


def _should_retry_without_response_format(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    if isinstance(status, int) and status in (400, 404, 422):
        return True
    text = str(exc).lower()
    return "response_format" in text or "json_object" in text


def chat_json(system: str, user: str) -> dict:
    """JSON 模式调用，返回 dict；接口拒绝 response_format 时去掉该参数重试一次。"""
    client = _client()
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    base_kwargs: dict[str, Any] = {
        "model": get_model(),
        "messages": messages,
        "temperature": 0.1,
    }
    try:
        resp = client.chat.completions.create(
            **base_kwargs,
            response_format={"type": "json_object"},
        )
    except Exception as exc:
        if not _should_retry_without_response_format(exc):
            raise
        # 某些兼容接口不支持 response_format：去掉该参数重试一次
        resp = client.chat.completions.create(**base_kwargs)

    choices = getattr(resp, "choices", None) or []
    content = (choices[0].message.content or "") if choices else ""
    return parse_json_loose(content)


def chat_stream(system: str, user: str) -> Iterator[str]:
    """流式调用，逐段 yield delta.content。"""
    client = _client()
    stream = client.chat.completions.create(
        model=get_model(),
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=0.3,
        stream=True,
    )
    for chunk in stream:
        choices = getattr(chunk, "choices", None) or []
        if not choices:
            continue
        delta = getattr(choices[0], "delta", None)
        content = getattr(delta, "content", None) if delta is not None else None
        if content:
            yield content
