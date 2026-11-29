"""End-to-end automated tests for the 100% local 1.3M-ready platform (no Groq / no cloud).

The suite is hermetic: it uses a temporary SQLite + FAISS store, so it passes whether or not
the developer has already ingested the real Kaggle LinkedIn dataset into `artifacts/`.
"""
from __future__ import annotations

import csv
import io
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import docx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import api.main as api_main  # noqa: E402
from scripts.ingest_kaggle_linkedin import ingest_kaggle_directory  # noqa: E402
from src.config import Settings  # noqa: E402
from src.pipeline import ColdStartPlatformPipeline  # noqa: E402


def _make_sample_docx_bytes(lines: list[str]) -> bytes:
    d = docx.Document()
    for line in lines:
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _pdf_escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _make_sample_pdf_bytes(lines: list[str]) -> bytes:
    """Build a tiny valid single-page PDF with real text (no external PDF library needed)."""
    ops = ["BT", "/F1 11 Tf", "50 760 Td", "14 TL"]
    for line in lines:
        ops.append(f"({_pdf_escape(line)}) Tj")
        ops.append("T*")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1", errors="replace")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


def _isolated_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=ROOT / "data",
        artifacts_dir=tmp_path / "artifacts",
        db_path=tmp_path / "artifacts" / "recruitment_test.sqlite",
        faiss_dir=tmp_path / "artifacts" / "faiss_store",
    )


def _assert_symmetric_job_counts(counts: dict, expected: int) -> None:
    assert counts["jobs_structured"] == expected, counts
    assert counts["jobs_fts_tokens"] == expected, counts
    assert counts["jobs_embeddings"] == expected, counts


def _assert_symmetric_resume_counts(counts: dict) -> None:
    assert counts["resumes_structured"] == counts["resumes_fts_tokens"], counts
    assert counts["resumes_structured"] == counts["resumes_embeddings"], counts


