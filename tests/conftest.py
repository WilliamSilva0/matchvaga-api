from pathlib import Path

import pytest

from app.core.matcher import ResumeJobMatcher
from app.core.skills import default_extractor

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


@pytest.fixture(scope="session")
def extractor():
    return default_extractor()


@pytest.fixture(scope="session")
def matcher():
    return ResumeJobMatcher()


@pytest.fixture(scope="session")
def example_resume() -> str:
    return (EXAMPLES / "curriculo_exemplo.txt").read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def example_job() -> str:
    return (EXAMPLES / "vaga_estagio_backend.txt").read_text(encoding="utf-8")


def build_pdf(text: str) -> bytes:
    """Gera um PDF mínimo e válido com uma linha de texto (sem dependências)."""
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_start}\n%%EOF\n".encode()
    return bytes(out)
