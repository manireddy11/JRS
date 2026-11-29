"""End-to-End 100% Local Cold-Start Resume Upload -> 3-DB Storage -> 3-Channel Retrieval -> Ranked Jobs Pipeline."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from src.config import Settings, settings
from src.manual_parser import ManualRecruitmentParser, extract_text_from_file
from src.rules_engine import DeterministicRulesEngine
from src.schemas import (
    LatencyTelemetry,
    MatchResult,
    ParsedResume,
    RoleEntry,
    UploadRecommendResponse,
    to_dict,
)
from src.scoring import ColdStartCompatibilityScorer
from src.storage_3db import SymmetricThreeDBStore
from src.taxonomy_graph import SkillKnowledgeGraph
from src.tokenizer import tokenize


def _rrf_fuse(channel_maps: List[Dict[str, float]], k_rrf: int = 60) -> Dict[str, float]:
    fused: Dict[str, float] = {}
    for cmap in channel_maps:
        ranked = sorted(cmap.items(), key=lambda x: -x[1])
        for rank, (jid, sc) in enumerate(ranked, start=1):
            if sc <= 0:
                continue
            fused[jid] = fused.get(jid, 0.0) + 1.0 / (k_rrf + rank)
    return fused


class ColdStartPlatformPipeline:
    """Zero-LLM-API local platform supporting 1M+ jobs across 3 synchronized DB formats."""

    def __init__(self, cfg: Settings = settings, auto_seed: bool = True):
        self.cfg = cfg
        self.store = SymmetricThreeDBStore(cfg)

        if auto_seed:
            self._seed_initial_data()

        esco_csv = self.cfg.data_dir / "esco" / "skills_en.csv"
        self.skill_graph = SkillKnowledgeGraph(
            self.store.get_skill_ontology(),
            esco_csv_path=esco_csv if esco_csv.exists() else None,
        )
        self.parser = ManualRecruitmentParser(self.skill_graph)
        self.rules_engine = DeterministicRulesEngine(
            experience_tolerance_years=self.cfg.experience_tolerance_years
        )
        self.scorer = ColdStartCompatibilityScorer(
            skill_graph=self.skill_graph,
            rules_engine=self.rules_engine,
            weights=self.cfg.score_weights,
        )

    def _seed_initial_data(self) -> None:
        counts = self.store.get_counts()
        if counts["ontology_skills"] == 0:
            self.store.ingest_ontology(self.cfg.data_dir / "skill_ontology.json")
        if counts["jobs_structured"] == 0:
            jobs_path = self.cfg.data_dir / "jobs.jsonl"
            if jobs_path.exists():
                jobs = [json.loads(l) for l in open(jobs_path, encoding="utf-8") if l.strip()]
                self.store.bulk_ingest_jobs(jobs, rebuild_vectors=True)

    def recommend_from_file_bytes(
        self,
        filename: str,
        content_bytes: bytes,
        top_k: int = 15,
        include_ineligible: bool = True,
        domain_filter: Optional[str] = None,
        weight_overrides: Optional[Dict[str, float]] = None,
    ) -> UploadRecommendResponse:
        raw_text = extract_text_from_file(filename, content_bytes)
        return self.recommend_from_raw_text(
            raw_text=raw_text,
            top_k=top_k,
            include_ineligible=include_ineligible,
            domain_filter=domain_filter,
            weight_overrides=weight_overrides,
        )

    def recommend_from_raw_text(
        self,
        raw_text: str,
        candidate_id: Optional[str] = None,
        top_k: int = 15,
        include_ineligible: bool = True,
        domain_filter: Optional[str] = None,
        weight_overrides: Optional[Dict[str, float]] = None,
    ) -> UploadRecommendResponse:
        t0 = time.perf_counter()

        # 1. Manual local parsing (zero LLM APIs)
        t_parse0 = time.perf_counter()
        parsed: ParsedResume = self.parser.parse_resume(raw_text, candidate_id=candidate_id)
        parse_ms = (time.perf_counter() - t_parse0) * 1000.0

        # 2. Persist fresh resume into ALL 3 DBs (SQLite JSON, FTS5 Tokens, FAISS Embeddings)
        t_store0 = time.perf_counter()
        resume_dict = to_dict(parsed)
        resume_vec, storage_receipt = self.store.store_resume_3db(resume_dict)
        store_3db_ms = (time.perf_counter() - t_store0) * 1000.0

        return self._run_3channel_match(
            parsed=parsed,
            resume_dict=resume_dict,
            resume_vec=resume_vec,
            storage_receipt=storage_receipt,
            parse_ms=parse_ms,
            store_3db_ms=store_3db_ms,
            t0=t0,
            top_k=top_k,
            include_ineligible=include_ineligible,
            domain_filter=domain_filter,
            weight_overrides=weight_overrides,
        )

    def recommend_for_existing_candidate(
        self,
        candidate_id: str,
        top_k: int = 15,
        include_ineligible: bool = True,
        domain_filter: Optional[str] = None,
        weight_overrides: Optional[Dict[str, float]] = None,
    ) -> UploadRecommendResponse:
        t0 = time.perf_counter()
        resume_dict = self.store.get_resume(candidate_id)
        if not resume_dict:
            raise KeyError(f"Candidate not found: {candidate_id}")
        parsed = ParsedResume(**resume_dict)
        resume_vec = self.store.embedder.encode([self.store._resume_embed_text(resume_dict)])[0]
        receipt = {
            "structured_db": f"sqlite:resumes (cached candidate_id={candidate_id})",
            "tokens_db": "sqlite_fts5:resumes_fts (cached)",
            "embeddings_db": "faiss:resumes (cached)",
        }
        return self._run_3channel_match(
            parsed=parsed,
            resume_dict=resume_dict,
            resume_vec=resume_vec,
            storage_receipt=receipt,
            parse_ms=0.0,
            store_3db_ms=0.0,
            t0=t0,
            top_k=top_k,
            include_ineligible=include_ineligible,
            domain_filter=domain_filter,
            weight_overrides=weight_overrides,
        )

    def recommend_with_profile_edits(
        self,
        candidate_id: str,
        edits: Dict[str, Any],
        top_k: int = 15,
        include_ineligible: bool = True,
        domain_filter: Optional[str] = None,
        weight_overrides: Optional[Dict[str, float]] = None,
    ) -> UploadRecommendResponse:
        """Apply user-confirmed profile corrections, re-persist to all 3 DBs, and re-run matching.

        This is the inline "confirm parsed profile" step: the candidate can add/remove canonical
        skills, fix experience years, and correct work authorization without re-uploading a file.
        """
        t0 = time.perf_counter()
        resume = self.store.get_resume(candidate_id)
        if not resume:
            raise KeyError(f"Candidate not found: {candidate_id}")

        warnings: List[str] = []
        for key in ("name", "current_title", "location", "country", "education"):
            val = edits.get(key)
            if val is not None and str(val).strip():
                resume[key] = str(val).strip()

        if edits.get("work_authorization") is not None:
            wa = str(edits["work_authorization"]).strip()
            if not wa or wa.lower() == "unspecified":
                resume["work_authorization"] = "Unspecified"
            else:
                # Canonicalize free-text edits (e.g. "US Citizen" -> "US Citizen / Green Card").
                canonical_wa = self.parser._extract_work_auth(wa)
                resume["work_authorization"] = canonical_wa if canonical_wa != "Unspecified" else wa

        if edits.get("total_experience_years") is not None:
            try:
                exp = float(edits["total_experience_years"])
                resume["total_experience_years"] = round(max(0.0, min(exp, 60.0)), 1)
            except (TypeError, ValueError):
                warnings.append("Experience years was not a number; kept the parsed value.")

        if edits.get("certifications") is not None:
            resume["certifications"] = sorted(
                {str(c).strip() for c in edits["certifications"] if str(c).strip()}
            )

        if edits.get("canonical_skill_ids") is not None:
            resolved: List[str] = []
            for item in edits["canonical_skill_ids"]:
                s = str(item).strip()
                if not s:
                    continue
                cid = s if s in self.skill_graph.ontology else self.skill_graph.normalize_skill(s)
                if cid:
                    resolved.append(cid)
                else:
                    warnings.append(f"Skill not in canonical taxonomy (ignored): {s}")
            canonical = sorted(set(resolved))
            resume["canonical_skill_ids"] = canonical

            canon_set = set(canonical)
            kept_surface = [
                s
                for s in (resume.get("surface_skills") or [])
                if self.skill_graph.normalize_skill(s) in canon_set
            ]
            derived_surface = [self.skill_graph.id_to_name.get(cid, cid) for cid in canonical]
            resume["surface_skills"] = sorted(set(kept_surface) | set(derived_surface))

        canonical = list(resume.get("canonical_skill_ids") or [])
        resume["domain"] = self.parser._infer_domain(canonical)
        sen_lvl, sen_lbl = self.parser._infer_seniority(
            f"{resume.get('current_title', '')} {resume.get('name', '')}",
            float(resume.get("total_experience_years") or 0.0),
        )
        resume["seniority_level"] = sen_lvl
        resume["seniority_label"] = sen_lbl

        roles = [
            RoleEntry(**r) if isinstance(r, dict) else r
            for r in (resume.get("roles") or [])
        ]
        evidence = self.parser._extract_evidence_spans(
            resume.get("resume_text", ""), roles, canonical
        )
        resume["evidence_spans"] = [to_dict(e) for e in evidence]
        resume["tokens"] = tokenize(self.store._resume_embed_text(resume))

        # Re-persist the confirmed profile into all 3 DBs (upsert keeps the same candidate_id).
        t_store0 = time.perf_counter()
        resume_vec, receipt = self.store.store_resume_3db(resume)
        store_3db_ms = (time.perf_counter() - t_store0) * 1000.0

        parsed = ParsedResume(**resume)
        return self._run_3channel_match(
            parsed=parsed,
            resume_dict=resume,
            resume_vec=resume_vec,
            storage_receipt=receipt,
            parse_ms=0.0,
            store_3db_ms=store_3db_ms,
            t0=t0,
            top_k=top_k,
            include_ineligible=include_ineligible,
            domain_filter=domain_filter,
            weight_overrides=weight_overrides,
            profile_warnings=warnings,
        )

    def _run_3channel_match(
        self,
        parsed: ParsedResume,
        resume_dict: Dict[str, Any],
        resume_vec: np.ndarray,
        storage_receipt: Dict[str, Any],
        parse_ms: float,
        store_3db_ms: float,
        t0: float,
        top_k: int,
        include_ineligible: bool,
        domain_filter: Optional[str],
        weight_overrides: Optional[Dict[str, float]],
        profile_warnings: Optional[List[str]] = None,
    ) -> UploadRecommendResponse:
        k_ch = max(self.cfg.channel_top_k, top_k * 5)

        # Channel 1: BM25 (SQLite FTS5)
        t_bm0 = time.perf_counter()
        bm25_map = self.store.search_jobs_bm25(parsed.tokens, top_k=k_ch, domain=domain_filter)
        bm25_ms = (time.perf_counter() - t_bm0) * 1000.0

        # Channel 2: Context-based semantic retrieval (FAISS all-MiniLM-L6-v2)
        t_fa0 = time.perf_counter()
        faiss_map = self.store.search_jobs_faiss(resume_vec, top_k=k_ch)
        faiss_ms = (time.perf_counter() - t_fa0) * 1000.0

        # Channel 3: Knowledge Graph (NetworkX forward expansion -> SQLite job_skills inverted index)
        t_gr0 = time.perf_counter()
        expanded_skills = self.skill_graph.expand_candidate_skills_forward(
            parsed.canonical_skill_ids, min_weight=0.40, max_hops=2
        )
        graph_map = self.store.search_jobs_graph_sql(expanded_skills, top_k=k_ch, domain=domain_filter)
        graph_sql_ms = (time.perf_counter() - t_gr0) * 1000.0

        # RRF Fusion -> hydrate ONLY Top ~100 shortlisted jobs from SQLite
        t_rr0 = time.perf_counter()
        fused = _rrf_fuse([bm25_map, faiss_map, graph_map])
        shortlist_ids = [
            jid for jid, _ in sorted(fused.items(), key=lambda x: -x[1])[: self.cfg.stage1_fused_top_k]
        ]
        hydrated_jobs = self.store.fetch_jobs_by_ids(shortlist_ids)

        # Respect domain_filter cleanly on FAISS hits as well
        if domain_filter and domain_filter != "all":
            hydrated_jobs = {
                jid: j for jid, j in hydrated_jobs.items() if j.get("domain") == domain_filter
            }

        ev_map = {e.canonical_id: e for e in parsed.evidence_spans if e.canonical_id}
        matches: List[MatchResult] = []
        for jid in shortlist_ids:
            job = hydrated_jobs.get(jid)
            if not job:
                continue
            ret_raw = {
                "bm25_score": bm25_map.get(jid, 0.0),
                "dense_score": faiss_map.get(jid, 0.0),
                "graph_score": graph_map.get(jid, 0.0),
                "rrf_score": round(fused.get(jid, 0.0), 5),
            }
            scored = self.scorer.score_job_for_resume(
                job=job,
                resume=resume_dict,
                retrieval_raw=ret_raw,
                resume_evidence_map=ev_map,
                weight_overrides=weight_overrides,
            )
            m = MatchResult(
                job_id=job["job_id"],
                job_title=job["title"],
                company=job.get("company", ""),
                location=job.get("location", ""),
                remote_policy=job.get("remote_policy", "Hybrid"),
                domain=job.get("domain", "general"),
                seniority_label=job.get("seniority_label", ""),
                scores=scored["scores"],
                retrieval=scored["retrieval"],
                eligibility_details=scored["eligibility"],
                matched_core_skills=scored["matched_core_skills"],
                missing_core_skills=scored["missing_core_skills"],
                matched_preferred_skills=scored["matched_preferred_skills"],
                transferable_matches=scored["transferable_matches"],
                evidence=scored["evidence"],
                confidence=scored["confidence"],
            )
            summary, bullets = self.parser.build_grounded_explanation(m)
            m.explanation_summary = summary
            m.detailed_explanation = bullets
            matches.append(m)

        if not include_ineligible:
            matches = [m for m in matches if m.scores.eligibility == 1.0]

        matches.sort(
            key=lambda m: (
                1 if m.scores.eligibility == 1.0 else 0,
                m.scores.final_rank_score,
                m.scores.transferable_fit,
            ),
            reverse=True,
        )
        rerank_ms = (time.perf_counter() - t_rr0) * 1000.0
        total_ms = (time.perf_counter() - t0) * 1000.0

        counts = self.store.get_counts()
        return UploadRecommendResponse(
            candidate=parsed,
            stored_in_dbs=storage_receipt,
            latency_ms=LatencyTelemetry(
                parse_ms=round(parse_ms, 2),
                store_3db_ms=round(store_3db_ms, 2),
                bm25_ms=round(bm25_ms, 2),
                faiss_ms=round(faiss_ms, 2),
                graph_sql_ms=round(graph_sql_ms, 2),
                rerank_ms=round(rerank_ms, 2),
                total_ms=round(total_ms, 2),
            ),
            recalled_pool_size=len(hydrated_jobs),
            total_jobs_searched=counts["jobs_structured"],
            matches=matches[:top_k],
            profile_warnings=profile_warnings or [],
        )

    def get_system_stats(self) -> Dict[str, Any]:
        return {
            "counts": self.store.get_counts(),
            "backends": {
                "parser": "manual_rule_nlp (zero LLM APIs, PDF/DOCX/TXT)",
                "tokenizer": "open_source_domain_regex + sqlite_fts5_porter_unicode61",
                "structured_db": "sqlite3 (WAL mode + indexed job_skills)",
                "bm25_db": "sqlite_fts5_bm25",
                "embeddings_model": self.store.embedder.backend,
                "vector_db": self.store.job_vector_mode,
                "skill_graph": "networkx" if self.skill_graph.graph is not None else "adjacency_dict",
            },
        }
