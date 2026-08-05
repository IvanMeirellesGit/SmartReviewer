"""
api_clients.py — Provedores de IA e APIs Acadêmicas do Smart Reviewer

Suporta:
  - Ollama (local)
  - OpenAI / OpenAI-compatible
  - Anthropic Claude
  - OpenRouter (múltiplos modelos)
  - Google Gemini (via API key)
  - Crossref API (citações)
  - Semantic Scholar API (citações + influência)
  - PubMed E-Utilities
"""

import json
import re
import time
import asyncio
import subprocess
import os
import sys
import logging
from pathlib import Path
from typing import Optional

import httpx
from datetime import datetime

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────
# CONFIGURAÇÃO
# ──────────────────────────────────────────────

USER_AGENT = "SmartReviewer/2.0 (mailto:pesquisador@exemplo.com)"
ANO_CORRENTE = datetime.now().year
TIMEOUT_PADRAO = 60.0
TIMEOUT_LLM = 180.0
MAX_RETRIES = 3
RETRY_DELAY = 2.0


# ──────────────────────────────────────────────
# UTILITÁRIOS
# ──────────────────────────────────────────────

def extrair_resposta_ollama(raw_text: str) -> str:
    """Extrai resposta do formato Ollama (JSON ou texto)."""
    try:
        data = json.loads(raw_text)
        resposta = data.get('response', '')
        if isinstance(resposta, list):
            resposta = ''.join([chr(t) if isinstance(t, int) else str(t) for t in resposta])
        # Remove block thinking tokens
        resposta = re.sub(r'<\|?think\|?>.*?<\|?/\|?think\|?>', '', resposta, flags=re.DOTALL)
        resposta = re.sub(r'<\|im_start\|>.*?<\|im_end\|>', '', resposta, flags=re.DOTALL)
        return resposta.strip()
    except (json.JSONDecodeError, AttributeError):
        return str(raw_text).strip()


def extrair_resposta_openai(raw_text: str) -> str:
    """Extrai resposta do formato OpenAI Chat Completions."""
    try:
        data = json.loads(raw_text)
        return data['choices'][0]['message']['content'].strip()
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        try:
            data = json.loads(raw_text)
            if 'response' in data:
                return data['response'].strip()
        except (json.JSONDecodeError, KeyError):
            pass
        return str(raw_text).strip()


def extrair_resposta_anthropic(raw_text: str) -> str:
    """Extrai resposta do formato Anthropic Claude."""
    try:
        data = json.loads(raw_text)
        if 'content' in data:
            if isinstance(data['content'], list):
                texts = [c['text'] for c in data['content'] if c.get('type') == 'text']
                return '\n'.join(texts).strip()
            return data['content'].strip()
        return data.get('completion', str(raw_text)).strip()
    except (json.JSONDecodeError, KeyError, TypeError):
        return str(raw_text).strip()


