"""Interface de linha de comando: analisa currículo x vaga direto no terminal.

Uso:
    python -m app.cli examples/curriculo_exemplo.txt examples/vaga_estagio_backend.txt
    python -m app.cli meu_curriculo.pdf vaga.txt --json

Reaproveita exatamente o mesmo motor da API — é a vantagem de manter a regra de
negócio fora da camada HTTP.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.config import Settings
from app.core.matcher import ResumeJobMatcher
from app.services.analysis import build_feedback_generator
from app.services.pdf import PDFExtractionError, extract_text_from_pdf

_COLORS = {"alta": "\033[32m", "media": "\033[33m", "baixa": "\033[31m"}
_BOLD, _DIM, _RESET = "\033[1m", "\033[2m", "\033[0m"
_LEVEL_LABEL = {"alta": "ALTA", "media": "MÉDIA", "baixa": "BAIXA"}
_SENIORITY_LABEL = {"estagio": "estágio", "junior": "júnior", "senior": "sênior"}


def read_document(path: Path) -> str:
    """Lê .txt/.md ou .pdf."""
    if not path.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {path}")
    if path.suffix.lower() == ".pdf":
        return extract_text_from_pdf(path.read_bytes())
    return path.read_text(encoding="utf-8")


def run_analysis(resume_text: str, job_text: str, settings: Settings | None = None) -> dict:
    settings = settings or Settings.from_env()
    result = ResumeJobMatcher().match(resume_text, job_text)
    feedback = build_feedback_generator(settings).generate(result, resume_text, job_text)
    return {**result.to_dict(), "feedback": feedback.to_dict()}


def format_report(data: dict, color: bool = True) -> str:
    def paint(text: str, code: str) -> str:
        return f"{code}{text}{_RESET}" if color else text

    level = data["level"]
    bar_size = 30
    filled = round(data["score"] / 100 * bar_size)
    bar = "█" * filled + "░" * (bar_size - filled)

    lines = [
        "",
        paint("  MatchVaga — análise de compatibilidade", _BOLD),
        "",
        f"  Nota: {paint(str(data['score']), _COLORS[level] + _BOLD)}/100  "
        f"{paint(bar, _COLORS[level])}  compatibilidade {_LEVEL_LABEL[level]}",
    ]
    breakdown = data["breakdown"]
    details = []
    if breakdown["skills_coverage"] is not None:
        details.append(f"habilidades {breakdown['skills_coverage']:.0%}")
    details.append(f"similaridade {breakdown['text_similarity']:.0%}")
    if data["job_seniority"]:
        seniority = data["job_seniority"]
        details.append(f"nível da vaga: {_SENIORITY_LABEL.get(seniority, seniority)}")
    lines.append(paint("  " + " · ".join(details), _DIM))

    def section(title: str, items: list[str]) -> None:
        lines.extend(["", paint(f"  {title}", _BOLD)])
        if items:
            lines.extend(f"    {item}" for item in items)
        else:
            lines.append("    —")

    section("✔ Você já tem", [s["name"] for s in data["matched_skills"]])
    section(
        "✘ O que falta",
        [
            f"{s['name']} ({'obrigatório' if s['importance'] == 'obrigatoria' else 'diferencial'})"
            for s in data["missing_skills"]
        ],
    )
    section("➜ Recomendações", [f"• {r}" for r in data["feedback"]["recommendations"]])
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="Analisa a compatibilidade entre um currículo e uma vaga (arquivos .txt, .md ou .pdf).",
    )
    parser.add_argument("curriculo", type=Path, help="arquivo do currículo")
    parser.add_argument("vaga", type=Path, help="arquivo com a descrição da vaga")
    parser.add_argument("--json", action="store_true", help="imprime o resultado em JSON")
    args = parser.parse_args(argv)

    try:
        data = run_analysis(read_document(args.curriculo), read_document(args.vaga))
    except (FileNotFoundError, PDFExtractionError, UnicodeDecodeError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(format_report(data, color=sys.stdout.isatty()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
