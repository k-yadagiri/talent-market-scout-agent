"""LLM factory + a small helper for reliable structured output."""
from typing import Type, TypeVar

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, ValidationError

import config

T = TypeVar("T", bound=BaseModel)


class StructuredOutputError(Exception):
    """The model kept returning output that did not match the schema."""


def get_llm():
    """Return a LangChain chat model. Provider/model come from env (.env), so the agent code
    never mentions a vendor. Default: Anthropic Claude. Also supports OpenAI (pip install langchain-openai)."""
    provider, model = config.llm_provider(), config.llm_model()
    extra = {}
    if config.env("LLM_TEMPERATURE"):
        extra["temperature"] = float(config.env("LLM_TEMPERATURE"))
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(model=model or "claude-sonnet-5-5", max_tokens=4096,
                             max_retries=3, timeout=90, **extra)
    if provider == "openai":
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as exc:
            raise RuntimeError("LLM_PROVIDER=openai needs: pip install langchain-openai") from exc
        return ChatOpenAI(model=model or "gpt-4o", max_retries=3, timeout=90, **extra)
    raise RuntimeError(f"Unsupported LLM_PROVIDER '{provider}'. Use 'anthropic' or 'openai'.")


def invoke_structured(llm, schema: Type[T], messages: list, attempts: int = 3) -> T:
    """Call the model with a Pydantic schema. If the output is malformed, tell the model what was
    wrong and retry (up to `attempts`). This is the 'retry on malformed output' requirement."""
    # Anthropic: use native JSON-schema structured output (forced tool-calling is not supported
    # on newer Claude models). Other providers use their default method.
    kwargs = {"method": "json_schema"} if type(llm).__module__.startswith("langchain_anthropic") else {}
    structured = llm.with_structured_output(schema, **kwargs)
    msgs = list(messages)
    last: Exception | None = None
    for _ in range(attempts):
        try:
            out = structured.invoke(msgs)
            if out is None:
                raise ValueError("model returned no structured output")
            if isinstance(out, dict):
                out = schema.model_validate(out)
            return out
        except (ValidationError, OutputParserException, ValueError) as exc:
            last = exc
            msgs = list(messages) + [HumanMessage(
                f"Your previous answer was invalid ({str(exc)[:300]}). "
                f"Return a valid object that exactly matches the schema.")]
    raise StructuredOutputError(f"{schema.__name__}: {last}")