def parse_llm_decision(texto: str) -> tuple[str, str]:
    """
    Extrai DECISÃO e MOTIVO da resposta da LLM.
    
    Formatos aceitos:
      DECISAO: INCLUIR / EXCLUIR / REVISAR
      MOTIVO: ...
    
    Retorna (decisao, motivo)
    """
    if not texto:
        return "ERRO", "Resposta vazia da LLM"
    
    # Tenta encontrar DECISAO:
    decisao = None
    dec_match = re.search(
        r'(?:DECIS[ÃA]O|DECISION|CLASSIFICAÇÃO|CLASSIFICACAO)\s*[:=-]?\s*(INCLUIR|EXCLUIR|REVISAR|INCLUDE|EXCLUDE|REVIEW)',
        texto, re.IGNORECASE
    )
    if dec_match:
        raw = dec_match.group(1).upper()
        mapping = {
            'INCLUIR': 'INCLUIR', 'INCLUDE': 'INCLUIR',
            'EXCLUIR': 'EXCLUIR', 'EXCLUDE': 'EXCLUIR',
            'REVISAR': 'REVISAR', 'REVIEW': 'REVISAR',
        }
        decisao = mapping.get(raw, 'REVISAR')
    else:
        # Fallback: busca palavras no texto
        texto_upper = texto.upper()
        if 'INCLUIR' in texto_upper or 'INCLUDE' in texto_upper:
            decisao = 'INCLUIR'
        elif 'EXCLUIR' in texto_upper or 'EXCLUDE' in texto_upper:
            decisao = 'EXCLUIR'
        else:
            decisao = 'REVISAR'
    
    # Extrai MOTIVO
    motivo = ''
    mot_match = re.search(
        r'(?:MOTIVO|MOTIVE|REASON|JUSTIFICATIVA|JUSTIFICATION)\s*[:=-]?\s*(.*?)$',
        texto, re.IGNORECASE | re.DOTALL
    )
    if mot_match:
        motivo = mot_match.group(1).strip()[:500]
    else:
        # Pega tudo após a decisão
        partes = re.split(
            r'(?:DECIS[ÃA]O|DECISION)\s*[:=-]?\s*(?:INCLUIR|EXCLUIR|REVISAR|INCLUDE|EXCLUDE|REVIEW)',
            texto, flags=re.IGNORECASE
        )
        if len(partes) > 1:
            motivo = partes[-1].strip()[:500]
            # Remove MOTIVO: label se houver
            motivo = re.sub(r'^(?:MOTIVO|MOTIVE|REASON)\s*[:=-]?\s*', '', motivo, flags=re.IGNORECASE)
        else:
            motivo = texto[:200].strip()
    
    return decisao, motivo


# ──────────────────────────────────────────────
# PROVEDORES DE IA
# ──────────────────────────────────────────────

class OllamaClient:
    """Cliente para Ollama (modelos locais)."""

    def __init__(self, base_url: str = "http://localhost:11434"):
        self.base_url = base_url.rstrip('/')

    async def list_models(self) -> list[dict]:
        """Lista modelos disponíveis no Ollama."""
        async with httpx.AsyncClient(timeout=TIMEOUT_PADRAO) as client:
            try:
                resp = await client.get(f"{self.base_url}/api/tags")
                if resp.status_code == 200:
                    data = resp.json()
                    return data.get('models', [])
                return []
            except Exception as e:
                return []

    async def generate(
        self,
        model: str,
        prompt: str,
        temperature: float = 0.1,
        max_tokens: int = 512,
        stream: bool = False
    ) -> str:
        """Gera texto com modelo Ollama."""
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": stream,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens
            }
        }
        
        for attempt in range(MAX_RETRIES):
            async with httpx.AsyncClient(timeout=TIMEOUT_LLM) as client:
                try:
                    resp = await client.post(
                        f"{self.base_url}/api/generate",
                        json=payload,
                        headers={"Content-Type": "application/json"}
                    )
                    if resp.status_code == 200:
                        return extrair_resposta_ollama(resp.text)
                    else:
                        error_msg = f"ERRO HTTP {resp.status_code}: {resp.text[:200]}"
                        if attempt < MAX_RETRIES - 1:
                            await asyncio.sleep(RETRY_DELAY)
                            continue
                        return error_msg
                except httpx.TimeoutException:
                    if attempt < MAX_RETRIES - 1:
                        await asyncio.sleep(RETRY_DELAY * 2)
                        continue
                    return f"ERRO: Timeout após {TIMEOUT_LLM}s"
                except Exception as e:
                    if attempt < MAX_RETRIES - 1:
                        await asyncio.sleep(RETRY_DELAY)
                        continue
                    return f"ERRO: {type(e).__name__} - {str(e)}"

    async def chat(
        self,
        model: str,
        messages: list[dict],
        temperature: float = 0.1,
        max_tokens: int = 512
    ) -> str:
        """Usa o endpoint de chat do Ollama."""
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens
            }
        }
        
        async with httpx.AsyncClient(timeout=TIMEOUT_LLM) as client:
            try:
                resp = await client.post(
                    f"{self.base_url}/api/chat",
                    json=payload,
                    headers={"Content-Type": "application/json"}
                )
                if resp.status_code == 200:
                    data = resp.json()
                    return data.get('message', {}).get('content', '')
                return f"ERRO HTTP {resp.status_code}"
            except Exception as e:
                return f"ERRO: {str(e)}"


