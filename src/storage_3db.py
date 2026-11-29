"""Symmetric 3-DB Local Storage Engine (1M+ Job Ready).

Stores BOTH freshly uploaded resumes and 1M+ job descriptions in 3 synchronized local formats:
  1. Structured JSON DB: SQLite (WAL mode) + inverted `job_skills` / `resume_skills` tables
  2. Token / BM25 DB:    SQLite FTS5 (`jobs_fts`, `resumes_fts`) with native `bm25()` ranking
  3. Embeddings DB:      FAISS (`all-MiniLM-L6-v2`, 384-dim) — `IndexFlatIP` (<50k) or `IndexIVFPQ` (>=50k)
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import numpy as np

from src.config import Settings
from src.tokenizer import build_fts5_or_query, tokenize

try:
    import faiss  # type: ignore
    HAS_FAISS = True
except ImportError:
    faiss = None
    HAS_FAISS = False

try:
    from sentence_transformers import SentenceTransformer  # type: ignore
    HAS_ST = True
except ImportError:
    SentenceTransformer = None
    HAS_ST = False


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;

-- 1. Structured JSON DB (Jobs + Inverted Skill Index for 1M+ Graph Lookups)
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    faiss_int_id INTEGER UNIQUE,
    domain TEXT,
    sub_track TEXT,
    company TEXT,
    title TEXT,
    seniority_level INTEGER,
    seniority_label TEXT,
    location TEXT,
    remote_policy TEXT,
    min_years_experience REAL DEFAULT 0.0,
    required_work_auth TEXT,
    required_certification TEXT,
    required_phd INTEGER DEFAULT 0,
    hard_constraints_json TEXT,
    core_skill_ids_json TEXT,
    preferred_skill_ids_json TEXT,
    surface_core_skills_json TEXT,
    surface_preferred_skills_json TEXT,
    tokens_json TEXT,
    jd_text TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS job_skills (
    skill_id TEXT NOT NULL,
    job_id TEXT NOT NULL,
    is_core INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (skill_id, job_id)
);

CREATE INDEX IF NOT EXISTS idx_job_skills_skill ON job_skills(skill_id, is_core);
CREATE INDEX IF NOT EXISTS idx_job_skills_job ON job_skills(job_id);
CREATE INDEX IF NOT EXISTS idx_jobs_domain ON jobs(domain);
CREATE INDEX IF NOT EXISTS idx_jobs_faiss_id ON jobs(faiss_int_id);

-- 1b. Structured JSON DB (Uploaded & Existing Resumes)
CREATE TABLE IF NOT EXISTS resumes (
    candidate_id TEXT PRIMARY KEY,
    faiss_int_id INTEGER UNIQUE,
    domain TEXT,
    sub_track TEXT,
    name TEXT,
    location TEXT,
    country TEXT,
    work_authorization TEXT,
    seniority_level INTEGER,
    seniority_label TEXT,
    total_experience_years REAL,
    trajectory_type TEXT,
    trajectory_velocity_score REAL,
    current_title TEXT,
    education TEXT,
    certifications_json TEXT,
    canonical_skill_ids_json TEXT,
    surface_skills_json TEXT,
    roles_json TEXT,
    tokens_json TEXT,
    resume_text TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS resume_skills (
    skill_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL,
    PRIMARY KEY (skill_id, candidate_id)
);

CREATE INDEX IF NOT EXISTS idx_resume_skills_skill ON resume_skills(skill_id);

-- Canonical Skill Ontology Table
CREATE TABLE IF NOT EXISTS skill_ontology (
    canonical_id TEXT PRIMARY KEY,
    canonical_name TEXT,
    domain TEXT,
    synonyms_json TEXT,
    transferable_to_json TEXT,
    esco_uri TEXT
);

-- 2. Token / BM25 DB (Disk-backed SQLite FTS5 with Porter Stemming + Native BM25)
CREATE VIRTUAL TABLE IF NOT EXISTS jobs_fts USING fts5(
    job_id UNINDEXED,
    domain UNINDEXED,
    title,
    skills_text,
    body_tokens,
    tokenize = 'porter unicode61'
);

CREATE VIRTUAL TABLE IF NOT EXISTS resumes_fts USING fts5(
    candidate_id UNINDEXED,
    domain UNINDEXED,
    title,
    skills_text,
    body_tokens,
    tokenize = 'porter unicode61'
);
"""


