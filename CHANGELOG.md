# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e [SemVer](https://semver.org/lang/pt-BR/).

## [1.4.0] - 2026-11-30

### Adicionado
- Botões "Ver vaga" e "Candidatar-se" em cada vaga recomendada. O link de candidatura (site, formulário,
  e-mail ou WhatsApp) é extraído da seção "Como se candidatar" do anúncio; a API devolve `apply_url` e
  `apply_kind`.

### Alterado
- Demo online usa o Google Gemini (`gemini-flash-lite-latest`, plano gratuito) para o feedback com IA, no lugar da Groq.
- `LLM_REASONING_EFFORT` (opcional) para modelos que "pensam" responderem rápido; nova tentativa automática
  quando o LLM responde 429 ou 5xx (serviço sobrecarregado), antes de cair no feedback por regras.

## [1.3.0] - 2026-11-30

### Adicionado
- Plano de estudos na análise: para cada habilidade que falta, links gratuitos e oficiais, horas estimadas e um
  mini-projeto para o portfólio (`app/data/learning.json`).
- Vagas de mais 8 comunidades brasileiras no GitHub (soujava, phpdevbr, frontendbr, react-brasil, datascience-br,
  qa-brasil, androiddevbr, CocoaHeadsBrasil), com a comunidade de origem em cada vaga.
- Filtro "Só vagas no Brasil", marcado por padrão.
- Catálogo ampliado de 85 para 108 habilidades: mobile (Android, iOS, Flutter, React Native), QA (Cypress,
  Selenium, Playwright, testes de API), dados (Airflow, dbt, Databricks, Tableau) e observabilidade.
- Feedback com IA na demo online: Groq (Llama 3.3 70B) configurada no `render.yaml`; requisições com User-Agent
  próprio, porque a Groq recusa o padrão do urllib.
- README: aviso de que o site leva de 50 a 70 segundos para acordar no plano gratuito.
- Correção: termos sobrepostos contam uma vez só ("React Native" não conta também como "React").

## [1.2.0] - 2026-11-30

### Adicionado
- Recomendação de vagas reais (`POST /api/v1/jobs/recommendations`) a partir de github.com/backend-br/vagas,
  com filtros de nível e remoto, cache de 30 minutos, requisições condicionais (ETag) e fallback para o cache.
- Cópia das vagas atualizada a cada 6 h pelo GitHub Actions (branch `dados`), usada antes da API do GitHub,
  depois que o limite de requisições sem autenticação esgotou no servidor de produção.
- Ordenação por afinidade (F1 entre cobertura da vaga e aproveitamento do currículo), depois de testes com
  vagas reais mostrarem que ordenar só pela compatibilidade favorecia vagas curtas.
- Marcações das habilidades no texto da vaga (`job_highlights`), ignorando seções como "Benefícios".
- Extração de texto de PDF (`POST /api/v1/resumes/text`).
- Nova interface: currículo compartilhado, abas "Comparar com uma vaga" e "Vagas para mim", envio de PDF e vaga marcada.

### Alterado
- A leitura das seções da vaga fica em cache por texto, para analisar muitas vagas rapidamente.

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