class OpenAIClient:
    """Cliente para OpenAI e APIs compatíveis (OpenRouter, etc)."""

    def __init__(self, api_key: str, base_url: str = "https://api.openai.com/v1", auth_type: str = "bearer"):
        self.api_key = api_key
        self.base_url = base_url.rstrip('/')
        self.auth_type = auth_type  # "bearer" ou "basic"

    async def list_models(self) -> list[str]:
        """Lista modelos disponíveis."""
        async with httpx.AsyncClient(timeout=TIMEOUT_PADRAO) as client:
            try:
                resp = await client.get(
                    f"{self.base_url}/models",
                    headers={"Authorization": f"Basic {self.api_key}" if self.auth_type == "basic" else f"Bearer {self.api_key}"}
                )
                if resp.status_code == 200:
                    data = resp.json()
                    return [m['id'] for m in data.get('data', [])]
                return []
            except Exception:
                return []

    async def generate(
        self,
        model: str,
        prompt: str,
        temperature: float = 0.1,
        max_tokens: int = 512,
        system_prompt: Optional[str] = None
    ) -> str:
        """Gera texto via Chat Completions."""
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        
        for attempt in range(MAX_RETRIES):
            async with httpx.AsyncClient(timeout=TIMEOUT_LLM) as client:
                try:
                    resp = await client.post(
                        f"{self.base_url}/chat/completions",
                        json=payload,
                        headers={
                            "Authorization": f"Basic {self.api_key}" if self.auth_type == "basic" else f"Bearer {self.api_key}",
                            "Content-Type": "application/json"
                        }
                    )
                    if resp.status_code == 200:
                        return extrair_resposta_openai(resp.text)
                    else:
                        err = f"ERRO HTTP {resp.status_code}: {resp.text[:200]}"
                        if attempt < MAX_RETRIES - 1:
                            await asyncio.sleep(RETRY_DELAY)
                            continue
                        return err
                except httpx.TimeoutException:
                    if attempt < MAX_RETRIES - 1:
                        await asyncio.sleep(RETRY_DELAY * 2)
                        continue
                    return f"ERRO: Timeout após {TIMEOUT_LLM}s"
                except Exception as e:
                    if attempt < MAX_RETRIES - 1:
                        await asyncio.sleep(RETRY_DELAY)
                        continue
                    return f"ERRO: {type(e).__name__} - {str(e)}"


class AnthropicClient:
    """Cliente para Anthropic Claude."""

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://api.anthropic.com/v1"

    async def generate(
        self,
        model: str,
        prompt: str,
        temperature: float = 0.1,
        max_tokens: int = 512
    ) -> str:
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}]
        }
        
        async with httpx.AsyncClient(timeout=TIMEOUT_LLM) as client:
            try:
                resp = await client.post(
                    f"{self.base_url}/messages",
                    json=payload,
                    headers={
                        "x-api-key": self.api_key,
                        "anthropic-version": "2023-06-01",
                        "Content-Type": "application/json"
                    }
                )
                if resp.status_code == 200:
                    return extrair_resposta_anthropic(resp.text)
                return f"ERRO HTTP {resp.status_code}"
            except Exception as e:
                return f"ERRO: {str(e)}"



# ──────────────────────────────────────────────
# CLIENTE OPENCODE VIA CLI (subprocess)
# ──────────────────────────────────────────────

