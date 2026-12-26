"""Illustrative review criteria.

The criteria files in ``criteria/`` were written for this project to show
the mechanics. They are not any health plan's medical policy and not
clinical guidance.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

Kind = Literal["presence", "duration", "numeric_min"]

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "criteria"


@dataclass(frozen=True)
class Criterion:
    id: str
    text: str
    kind: Kind
    keywords: tuple[str, ...] = ()
    min_weeks: float | None = None
    label_pattern: str | None = None
    min_value: float | None = None
    # numeric_min only: the criterion asks for the most recent test, so a
    # quoted result dated before another result for the same label fails.
    most_recent: bool = False


@dataclass(frozen=True)
class CriteriaSet:
    service: str
    title: str
    criteria: tuple[Criterion, ...] = field(default_factory=tuple)


def _criterion(raw: dict) -> Criterion:
    kind = raw["kind"]
    if kind not in ("presence", "duration", "numeric_min"):
        raise ValueError(f"{raw.get('id')}: unknown kind {kind!r}")
    if kind == "duration" and raw.get("min_weeks") is None:
        raise ValueError(f"{raw['id']}: duration criterion needs min_weeks")
    if kind == "numeric_min" and (raw.get("label_pattern") is None or raw.get("min_value") is None):
        raise ValueError(f"{raw['id']}: numeric_min needs label_pattern and min_value")
    return Criterion(
        id=raw["id"],
        text=raw["text"],
        kind=kind,
        keywords=tuple(raw.get("keywords", ())),
        min_weeks=raw.get("min_weeks"),
        label_pattern=raw.get("label_pattern"),
        min_value=raw.get("min_value"),
        most_recent=bool(raw.get("most_recent", False)),
    )


def load(service: str, directory: Path = DEFAULT_DIR) -> CriteriaSet:
    path = directory / f"{service}.json"
    raw = json.loads(path.read_text())
    if raw["service"] != service:
        raise ValueError(f"{path} declares service {raw['service']!r}")
    crits = tuple(_criterion(c) for c in raw["criteria"])
    ids = [c.id for c in crits]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path}: duplicate criterion ids")
    return CriteriaSet(service=service, title=raw["title"], criteria=crits)


def available(directory: Path = DEFAULT_DIR) -> list[str]:
    return sorted(p.stem for p in directory.glob("*.json"))
