"""Compare reviewed skills with a selected job and illustrative role checklists."""

import re
from fractions import Fraction
from urllib.parse import urlencode


# These are examples of skill combinations, not employer requirements or vacancies.
# Every checklist has at least four required skills so a single match cannot look complete.
ROLE_PROFILES = (
    {
        "profile_id": "data_reporting_assistant",
        "title": "Data Reporting Assistant",
        "required": ("excel", "sql", "statistics", "power bi"),
        "preferred": ("python", "tableau"),
    },
    {
        "profile_id": "junior_data_analyst",
        "title": "Junior Data Analyst",
        "required": ("python", "sql", "pandas", "statistics", "excel"),
        "preferred": ("power bi", "tableau", "git"),
    },
    {
        "profile_id": "python_automation_developer",
        "title": "Python Automation Developer",
        "required": ("python", "git", "linux", "api"),
        "preferred": ("pandas", "sql", "docker"),
    },
    {
        "profile_id": "junior_frontend_developer",
        "title": "Junior Frontend Developer",
        "required": ("html", "css", "javascript", "git"),
        "preferred": ("react", "typescript", "rest api"),
    },
    {
        "profile_id": "junior_react_developer",
        "title": "Junior React Developer",
        "required": ("html", "css", "javascript", "react", "git"),
        "preferred": ("typescript", "rest api"),
    },
    {
        "profile_id": "junior_python_backend_developer",
        "title": "Junior Python Backend Developer",
        "required": ("python", "sql", "rest api", "git"),
        "preferred": ("flask", "fastapi", "docker"),
    },
    {
        "profile_id": "junior_java_backend_developer",
        "title": "Junior Java Backend Developer",
        "required": ("java", "sql", "rest api", "git"),
        "preferred": ("docker", "linux", "postgresql"),
    },
    {
        "profile_id": "junior_data_engineer",
        "title": "Junior Data Engineer",
        "required": ("python", "sql", "git", "linux"),
        "preferred": ("airflow", "spark", "docker"),
    },
    {
        "profile_id": "junior_machine_learning_developer",
        "title": "Junior Machine Learning Developer",
        "required": ("python", "machine learning", "scikit-learn", "git"),
        "preferred": ("pandas", "numpy", "docker"),
    },
)

ROLE_DISCLAIMER = (
    "Illustrative skill checklist for exploring roles. Check each vacancy's full requirements."
)
ELIGIBILITY_NOTE = (
    "Employer eligibility remains unverified. Confirm experience, qualifications, licences, "
    "location, and work authorization against the full vacancy."
)

# Collect the employer's words for confirmation. No resume attributes are inferred.
_ELIGIBILITY_PATTERNS = {
    "experience": re.compile(
        r"\b(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)"
        r"\s*(?:\+|[-–]\s*\d{1,2})?\s*(?:years?|yrs?)\b"
        r"(?!\s+(?:old|of\s+age|ago)\b)", re.I
    ),
    "qualification": re.compile(
        r"\b(?:bachelor(?:['’]s)?|master(?:['’]s)?\s+(?:degree|in|of)|doctorate|ph\.?d\.?"
        r"|degree|diploma|graduate|undergraduate|education|qualification"
        r"|b\.?\s*tech|m\.?\s*tech|b\.?\s*sc|m\.?\s*sc|mba"
        r"|(?-i:B\.?\s*E\.?|B\.?\s*S\.?|M\.?\s*S\.?))\b", re.I
    ),
    "licence": re.compile(r"\b(?:licen[cs]e[sd]?|certifications?|certified|registration)\b", re.I),
    "location": re.compile(
        r"\blocation\s*:|\bbased\s+in\b|\bon[- ]site\b|\bhybrid\b"
        r"|^remote$|\bremote\s+(?:work|role|position)\b"
        r"|\b(?:work|role|position|location)\b.*\bremote\b", re.I
    ),
    "work_authorization": re.compile(
        r"\bwork\s+(?:authori[sz]ation|permit|visa)|\bauthori[sz]ed\s+to\s+work\b"
        r"|\b(?:visas?|sponsorship|citizenship|citizen|permanent\s+resident)\b"
        r"|\bright\s+to\s+work\b|\beligible\s+to\s+work\b", re.I
    ),
}


