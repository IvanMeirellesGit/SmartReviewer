"""
main.py — Smart Reviewer: Backend FastAPI

Execução:
  ./venv/bin/uvicorn main:app --reload --host 0.0.0.0 --port 5000

Endpoints principais:
  POST /api/upload        - Upload de arquivos (RIS, BibTeX, CSV, PubMed XML)
  POST /api/ranking       - Executa ranking/scoring
  POST /api/screening     - Executa triagem por IA
  GET  /api/export/{fmt}  - Exporta dados (csv, bibtex, ris, excel)
  POST /api/citations     - Busca citações em lote via Crossref
  POST /api/semantic      - Busca dados no Semantic Scholar
  POST /api/summary       - Estatísticas resumidas
  POST /api/compare       - Comparação com Rayyan
  GET  /api/models        - Lista modelos Ollama disponíveis
  POST /api/test-llm      - Testa conexão com LLM
"""

import os
import io
import json
import uuid
import asyncio
import re
from pathlib import Path
from typing import Optional
from datetime import datetime

from dotenv import load_dotenv

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import (
    HTMLResponse, PlainTextResponse, StreamingResponse, JSONResponse
)
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
import pandas as pd

# Módulos do Smart Reviewer
from processor import LiteratureProcessor
from api_clients import (
    LLMFactory, OllamaClient,
    fetch_crossref_citations, fetch_crossref_metadata,
    fetch_semantic_scholar, batch_fetch_citations,
    search_pubmed, search_semantic_scholar,
    screen_article, parse_llm_decision,
    PROMPT_TEMPLATE
)
from comparer import ReviewAuditor

# Carrega variáveis de ambiente do .env (se existir)
load_dotenv()

# ──────────────────────────────────────────────
# CONFIGURAÇÃO
# ──────────────────────────────────────────────

DIR_ATUAL = Path(__file__).parent
DIR_TEMPLATES = DIR_ATUAL / "templates"
DIR_STATIC = DIR_ATUAL / "static"
DIR_SESSIONS = DIR_ATUAL / "sessions"
DIR_SESSIONS.mkdir(exist_ok=True)

# Sessões em memória (substituir por Redis/DB em produção)
sessoes: dict[str, dict] = {}

# Instância do FastAPI
app = FastAPI(
    title="Smart Reviewer",
    description="Sistema de Ranqueamento e Triagem Inteligente para Revisões Sistemáticas",
    version="2.0.0"
)

# CORS (permite desenvolvimento local)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ──────────────────────────────────────────────
# ASSETS ESTÁTICOS
# ──────────────────────────────────────────────

if DIR_STATIC.exists():
    app.mount("/static", StaticFiles(directory=str(DIR_STATIC)), name="static")

# ──────────────────────────────────────────────
# FUNÇÕES AUXILIARES
# ──────────────────────────────────────────────

def get_or_create_session(session_id: Optional[str] = None) -> tuple[str, dict]:
    """Obtém ou cria uma sessão."""
    if not session_id or session_id not in sessoes:
        session_id = str(uuid.uuid4())[:12]
        sessoes[session_id] = {
            'processor': LiteratureProcessor(),
            'created_at': datetime.now().isoformat(),
            'config': {},
            'prompt': PROMPT_TEMPLATE,
        }
    return session_id, sessoes[session_id]


def save_session(session_id: str):
    """Salva sessão em disco (backup)."""
    if session_id not in sessoes:
        return
    
    session = sessoes[session_id]
    path = DIR_SESSIONS / f"{session_id}.json"
    
    try:
        # Salva configuração e referências (não o DataFrame completo)
        data = {
            'session_id': session_id,
            'created_at': session['created_at'],
            'config': session.get('config', {}),
            'prompt': session.get('prompt', ''),
            'df_preview': session['processor'].df.head(100).to_dict(orient='records') if not session['processor'].df.empty else [],
            'records_count': len(session['processor'].records),
        }
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    except Exception as e:
        pass  # Falha ao salvar não é crítica


