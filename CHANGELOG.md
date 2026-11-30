# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e [SemVer](https://semver.org/lang/pt-BR/).

## [1.1.0] - 2026-11-30

### Adicionado
- Rate limiting por IP nas rotas de escrita (janela deslizante, implementação própria), com `429` e `Retry-After`.
- Endpoint `GET /api/v1/skills` com o catálogo de habilidades.
- Ferramenta de linha de comando: `python -m app.cli curriculo.pdf vaga.txt`.
- Blueprint do Render (`render.yaml`) e botão de deploy com um clique.

## [1.0.0] - 2026-11-30

### Adicionado
- Análise de compatibilidade currículo x vaga com nota explicável (0–100).
- Extração de 85 habilidades com tratamento de falsos positivos e habilidades implícitas.
- Leitura de seções da vaga (requisitos, diferenciais, benefícios) e nível de senioridade.
- Feedback por regras e por LLM (API compatível com OpenAI) com fallback automático.
- Mascaramento de dados pessoais (LGPD); o texto do currículo não é armazenado.
- Upload de currículo em PDF, histórico, estatísticas e autenticação opcional por API key.
- Testes, Docker e CI no GitHub Actions.
