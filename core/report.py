"""Shared upload limits, review validation and dashboard responses."""

import json

from agents.practice_projects import practice_project
from engine import role_skill_requirements, skills


MAX_PDF_BYTES = 8 * 1024 * 1024
MAX_JOB_TEXT = 16_000
REVIEW_FIELDS = ("resume_skills", "required_skills", "preferred_skills")
SKILL_CATALOG = frozenset(skills)
PREVIEW_FIELDS = (
    "target_role", "jd_source", *REVIEW_FIELDS, "skill_evidence",
    "negated_skill_evidence", "requirement_evidence",
)
RESULT_FIELDS = (
    *PREVIEW_FIELDS, "jd_skills", "matched_skills", "match_score", "overview",
    "missing_skills", "matched_preferred_skills", "missing_preferred_skills",
    "preferred_match_score", "review_applied", "roadmap",
    "project_recommendations", "certifications",
    "career_strategy", "interview_questions", "career_readiness_score",
    "agent_logs", "hiring_simulation", "risk_assessment", "ai_enabled",
    "job_guidance",
)


class InvalidUpload(ValueError):
    pass


def validate_pdf(data, label):
    if len(data) > MAX_PDF_BYTES:
        raise InvalidUpload(f"{label} must be 8 MB or smaller.")
    if not data.startswith(b"%PDF-"):
        raise InvalidUpload(f"{label} must be a PDF.")
    return data


def preview_report(state):
    return dict(success=True, skill_catalog=skills, **{key: state[key] for key in PREVIEW_FIELDS})


def report(state, *, demo=False):
    return dict(
        success=True,
        demo=demo,
        priority_gaps=priority_gaps(state),
        **{key: state[key] for key in RESULT_FIELDS},
    )


def priority_gaps(state):
    """Show required gaps first and follow the roadmap within each group."""
    roadmap = {step["skill"]: step for step in state["roadmap"]}
    checklist = role_skill_requirements[state["target_role"]] if state["jd_source"] == "role_based" else ()
    gaps = []
    for kind, field in (("required", "missing_skills"), ("preferred", "missing_preferred_skills")):
        ordered = sorted(state[field], key=lambda skill: roadmap.get(skill, {}).get("step", float("inf")))
        for skill in ordered:
            negated = state["negated_skill_evidence"].get(skill)
            evidence = state["excluded_skill_evidence"].get(skill)
            requirement = state["requirement_evidence"].get(skill)
            practice = roadmap.get(skill, {}).get("practice") or practice_project(skill)
            gaps.append({
                "skill": skill,
                "kind": kind,
                "requirement_line": requirement,
                "requirement_source": "description" if requirement else "checklist" if skill in checklist else "review",
                "resume_line": evidence or negated,
                "resume_status": "excluded" if evidence else "negated" if negated else "missing",
                "action": practice["project"],
                "practice": practice,
            })
            if len(gaps) == 3:
                return gaps
    return gaps


def parse_review(raw):
    if raw is None:
        return None
    try:
        review = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise InvalidUpload("The skill review is invalid. Review the extracted skills again.") from error
    if not isinstance(review, dict) or set(review) != set(REVIEW_FIELDS):
        raise InvalidUpload("Confirm all three skill lists before scoring.")
    for field in REVIEW_FIELDS:
        values = review[field]
        if (
            not isinstance(values, list)
            or len(values) > len(SKILL_CATALOG)
            or any(not isinstance(skill, str) or skill not in SKILL_CATALOG for skill in values)
            or len(set(values)) != len(values)
        ):
            raise InvalidUpload("The skill review must contain supported skills with no duplicates.")
    if set(review["required_skills"]) & set(review["preferred_skills"]):
        raise InvalidUpload("A job skill can be required or preferred.")
    return review
