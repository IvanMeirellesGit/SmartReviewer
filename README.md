# Smart Reviewer

Sistema inteligente de ranqueamento e triagem para revisões sistemáticas de literatura acadêmica.

## 📋 Visão Geral

O Smart Reviewer é uma aplicação web que auxilia pesquisadores no processo de revisão sistemática, oferecendo:

- **Importação de referências** de múltiplos formatos (RIS, BibTeX, CSV, PubMed XML)
- **Ranqueamento inteligente** baseado em termos PICO e métricas bibliométricas
- **Triagem automatizada** com IA (OpenAI, Anthropic, OpenRouter, Ollama local)
- **Busca de citações** via Crossref e Semantic Scholar
- **Exportação de dados** em múltiplos formatos (CSV, BibTeX, RIS, Excel)
- **Comparação com Rayyan** para validação de decisões

## 🔧 Pré-requisitos

### Obrigatórios
- **Python 3.10+** (verificar com `python3 --version`)
- **pip** (gerenciador de pacotes Python)
- **Conexão com internet** (frontend usa Tailwind CSS via CDN)

### Opcionais
- **Ollama** (para triagem com IA local, sem necessidade de chave de API)
  - Instalação: https://ollama.com/download
  - Após instalar, baixe um modelo: `ollama pull llama3`

## 🚀 Instalação do Zero

### 1. Clonar o repositório

```bash
git clone https://github.com/seu-usuario/smart-reviewer.git
cd smart-reviewer
```

### 2. Criar ambiente virtual

```bash
python3 -m venv venv
```

### 3. Ativar ambiente virtual

**Linux/macOS:**
```bash
source venv/bin/activate
```

**Windows:**
```bash
venv\Scripts\activate
```

### 4. Instalar dependências

```bash
pip install -r requirements.txt
```

### 5. Configurar chaves de API (opcional)

Se quiser usar chaves do servidor (em vez de digitar na interface):

```bash
cp .env.example .env
nano .env  # ou seu editor preferido
```

Edite as variáveis conforme o provedor que deseja usar (veja seção "Configuração de Provedores" abaixo).

### 6. Iniciar o servidor

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 5000
```

**Alternativa** (se o comando acima falhar):
```bash
./venv/bin/python -m uvicorn main:app --reload --host 0.0.0.0 --port 5000
```

### 7. Acessar a aplicação

- **Interface web:** http://localhost:5000
- **Documentação da API:** http://localhost:5000/docs

## 🤖 Configuração de Provedores de IA

O Smart Reviewer suporta múltiplos provedores de IA para triagem automatizada. Você pode configurar a chave de duas formas:

1. **Na interface** (recomendado para uso individual): digite a chave no campo "API Key" ao configurar a IA
2. **Via .env** (recomendado para uso no servidor): configure as variáveis de ambiente

### OpenAI (GPT-4, GPT-3.5)

**Onde obter a chave:** https://platform.openai.com/api-keys

**Na interface:**
- Provider: `OpenAI`
- Model: `gpt-4`, `gpt-4-turbo`, `gpt-3.5-turbo`, etc.
- API Key: cole sua chave `sk-...`

**Via .env:**
```bash
OPENAI_API_KEY=sk-your-actual-key-here
```

### OpenRouter (múltiplos modelos)

**Onde obter a chave:** https://openrouter.ai/keys

**Na interface:**
- Provider: `OpenRouter`
- Model: `openai/gpt-4`, `anthropic/claude-3-opus`, etc.
- API Key: cole sua chave `sk-or-...`

**Via .env:**
```bash
OPENROUTER_API_KEY=sk-or-your-actual-key-here
```

### Anthropic (Claude)

**Onde obter a chave:** https://console.anthropic.com/settings/keys

**Na interface:**
- Provider: `Anthropic`
- Model: `claude-3-opus-20240229`, `claude-3-sonnet-20240229`, etc.
- API Key: cole sua chave `sk-ant-...`

**Via .env:**
```bash
ANTHROPIC_API_KEY=sk-ant-your-actual-key-here
```

### Ollama (local, sem chave)

**Pré-requisito:** Ollama instalado e rodando (https://ollama.com/download)

**Na interface:**
- Provider: `Ollama`
- Model: `llama3`, `mistral`, `phi3`, etc. (modelos baixados localmente)
- API Key: deixe vazio
- Endpoint: `http://localhost:11434` (padrão)

