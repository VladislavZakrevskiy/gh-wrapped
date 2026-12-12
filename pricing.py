"""Оценка стоимости по снапшоту цен. Рантайм читает pricing.json (stdlib)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

PREFIXES = (
    "openai-codex/", "openai/", "opencode-go/", "opencode/", "eliza/",
    "factory-droid/", "anthropic/", "z-ai/", "zai/", "moonshotai/",
    "moonshot/", "deepseek/", "google/", "xai/", "qwen/", "meta/",
)
DATE_SUFFIX = re.compile(r"[-_.](20\d{2})[-_.]?\d{0,2}[-_.]?\d{0,2}$")


def normalize(model: str) -> str:
    text = str(model or "unknown").strip().lower()
    for prefix in PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix):]
            break
    text = DATE_SUFFIX.sub("", text)
    return text.strip("_-/") or "unknown"


@dataclass
class Pricing:
    models: dict
    vendors: dict
    snapshot: str
    default: dict

    def entry(self, model):
        key = normalize(model)
        price = self.models.get(key)
        if price:
            return price, key
        short = re.sub(r"-\d{4,}$", "", key)
        return self.models.get(short), short


def load(path: Path | str) -> Pricing:
    path = Path(path)
    if path.suffix == ".yaml":
        json_path = path.with_suffix(".json")
        if json_path.exists():
            path = json_path
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    models = {}
    for item in data.get("models", []):
        key = normalize(item["id"])
        models[key] = item
        for alias in item.get("aliases", []):
            models.setdefault(normalize(alias), item)
    return Pricing(
        models=models,
        vendors=data.get("vendor_defaults", {}),
        snapshot=data.get("snapshot", "unknown"),
        default=data.get("default", {"input": 1.0, "output": 5.0,
                                     "cache_read": 0.1, "cache_write": 0.0}),
    )


def _price(p, field):
    return float(p.get(field) or 0.0)


def model_cost(usage, price):
    return (
        int(usage.get("input", 0)) * _price(price, "input")
        + int(usage.get("output", 0)) * _price(price, "output")
        + int(usage.get("cache_read", 0)) * _price(price, "cache_read")
        + int(usage.get("cache_write", 0)) * _price(price, "cache_write")
    ) / 1e6


def vendor_of(key, price):
    return (price or {}).get("vendor") or key.split("-")[0]


def estimate(agent, pricing: Pricing) -> dict:
    """Считает оценку по всем моделям агента. coverage — доля токенов с точной ценой."""
    total_usd = 0.0
    total_tokens = 0
    exact_tokens = 0
    by_model = {}
    missing = []
    for model, usage in (agent.get("models") or {}).items():
        tokens = (int(usage.get("input", 0)) + int(usage.get("output", 0))
                  + int(usage.get("cache_read", 0)) + int(usage.get("cache_write", 0)))
        total_tokens += tokens
        price, key = pricing.entry(model)
        if not price:
            vendor = key.split("-")[0]
            price = pricing.vendors.get(vendor) or pricing.default
            missing.append(key)
        else:
            exact_tokens += tokens
        usd = model_cost(usage, price)
        total_usd += usd
        by_model[model] = {"usd": round(usd, 4), "tokens": tokens,
                           "exact": bool(price)}
    # Если моделей нет, но токены есть — оценка по default.
    if not by_model and agent.get("tokens", {}).get("total"):
        price = pricing.default
        total_usd = model_cost(agent["tokens"], price)
        total_tokens = agent["tokens"]["total"]
    return {
        "usd": round(total_usd, 2),
        "coverage": round(exact_tokens / total_tokens, 4) if total_tokens else 0.0,
        "by_model": by_model,
        "missing": missing,
    }
