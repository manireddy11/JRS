"""100% Local Manual / Rule-Based & NLP Resume and Job Description Parser.

Zero LLM APIs (no Groq, no OpenAI, no rate limits). Extracts raw text from PDF, DOCX,
or TXT files, parses structured fields with regex + heuristics + canonical skill taxonomy,
links every extracted skill to evidence spans, and generates deterministic grounded explanations.
"""
from __future__ import annotations

import io
import re
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from src.schemas import (
    EvidenceSpan,
    HardConstraints,
    MatchResult,
    ParsedJob,
    ParsedResume,
    RoleEntry,
)
from src.taxonomy_graph import SkillKnowledgeGraph
from src.tokenizer import tokenize

try:
    import pypdf  # type: ignore
    HAS_PYPDF = True
except ImportError:
    pypdf = None
    HAS_PYPDF = False

try:
    import docx  # type: ignore
    HAS_DOCX = True
except ImportError:
    docx = None
    HAS_DOCX = False

CURRENT_YEAR = datetime.now().year

KNOWN_CERTIFICATIONS = [
    ("Active RN License", r"\b(active\s+rn\s+license|registered\s+nurse|rn\s+license)\b"),
    ("Active MD/DO License", r"\b(active\s+md/do\s+license|md\s+license|board\s+certified\s+physician)\b"),
    ("ACLS & BLS Certified", r"\b(acls|bls\s+certified)\b"),
    ("CCHIM / RHIA", r"\b(cchim|rhia)\b"),
    ("CPA License", r"\b(cpa\s+license|certified\s+public\s+accountant|\bcpa\b)\b"),
    ("CFA Charterholder", r"\b(cfa\s+charterholder|\bcfa\b)\b"),
    ("FRM Certified", r"\b(frm\s+certified|financial\s+risk\s+manager|\bfrm\b)\b"),
    ("FINRA Series 7 & 63", r"\b(finra|series\s*7\s*(?:&|and)\s*63|series\s*7)\b"),
    ("Security Clearance: Secret", r"\b(security\s+clearance|secret\s+clearance|top\s+secret)\b"),
    ("AWS Solutions Architect", r"\b(aws\s+(?:certified\s+)?solutions\s+architect)\b"),
    ("AWS Cloud Practitioner", r"\b(aws\s+(?:certified\s+)?cloud\s+practitioner)\b"),
    ("AWS ML Specialty", r"\b(aws\s+(?:certified\s+)?(?:ml|machine\s+learning)\s+specialty)\b"),
    ("GCP Certified", r"\b(gcp\s+certified|google\s+cloud\s+certified|google\s+cloud\s+architect)\b"),
    ("Google Cloud ML Engineer", r"\b(google\s+cloud\s+(?:professional\s+)?ml\s+engineer)\b"),
    ("CKA (Kubernetes)", r"\b(cka|certified\s+kubernetes\s+administrator)\b"),
    ("MEDDPICC Master Certified", r"\b(meddpicc)\b"),
    ("Published NeurIPS/ICML/ACL Paper", r"\b(neurips|icml|acl|cvpr|iclr)\b"),
]

EDUCATION_PATTERNS = [
    ("Ph.D.", r"\b(ph\.?\s*d\.?|doctor\s+of\s+philosophy|doctorate)\b"),
    ("M.D.", r"\b(m\.?\s*d\.?\s+medicine|doctor\s+of\s+medicine)\b"),
    ("MBA", r"\b(m\.?b\.?a\.?|master\s+of\s+business\s+administration)\b"),
    ("MSN Nurse Practitioner", r"\b(msn|master\s+of\s+science\s+in\s+nursing|nurse\s+practitioner)\b"),
    ("M.S.", r"\b(m\.?\s*s\.?\b|master\s+of\s+science|m\.?\s*tech|masters?)\b"),
    ("MPH", r"\b(mph|master\s+of\s+public\s+health)\b"),
    ("BSN Nursing", r"\b(bsn|bachelor\s+of\s+science\s+in\s+nursing)\b"),
    ("B.S.", r"\b(b\.?\s*s\.?\b|b\.?\s*tech|b\.?\s*e\.?\b|bachelor\s+of\s+science|bachelors?)\b"),
    ("B.A.", r"\b(b\.?\s*a\.?\b|bachelor\s+of\s+arts)\b"),
]

