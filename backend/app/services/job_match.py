"""Compare a resume with any job description using the same rule-based ATS analysis as applications.

Nothing here is stored or sent to an AI provider: skills are found in the description with the ATS
vocabulary, the student can correct them, and the result is returned to the student only.
"""
from __future__ import annotations

import re
from functools import lru_cache
from types import SimpleNamespace
from typing import Any

from . import scoring

MAX_SKILLS = 25
MAX_SKILL_CHARS = 80
# Short names that are ordinary words or grades in most job descriptions ("go", "R&D", "C-level");
# the student can add them by hand. C is still found when written as "C/C++" or "C programming".
_AMBIGUOUS = {"r", "go", "c"}
_C_LANGUAGE = re.compile(r"(?<![A-Za-z0-9+#])C\s*/\s*C\+\+|(?<![A-Za-z0-9+#])C\s+(?:programming|language)\b|\bC\+\+\s*/\s*C(?![A-Za-z0-9+#])")
_PREFERRED_MARKERS = re.compile(
    r"\b(preferred|nice[\s-]to[\s-]have|good[\s-]to[\s-]have|bonus|plus|desirable|optional|advantage|"
    r"familiarity|exposure to)\b", re.I)


@lru_cache(maxsize=1)
def _vocabulary() -> dict[str, str]:
    """casefolded skill name -> display name, from the ATS skill aliases and technology lists."""
    names: dict[str, str] = {}
    for group in (scoring.PROGRAMMING_LANGUAGES, scoring.FRAMEWORKS, scoring.LIBRARIES, scoring.DEVELOPMENT_TOOLS):
        for name in group:
            names.setdefault(name.casefold(), name)
    for key in scoring.ALIASES:
        names.setdefault(key.casefold(), key)
    return {key: value for key, value in names.items() if key not in _AMBIGUOUS}


def _display_name(text: str, canonical: str) -> str:
    """Prefer the description's own spelling of a skill, otherwise the vocabulary's."""
    found = re.search(rf"(?<![A-Za-z0-9]){re.escape(canonical)}(?![A-Za-z0-9])", text, re.I)
    if found:
        return found.group(0)
    return canonical if canonical != canonical.lower() else canonical.capitalize()


def detect_skills(description: str) -> tuple[list[str], list[str]]:
    """Skills named in a job description, split into required and preferred by the line they first appear on."""
    description = description or ""
    lines = [line for line in re.split(r"[\n\r]+|(?<=[.;])\s+", description) if line.strip()]
    found: list[tuple[int, int, int, str, bool]] = []
    candidates = list(_vocabulary().values())
    if _C_LANGUAGE.search(description):
        candidates.append("C")
    for order, name in enumerate(candidates):
        if name == "C":
            index = next((i for i, line in enumerate(lines) if _C_LANGUAGE.search(line)), len(lines))
        else:
            if not scoring.contains_term(description, name):
                continue
            index = next((i for i, line in enumerate(lines) if scoring.contains_term(line, name)), len(lines))
        line = lines[index] if index < len(lines) else ""
        position = line.casefold().find(name.casefold())
        found.append((index, position if position >= 0 else len(line), order, name, bool(_PREFERRED_MARKERS.search(line))))
    required: list[str] = []
    preferred: list[str] = []
    for _index, _position, _order, name, is_preferred in sorted(found):
        (preferred if is_preferred else required).append(_display_name(description, name))
    # A more specific skill already covers its prefix ("Spring Boot" covers "Spring").
    def drop_covered(items: list[str], others: list[str]) -> list[str]:
        everything = [value.casefold() for value in items + others]
        return [item for item in items if not any(other != item.casefold() and other.startswith(item.casefold() + " ") for other in everything)]
    return drop_covered(required, preferred)[:MAX_SKILLS], drop_covered(preferred, required)[:MAX_SKILLS]


def parse_skill_text(value: str | None) -> list[str]:
    """Skills typed by the student: one per line or comma separated, de-duplicated, length-limited."""
    output: list[str] = []
    for item in re.split(r"[\n,]+", value or ""):
        clean = " ".join(item.split())[:MAX_SKILL_CHARS]
        if clean and clean.casefold() not in {existing.casefold() for existing in output}:
            output.append(clean)
    return output[:MAX_SKILLS]


def compare(resume_text: str, title: str, description: str, required: list[str], preferred: list[str]) -> dict[str, Any]:
    """Run the application ATS analysis against an ad-hoc job and return the parts a student needs."""
    job = SimpleNamespace(title=title, description=description, required_skills=required,
                          optional_skills=preferred, minimum_score=None)
    score, detail = scoring.analyze(resume_text, job)

    def skill_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{"skill": row.get("skill"), "matched": bool(row.get("matched")), "exact_match": bool(row.get("exact_match")),
                 "match_type": row.get("match_type"), "reason": row.get("reason"),
                 "evidence": [str(item)[:300] for item in (row.get("detailed_evidence") or [])[:2]]}
                for row in rows]

    return {
        "score": score,
        "scores": {key: value for key, value in (detail.get("scores") or {}).items() if value is not None},
        "weights": detail.get("weights") or {},
        "required_skills": skill_rows(detail.get("required_skills") or []),
        "preferred_skills": skill_rows(detail.get("optional_skills") or []),
        "missing_skills": detail.get("missing_skills") or {"critical": [], "related": [], "optional": []},
        "strengths": list(detail.get("strengths") or [])[:8],
        "recommendations": list(detail.get("recommendations") or [])[:8],
        "job_description_relevance": (detail.get("job_description_relevance") or {}).get("score"),
    }
