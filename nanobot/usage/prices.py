"""Model pricing table (USD per 1M tokens)."""

from __future__ import annotations

import json
from pathlib import Path

from loguru import logger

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

# Validation limits — reject obviously wrong prices
_MAX_PRICE_PER_1M = 500.0


def _validate_price_entry(key: str, entry: dict) -> bool:
    """Validate a single price entry. Returns True if valid."""
    if not isinstance(entry, dict):
        logger.warning("prices.json: '{}' value is not an object, skipping", key)
        return False
    if "input" not in entry or "output" not in entry:
        logger.warning("prices.json: '{}' missing 'input' or 'output' field, skipping", key)
        return False
    for field in ("input", "output"):
        val = entry[field]
        if not isinstance(val, (int, float)):
            logger.warning("prices.json: '{}'.{} is not a number, skipping", key, field)
            return False
        if val < 0:
            logger.warning("prices.json: '{}'.{} is negative ({}), skipping", key, field, val)
            return False
        if val > _MAX_PRICE_PER_1M:
            logger.warning("prices.json: '{}'.{} exceeds ${}/1M cap ({}), skipping", key, field, _MAX_PRICE_PER_1M, val)
            return False
    return True


def load_workspace_prices(workspace: Path | None) -> dict[str, dict[str, float]]:
    """Load prices.json from the workspace directory.

    Returns a validated dict of model prices, or empty dict if file
    doesn't exist or has errors.
    """
    if workspace is None:
        return {}

    prices_file = workspace / "prices.json"
    if not prices_file.exists():
        return {}

    try:
        raw = json.loads(prices_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to load {}: {}", prices_file, exc)
        return {}

    if not isinstance(raw, dict):
        logger.warning("prices.json: expected a JSON object, got {}", type(raw).__name__)
        return {}

    validated: dict[str, dict[str, float]] = {}
    for key, entry in raw.items():
        if _validate_price_entry(key, entry):
            validated[key] = {"input": float(entry["input"]), "output": float(entry["output"])}

    if validated:
        logger.info("Loaded {} model price(s) from {}", len(validated), prices_file)

    return validated


def lookup_price(
    model: str,
    overrides: dict[str, dict[str, float]] | None = None,
    workspace_prices: dict[str, dict[str, float]] | None = None,
) -> dict[str, float] | None:
    """Find pricing for a model name. Returns {"input": ..., "output": ...} or None.

    Priority order (highest to lowest):
      1. config price_overrides (exact match)
      2. workspace prices.json (exact match, then substring)
      3. hardcoded MODEL_PRICES (substring match)

    Longer substring matches win within each layer.
    """
    model_lower = model.lower()

    # Strip provider prefix (e.g. "anthropic/claude-opus-4-6" -> "claude-opus-4-6")
    if "/" in model_lower:
        model_lower = model_lower.split("/", 1)[1]

    # 1. Config overrides — exact match only
    if overrides:
        for key, price in overrides.items():
            if key.lower() == model_lower:
                return price

    # 2. Workspace prices — exact match first, then substring
    if workspace_prices:
        for key, price in workspace_prices.items():
            if key.lower() == model_lower:
                return price
        # Substring match against workspace prices
        best: tuple[int, dict[str, float]] | None = None
        for keyword, price in workspace_prices.items():
            if keyword.lower() in model_lower:
                if best is None or len(keyword) > best[0]:
                    best = (len(keyword), price)
        if best:
            return best[1]

    # 3. Hardcoded fallback — substring match, longest wins
    best = None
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
    workspace_prices: dict[str, dict[str, float]] | None = None,
) -> float | None:
    """Estimate cost in USD for a single LLM call. Returns None if model pricing unknown."""
    price = lookup_price(model, overrides, workspace_prices)
    if price is None:
        return None
    return (prompt_tokens * price["input"] + completion_tokens * price["output"]) / 1_000_000