def build_job_guidance(state):
    """Use final reviewed skill lists while retaining evidence and the selected target."""
    selected = _assessment(
        state,
        profile_id="selected_target",
        title=state["target_role"],
        required=state["required_skills"],
        preferred=state["preferred_skills"],
        scope="selected_job",
    )
    recommendations = []
    for profile in ROLE_PROFILES:
        if profile["title"].casefold() == state["target_role"].casefold():
            continue
        assessment = _assessment(state, scope="role_template", **profile)
        if assessment["matched_required_count"]:
            recommendations.append(assessment)
    recommendations.sort(key=_ranking_key)
    selected_coverage = (
        Fraction(selected["matched_required_count"], selected["required_count"])
        if selected["required_count"] else None
    )
    for role in recommendations:
        role["fit_vs_selected"] = "unknown"
        if selected_coverage is not None:
            coverage = Fraction(role["matched_required_count"], role["required_count"])
            role["fit_vs_selected"] = "same"
            if coverage > selected_coverage:
                role["fit_vs_selected"] = "higher"
            elif coverage < selected_coverage:
                role["fit_vs_selected"] = "lower"
    return {
        "selected_job": selected,
        "recommended_roles": recommendations[:5],
        "comparison_note": "Coverage compares different skill checklists. Review each vacancy's full requirements.",
    }


def _assessment(state, *, profile_id, title, required, preferred, scope):
    required_rows = [_skill_row(state, skill, "required", scope) for skill in required]
    preferred_rows = [_skill_row(state, skill, "preferred", scope) for skill in preferred]
    matched_required = sum(row["matched"] for row in required_rows)
    matched_preferred = sum(row["matched"] for row in preferred_rows)
    status = "requirements_covered"
    if not required_rows:
        status = "insufficient_requirements"
    elif matched_required < len(required_rows):
        status = "gaps_to_review"

    selected = scope == "selected_job"
    return {
        "profile_id": profile_id,
        "title": title,
        "scope": scope,
        "source": state["jd_source"] if selected else "role_template",
        "status": status,
        "required_count": len(required_rows),
        "matched_required_count": matched_required,
        "required_coverage": round(100 * matched_required / len(required_rows)) if required_rows else None,
        "preferred_count": len(preferred_rows),
        "matched_preferred_count": matched_preferred,
        "preferred_coverage": round(100 * matched_preferred / len(preferred_rows)) if preferred_rows else None,
        "required_skills": required_rows,
        "preferred_skills": preferred_rows,
        "eligibility_checks": _eligibility_checks(state["jd_text"]) if selected else [],
        "eligibility_note": ELIGIBILITY_NOTE,
        "disclaimer": (
            "Skill coverage uses the reviewed requirements and resume skills."
            if selected else ROLE_DISCLAIMER
        ),
        "search_links": [
            {"label": "LinkedIn", "url": "https://www.linkedin.com/jobs/search/?" + urlencode({"keywords": title})},
            {"label": "Indeed", "url": "https://www.indeed.com/jobs?" + urlencode({"q": title})},
        ],
    }


def _skill_row(state, skill, kind, scope):
    matched = skill in state["resume_skills"]
    line = state["skill_evidence"].get(skill)
    resume_source = "resume" if line else "user_confirmed"
    if not matched:
        line = state["excluded_skill_evidence"].get(skill)
        resume_source = "excluded"
        if not line:
            line = state["negated_skill_evidence"].get(skill)
            resume_source = "negated" if line else "missing"

    requirement_line = None
    requirement_source = "role_template"
    if scope == "selected_job":
        requirement_line = state["requirement_evidence"].get(skill)
        original_group = state[f"original_{kind}_skills"]
        requirement_source = "user_confirmed"
        if skill in original_group:
            requirement_source = "job_description" if requirement_line else "role_template"

    return {
        "skill": skill,
        "matched": matched,
        "resume_source": resume_source,
        "resume_line": line,
        "requirement_source": requirement_source,
        "requirement_line": requirement_line,
    }


def _eligibility_checks(jd_text):
    checks = []
    seen = set()
    for raw_line in jd_text.splitlines():
        line = raw_line.strip()
        for category, expression in _ELIGIBILITY_PATTERNS.items():
            if expression.search(line) and (category, line) not in seen:
                checks.append({
                    "category": category,
                    "requirement_line": line,
                    "status": "needs_confirmation",
                })
                seen.add((category, line))
    return checks


def _ranking_key(role):
    return (
        -Fraction(role["matched_required_count"], role["required_count"]),
        -role["matched_required_count"],
        -role["matched_preferred_count"],
        role["title"],
    )