class OpenCodeCLIClient:
    """Cliente que usa o CLI do OpenCode diretamente, sem endpoint HTTP."""

    def __init__(self, model: str = "opencode/deepseek-v4-flash-free"):
        self.model = model
        # Localiza o binário do OpenCode
        self.cli_path = os.path.expanduser("~/.opencode/bin/opencode")
        if not os.path.exists(self.cli_path):
            self.cli_path = "opencode"  # fallback para PATH

    async def generate(
        self,
        model: str,
        prompt: str,
        temperature: float = 0.1,
        max_tokens: int = 512,
        system_prompt: Optional[str] = None
    ) -> str:
        """Gera texto chamando o CLI do OpenCode via subprocess."""
        model_name = model or self.model

        # Integra system_prompt ao prompt (CLI não tem flag --system-prompt)
        final_prompt = f"[SYSTEM]\n{system_prompt}\n\n[USER]\n{prompt}" if system_prompt else prompt

        # Log de parâmetros não suportados pelo CLI do OpenCode
        if temperature != 0.1:
            logger.warning("OpenCode CLI não suporta temperature; valor ignorado")

        cmd = [
            self.cli_path, "run",
            "--pure",           # sem plugins externos
            "--model", model_name,
        ]

        try:
            print(f"[OpenCode] Iniciando chamada CLI...", file=sys.stderr)
            print(f"[OpenCode] Comando: {' '.join(cmd)}", file=sys.stderr)

            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(input=final_prompt.encode('utf-8')),
                timeout=180.0
            )

            stdout_text = stdout_bytes.decode('utf-8', errors='replace')
            stderr_text = stderr_bytes.decode('utf-8', errors='replace')

            # Logging de diagnóstico no stderr (sempre disponível, independente de logger configurado)
            print(f"[OpenCode] returncode={proc.returncode}", file=sys.stderr)
            print(f"[OpenCode] stdout ({len(stdout_bytes)} bytes): {stdout_text[:500]}...", file=sys.stderr)
            print(f"[OpenCode] stderr ({len(stderr_bytes)} bytes): {stderr_text[:500]}...", file=sys.stderr)

            # Prioriza stdout limpo; só retorna stderr como erro se stdout estiver vazio
            cleaned_stdout = self._clean_cli_output(stdout_text)
            if cleaned_stdout.strip():
                return cleaned_stdout

            cleaned_stderr = self._clean_cli_output(stderr_text)
            if cleaned_stderr.strip():
                return f"ERRO: {cleaned_stderr}"

            return ""

        except asyncio.TimeoutError:
            return f"ERRO: Timeout após 180s"
        except FileNotFoundError:
            return f"ERRO: OpenCode CLI não encontrado em {self.cli_path}"
        except Exception as e:
            return f"ERRO: {type(e).__name__} - {str(e)}"

    def _clean_cli_output(self, output: str) -> str:
        """Limpa saída do CLI removendo logs de build, ANSI codes e linhas vazias externas."""
        build_log_pattern = re.compile(
            r'^\s*>\s*(?:build|Running|Module|Checking|Loading|Installing|Compiling|Starting|Finished|Error)\b'
            r'|^\s*>\s*\d+\s*%'
            r'|^\s*>\s*\d+%',
            re.IGNORECASE,
        )

        # Remove códigos ANSI da string inteira (podem estar espalhados no meio do texto)
        output = re.sub(r'\x1b\[[0-9;]*[a-zA-Z]', '', output)

        lines = output.split('\n')
        clean_lines = []
        for line in lines:
            # Pula linhas de build/status do OpenCode CLI (> palavra · ...)
            if build_log_pattern.search(line):
                continue
            clean_lines.append(line)

        # Remove linhas vazias do final apenas
        while clean_lines and not clean_lines[-1].strip():
            clean_lines.pop()
        # Remove linhas vazias do início apenas
        while clean_lines and not clean_lines[0].strip():
            clean_lines.pop(0)

        return '\n'.join(clean_lines)

    async def list_models(self) -> list[str]:
        """Lista modelos disponíveis no OpenCode."""
        return ["opencode/deepseek-v4-pro", "opencode/deepseek-v4-flash-free"]

# ──────────────────────────────────────────────
# CLIENTE DE LLM UNIFICADO (FACTORY)
# ──────────────────────────────────────────────

