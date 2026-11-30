"""Extração de texto de currículos em PDF."""

from __future__ import annotations

import io

from pypdf import PdfReader
from pypdf.errors import PdfReadError


class PDFExtractionError(ValueError):
    """O arquivo não é um PDF válido ou não tem texto extraível."""


def extract_text_from_pdf(data: bytes, max_pages: int = 10) -> str:
    if not data.startswith(b"%PDF"):
        raise PDFExtractionError("O arquivo enviado não é um PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = reader.pages[:max_pages]
        text = "\n".join((page.extract_text() or "") for page in pages).strip()
    except (PdfReadError, ValueError, KeyError) as exc:
        raise PDFExtractionError("Não foi possível ler o PDF.") from exc

    if not text:
        # PDF escaneado (imagem) precisaria de OCR — fora do escopo desta versão.
        raise PDFExtractionError("O PDF não contém texto selecionável (talvez seja uma imagem escaneada).")
    return text
