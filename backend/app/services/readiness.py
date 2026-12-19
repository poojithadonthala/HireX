"""Placement readiness: a student-facing practice indicator built from results HireX already holds.

Each area is a 0-100 value; the score is the plain average of the areas that have results.
Areas without results are left out rather than counted as zero. It is guidance for the student,
not a hiring decision, and is not shown to recruiters.
"""
from __future__ import annotations

from typing import Any

STRONG_THRESHOLD = 70

AREAS = (
    ("resume", "Resume match"),
    ("assessments", "Assessments"),
    ("interviews", "AI interviews"),
)


def _average(values: list[float]) -> int | None:
    clean = [max(0.0, min(100.0, float(value))) for value in values if value is not None]
    return round(sum(clean) / len(clean)) if clean else None


def compute_readiness(*, resume_score: float | None, resume_job_title: str | None = None,
                      missing_skills: list[str] | None = None,
                      assessment_percentages: list[float] | None = None, weak_topics: list[str] | None = None,
                      interview_scores: list[float] | None = None) -> dict[str, Any]:
    """Combine the latest current resume analysis, completed test percentages and interview averages."""
    values = {
        "resume": None if resume_score is None else round(max(0.0, min(100.0, float(resume_score)))),
        "assessments": _average(assessment_percentages or []),
        "interviews": _average(interview_scores or []),
    }
    counts = {
        "resume": 0 if resume_score is None else 1,
        "assessments": len([value for value in assessment_percentages or [] if value is not None]),
        "interviews": len([value for value in interview_scores or [] if value is not None]),
    }
    present = [value for value in values.values() if value is not None]
    tips: list[dict[str, str]] = []
    missing = [skill for skill in (missing_skills or []) if skill][:3]
    topics = [topic for topic in (weak_topics or []) if topic][:3]
    for key, label in AREAS:
        value = values[key]
        if value is None or value >= STRONG_THRESHOLD:
            continue
        if key == "resume":
            detail = f" It is missing evidence for {', '.join(missing)}." if missing else ""
            tips.append({"area": key, "page": "Resume",
                         "text": f"Your latest resume analysis{' for ' + resume_job_title if resume_job_title else ''} scored {value}/100.{detail} "
                                 "Follow its improvement plan, then upload an updated resume and analyse it again."})
        elif key == "assessments":
            detail = f" Focus on {', '.join(topics)}." if topics else ""
            tips.append({"area": key, "page": "Tests & Assessments",
                         "text": f"Your completed tests average {value}%.{detail} Take a practice test and read the explanations for questions you missed."})
        else:
            tips.append({"area": key, "page": "AI Interviews",
                         "text": f"Your interview answers average {value}/100. Run a practice interview and use the feedback on each answer."})
    for key, label in AREAS:
        if values[key] is not None:
            continue
        text = {
            "resume": "Upload a resume to one of your applications and run its analysis to include your resume match.",
            "assessments": "Complete a test (a practice test counts) to include your assessment results.",
            "interviews": "Complete a practice AI interview to include interview results.",
        }[key]
        tips.append({"area": key, "page": {"resume": "Resume", "assessments": "Tests & Assessments", "interviews": "AI Interviews"}[key], "text": text})
    if not tips:
        tips.append({"area": "all", "page": "", "text": "All three areas are at 70 or above. Keep practising to stay ready."})
    return {
        "score": round(sum(present) / len(present)) if present else None,
        "coverage": len(present),
        "areas": [{"key": key, "label": label, "value": values[key], "results": counts[key]} for key, label in AREAS],
        "tips": tips[:5],
        "strong_threshold": STRONG_THRESHOLD,
        "note": "A practice indicator from your own results, not a hiring decision. Recruiters do not see it.",
    }
