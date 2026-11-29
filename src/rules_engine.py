"""Deterministic Eligibility Rules Engine (E in {0, 1})."""
from __future__ import annotations

from typing import Any, Dict, List

from src.schemas import EligibilityResult, RuleCheckDetail


class DeterministicRulesEngine:
    def __init__(self, experience_tolerance_years: float = 0.5):
        self.experience_tolerance_years = experience_tolerance_years

    def evaluate(self, job: Dict[str, Any], resume: Dict[str, Any]) -> EligibilityResult:
        hc = job.get("hard_constraints") or {}
        passed: List[RuleCheckDetail] = []
        failed: List[RuleCheckDetail] = []
        warnings: List[RuleCheckDetail] = []

        # 1. Minimum experience years
        min_exp = float(hc.get("min_years_experience") or 0.0)
        cand_exp = float(resume.get("total_experience_years") or 0.0)
        if min_exp > 0:
            ok = cand_exp >= (min_exp - self.experience_tolerance_years)
            d = RuleCheckDetail(
                rule_name="Minimum Years of Experience",
                passed=ok,
                required=f">= {min_exp:.1f} yrs (tolerance -{self.experience_tolerance_years:.1f} yr)",
                actual=f"{cand_exp:.1f} yrs",
                severity="hard",
            )
            (passed if ok else failed).append(d)

        # 2. Mandatory Work Authorization
        req_auth = hc.get("required_work_auth")
        cand_auth = resume.get("work_authorization") or "Unspecified"
        if req_auth:
            ok = cand_auth.strip().lower() == req_auth.strip().lower()
            d = RuleCheckDetail(
                rule_name="Work Authorization",
                passed=ok,
                required=req_auth,
                actual=cand_auth,
                severity="hard",
            )
            (passed if ok else failed).append(d)

        # 3. Mandatory Certification / License
        req_cert = hc.get("required_certification")
        cand_certs = resume.get("certifications") or []
        if req_cert:
            ok = any(c.strip().lower() == req_cert.strip().lower() for c in cand_certs)
            d = RuleCheckDetail(
                rule_name="Mandatory Certification / License",
                passed=ok,
                required=req_cert,
                actual=", ".join(cand_certs) if cand_certs else "None listed",
                severity="hard",
            )
            (passed if ok else failed).append(d)

        # 4. Mandatory PhD
        if bool(hc.get("required_phd", False)):
            edu = resume.get("education") or "Unspecified"
            ok = "ph.d" in edu.lower() or "phd" in edu.lower() or "doctorate" in edu.lower()
            d = RuleCheckDetail(
                rule_name="PhD Requirement",
                passed=ok,
                required="Ph.D. / Doctorate",
                actual=edu,
                severity="hard",
            )
            (passed if ok else failed).append(d)

        # 5. Soft warning for Onsite location mismatch
        remote_policy = (job.get("remote_policy") or "Hybrid").strip()
        job_loc = (job.get("location") or "").strip()
        cand_loc = (resume.get("location") or "").strip()
        if remote_policy.lower() == "onsite" and job_loc and cand_loc and job_loc.lower() != cand_loc.lower():
            warnings.append(
                RuleCheckDetail(
                    rule_name="Onsite Location Alignment",
                    passed=False,
                    required=f"{job_loc} (Onsite)",
                    actual=cand_loc,
                    severity="warning",
                )
            )

        eligible = len(failed) == 0
        return EligibilityResult(
            eligible=eligible,
            eligibility_score=1.0 if eligible else 0.0,
            passed_rules=passed,
            failed_rules=failed,
            warnings=warnings,
        )
