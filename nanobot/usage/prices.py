"""Model pricing table (USD per 1M tokens)."""

from __future__ import annotations

# {model_keyword: {"input": price_per_1M, "output": price_per_1M}}
# We match by substring so "claude-opus-4" covers claude-opus-4-5, claude-opus-4-6, etc.
MODEL_PRICES: dict[str, dict[str, float]] = {
    # Anthropic
    "claude-opus-4": {"input": 15.0, "output": 75.0},
    "claude-sonnet-4": {"input": 3.0, "output": 15.0},
    "claude-haiku-4": {"input": 0.80, "output": 4.0},
    "claude-3-5-sonnet": {"input": 3.0, "output": 15.0},
    "claude-3-5-haiku": {"input": 0.80, "output": 4.0},
    "claude-3-opus": {"input": 15.0, "output": 75.0},
    "claude-3-sonnet": {"input": 3.0, "output": 15.0},
    "claude-3-haiku": {"input": 0.25, "output": 1.25},
    # OpenAI
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "gpt-4o": {"input": 2.50, "output": 10.0},
    "gpt-4-turbo": {"input": 10.0, "output": 30.0},
    "gpt-4": {"input": 30.0, "output": 60.0},
    "gpt-3.5-turbo": {"input": 0.50, "output": 1.50},
    "o1-mini": {"input": 3.0, "output": 12.0},
    "o1-preview": {"input": 15.0, "output": 60.0},
    "o1": {"input": 15.0, "output": 60.0},
    "o3-mini": {"input": 1.10, "output": 4.40},
    "o3": {"input": 10.0, "output": 40.0},
    "o4-mini": {"input": 1.10, "output": 4.40},
    # DeepSeek
    "deepseek-chat": {"input": 0.27, "output": 1.10},
    "deepseek-reasoner": {"input": 0.55, "output": 2.19},
    "deepseek-v3": {"input": 0.27, "output": 1.10},
    # Google Gemini
    "gemini-2.5-pro": {"input": 1.25, "output": 10.0},
    "gemini-2.5-flash": {"input": 0.15, "output": 0.60},
    "gemini-2.0-flash": {"input": 0.10, "output": 0.40},
    "gemini-1.5-pro": {"input": 1.25, "output": 5.0},
    "gemini-1.5-flash": {"input": 0.075, "output": 0.30},
    # Groq (hosted, pricing varies)
    "llama-3.3-70b": {"input": 0.59, "output": 0.79},
    "llama-3.1-8b": {"input": 0.05, "output": 0.08},
    # Meta via providers
    "llama-4-maverick": {"input": 0.50, "output": 0.77},
    "llama-4-scout": {"input": 0.18, "output": 0.33},
}


def lookup_price(
    model: str,
    overrides: dict[str, dict[str, float]] | None = None,
) -> dict[str, float] | None:
    """Find pricing for a model name. Returns {"input": ..., "output": ...} or None.

    Checks overrides first, then matches by substring against the built-in table.
    Longer keyword matches win (so "claude-opus-4" beats "claude-3" for "claude-opus-4-6").
    """
    model_lower = model.lower()

    # Strip provider prefix (e.g. "anthropic/claude-opus-4-6" -> "claude-opus-4-6")
    if "/" in model_lower:
        model_lower = model_lower.split("/", 1)[1]

    # Check user overrides first (exact match)
    if overrides:
        for key, price in overrides.items():
            if key.lower() == model_lower:
                return price

    # Substring match against built-in table, longest match wins
    best: tuple[int, dict[str, float]] | None = None
    for keyword, price in MODEL_PRICES.items():
        if keyword in model_lower:
            if best is None or len(keyword) > best[0]:
                best = (len(keyword), price)

    return best[1] if best else None


def estimate_cost(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    overrides: dict[str, dict[str, float]] | None = None,
) -> float | None:
    """Estimate cost in USD for a single LLM call. Returns None if model pricing unknown."""
    price = lookup_price(model, overrides)
    if price is None:
        return None
    return (prompt_tokens * price["input"] + completion_tokens * price["output"]) / 1_000_000