WORK_AUTH_PATTERNS = [
    ("US Citizen / Green Card", r"\b(us\s+citizen|u\.s\.\s+citizen|green\s+card|permanent\s+resident|authorized\s+to\s+work\s+in\s+the\s+us\s+without\s+sponsorship)\b"),
    ("US H-1B Visa", r"\b(h-?1b|h1b\s+visa|require\s+sponsorship)\b"),
    ("India Work Authorization", r"\b(india\s+work\s+authorization|indian\s+citizen|authorized\s+to\s+work\s+in\s+india)\b"),
]

LOCATION_RE = re.compile(
    r"(?:location|based\s+in|city)\s*[:|-]\s*([A-Za-z .]+,\s*[A-Za-z .]+|[A-Za-z ]+)",
    re.I,
)
CITY_STATE_RE = re.compile(
    r"\b(Seattle,\s*WA|New\s+York,\s*NY|San\s+Francisco,\s*CA|Austin,\s*TX|Boston,\s*MA|"
    r"Chicago,\s*IL|Denver,\s*CO|Bengaluru,\s*India|Bangalore,\s*India|Hyderabad,\s*India|"
    r"Mumbai,\s*India|London,\s*UK|Toronto,\s*Canada|Remote)\b",
    re.I,
)
ROLE_DATE_RE = re.compile(r"\(?((?:19|20)\d{2})\s*[-–to]+\s*((?:19|20)\d{2}|present|current)\)?", re.I)


def extract_text_from_file(filename: str, content_bytes: bytes) -> str:
    """Extract plain UTF-8 text locally from PDF, DOCX, or TXT upload bytes."""
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "txt").lower()
    if ext == "pdf":
        if not HAS_PYPDF:
            raise RuntimeError("pypdf is required to parse PDF resumes. Install `pypdf`.")
        reader = pypdf.PdfReader(io.BytesIO(content_bytes))
        pages = [(p.extract_text() or "").strip() for p in reader.pages]
        return "\n".join(p for p in pages if p)
    if ext == "docx":
        if not HAS_DOCX:
            raise RuntimeError("python-docx is required to parse DOCX resumes. Install `python-docx`.")
        doc = docx.Document(io.BytesIO(content_bytes))
        return "\n".join(p.text.strip() for p in doc.paragraphs if p.text.strip())
    return content_bytes.decode("utf-8", errors="replace")