**Via .env:** (não precisa de chave)
```bash
# OLLAMA_ENDPOINT=http://localhost:11434  # opcional, já é o padrão
```

### Custom Endpoint (API compatível com OpenAI)

Use para endpoints self-hosted (vLLM, LM Studio, etc.) ou provedores compatíveis.

**Na interface:**
- Provider: `Custom`
- Model: nome do modelo disponível no seu endpoint
- API Key: sua chave (se necessária)
- Endpoint: URL completa do endpoint (ex: `http://localhost:8000/v1`)

**Via .env:**
```bash
CUSTOM_API_KEY=your-custom-key-here
CUSTOM_ENDPOINT=https://your-custom-endpoint.com/v1
```

## 📖 Guia de Uso

### Fluxo Principal

1. **Importar referências** (Passo 1)
   - Faça upload de arquivos RIS, BibTeX, CSV ou XML
   - O sistema detecta automaticamente o formato

2. **Definir critérios PICO** (Passo 2)
   - População: quem/qual sistema está sendo estudado
   - Intervenção: qual técnica/método está sendo aplicado
   - Desfecho: qual resultado está sendo medido
   - Comparador: com o que está sendo comparado
   - Exclusão: termos que indicam exclusão

3. **Configurar IA** (Passo 3)
   - Selecione o provedor (OpenAI, Anthropic, OpenRouter, Ollama, Custom)
   - Informe o modelo e a chave de API (se necessário)
   - Teste a conexão com o botão "Testar Conexão"

4. **Executar triagem** (Passo 4)
   - Clique em "Executar Triagem por IA"
   - O sistema analisa cada artigo e classifica como INCLUIR, EXCLUIR ou REVISAR
   - Acompanhe o progresso em tempo real

5. **Visualizar ranking** (Passo 5)
   - Os artigos são ranqueados com base nos critérios PICO
   - Visualize scores, termos encontrados e decisões da IA
   - Filtre e ordene conforme necessário

6. **Exportar resultados** (Passo 6)
   - Exporte em CSV, BibTeX, RIS, Excel ou JSON
   - Gere diagrama PRISMA para documentação

### Funcionalidades Adicionais

- **Buscar citações:** Enriquece os dados com contagem de citações do Crossref
- **Semantic Scholar:** Busca métricas adicionais (citações influentes, velocidade de citação)
- **Comparar com Rayyan:** Valida decisões do Smart Reviewer contra exportação do Rayyan

## 🔒 Segurança

### Boas Práticas

1. **NUNCA commite o arquivo `.env`**
   - O `.gitignore` já bloqueia automaticamente
   - Se você acidentalmente commitar um `.env`, remova-o imediatamente e rotate as chaves

2. **Uso local/laboratório**
   - Esta aplicação foi projetada para uso local ou em redes confiáveis
   - O CORS está configurado como aberto (`allow_origins=["*"]`) para desenvolvimento
   - Para uso em produção, restrinja o CORS e adicione autenticação

3. **Chaves de API**
   - Prefira digitar a chave na interface (BYOK - Bring Your Own Key)
   - Se usar `.env`, mantenha-o em diretórios seguros (não sincronize com Dropbox, Google Drive, etc.)
   - Rotate as chaves periodicamente

4. **Dados de pesquisa**
   - Os dados carregados são mantidos em memória (sessão)
   - Sessões são salvas em `sessions/` (ignorado pelo git)
   - Limpe sessões antigas periodicamente

### Avisos