class MiniLMEmbedder:
    """Wraps `sentence-transformers/all-MiniLM-L6-v2` (384-dim) with deterministic offline hash-projection fallback."""

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2", dim: int = 384):
        self.model_name = model_name
        self.dim = dim
        self.model = None
        self.backend = "hashed_384d_offline_fallback"

        if HAS_ST:
            # Prefer the local cache first so an already-downloaded model starts fully offline.
            for load_kwargs in ({"local_files_only": True}, {}):
                try:
                    self.model = SentenceTransformer(model_name, **load_kwargs)
                    break
                except Exception:
                    self.model = None
            if self.model is not None:
                get_dim = getattr(self.model, "get_embedding_dimension", None) or getattr(
                    self.model, "get_sentence_embedding_dimension"
                )
                self.dim = int(get_dim())
                self.backend = f"sentence_transformers:{model_name}"

    def encode(self, texts: List[str], batch_size: int = 128) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        if self.model is not None:
            embs = self.model.encode(
                texts,
                batch_size=batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            return np.asarray(embs, dtype=np.float32)

        # Deterministic signed feature-hashing into 384 dims (fast & works offline)
        mat = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, text in enumerate(texts):
            toks = tokenize(text, remove_stopwords=True, max_tokens=256)
            # Include unigrams + bigrams for contextual signal
            grams = list(toks) + [f"{toks[j]}_{toks[j+1]}" for j in range(len(toks) - 1)]
            for g in grams:
                h = int(hashlib.md5(g.encode("utf-8")).hexdigest()[:8], 16)
                idx = h % self.dim
                sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
                mat[i, idx] += sign
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1.0, norms)
        return (mat / norms).astype(np.float32)


