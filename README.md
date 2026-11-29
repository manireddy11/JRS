# JRS — Job Recommendation System

**A privacy-first, explainable recruitment platform powered by local AI.**

<div align="center">

# JRS — Job Recommendation System

**A privacy-first, explainable recruitment platform powered by local AI.**

<!-- Frontend -->
[![Next.js](https://img.shields.io/badge/Next.js-15-black?logo=nextdotjs)](https://nextjs.org)
[![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)](https://react.dev)

<!-- Backend -->
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi)](https://fastapi.tiangolo.com)
[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python)](https://python.org)

<!-- Databases & Search -->
[![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?logo=sqlite)](https://sqlite.org)
[![FTS5](https://img.shields.io/badge/SQLite-FTS5-003B57)](https://sqlite.org/fts5.html)
[![FAISS](https://img.shields.io/badge/FAISS-Vector_Search-5C2D91)](https://github.com/facebookresearch/faiss)
[![BM25](https://img.shields.io/badge/BM25-Lexical_Retrieval-orange)](https://en.wikipedia.org/wiki/Okapi_BM25)

<!-- AI & Knowledge Graph -->
[![Sentence Transformers](https://img.shields.io/badge/Sentence--Transformers-Embeddings-00A67E)](https://sbert.net)
[![Hugging Face](https://img.shields.io/badge/Hugging_Face-Models-FFD21E?logo=huggingface&logoColor=black)](https://huggingface.co)
[![NetworkX](https://img.shields.io/badge/NetworkX-Knowledge_Graph-3776AB)](https://networkx.org)

<!-- Processing & Data -->
[![PyPDF](https://img.shields.io/badge/PyPDF-PDF_Processing-red)](https://pypdf.readthedocs.io)
[![python-docx](https://img.shields.io/badge/python--docx-DOCX_Processing-185ABD)](https://python-docx.readthedocs.io)
[![Kaggle](https://img.shields.io/badge/Kaggle-Dataset_Integration-20BEFF?logo=kaggle)](https://www.kaggle.com)

</div>
**BM25 Retrieval · FAISS Embeddings · Knowledge Graph · 3-DB Storage · Zero Cloud APIs**

</div>

> Everything runs locally using **FastAPI** + **Next.js (React)**. JRS matches fresh resumes against
> 1.3M+ Kaggle LinkedIn job descriptions without sending candidate data to a cloud service.


<div align="center">

  # JRS
  **A brief one-line description of what your project does.**

  <br />

  <img src="./Screenshot%202026-11-29%20214324.png" alt="JRS Hero Preview 1" width="85%" />

  <br /><br />

  <img src="./Screenshot%202026-11-29%20214346.png" alt="JRS Hero Preview 2" width="85%" />

</div>


## Architecture

| Layer | Local Component | Scale & Role |
| :--- | :--- | :--- |
| **Frontend UI (Local)** | `Next.js 15` + `React 19` (`frontend/`) | Runs on `http://127.0.0.1:3000`; PDF/DOCX/TXT upload, editable parsed-profile confirmation, 3-DB storage receipt, per-channel latency telemetry, explainable match cards, and JSON export |
| **Backend API (Local)** | `FastAPI` (`api/main.py`) | Runs on `http://127.0.0.1:8000`; multipart resume upload, inline profile edits, 3-channel recall, deterministic rules gate, and 6-score cold-start reranker |
| **Manual Parser (Zero LLM)** | `src/manual_parser.py` (`pypdf`, `python-docx`, regex + taxonomy) | Extracts roles, experience years, work auth, certifications, canonical skills, and evidence spans locally |
| **DB 1 — Structured JSON + Graph Index** | `SQLite` WAL mode (`jobs`, `job_skills`, `resumes`, `resume_skills`) | Typed JSON + indexed `job_skills` inverted table for fast 1M+ graph lookups without Python loops |
| **DB 2 — Token / BM25 DB** | `SQLite FTS5` (`porter unicode61`, native `bm25()`) + open-source tokenizer (`src/tokenizer.py`) | Disk-backed BM25 over 1.3M+ jobs without `rank-bm25` RAM blowup |
| **DB 3 — Context Embeddings DB** | `sentence-transformers/all-MiniLM-L6-v2` (384-dim) + `FAISS` (`IndexFlatIP` <50k, `IndexIVFPQ` >=50k) | Semantic context retrieval saved to `artifacts/faiss_store/` |
| **Skill Knowledge Graph** | `NetworkX` (`src/taxonomy_graph.py`, `data/skill_ontology.json` + optional ESCO CSV) | Synonym normalization + 1–2 hop weighted transferability expansion |

### Retrieval & eligibility contract

1. **BM25 (FTS5)** — token DB recall over `jobs_fts`.
2. **FAISS context search** — dense `all-MiniLM-L6-v2` recall over the job embedding index.
3. **NetworkX → SQLite** — candidate skills are expanded through transferable edges, then looked up
   in the indexed `job_skills` table.
4. **RRF fusion** — the three ranked lists are fused; only the top ~100 jobs are hydrated from SQLite.
5. **Hard eligibility gate** — `Eligibility (E = 0) → MatchScore = 0.0` (`Ineligible`). Ineligible jobs
   are always sorted below eligible jobs and can never outrank them.

## Quick Start (100% Local)

### 1. Install Python & Node dependencies

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

cd frontend
npm install
cd ..
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cd frontend
npm install
cd ..
```

> The first run of `sentence-transformers` downloads the open-source
> `all-MiniLM-L6-v2` weights into the local Hugging Face cache. After that, the whole stack runs
> offline. No resume or job data ever leaves the machine.

### 2. Ingest the Kaggle 1.3M LinkedIn Jobs & Skills (2024) Dataset

Out of the box the platform auto-seeds with 150 sample jobs so you can test immediately. To ingest
the real Kaggle dataset (`asaniczka/1-3m-linkedin-jobs-and-skills-2024`) via `kagglehub`:

```bash
# Fast first local test (5,000 real LinkedIn jobs)
python scripts/ingest_kaggle_linkedin.py --limit 5000

# Medium scale test (100,000 jobs — triggers compressed FAISS IndexIVFPQ)
python scripts/ingest_kaggle_linkedin.py --limit 100000

# Full 1.3M dataset (streaming low-RAM join across all 3 CSVs)
python scripts/ingest_kaggle_linkedin.py --limit 0
```

If the three CSVs are already on disk, pass `--data-dir /path/to/kaggle/folder` to skip the download.
The importer streams `linkedin_job_postings.csv`, `job_skills.csv`, and `job_summary.csv` through a
disk-backed SQLite staging table, then batch-writes all 3 job DBs. The FAISS index is checkpointed
periodically and migrated from `IndexFlatIP` to `IndexIVFPQ` automatically when it crosses 50,000 jobs.

### 3. Launch Backend + Local Next.js UI

- **Windows:** `run_local.bat`
- **macOS / Linux:** `chmod +x run_local.sh && ./run_local.sh`
- **Manual (two terminals):**

  ```bash
  # Terminal 1 — backend
  .\.venv\Scripts\Activate.ps1        # Windows

  uvicorn api.main:app --host 127.0.0.1 --port 8000

  # Terminal 2 — frontend
  cd frontend
  npm run dev
  ```

Open **http://127.0.0.1:3000** in your browser. FastAPI docs are at
**http://127.0.0.1:8000/docs**, and live 3-DB counts/backends are at
**http://127.0.0.1:8000/stats**.

### 4. Run Automated End-to-End Tests

```bash
python tests/test_end_to_end.py
```

The suite is hermetic (temporary SQLite + FAISS store), so it passes even after you have ingested the
real Kaggle dataset. It verifies:

- symmetric 3-DB job/resume counts,
- real `faiss`, `sentence-transformers`, and `networkx` backends (no fallback),
- DOCX and real PDF upload → parse → persist → 3-channel match,
- strict `E = 0` gating and eligible-first ordering,
- inline profile edits (skills / experience / work authorization) re-persisted to all 3 DBs,
- the streaming Kaggle 3-CSV importer.

## Using the UI

1. Upload a **PDF**, **DOCX**, or **TXT** resume (or paste text).
2. Review the parsed profile and the 3-DB storage receipt.
3. In **Confirm Parsed Profile (editable)**:
   - add/remove canonical skills,
   - fix total experience years,
   - correct work authorization, location, title, or education,
   - click **Confirm edits & re-run matching**. The corrected profile is upserted into
     `resumes`, `resumes_fts`, and `resumes.faiss`, then all three retrieval channels run again.
4. Inspect per-channel latency (`BM25`, `FAISS`, `Graph SQL`, `Rerank`), synonym/transferable matches,
   evidence spans, and `INELIGIBLE (E=0)` cards with a forced `0%` score.
5. Click **Export JSON** to download the complete candidate + matches payload.

## Useful API Endpoints

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | Liveness + counts |
| `GET` | `/stats` | Counts for all 3 DBs + active backends |
| `POST` | `/recommend/upload` | Upload PDF/DOCX/TXT → parse → persist → match |
| `POST` | `/recommend/text` | Paste resume text → parse → persist → match |
| `GET` | `/recommend/profile` | Apply editable-profile corrections → re-persist → re-match |
| `GET` | `/recommend/candidate/{id}` | Re-match an already stored candidate |
| `GET` | `/resumes` | List stored resumes |
| `GET` | `/resume/{id}` | Full stored resume JSON |
| `GET` | `/graph/skills` | Canonical taxonomy nodes |
| `GET` | `/graph/skill/{id}` | Synonym + transferable-edge neighborhood |

## Local Data Layout

```text
artifacts/
  recruitment_3db.sqlite     # structured JSON + job_skills/resume_skills + FTS5 virtual tables
  faiss_store/
    jobs.faiss               # job vectors (FlatIP <50k, IVFPQ >=50k)
    job_id_map.json          # FAISS int id -> job_id
    resumes.faiss            # resume vectors
    resume_id_map.json       # FAISS int id -> candidate_id
```

Delete `artifacts/` to start from the 150-job seed again.

## Troubleshooting

- **`Cannot connect to local FastAPI backend`** — start `uvicorn api.main:app --host 127.0.0.1 --port 8000`.
- **Port already in use** — stop the old process or change the port in `run_local.bat` / `package.json`.
- **Slow first embedding call** — the model is loading/downloading once; subsequent calls are local.
- **Kaggle download issues** — download the dataset manually and use `--data-dir`.
- **FAISS index mode** — check `/stats` → `backends.vector_db`; it should show
  `faiss:IndexFlatIP` for small stores and `faiss:IndexIVFPQ` at 50k+ jobs.
