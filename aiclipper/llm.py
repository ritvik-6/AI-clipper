"""Provider calls and response parsing."""

import json
import os
import re
import time

from .config import PROVIDERS
from .usage import record_usage


def call_llm(prompt, provider, model):
    base_url, key_env, _ = PROVIDERS[provider]
    if provider == "anthropic":
        import anthropic
        msg = anthropic.Anthropic().messages.create(
            model=model, max_tokens=2000,
            messages=[{"role": "user", "content": prompt}],
        )
        usage = getattr(msg, "usage", None)
        if usage:
            record_usage(usage.input_tokens, usage.output_tokens, provider, model)
        return "".join(block.text for block in msg.content if block.type == "text")
    from openai import OpenAI
    client = OpenAI(base_url=base_url, api_key=os.environ.get(key_env, "ollama") if key_env else "ollama")
    response = client.chat.completions.create(
        model=model, temperature=0.3,
        messages=[{"role": "user", "content": prompt}],
    )
    usage = getattr(response, "usage", None)
    if usage:
        record_usage(usage.prompt_tokens, usage.completion_tokens, provider, model)
    return response.choices[0].message.content


def call_llm_retry(prompt, provider, model, tries=6):
    """Retry on overloaded (503) / rate limit (429) with growing waits."""
    for attempt in range(1, tries + 1):
        try:
            return call_llm(prompt, provider, model)
        except Exception as error:
            message = str(error)
            transient = any(code in message for code in ("503", "429", "500", "502", "504", "overload", "timeout"))
            if not transient or attempt == tries:
                raise
            wait = min(60, 5 * 2 ** (attempt - 1))
            print(f"   LLM busy ({message[:40]}...), retry {attempt}/{tries - 1} in {wait}s")
            time.sleep(wait)


def parse_json_list(text):
    text = re.sub(r"```(?:json)?", "", text).strip()
    start, end = text.find("["), text.rfind("]")
    return json.loads(text[start:end + 1])
