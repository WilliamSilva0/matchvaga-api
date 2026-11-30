# Arquitetura e decisões técnicas

## Camadas

```mermaid
flowchart TB
    subgraph HTTP["api/ — camada HTTP"]
        R[routes.py] --> SC[schemas.py<br/>validação Pydantic]
        R --> D[deps.py<br/>injeção de dependência + API key]
    end
    subgraph SV["services/ — regras de negócio"]
        AS[AnalysisService]
        PDF[pdf.py]
        RL[rate_limit.py]
        JOBS[jobs.py<br/>vagas do GitHub + cache]
    end
    subgraph CORE["core/ — motor de IA (Python puro)"]
        M[ResumeJobMatcher] --> SK[SkillExtractor]
        M --> JP[job_parser]
        M --> SIM[similarity]
        FB[FeedbackGenerator<br/>Rules ou LLM]
    end
    subgraph DB["db/ — persistência"]
        REPO[AnalysisRepository<br/>SQLite]
    end
    R --> AS
    R --> PDF
    D --> RL
    R --> JOBS
    JOBS --> M
    JOBS -.HTTPS + ETag.-> GH[(api.github.com<br/>backend-br/vagas)]
    CLI[cli.py] --> M
    AS --> M
    AS --> FB
    AS --> REPO
```

**Regra de dependência:** as setas só apontam "para dentro". O `core/` não importa nada de FastAPI nem de
banco. Por isso o motor pode ser testado sem servidor e reaproveitado em outro contexto (CLI, worker de fila).

## Decisões

| Decisão | Por quê | Alternativa considerada |
|---|---|---|
| Motor de NLP próprio em vez de só LLM | Determinístico, grátis, rápido (milissegundos) e explicável: dá para dizer *por que* a nota é 70. | Mandar tudo para um LLM: custo por requisição, latência e notas que variam a cada chamada. |
| Catálogo de habilidades + regex (NER por dicionário) | Precisão alta em termos técnicos e controle total dos casos difíceis (`C#`, `Node.js`, `MySQL`). | Modelo de NER treinado: exigiria dataset rotulado que não existe para vagas em português. |
| Similaridade do cosseno com TF sublinear | Captura o vocabulário em comum além das habilidades do catálogo, com custo zero. | Embeddings semânticos: melhores para sinônimos, mas adicionam ~500 MB de dependências. Estão no roadmap. |
| LLM via API compatível com OpenAI | Uma única integração funciona com OpenAI, Groq, OpenRouter e Ollama (local e gratuito). | SDK de um fornecedor específico: prende o projeto a um provedor. |
| Fallback automático do LLM | Se o provedor cair ou responder fora do formato, a API continua funcionando com o feedback por regras. | Retornar erro 502: pior experiência para o usuário. |
| Mascarar dados pessoais e não salvar o currículo | LGPD: um LLM não precisa do CPF do candidato para avaliar habilidades técnicas. | Salvar tudo "para depois": risco sem benefício. |
| `sqlite3` com SQL escrito à mão | Zero infraestrutura, e o SQL fica visível (com *placeholders* contra SQL injection). | ORM (SQLAlchemy): faz sentido quando o modelo de dados crescer. |
| Rate limiting próprio (janela deslizante) | Poucas linhas, sem dependência, com relógio injetável para testar sem `sleep`. | Biblioteca pronta (`slowapi`): ótima, mas esconde o algoritmo. Com vários servidores, o estado iria para o Redis. |
| Vagas de github.com/backend-br/vagas | Fonte pública e mantida pela comunidade, acessível por API oficial, com labels de nível e tecnologia. | Coletar vagas de LinkedIn/Indeed: proibido pelos termos de uso desses sites. |
| Cache de 30 min + ETag + fallback | Sem autenticação a API do GitHub permite 60 req/hora; respostas 304 não contam no limite; se o GitHub cair, a página continua funcionando. | Buscar a cada requisição: estouraria o limite em minutos. |
| Ordenar recomendações por afinidade (F1) | A compatibilidade mede só a cobertura da vaga (revocação) e favorece vagas curtas; o F1 também considera quanto do currículo a vaga aproveita (precisão). Problema encontrado testando com vagas reais. | Ordenar pela compatibilidade: uma vaga ".NET" com 2 habilidades citadas aparecia antes de uma vaga Python júnior que usava 9 habilidades do candidato. |
| CLI reaproveitando o motor | Prova que a regra de negócio é independente do HTTP: o mesmo código roda no terminal. | Duplicar lógica num script à parte. |
| Application factory (`create_app`) | Cada teste cria uma app isolada com seu próprio banco temporário. | App global única: testes compartilhariam estado. |

## Limitações conhecidas

- Sinônimos que não estão no catálogo não são reconhecidos (ex.: "servidor" não vira "back-end").
- Currículos em PDF escaneado (imagem) não têm texto extraível; seria preciso OCR.
- A fórmula da nota usa pesos definidos manualmente (0,80 / 0,20). Com dados reais de contratação seria
  possível calibrá-los estatisticamente.
- A nota mede **aderência textual**, não a qualidade do candidato. Ela serve para orientar o candidato e
  nunca deve ser usada como único critério de decisão de contratação.