class LLMFactory:
    """
    Factory que retorna o cliente apropriado baseado na configuração.
    
    Exemplos de configuração:
      provider='ollama',    endpoint='http://localhost:11434',  model='llama3'
      provider='openai',    api_key='sk-...',                   model='gpt-4'
      provider='openrouter',api_key='sk-...',                   model='openai/gpt-4'
      provider='anthropic', api_key='sk-ant-...',               model='claude-sonnet-4'
      provider='custom',    endpoint='http://.../v1', api_key=..., model='...'
    """

    @staticmethod
    def create_client(provider: str, api_key: str = "", endpoint: str = ""):
        provider = provider.lower().strip()
        
        if provider == 'ollama':
            return OllamaClient(base_url=endpoint or "http://localhost:11434")
        elif provider in ('openai', 'custom'):
            base = endpoint if provider == 'custom' else "https://api.openai.com/v1"
            return OpenAIClient(api_key=api_key, base_url=base)
        elif provider == 'opencode':
            # Usa o CLI do OpenCode diretamente (sem endpoint/API key)
            return OpenCodeCLIClient()
        elif provider == 'openrouter':
            return OpenAIClient(
                api_key=api_key,
                base_url=endpoint or "https://openrouter.ai/api/v1"
            )
        elif provider == 'anthropic':
            return AnthropicClient(api_key=api_key)
        else:
            # Fallback: tenta como Ollama
            return OllamaClient(base_url=endpoint or "http://localhost:11434")

    @staticmethod
    async def query(
        provider: str,
        model: str,
        prompt: str,
        api_key: str = "",
        endpoint: str = "",
        temperature: float = 0.1,
        max_tokens: int = 512
    ) -> str:
        """Consulta qualquer LLM de forma unificada."""
        client = LLMFactory.create_client(provider, api_key, endpoint)
        return await client.generate(model, prompt, temperature, max_tokens)


# ──────────────────────────────────────────────
# APIS ACADÊMICAS
# ──────────────────────────────────────────────

