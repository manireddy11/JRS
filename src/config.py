"""Local configuration — zero external LLM APIs, 100% offline-capable."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    project_root: Path = PROJECT_ROOT
    data_dir: Path = PROJECT_ROOT / "data"
    artifacts_dir: Path = PROJECT_ROOT / "artifacts"
    db_path: Path = PROJECT_ROOT / "artifacts" / "recruitment_3db.sqlite"
    faiss_dir: Path = PROJECT_ROOT / "artifacts" / "faiss_store"

    # Local Sentence Transformer embedding model (384-dim, fast on CPU)
    embedding_model_name: str = field(
        default_factory=lambda: os.getenv(
            "EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"
        )
    )
    embedding_dim: int = 384

    # Auto-switch from FAISS IndexFlatIP to compressed IndexIVFPQ at >= 50,000 jobs
    faiss_ivfpq_threshold: int = 50_000
    faiss_ivf_nlist: int = 1024
    faiss_ivf_nprobe: int = 32
    faiss_pq_m: int = 48  # 384 / 48 = 8 dims per sub-quantizer

    # Per-channel Stage-1 recall depth (keeps 1M+ queries under ~150ms)
    channel_top_k: int = 150
    stage1_fused_top_k: int = 100

    # Deterministic eligibility experience tolerance (years)
    experience_tolerance_years: float = 0.5

    # Default weighted score rubric (strictly gated by Eligibility E == 1)
    score_weights: Dict[str, float] = field(
        default_factory=lambda: {
            "w_e": 0.10,
            "w_s": 0.35,
            "w_x": 0.25,
            "w_t": 0.20,
            "w_p": 0.10,
        }
    )

    def __post_init__(self) -> None:
        """Optional local overrides (useful for isolated verification stores)."""
        env_artifacts = os.getenv("RECRUITMENT_ARTIFACTS_DIR")
        if env_artifacts:
            self.artifacts_dir = Path(env_artifacts)
            if not os.getenv("RECRUITMENT_DB_PATH"):
                self.db_path = self.artifacts_dir / "recruitment_3db.sqlite"
            if not os.getenv("RECRUITMENT_FAISS_DIR"):
                self.faiss_dir = self.artifacts_dir / "faiss_store"
        env_db = os.getenv("RECRUITMENT_DB_PATH")
        if env_db:
            self.db_path = Path(env_db)
        env_faiss = os.getenv("RECRUITMENT_FAISS_DIR")
        if env_faiss:
            self.faiss_dir = Path(env_faiss)
        env_data = os.getenv("RECRUITMENT_DATA_DIR")
        if env_data:
            self.data_dir = Path(env_data)

    def ensure_dirs(self) -> None:
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.faiss_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()
