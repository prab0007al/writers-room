import json
import sys
import time
from pathlib import Path
from typing import TypeVar

import litellm
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

load_dotenv()
litellm.drop_params = True

T = TypeVar("T", bound=BaseModel)
LOG = Path("data/runs.jsonl")
LOG.parent.mkdir(exist_ok=True)

# Minimum seconds between calls, per provider (keeps free-tier rate limits happy).
MIN_GAP_S = {"gemini": 7.0, "groq": 3.0, "mistral": 1.5, "openrouter": 3.5}
_last_call: dict[str, float] = {}

# A single request that takes longer than this is treated as a network failure.
REQUEST_TIMEOUT_S = 45
RATE_LIMIT_WAIT_S = 30
MAX_RATE_LIMIT_FAILURES = 3

# Errors that are usually temporary: bad connection, timeout, provider overloaded.
# Built with getattr so a missing name in some litellm version cannot crash the import.
TRANSIENT_ERRORS = tuple(
    getattr(litellm, name)
    for name in (
        "Timeout",
        "APIConnectionError",
        "ServiceUnavailableError",
        "InternalServerError",
    )
    if hasattr(litellm, name)
)


def _throttle(model: str) -> None:
    provider = model.split("/", maxsplit=1)[0]
    wait = MIN_GAP_S.get(provider, 0.0) - (
        time.time() - _last_call.get(provider, 0.0)
    )
    if wait > 0:
        time.sleep(wait)
    _last_call[provider] = time.time()


def _json_slice(text: str) -> str:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end < start:
        raise ValueError("Response does not contain a JSON object")
    return text[start : end + 1]


def _log(row: dict[str, object]) -> None:
    with LOG.open("a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(row) + "\n")
    try:
        from . import store

        store.log_call(row)
    except Exception as error:
        print(
            f"[call-log] MongoDB logging failed ({type(error).__name__}); "
            "the JSONL log was written.",
            file=sys.stderr,
        )


def _failure_row(
    run_id: str,
    agent: str,
    model: str,
    call_no: int,
    started_at: float,
    error: str,
) -> dict[str, object]:
    return {
        "run_id": run_id,
        "agent": agent,
        "model": model,
        "attempt": call_no,
        "input_tokens": 0,
        "output_tokens": 0,
        "est_cost_usd": 0.0,
        "latency_s": round(time.time() - started_at, 2),
        "valid_json": False,
        "error": error[:500],
        "ts": time.time(),
    }


def call_llm(
    agent: str,
    system: str,
    user: str,
    schema: type[T],
    model: str,
    run_id: str,
    max_tokens: int = 3000,
    retries: int = 2,
    network_retries: int = 4,
) -> T:
    """Call a model and return a validated `schema` object.

    retries          -> extra attempts when the reply is not valid JSON for the schema.
    network_retries  -> extra attempts for timeouts / dropped connections / overloaded
                        providers. These do NOT use up the JSON-validation retries.
    """
    if not model:
        raise ValueError("model must be a non-empty LiteLLM model name")
    if max_tokens <= 0:
        raise ValueError("max_tokens must be greater than zero")
    if retries < 0 or network_retries < 0:
        raise ValueError("retries cannot be negative")

    system_prompt = (
        f"{system}\n\nReturn ONLY valid JSON matching this JSON schema, "
        f"no prose, no markdown fences:\n"
        f"{json.dumps(schema.model_json_schema())}"
    )
    prompt = user

    validation_attempt = 0   # how many replies we have received and rejected
    network_failures = 0
    rate_limit_failures = 0
    call_no = 0              # every request we send, for the log

    while validation_attempt <= retries:
        _throttle(model)
        call_no += 1
        started_at = time.time()
        try:
            # num_retries=0 on purpose: our own loop does the waiting and logs every try.
            response = litellm.completion(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_object"},
                max_tokens=max_tokens,
                timeout=REQUEST_TIMEOUT_S,
                num_retries=0,
            )
        except litellm.RateLimitError:
            _log(_failure_row(run_id, agent, model, call_no, started_at, "rate_limited"))
            rate_limit_failures += 1
            if rate_limit_failures > MAX_RATE_LIMIT_FAILURES:
                raise RuntimeError(
                    f"{agent}: still rate limited by {model} after "
                    f"{rate_limit_failures} tries. Wait a few minutes, or check your "
                    "limits in the provider's console."
                )
            print(
                f"[{agent}] rate limited, waiting {RATE_LIMIT_WAIT_S}s "
                f"({rate_limit_failures}/{MAX_RATE_LIMIT_FAILURES})"
            )
            time.sleep(RATE_LIMIT_WAIT_S)
            continue
        except TRANSIENT_ERRORS as error:
            _log(
                _failure_row(
                    run_id,
                    agent,
                    model,
                    call_no,
                    started_at,
                    f"{type(error).__name__}: {error}",
                )
            )
            network_failures += 1
            if network_failures > network_retries:
                raise RuntimeError(
                    f"{agent}: {model} failed {network_failures} times "
                    f"({type(error).__name__}). Check your internet connection, "
                    "VPN/proxy or firewall, or try a mobile hotspot."
                ) from error
            wait = min(5 * 2 ** (network_failures - 1), 30)
            print(
                f"[{agent}] network error ({type(error).__name__}), "
                f"retrying in {wait}s ({network_failures}/{network_retries})"
            )
            time.sleep(wait)
            continue

        latency = time.time() - started_at
        text = response.choices[0].message.content or ""
        usage = response.usage

        cost_error = None
        try:
            estimated_cost = litellm.completion_cost(completion_response=response)
        except Exception as error:  # model missing from LiteLLM's price table
            estimated_cost = 0.0
            cost_error = f"{type(error).__name__}: {error}"[:500]

        try:
            parsed = schema.model_validate_json(_json_slice(text))
        except (ValidationError, ValueError) as error:
            parsed = None
            validation_error = str(error)[:500]
        else:
            validation_error = None

        _log(
            {
                "run_id": run_id,
                "agent": agent,
                "model": model,
                "attempt": call_no,
                "input_tokens": usage.prompt_tokens if usage else 0,
                "output_tokens": usage.completion_tokens if usage else 0,
                "est_cost_usd": estimated_cost,
                "cost_error": cost_error,
                "latency_s": round(latency, 2),
                "valid_json": validation_error is None,
                "error": validation_error,
                "ts": time.time(),
            }
        )

        if parsed is not None:
            return parsed

        validation_attempt += 1
        print(f"[{agent}] invalid JSON, retrying ({validation_attempt}/{retries})")
        prompt = (
            f"{user}\n\nYour previous reply was invalid: {validation_error}\n"
            "Return corrected JSON only."
        )

    raise RuntimeError(f"{agent}: no valid output after {retries + 1} replies")