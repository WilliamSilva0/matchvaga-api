# MatchVaga API

[![CI](https://github.com/WilliamSilva0/matchvaga-api/actions/workflows/ci.yml/badge.svg)](https://github.com/WilliamSilva0/matchvaga-api/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20|%203.12%20|%203.13-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)

**API de IA que analisa a compatibilidade entre um currículo e uma vaga de tecnologia e explica o resultado:**
quais habilidades batem, o que falta (obrigatório x diferencial) e o que o candidato pode fazer para melhorar.
Também **recomenda vagas reais abertas**, ordenadas pela compatibilidade com o currículo.

Construí este projeto enquanto procuro meu primeiro estágio: queria entender, na prática, como um
sistema de triagem lê um currículo e transformar isso em feedback útil para estudantes como eu.

| Vagas reais, ordenadas por afinidade | Análise de uma vaga, com o texto marcado |
|---|---|
| ![Vagas recomendadas](docs/img/demo-vagas.png) | ![Análise de uma vaga](docs/img/demo-analise.png) |

<!-- DEMO -->
> 🔗 **Demo online:** [https://matchvaga-api.onrender.com](https://matchvaga-api.onrender.com) · 📄 **Documentação interativa:** [https://matchvaga-api.onrender.com/docs](https://matchvaga-api.onrender.com/docs)
>
> ⏳ **Aviso:** o site está no plano gratuito do Render, que desliga o servidor depois de 15 minutos sem uso.
> Se ele estiver "dormindo", o primeiro acesso leva **de 50 a 70 segundos** para carregar. Depois disso, fica rápido.
>
> 🤖 O feedback escrito é gerado por IA ([Google Gemini](https://ai.google.dev)). Se a IA estiver indisponível,
> a API usa automaticamente o feedback por regras, e o site continua funcionando.
<!-- /DEMO -->

---

## ✨ Funcionalidades

- **Vagas reais recomendadas**: lê as vagas abertas de 9 comunidades brasileiras no GitHub ([backend-br](https://github.com/backend-br/vagas), soujava, phpdevbr, frontendbr, react-brasil, datascience-br e outras), filtra as do Brasil e ordena por **afinidade** (F1 entre o quanto da vaga o candidato cobre e o quanto do currículo a vaga aproveita), com filtros de nível e de trabalho remoto.
- **Candidatura em um clique**: cada vaga tem "Ver vaga" e "Candidatar-se", que leva direto ao formulário, site, e-mail ou WhatsApp indicado pela empresa no anúncio.
- **Nota de compatibilidade (0–100) explicável**: cada ponto da nota pode ser rastreado até uma habilidade ou termo.
- **Plano de estudos**: para cada habilidade que falta, links gratuitos e oficiais, horas estimadas e um mini-projeto para provar a habilidade no portfólio.
- **A vaga marcada**: a interface destaca no próprio texto da vaga o que o candidato já tem e o que falta, como um marca-texto.
- **Leitura inteligente da vaga**: separa *Requisitos*, *Diferenciais* e *Benefícios* (ex.: "curso de inglês" nos benefícios não vira requisito).
- **Extração de 108 habilidades** técnicas e comportamentais, tratando casos difíceis (`C#` ≠ `C`, `JavaScript` ≠ `Java`) e **habilidades implícitas** (quem sabe PostgreSQL sabe SQL; quem usa FastAPI sabe Python).
- **Upload de currículo em PDF**.
- **Feedback com LLM opcional** (OpenAI, Groq, Ollama local ou qualquer API compatível) com *fallback* automático para regras se o LLM falhar.
- **Privacidade por design (LGPD)**: e-mail, telefone e CPF são mascarados antes de qualquer envio externo, e o texto do currículo **não é armazenado**.
- **Histórico e estatísticas**: quais habilidades mais faltam nos currículos analisados.
- **Segurança**: autenticação opcional por API key e limite de requisições por IP (rate limiting com janela deslizante, implementado do zero).
- **Ferramenta de linha de comando**: o mesmo motor roda no terminal, sem servidor.
- **Qualidade**: 100+ testes automatizados, lint, Docker e CI no GitHub Actions.

## 🧠 Como a IA funciona

O motor foi escrito do zero, em Python puro, para que cada decisão seja explicável:

```mermaid
flowchart LR
    A[Currículo<br/>texto ou PDF] --> N[Normalização<br/>minúsculas, sem acento]
    B[Vaga] --> N
    N --> S[Extração de habilidades<br/>catálogo + regex]
    N --> P[Leitura da vaga<br/>requisitos x diferenciais]
    N --> T[Tokenização + stopwords<br/>+ stemming]
    T --> C[Similaridade do cosseno]
    S --> M[Cálculo da nota]
    P --> M
    C --> M
    M --> F{LLM configurado?}
    F -- sim --> L[Feedback por LLM<br/>com dados mascarados]
    F -- não / falhou --> R[Feedback por regras]
```

**Fórmula da nota:**

```
nota = 100 × (0,80 × cobertura_de_habilidades + 0,20 × similaridade_textual)
```

- **Cobertura de habilidades**: pesos 1,0 para requisitos obrigatórios e 0,5 para diferenciais.
- **Similaridade textual**: cosseno entre vetores *bag-of-words* com TF sublinear (`1 + log(tf)`), normalizado.

**Recomendação de vagas:** um workflow agendado do GitHub Actions (`.github/workflows/vagas.yml`) copia as vagas
abertas para o branch `dados` a cada 6 horas; a API lê essa cópia (com cache de 30 minutos e ETag) e, se ela
falhar, consulta a API do GitHub diretamente. Isso foi necessário porque servidores gratuitos compartilham IP e o
limite de 60 requisições/hora da API sem autenticação acabava. As labels de tecnologia viram requisitos e o
mesmo motor roda para cada vaga. A lista é ordenada por afinidade, a média harmônica (F1) entre a cobertura da
vaga (revocação) e o aproveitamento do currículo (precisão). Assim, uma vaga curta que cita só "SQL e C#" não
passa à frente de uma vaga Python detalhada que usa quase todo o perfil do candidato. Se o GitHub estiver fora
do ar, devolve a última lista boa, marcada como desatualizada.

Por que não usar só um LLM? Porque um motor determinístico é **grátis, rápido, testável e auditável**: o
mesmo currículo sempre recebe a mesma nota, e dá para explicar o porquê. O LLM entra onde ele é melhor:
escrever um feedback em linguagem natural. Mais detalhes em [docs/ARQUITETURA.md](docs/ARQUITETURA.md).

## 🚀 Como rodar

**Pré-requisito:** Python 3.11+

```bash
git clone https://github.com/WilliamSilva0/matchvaga-api.git
cd matchvaga-api

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

Acesse:
- **http://localhost:8000** → página de demonstração
- **http://localhost:8000/docs** → documentação interativa (Swagger)

**Pelo terminal (sem servidor):**

```bash
python -m app.cli examples/curriculo_exemplo.txt examples/vaga_estagio_backend.txt
python -m app.cli meu_curriculo.pdf vaga.txt --json
```

**Com Docker:**

```bash
docker compose up --build
```

### Ativando o feedback com LLM (opcional)

Copie `.env.example` para `.env` e preencha. Na demo online uso o [Google Gemini](https://aistudio.google.com/apikey),
que tem plano gratuito e API compatível com a da OpenAI (a chave sai no Google AI Studio):

```env
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_API_KEY=sua_chave_do_ai_studio
LLM_MODEL=gemini-flash-lite-latest
LLM_REASONING_EFFORT=low   # modelos que "pensam" respondem bem mais rápido assim
LLM_TIMEOUT_SECONDS=30
```

Qualquer API compatível funciona trocando essas variáveis, por exemplo a Groq
(`LLM_BASE_URL=https://api.groq.com/openai/v1`, `LLM_MODEL=llama-3.3-70b-versatile`).

No Render, a chave entra em **Environment** como `LLM_API_KEY` (o `render.yaml` já define a URL e o modelo).
O endpoint `/health` mostra `"llm_enabled": true` quando está tudo certo.

Para rodar sem internet e de graça, também funciona com o [Ollama](https://ollama.com) local:

```env
LLM_BASE_URL=http://localhost:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=llama3.2
```

## 📡 Endpoints

| Método | Rota | Descrição |
|---|---|---|
| `POST` | `/api/v1/analyses` | Analisa currículo (texto) x vaga |
| `POST` | `/api/v1/analyses/pdf` | Mesma análise com currículo em PDF |
| `POST` | `/api/v1/jobs/recommendations` | Vagas reais abertas, ordenadas pela compatibilidade |
| `POST` | `/api/v1/resumes/text` | Extrai o texto de um currículo em PDF |
| `GET` | `/api/v1/analyses` | Histórico (paginado com `limit` e `offset`) |
| `GET` | `/api/v1/analyses/{id}` | Busca uma análise |
| `POST` | `/api/v1/skills/extract` | Extrai habilidades de qualquer texto |
| `GET` | `/api/v1/skills` | Catálogo de habilidades reconhecidas |
| `GET` | `/api/v1/stats` | Nota média e habilidades que mais faltam |
| `GET` | `/health` | Status da API |

As rotas `POST` aceitam no máximo 30 requisições por minuto por IP (configurável); acima disso a API
responde `429 Too Many Requests` com o header `Retry-After`.

<details>
<summary><b>Exemplo de requisição e resposta</b></summary>

```bash
curl -X POST http://localhost:8000/api/v1/analyses \
  -H "Content-Type: application/json" \
  -d '{
    "resume_text": "Estudante de Ciência da Computação. Projetos em Python com FastAPI e SQLite, testes com pytest e Git. Inglês intermediário.",
    "job_description": "Estágio Back-end\nRequisitos:\n- Python e SQL\n- Git\nDiferenciais:\n- Docker\n- LLMs"
  }'
```

```json
{
  "id": "7d0c1f9e-...",
  "score": 67,
  "level": "media",
  "breakdown": { "skills_coverage": 0.75, "text_similarity": 0.183 },
  "job_seniority": "estagio",
  "matched_skills": [
    { "name": "SQL", "category": "Bancos de dados", "importance": "obrigatoria" },
    { "name": "Git", "category": "Cloud e DevOps", "importance": "obrigatoria" },
    { "name": "Python", "category": "Linguagens", "importance": "obrigatoria" }
  ],
  "missing_skills": [
    { "name": "Docker", "category": "Cloud e DevOps", "importance": "desejavel" },
    { "name": "LLMs", "category": "Dados e IA", "importance": "desejavel" }
  ],
  "feedback": {
    "source": "rules",
    "summary": "Compatibilidade média: você tem uma boa base, mas faltam alguns pontos importantes.",
    "recommendations": [
      "Diferenciais que podem te destacar: Docker, LLMs.",
      "Deixe claro ONDE você usou SQL, Git, Python (projeto, disciplina ou estágio) — recrutadores valorizam evidência, não só listas.",
      "..."
    ]
  }
}
```

*(resposta resumida: `id`, `created_at` e `extra_skills` omitidos)*
</details>

## 🗂️ Estrutura

```
app/
├── main.py              # application factory (create_app)
├── config.py            # configuração por variáveis de ambiente
├── api/                 # camada HTTP: rotas, schemas (Pydantic), dependências
├── cli.py               # ferramenta de linha de comando
├── services/            # análise, vagas reais (jobs.py), leitura de PDF e rate limiting
├── core/                # motor de IA, sem dependência de framework
│   ├── text.py          #   normalização, tokenização, mascaramento de dados pessoais
│   ├── skills.py        #   extração de habilidades
│   ├── job_parser.py    #   requisitos x diferenciais, nível da vaga
│   ├── similarity.py    #   similaridade do cosseno
│   ├── matcher.py       #   cálculo da nota
│   └── feedback.py      #   feedback por regras ou por LLM (Strategy)
├── db/repository.py     # persistência em SQLite (Repository)
├── data/skills.json     # catálogo de habilidades
└── static/index.html    # página de demonstração
tests/                   # testes com pytest (motor, banco, PDF e API)
```

## 🧪 Qualidade

```bash
pytest --cov      # testes + cobertura
ruff check .      # lint
```

O GitHub Actions roda lint, testes (Python 3.11, 3.12 e 3.13) e o build da imagem Docker a cada push.

## ☁️ Deploy gratuito (Render)

O repositório inclui um *blueprint* (`render.yaml`): basta clicar no botão abaixo, entrar com o GitHub e
confirmar. O Render constrói a imagem Docker, usa o plano gratuito e monitora a rota `/health`.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/WilliamSilva0/matchvaga-api)

> No plano gratuito o banco SQLite é apagado quando o serviço reinicia, o que é aceitável para uma demonstração.

## 🛣️ Próximos passos

- [x] Rate limiting por IP
- [x] Ferramenta de linha de comando
- [x] Deploy com um clique (Render Blueprint)
- [x] Recomendação de vagas reais (GitHub API com cache e ETag)
- [x] Interface com abas, envio de PDF e vaga marcada
- [ ] Embeddings semânticos (ex.: `sentence-transformers`) para entender sinônimos ("back-end" ≈ "servidor")
- [ ] PostgreSQL + migrations com Alembic
- [ ] Rate limiting distribuído com Redis (para rodar em vários servidores)
- [ ] OCR para currículos escaneados
- [ ] Ampliar o catálogo de habilidades com dados reais de vagas

Veja o histórico de versões em [CHANGELOG.md](CHANGELOG.md).

## 👤 Autor

**William de Sousa Silva**, estudante de Ciência da Computação (UNIPÊ), interessado em back-end e Inteligência Artificial.

[LinkedIn](https://www.linkedin.com/in/william-de-sousa-silva) · [GitHub](https://github.com/WilliamSilva0)

---

<sub>🇺🇸 **English summary:** MatchVaga is a FastAPI service that scores how well a resume matches a tech job
posting (0–100), explains matched and missing skills (required vs. nice-to-have) and gives actionable
feedback. It uses a from-scratch, explainable NLP engine (dictionary-based skill extraction + cosine
similarity), with optional LLM feedback through any OpenAI-compatible API, PII redaction before external
calls, per-IP rate limiting, a CLI, SQLite persistence, Docker, one-click Render deploy and CI. It also
recommends real open jobs from github.com/backend-br/vagas, ranked by match score.</sub>
