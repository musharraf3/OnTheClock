"""A stand-in for a paid model API, for the chaos eval and offline demo.

It wraps the rule drafter and adds what makes real API calls hard to run
in production: latency, rate-limit errors, and a bill for every call that
starts. Its costs are simulated from token counts at a list price; the
README says so wherever a figure comes from here.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Callable
from dataclasses import dataclass

from .criteria import CriteriaSet
from .extractor import RuleDrafter
from .models import Draft, PARequest

PRICE_IN, PRICE_OUT = 4.00, 20.00  # USD per million tokens, Claude Opus 5.5 list price


class RateLimited(Exception):
    """Transient: the caller should retry later."""


@dataclass
class SimConfig:
    latency_s: float = 0.4
    jitter_s: float = 0.2
    rate_limit_p: float = 0.15
    output_tokens: int = 350
    seed: int = 7


def estimate_input_tokens(request: PARequest, criteria: CriteriaSet) -> int:
    chars = len(request.note) + sum(len(c.text) for c in criteria.criteria) + 900
    return chars // 4


def call_cost(input_tokens: int, output_tokens: int) -> float:
    return (input_tokens * PRICE_IN + output_tokens * PRICE_OUT) / 1_000_000


class SimulatedModel:
    name = "simulated-model"

    def __init__(self, config: SimConfig | None = None):
        self.config = config or SimConfig()
        self._rng = random.Random(self.config.seed)
        self._rules = RuleDrafter()

    def cost_of(self, request: PARequest, criteria: CriteriaSet) -> float:
        return call_cost(estimate_input_tokens(request, criteria), self.config.output_tokens)

    async def draft(
        self,
        request: PARequest,
        criteria: CriteriaSet,
        on_billed: Callable[[float], None] | None = None,
    ) -> Draft:
        """Draft one request.

        A rate-limited call fails at once and is not billed. An admitted
        call is billed before the model starts working (``on_billed``), so a
        caller that dies during the wait still owes for it.
        """
        cfg = self.config
        if self._rng.random() < cfg.rate_limit_p:
            raise RateLimited("429: simulated rate limit")
        if on_billed is not None:
            on_billed(self.cost_of(request, criteria))
        await asyncio.sleep(cfg.latency_s + self._rng.random() * cfg.jitter_s)
        draft = self._rules.draft(request, criteria)
        draft.drafter = self.name
        draft.input_tokens = estimate_input_tokens(request, criteria)
        draft.output_tokens = cfg.output_tokens
        draft.cost_usd = round(call_cost(draft.input_tokens, draft.output_tokens), 6)
        return draft