def resolve_api_key(provider: str, api_key: str, endpoint: str = "") -> tuple[str, str]:
    """
    Resolve a chave de API: prioridade para a chave do usuário (BYOK),
    fallback para a chave do servidor via variável de ambiente.
    
    Returns:
        (api_key_resolvida, endpoint_resolvido)
    """
    # Se o usuário forneceu chave, usa ela (prioridade BYOK)
    if api_key and api_key.strip():
        return api_key.strip(), endpoint
    
    # Fallback: busca chave do servidor no ambiente
    provider_lower = provider.lower().strip()
    env_key = None
    
    if provider_lower == 'openai':
        env_key = os.environ.get('OPENAI_API_KEY', '')
    elif provider_lower == 'openrouter':
        env_key = os.environ.get('OPENROUTER_API_KEY', '')
    elif provider_lower == 'anthropic':
        env_key = os.environ.get('ANTHROPIC_API_KEY', '')
    elif provider_lower == 'custom':
        env_key = os.environ.get('CUSTOM_API_KEY', '')
        # Se tem endpoint custom no ambiente, usa também
        if not endpoint:
            endpoint = os.environ.get('CUSTOM_ENDPOINT', '')
    # ollama e opencode não precisam de chave
    
    return env_key or '', endpoint


# ──────────────────────────────────────────────
# ROTAS DA API
# ──────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index():
    """Serve a página principal."""
    index_path = DIR_TEMPLATES / "index.html"
    if index_path.exists():
        return HTMLResponse(index_path.read_text(encoding='utf-8'))
    return HTMLResponse("<h1>Smart Reviewer</h1><p>Template não encontrado.</p>")


@app.get("/api/status")
async def status():
    """Health check da API."""
    return {
        "status": "ok",
        "version": "2.0.0",
        "time": datetime.now().isoformat(),
        "sessoes_ativas": len(sessoes)
    }


@app.get("/api/session")
async def new_session():
    """Cria uma nova sessão."""
    sid, session = get_or_create_session()
    return {
        "session_id": sid,
        "created_at": session['created_at']
    }


@app.post("/api/upload")
async def upload_files(
    session_id: str = Form(""),
    files: list[UploadFile] = File(...)
):
    """
    Upload de arquivos bibliográficos.
    Suporta: .ris, .bib, .bibtex, .csv, .txt (PubMed), .xml, .json
    """
    sid, session = get_or_create_session(session_id)
    processor: LiteratureProcessor = session['processor']
    
    if not files:
        raise HTTPException(400, "Nenhum arquivo enviado.")
    
    contents = []
    for file in files:
        try:
            content = await file.read()
            text = content.decode('utf-8', errors='replace')
            contents.append((file.filename or "desconhecido", text))
        except Exception as e:
            raise HTTPException(400, f"Erro ao ler {file.filename}: {str(e)}")
    
    total = processor.load_files(contents)
    parsing_log = processor.parsing_log
    processor.parsing_log = []  # Limpa log
    
    # Salva sessão
    session['session_id'] = sid
    save_session(sid)
    
    return {
        "session_id": sid,
        "total_records": total,
        "parsing_log": parsing_log,
        "stats": processor.get_summary_stats(),
        "preview": processor.df.head(20)[['title', 'author', 'year', 'DOI', 'Citacoes']].fillna('').to_dict(orient='records') if not processor.df.empty else []
    }


