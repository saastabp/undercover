"""The model the agents run on, on OpenRouter."""

import os

from langchain_openai import ChatOpenAI
from pydantic import SecretStr

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash"
# Enough backoff (0.5s doubling to 8s, about 42 to 55s in all) to ride out
# OpenRouter's per-minute rate limits.
MODEL_RETRIES = 10
MODEL_TIMEOUT = 60


def model() -> ChatOpenAI:
    """Return the model named in ``MODEL_NAME``, or DeepSeek V4.1 Flash by default.

    Returns
    -------
    ChatOpenAI
        The model on OpenRouter. The default model has low reasoning effort, and
        OpenRouter sends it only to providers that support every parameter sent.
        A call times out after ``MODEL_TIMEOUT`` seconds, and a refused, failed or
        timed-out call is retried up to ``MODEL_RETRIES`` times.
    """
    name = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if name else "low",
        extra_body=None if name else {"provider": {"require_parameters": True}},
        timeout=MODEL_TIMEOUT,
        max_retries=MODEL_RETRIES,
    )
