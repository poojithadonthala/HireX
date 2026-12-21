"""Candidate ranking for recruiters: combine stored results with recruiter-chosen weights.

The inputs are results HireX already stores (ATS analyses, submitted tests, completed recruiter AI interviews).
Nothing here infers anything about a candidate; it averages scores the recruiter can already see elsewhere.
"""
from __future__ import annotations

from typing import Any, Iterable

COMPONENTS = ("ats", "aptitude", "coding", "interview")
LABELS = {"ats": "ATS resume match", "aptitude": "Aptitude tests", "coding": "Coding questions", "interview": "AI interviews"}
DEFAULT_WEIGHTS = {"ats": 25, "aptitude": 25, "coding": 25, "interview": 25}
UNSPECIFIED = "Not provided"


def mean(values: Iterable[float | int | None]) -> float | None:
    numbers = [float(value) for value in values if isinstance(value, (int, float))]
    return round(sum(numbers) / len(numbers), 1) if numbers else None


def clamp_percent(value: float) -> float:
    return max(0.0, min(100.0, float(value)))


def aptitude_percentage(result: dict[str, Any]) -> float | None:
    """The aptitude share of one submitted test, from the category breakdown saved with its result."""
    for row in result.get("category_breakdown") or []:
        if isinstance(row, dict) and str(row.get("name", "")).strip().casefold() == "aptitude":
            max_marks = row.get("max_marks")
            if isinstance(max_marks, (int, float)) and max_marks > 0:
                return round(clamp_percent(float(row.get("score") or 0) / max_marks * 100), 1)
    return None


def coding_percentage(questions: Iterable[tuple[dict[str, Any], float | None]]) -> float | None:
    """Marks earned on the coding questions of one submitted test. Each item is (question snapshot, marks awarded or None)."""
    earned = possible = 0.0
    for snapshot, awarded in questions:
        if not isinstance(snapshot, dict) or snapshot.get("question_type") != "coding":
            continue
        marks = float(snapshot.get("marks") or 0)
        if marks <= 0:
            continue
        possible += marks
        earned += float(awarded or 0)
    return round(clamp_percent(earned / possible * 100), 1) if possible else None


def normalized_weights(weights: dict[str, int]) -> dict[str, float]:
    total = sum(max(0, int(weights.get(key, 0))) for key in COMPONENTS)
    if total <= 0:
        raise ValueError("Give at least one score a weight above zero.")
    return {key: round(max(0, int(weights.get(key, 0))) / total * 100, 1) for key in COMPONENTS}


def combine(components: dict[str, float | None], weights: dict[str, int]) -> dict[str, Any]:
    """Weighted average of the components a candidate has. Missing ones are left out, and reported as coverage."""
    weighted = [key for key in COMPONENTS if int(weights.get(key, 0)) > 0]
    present = [key for key in weighted if components.get(key) is not None]
    weight_sum = sum(int(weights[key]) for key in present)
    score = round(sum(float(components[key]) * int(weights[key]) for key in present) / weight_sum, 1) if weight_sum else None
    return {"score": score, "used": present, "missing": [key for key in weighted if key not in present],
            "coverage": len(present), "weighted": len(weighted)}


def _share(row: dict[str, Any]) -> float:
    return row["coverage"] / row["weighted"] if row.get("weighted") else 0.0


def rank(rows: list[dict[str, Any]], *, complete_only: bool = False) -> list[dict[str, Any]]:
    """Sort by how many of the weighted scores a candidate has, then by score, then by name; unscored candidates last.

    A score built from more results comes first, so one high result cannot outrank a fuller record
    (80 from 1 of 4 results ranks below 73 from 3 of 4). Equal scores with equal coverage share a rank (1, 2, 2, 4).
    """
    kept = [row for row in rows if not complete_only or (row["weighted"] and row["coverage"] == row["weighted"])]
    kept.sort(key=lambda row: (row["score"] is None, -_share(row), -(row["score"] or 0), str(row.get("name", "")).casefold(), row.get("student_id", 0)))
    previous: tuple[float | None, int] | None = None
    for position, row in enumerate(kept, start=1):
        key = (row["score"], row["coverage"])
        if row["score"] is None:
            row["rank"] = None
        elif previous is not None and key == previous:
            row["rank"] = kept[position - 2]["rank"]
        else:
            row["rank"] = position
        previous = key
    return kept


def group_averages(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Averages per department and batch, over the candidates in the ranking."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        key = (row.get("department") or UNSPECIFIED, row.get("batch") or UNSPECIFIED)
        groups.setdefault(key, []).append(row)
    output = []
    for (department, batch), members in groups.items():
        output.append({
            "department": department,
            "batch": batch,
            "candidates": len(members),
            "scored": sum(1 for row in members if row["score"] is not None),
            "average_score": mean(row["score"] for row in members),
            "averages": {key: mean(row["components"][key] for row in members) for key in COMPONENTS},
        })
    output.sort(key=lambda group: (group["average_score"] is None, -(group["average_score"] or 0), group["department"].casefold(), group["batch"]))
    return output