@app.post("/api/ranking")
async def run_ranking(data: dict):
    """
    Executa o ranking com os parâmetros fornecidos.
    
    Body:
      session_id: str
      termos_pico: list[str]
      alpha: float (padrão 0.4)
      beta: float (padrão 0.3)
      gamma: float (padrão 0.3)
      metodo: str (padrão 'ponderado', opções: 'ponderado', 'topsis')
      offset: int (padrão 0, para paginação)
      limit: int (padrão 50, max 200)
    """
    session_id = data.get('session_id', '')
    if session_id not in sessoes:
        raise HTTPException(404, "Sessão não encontrada. Envie arquivos primeiro.")
    
    session = sessoes[session_id]
    processor = session['processor']
    
    if processor.df.empty:
        raise HTTPException(400, "Nenhum dado carregado. Faça upload de arquivos primeiro.")
    
    termos_pico = data.get('termos_pico', [])
    alpha = float(data.get('alpha', 0.4))
    beta = float(data.get('beta', 0.3))
    gamma = float(data.get('gamma', 0.3))
    metodo = data.get('metodo', 'ponderado')
    offset = int(data.get('offset', 0))
    limit = min(int(data.get('limit', 50)), 200)
    
    if not isinstance(termos_pico, list):
        termos_pico = [t.strip().lower() for t in str(termos_pico).split(',') if t.strip()]
    else:
        termos_pico = [t.strip().lower() for t in termos_pico if t.strip()]
    
    # Salva configuração na sessão para recálculos futuros
    session['config'] = {
        'termos_pico': termos_pico,
        'alpha': alpha,
        'beta': beta,
        'gamma': gamma,
        'metodo': metodo,
    }
    
    if metodo == 'topsis':
        processor.calculate_scores_topsis(termos_pico, alpha, beta, gamma)
    else:
        params = processor.calculate_normalization_params(termos_pico)
        processor.calculate_scores(termos_pico, alpha, beta, gamma, params)
    
    save_session(session_id)
    
    result_df = processor.df.copy()
    cols = ['title', 'author', 'year', 'journal', 'DOI', 'Citacoes',
            'Score_Final', 'Termos_Encontrados_Titulo', 'Termos_Encontrados_Resumo', 'abstract']
    
    if 'Decisao_IA' in result_df.columns:
        cols.extend(['Decisao_IA', 'Motivo_IA'])
    
    cols = [c for c in cols if c in result_df.columns]
    
    return {
        "session_id": session_id,
        "total": len(result_df),
        "offset": offset,
        "limit": limit,
        "has_more": (offset + limit) < len(result_df),
        "metodo": metodo,
        "weights": {"alpha": alpha, "beta": beta, "gamma": gamma},
        "params_normalizacao": {
            'max_k_tema': processor._max_k_tema,
            'max_idade': processor._max_idade,
            'min_idade': processor._min_idade,
            'denom_recencia': processor._denominador_recencia,
            'max_log_cit': processor._max_log_cit,
        },
        "stats": processor.get_summary_stats(),
        "records": result_df[cols].fillna('').to_dict(orient='records')[offset:offset + limit]
    }


@app.post("/api/ranking/recalculate")
async def recalculate_ranking(data: dict):
    session_id = data.get('session_id', '')
    if session_id not in sessoes:
        raise HTTPException(404, "Sessão não encontrada.")
    session = sessoes[session_id]
    processor = session['processor']
    if processor.df.empty:
        raise HTTPException(400, "Nenhum dado carregado.")
    offset = int(data.get('offset', 0))
    limit = min(int(data.get('limit', 50)), 200)
    config = session.get('config', {})
    termos_pico = config.get('termos_pico', [])
    alpha = float(config.get('alpha', 0.4))
    beta = float(config.get('beta', 0.3))
    gamma = float(config.get('gamma', 0.3))
    metodo = config.get('metodo', 'ponderado')
    if not termos_pico:
        return {"session_id": session_id, "total": len(processor.df),
                "metodo": metodo,
                "weights": {"alpha": alpha, "beta": beta, "gamma": gamma},
                "records": [],
                "message": "Configure os termos PICO primeiro no Passo 2."}
    if metodo == 'topsis':
        processor.calculate_scores_topsis(termos_pico, alpha, beta, gamma)
    else:
        params = processor.calculate_normalization_params(termos_pico)
        processor.calculate_scores(termos_pico, alpha, beta, gamma, params)
    save_session(session_id)
    result_df = processor.df.copy()
    cols = ['title', 'author', 'year', 'journal', 'DOI', 'Citacoes',
            'Score_Final', 'Termos_Encontrados_Titulo',
            'Termos_Encontrados_Resumo', 'abstract']
    if 'Decisao_IA' in result_df.columns:
        cols.extend(['Decisao_IA', 'Motivo_IA'])
    cols = [c for c in cols if c in result_df.columns]
    return {"session_id": session_id, "total": len(result_df),
            "offset": offset, "limit": limit,
            "has_more": (offset + limit) < len(result_df),
            "metodo": metodo,
            "weights": {"alpha": alpha, "beta": beta, "gamma": gamma},
            "params_normalizacao": {
                'max_k_tema': processor._max_k_tema,
                'max_idade': processor._max_idade,
                'min_idade': processor._min_idade,
                'denom_recencia': processor._denominador_recencia,
                'max_log_cit': processor._max_log_cit},
            "stats": processor.get_summary_stats(),
            "records": result_df[cols].fillna('').to_dict(orient='records')[offset:offset + limit]}


