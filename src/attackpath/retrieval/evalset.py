"""Your questions, each with the place where its answer is: the yardstick for retrieval.

eval/retrieval_set.jsonl has one JSON object per line:

  {"q": "How do I declare a path parameter?", "expect": [{"doc": "path-params", "page": 1}]}
  {"q": "How many requests per second on Render?", "expect": []}

"doc" is a few characters of the document's title, URL or file path (capitals don't matter).
"page" is optional. An empty "expect" means: no document answers this, the product must refuse.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Case:
    q: str
    expect: list[dict[str, Any]] = field(default_factory=list)

    @property
    def answerable(self) -> bool:
        return bool(self.expect)


def load_cases(path: Path) -> list[Case]:
    cases = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path} line {number}: not a JSON object with a 'q'") from exc
        if not isinstance(row, dict) or not isinstance(row.get("q"), str):
            raise ValueError(f"{path} line {number}: not a JSON object with a 'q'")
        question = row["q"].strip()
        if not question or question.casefold().startswith("todo:"):
            continue
        expected = row.get("expect") or []
        if not isinstance(expected, list) or not all(isinstance(item, dict) for item in expected):
            raise ValueError(f"{path} line {number}: 'expect' must be a list of objects")
        cases.append(Case(question, expected))
    return cases


def matches(expect: Mapping[str, Any], row: Mapping[str, Any]) -> bool:
    """Does this search result come from the expected document (and page, if one is given)?"""
    wanted = expect.get("doc")
    if not isinstance(wanted, str) or not wanted.strip():
        return False
    wanted = wanted.casefold()
    place = " ".join(str(row.get(key) or "") for key in ("document", "url", "path")).casefold()
    if not wanted or wanted not in place:
        return False
    page = expect.get("page")
    if page is None:
        return True
    try:
        page = int(page)
    except (TypeError, ValueError):
        return False
    page_no, page_end = row.get("page_no"), row.get("page_end", row.get("page_no"))
    return isinstance(page_no, int) and isinstance(page_end, int) and page_no <= page <= page_end


def first_hit(case: Case, rows: Sequence[Mapping[str, Any]]) -> int | None:
    """The rank (1 = top) of the first result that is in an expected place, or None."""
    for rank, row in enumerate(rows, start=1):
        if any(matches(expect, row) for expect in case.expect):
            return rank
    return None


def summarise(ranks: Sequence[int | None], k: int = 5) -> dict[str, float]:
    """hit@k: the share of questions with a right result in the top k. MRR: mean of 1/rank."""
    if k < 1:
        raise ValueError("k must be positive")
    if not ranks:
        return {"hit": 0.0, "mrr": 0.0}
    hit = sum(rank is not None and 0 < rank <= k for rank in ranks) / len(ranks)
    mrr = sum(1 / rank for rank in ranks if rank is not None and rank > 0) / len(ranks)
    return {"hit": round(hit, 3), "mrr": round(mrr, 3)}
