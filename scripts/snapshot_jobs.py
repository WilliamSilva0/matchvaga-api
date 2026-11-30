"""Baixa as vagas abertas de um repositório do GitHub e salva um JSON (cópia de segurança).

Roda no GitHub Actions a cada 6 horas (.github/workflows/vagas.yml), autenticado com o
token automático do Actions. A API lê esse arquivo pelo raw.githubusercontent.com, que
não tem o limite de 60 requisições/hora da API do GitHub sem autenticação.

Uso:
    GITHUB_TOKEN=... python scripts/snapshot_jobs.py --repo backend-br/vagas --out vagas.json
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.request

FIELDS = ("number", "title", "html_url", "body", "created_at")


def fetch_open_issues(repo: str, token: str | None, pages: int = 2) -> list[dict]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "matchvaga-snapshot"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    issues: list[dict] = []
    for page in range(1, pages + 1):
        url = (
            f"https://api.github.com/repos/{repo}/issues"
            f"?state=open&sort=created&direction=desc&per_page=100&page={page}"
        )
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 (URL fixa do GitHub)
            batch = json.loads(response.read().decode("utf-8"))
        issues.extend(batch)
        if len(batch) < 100:
            break
    return issues


def slim(issue: dict) -> dict | None:
    """Mantém só o que a API usa, no mesmo formato da API do GitHub."""
    if "pull_request" in issue:
        return None
    data = {field: issue.get(field) for field in FIELDS}
    data["labels"] = [{"name": label["name"]} for label in issue.get("labels", [])]
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="backend-br/vagas")
    parser.add_argument("--out", default="vagas.json")
    args = parser.parse_args()

    issues = [s for s in map(slim, fetch_open_issues(args.repo, os.getenv("GITHUB_TOKEN"))) if s]
    with open(args.out, "w", encoding="utf-8") as file:
        json.dump(issues, file, ensure_ascii=False)
    print(f"{len(issues)} vagas abertas salvas em {args.out}")


if __name__ == "__main__":
    main()