@app.post("/api/screening")
async def run_screening(data: dict):
    """
    Executa a triagem por IA em todos os artigos.
    
    Body:
      session_id: str
      provider: str ('ollama', 'openai', 'openrouter', 'anthropic', 'custom')
      model: str
      api_key: str (opcional)
      endpoint: str (opcional, padrão depende do provider)
      question: str (questão de pesquisa)
      criterios_inclusao: list[str]
      criterios_exclusao: list[str]
      temperature: float (0.1)
      max_tokens: int (512)
      prompt_template: str ('completo' ou 'simplificado')
      language: str ('pt-br' ou 'en')
    """
    session_id = data.get('session_id', '')
    if session_id not in sessoes:
        raise HTTPException(404, "Sessão não encontrada.")
    
    session = sessoes[session_id]
    processor = session['processor']
    
    if processor.df.empty:
        raise HTTPException(400, "Nenhum dado carregado.")
    
    # Configuração da LLM
    provider = data.get('provider', 'ollama')
    model = data.get('model', 'llama3')
    api_key = data.get('api_key', '')
    endpoint = data.get('endpoint', '')
    question = data.get('question', '')
    criterios_inclusao = data.get('criterios_inclusao', [])
    criterios_exclusao = data.get('criterios_exclusao', [])
    temperature = float(data.get('temperature', 0.1))
    max_tokens = int(data.get('max_tokens', 512))
    prompt_template = data.get('prompt_template', 'completo')
    language = data.get('language', 'pt-br')
    
    # Resolve chave: prioridade BYOK, fallback para variável de ambiente
    api_key, endpoint = resolve_api_key(provider, api_key, endpoint)
    
    # Cria cliente LLM
    client = LLMFactory.create_client(provider, api_key, endpoint)
    
    # Processa artigos em lotes
    total = len(processor.df)
    results = []
    
    for idx, row in processor.df.iterrows():
        titulo = str(row.get('title', ''))
        resumo = str(row.get('abstract', ''))
        
        decisao, motivo, prompt = await screen_article(
            titulo=titulo,
            resumo=resumo,
            question=question,
            criterios_inclusao=criterios_inclusao,
            criterios_exclusao=criterios_exclusao,
            llm_client=client,
            model=model,
            provider=provider,
            prompt_template=prompt_template,
            language=language,
            temperature=temperature,
        )
        
        # Atualiza DataFrame
        processor.df.at[idx, 'Decisao_IA'] = decisao
        processor.df.at[idx, 'Motivo_IA'] = motivo
        
        results.append({
            'index': int(idx),
            'title': titulo,
            'decisao': decisao,
            'motivo': motivo,
            'progress': {'current': idx + 1, 'total': total}
        })
    
    save_session(session_id)
    
    # Contagem final
    dec_contagem = processor.df['Decisao_IA'].value_counts().to_dict()
    
    return {
        "session_id": session_id,
        "total": total,
        "resultados": results,
        "contagem": {str(k): int(v) for k, v in dec_contagem.items()},
        "prompt_exemplo": results[0].get('prompt', prompt) if results else prompt
    }


@app.post("/api/screening-stream")
async def run_screening_stream(data: dict):
    """
    Versão streaming da triagem IA (SSE - Server-Sent Events).
    Retorna resultados conforme são processados, sem esperar todos.
    """
    from fastapi.responses import StreamingResponse
    
    session_id = data.get('session_id', '')
    if session_id not in sessoes:
        raise HTTPException(404, "Sessão não encontrada.")
    
    session = sessoes[session_id]
    processor = session['processor']
    
    if processor.df.empty:
        raise HTTPException(400, "Nenhum dado carregado.")
    
    provider = data.get('provider', 'ollama')
    model = data.get('model', 'llama3')
    api_key = data.get('api_key', '')
    endpoint = data.get('endpoint', '')
    question = data.get('question', '')
    criterios_inclusao = data.get('criterios_inclusao', [])
    criterios_exclusao = data.get('criterios_exclusao', [])
    temperature = float(data.get('temperature', 0.1))
    max_tokens = int(data.get('max_tokens', 512))
    prompt_template = data.get('prompt_template', 'completo')
    language = data.get('language', 'pt-br')
    
    # Resolve chave: prioridade BYOK, fallback para variável de ambiente
    api_key, endpoint = resolve_api_key(provider, api_key, endpoint)
    
    client = LLMFactory.create_client(provider, api_key, endpoint)
    total = len(processor.df)
    
    async def event_generator():
        yield f"data: {json.dumps({'type': 'start', 'total': total})}\n\n"
        
        for idx, row in processor.df.iterrows():
            titulo = str(row.get('title', ''))
            resumo = str(row.get('abstract', ''))
            
            decisao, motivo, prompt = await screen_article(
                titulo=titulo, resumo=resumo,
                question=question,
                criterios_inclusao=criterios_inclusao,
                criterios_exclusao=criterios_exclusao,
                llm_client=client, model=model, provider=provider,
                prompt_template=prompt_template, language=language,
                temperature=temperature,
            )
            
            processor.df.at[idx, 'Decisao_IA'] = decisao
            processor.df.at[idx, 'Motivo_IA'] = motivo
            
            progress_data = {
                'type': 'progress',
                'index': int(idx),
                'title': titulo[:80],
                'decisao': decisao,
                'motivo': motivo[:200] if motivo else '',
                'current': idx + 1,
                'total': total
            }
            yield f"data: {json.dumps(progress_data)}\n\n"
        
        # Contagem final
        dec_contagem = processor.df['Decisao_IA'].value_counts().to_dict()
        final_data = {
            'type': 'complete',
            'total': total,
            'contagem': {str(k): int(v) for k, v in dec_contagem.items()}
        }
        yield f"data: {json.dumps(final_data)}\n\n"
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )


