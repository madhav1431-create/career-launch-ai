import unittest
from fractions import Fraction
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from core.job_recommendations import ROLE_PROFILES
from core.orchestrator import Orchestrator


class JobGuidanceTests(unittest.TestCase):
    def analyze(self, resume, description="Required: SQL.\nPreferred: Power BI.", review=None):
        with patch("core.orchestrator.extract_text_from_pdf", return_value=resume):
            return Orchestrator().run(
                "sample.pdf", description, "Data Analyst", include_ai=False, review=review,
            )

    def test_required_coverage_and_preferred_gaps_are_separate(self):
        state = self.analyze("Used SQL to build reports.")
        selected = state["job_guidance"]["selected_job"]
        self.assertEqual(selected["status"], "requirements_covered")
        self.assertEqual(selected["required_count"], 1)
        self.assertEqual(selected["matched_required_count"], 1)
        self.assertEqual(selected["required_coverage"], 100)
        self.assertEqual(selected["preferred_coverage"], 0)
        self.assertEqual(selected["required_skills"], [{
            "skill": "sql",
            "matched": True,
            "resume_source": "resume",
            "resume_line": "Used SQL to build reports.",
            "requirement_source": "job_description",
            "requirement_line": "Required: SQL.",
        }])
        self.assertEqual(state["match_score"], 100)
        self.assertEqual(state["missing_skills"], [])
        self.assertEqual(state["missing_preferred_skills"], ["power bi"])

    def test_a_single_missing_required_skill_keeps_gaps_status(self):
        state = self.analyze("Used SQL.", "Required: SQL and Python.")
        selected = state["job_guidance"]["selected_job"]
        self.assertEqual(selected["status"], "gaps_to_review")
        self.assertEqual(selected["required_coverage"], 50)
        self.assertEqual(selected["required_skills"][0]["skill"], "python")
        self.assertEqual(selected["required_skills"][0]["resume_source"], "missing")

    def test_preferred_only_and_unrecognized_requirements_are_unscored(self):
        for description in ("Preferred: SQL.", "Clear written communication."):
            with self.subTest(description=description):
                selected = self.analyze("Used SQL.", description)["job_guidance"]["selected_job"]
                self.assertEqual(selected["status"], "insufficient_requirements")
                self.assertEqual(selected["required_count"], 0)
                self.assertIsNone(selected["required_coverage"])
        preferred = self.analyze("Used SQL.", "Preferred: SQL.")["job_guidance"]["selected_job"]
        self.assertEqual(preferred["preferred_coverage"], 100)

    def test_confirmed_review_drives_all_recommendations_and_keeps_provenance(self):
        state = self.analyze("Used SQL.", review={
            "resume_skills": ["power bi"],
            "required_skills": ["sql"],
            "preferred_skills": ["power bi"],
        })
        guidance = state["job_guidance"]
        selected = guidance["selected_job"]
        self.assertEqual(selected["required_coverage"], 0)
        self.assertEqual(selected["required_skills"][0]["resume_source"], "excluded")
        self.assertEqual(selected["required_skills"][0]["resume_line"], "Used SQL.")
        self.assertEqual(selected["preferred_skills"][0]["resume_source"], "user_confirmed")
        self.assertIsNone(selected["preferred_skills"][0]["resume_line"])
        self.assertEqual(len(guidance["recommended_roles"]), 1)
        reporting = guidance["recommended_roles"][0]
        matched = [row for row in reporting["required_skills"] if row["matched"]]
        self.assertEqual([row["skill"] for row in matched], ["power bi"])
        self.assertEqual(matched[0]["resume_source"], "user_confirmed")
        self.assertEqual(reporting["fit_vs_selected"], "higher")

    def test_negated_skill_counts_only_after_explicit_review(self):
        resume = "No experience with SQL."
        original = self.analyze(resume)["job_guidance"]
        row = original["selected_job"]["required_skills"][0]
        self.assertFalse(row["matched"])
        self.assertEqual(row["resume_source"], "negated")
        self.assertEqual(original["recommended_roles"], [])
        reviewed = self.analyze(resume, review={
            "resume_skills": ["sql"], "required_skills": ["sql"], "preferred_skills": [],
        })["job_guidance"]["selected_job"]["required_skills"][0]
        self.assertTrue(reviewed["matched"])
        self.assertEqual(reviewed["resume_source"], "user_confirmed")
        self.assertIsNone(reviewed["resume_line"])

    def test_user_requirement_reclassification_keeps_quote_and_review_source(self):
        state = self.analyze("Used SQL.", review={
            "resume_skills": ["sql"], "required_skills": ["power bi"], "preferred_skills": ["sql"],
        })
        selected = state["job_guidance"]["selected_job"]
        self.assertEqual(selected["required_skills"][0]["requirement_source"], "user_confirmed")
        self.assertEqual(selected["required_skills"][0]["requirement_line"], "Preferred: Power BI.")
        self.assertEqual(selected["preferred_skills"][0]["requirement_source"], "user_confirmed")
        self.assertEqual(selected["preferred_skills"][0]["requirement_line"], "Required: SQL.")

    def test_eligibility_quotes_remain_unresolved_even_when_skills_match(self):
        conditions = (
            "At least 3 years of relevant experience.",
            "A bachelor's degree in a related subject.",
            "A current professional licence is required.",
            "Location: Bengaluru; hybrid work.",
            "Must be authorized to work in India; no visa sponsorship.",
        )
        description = "Required: SQL.\n" + "\n".join(conditions)
        selected = self.analyze("Used SQL. Bachelor's degree. 10 years of experience.", description)["job_guidance"]["selected_job"]
        checks = selected["eligibility_checks"]
        self.assertEqual(selected["status"], "requirements_covered")
        self.assertEqual([check["requirement_line"] for check in checks], list(conditions))
        self.assertEqual({check["category"] for check in checks}, {
            "experience", "qualification", "licence", "location", "work_authorization",
        })
        self.assertTrue(all(check["status"] == "needs_confirmation" for check in checks))
        self.assertIn("unverified", selected["eligibility_note"])

    def test_empty_skills_yield_no_role_suggestions(self):
        guidance = self.analyze("Strong written communication.")["job_guidance"]
        self.assertEqual(guidance["recommended_roles"], [])
        self.assertEqual(guidance["selected_job"]["status"], "gaps_to_review")

    def test_spelled_out_years_and_degree_abbreviations_are_quoted_for_confirmation(self):
        line = "At least three years of experience required."
        checks = self.analyze("Used SQL.", "Required: SQL.\n" + line)["job_guidance"]["selected_job"]["eligibility_checks"]
        self.assertEqual(checks, [{"category": "experience", "requirement_line": line, "status": "needs_confirmation"}])
        for qualification in ("B.Tech", "B.E.", "BSc", "MSc", "MBA", "BS", "MS"):
            with self.subTest(qualification=qualification):
                line = f"{qualification} or equivalent required."
                checks = self.analyze("Used SQL.", "Required: SQL.\n" + line)["job_guidance"]["selected_job"]["eligibility_checks"]
                self.assertEqual(checks, [{"category": "qualification", "requirement_line": line, "status": "needs_confirmation"}])

    def test_age_and_company_history_are_not_experience_checks(self):
        description = "Required: SQL.\nApplicants must be 18 years old.\nFounded three years ago."
        selected = self.analyze("Used SQL.", description)["job_guidance"]["selected_job"]
        self.assertEqual(selected["eligibility_checks"], [])

    def test_template_ranking_is_exact_bounded_and_independent_from_selected_jd(self):
        resume = "Built with Python, SQL, Pandas, statistics, Excel, Git, Linux and Power BI."
        first = self.analyze(resume, "Required: React.")["job_guidance"]["recommended_roles"]
        second = self.analyze(resume, "Required: SQL and Python.")["job_guidance"]["recommended_roles"]
        self.assertEqual([role["profile_id"] for role in first], [role["profile_id"] for role in second])
        self.assertEqual(len(first), 5)
        self.assertEqual(first[0]["profile_id"], "junior_data_analyst")
        coverage = [Fraction(role["matched_required_count"], role["required_count"]) for role in first]
        self.assertEqual(coverage, sorted(coverage, reverse=True))
        self.assertTrue(all(len(profile["required"]) >= 4 for profile in ROLE_PROFILES))
        for role in first:
            self.assertGreater(role["matched_required_count"], 0)
            self.assertEqual(role["scope"], "role_template")
            self.assertEqual(role["eligibility_checks"], [])
            self.assertTrue(all(row["requirement_source"] == "role_template" for row in role["required_skills"]))

    def test_builtin_selected_requirements_and_review_additions_are_distinguished(self):
        state = self.analyze("Used Python and SQL.", "")
        rows = state["job_guidance"]["selected_job"]["required_skills"]
        self.assertTrue(all(row["requirement_source"] == "role_template" for row in rows))
        reviewed = self.analyze("Used Python and SQL.", "", review={
            "resume_skills": ["python", "sql"], "required_skills": ["sql", "react"], "preferred_skills": [],
        })
        rows = reviewed["job_guidance"]["selected_job"]["required_skills"]
        self.assertEqual([row["requirement_source"] for row in rows], ["role_template", "user_confirmed"])

    def test_search_links_contain_only_the_role_title(self):
        guidance = self.analyze("Used SQL.")["job_guidance"]
        for role in [guidance["selected_job"], *guidance["recommended_roles"]]:
            linkedin, indeed = role["search_links"]
            self.assertEqual(urlsplit(linkedin["url"]).netloc, "www.linkedin.com")
            self.assertEqual(parse_qs(urlsplit(linkedin["url"]).query), {"keywords": [role["title"]]})
            self.assertEqual(urlsplit(indeed["url"]).netloc, "www.indeed.com")
            self.assertEqual(parse_qs(urlsplit(indeed["url"]).query), {"q": [role["title"]]})


if __name__ == "__main__":
    unittest.main()
