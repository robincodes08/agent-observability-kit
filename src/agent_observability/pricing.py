"""Token/cost accounting with a configurable price table.

Prices are ESTIMATES for budgeting and alerting, not billed usage.
The defaults below are example list prices — verify against your
provider's current pricing and override via PriceTable({...}).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelPrice:
    input_per_million_usd: float
    output_per_million_usd: float


# Example list-price estimates (USD per 1M tokens). Verify before use.
DEFAULT_PRICES = {
    "claude-sonnet": ModelPrice(3.00, 15.00),
    "claude-haiku": ModelPrice(1.00, 5.00),
    "claude-opus": ModelPrice(15.00, 75.00),
}


class PriceTable:
    def __init__(self, prices: dict | None = None):
        self.prices = dict(DEFAULT_PRICES if prices is None else prices)

    def cost_usd(self, model: str | None, input_tokens: int,
                 output_tokens: int) -> float:
        """Estimated cost. Unknown model -> 0.0 (and counted separately
        by callers via known()); never guess a price silently."""
        price = self.prices.get(model or "")
        if price is None:
            return 0.0
        return (input_tokens * price.input_per_million_usd
                + output_tokens * price.output_per_million_usd) / 1_000_000

    def known(self, model: str | None) -> bool:
        return (model or "") in self.prices