@app.get("/api/export/{format_type}")
async def export_data(session_id: str, format_type: str):
    """
    Exporta dados no formato solicitado.
    
    format_type: csv, bibtex, ris, excel, json
    """
    if session_id not in sessoes:
        raise HTTPException(404, "Sessão não encontrada.")
    
    processor = sessoes[session_id]['processor']
    
    if processor.df.empty:
        raise HTTPException(400, "Nenhum dado para exportar.")
    
    filename = f"smart_reviewer_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    
    if format_type == 'csv':
        content = processor.to_csv()
        return StreamingResponse(
            io.StringIO(content),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}.csv"}
        )
    
    elif format_type == 'bibtex':
        content = processor.to_bibtex()
        return StreamingResponse(
            io.StringIO(content),
            media_type="text/plain",
            headers={"Content-Disposition": f"attachment; filename={filename}.bib"}
        )
    
    elif format_type == 'ris':
        content = processor.to_ris()
        return StreamingResponse(
            io.StringIO(content),
            media_type="text/plain",
            headers={"Content-Disposition": f"attachment; filename={filename}.ris"}
        )
    
    elif format_type == 'json':
        content = processor.df.fillna('').to_dict(orient='records')
        return JSONResponse(content=content)
    
    elif format_type == 'excel':
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine='openpyxl') as writer:
            processor.df.to_excel(writer, index=False, sheet_name='SmartReviewer')
        buf.seek(0)
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename={filename}.xlsx"}
        )
    
    elif format_type == 'prisma':
        prisma = sessoes[session_id].get('config', {}).get('prisma_data', {})
        if not prisma:
            prisma = ReviewAuditor.generate_prisma_data(processor.df)
        return JSONResponse(content=prisma)
    
    raise HTTPException(400, f"Formato não suportado: {format_type}")


@app.post("/api/citations")
async def batch_citations(data: dict):
    """
    Busca citações em lote via Crossref.
    
    Body:
      session_id: str
      email: str (opcional)
    """
    session_id = data.get('session_id', '')
    if session_id not in sessoes:
        raise HTTPException(404, "Sessão não encontrada.")
    
    processor = sessoes[session_id]['processor']
    email = data.get('email', 'pesquisador@exemplo.com')
    
    dois = processor.df['DOI'].tolist()
    dois_validos = [d for d in dois if d and d != 'N/A' and len(str(d)) > 5]
    
    if not dois_validos:
        raise HTTPException(400, "Nenhum DOI válido encontrado.")
    
    results = await batch_fetch_citations(dois_validos, email)
    
    # Atualiza DataFrame
    updates = 0
    for doi, cits in results.items():
        mask = processor.df['DOI'] == doi
        if mask.any():
            idx = mask.idxmax()
            processor.df.at[idx, 'Citacoes'] = cits
            if idx < len(processor.records):
                processor.records[idx]['Citacoes'] = cits
            updates += 1
    
    return {
        "session_id": session_id,
        "dois_buscados": len(dois_validos),
        "dois_atualizados": updates,
        "results": results
    }


