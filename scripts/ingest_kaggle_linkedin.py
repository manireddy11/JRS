"""Streaming, Memory-Safe Importer for Kaggle `asaniczka/1-3m-linkedin-jobs-and-skills-2024`.

Downloads the 3-CSV LinkedIn dataset via `kagglehub` (or reads a local directory containing
`linkedin_job_postings.csv`, `job_skills.csv`, and `job_summary.csv`), joins them via a
low-RAM SQLite staging pass, and populates ALL 3 local DBs:
  1. SQLite Structured JSON + `job_skills` inverted table
  2. SQLite FTS5 BM25 Token DB (`jobs_fts`)
  3. FAISS `all-MiniLM-L6-v2` Embeddings DB (`IndexFlatIP` <50k, `IndexIVFPQ` >=50k)

Usage:
  # Fast first local test (5,000 real LinkedIn jobs):
  python3 scripts/ingest_kaggle_linkedin.py --limit 5000

  # Medium scale test (100,000 jobs -> triggers FAISS IndexIVFPQ):
  python3 scripts/ingest_kaggle_linkedin.py --limit 100000

  # Full 1.3M dataset:
  python3 scripts/ingest_kaggle_linkedin.py --limit 0
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config import Settings, settings  # noqa: E402
from src.manual_parser import ManualRecruitmentParser  # noqa: E402
from src.storage_3db import SymmetricThreeDBStore  # noqa: E402
from src.taxonomy_graph import SkillKnowledgeGraph  # noqa: E402
from src.tokenizer import tokenize  # noqa: E402

# Allow very long job_summary CSV cells safely
csv.field_size_limit(min(sys.maxsize, 10_000_000))


def _job_id_from_link(job_link: str) -> str:
    h = hashlib.md5((job_link or "").encode("utf-8")).hexdigest()[:12].upper()
    return f"LI_{h}"


def _map_seniority(job_level: str, title: str) -> tuple[int, str]:
    text = f"{job_level} {title}".lower()
    if any(k in text for k in ["director", "executive", "vp", "principal"]):
        return 5, "Principal / Director"
    if any(k in text for k in ["staff", "lead", "manager", "architect"]):
        return 4, "Staff / Lead"
    if any(k in text for k in ["senior", "sr.", "mid-senior"]):
        return 3, "Senior / Mid-Senior"
    if any(k in text for k in ["associate", "mid"]):
        return 2, "Mid / Associate"
    return 1, "Entry / Junior"


def _map_remote(job_type: str, location: str) -> str:
    t = f"{job_type} {location}".lower()
    if "remote" in t:
        return "Remote"
    if "hybrid" in t:
        return "Hybrid"
    return "Onsite"


def ingest_kaggle_directory(
    dataset_dir: Path,
    cfg: Settings = settings,
    limit: int = 5000,
    batch_size: int = 2000,
) -> Dict[str, Any]:
    """Stream-join the 3 Kaggle CSVs via a temp SQLite staging DB to keep RAM under ~400 MB."""
    t0 = time.perf_counter()
    postings_csv = dataset_dir / "linkedin_job_postings.csv"
    skills_csv = dataset_dir / "job_skills.csv"
    summary_csv = dataset_dir / "job_summary.csv"

    if not postings_csv.exists():
        raise FileNotFoundError(f"Missing {postings_csv}")

    store = SymmetricThreeDBStore(cfg)
    if store.get_counts()["ontology_skills"] == 0:
        store.ingest_ontology(cfg.data_dir / "skill_ontology.json")

    skill_graph = SkillKnowledgeGraph(store.get_skill_ontology())
    parser = ManualRecruitmentParser(skill_graph)

    staging_db = cfg.artifacts_dir / "_kaggle_staging.sqlite"
    if staging_db.exists():
        staging_db.unlink()

    st_conn = sqlite3.connect(str(staging_db))
    st_conn.execute("PRAGMA journal_mode = OFF;")
    st_conn.execute("PRAGMA synchronous = OFF;")
    st_conn.execute(
        """CREATE TABLE stage_jobs (
            job_link TEXT PRIMARY KEY,
            job_title TEXT,
            company TEXT,
            job_location TEXT,
            job_level TEXT,
            job_type TEXT,
            raw_skills TEXT,
            raw_summary TEXT
        )"""
    )

    # Pass 1: Stream linkedin_job_postings.csv
    print(f"[Pass 1/4] Streaming {postings_csv.name} (limit={limit or 'ALL'})...")
    inserted = 0
    buf = []
    with open(postings_csv, encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            link = (row.get("job_link") or "").strip()
            if not link:
                continue
            buf.append(
                (
                    link,
                    (row.get("job_title") or "Untitled Role").strip(),
                    (row.get("company") or "").strip(),
                    (row.get("job_location") or row.get("search_city") or "").strip(),
                    (row.get("job_level") or "").strip(),
                    (row.get("job_type") or "").strip(),
                    "",
                    "",
                )
            )
            inserted += 1
            if len(buf) >= 10_000:
                st_conn.executemany(
                    "INSERT OR IGNORE INTO stage_jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?)", buf
                )
                buf.clear()
            if limit and inserted >= limit:
                break
    if buf:
        st_conn.executemany("INSERT OR IGNORE INTO stage_jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?)", buf)
        buf.clear()
    st_conn.commit()
    staged_count = int(st_conn.execute("SELECT COUNT(*) FROM stage_jobs").fetchone()[0])
    print(f"   Staged {staged_count:,} unique job postings.")
    wanted_links = {
        r[0] for r in st_conn.execute("SELECT job_link FROM stage_jobs").fetchall()
    }

    # Pass 2: Stream job_skills.csv (early-exit once every staged link has been seen)
    if skills_csv.exists():
        print(f"[Pass 2/4] Joining {skills_csv.name}...")
        upd = []
        seen = set()
        with open(skills_csv, encoding="utf-8", errors="replace", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                link = (row.get("job_link") or "").strip()
                if link not in wanted_links:
                    continue
                seen.add(link)
                skills_str = (row.get("job_skills") or "").strip()
                if skills_str:
                    upd.append((skills_str, link))
                if len(upd) >= 20_000:
                    st_conn.executemany("UPDATE stage_jobs SET raw_skills = ? WHERE job_link = ?", upd)
                    upd.clear()
                if len(seen) >= len(wanted_links):
                    break
        if upd:
            st_conn.executemany("UPDATE stage_jobs SET raw_skills = ? WHERE job_link = ?", upd)
            upd.clear()
        st_conn.commit()
        print(f"   Matched skills for {len(seen):,} / {len(wanted_links):,} staged jobs.")

    # Pass 3: Stream job_summary.csv (truncated to 4000 chars per job for fast local indexing)
    if summary_csv.exists():
        print(f"[Pass 3/4] Joining {summary_csv.name}...")
        upd = []
        seen = set()
        with open(summary_csv, encoding="utf-8", errors="replace", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                link = (row.get("job_link") or "").strip()
                if link not in wanted_links:
                    continue
                seen.add(link)
                summ = (row.get("job_summary") or "").strip()[:4000]
                if summ:
                    upd.append((summ, link))
                if len(upd) >= 10_000:
                    st_conn.executemany("UPDATE stage_jobs SET raw_summary = ? WHERE job_link = ?", upd)
                    upd.clear()
                if len(seen) >= len(wanted_links):
                    break
        if upd:
            st_conn.executemany("UPDATE stage_jobs SET raw_summary = ? WHERE job_link = ?", upd)
            upd.clear()
        st_conn.commit()
        print(f"   Matched summaries for {len(seen):,} / {len(wanted_links):,} staged jobs.")

    # Pass 4: Convert staged rows into Structured JSON + FTS5 Tokens + FAISS Embeddings in batches
    print(f"[Pass 4/4] Building 3 synced DBs in batches of {batch_size:,}...")
    st_conn.row_factory = sqlite3.Row
    cur = st_conn.execute("SELECT * FROM stage_jobs")
    total_ingested = 0
    batch_no = 0

    while True:
        rows = cur.fetchmany(batch_size)
        if not rows:
            break
        batch_no += 1
        batch_jobs: List[Dict[str, Any]] = []
        for r in rows:
            title = r["job_title"]
            summary = r["raw_summary"] or ""
            raw_skills_list = [s.strip() for s in (r["raw_skills"] or "").split(",") if s.strip()]
            combined_text = f"{title} — {r['company']}\nLocation: {r['job_location']}\nSkills: {', '.join(raw_skills_list)}\n{summary}"

            # Map comma-separated LinkedIn NER skills + summary text to canonical ontology IDs
            canon_set = set()
            for s in raw_skills_list:
                nid = skill_graph.normalize_skill(s)
                if nid:
                    canon_set.add(nid)
            text_ids, _ = skill_graph.extract_canonical_skills_with_surface(summary[:2000])
            canon_set.update(text_ids)
            core_ids = sorted(canon_set)

            # Extract deterministic hard constraints from summary text
            parsed_hc = parser.parse_job(combined_text).hard_constraints
            sen_lvl, sen_lbl = _map_seniority(r["job_level"], title)
            domain = parser._infer_domain(core_ids)

            batch_jobs.append(
                {
                    "job_id": _job_id_from_link(r["job_link"]),
                    "domain": domain,
                    "sub_track": "linkedin_2024",
                    "company": r["company"],
                    "title": title,
                    "seniority_level": sen_lvl,
                    "seniority_label": sen_lbl,
                    "location": r["job_location"],
                    "remote_policy": _map_remote(r["job_type"], r["job_location"]),
                    "hard_constraints": {
                        "min_years_experience": parsed_hc.min_years_experience,
                        "required_work_auth": parsed_hc.required_work_auth,
                        "required_certification": parsed_hc.required_certification,
                        "required_phd": parsed_hc.required_phd,
                    },
                    "core_skill_ids": core_ids,
                    "preferred_skill_ids": [],
                    "surface_core_skills": raw_skills_list[:20],
                    "surface_preferred_skills": [],
                    "tokens": tokenize(combined_text, max_tokens=256),
                    "jd_text": combined_text[:4500],
                }
            )

        # Checkpoint the FAISS index every 25 batches (and at the end) to avoid rewriting
        # the full 1.3M-vector index after every 2k-row batch.
        store.bulk_ingest_jobs(
            batch_jobs,
            rebuild_vectors=True,
            persist_vectors=(batch_no % 25 == 0),
        )
        total_ingested += len(batch_jobs)
        print(f"   Ingested {total_ingested:,} / {staged_count:,} jobs into 3 DBs...")

    store.save_vector_indexes()
    st_conn.close()
    if staging_db.exists():
        staging_db.unlink()

    elapsed = round(time.perf_counter() - t0, 2)
    counts = store.get_counts()
    print(f"Done in {elapsed}s! 3-DB Counts: {counts}")
    return {"ingested": total_ingested, "elapsed_sec": elapsed, "counts": counts}


def main() -> None:
    ap = argparse.ArgumentParser(description="Ingest Kaggle 1.3M LinkedIn Jobs & Skills (2024) into local 3-DB store.")
    ap.add_argument("--data-dir", type=str, default="", help="Optional local folder with the 3 Kaggle CSVs (skips kagglehub download).")
    ap.add_argument("--limit", type=int, default=5000, help="Max jobs to ingest (use 0 for all 1.3M jobs).")
    ap.add_argument("--batch-size", type=int, default=2000, help="Batch size for SQLite/FTS5/FAISS encoding.")
    args = ap.parse_args()

    if args.data_dir:
        ds_path = Path(args.data_dir)
    else:
        import kagglehub  # type: ignore
        print('Downloading "asaniczka/1-3m-linkedin-jobs-and-skills-2024" via kagglehub...')
        ds_path = Path(kagglehub.dataset_download("asaniczka/1-3m-linkedin-jobs-and-skills-2024"))
        print("Path to dataset files:", ds_path)

    ingest_kaggle_directory(ds_path, cfg=settings, limit=args.limit, batch_size=args.batch_size)


if __name__ == "__main__":
    main()