class SymmetricThreeDBStore:
    """Manages Structured SQLite, FTS5 Token DB, and FAISS Embeddings DB for both Jobs and Resumes."""

    def __init__(self, cfg: Settings):
        self.cfg = cfg
        self.cfg.ensure_dirs()
        self.db_path = Path(cfg.db_path)
        self.faiss_dir = Path(cfg.faiss_dir)
        self.embedder = MiniLMEmbedder(cfg.embedding_model_name, dim=cfg.embedding_dim)

        # In-memory handles for FAISS / NumPy vector stores
        self.job_faiss_index: Any = None
        self.job_vecs_fallback: Optional[np.ndarray] = None
        self.job_int_to_id: Dict[int, str] = {}
        self.job_vector_mode: str = "empty"

        self.resume_faiss_index: Any = None
        self.resume_vecs_fallback: Optional[np.ndarray] = None
        self.resume_int_to_id: Dict[int, str] = {}

        self._init_sqlite()
        self._load_vector_indexes()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Open a short-lived WAL connection and always close it (important on Windows)."""
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout = 30000")
            conn.execute("PRAGMA synchronous = NORMAL")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_sqlite(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    @staticmethod
    def _job_embed_text(j: Dict[str, Any]) -> str:
        return " ".join(
            [
                j.get("title", ""),
                j.get("domain", ""),
                j.get("sub_track", ""),
                j.get("seniority_label", ""),
                " ".join(j.get("surface_core_skills", [])),
                " ".join(j.get("core_skill_ids", [])),
                " ".join(j.get("surface_preferred_skills", [])),
                j.get("jd_text", ""),
            ]
        )

    @staticmethod
    def _resume_embed_text(r: Dict[str, Any]) -> str:
        return " ".join(
            [
                r.get("current_title", ""),
                r.get("domain", ""),
                r.get("seniority_label", ""),
                " ".join(r.get("surface_skills", [])),
                " ".join(r.get("canonical_skill_ids", [])),
                " ".join(r.get("certifications", [])),
                r.get("resume_text", ""),
            ]
        )

    def _load_vector_indexes(self) -> None:
        job_map_path = self.faiss_dir / "job_id_map.json"
        job_faiss_path = self.faiss_dir / "jobs.faiss"
        job_npy_path = self.faiss_dir / "jobs_vecs.npy"

        if job_map_path.exists():
            raw = json.loads(job_map_path.read_text(encoding="utf-8"))
            self.job_int_to_id = {int(k): v for k, v in raw.items()}

        if HAS_FAISS and job_faiss_path.exists():
            self.job_faiss_index = faiss.read_index(str(job_faiss_path))
            self.job_vector_mode = self._faiss_mode(self.job_faiss_index)
        elif job_npy_path.exists():
            self.job_vecs_fallback = np.load(str(job_npy_path))
            self.job_vector_mode = "numpy_cosine_fallback"

        res_map_path = self.faiss_dir / "resume_id_map.json"
        res_faiss_path = self.faiss_dir / "resumes.faiss"
        res_npy_path = self.faiss_dir / "resumes_vecs.npy"

        if res_map_path.exists():
            raw = json.loads(res_map_path.read_text(encoding="utf-8"))
            self.resume_int_to_id = {int(k): v for k, v in raw.items()}

        if HAS_FAISS and res_faiss_path.exists():
            self.resume_faiss_index = faiss.read_index(str(res_faiss_path))
        elif res_npy_path.exists():
            self.resume_vecs_fallback = np.load(str(res_npy_path))

    def _save_job_vector_index(self) -> None:
        self.faiss_dir.mkdir(parents=True, exist_ok=True)
        (self.faiss_dir / "job_id_map.json").write_text(
            json.dumps({str(k): v for k, v in self.job_int_to_id.items()}), encoding="utf-8"
        )
        if HAS_FAISS and self.job_faiss_index is not None:
            faiss.write_index(self.job_faiss_index, str(self.faiss_dir / "jobs.faiss"))
        elif self.job_vecs_fallback is not None:
            np.save(str(self.faiss_dir / "jobs_vecs.npy"), self.job_vecs_fallback)

    @staticmethod
    def _faiss_mode(index: Any) -> str:
        """Report the concrete FAISS index (unwrapping the IDMap2 container)."""
        try:
            inner = faiss.downcast_index(index.index) if isinstance(index, faiss.IndexIDMap2) else index
            return f"faiss:{type(inner).__name__}"
        except Exception:
            return f"faiss:{type(index).__name__}"

    def save_vector_indexes(self) -> None:
        """Flush both FAISS indexes to disk (useful for batched 1.3M ingestion)."""
        self._save_job_vector_index()
        self._save_resume_vector_index()

    def _save_resume_vector_index(self) -> None:
        self.faiss_dir.mkdir(parents=True, exist_ok=True)
        (self.faiss_dir / "resume_id_map.json").write_text(
            json.dumps({str(k): v for k, v in self.resume_int_to_id.items()}), encoding="utf-8"
        )
        if HAS_FAISS and self.resume_faiss_index is not None:
            faiss.write_index(self.resume_faiss_index, str(self.faiss_dir / "resumes.faiss"))
        elif self.resume_vecs_fallback is not None:
            np.save(str(self.faiss_dir / "resumes_vecs.npy"), self.resume_vecs_fallback)

    def get_counts(self) -> Dict[str, int]:
        with self._connect() as conn:
            return {
                "jobs_structured": conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
                "jobs_fts_tokens": conn.execute("SELECT COUNT(*) FROM jobs_fts").fetchone()[0],
                "job_skill_edges": conn.execute("SELECT COUNT(*) FROM job_skills").fetchone()[0],
                "jobs_embeddings": len(self.job_int_to_id),
                "resumes_structured": conn.execute("SELECT COUNT(*) FROM resumes").fetchone()[0],
                "resumes_fts_tokens": conn.execute("SELECT COUNT(*) FROM resumes_fts").fetchone()[0],
                "resumes_embeddings": len(self.resume_int_to_id),
                "ontology_skills": conn.execute("SELECT COUNT(*) FROM skill_ontology").fetchone()[0],
            }

    def ingest_ontology(self, ontology_path: Path) -> int:
        if not ontology_path.exists():
            return 0
        ont = json.loads(ontology_path.read_text(encoding="utf-8"))
        rows = [
            (
                n["canonical_id"],
                n["canonical_name"],
                n.get("domain", "general"),
                json.dumps(n.get("synonyms", [])),
                json.dumps(n.get("transferable_to", [])),
                n.get("esco_uri"),
            )
            for n in ont.values()
        ]
        with self._connect() as conn:
            conn.executemany(
                """INSERT OR REPLACE INTO skill_ontology
                (canonical_id, canonical_name, domain, synonyms_json, transferable_to_json, esco_uri)
                VALUES (?, ?, ?, ?, ?, ?)""",
                rows,
            )
        return len(rows)

    def get_skill_ontology(self) -> Dict[str, Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM skill_ontology").fetchall()
        return {
            r["canonical_id"]: {
                "canonical_id": r["canonical_id"],
                "canonical_name": r["canonical_name"],
                "domain": r["domain"],
                "synonyms": json.loads(r["synonyms_json"] or "[]"),
                "transferable_to": json.loads(r["transferable_to_json"] or "[]"),
                "esco_uri": r["esco_uri"],
            }
            for r in rows
        }

    def bulk_ingest_jobs(
        self,
        jobs: List[Dict[str, Any]],
        rebuild_vectors: bool = True,
        persist_vectors: bool = True,
    ) -> int:
        """Batch-insert jobs into all 3 DBs (SQLite JSON + job_skills, FTS5 tokens, FAISS embeddings).

        ``persist_vectors=False`` lets the 1.3M importer checkpoint the FAISS index periodically
        instead of rewriting it after every 2k-row batch.
        """
        if not jobs:
            return 0

        with self._connect() as conn:
            max_id_row = conn.execute("SELECT COALESCE(MAX(faiss_int_id), -1) FROM jobs").fetchone()
            next_int_id = int(max_id_row[0]) + 1

            job_rows = []
            skill_rows = []
            fts_rows = []
            embed_texts = []
            new_int_ids = []

            for j in jobs:
                jid = j["job_id"]
                existing = conn.execute("SELECT faiss_int_id FROM jobs WHERE job_id = ?", (jid,)).fetchone()
                fid = int(existing[0]) if existing and existing[0] is not None else next_int_id
                if not existing:
                    next_int_id += 1

                hc = j.get("hard_constraints") or {}
                toks = j.get("tokens") or tokenize(self._job_embed_text(j))
                core_ids = list(j.get("core_skill_ids") or [])
                pref_ids = list(j.get("preferred_skill_ids") or [])
                skills_text = " ".join(
                    list(j.get("surface_core_skills") or [])
                    + list(j.get("surface_preferred_skills") or [])
                    + core_ids
                    + pref_ids
                )

                job_rows.append(
                    (
                        jid,
                        fid,
                        j.get("domain", "general"),
                        j.get("sub_track", "general"),
                        j.get("company", ""),
                        j["title"],
                        int(j.get("seniority_level", 2)),
                        j.get("seniority_label", ""),
                        j.get("location", ""),
                        j.get("remote_policy", "Hybrid"),
                        float(hc.get("min_years_experience") or 0.0),
                        hc.get("required_work_auth"),
                        hc.get("required_certification"),
                        1 if hc.get("required_phd") else 0,
                        json.dumps(hc),
                        json.dumps(core_ids),
                        json.dumps(pref_ids),
                        json.dumps(j.get("surface_core_skills", [])),
                        json.dumps(j.get("surface_preferred_skills", [])),
                        json.dumps(toks),
                        j.get("jd_text", ""),
                    )
                )

                for sid in core_ids:
                    skill_rows.append((sid, jid, 1))
                for sid in pref_ids:
                    if sid not in core_ids:
                        skill_rows.append((sid, jid, 0))

                # Use faiss_int_id + 1 as the FTS rowid so re-ingestion deletes are O(1)
                # instead of scanning an unindexed job_id column across 1.3M rows.
                fts_rows.append(
                    (fid + 1, jid, j.get("domain", "general"), j["title"], skills_text, " ".join(toks))
                )
                embed_texts.append(self._job_embed_text(j))
                new_int_ids.append((fid, jid))

            conn.executemany(
                """INSERT OR REPLACE INTO jobs (
                    job_id, faiss_int_id, domain, sub_track, company, title,
                    seniority_level, seniority_label, location, remote_policy,
                    min_years_experience, required_work_auth, required_certification, required_phd,
                    hard_constraints_json, core_skill_ids_json, preferred_skill_ids_json,
                    surface_core_skills_json, surface_preferred_skills_json, tokens_json, jd_text
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                job_rows,
            )
            # Replace stale skill edges and FTS rows for re-ingested job IDs (both are O(log n)).
            conn.executemany("DELETE FROM job_skills WHERE job_id = ?", [(r[0],) for r in job_rows])
            conn.executemany(
                "INSERT OR REPLACE INTO job_skills (skill_id, job_id, is_core) VALUES (?, ?, ?)",
                skill_rows,
            )
            conn.executemany("DELETE FROM jobs_fts WHERE rowid = ?", [(r[0],) for r in fts_rows])
            conn.executemany(
                "INSERT INTO jobs_fts (rowid, job_id, domain, title, skills_text, body_tokens) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                fts_rows,
            )

        if rebuild_vectors:
            vecs = self.embedder.encode(embed_texts)
            self._build_or_append_job_vectors(vecs, new_int_ids, persist=persist_vectors)
        return len(jobs)

    @staticmethod
    def _is_ivfpq(index: Any) -> bool:
        try:
            inner = faiss.downcast_index(index.index) if isinstance(index, faiss.IndexIDMap2) else index
            return isinstance(inner, faiss.IndexIVFPQ)
        except Exception:
            return False

    def _make_faiss_index(self, vecs: np.ndarray, ids: np.ndarray) -> Any:
        """Create a Flat index below the threshold, or a trained compressed IVFPQ index above it."""
        dim = int(vecs.shape[1])
        n_total = int(vecs.shape[0])
        if n_total >= self.cfg.faiss_ivfpq_threshold:
            nlist = min(self.cfg.faiss_ivf_nlist, max(64, n_total // 50))
            quantizer = faiss.IndexFlatIP(dim)
            base = faiss.IndexIVFPQ(
                quantizer, dim, nlist, self.cfg.faiss_pq_m, 8, faiss.METRIC_INNER_PRODUCT
            )
            train_n = min(n_total, 100_000)
            base.train(np.ascontiguousarray(vecs[:train_n], dtype=np.float32))
            base.nprobe = self.cfg.faiss_ivf_nprobe
            index = faiss.IndexIDMap2(base)
        else:
            index = faiss.IndexIDMap2(faiss.IndexFlatIP(dim))
        index.add_with_ids(np.ascontiguousarray(vecs, dtype=np.float32), ids)
        return index

    def _build_or_append_job_vectors(
        self, vecs: np.ndarray, id_pairs: List[Tuple[int, str]], persist: bool = True
    ) -> None:
        """Automatically uses IndexFlatIP (<50k jobs) or compressed IndexIVFPQ (>=50k / 1M+ jobs).

        Also handles the live Flat -> IVFPQ migration when incremental ingestion crosses the
        threshold, and de-duplicates IDs so re-running the importer is idempotent.
        """
        n_vecs, dim = vecs.shape
        int_ids = np.array([fid for fid, _ in id_pairs], dtype=np.int64)
        for fid, jid in id_pairs:
            self.job_int_to_id[fid] = jid

        if HAS_FAISS:
            if self.job_faiss_index is None:
                self.job_faiss_index = self._make_faiss_index(vecs, int_ids)
            elif self._is_ivfpq(self.job_faiss_index):
                try:
                    self.job_faiss_index.remove_ids(int_ids)
                except Exception:
                    pass
                self.job_faiss_index.add_with_ids(
                    np.ascontiguousarray(vecs, dtype=np.float32), int_ids
                )
            else:
                total_after = int(self.job_faiss_index.ntotal) + n_vecs
                if total_after >= self.cfg.faiss_ivfpq_threshold:
                    # Migrate the already-indexed Flat vectors plus this batch to compressed IVFPQ.
                    inner = self.job_faiss_index.index
                    old_vecs = np.asarray(inner.reconstruct_n(0, int(inner.ntotal)), dtype=np.float32)
                    old_ids = faiss.vector_to_array(self.job_faiss_index.id_map).astype(np.int64)
                    keep = ~np.isin(old_ids, int_ids)
                    merged_vecs = np.vstack([old_vecs[keep], vecs]).astype(np.float32)
                    merged_ids = np.concatenate([old_ids[keep], int_ids]).astype(np.int64)
                    self.job_faiss_index = self._make_faiss_index(merged_vecs, merged_ids)
                else:
                    try:
                        self.job_faiss_index.remove_ids(int_ids)
                    except Exception:
                        pass
                    self.job_faiss_index.add_with_ids(
                        np.ascontiguousarray(vecs, dtype=np.float32), int_ids
                    )
            self.job_vector_mode = self._faiss_mode(self.job_faiss_index)
        else:
            max_id = int(int_ids.max()) if n_vecs else -1
            if self.job_vecs_fallback is None:
                self.job_vecs_fallback = np.zeros((max_id + 1, dim), dtype=np.float32)
            elif len(self.job_vecs_fallback) <= max_id:
                pad = np.zeros((max_id + 1 - len(self.job_vecs_fallback), dim), dtype=np.float32)
                self.job_vecs_fallback = np.vstack([self.job_vecs_fallback, pad])
            self.job_vecs_fallback[int_ids] = vecs
            self.job_vector_mode = "numpy_cosine_fallback"

        if persist:
            self._save_job_vector_index()

    def store_resume_3db(self, resume: Dict[str, Any]) -> Tuple[np.ndarray, Dict[str, Any]]:
        """Persist a freshly uploaded resume into ALL 3 local DBs (SQLite JSON, FTS5 tokens, FAISS embeddings)."""
        cid = resume["candidate_id"]
        toks = resume.get("tokens") or tokenize(self._resume_embed_text(resume))
        canon_ids = list(resume.get("canonical_skill_ids") or [])
        skills_text = " ".join(list(resume.get("surface_skills") or []) + canon_ids)

        with self._connect() as conn:
            existing = conn.execute("SELECT faiss_int_id FROM resumes WHERE candidate_id = ?", (cid,)).fetchone()
            if existing and existing[0] is not None:
                fid = int(existing[0])
            else:
                max_row = conn.execute("SELECT COALESCE(MAX(faiss_int_id), -1) FROM resumes").fetchone()
                fid = int(max_row[0]) + 1

            conn.execute(
                """INSERT OR REPLACE INTO resumes (
                    candidate_id, faiss_int_id, domain, sub_track, name, location, country,
                    work_authorization, seniority_level, seniority_label,
                    total_experience_years, trajectory_type, trajectory_velocity_score,
                    current_title, education, certifications_json,
                    canonical_skill_ids_json, surface_skills_json, roles_json, tokens_json, resume_text
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    cid,
                    fid,
                    resume.get("domain", "general"),
                    resume.get("sub_track", "general"),
                    resume["name"],
                    resume.get("location", ""),
                    resume.get("country", ""),
                    resume.get("work_authorization", ""),
                    int(resume.get("seniority_level", 2)),
                    resume.get("seniority_label", ""),
                    float(resume.get("total_experience_years", 0.0)),
                    resume.get("trajectory_type", "steady"),
                    float(resume.get("trajectory_velocity_score", 0.6)),
                    resume.get("current_title", ""),
                    resume.get("education", ""),
                    json.dumps(resume.get("certifications", [])),
                    json.dumps(canon_ids),
                    json.dumps(resume.get("surface_skills", [])),
                    json.dumps(resume.get("roles", [])),
                    json.dumps(toks),
                    resume.get("resume_text", ""),
                ),
            )
            conn.execute("DELETE FROM resume_skills WHERE candidate_id = ?", (cid,))
            conn.executemany(
                "INSERT OR REPLACE INTO resume_skills (skill_id, candidate_id) VALUES (?, ?)",
                [(sid, cid) for sid in canon_ids],
            )
            conn.execute("DELETE FROM resumes_fts WHERE candidate_id = ?", (cid,))
            conn.execute("DELETE FROM resumes_fts WHERE rowid = ?", (fid + 1,))
            conn.execute(
                "INSERT INTO resumes_fts (rowid, candidate_id, domain, title, skills_text, body_tokens) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    fid + 1,
                    cid,
                    resume.get("domain", "general"),
                    resume.get("current_title", ""),
                    skills_text,
                    " ".join(toks),
                ),
            )

        # Store 384-dim embedding in Resume FAISS DB
        vec = self.embedder.encode([self._resume_embed_text(resume)])
        self.resume_int_to_id[fid] = cid
        if HAS_FAISS:
            if self.resume_faiss_index is None:
                self.resume_faiss_index = faiss.IndexIDMap2(faiss.IndexFlatIP(vec.shape[1]))
            try:
                self.resume_faiss_index.remove_ids(np.array([fid], dtype=np.int64))
            except Exception:
                pass
            self.resume_faiss_index.add_with_ids(vec, np.array([fid], dtype=np.int64))
        else:
            if self.resume_vecs_fallback is None:
                self.resume_vecs_fallback = vec
            elif fid < len(self.resume_vecs_fallback):
                self.resume_vecs_fallback[fid] = vec[0]
            else:
                self.resume_vecs_fallback = np.vstack([self.resume_vecs_fallback, vec])
        self._save_resume_vector_index()

        receipt = {
            "structured_db": f"sqlite:resumes (candidate_id={cid}, skills={len(canon_ids)})",
            "tokens_db": f"sqlite_fts5:resumes_fts (tokens={len(toks)})",
            "embeddings_db": f"{'faiss' if HAS_FAISS else 'numpy'}:resumes (faiss_id={fid}, dim={vec.shape[1]}, model={self.embedder.backend})",
        }
        return vec[0], receipt

    # =====================================================================
    # 1M-READY 3-CHANNEL RETRIEVAL QUERIES (NEVER SCANS ALL JOBS IN PYTHON)
    # =====================================================================
    def search_jobs_bm25(
        self, tokens: List[str], top_k: int = 150, domain: Optional[str] = None
    ) -> Dict[str, float]:
        """Channel 1: Disk-backed SQLite FTS5 BM25 search."""
        query = build_fts5_or_query(tokens, max_terms=40)
        if not query:
            return {}
        # One weight per FTS5 column: job_id, domain (both UNINDEXED), title, skills_text, body_tokens.
        sql = (
            "SELECT job_id, bm25(jobs_fts, 0.0, 0.0, 1.0, 2.5, 1.0) AS score "
            "FROM jobs_fts WHERE jobs_fts MATCH ? "
        )
        params: List[Any] = [query]
        if domain and domain != "all":
            sql += "AND domain = ? "
            params.append(domain)
        sql += "ORDER BY score ASC LIMIT ?"
        params.append(top_k)

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        if not rows:
            return {}
        # SQLite bm25() returns negative scores (more negative = stronger match)
        pos_scores = [(r["job_id"], abs(float(r["score"]))) for r in rows]
        max_sc = max(sc for _, sc in pos_scores) or 1.0
        return {jid: round(sc / max_sc, 4) for jid, sc in pos_scores}

    def search_jobs_faiss(self, query_vec: np.ndarray, top_k: int = 150) -> Dict[str, float]:
        """Channel 2: Context-based dense semantic retrieval via FAISS (all-MiniLM-L6-v2)."""
        if not self.job_int_to_id:
            return {}
        k = min(top_k, len(self.job_int_to_id))
        if HAS_FAISS and self.job_faiss_index is not None:
            scores, ids = self.job_faiss_index.search(query_vec.reshape(1, -1).astype(np.float32), k)
            out: Dict[str, float] = {}
            for fid, sc in zip(ids[0], scores[0]):
                if int(fid) >= 0 and int(fid) in self.job_int_to_id:
                    out[self.job_int_to_id[int(fid)]] = round(max(0.0, float(sc)), 4)
            return out

        if self.job_vecs_fallback is not None and len(self.job_vecs_fallback) > 0:
            sims = self.job_vecs_fallback @ query_vec.astype(np.float32)
            top_idx = np.argsort(-sims)[:k]
            return {
                self.job_int_to_id[int(i)]: round(max(0.0, float(sims[i])), 4)
                for i in top_idx
                if int(i) in self.job_int_to_id
            }
        return {}

    def search_jobs_graph_sql(
        self, expanded_skill_weights: Dict[str, float], top_k: int = 150, domain: Optional[str] = None
    ) -> Dict[str, float]:
        """Channel 3: Knowledge-Graph lookup via SQLite `job_skills` inverted index (O(matched_skills), 1M-ready)."""
        if not expanded_skill_weights:
            return {}
        # Build parameterized VALUES CTE for weighted skill aggregation in SQLite
        placeholders = ", ".join(["(?, ?)"] * len(expanded_skill_weights))
        params: List[Any] = []
        for sid, w in expanded_skill_weights.items():
            params.extend([sid, float(w)])

        domain_join = ""
        if domain and domain != "all":
            domain_join = "JOIN jobs j ON j.job_id = js.job_id AND j.domain = ? "
            params.append(domain)

        params.append(top_k)
        sql = f"""
        WITH q_skills(skill_id, w) AS (VALUES {placeholders})
        SELECT js.job_id,
               SUM(q_skills.w * CASE WHEN js.is_core = 1 THEN 1.0 ELSE 0.35 END) AS g_score
        FROM job_skills js
        JOIN q_skills ON js.skill_id = q_skills.skill_id
        {domain_join}
        GROUP BY js.job_id
        ORDER BY g_score DESC
        LIMIT ?
        """
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        if not rows:
            return {}
        max_sc = max(float(r["g_score"]) for r in rows) or 1.0
        return {r["job_id"]: round(float(r["g_score"]) / max_sc, 4) for r in rows}

    def fetch_jobs_by_ids(self, job_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """Hydrate full structured JSON ONLY for the Stage-1 shortlisted job_ids."""
        if not job_ids:
            return {}
        placeholders = ",".join(["?"] * len(job_ids))
        with self._connect() as conn:
            rows = conn.execute(f"SELECT * FROM jobs WHERE job_id IN ({placeholders})", job_ids).fetchall()
        out: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            out[r["job_id"]] = {
                "job_id": r["job_id"],
                "domain": r["domain"],
                "sub_track": r["sub_track"],
                "company": r["company"],
                "title": r["title"],
                "seniority_level": r["seniority_level"],
                "seniority_label": r["seniority_label"],
                "location": r["location"],
                "remote_policy": r["remote_policy"],
                "hard_constraints": json.loads(r["hard_constraints_json"] or "{}"),
                "core_skill_ids": json.loads(r["core_skill_ids_json"] or "[]"),
                "preferred_skill_ids": json.loads(r["preferred_skill_ids_json"] or "[]"),
                "surface_core_skills": json.loads(r["surface_core_skills_json"] or "[]"),
                "surface_preferred_skills": json.loads(r["surface_preferred_skills_json"] or "[]"),
                "tokens": json.loads(r["tokens_json"] or "[]"),
                "jd_text": r["jd_text"],
            }
        return out

    def list_resumes(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT candidate_id, name, current_title, domain, total_experience_years, location, work_authorization, created_at "
                "FROM resumes ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_resume(self, candidate_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM resumes WHERE candidate_id = ?", (candidate_id,)).fetchone()
        if not r:
            return None
        return {
            "candidate_id": r["candidate_id"],
            "domain": r["domain"],
            "sub_track": r["sub_track"],
            "name": r["name"],
            "location": r["location"],
            "country": r["country"],
            "work_authorization": r["work_authorization"],
            "seniority_level": r["seniority_level"],
            "seniority_label": r["seniority_label"],
            "total_experience_years": r["total_experience_years"],
            "trajectory_type": r["trajectory_type"],
            "trajectory_velocity_score": r["trajectory_velocity_score"],
            "current_title": r["current_title"],
            "education": r["education"],
            "certifications": json.loads(r["certifications_json"] or "[]"),
            "canonical_skill_ids": json.loads(r["canonical_skill_ids_json"] or "[]"),
            "surface_skills": json.loads(r["surface_skills_json"] or "[]"),
            "roles": json.loads(r["roles_json"] or "[]"),
            "tokens": json.loads(r["tokens_json"] or "[]"),
            "resume_text": r["resume_text"],
        }
