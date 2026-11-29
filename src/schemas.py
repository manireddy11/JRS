"""Pydantic schemas compatible with both Pydantic v1 and v2."""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


def to_dict(model: BaseModel) -> Dict[str, Any]:
    if hasattr(model, "model_dump"):
        return model.model_dump()
    return model.dict()


class EvidenceSpan(BaseModel):
    skill_or_claim: str
    canonical_id: Optional[str] = None
    source_section: str = "Resume"
    quote: str = ""
    recency_year: Optional[int] = None
    proficiency_signal: str = "demonstrated"


class RoleEntry(BaseModel):
    title: str
    company: str = ""
    start_year: Optional[int] = None
    end_year: Optional[Any] = None
    duration_years: float = 0.0
    highlights: List[str] = Field(default_factory=list)


class HardConstraints(BaseModel):
    min_years_experience: float = 0.0
    required_work_auth: Optional[str] = None
    required_certification: Optional[str] = None
    required_phd: bool = False


class ParsedResume(BaseModel):
    candidate_id: str
    name: str
    domain: str = "general"
    sub_track: str = "general"
    location: str = ""
    country: str = ""
    work_authorization: str = ""
    seniority_level: int = 2
    seniority_label: str = "Mid / IC2"
    total_experience_years: float = 0.0
    trajectory_type: str = "steady"
    trajectory_velocity_score: float = 0.6
    current_title: str = ""
    education: str = ""
    certifications: List[str] = Field(default_factory=list)
    canonical_skill_ids: List[str] = Field(default_factory=list)
    surface_skills: List[str] = Field(default_factory=list)
    roles: List[RoleEntry] = Field(default_factory=list)
    evidence_spans: List[EvidenceSpan] = Field(default_factory=list)
    tokens: List[str] = Field(default_factory=list)
    resume_text: str = ""


class ParsedJob(BaseModel):
    job_id: str
    domain: str = "general"
    sub_track: str = "general"
    company: str = ""
    title: str
    seniority_level: int = 2
    seniority_label: str = "Mid / IC2"
    location: str = ""
    remote_policy: str = "Hybrid"
    hard_constraints: HardConstraints = Field(default_factory=HardConstraints)
    core_skill_ids: List[str] = Field(default_factory=list)
    preferred_skill_ids: List[str] = Field(default_factory=list)
    surface_core_skills: List[str] = Field(default_factory=list)
    surface_preferred_skills: List[str] = Field(default_factory=list)
    tokens: List[str] = Field(default_factory=list)
    jd_text: str = ""


class RuleCheckDetail(BaseModel):
    rule_name: str
    passed: bool
    required: str
    actual: str
    severity: str = "hard"


class EligibilityResult(BaseModel):
    eligible: bool
    eligibility_score: float
    passed_rules: List[RuleCheckDetail] = Field(default_factory=list)
    failed_rules: List[RuleCheckDetail] = Field(default_factory=list)
    warnings: List[RuleCheckDetail] = Field(default_factory=list)


class TransferableMatch(BaseModel):
    required_skill_id: str
    required_skill_name: str
    candidate_skill_id: str
    candidate_skill_name: str
    transfer_weight: float
    path: List[str] = Field(default_factory=list)


class ScoreBreakdown(BaseModel):
    eligibility: float = Field(..., ge=0.0, le=1.0)
    core_skill_fit: float = Field(..., ge=0.0, le=1.0)
    experience_fit: float = Field(..., ge=0.0, le=1.0)
    transferable_fit: float = Field(..., ge=0.0, le=1.0)
    preference_fit: float = Field(..., ge=0.0, le=1.0)
    risk_gap_score: float = Field(..., ge=0.0, le=1.0)
    weighted_match_score: float = Field(..., ge=0.0, le=1.0)
    final_rank_score: float = Field(..., ge=0.0, le=1.0)
    status_label: str = "Eligible"


class RetrievalSignals(BaseModel):
    bm25_score: float = 0.0
    dense_score: float = 0.0
    graph_score: float = 0.0
    rrf_score: float = 0.0
    exact_keyword_overlap: float = 0.0
    canonical_skill_coverage: float = 0.0


class MatchResult(BaseModel):
    job_id: str
    job_title: str
    company: str
    location: str
    remote_policy: str
    domain: str
    seniority_label: str
    scores: ScoreBreakdown
    retrieval: RetrievalSignals
    eligibility_details: EligibilityResult
    matched_core_skills: List[str] = Field(default_factory=list)
    missing_core_skills: List[str] = Field(default_factory=list)
    matched_preferred_skills: List[str] = Field(default_factory=list)
    transferable_matches: List[TransferableMatch] = Field(default_factory=list)
    evidence: List[EvidenceSpan] = Field(default_factory=list)
    explanation_summary: str = ""
    detailed_explanation: List[str] = Field(default_factory=list)
    confidence: float = 0.85


class LatencyTelemetry(BaseModel):
    parse_ms: float = 0.0
    store_3db_ms: float = 0.0
    bm25_ms: float = 0.0
    faiss_ms: float = 0.0
    graph_sql_ms: float = 0.0
    rerank_ms: float = 0.0
    total_ms: float = 0.0


class UploadRecommendResponse(BaseModel):
    candidate: ParsedResume
    stored_in_dbs: Dict[str, Any]
    latency_ms: LatencyTelemetry
    recalled_pool_size: int
    total_jobs_searched: int
    matches: List[MatchResult]
    profile_warnings: List[str] = Field(default_factory=list)


class ProfileEditRequest(BaseModel):
    """Inline confirmation of the locally parsed profile (zero LLM calls)."""

    candidate_id: str
    name: Optional[str] = None
    current_title: Optional[str] = None
    location: Optional[str] = None
    country: Optional[str] = None
    work_authorization: Optional[str] = None
    total_experience_years: Optional[float] = None
    education: Optional[str] = None
    certifications: Optional[List[str]] = None
    canonical_skill_ids: Optional[List[str]] = None
    surface_skills: Optional[List[str]] = None
    top_k: int = 15
    include_ineligible: bool = True
    domain_filter: Optional[str] = None
    w_e: Optional[float] = None
    w_s: Optional[float] = None
    w_x: Optional[float] = None
    w_t: Optional[float] = None
    w_p: Optional[float] = None


class RawTextResumeRequest(BaseModel):
    raw_text: str
    candidate_id: Optional[str] = None
    top_k: int = 15
    include_ineligible: bool = True
    domain_filter: Optional[str] = None
    w_e: Optional[float] = None
    w_s: Optional[float] = None
    w_x: Optional[float] = None
    w_t: Optional[float] = None
    w_p: Optional[float] = None