@app.post("/api/citations-stream")
async def citations_stream(data: dict):
    """
    Versão streaming da busca de citações (SSE).
    Retorna progresso conforme os DOIs são processados.
    """
    from api_clients import fetch_crossref_citations, _citation_cache
    
    session_id = data.get('session_id', '')
    if session_id not in sessoes:
        raise HTTPException(404, "Sessão não encontrada.")
    
    session_data = sessoes[session_id]
    processor = session_data['processor']
    
    # Lock por sessao para evitar race conditions em escritas concorrentes
    if 'lock' not in session_data:
        session_data['lock'] = asyncio.Lock()
    session_lock = session_data['lock']
    
    email = data.get('email', 'pesquisador@exemplo.com')
    
    dois = processor.df['DOI'].tolist()
    dois_validos = [d for d in dois if d and d != 'N/A' and len(str(d)) > 5]
    
    if not dois_validos:
        raise HTTPException(400, "Nenhum DOI válido encontrado.")
    
    async def event_generator():
        total = len(dois_validos)
        yield f"data: {json.dumps({'type': 'start', 'total_dois': total})}\n\n"
        
        semaphore = asyncio.Semaphore(5)
        processed = 0
        found_count = 0
        without_count = 0
        total_citations = 0
        
        async def process_one(doi):
            doi_norm = str(doi).strip()
            try:
                if doi_norm in _citation_cache:
                    cits = _citation_cache[doi_norm]
                else:
                    async with semaphore:
                        cits = await fetch_crossref_citations(doi_norm, email)
                        _citation_cache[doi_norm] = cits
                
                # Atualiza DataFrame com lock para evitar race conditions
                async with session_lock:
                    mask = processor.df['DOI'] == doi_norm
                    if mask.any():
                        idx = mask.idxmax()
                        processor.df.at[idx, 'Citacoes'] = cits
                        if idx < len(processor.records):
                            processor.records[idx]['Citacoes'] = cits
            except Exception:
                # Loga silenciosamente e retorna fallback, nao quebra o stream
                cits = 0
            
            return doi_norm, cits
        
        tasks = [asyncio.create_task(process_one(d)) for d in dois_validos]
        
        try:
            for task in asyncio.as_completed(tasks):
                doi_norm, cits = await task
                processed += 1
                total_citations += cits
                if cits > 0:
                    found_count += 1
                else:
                    without_count += 1
                
                progress_data = {
                    'type': 'progress',
                    'current': processed,
                    'total': total,
                    'doi': doi_norm,
                    'citations': cits,
                    'found_count': found_count,
                    'without_count': without_count,
                }
                yield f"data: {json.dumps(progress_data)}\n\n"
        except asyncio.CancelledError:
            # Cliente desconectou — cancela tasks pendentes
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        
        complete_data = {
            'type': 'complete',
            'total_dois': total,
            'total_citations': total_citations,
            'with_citations': found_count,
            'without_citations': without_count,
        }
        yield f"data: {json.dumps(complete_data)}\n\n"
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )


@app.post("/api/semantic")
async def semantic_enrichment(data: dict):
    """
    Enriquece dados com Semantic Scholar.
    
    Body:
      session_id: str
    """
    session_id = data.get('session_id', '')
    if session_id not in sessoes:
        raise HTTPException(404, "Sessão não encontrada.")
    
    processor = sessoes[session_id]['processor']
    
    dois = processor.df['DOI'].tolist()
    dois_validos = [d for d in dois if d and d != 'N/A' and len(str(d)) > 5]
    
    if not dois_validos:
        raise HTTPException(400, "Nenhum DOI válido.")
    
    # Processa em paralelo com semáforo
    sem = asyncio.Semaphore(3)
    
    async def fetch(d):
        async with sem:
            return d, await fetch_semantic_scholar(d)
    
    tasks = [fetch(d) for d in dois_validos[:30]]  # Max 30 por vez
    batch = await asyncio.gather(*tasks, return_exceptions=True)
    
    results = {}
    for item in batch:
        if isinstance(item, tuple):
            doi, data = item
            if data:
                results[doi] = data
    
    return {
        "session_id": session_id,
        "total": len(results),
        "results": results
    }


@app.post("/api/summary")
async def get_summary(data: dict):
    """Estatísticas resumidas do conjunto de dados."""
    session_id = data.get('session_id', '')
    if session_id not in sessoes:
        raise HTTPException(404, "Sessão não encontrada.")
    
    processor = sessoes[session_id]['processor']
    stats = processor.get_summary_stats()
    prisma = ReviewAuditor.generate_prisma_data(processor.df)
    
    return {
        "session_id": session_id,
        "stats": stats,
        "prisma": prisma
    }


