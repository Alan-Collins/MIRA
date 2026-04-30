"""Shared helpers for exercise management."""

from __future__ import annotations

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
