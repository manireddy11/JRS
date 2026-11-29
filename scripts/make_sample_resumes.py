"""Generate local sample PDF/DOCX resumes for manual UI/API verification.

Usage:
  python scripts/make_sample_resumes.py
Writes:
  data/samples/priya_resume.pdf
  data/samples/priya_resume.docx
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import docx  # noqa: E402

LINES = [
    "Priya Nair",
    "Senior Distributed Systems Engineer | Seattle, WA | US Citizen / Green Card",
    "9 years of experience building fault-tolerant backend platforms.",
    "Core Skills: Golang, Confluent Kafka, Protocol Buffers, K8s, Amazon Web Services, Terraform",
    "Experience:",
    "Senior Backend Engineer | CloudScale Labs (2021 - Present)",
    "- Architected multi-region Kafka pipelines and Go microservices handling 40k req/sec",
    "- Led Kubernetes operator management and Protocol Buffers schema governance",
    "Backend Engineer | DataFlow Systems (2017 - 2021)",
    "- Designed PostgreSQL sharding and Terraform modules for AWS clusters",
    "Education: B.S. Computer Science",
]


def _pdf_escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def make_pdf_bytes(lines: list[str]) -> bytes:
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


def make_docx_bytes(lines: list[str]) -> bytes:
    import io

    d = docx.Document()
    for line in lines:
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def main() -> None:
    out_dir = ROOT / "data" / "samples"
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = out_dir / "priya_resume.pdf"
    docx_path = out_dir / "priya_resume.docx"
    pdf_path.write_bytes(make_pdf_bytes(LINES))
    docx_path.write_bytes(make_docx_bytes(LINES))
    print(f"Wrote {pdf_path}")
    print(f"Wrote {docx_path}")


if __name__ == "__main__":
    main()
