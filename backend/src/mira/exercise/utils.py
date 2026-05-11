"""Shared helpers for exercise management."""

from __future__ import annotations

import json
import random

_NAME_POOL = [
    "Alistair", "Kai", "Jaideep", "Hailan", "Claire", "Aisha", "Taira", "Bairu",
    "Maiko", "Abigail", "Rosaida", "Jaime", "Jaira", "Jairo", "Raid", "Naim",
    "Jai", "Jaimal", "Zain", "Baicheng", "Kaijun", "Daiki", "Naito", "Mailo",
    "Shai", "Nairi",
]


def assign_persona_names(topics: str | None) -> str | None:
    if not topics:
        return None
    lines = [t.strip() for t in topics.split("\n---\n") if t.strip()]
    if not lines:
        return None
    pool = list(_NAME_POOL)
    random.shuffle(pool)
    return "\n".join(pool[: len(lines)])


def assign_persona_names_for_ta_topics(ta_topics_json: str | None) -> str | None:
    if not ta_topics_json:
        return None
    try:
        raw_topics = json.loads(ta_topics_json)
    except json.JSONDecodeError:
        return None
    if not isinstance(raw_topics, list):
        return None
    count = sum(1 for item in raw_topics if isinstance(item, dict) and str(item.get("question") or "").strip())
    if count <= 0:
        return None
    pool = list(_NAME_POOL)
    random.shuffle(pool)
    return "\n".join(pool[:count])
