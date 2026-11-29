"""Decomposed 6-dimension compatibility scorer (zero-history cold-start ready)."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from src.rules_engine import DeterministicRulesEngine
from src.schemas import EvidenceSpan, RetrievalSignals, ScoreBreakdown
from src.taxonomy_graph import SkillKnowledgeGraph


def _word_set(items: List[str]) -> set:
    toks = set()
    for s in items:
        for t in re.findall(r"[a-z0-9+#]+", (s or "").lower()):
            if len(t) >= 2:
                toks.add(t)
    return toks


class ColdStartCompatibilityScorer:
    """Computes E, S, X, T, P, and Risk/Gap scores with strict Eligibility E=0 gating."""

    def __init__(
        self,
        skill_graph: SkillKnowledgeGraph,
        rules_engine: DeterministicRulesEngine,
        weights: Optional[Dict[str, float]] = None,
    ):
        self.skill_graph = skill_graph
        self.rules_engine = rules_engine
        self.weights = weights or {
            "w_e": 0.10,
            "w_s": 0.35,
            "w_x": 0.25,
            "w_t": 0.20,
            "w_p": 0.10,
        }

    def score_job_for_resume(
        self,
        job: Dict[str, Any],
        resume: Dict[str, Any],
        retrieval_raw: Dict[str, float],
        resume_evidence_map: Dict[str, EvidenceSpan],
        weight_overrides: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        elig = self.rules_engine.evaluate(job, resume)
        E = elig.eligibility_score

        # Exact surface keyword overlap vs canonical skill coverage
        job_surf = list(job.get("surface_core_skills") or []) + list(job.get("surface_preferred_skills") or [])
        cand_surf = list(resume.get("surface_skills") or [])
        j_set = {s.lower().strip() for s in job_surf if s}
        c_set = {s.lower().strip() for s in cand_surf if s}
        if j_set:
            exact_kw = len(j_set.intersection(c_set)) / len(j_set)
            if exact_kw == 0.0:
                jt, ct = _word_set(job_surf), _word_set(cand_surf)
                exact_kw = (len(jt.intersection(ct)) / max(len(jt), 1)) * 0.5
        else:
            exact_kw = 0.0

        core_ids = list(job.get("core_skill_ids") or [])
        pref_ids = list(job.get("preferred_skill_ids") or [])
        cand_ids = list(resume.get("canonical_skill_ids") or [])

        t_info = self.skill_graph.compute_transferability(cand_ids, core_ids, pref_ids)
        direct_core = t_info["direct_core_coverage"]
        transfer_score = t_info["transferable_skill_score"]
        pref_cov = t_info["preferred_coverage"]
        canonical_cov = min(1.0, 0.75 * direct_core + 0.25 * pref_cov) if pref_ids else direct_core

        # Experience & seniority fit (X)
        sen_delta = float(resume.get("seniority_level", 2) - job.get("seniority_level", 2))
        min_exp = float((job.get("hard_constraints") or {}).get("min_years_experience") or 0.0)
        exp_delta = float(resume.get("total_experience_years", 0.0) - min_exp)
        traj_vel = float(resume.get("trajectory_velocity_score", 0.6))
        domain_align = int(resume.get("domain") == job.get("domain"))

        sen_fit = max(0.0, 1.0 - 0.30 * abs(sen_delta))
        exp_fit = min(1.0, 0.80 + 0.05 * min(exp_delta, 4.0)) if exp_delta >= 0 else max(0.0, 0.80 + 0.25 * exp_delta)
        dom_fit = 1.0 if domain_align else 0.35

        S = min(1.0, 0.85 * direct_core + 0.15 * pref_cov)
        X = min(1.0, 0.35 * sen_fit + 0.30 * exp_fit + 0.20 * dom_fit + 0.15 * traj_vel)
        T = min(1.0, transfer_score)

        # Preference fit (P)
        remote_policy = (job.get("remote_policy") or "Hybrid").lower()
        same_loc = (job.get("location") or "").strip().lower() == (resume.get("location") or "").strip().lower()
        loc_fit = 1.0 if (remote_policy == "remote" or same_loc) else (0.65 if remote_policy == "hybrid" else 0.35)
        P = round(0.75 * loc_fit + 0.25 * E, 4)

        # Risk / Gap score
        risk = 0.0
        if E == 0.0:
            risk += 0.55
        risk += 0.25 * (1.0 - transfer_score)
        if sen_delta < -1 or sen_delta > 2:
            risk += 0.12
        if not domain_align:
            risk += 0.10
        risk_gap = round(min(1.0, risk), 4)

        w = dict(self.weights)
        if weight_overrides:
            w.update(weight_overrides)
        w_sum = sum(w.get(k, 0.0) for k in ["w_e", "w_s", "w_x", "w_t", "w_p"]) or 1.0
        raw_weighted = (
            w.get("w_e", 0.10) * E
            + w.get("w_s", 0.35) * S
            + w.get("w_x", 0.25) * X
            + w.get("w_t", 0.20) * T
            + w.get("w_p", 0.10) * P
        ) / w_sum

        weighted_match = round(raw_weighted, 4) if E == 1.0 else 0.0
        # Blend weighted compatibility (80%) + Stage-1 semantic context (20%), strictly gated by E == 1
        dense_sc = float(retrieval_raw.get("dense_score", 0.0))
        final_score = round(min(1.0, 0.80 * weighted_match + 0.20 * dense_sc), 4) if E == 1.0 else 0.0

        # Gather matched evidence spans
        ev_ids = list(t_info["matched_core_skills"]) + [
            tm.candidate_skill_id for tm in t_info["transferable_matches"]
        ]
        matched_evidence = [resume_evidence_map[s] for s in dict.fromkeys(ev_ids) if s in resume_evidence_map]

        breakdown = ScoreBreakdown(
            eligibility=E,
            core_skill_fit=round(S, 4),
            experience_fit=round(X, 4),
            transferable_fit=round(T, 4),
            preference_fit=round(P, 4),
            risk_gap_score=risk_gap,
            weighted_match_score=weighted_match,
            final_rank_score=final_score,
            status_label="Eligible" if E == 1.0 else "Ineligible",
        )
        retrieval = RetrievalSignals(
            bm25_score=float(retrieval_raw.get("bm25_score", 0.0)),
            dense_score=dense_sc,
            graph_score=float(retrieval_raw.get("graph_score", 0.0)),
            rrf_score=float(retrieval_raw.get("rrf_score", 0.0)),
            exact_keyword_overlap=round(exact_kw, 4),
            canonical_skill_coverage=round(canonical_cov, 4),
        )
        confidence = round(min(0.97, 0.65 + 0.05 * len(matched_evidence) + 0.10 * domain_align), 2)

        return {
            "eligibility": elig,
            "scores": breakdown,
            "retrieval": retrieval,
            "matched_core_skills": [self.skill_graph.id_to_name.get(s, s) for s in t_info["matched_core_skills"]],
            "missing_core_skills": [self.skill_graph.id_to_name.get(s, s) for s in t_info["missing_core_skills"]],
            "matched_preferred_skills": [self.skill_graph.id_to_name.get(s, s) for s in t_info["matched_preferred_skills"]],
            "transferable_matches": t_info["transferable_matches"],
            "evidence": matched_evidence[:8],
            "confidence": confidence,
        }
