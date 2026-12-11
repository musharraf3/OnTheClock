"""Drafters: turn a note into one finding per criterion.

``RuleDrafter`` is deterministic and offline. It is the baseline the eval
compares against and what the demo, tests and chaos eval run on, so none
of them need an API key.

``ClaudeDrafter`` calls the Claude API. It only runs when you opt in with
``ONTHECLOCK_LIVE=1``, because every call costs money.
"""

from __future__ import annotations

import json
import os
from typing import Protocol

from .criteria import CriteriaSet, Criterion
from .models import Draft, Finding, PARequest
from .text import (
    duration_for_keyword,
    is_future,
    labeled_value,
    mentions_any,
    negates_keyword,
    sentences,
)


class Drafter(Protocol):
    name: str

    def draft(self, request: PARequest, criteria: CriteriaSet) -> Draft: ...


def _mentions(sentence: str, keywords: tuple[str, ...]) -> bool:
    return mentions_any(sentence, keywords)


class RuleDrafter:
    """Keyword, negation, tense and number rules. Fast, free, and limited."""

    name = "rules-v1"

    def draft(self, request: PARequest, criteria: CriteriaSet) -> Draft:
        sents = sentences(request.note)
        findings = [self._one(c, sents) for c in criteria.criteria]
        return Draft(request.request_id, findings, drafter=self.name)

    def _one(self, crit: Criterion, sents: list[str]) -> Finding:
        if crit.kind == "numeric_min":
            return self._numeric(crit, sents)
        hits = [s for s in sents if _mentions(s, crit.keywords)]
        if not hits:
            return Finding(crit.id, "not_found", None, "no sentence mentions this")
        if crit.kind == "presence":
            for s in hits:
                if not negates_keyword(s, crit.keywords) and not is_future(s):
                    return Finding(crit.id, "met", s, "mentioned without negation")
            return Finding(crit.id, "not_met", hits[0], "only negated or planned mentions")
        # duration
        best: tuple[float, str] | None = None
        for s in hits:
            if negates_keyword(s, crit.keywords) or is_future(s):
                continue
            weeks = duration_for_keyword(s, crit.keywords)
            if weeks is not None and (best is None or weeks > best[0]):
                best = (weeks, s)
        if best and best[0] >= (crit.min_weeks or 0):
            return Finding(crit.id, "met", best[1], f"{best[0]:g} weeks")
        if best:
            return Finding(crit.id, "not_met", best[1], f"only {best[0]:g} weeks")
        return Finding(crit.id, "not_met", hits[0], "mentioned with no completed duration")

    def _numeric(self, crit: Criterion, sents: list[str]) -> Finding:
        for s in sents:
            value = labeled_value(s, crit.label_pattern or "")
            if value is not None:
                status = "met" if value >= (crit.min_value or 0) else "not_met"
                return Finding(crit.id, status, s, f"value {value:g}")
        return Finding(crit.id, "not_found", None, "no value found")


# --------------------------------------------------------------------------
# Live drafter

MODEL = "claude-opus-5-5"
PRICE_PER_MTOK = {"input": 4.00, "output": 20.00}  # Claude Opus 5.5 list price

SYSTEM = """You check prior-authorization paperwork against written criteria.
You do not approve or deny anything; a clinician decides.
For each criterion return one finding:
- status "met" only when the note shows the criterion is satisfied for this request;
- "not_met" when the note addresses it but shows it is not satisfied (too short,
  planned but not done, negated, a different body side or an older result);
- "not_found" when the note does not address it.
"quote" must be copied character for character from the note: one contiguous
span, no edits, no ellipses. Use null for not_found. Keep "reason" to one sentence."""

SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "criterion_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["met", "not_met", "not_found"]},
                    "quote": {"type": ["string", "null"]},
                    "reason": {"type": "string"},
                },
                "required": ["criterion_id", "status", "quote", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["findings"],
    "additionalProperties": False,
}


class LiveCallsDisabled(RuntimeError):
    pass


class ClaudeDrafter:
    name = f"claude:{MODEL}"

    def __init__(self, client=None, effort: str = "medium"):
        if os.environ.get("ONTHECLOCK_LIVE") != "1":
            raise LiveCallsDisabled("set ONTHECLOCK_LIVE=1 to make paid API calls")
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self.client = client
        self.effort = effort

    def draft(self, request: PARequest, criteria: CriteriaSet) -> Draft:
        crit_text = "\n".join(f"- {c.id}: {c.text}" for c in criteria.criteria)
        user = (
            f"Criteria for {criteria.title}:\n{crit_text}\n\n"
            f"Clinical note (synthetic):\n<note>\n{request.note}\n</note>"
        )
        response = self.client.beta.messages.create(
            model=MODEL,
            max_tokens=4000,
            system=SYSTEM,
            messages=[{"role": "user", "content": user}],
            output_config={
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": SCHEMA},
            },
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if response.stop_reason == "refusal":
            raise RuntimeError(f"model declined request {request.request_id}")
        text = "".join(b.text for b in response.content if b.type == "text")
        data = json.loads(text)
        findings = [
            Finding(f["criterion_id"], f["status"], f["quote"], f["reason"])
            for f in data["findings"]
        ]
        usage = response.usage
        cost = (
            usage.input_tokens * PRICE_PER_MTOK["input"]
            + usage.output_tokens * PRICE_PER_MTOK["output"]
        ) / 1_000_000
        return Draft(
            request.request_id,
            findings,
            drafter=self.name,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cost_usd=round(cost, 6),
        )


class LiveModel:
    """Async adapter so the workflow's activity can use ``ClaudeDrafter``.

    The bill is only known once the response arrives, so ``on_billed`` is
    called after the call. A call lost to a crash is not in the ledger.
    """

    name = ClaudeDrafter.name

    def __init__(self, drafter: ClaudeDrafter | None = None):
        self.drafter = drafter or ClaudeDrafter()

    def cost_of(self, request: PARequest, criteria: CriteriaSet) -> float:
        return 0.0

    async def draft(self, request: PARequest, criteria: CriteriaSet, on_billed=None) -> Draft:
        import asyncio

        draft = await asyncio.to_thread(self.drafter.draft, request, criteria)
        if on_billed is not None:
            on_billed(draft.cost_usd)
        return draft