async def fetch_crossref_citations(doi: str, email: str = "pesquisador@exemplo.com") -> int:
    """
    Busca número de citações no Crossref.
    Retorna 0 em caso de erro.
    """
    url = f"https://api.crossref.org/works/{doi}"
    headers = {"User-Agent": f"SmartReviewer/2.0 (mailto:{email})"}
    
    async with httpx.AsyncClient(timeout=TIMEOUT_PADRAO) as client:
        try:
            resp = await client.get(url, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                return int(data.get('message', {}).get('is-referenced-by-count', 0))
            return 0
        except Exception:
            return 0


async def fetch_crossref_metadata(doi: str, email: str = "pesquisador@exemplo.com") -> dict:
    """
    Busca metadados completos de um DOI no Crossref.
    """
    url = f"https://api.crossref.org/works/{doi}"
    headers = {"User-Agent": f"SmartReviewer/2.0 (mailto:{email})"}
    
    async with httpx.AsyncClient(timeout=TIMEOUT_PADRAO) as client:
        try:
            resp = await client.get(url, headers=headers)
            if resp.status_code == 200:
                return resp.json().get('message', {})
            return {}
        except Exception:
            return {}


async def fetch_semantic_scholar(doi: str) -> dict:
    """
    Busca dados no Semantic Scholar (citações, influência, embedding).
    """
    url = f"https://api.semanticscholar.org/v1/paper/DOI:{doi}"
    
    async with httpx.AsyncClient(timeout=TIMEOUT_PADRAO) as client:
        try:
            resp = await client.get(url)
            if resp.status_code == 200:
                data = resp.json()
                return {
                    'citations': data.get('numCitedBy', 0),
                    'influential_citations': data.get('numInfluentialCitations', 0),
                    'citation_velocity': data.get('citationVelocity', 0),
                    'embedding': data.get('embedding', {}).get('vector'),
                    'topics': [t.get('name', '') for t in data.get('topics', [])],
                }
            return {}
        except Exception:
            return {}


async def search_pubmed(query: str, max_results: int = 50) -> list[dict]:
    """
    Busca artigos no PubMed via E-Utilities.
    """
    # Step 1: Search
    search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    params = {
        'db': 'pubmed',
        'term': query,
        'retmax': max_results,
        'retmode': 'json'
    }
    
    async with httpx.AsyncClient(timeout=TIMEOUT_PADRAO) as client:
        try:
            resp = await client.get(search_url, params=params)
            if resp.status_code != 200:
                return []
            data = resp.json()
            ids = data.get('esearchresult', {}).get('idlist', [])
            if not ids:
                return []
            
            # Step 2: Fetch details
            fetch_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
            fetch_params = {
                'db': 'pubmed',
                'id': ','.join(ids),
                'retmode': 'xml',
                'rettype': 'abstract'
            }
            
            resp = await client.get(fetch_url, params=fetch_params)
            if resp.status_code != 200:
                return []
            
            # Parse XML
            from processor import PubMedXMLParser
            return PubMedXMLParser.parse(resp.text)
            
        except Exception:
            return []


async def search_semantic_scholar(query: str, limit: int = 20) -> list[dict]:
    """
    Busca artigos no Semantic Scholar.
    """
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params = {
        'query': query,
        'limit': min(limit, 100),
        'fields': 'title,authors,year,abstract,externalIds,citationCount,venue,publicationDate'
    }
    
    async with httpx.AsyncClient(timeout=TIMEOUT_PADRAO) as client:
        try:
            resp = await client.get(url, params=params)
            if resp.status_code == 200:
                data = resp.json()
                papers = []
                for p in data.get('data', []):
                    paper = {
                        'title': p.get('title', ''),
                        'author': ' and '.join(
                            [a.get('name', '') for a in p.get('authors', [])[:5]]
                        ),
                        'year': extrair_ano(p.get('publicationDate', '')),
                        'abstract': p.get('abstract', ''),
                        'DOI': (p.get('externalIds') or {}).get('DOI', ''),
                        'journal': p.get('venue', ''),
                        'Citacoes': p.get('citationCount', 0),
                        'fonte': 'Semantic Scholar'
                    }
                    if paper['title']:
                        papers.append(paper)
                return papers
            return []
        except Exception:
            return []


def extrair_ano(data_str: Optional[str]) -> int:
    """Extrai ano de string de data."""
    if not data_str:
        return ANO_CORRENTE
    from datetime import datetime
    try:
        return int(data_str[:4])
    except (ValueError, TypeError, IndexError):
        return ANO_CORRENTE


# Cache global para não bater repetidamente nas APIs
_citation_cache: dict[str, int] = {}
_crossref_cache: dict[str, dict] = {}


async def batch_fetch_citations(dois: list[str], email: str = "pesquisador@exemplo.com") -> dict[str, int]:
    """
    Busca citações em lote (com cache) de múltiplos DOIs.
    """
    results = {}
    to_fetch = []
    
    for doi in dois:
        doi_norm = doi.strip()
        if not doi_norm or doi_norm == 'N/A' or len(doi_norm) < 5:
            results[doi] = 0
        elif doi_norm in _citation_cache:
            results[doi] = _citation_cache[doi_norm]
        else:
            to_fetch.append(doi_norm)
    
    if to_fetch:
        # Busca em paralelo (máx 5 simultâneas)
        semaphore = asyncio.Semaphore(5)
        
        async def fetch_one(d):
            async with semaphore:
                cits = await fetch_crossref_citations(d, email)
                _citation_cache[d] = cits
                return d, cits
        
        tasks = [fetch_one(d) for d in to_fetch]
        batch_results = await asyncio.gather(*tasks, return_exceptions=True)
        
        for item in batch_results:
            if isinstance(item, tuple):
                doi_key, cits = item
                results[doi_key] = cits
    
    return results


# ──────────────────────────────────────────────
# PROMPT TEMPLATE PARA TRIAGEM
# ──────────────────────────────────────────────

PROMPT_TEMPLATE = """Atue como um revisor científico metodológico na seleção de artigos para uma Revisão Sistemática / Revisão Rápida.

OBJETIVO: Determinar se cada artigo deve ser INCLUÍDO, EXCLUÍDO, ou REVISADO com base nos critérios abaixo.

QUESTÃO DE PESQUISA:
"{question}"

TÍTULO: {titulo}
RESUMO: {resumo}

CRITÉRIOS DE INCLUSÃO (o artigo deve atender à maioria):
{inclusao}

CRITÉRIOS DE EXCLUSÃO (qualquer um é suficiente para excluir):
{exclusao}

ANALISE cuidadosamente:
1. O título e resumo são relevantes para a questão de pesquisa?
2. O artigo atende aos critérios de inclusão?
3. O artigo se enquadra em algum critério de exclusão?

Responda EXATAMENTE neste formato, sem texto adicional:
DECISAO: [INCLUIR ou EXCLUIR ou REVISAR]
MOTIVO: [justificativa curta e objetiva explicando sua decisão]"""


PROMPT_TEMPLATE_EN = """Act as a methodological scientific reviewer for article selection in a Systematic Review / Rapid Review.

OBJECTIVE: Determine whether each article should be INCLUDED, EXCLUDED, or REVIEWED based on the criteria below.

RESEARCH QUESTION:
"{question}"

TITLE: {titulo}
ABSTRACT: {resumo}

INCLUSION CRITERIA (article must meet most of these):
{inclusao}

EXCLUSION CRITERIA (any one is sufficient to exclude):
{exclusao}

CAREFULLY analyze:
1. Is the title and abstract relevant to the research question?
2. Does the article meet the inclusion criteria?
3. Does the article fall under any exclusion criterion?

Respond EXACTLY in this format, without additional text:
DECISION: [INCLUDE or EXCLUDE or REVIEW]
REASON: [brief, objective justification explaining your decision]"""


PROMPT_SIMPLIFICADO = """Analise este artigo acadêmico para uma revisão de literatura.

Título: {titulo}
Resumo: {resumo}

Critérios de Inclusão: {inclusao}
Critérios de Exclusão: {exclusao}

Classifique como INCLUIR (relevante), EXCLUIR (não relevante) ou REVISAR (dúvida).
Justifique brevemente.

Formato:
DECISAO: [INCLUIR/EXCLUIR/REVISAR]
MOTIVO: [justificativa]"""


async def screen_article(
    titulo: str,
    resumo: str,
    question: str,
    criterios_inclusao: list[str],
    criterios_exclusao: list[str],
    llm_client,
    model: str,
    provider: str,
    prompt_template: str = "completo",
    language: str = "pt-br",
    temperature: float = 0.1
) -> tuple[str, str]:
    """
    Realiza a triagem de UM artigo usando a LLM configurada.
    
    Returns:
        (decisao, motivo)
    """
    # Monta prompt
    if prompt_template == "simplificado":
        template = PROMPT_SIMPLIFICADO
    elif language == "en":
        template = PROMPT_TEMPLATE_EN
    else:
        template = PROMPT_TEMPLATE
    
    inc_text = '\n'.join([f"{i+1}. {c}" for i, c in enumerate(criterios_inclusao)]) if criterios_inclusao else "Nenhum critério de inclusão definido."
    exc_text = '\n'.join([f"{i+1}. {c}" for i, c in enumerate(criterios_exclusao)]) if criterios_exclusao else "Nenhum critério de exclusão definido."
    
    prompt = template.format(
        question=question or "Não definida",
        titulo=titulo or "Sem título",
        resumo=resumo or "Sem resumo disponível",
        inclusao=inc_text,
        exclusao=exc_text
    )
    
    # Chama LLM
    response = await llm_client.generate(model, prompt, temperature=temperature)
    
    # Parseia decisão
    decisao, motivo = parse_llm_decision(response)
    
    return decisao, motivo, prompt