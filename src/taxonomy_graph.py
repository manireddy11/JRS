"""Canonical Skill Taxonomy & Weighted Transferability Knowledge Graph (NetworkX).

At 1M+ job scale, we expand a candidate's canonical skills forward through NetworkX
`transferable_to` edges (<1ms) and query an indexed SQLite `job_skills` inverted table
instead of iterating over 1M jobs in Python.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from src.schemas import TransferableMatch

try:
    import networkx as nx  # type: ignore
    HAS_NETWORKX = True
except ImportError:
    nx = None
    HAS_NETWORKX = False


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9+#./ ]+", " ", text.lower())).strip()


class SkillKnowledgeGraph:
    def __init__(self, ontology: Dict[str, Dict[str, Any]], esco_csv_path: Optional[Path] = None):
        self.ontology = ontology
        self.synonym_to_id: Dict[str, str] = {}
        self.id_to_name: Dict[str, str] = {}
        self.adj: Dict[str, Dict[str, float]] = {}
        self.rev_adj: Dict[str, Dict[str, float]] = {}
        self.graph = nx.DiGraph() if HAS_NETWORKX else None

        self._build()
        if esco_csv_path and Path(esco_csv_path).exists():
            self.load_esco_csv_overlay(Path(esco_csv_path))

    def _build(self) -> None:
        for cid, node in self.ontology.items():
            cname = node.get("canonical_name", cid)
            self.id_to_name[cid] = cname
            self.adj.setdefault(cid, {})
            self.rev_adj.setdefault(cid, {})

            if self.graph is not None:
                self.graph.add_node(
                    cid,
                    canonical_name=cname,
                    domain=node.get("domain", "general"),
                    synonyms=node.get("synonyms", []),
                    esco_uri=node.get("esco_uri") or f"http://data.europa.eu/esco/skill/{cid.lower()}",
                )

            for phrase in [cid, cname] + list(node.get("synonyms", [])):
                k = _norm(phrase)
                if k:
                    self.synonym_to_id[k] = cid

            for edge in node.get("transferable_to", []):
                tgt = edge["target_id"]
                w = float(edge.get("weight", 0.5))
                self.adj[cid][tgt] = w
                self.rev_adj.setdefault(tgt, {})[cid] = w
                if self.graph is not None:
                    self.graph.add_edge(cid, tgt, weight=w, relation="transferable_to")

    def load_esco_csv_overlay(self, esco_csv_path: Path) -> int:
        added = 0
        with open(esco_csv_path, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                pref = _norm(row.get("preferredLabel", ""))
                uri = row.get("conceptUri", "")
                if pref in self.synonym_to_id:
                    cid = self.synonym_to_id[pref]
                    self.ontology[cid]["esco_uri"] = uri
                    if self.graph is not None:
                        self.graph.nodes[cid]["esco_uri"] = uri
                    for alt in (row.get("altLabels") or "").splitlines():
                        k = _norm(alt)
                        if k and k not in self.synonym_to_id:
                            self.synonym_to_id[k] = cid
                            added += 1
        return added

    def normalize_skill(self, phrase: str) -> Optional[str]:
        if not phrase:
            return None
        if phrase in self.ontology:
            return phrase
        k = _norm(phrase)
        if k in self.synonym_to_id:
            return self.synonym_to_id[k]
        best: Optional[Tuple[int, str]] = None
        for syn, cid in self.synonym_to_id.items():
            if len(syn) >= 4 and (syn in k or k in syn):
                if best is None or len(syn) > best[0]:
                    best = (len(syn), cid)
        return best[1] if best else None

    def extract_canonical_skills_with_surface(self, text: str) -> Tuple[List[str], List[str]]:
        """Scan text for canonical skills and return (canonical_ids, matched_surface_phrases)."""
        norm_text = f" {_norm(text)} "
        found_ids: Set[str] = set()
        found_surface: List[str] = []
        seen_surface: Set[str] = set()

        # Check longer synonyms first for cleaner surface attribution
        for syn, cid in sorted(self.synonym_to_id.items(), key=lambda x: -len(x[0])):
            if len(syn) < 3 and syn not in {"go", "ml", "ai", "rn"}:
                continue
            if f" {syn} " in norm_text:
                found_ids.add(cid)
                if syn not in seen_surface and cid.lower() != syn:
                    seen_surface.add(syn)
                    found_surface.append(syn)
        return sorted(found_ids), found_surface[:25]

    def expand_candidate_skills_forward(
        self, candidate_skills: List[str], min_weight: float = 0.40, max_hops: int = 2
    ) -> Dict[str, float]:
        """Expand candidate's skills forward through transferable_to edges for 1M+ SQLite inverted lookup."""
        expanded: Dict[str, float] = {s: 1.0 for s in candidate_skills}
        for s in candidate_skills:
            # 1-hop
            for tgt, w1 in self.adj.get(s, {}).items():
                if w1 >= min_weight:
                    expanded[tgt] = max(expanded.get(tgt, 0.0), round(w1, 4))
                # 2-hop decayed
                if max_hops >= 2:
                    for tgt2, w2 in self.adj.get(tgt, {}).items():
                        decayed = round(w1 * w2 * 0.85, 4)
                        if decayed >= min_weight:
                            expanded[tgt2] = max(expanded.get(tgt2, 0.0), decayed)
        return expanded

    def get_transfer_weight(
        self, candidate_skill: str, required_skill: str, max_hops: int = 2
    ) -> Tuple[float, List[str]]:
        if candidate_skill == required_skill:
            return 1.0, [candidate_skill]
        direct = self.adj.get(candidate_skill, {}).get(required_skill)
        best_w = direct if direct is not None else 0.0
        best_path = [candidate_skill, required_skill] if direct is not None else []
        if max_hops >= 2:
            for mid, w1 in self.adj.get(candidate_skill, {}).items():
                w2 = self.adj.get(mid, {}).get(required_skill)
                if w2 is not None:
                    decayed = round(w1 * w2 * 0.85, 4)
                    if decayed > best_w:
                        best_w = decayed
                        best_path = [candidate_skill, mid, required_skill]
        return best_w, best_path

    def compute_transferability(
        self,
        candidate_skills: List[str],
        required_skills: List[str],
        preferred_skills: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        cand_set = set(candidate_skills)
        req_list = list(dict.fromkeys(required_skills))
        pref_list = list(dict.fromkeys(preferred_skills or []))

        matched_core = [s for s in req_list if s in cand_set]
        missing_core = [s for s in req_list if s not in cand_set]
        matched_pref = [s for s in pref_list if s in cand_set]

        transferable_matches: List[TransferableMatch] = []
        credit_sum = float(len(matched_core))

        for req in missing_core:
            best_w = 0.0
            best_cand = ""
            best_path: List[str] = []
            for cs in cand_set:
                w, path = self.get_transfer_weight(cs, req, max_hops=2)
                if w > best_w:
                    best_w = w
                    best_cand = cs
                    best_path = path
            if best_w >= 0.35 and best_cand:
                credit_sum += best_w
                transferable_matches.append(
                    TransferableMatch(
                        required_skill_id=req,
                        required_skill_name=self.id_to_name.get(req, req),
                        candidate_skill_id=best_cand,
                        candidate_skill_name=self.id_to_name.get(best_cand, best_cand),
                        transfer_weight=round(best_w, 3),
                        path=[self.id_to_name.get(p, p) for p in best_path],
                    )
                )

        n_req = max(len(req_list), 1)
        return {
            "matched_core_skills": matched_core,
            "missing_core_skills": missing_core,
            "matched_preferred_skills": matched_pref,
            "transferable_matches": transferable_matches,
            "direct_core_coverage": round(len(matched_core) / n_req, 4),
            "transferable_skill_score": round(min(1.0, credit_sum / n_req), 4),
            "preferred_coverage": round((len(matched_pref) / len(pref_list)) if pref_list else 0.5, 4),
        }

    def get_skill_neighborhood(self, skill_id: str) -> Dict[str, Any]:
        node = self.ontology.get(skill_id)
        if not node:
            return {}
        return {
            "canonical_id": skill_id,
            "canonical_name": node["canonical_name"],
            "domain": node.get("domain", "general"),
            "synonyms": node.get("synonyms", []),
            "esco_uri": node.get("esco_uri") or f"http://data.europa.eu/esco/skill/{skill_id.lower()}",
            "transfers_to": [
                {"skill_id": t, "canonical_name": self.id_to_name.get(t, t), "weight": w}
                for t, w in sorted(self.adj.get(skill_id, {}).items(), key=lambda x: -x[1])
            ],
            "transfers_from": [
                {"skill_id": s, "canonical_name": self.id_to_name.get(s, s), "weight": w}
                for s, w in sorted(self.rev_adj.get(skill_id, {}).items(), key=lambda x: -x[1])
            ],
            "backend": "networkx" if self.graph is not None else "adjacency_dict",
        }