def run_all_tests() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        cfg = _isolated_settings(tmp_path)
        pipe = ColdStartPlatformPipeline(cfg)
        api_main._pipeline = pipe
        client = TestClient(api_main.app)

        print("1. Verifying 3-DB seed & real FAISS/sentence-transformers/NetworkX backends...")
        r_stats = client.get("/stats")
        assert r_stats.status_code == 200
        stats = r_stats.json()
        counts = stats["counts"]
        _assert_symmetric_job_counts(counts, 150)
        assert counts["job_skill_edges"] > 500
        backends = stats["backends"]
        assert backends["embeddings_model"].startswith("sentence_transformers:"), backends
        assert backends["vector_db"].startswith("faiss:Index"), backends
        assert backends["skill_graph"] == "networkx", backends
        print(f"   OK: 3-DB counts={counts}")
        print(f"   OK: real backends={backends}")

        print("2. Testing Cold-Start DOCX Resume Upload -> 3-DB Storage -> 3-Channel Job Match...")
        docx_bytes = _make_sample_docx_bytes(
            [
                "Priya Nair",
                "Senior Distributed Systems Engineer | Seattle, WA | US Citizen / Green Card",
                "9 years of experience building high-throughput backend systems.",
                "Core Skills: Golang, Confluent Kafka, Protocol Buffers, K8s, Amazon Web Services, Infrastructure as Code",
                "Experience:",
                "Senior Backend Engineer | CloudScale Inc (2021 - Present)",
                "- Architected multi-region Confluent Kafka event pipelines and Go microservices",
                "- Led Kubernetes operator management and Protocol Buffers migration",
                "Education: B.S. Computer Science",
            ]
        )
        r_up = client.post(
            "/recommend/upload",
            files={
                "file": (
                    "priya_resume.docx",
                    docx_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"top_k": "10", "include_ineligible": "true"},
        )
        assert r_up.status_code == 200, r_up.text
        payload = r_up.json()
        cand = payload["candidate"]
        assert cand["name"] == "Priya Nair"
        assert cand["total_experience_years"] == 9.0
        assert "SWE_GO" in cand["canonical_skill_ids"]
        assert "SWE_KAFKA" in cand["canonical_skill_ids"]
        assert "SWE_K8S" in cand["canonical_skill_ids"]
        assert len(payload["matches"]) == 10
        assert "structured_db" in payload["stored_in_dbs"]
        assert "tokens_db" in payload["stored_in_dbs"]
        assert "embeddings_db" in payload["stored_in_dbs"]

        # Verify strict Eligibility E=0 gating and ordering.
        seen_inelig = False
        for m in payload["matches"]:
            sc = m["scores"]
            if sc["eligibility"] == 0.0:
                seen_inelig = True
                assert sc["weighted_match_score"] == 0.0
                assert sc["final_rank_score"] == 0.0
                assert sc["status_label"] == "Ineligible"
            else:
                assert not seen_inelig, "Eligible job appeared after an Ineligible job!"

        lat = payload["latency_ms"]
        assert lat["bm25_ms"] >= 0 and lat["faiss_ms"] >= 0 and lat["graph_sql_ms"] >= 0
        print(
            f"   OK: DOCX persisted in 3 DBs; top match={payload['matches'][0]['job_id']} "
            f"({payload['matches'][0]['scores']['final_rank_score']:.2f}), latency={lat}"
        )

        print("3. Testing hard-constraint disqualification (Healthcare RN license missing)...")
        r_txt = client.post(
            "/recommend/text",
            json={
                "raw_text": (
                    "Jordan Smith\nClinical Research Coordinator | Boston, MA | US H-1B Visa\n"
                    "1 year of experience in ICU monitoring and EHR workflows. B.S. Biology."
                ),
                "top_k": 10,
                "include_ineligible": True,
                "domain_filter": "healthcare",
            },
        )
        assert r_txt.status_code == 200
        inelig_jobs = [m for m in r_txt.json()["matches"] if m["scores"]["eligibility"] == 0.0]
        assert len(inelig_jobs) > 0, "Expected ineligible healthcare jobs due to missing RN license / min exp"
        assert all(m["scores"]["final_rank_score"] == 0.0 for m in inelig_jobs)
        print(f"   OK: Caught {len(inelig_jobs)} ineligible jobs with strict E=0 gate")

        print("4. Testing real PDF upload -> 3-DB persistence -> editable profile confirmation...")
        pdf_bytes = _make_sample_pdf_bytes(
            [
                "Priya Nair",
                "Senior Distributed Systems Engineer | Seattle, WA | US Citizen / Green Card",
                "9 years of experience building fault-tolerant backend platforms.",
                "Core Skills: Golang, Confluent Kafka, Protocol Buffers, K8s, Amazon Web Services, Terraform",
                "Experience:",
                "Senior Backend Engineer | CloudScale Labs (2021 - Present)",
                "- Architected multi-region Kafka pipelines and Go microservices handling 40k req/sec",
                "- Led Kubernetes operator management and Protocol Buffers schema governance",
                "Education: B.S. Computer Science",
            ]
        )
        r_pdf = client.post(
            "/recommend/upload",
            files={"file": ("priya_resume.pdf", pdf_bytes, "application/pdf")},
            data={"top_k": "8", "include_ineligible": "true"},
        )
        assert r_pdf.status_code == 200, r_pdf.text
        pdf_payload = r_pdf.json()
        pdf_cid = pdf_payload["candidate"]["candidate_id"]
        assert pdf_payload["candidate"]["name"] == "Priya Nair"
        assert "SWE_GO" in pdf_payload["candidate"]["canonical_skill_ids"]
        assert len(pdf_payload["matches"]) == 8

        r_resume = client.get(f"/resume/{pdf_cid}")
        assert r_resume.status_code == 200
        assert r_resume.json()["resume_text"].strip().startswith("Priya Nair")
        pdf_counts = client.get("/stats").json()["counts"]
        _assert_symmetric_resume_counts(pdf_counts)
        assert pdf_counts["resumes_structured"] >= 2  # DOCX + PDF uploads
        print(
            f"   OK: PDF persisted in resumes / resumes_fts / resumes.faiss "
            f"({pdf_counts['resumes_structured']} resumes, symmetric)"
        )

        # Inline profile edit: remove K8s, add Rust, fix experience years + auth, then re-match.
        r_edit = client.post(
            "/recommend/profile",
            json={
                "candidate_id": pdf_cid,
                "name": "Priya Nair (confirmed)",
                "total_experience_years": 6.5,
                "work_authorization": "US Citizen / Green Card",
                "canonical_skill_ids": ["SWE_GO", "SWE_KAFKA", "SWE_AWS", "SWE_RUST"],
                "top_k": 8,
                "include_ineligible": True,
            },
        )
        assert r_edit.status_code == 200, r_edit.text
        edited = r_edit.json()
        assert edited["candidate"]["name"] == "Priya Nair (confirmed)"
        assert edited["candidate"]["total_experience_years"] == 6.5
        assert edited["candidate"]["work_authorization"] == "US Citizen / Green Card"
        assert "SWE_RUST" in edited["candidate"]["canonical_skill_ids"]
        assert "SWE_K8S" not in edited["candidate"]["canonical_skill_ids"]
        assert len(edited["matches"]) > 0
        assert edited["profile_warnings"] == []

        persisted = client.get(f"/resume/{pdf_cid}").json()
        assert persisted["name"] == "Priya Nair (confirmed)"
        assert persisted["total_experience_years"] == 6.5
        assert persisted["work_authorization"] == "US Citizen / Green Card"
        assert "SWE_RUST" in persisted["canonical_skill_ids"]
        assert "SWE_K8S" not in persisted["canonical_skill_ids"]
        edited_counts = client.get("/stats").json()["counts"]
        _assert_symmetric_resume_counts(edited_counts)
        print(
            f"   OK: Profile edits persisted in all 3 resume DBs and re-matched "
            f"({len(edited['matches'])} jobs, {edited['latency_ms']['total_ms']} ms)"
        )

        print("5. Testing streaming Kaggle 3-CSV importer (postings + skills + summary)...")
        k_dir = tmp_path / "kaggle"
        k_dir.mkdir()
        with open(k_dir / "linkedin_job_postings.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["job_link", "job_title", "company", "job_location", "job_level", "job_type"])
            w.writerow(["https://linkedin.com/jobs/view/1001", "Senior Backend Engineer", "Acme Cloud", "Seattle, WA", "Mid-Senior level", "Remote"])
            w.writerow(["https://linkedin.com/jobs/view/1002", "ICU Registered Nurse", "City Health", "Boston, MA", "Associate", "Onsite"])
        with open(k_dir / "job_skills.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["job_link", "job_skills"])
            w.writerow(["https://linkedin.com/jobs/view/1001", "Golang, Apache Kafka, Kubernetes, Amazon Web Services"])
            w.writerow(["https://linkedin.com/jobs/view/1002", "ICU Nursing, Patient Care, ACLS"])
        with open(k_dir / "job_summary.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["job_link", "job_summary"])
            w.writerow(["https://linkedin.com/jobs/view/1001", "Minimum 5+ years experience building distributed Go and Kafka services."])
            w.writerow(["https://linkedin.com/jobs/view/1002", "Mandatory Active RN License required. 2+ years ICU experience."])

        test_cfg = Settings(
            data_dir=ROOT / "data",
            artifacts_dir=tmp_path / "artifacts_kaggle",
            db_path=tmp_path / "artifacts_kaggle" / "kaggle_test.sqlite",
            faiss_dir=tmp_path / "artifacts_kaggle" / "faiss",
        )
        res_k = ingest_kaggle_directory(k_dir, cfg=test_cfg, limit=10, batch_size=5)
        assert res_k["ingested"] == 2
        _assert_symmetric_job_counts(res_k["counts"], 2)
        print(f"   OK: Streaming Kaggle 3-CSV importer ingested {res_k['ingested']} jobs cleanly!")

        # Restore the module global so a later real server start is unaffected.
        api_main._pipeline = None

    print("\nALL 100% LOCAL PLATFORM TESTS PASSED!")


if __name__ == "__main__":
    run_all_tests()
