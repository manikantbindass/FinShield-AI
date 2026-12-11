import re

from services.compliance_engine.grounding import terms
from services.document_engine.parsing import OBLIGATION, clean_text, sentences

MAX_PAIR_CANDIDATES = 250
PROHIBITION = re.compile(r"\b(?:may not|(?:is|are) (?:prohibited|mandatory))\b", re.I)


def clause_key(text):
    return clean_text(text).casefold()


def indexed_clauses(passages):
    clauses = {}
    by_chunk = {}
    for passage in passages:
        chunk_id = str(passage["id"])
        keys = set()
        for sentence in sentences(passage["content"]):
            text = clean_text(sentence)
            if not text:
                continue
            key = clause_key(text)
            keys.add(key)
            clauses.setdefault(
                key,
                {
                    "chunk_id": chunk_id,
                    "page": passage["page"],
                    "position": passage["position"],
                    "text": text,
                    "obligation": bool(OBLIGATION.search(text) or PROHIBITION.search(text)),
                },
            )
        by_chunk[chunk_id] = keys
    return clauses, by_chunk


def unique_best(matches, key, other, score):
    best = matches.get(key)
    if best is None or score > best[0]:
        matches[key] = (score, other)
    elif score == best[0]:
        matches[key] = (score, None)


def edited_pairs(removed, added):
    if max(len(removed), len(added)) > MAX_PAIR_CANDIDATES:
        return {}
    old_best, new_best = {}, {}
    new_terms = {key: terms(key) for key in added}
    for old in removed:
        old_terms = terms(old)
        for new, words in new_terms.items():
            shared = len(old_terms & words)
            score = shared / max(len(old_terms | words), 1)
            if shared >= 3 and score >= 0.55:
                unique_best(old_best, old, new, score)
                unique_best(new_best, new, old, score)
    return {
        old: new
        for old, (_, new) in old_best.items()
        if new is not None and new_best[new][1] == old
    }


def compare_clauses(before, after):
    removed = [key for key in before if key not in after]
    added = [key for key in after if key not in before]
    pairs = edited_pairs(removed, added)
    paired = set(pairs.values())
    return [
        (
            old,
            "MODIFIED" if old in pairs else "REMOVED",
            before[old],
            after[pairs[old]] if old in pairs else None,
        )
        for old in removed
    ] + [(None, "ADDED", None, after[new]) for new in added if new not in paired]
