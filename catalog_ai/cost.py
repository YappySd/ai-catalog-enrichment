"""Облік токенів і грошей."""

from __future__ import annotations

from dataclasses import dataclass

from .config import PricingConfig


@dataclass
class CostTracker:
    pricing: PricingConfig
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, tin: int, tout: int) -> float:
        self.input_tokens += tin
        self.output_tokens += tout
        return self.price(tin, tout)

    def price(self, tin: int, tout: int) -> float:
        p = self.pricing
        return tin / 1e6 * p.input_per_million + tout / 1e6 * p.output_per_million

    @property
    def spent(self) -> float:
        return self.price(self.input_tokens, self.output_tokens)

    def over_budget(self, upcoming: float = 0.0) -> bool:
        budget = self.pricing.budget_usd
        return budget > 0 and self.spent + upcoming > budget