class ManualRecruitmentParser:
    """Deterministic, zero-API structured parser for Resumes and Job Descriptions."""

    def __init__(self, skill_graph: SkillKnowledgeGraph):
        self.skill_graph = skill_graph

    @staticmethod
    def _extract_certifications(text: str) -> List[str]:
        found = []
        for label, pat in KNOWN_CERTIFICATIONS:
            if re.search(pat, text, re.I):
                found.append(label)
        return found

    @staticmethod
    def _extract_work_auth(text: str) -> str:
        for label, pat in WORK_AUTH_PATTERNS:
            if re.search(pat, text, re.I):
                return label
        return "Unspecified"

    @staticmethod
    def _extract_education(text: str) -> str:
        for line in text.splitlines():
            for label, pat in EDUCATION_PATTERNS:
                if re.search(pat, line, re.I):
                    return line.strip()[:120] if len(line.strip()) <= 120 else label
        return ""

    @staticmethod
    def _extract_location(text: str) -> Tuple[str, str]:
        m = LOCATION_RE.search(text)
        if m:
            loc = m.group(1).split("|")[0].strip()
        else:
            cm = CITY_STATE_RE.search(text)
            loc = cm.group(1).strip() if cm else ""
        country = "India" if "india" in loc.lower() or "bengaluru" in loc.lower() or "hyderabad" in loc.lower() else (
            "US" if re.search(r",\s*(WA|NY|CA|TX|MA|IL|CO)\b", loc) else ""
        )
        return loc, country

    @staticmethod
    def _extract_roles_and_years(text: str) -> Tuple[List[RoleEntry], float]:
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        roles: List[RoleEntry] = []
        current_role: Optional[RoleEntry] = None
        min_start: Optional[int] = None
        max_end: Optional[int] = None

        for line in lines:
            dm = ROLE_DATE_RE.search(line)
            if dm and not line.startswith(("-", "•", "*")):
                start_y = int(dm.group(1))
                end_raw = dm.group(2)
                end_y = CURRENT_YEAR if end_raw.lower() in {"present", "current"} else int(end_raw)
                dur = max(0.5, float(end_y - start_y))
                min_start = start_y if min_start is None else min(min_start, start_y)
                max_end = end_y if max_end is None else max(max_end, end_y)

                header = ROLE_DATE_RE.sub("", line).strip(" |-–•")
                if "|" in header:
                    t_part, c_part = [p.strip() for p in header.split("|", 1)]
                elif " at " in header.lower():
                    idx = header.lower().index(" at ")
                    t_part, c_part = header[:idx].strip(), header[idx + 4 :].strip()
                else:
                    t_part, c_part = header[:80], ""

                current_role = RoleEntry(
                    title=t_part or "Professional Role",
                    company=c_part[:80],
                    start_year=start_y,
                    end_year="Present" if end_raw.lower() in {"present", "current"} else end_y,
                    duration_years=round(dur, 1),
                    highlights=[],
                )
                roles.append(current_role)
            elif current_role is not None and line.startswith(("-", "•", "*")):
                current_role.highlights.append(line.lstrip("-•* ").strip())

        # Explicit years mention takes precedence if present
        exp_m = re.search(r"(\d+(?:\.\d+)?)\+?\s*years?\s+(?:of\s+)?(?:relevant\s+|professional\s+|industry\s+)?experience", text, re.I)
        if exp_m:
            total_years = float(exp_m.group(1))
        elif min_start is not None and max_end is not None:
            total_years = float(max(0.5, max_end - min_start))
        else:
            exp_fallback = re.search(r"(\d+(?:\.\d+)?)\+?\s*years?", text, re.I)
            total_years = float(exp_fallback.group(1)) if exp_fallback else 2.0

        return roles[:8], round(total_years, 1)

    @staticmethod
    def _infer_seniority(text: str, years: float) -> Tuple[int, str]:
        low = text.lower()
        if re.search(r"\b(principal|director|vp|vice president|distinguished|ic5)\b", low) or years >= 11:
            return 5, "Principal / Director / IC5"
        if re.search(r"\b(staff|lead|architect|manager|ic4)\b", low) or years >= 8:
            return 4, "Staff / Lead / IC4"
        if re.search(r"\b(senior|sr\.?|ic3)\b", low) or years >= 5:
            return 3, "Senior / IC3"
        if years >= 2:
            return 2, "Mid / IC2"
        return 1, "Junior / IC1"

    def _infer_domain(self, canonical_ids: List[str]) -> str:
        if not canonical_ids:
            return "general"
        counts: Dict[str, int] = {}
        for cid in canonical_ids:
            dom = self.skill_graph.ontology.get(cid, {}).get("domain", "general")
            counts[dom] = counts.get(dom, 0) + 1
        return max(counts.items(), key=lambda x: x[1])[0]

    def _extract_evidence_spans(
        self, raw_text: str, roles: List[RoleEntry], canonical_ids: List[str]
    ) -> List[EvidenceSpan]:
        spans: List[EvidenceSpan] = []
        lines = [l.strip() for l in raw_text.splitlines() if l.strip()]

        for cid in canonical_ids:
            node = self.skill_graph.ontology.get(cid, {})
            cname = node.get("canonical_name", cid)
            terms = [cname.lower()] + [s.lower() for s in node.get("synonyms", [])]

            found = False
            for role in roles:
                rec = CURRENT_YEAR if str(role.end_year).lower() == "present" else (
                    int(role.end_year) if str(role.end_year).isdigit() else None
                )
                for hl in role.highlights:
                    hl_low = hl.lower()
                    if any(t in hl_low for t in terms if len(t) >= 3):
                        prof = "production_led" if any(k in hl_low for k in ["led", "architect", "own", "designed", "built", "scaled"]) else "demonstrated"
                        spans.append(
                            EvidenceSpan(
                                skill_or_claim=cname,
                                canonical_id=cid,
                                source_section=f"{role.title} @ {role.company}" if role.company else role.title,
                                quote=hl[:220],
                                recency_year=rec,
                                proficiency_signal=prof,
                            )
                        )
                        found = True
                        break
                if found:
                    break

            if not found:
                for line in lines:
                    ll = line.lower()
                    if any(t in ll for t in terms if len(t) >= 3):
                        spans.append(
                            EvidenceSpan(
                                skill_or_claim=cname,
                                canonical_id=cid,
                                source_section="Resume Text",
                                quote=line[:220],
                                recency_year=CURRENT_YEAR,
                                proficiency_signal="listed_capability",
                            )
                        )
                        break
        return spans[:15]

    def parse_resume(self, raw_text: str, candidate_id: Optional[str] = None) -> ParsedResume:
        cid = candidate_id or f"CAND_UPLOAD_{uuid.uuid4().hex[:8].upper()}"
        lines = [l.strip() for l in raw_text.splitlines() if l.strip()]
        name = lines[0][:80] if lines else "Uploaded Candidate"
        # Clean common header prefixes
        name = re.sub(r"^(name|candidate)\s*:\s*", "", name, flags=re.I).strip() or "Uploaded Candidate"

        roles, total_years = self._extract_roles_and_years(raw_text)
        current_title = roles[0].title if roles else (lines[1][:80] if len(lines) > 1 else "Candidate")
        loc, country = self._extract_location(raw_text)
        work_auth = self._extract_work_auth(raw_text)
        education = self._extract_education(raw_text)
        certifications = self._extract_certifications(raw_text)
        sen_lvl, sen_lbl = self._infer_seniority(raw_text, total_years)

        canon_ids, surface_skills = self.skill_graph.extract_canonical_skills_with_surface(raw_text)
        domain = self._infer_domain(canon_ids)
        evidence = self._extract_evidence_spans(raw_text, roles, canon_ids)
        toks = tokenize(raw_text)

        # Estimate trajectory velocity from role progression
        vel = 0.80 if re.search(r"\b(fast[\s-]track|promoted|staff|lead|principal)\b", raw_text, re.I) else (
            0.70 if len(roles) >= 2 else 0.60
        )

        return ParsedResume(
            candidate_id=cid,
            name=name,
            domain=domain,
            sub_track="general",
            location=loc,
            country=country,
            work_authorization=work_auth,
            seniority_level=sen_lvl,
            seniority_label=sen_lbl,
            total_experience_years=total_years,
            trajectory_type="fast_track" if vel >= 0.78 else "steady",
            trajectory_velocity_score=vel,
            current_title=current_title,
            education=education,
            certifications=certifications,
            canonical_skill_ids=canon_ids,
            surface_skills=surface_skills,
            roles=roles,
            evidence_spans=evidence,
            tokens=toks,
            resume_text=raw_text,
        )

    def parse_job(self, raw_text: str, job_id: Optional[str] = None) -> ParsedJob:
        jid = job_id or f"JOB_CUSTOM_{uuid.uuid4().hex[:8].upper()}"
        lines = [l.strip() for l in raw_text.splitlines() if l.strip()]
        title = re.sub(r"^(role|title|position)\s*:\s*", "", lines[0], flags=re.I)[:90] if lines else "Open Position"
        company = ""
        if "—" in title:
            title, company = [p.strip() for p in title.split("—", 1)]
        elif " - " in title:
            title, company = [p.strip() for p in title.split(" - ", 1)]

        exp_m = re.search(r"(?:minimum|min\.?|at\s+least)\s*(\d+(?:\.\d+)?)\+?\s*years?", raw_text, re.I)
        if not exp_m:
            exp_m = re.search(r"(\d+(?:\.\d+)?)\+?\s*years?", raw_text, re.I)
        min_exp = float(exp_m.group(1)) if exp_m else 0.0

        req_auth = self._extract_work_auth(raw_text)
        req_auth_val = None if req_auth == "Unspecified" else req_auth
        certs = self._extract_certifications(raw_text)
        req_cert = certs[0] if certs and re.search(r"(mandatory|required|must\s+have|license)", raw_text, re.I) else None
        req_phd = bool(re.search(r"(required|mandatory).{0,30}ph\.?d|ph\.?d.{0,20}required", raw_text, re.I))

        remote = "Remote" if re.search(r"\bremote\b", raw_text, re.I) else (
            "Onsite" if re.search(r"\bonsite\b", raw_text, re.I) else "Hybrid"
        )
        loc, _ = self._extract_location(raw_text)
        sen_lvl, sen_lbl = self._infer_seniority(raw_text, min_exp)

        # Split preferred section if present
        pref_split = re.split(r"(?:preferred|nice\s+to\s+have|bonus)\s*(?:skills|capabilities|qualifications)?\s*:", raw_text, flags=re.I)
        core_text = pref_split[0]
        pref_text = pref_split[1] if len(pref_split) > 1 else ""

        core_ids, core_surf = self.skill_graph.extract_canonical_skills_with_surface(core_text)
        pref_ids, pref_surf = self.skill_graph.extract_canonical_skills_with_surface(pref_text)
        pref_ids = [s for s in pref_ids if s not in set(core_ids)]

        domain = self._infer_domain(core_ids or pref_ids)
        return ParsedJob(
            job_id=jid,
            domain=domain,
            sub_track="general",
            company=company or "Custom Employer",
            title=title,
            seniority_level=sen_lvl,
            seniority_label=sen_lbl,
            location=loc,
            remote_policy=remote,
            hard_constraints=HardConstraints(
                min_years_experience=min_exp,
                required_work_auth=req_auth_val,
                required_certification=req_cert,
                required_phd=req_phd,
            ),
            core_skill_ids=core_ids,
            preferred_skill_ids=pref_ids,
            surface_core_skills=core_surf,
            surface_preferred_skills=pref_surf,
            tokens=tokenize(raw_text),
            jd_text=raw_text,
        )

    @staticmethod
    def build_grounded_explanation(match: MatchResult) -> Tuple[str, List[str]]:
        """Generate concise + bulleted 100% deterministic grounded explanations (no LLM needed)."""
        s = match.scores
        bullets: List[str] = []

        if s.eligibility == 0.0:
            failed = "; ".join(
                f"{r.rule_name} (requires {r.required}, resume has {r.actual})"
                for r in match.eligibility_details.failed_rules
            )
            summary = f"INELIGIBLE — failed mandatory rule(s): {failed}."
            bullets.append(f"Hard Eligibility Gate FAILED: {failed}.")
        else:
            summary = (
                f"Eligible match ({s.final_rank_score:.0%} overall | Core {s.core_skill_fit:.0%} | "
                f"Transferable {s.transferable_fit:.0%} | Experience {s.experience_fit:.0%})."
            )
            passed_str = ", ".join(r.rule_name for r in match.eligibility_details.passed_rules) or "No restrictive hard gates"
            bullets.append(f"Eligibility Gate PASSED: {passed_str}.")

        if match.matched_core_skills:
            bullets.append(
                f"Direct Core Skill Alignment ({len(match.matched_core_skills)} matched): {', '.join(match.matched_core_skills)}."
            )
        if match.transferable_matches:
            paths = "; ".join(
                f"{t.candidate_skill_name} → {t.required_skill_name} ({t.transfer_weight:.0%})"
                for t in match.transferable_matches
            )
            bullets.append(f"Knowledge-Graph Transferable Skills: {paths}.")
        if match.missing_core_skills:
            covered = {t.required_skill_name for t in match.transferable_matches}
            unresolved = [m for m in match.missing_core_skills if m not in covered]
            if unresolved:
                bullets.append(f"Unresolved Core Gaps: {', '.join(unresolved)}.")

        if match.retrieval.canonical_skill_coverage > match.retrieval.exact_keyword_overlap + 0.15:
            bullets.append(
                f"Beyond Keyword Search: Canonical skill coverage ({match.retrieval.canonical_skill_coverage:.0%}) "
                f"exceeded raw keyword overlap ({match.retrieval.exact_keyword_overlap:.0%}) via taxonomy normalization."
            )
        return summary, bullets