@app.post("/api/compare")
async def compare_with_rayyan(data: dict):
    """
    Compara decisões do Smart Reviewer com Rayyan.
    
    Body:
      session_id: str
      rayyan_csv: str (conteúdo do CSV)
    """
    session_id = data.get('session_id', '')
    if session_id not in sessoes:
        raise HTTPException(404, "Sessão não encontrada.")
    
    processor = sessoes[session_id]['processor']
    rayyan_csv = data.get('rayyan_csv', '')
    
    if not rayyan_csv:
        raise HTTPException(400, "Forneça o conteúdo do CSV do Rayyan.")
    
    result = ReviewAuditor.compare_with_rayyan(processor.df, rayyan_csv)
    
    return result


@app.get("/api/models")
async def list_models(endpoint: str = "http://localhost:11434"):
    """Lista modelos disponíveis no Ollama."""
    client = OllamaClient(base_url=endpoint)
    models = await client.list_models()
    return {
        "endpoint": endpoint,
        "models": [{
            "name": m.get('name', ''),
            "size": m.get('size', 0),
            "modified": m.get('modified_at', '')
        } for m in models]
    }


@app.post("/api/test-llm")
async def test_llm(data: dict):
    """
    Testa conexão com uma LLM.
    
    Body:
      provider: str
      model: str
      api_key: str (opcional)
      endpoint: str (opcional)
    """
    provider = data.get('provider', 'ollama')
    model = data.get('model', 'llama3')
    api_key = data.get('api_key', '')
    endpoint = data.get('endpoint', '')
    
    # Resolve chave: prioridade BYOK, fallback para variável de ambiente
    api_key, endpoint = resolve_api_key(provider, api_key, endpoint)
    
    client = LLMFactory.create_client(provider, api_key, endpoint)
    
    try:
        response = await client.generate(model, "Responda apenas 'OK'", temperature=0.0, max_tokens=10)
        success = 'ERRO' not in response and 'OK' in response.upper()
        return {
            "success": success,
            "response": response[:200],
            "provider": provider,
            "model": model
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "provider": provider,
            "model": model
        }


@app.post("/api/save-session")
async def save_session_endpoint(data: dict):
    """Salva sessão atual em disco."""
    session_id = data.get('session_id', '')
    if session_id not in sessoes:
        raise HTTPException(404, "Sessão não encontrada.")
    
    save_session(session_id)
    
    return {
        "session_id": session_id,
        "saved": True,
        "path": str(DIR_SESSIONS / f"{session_id}.json")
    }


@app.post("/api/generate-keywords")
async def generate_keywords(data: dict):
    """
    Gera palavras-chave PICO usando a LLM configurada.
    
    Body:
      question: str (questão de pesquisa)
      provider: str
      model: str
      api_key: str (opcional)
      endpoint: str (opcional)
      language: str ('pt-br' ou 'en')
    """
    question = data.get('question', '')
    if not question or len(question) < 10:
        raise HTTPException(400, "Questão de pesquisa muito curta (mín. 10 caracteres)")

    provider = data.get('provider', 'ollama')
    model = data.get('model', 'llama3')
    api_key = data.get('api_key', '')
    endpoint = data.get('endpoint', '')
    language = data.get('language', 'pt-br')

    # Resolve chave: prioridade BYOK, fallback para variável de ambiente
    api_key, endpoint = resolve_api_key(provider, api_key, endpoint)

    if language == 'pt-br':
        prompt = f"""Com base na seguinte questão de pesquisa, gere palavras-chave para cada categoria PICO.
Retorne APENAS um JSON válido, sem texto adicional, no formato:
{{"populacao": "termo1, termo2, ...", "intervencao": "termo1, termo2, ...", "desfecho": "termo1, termo2, ...", "comparador": "termo1, termo2, ...", "exclusao": "termo1, termo2, ..."}}

Questão de pesquisa: {question}

REGRAS:
- População: quem/qual sistema está sendo estudado
- Intervenção: qual técnica/método está sendo aplicado
- Desfecho: qual resultado prático está sendo medido
- Comparador: com o que está sendo comparado
- Exclusão: termos que indicam que o artigo DEVE ser excluído
- Máximo 8 termos por categoria
- Apenas palavras-chave relevantes, separadas por vírgula"""
    else:
        prompt = f"""Based on the following research question, generate keywords for each PICO category.
Return ONLY valid JSON, no additional text, in the format:
{{"populacao": "term1, term2, ...", "intervencao": "term1, term2, ...", "desfecho": "term1, term2, ...", "comparador": "term1, term2, ...", "exclusao": "term1, term2, ..."}}

Research question: {question}

RULES:
- Population: who/what system is being studied
- Intervention: which technique/method is being applied
- Outcome: what practical result is being measured
- Comparator: what it's being compared to
- Exclusion: terms indicating the article MUST be excluded
- Max 8 terms per category
- Only relevant keywords, comma-separated"""

    client = LLMFactory.create_client(provider, api_key, endpoint)
    response = await client.generate(model, prompt, temperature=0.3, max_tokens=1024)

    # Try to extract JSON from response
    import json as json_mod
    json_match = re.search(r'\{.*\}', response, re.DOTALL)
    if json_match:
        try:
            keywords = json_mod.loads(json_match.group(0))
            return {"keywords": keywords, "raw_response": response[:200]}
        except json_mod.JSONDecodeError:
            pass

    # Fallback: return raw response
    return {"keywords": {}, "raw_response": response[:500], "error": "Formato JSON não reconhecido"}


