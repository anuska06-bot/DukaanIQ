from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Callable, Iterable, List, Optional, Tuple, TypeVar

try:
    from rapidfuzz import fuzz
except ImportError:  # pragma: no cover
    fuzz = None

T = TypeVar("T")


def normalize_name(value: str) -> str:
    return " ".join(value.strip().lower().split())


def similarity_score(a: str, b: str) -> float:
    """Return similarity score in 0..100."""
    na = normalize_name(a)
    nb = normalize_name(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 100.0
    if fuzz is not None:
        return float(max(fuzz.WRatio(na, nb), fuzz.token_set_ratio(na, nb)))
    return SequenceMatcher(None, na, nb).ratio() * 100.0


@dataclass
class FuzzyMatchResult:
    best: Optional[object]
    best_score: float
    second_score: float
    candidates: List[Tuple[object, float]]
    is_ambiguous: bool


def match_best(
    query: str,
    items: Iterable[T],
    names_fn: Callable[[T], List[str]],
    min_score: float = 55.0,
    clear_margin: float = 10.0,
    max_candidates: int = 4,
) -> FuzzyMatchResult:
    """Match `query` against items using multiple name variants per item.

    If the best match is not clearly ahead of the second-best match (by `clear_margin`),
    `is_ambiguous` is True and `candidates` contains top options for user selection.
    """
    scored: List[Tuple[T, float]] = []
    nq = normalize_name(query)
    if not nq:
        return FuzzyMatchResult(None, 0.0, 0.0, [], False)

    for item in items:
        names = [n for n in names_fn(item) if n]
        best_item_score = 0.0
        for name in names:
            s = similarity_score(nq, name)
            if s > best_item_score:
                best_item_score = s
        if best_item_score >= min_score:
            scored.append((item, best_item_score))

    scored.sort(key=lambda x: x[1], reverse=True)
    if not scored:
        return FuzzyMatchResult(None, 0.0, 0.0, [], False)

    best_item, best_score = scored[0]
    second_score = scored[1][1] if len(scored) > 1 else 0.0

    # Exact 100% match with a non-100% runner-up is unambiguous.
    is_ambiguous = False
    if len(scored) > 1:
        if best_score < 98.0 and (best_score - second_score) < clear_margin:
            is_ambiguous = True
        elif best_score >= 98.0 and second_score >= 98.0:
            is_ambiguous = True

    return FuzzyMatchResult(
        best=None if is_ambiguous else best_item,
        best_score=best_score,
        second_score=second_score,
        candidates=scored[:max_candidates],
        is_ambiguous=is_ambiguous,
    )
