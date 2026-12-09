"""Sanadi's built-in medical reference library (the "R" in RAG).

A small, vetted set of passages from WHO, NHS and American Heart Association
guidance lives in ``backend/data/medical_guidance.json``. ``search`` ranks them
with BM25 (no extra packages, works offline) and ``as_search_results`` turns
the hits into Claude ``search_result`` blocks, so every health statement in a
reply can carry a citation back to its source page.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "medical_guidance.json"
_WORD = re.compile(r"[a-z0-9]+")
_STOP = set("a an and are as at be by can do does for from has have how i if in is it its me my of on or should the to was what when which who why will with you your".split())


def _tokens(text: str) -> list[str]:
    out = []
    for w in _WORD.findall(text.lower()):
        if w in _STOP:
            continue
        # light stemming so "falls"/"falling" match "fall"
        for suf in ("ing", "es", "s"):
            if len(w) > 4 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        out.append(w)
    return out


@dataclass(frozen=True)
class Entry:
    id: str
    title: str
    org: str
    source: str
    passages: tuple[str, ...]
    tags: tuple[str, ...]


@lru_cache(maxsize=1)
def library() -> tuple[dict, list[Entry]]:
    raw = json.loads(DATA.read_text())
    entries = [
        Entry(e["id"], e["title"], e["org"], e["source"], tuple(e["passages"]), tuple(e.get("tags", [])))
        for e in raw["entries"]
    ]
    return {"about": raw.get("about", ""), "checked": raw.get("checked", "")}, entries


@lru_cache(maxsize=1)
def _index():
    _, entries = library()
    # Title and tags count double: they say what the entry is about.
    docs = [_tokens(" ".join([e.title, e.title, *e.tags, *e.tags, *e.passages])) for e in entries]
    n = len(docs)
    avg = sum(len(d) for d in docs) / max(n, 1)
    df: dict[str, int] = {}
    for d in docs:
        for t in set(d):
            df[t] = df.get(t, 0) + 1
    idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
    return entries, docs, avg, idf


def search(query: str, k: int = 3) -> list[Entry]:
    """Best-matching entries for a question, most relevant first."""
    entries, docs, avg, idf = _index()
    q = _tokens(query)
    if not q:
        return []
    k1, b = 1.5, 0.75
    scored = []
    for e, d in zip(entries, docs):
        tf: dict[str, int] = {}
        for t in d:
            tf[t] = tf.get(t, 0) + 1
        s = 0.0
        for t in q:
            if t in tf:
                f = tf[t]
                s += idf.get(t, 0) * f * (k1 + 1) / (f + k1 * (1 - b + b * len(d) / avg))
        if s > 0:
            scored.append((s, e))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [e for _, e in scored[:k]]


def as_search_results(entries: list[Entry]) -> list[dict]:
    """Claude ``search_result`` blocks — one text block per passage so a
    citation points at the exact sentence it relies on."""
    return [
        {
            "type": "search_result",
            "source": e.source,
            "title": e.title,
            "content": [{"type": "text", "text": p} for p in e.passages],
            "citations": {"enabled": True},
        }
        for e in entries
    ]