@app.post("/api/translate")
async def translate_text(data: dict):
    """
    Traduz texto usando LLM configurada.
    
    Body:
      text: str
      target_language: str ('português', 'inglês', etc.)
      provider: str
      model: str
      api_key: str (opcional)
      endpoint: str (opcional)
    """
    text = data.get('text', '')
    target = data.get('target_language', 'português')
    provider = data.get('provider', 'ollama')
    model = data.get('model', 'llama3')
    api_key = data.get('api_key', '')
    endpoint = data.get('endpoint', '')

    if not text or len(text) < 10:
        raise HTTPException(400, "Texto muito curto para traduzir")

    # Resolve chave: prioridade BYOK, fallback para variável de ambiente
    api_key, endpoint = resolve_api_key(provider, api_key, endpoint)

    prompt = f"""Traduza o texto acadêmico abaixo para {target}.
Preserve o tom técnico e acadêmico. Mantenha terminologias e siglas sem tradução quando apropriado.
Responda APENAS com a tradução, sem texto adicional.

TEXTO ORIGINAL:
{text}

TRADUÇÃO PARA {target.upper()}:"""

    client = LLMFactory.create_client(provider, api_key, endpoint)
    response = await client.generate(model, prompt, temperature=0.1, max_tokens=2048)

    return {
        "original": text[:200],
        "translated_text": response[:5000],
        "target_language": target
    }


@app.post("/api/search-literature")
async def search_literature(data: dict):
    """
    Busca literatura automaticamente em bases acadêmicas.
    
    Body:
      query: str (termos de busca)
      source: str ('pubmed', 'semantic_scholar', 'crossref')
      max_results: int (padrão 20)
    """
    query = data.get('query', '')
    source = data.get('source', 'semantic_scholar')
    max_results = min(int(data.get('max_results', 20)), 100)
    
    if not query:
        raise HTTPException(400, "Forneça uma query de busca.")
    
    if source == 'pubmed':
        results = await search_pubmed(query, max_results)
    elif source == 'semantic_scholar':
        results = await search_semantic_scholar(query, max_results)
    else:
        raise HTTPException(400, f"Fonte não suportada: {source}")
    
    return {
        "query": query,
        "source": source,
        "total": len(results),
        "results": results[:max_results]
    }


# ──────────────────────────────────────────────
# SESSÕES ANTIGAS: LIMPEZA
# ──────────────────────────────────────────────

@app.on_event("startup")
async def startup():
    """Limpa sessões antigas no startup."""
    for f in DIR_SESSIONS.glob("*.json"):
        try:
            # Remove sessões com mais de 7 dias
            age = datetime.now().timestamp() - f.stat().st_mtime
            if age > 7 * 24 * 3600:
                f.unlink()
        except Exception:
            pass


# ──────────────────────────────────────────────
# INÍCIO
# ──────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    print("🔥 Smart Reviewer 2.0 rodando em http://0.0.0.0:5000")
    print("📚 Documentação: http://0.0.0.0:5000/docs")
    uvicorn.run("main:app", host="0.0.0.0", port=5000, reload=True)