- ⚠️ **Não exponha o servidor na internet pública** sem autenticação adequada
- ⚠️ **Não compartilhe seu `.env`** com ninguém
- ⚠️ **Revogue chaves comprometidas** imediatamente no painel do provedor

## 📁 Estrutura do Projeto

```
smart-reviewer/
├── main.py                 # Backend FastAPI (rotas, sessões, configuração)
├── api_clients.py          # Clientes LLM (OpenAI, Anthropic, Ollama, etc.) e APIs acadêmicas
├── processor.py            # Processamento de referências (parsing, normalização, ranking)
├── comparer.py             # Comparação com Rayyan e geração de diagrama PRISMA
├── requirements.txt        # Dependências Python
├── .env.example            # Modelo de variáveis de ambiente (COMMITAR)
├── .gitignore              # Ignora .env, sessões, caches (COMMITAR)
├── README.md               # Esta documentação (COMMITAR)
├── templates/
│   └── index.html          # Interface web (SPA)
└── static/
    └── js/
        └── app.js          # Lógica do frontend
```

### Módulos Principais

- **`main.py`**: Backend FastAPI que serve a interface, gerencia sessões e coordena as operações. Contém as rotas da API e a função `resolve_api_key()` para fallback de chaves.

- **`api_clients.py`**: Factory de clientes LLM (`LLMFactory`) e integrações com APIs acadêmicas (Crossref, Semantic Scholar, PubMed). Suporta OpenAI, Anthropic, OpenRouter, Ollama e endpoints custom.

- **`processor.py`**: Processador de referências bibliográficas. Faz parsing de múltiplos formatos, normaliza dados, calcula scores de ranqueamento e gerencia o DataFrame principal.

- **`comparer.py`**: Módulo de comparação com Rayyan. Valida decisões do Smart Reviewer contra exportações do Rayyan e gera diagramas PRISMA.

## ❓ FAQ

**P: Posso usar sem chave de API?**
R: Sim! Use Ollama local (gratuito) ou digite sua chave na interface a cada sessão.

**P: O .env é obrigatório?**
R: Não. Você pode digitar a chave diretamente na interface. O .env é apenas uma conveniência para quem quer configurar o servidor.

**P: Qual provedor de IA recomendado?**
R: Depende do seu caso:
- **Custo-benefício:** OpenRouter (acesso a múltiplos modelos)
- **Qualidade:** OpenAI GPT-4 ou Anthropic Claude 3 Opus
- **Privacidade/offline:** Ollama local

**P: Posso usar outro modelo além dos listados?**
R: Sim! Use o provider "Custom" com qualquer endpoint compatível com OpenAI API.

**P: Os dados são enviados para terceiros?**
R: Apenas para o provedor de IA que você escolher (OpenAI, Anthropic, etc.) e APIs acadêmicas (Crossref, Semantic Scholar). Nenhum dado é enviado para nossos servidores.

**P: Como parar o servidor?**
R: Pressione `Ctrl+C` no terminal onde o servidor está rodando.

## 🛠️ Dependências Principais

- **FastAPI** - Framework web assíncrono
- **Uvicorn** - Servidor ASGI
- **Pandas** - Manipulação de dados
- **NumPy** - Cálculos numéricos
- **httpx** - Cliente HTTP assíncrono
- **python-dotenv** - Carregamento de variáveis de ambiente
- **OpenPyXL** - Exportação para Excel
- **python-multipart** - Upload de arquivos

## 📝 Licença

Este projeto foi desenvolvido para uso acadêmico e de pesquisa.

## 🤝 Contribuindo

Contribuições são bem-vindas! Para contribuir:

1. Fork o repositório
2. Crie uma branch para sua feature (`git checkout -b feature/nova-feature`)
3. Commit suas mudanças (`git commit -m 'Adiciona nova feature'`)
4. Push para a branch (`git push origin feature/nova-feature`)
5. Abra um Pull Request

## 📧 Contato

Para dúvidas, sugestões ou problemas, abra uma issue no GitHub.

---

**Desenvolvido para auxiliar pesquisadores no processo de revisão sistemática.**
