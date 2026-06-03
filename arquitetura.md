# Smart Reviewer — arquitetura.md

Visão geral da arquitetura do sistema, módulos, contratos principais, fluxo de execução e como rodar o projeto.

## 1) Objetivo

O Smart Reviewer é um sistema de suporte a revisões sistemáticas de literatura. Ele permite importar referências bibliográficas, enriquecer metadados externamente, ranquear artigos por relevância com métodos multicritério, triar com LLM (local ou em nuvem) e exportar os resultados.

## 2) Estrutura do repositório

```text
Projeto Smart Reviewer/
├─ main.py               # API FastAPI, rotas e orquestração por sessão
├─ processor.py          # Parsers, deduplicação, scoring e exportação
├─ api_clients.py        # Provedores de LLM + APIs acadêmicas
├─ comparer.py           # Métricas de auditoria, PRISMA e comparação com Rayyan
├─ requirements.txt      # Dependências Python
├─ README.md             # Instruções de execução
├─ arquitetura.md        # Este documento
├─ templates/
│  └─ index.html         # Frontend (multipassos)
├─ static/
│  ├─ css/style.css
│  └─ js/app.js
├─ sessions/             # Backups JSON de sessões
└─ venv/                 # Ambiente virtual do projeto
```

## 3) Módulos e responsabilidades

### 3.1 main.py
Responsável por receber requisições HTTP, manter sessões e coordenar o fluxo.

Principais endpoints:
- `POST /api/upload` — recebe arquivos e chama `processor.load_files()`.
- `POST /api/ranking` — executa scoring com método ponderado ou TOPSIS.
- `POST /api/ranking/recalculate` — reaproveita a configuração da sessão para recalcular.
- `POST /api/screening` — triagem em batch por IA.
- `POST /api/screening-stream` — mesma triagem em SSE.
- `GET  /api/export/{format_type}` — exporta CSV/BibTeX/RIS/JSON/Excel/PRISMA.
- `POST /api/citations` — atualiza citações via Crossref em lote.
- `POST /api/semantic` — enriquecimento via Semantic Scholar.
- `POST /api/summary` — retorna estatísticas e dados PRISMA.
- `POST /api/compare` — compara decisões com um CSV exportado do Rayyan.
- `GET  /api/models` — lista modelos do Ollama.
- `POST /api/test-llm` — testa conexão com LLM.
- `POST /api/generate-keywords` — gera palavras-chave PICO via LLM.
- `POST /api/translate` — traduz textos usando LLM.
- `POST /api/search-literature` — busca em PubMed ou Semantic Scholar.

Dados em memória:
- `sessoes: dict[str, dict]`.
- Cada sessão guarda um `LiteratureProcessor`, config e prompt.

### 3.2 processor.py
Motor principal de parsing, deduplicação, scoring e exportação.

Principais responsabilidades:
- `identify_format` e `parse_content` detectam/formato e leem arquivos.
- Parsers implementados: RIS, BibTeX, CSV, PubMed XML e JSON genérico.
- Deduplicação por DOI e por similaridade de título.
- Scoring com dois métodos:
  - Soma ponderada normalizada.
  - TOPSIS.
- Exportações: CSV, BibTeX, RIS, JSON e Excel.

Classe principal:
- `LiteratureProcessor`

Principais funções auxiliares:
- `similaridade_titulo(t1, t2)`
- `normalizar_doi(doi)`
- `extrair_ano(texto)`

### 3.3 api_clients.py
Centraliza clientes de LLM e integrações com APIs acadêmicas.

Componentes principais:
- `OllamaClient` — integração com Ollama local.
- `OpenAIClient` — compatível com OpenAI, OpenRouter e endpoints compatíveis.
- `AnthropicClient` — integração com Anthropic Claude.
- `LLMFactory` — factory que seleciona o cliente por provider.
- `screen_article(...)` — função que envia prompt de triagem para a LLM e parseia a resposta.
- `batch_fetch_citations(...)` — atualiza citações com cache.
- `fetch_crossref_citations(...)`, `fetch_semantic_scholar(...)`, `search_pubmed(...)`, `search_semantic_scholar(...)`.

Funções de parsing de resposta:
- `extrair_resposta_ollama`
- `extrair_resposta_openai`
- `extrair_resposta_anthropic`
- `parse_llm_decision`

### 3.4 comparer.py
Ferramentas de auditoria e comparação de revisões.

Classe principal:
- `ReviewAuditor` — calcula:
  - Matriz de confusão
  - Kappa de Cohen
  - Métricas de classificação
  - Kappa de Fleiss
  - Geração de dados PRISMA
  - Importação e comparação com CSV do Rayyan
- `SensitivityAnalyzer` — análise de sensibilidade de pesos.

## 4) Fluxo principal

1. Usuário abre `/` e cria uma sessão.
2. Faz upload de arquivos em `POST /api/upload`.
3. Define termos PICO em `POST /api/ranking`.
4. Calcula ranking em `POST /api/ranking` ou recalcula sem reenviar dados.
5. Inicia triagem por IA em `POST /api/screening` ou streaming em `POST /api/screening-stream`.
6. Gera PRISMA e exporta os resultados.

## 5) Stack atual

- Backend: FastAPI + Uvicorn
- Frontend: HTML + Tailwind CDN + vanilla JS
- Dados: Pandas em memória por sessão
- IA local: Ollama
- IA em nuvem: OpenAI / OpenRouter / Anthropic

## 6) Como rodar o projeto

Usando o ambiente virtual existente:

```bash
./venv/bin/uvicorn main:app --reload --host 0.0.0.0 --port 5000
```

Se precisar reinstalar dependências:

```bash
./venv/bin/pip install -r requirements.txt
```

Acesse:
- Site: http://localhost:5000
- Docs: http://localhost:5000/docs

## 7) Próximos passos sugeridos para evolução

- Substituir sessões em memória por persistência real (arquivo ou banco).
- Tornar frontend um app npm real com build, ao invés de depender de CDN.
- Adicionar validações mais firmes nos schemas de entrada.
- Polir logs e monitoring para produção.
