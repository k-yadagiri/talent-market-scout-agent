"""LLM factory + a small helper for reliable structured output."""
from typing import Type, TypeVar

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, ValidationError

import config

T = TypeVar("T", bound=BaseModel)


class StructuredOutputError(Exception):
    """The model kept returning output that did not match the schema."""


DEFAULT_MODELS = {"anthropic": "claude-sonnet-5-5", "openai": "gpt-4o", "gemini": "gemini-2.5-flash"}


def get_llm():
    """Return a LangChain chat model. Provider/model come from env (.env), so the agent code
    never mentions a vendor. LLM_PROVIDER = anthropic (default) | openai | gemini.
    Every provider returns a standard LangChain chat model, so bind_tools() and
    with_structured_output() work the same way for all of them."""
    provider = config.llm_provider()
    if provider not in DEFAULT_MODELS:
        raise RuntimeError(f"Unsupported LLM_PROVIDER '{provider}'. Use 'anthropic', 'openai' or 'gemini'.")
    model = config.llm_model() or DEFAULT_MODELS[provider]
    extra = {}
    if config.env("LLM_TEMPERATURE"):
        extra["temperature"] = float(config.env("LLM_TEMPERATURE"))

    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(model=model, max_tokens=4096, max_retries=3, timeout=90, **extra)
    if provider == "openai":
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as exc:
            raise RuntimeError("LLM_PROVIDER=openai needs: pip install langchain-openai") from exc
        return ChatOpenAI(model=model, max_retries=3, timeout=90, **extra)
    # provider == "gemini": Google Gemini through the LangChain Google GenAI integration
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError as exc:
        raise RuntimeError("LLM_PROVIDER=gemini needs: pip install langchain-google-genai") from exc
    api_key = config.env("GOOGLE_API_KEY") or None   # None -> the library's own lookup / clear error
    return ChatGoogleGenerativeAI(model=model, api_key=api_key, retries=3, request_timeout=90, **extra)


def structured_kwargs(llm) -> dict:
    """Anthropic: use native JSON-schema structured output (forced tool-calling is not supported on
    newer Claude models). OpenAI and Gemini already default to JSON-schema output."""
    return {"method": "json_schema"} if type(llm).__module__.startswith("langchain_anthropic") else {}


def invoke_structured(llm, schema: Type[T], messages: list, attempts: int = 3) -> T:
    """Call the model with a Pydantic schema. If the output is malformed, tell the model what was
    wrong and retry (up to `attempts`). This is the 'retry on malformed output' requirement."""
    structured = llm.with_structured_output(schema, **structured_kwargs(llm))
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
