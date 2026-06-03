/**
 * app.js — Smart Reviewer 2.0 Frontend Logic
 * 
 * Gerencia toda a interação do usuário com a API backend.
 */

// ──────────────────────────────────────────────
// ESTADO GLOBAL
// ──────────────────────────────────────────────

let GLOBAL_ARTICLES = [];
const RANKING_PAGE_SIZE = 25;
let rankingAllArticles = [];
let rankingLoaded = 0;

const STATE = {
    sessionId: null,
    currentStep: 1,
    totalSteps: 6,
    articles: [],
    screeningResults: [],
    isProcessing: false,
    config: {
        // Step 2 - PICO
        question: '',
        criteriosInclusao: [],
        criteriosExclusao: [],
        termosPico: [],
        // Scoring weights
        alpha: 0.4,
        beta: 0.3,
        gamma: 0.3,
        scoringMethod: 'ponderado',
        // Step 3 - LLM
        provider: 'ollama',
        model: 'llama3',
        endpoint: 'http://localhost:11434',
        apiKey: '',
        temperature: 0.1,
        maxTokens: 512,
        promptTemplate: 'completo',
        language: 'pt-br',
    }
};


// ──────────────────────────────────────────────
// UTILITÁRIOS
// ──────────────────────────────────────────────

function $(id) { return document.getElementById(id); }

function show(id) {
    const el = $(id);
    if (el) el.classList.remove('hidden');
}

function hide(id) {
    const el = $(id);
    if (el) el.classList.add('hidden');
}

function toast(message, type = 'success') {
    const existing = document.querySelector('.toast');
    if (existing) existing.remove();
    
    const t = document.createElement('div');
    t.className = `toast ${type}`;
    t.innerHTML = message;
    document.body.appendChild(t);
    setTimeout(() => { t.style.opacity = '0'; t.style.transition = 'opacity 0.3s'; }, 3500);
    setTimeout(() => t.remove(), 4000);
}

function loading(btn, isLoading = true) {
    if (!btn) return;
    if (isLoading) {
        btn._origText = btn.innerHTML;
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner"></span> Processando...';
    } else {
        btn.disabled = false;
        btn.innerHTML = btn._origText || btn.innerHTML;
    }
}

async function apiCall(endpoint, body = {}) {
    if (STATE.sessionId && !body.session_id) {
        body.session_id = STATE.sessionId;
    }
    
    const headers = { 'Content-Type': 'application/json' };
    
    const response = await fetch(endpoint, {
        method: 'POST',
        headers,
        body: JSON.stringify(body),
    });
    
    if (!response.ok) {
        let errorMsg = `Erro HTTP ${response.status}`;
        try {
            const err = await response.json();
            errorMsg = err.detail || err.message || errorMsg;
        } catch (e) {}
        throw new Error(errorMsg);
    }
    
    return await response.json();
}


// ──────────────────────────────────────────────
// NAVEGAÇÃO ENTRE PASSOS
// ──────────────────────────────────────────────

function initStepNav() {
    // Cria os indicadores de passo se não existirem
    const steps = [
        { id: 1, label: '📂 Importar' },
        { id: 2, label: '📋 Critérios' },
        { id: 3, label: '⚙️ IA' },
        { id: 4, label: '📊 Ranking' },
        { id: 5, label: '🔍 Triagem' },
        { id: 6, label: '📑 PRISMA' },
    ];
    
    const nav = $('step-nav');
    if (!nav) return;
    nav.innerHTML = '';
    steps.forEach(s => {
        const div = document.createElement('div');
        div.id = `step-indicator-${s.id}`;
        div.className = 'step-indicator flex items-center gap-2 px-3 py-2 rounded-lg text-sm text-gray-500 cursor-pointer hover:bg-gray-100 transition-colors';
        div.dataset.step = s.id;
        div.innerHTML = `<span class="step-num w-6 h-6 rounded-full bg-gray-200 flex items-center justify-center text-xs font-bold">${s.id}</span> ${s.label}`;
        div.onclick = () => goToStep(s.id);
        nav.appendChild(div);
    });
}

function updateStepUI() {
    // Atualiza indicadores
    for (let i = 1; i <= STATE.totalSteps; i++) {
        const ind = $(`step-indicator-${i}`);
        if (ind) {
            ind.classList.remove('text-blue-600', 'font-bold', 'bg-blue-50', 'border-blue-200');
            ind.classList.add('text-gray-500');
            const num = ind.querySelector('.step-num');
            if (num) num.classList.remove('bg-blue-600', 'text-white');
            if (i < STATE.currentStep) {
                ind.classList.add('text-green-600');
                if (num) { num.classList.add('bg-green-600', 'text-white'); num.textContent = '✓'; }
            }
        }
        
        const step = $(`step-${i}`);
        if (step) {
            step.classList.add('hidden');
        }
    }
    
    // Mostra passo atual
    const current = $(`step-${STATE.currentStep}`);
    if (current) {
        current.classList.remove('hidden');
        current.classList.add('fade-in');
    }
    
    // Atualiza indicador atual
    const curInd = $(`step-indicator-${STATE.currentStep}`);
    if (curInd) {
        curInd.classList.remove('text-gray-500');
        curInd.classList.add('text-blue-600', 'font-bold', 'bg-blue-50', 'border', 'border-blue-200');
        const num = curInd.querySelector('.step-num');
        if (num) num.classList.add('bg-blue-600', 'text-white');
    }
    
    // Botões Prev/Next
    const prevBtn = $('prev-btn');
    const nextBtn = $('next-btn');
    if (prevBtn) prevBtn.style.visibility = STATE.currentStep === 1 ? 'hidden' : 'visible';
    if (nextBtn) {
        if (STATE.currentStep === STATE.totalSteps) {
            nextBtn.textContent = '✅ Finalizar';
        } else {
            nextBtn.textContent = 'Próximo →';
        }
    }
}

function goToStep(step) {
    if (step < 1 || step > STATE.totalSteps) return;
    STATE.currentStep = step;
    updateStepUI();
    
    // Callbacks específicos por passo
    if (step === 2) loadPicoDefaults();
    if (step === 3) setupAIForm();
    if (step === 4) refreshRanking();
    if (step === 5) updateScreeningView();
    if (step === 6) renderPRISMA();
    
    window.scrollTo({ top: 0, behavior: 'smooth' });
}


// ──────────────────────────────────────────────
// PASSO 1 — IMPORTAÇÃO
// ──────────────────────────────────────────────

async function initStep1() {
    // File input change
    $('file-input')?.addEventListener('change', handleFileUpload);
    
    // Drag and drop
    const dropZone = $('drop-zone');
    if (dropZone) {
        ['dragover', 'dragenter'].forEach(evt => {
            dropZone.addEventListener(evt, e => {
                e.preventDefault();
                dropZone.classList.add('dropzone-active');
            });
        });
        ['dragleave', 'drop'].forEach(evt => {
            dropZone.addEventListener(evt, e => {
                e.preventDefault();
                dropZone.classList.remove('dropzone-active');
            });
        });
        dropZone.addEventListener('drop', e => {
            const files = e.dataTransfer.files;
            if (files.length) handleFiles(files);
        });
    }
    
    // Upload button
    $('upload-btn')?.addEventListener('click', () => $('file-input')?.click());
}

async function handleFileUpload(e) {
    const files = e.target.files;
    if (files.length) await handleFiles(files);
}

async function handleFiles(files) {
    const btn = $('upload-btn');
    loading(btn, true);
    
    try {
        // Create session if needed
        if (!STATE.sessionId) {
            const session = await (await fetch('/api/session')).json();
            STATE.sessionId = session.session_id;
        }
        
        const formData = new FormData();
        formData.append('session_id', STATE.sessionId);
        for (const file of files) {
            formData.append('files', file);
        }
        
        const response = await fetch('/api/upload', { method: 'POST', body: formData });
        const data = await response.json();
        
        if (data.session_id) STATE.sessionId = data.session_id;
        
        // Show results
        const fileInfo = $('file-info');
        if (fileInfo) {
            fileInfo.classList.remove('hidden');
            fileInfo.innerHTML = `
                <div class="bg-green-50 border border-green-200 rounded-lg p-4">
                    <div class="font-bold text-green-800">✅ ${data.total_records} artigos carregados</div>
                    ${data.parsing_log ? data.parsing_log.map(l => `<div class="text-xs text-gray-600 mt-1">${l}</div>`).join('') : ''}
                    <div class="mt-2 text-sm text-gray-600">
                        ${data.stats?.com_abstract || 0} com resumo · 
                        ${data.stats?.com_doi || 0} com DOI · 
                        Média ${(data.stats?.media_citacoes || 0).toFixed(1)} citações
                    </div>
                </div>
            `;
        }
        
        toast(`${data.total_records} artigos importados com sucesso!`);
        
        // Habilita botões
        $('fetch-citations-btn')?.classList.remove('hidden');
        $('step1-next')?.classList.remove('hidden');
        
        STATE.articles = data.preview || [];
        
    } catch (err) {
        toast(err.message || 'Erro ao fazer upload', 'error');
    } finally {
        loading(btn, false);
    }
}

async function fetchCitations() {
    const btn = $('fetch-citations-btn');
    loading(btn, true);
    try {
        const data = await apiCall('/api/citations', { email: 'pesquisador@exemplo.com' });
        toast(`${data.dois_atualizados} DOIs atualizados com citações do Crossref`);
    } catch (err) {
        toast(err.message, 'error');
    } finally {
        loading(btn, false);
    }
}


// ──────────────────────────────────────────────
// PASSO 2 — CRITÉRIOS PICOS
// ──────────────────────────────────────────────

function loadPicoDefaults() {
    // Carrega valores salvos se existirem
    $('pico-question').value = STATE.config.question || '';
    
    // Inclusion criteria
    const incFields = ['inc-1', 'inc-2', 'inc-3'];
    incFields.forEach((id, i) => {
        const el = $(id);
        if (el) el.value = STATE.config.criteriosInclusao[i] || el.value || '';
    });
    
    // Exclusion criteria
    const excFields = ['exc-1', 'exc-2', 'exc-3'];
    excFields.forEach((id, i) => {
        const el = $(id);
        if (el) el.value = STATE.config.criteriosExclusao[i] || el.value || '';
    });
    
    // PICO fields
    ['input-pop', 'input-int', 'input-out', 'input-comp', 'input-exc'].forEach(id => {
        const el = $(id);
        if (el) el.value = STATE.config.termosPico.find(t => t.startsWith(id)) || el.value || '';
    });
    
    // Weight sliders
    const al = $('weight-alpha');
    const be = $('weight-beta');
    const ga = $('weight-gamma');
    if (al) { al.value = STATE.config.alpha; updateWeightDisplay('alpha'); }
    if (be) { be.value = STATE.config.beta; updateWeightDisplay('beta'); }
    if (ga) { ga.value = STATE.config.gamma; updateWeightDisplay('gamma'); }
    
    // Scoring method
    const methodSelect = $('scoring-method');
    if (methodSelect) methodSelect.value = STATE.config.scoringMethod;
}

function updateWeightDisplay(w) {
    const slider = $(`weight-${w}`);
    const display = $(`val-${w}`);
    if (slider && display) {
        const val = (parseFloat(slider.value) * 100).toFixed(0);
        display.textContent = `${val}%`;
    }
    validateWeights();
}

function validateWeights() {
    const a = parseFloat($('weight-alpha')?.value || 0.4);
    const b = parseFloat($('weight-beta')?.value || 0.3);
    const g = parseFloat($('weight-gamma')?.value || 0.3);
    const total = a + b + g;
    const error = $('weight-error');
    const runBtn = $('run-ranking-btn');
    
    if (Math.abs(total - 1.0) > 0.01) {
        if (error) error.classList.remove('hidden');
        if (runBtn) runBtn.disabled = true;
    } else {
        if (error) error.classList.add('hidden');
        if (runBtn) runBtn.disabled = false;
    }
}

function savePicoConfig() {
    // Question
    STATE.config.question = $('pico-question')?.value || '';
    
    // Inclusion
    STATE.config.criteriosInclusao = [];
    for (let i = 1; i <= 3; i++) {
        const v = $(`inc-${i}`)?.value?.trim();
        if (v) STATE.config.criteriosInclusao.push(v);
    }
    
    // Exclusion
    STATE.config.criteriosExclusao = [];
    for (let i = 1; i <= 3; i++) {
        const v = $(`exc-${i}`)?.value?.trim();
        if (v) STATE.config.criteriosExclusao.push(v);
    }
    
    // PICO keywords
    const picoIds = ['input-pop', 'input-int', 'input-out', 'input-comp', 'input-exc'];
    STATE.config.termosPico = [];
    picoIds.forEach(id => {
        const v = $(id)?.value?.trim();
        if (v) {
            v.split(',').forEach(t => {
                const term = t.trim().toLowerCase();
                if (term) STATE.config.termosPico.push(term);
            });
        }
    });
    
    // Weights
    STATE.config.alpha = parseFloat($('weight-alpha')?.value || 0.4);
    STATE.config.beta = parseFloat($('weight-beta')?.value || 0.3);
    STATE.config.gamma = parseFloat($('weight-gamma')?.value || 0.3);
    
    // Method
    STATE.config.scoringMethod = $('scoring-method')?.value || 'ponderado';
}

function resetWeights() {
    $('weight-alpha').value = 0.4;
    $('weight-beta').value = 0.3;
    $('weight-gamma').value = 0.3;
    updateWeightDisplay('alpha');
    updateWeightDisplay('beta');
    updateWeightDisplay('gamma');
}

function toggleScoringInfo(method) {
    const infoPonderado = $('scoring-info-ponderado');
    const infoTopsis = $('scoring-info-topsis');
    if (infoPonderado) infoPonderado.classList.toggle('hidden', method !== 'ponderado');
    if (infoTopsis) infoTopsis.classList.toggle('hidden', method !== 'topsis');
}


// ──────────────────────────────────────────────
// PASSO 3 — CONFIGURAÇÃO DA IA
// ──────────────────────────────────────────────

function setupAIForm() {
    // Carrega valores salvos
    $('ai-provider').value = STATE.config.provider;
    $('ai-model').value = STATE.config.model;
    $('ai-endpoint').value = STATE.config.endpoint;
    $('ai-api-key').value = STATE.config.apiKey;
    $('ai-temperature').value = STATE.config.temperature;
    $('ai-language').value = STATE.config.language;
    
    // Gera prompt preview
    generatePromptPreview();
    
    // Model select change -> show manual input
    $('ai-model')?.addEventListener('change', function() {
        const manualInput = $('ai-model-manual');
        if (this.value === '__manual__') {
            manualInput.classList.remove('hidden');
            manualInput.focus();
        } else {
            manualInput.classList.add('hidden');
            STATE.config.model = this.value;
        }
    });
    $('ai-model-manual')?.addEventListener('input', function() {
        STATE.config.model = this.value;
    });
    
    // Provider change -> show/hide fields
    $('ai-provider')?.addEventListener('change', function() {
        const provider = this.value;
        const isOllama = provider === 'ollama';
        $('api-key-group')?.classList.toggle('hidden', isOllama);
        $('endpoint-group')?.classList.toggle('hidden', !isOllama);
        
        if (isOllama) {
            $('ai-endpoint').value = STATE.config.endpoint || 'http://localhost:11434';
            // Auto-detect models
            detectModels();
        } else {
            $('ai-endpoint').value = provider === 'openai' ? 'https://api.openai.com/v1' 
                : provider === 'openrouter' ? 'https://openrouter.ai/api/v1'
                : '';
        }
    });
    
    // Trigger initial state
    $('ai-provider')?.dispatchEvent(new Event('change'));
}

async function detectModels() {
    const endpoint = $('ai-endpoint')?.value || 'http://localhost:11434';
    const modelSelect = $('ai-model');
    if (!modelSelect) return;
    
    try {
        const resp = await fetch(`/api/models?endpoint=${encodeURIComponent(endpoint)}`);
        const data = await resp.json();
        
        if (data.models && data.models.length) {
            const currentVal = modelSelect.value;
            modelSelect.innerHTML = data.models.map(m => 
                `<option value="${m.name}" ${m.name === currentVal || m.name === STATE.config.model ? 'selected' : ''}>${m.name}</option>`
            ).join('') + '<option value="__manual__">✏️ Digitar manualmente...</option>';
            toast(`${data.models.length} modelos detectados no Ollama`);
        }
    } catch (err) {
        // Leave default
    }
}

function generatePromptPreview() {
    const preview = $('prompt-preview-text');
    if (!preview) return;
    
    const question = $('pico-question')?.value || 'Questão de pesquisa não definida';
    const inc = [];
    const exc = [];
    for (let i = 1; i <= 3; i++) {
        const iv = $(`inc-${i}`)?.value?.trim();
        if (iv) inc.push(`${i}. ${iv}`);
        const ev = $(`exc-${i}`)?.value?.trim();
        if (ev) exc.push(`${i}. ${ev}`);
    }
    
    preview.textContent = `Atue como um revisor científico...

QUESTÃO: "${question}"

CRITÉRIOS DE INCLUSÃO:
${inc.join('\n') || '1. (não definido)'}

CRITÉRIOS DE EXCLUSÃO:
${exc.join('\n') || '1. (não definido)'}

DECISAO: [INCLUIR/EXCLUIR/REVISAR]
MOTIVO: [justificativa]`;
}

async function testLLM() {
    const btn = $('test-llm-btn');
    const provider = $('ai-provider')?.value || 'ollama';
    let model = $('ai-model')?.value || '';
    // Handle manual model input
    if (model === '__manual__') {
        model = $('ai-model-manual')?.value || '';
    }
    if (!model) {
        toast('Selecione ou digite um modelo primeiro', 'warning');
        loading(btn, false);
        return;
    }
    const endpoint = $('ai-endpoint')?.value || '';
    const apiKey = $('ai-api-key')?.value || '';
    
    loading(btn, true);
    try {
        const data = await apiCall('/api/test-llm', { provider, model, endpoint, api_key: apiKey });
        
        if (data.success) {
            toast(`✅ ${model} respondeu OK!`);
        } else {
            toast(`❌ ${data.error || 'Sem resposta'}`, 'error');
        }
    } catch (err) {
        toast(`Erro de conexão: ${err.message}`, 'error');
    } finally {
        loading(btn, false);
    }
}


// ──────────────────────────────────────────────
// PASSO 4 — RANKING
// ──────────────────────────────────────────────

async function refreshRanking() {
    const tbody = $('ranking-table-body');
    if (!tbody) return;
    
    // Se já temos dados, mostra
    if (STATE.articles && STATE.articles.length) {
        renderRanking(STATE.articles);
    } else {
        tbody.innerHTML = '<tr><td colspan="6" class="text-center text-gray-400 py-8">Carregue artigos no Passo 1 primeiro</td></tr>';
    }
}

async function runRanking() {
    savePicoConfig();
    
    const btn = $('run-ranking-btn');
    loading(btn, true);
    
    try {
        const data = await apiCall('/api/ranking', {
            termos_pico: STATE.config.termosPico,
            alpha: STATE.config.alpha,
            beta: STATE.config.beta,
            gamma: STATE.config.gamma,
            metodo: STATE.config.scoringMethod,
        });
        
        STATE.articles = data.records || [];
        renderRanking(STATE.articles);
        
        toast(`Ranking calculado com ${data.total} artigos (α=${(data.weights.alpha*100).toFixed(0)}% / β=${(data.weights.beta*100).toFixed(0)}% / γ=${(data.weights.gamma*100).toFixed(0)}%)`);
        
        // Mostra área de exportação
        $('ranking-export-area')?.classList.remove('hidden');
        $('step4-next')?.classList.remove('hidden');
        
    } catch (err) {
        toast(err.message, 'error');
    } finally {
        loading(btn, false);
    }
}




function renderRanking(articles) {
    GLOBAL_ARTICLES = articles;
    rankingAllArticles = articles;
    rankingLoaded = Math.min(RANKING_PAGE_SIZE, articles.length);
    renderRankingPage();
}

function renderRankingPage() {
    const tbody = $('ranking-table-body');
    if (!tbody) return;
    
    const articles = rankingAllArticles;
    const end = Math.min(rankingLoaded, articles.length);
    
    if (rankingLoaded <= RANKING_PAGE_SIZE) {
        tbody.innerHTML = '';
    }
    
    if (articles.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="text-center text-gray-400 py-12">Nenhum artigo para exibir</td></tr>';
        return;
    }
    
    // Render only new items (or all if first page)
    const start = rankingLoaded <= RANKING_PAGE_SIZE ? 0 : rankingLoaded - RANKING_PAGE_SIZE;
    const pageArticles = articles.slice(start, end);
    
    let html = '';
    pageArticles.forEach((a, j) => {
        const i = a.index !== undefined ? a.index : (start + j);
        const score = a.Score_Final || 0;
        const scoreClass = score >= 0.7 ? 'score-high' : score >= 0.4 ? 'score-mid' : 'score-low';
        const dec = a.Decisao_IA || '';
        const decClass = dec === 'INCLUIR' ? 'badge-incluir' : dec === 'EXCLUIR' ? 'badge-excluir' : dec === 'REVISAR' ? 'badge-revisar' : 'badge-pendente';
        const termos = a.Termos_Encontrados_Titulo || '';
        const cit = a.Citacoes || 0;
        const ano = a.year || '?';
        
        html += `<tr class="hover:bg-gray-50 transition-colors cursor-pointer" onclick="showAbstract(articles[${i}])">
            <td class="px-3 py-3 text-sm text-gray-500 text-center">${i + 1}</td>
            <td class="px-3 py-3">
                <div class="text-sm font-medium text-gray-900">${escapeHtml(a.title || '')}</div>
                <div class="text-xs text-gray-400">${escapeHtml((a.author || '').substring(0, 60))} (${ano})</div>
            </td>
            <td class="px-3 py-3 text-center text-xs">${cit}</td>
            <td class="px-3 py-3 text-center font-mono font-bold ${scoreClass}">${score.toFixed(3)}</td>
            <td class="px-3 py-3 text-center"><span class="px-2 py-1 rounded text-xs font-medium ${decClass}">${dec || '—'}</span></td>
            <td class="px-3 py-3 text-right">
                <span class="text-[10px] text-gray-400">${escapeHtml(termos.substring(0, 30))}</span>
            </td>
        </tr>`;
    });
    
    if (rankingLoaded <= RANKING_PAGE_SIZE) {
        tbody.innerHTML = html;
    } else {
        tbody.insertAdjacentHTML('beforeend', html);
    }
    
    // Add load more button if there are more articles
    const loadMoreRow = document.getElementById('load-more-row');
    if (loadMoreRow) loadMoreRow.remove();
    
    if (rankingLoaded < articles.length) {
        const tr = document.createElement('tr');
        tr.id = 'load-more-row';
        tr.innerHTML = '<td colspan="6" class="text-center py-4"><button onclick="loadMoreRanking()" class="px-6 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm font-medium shadow">📥 Carregar mais ' + Math.min(RANKING_PAGE_SIZE, articles.length - rankingLoaded) + ' artigos (' + articles.length + ' total)</button></td>';
        tbody.appendChild(tr);
    }
}

function loadMoreRanking() {
    rankingLoaded += RANKING_PAGE_SIZE;
    renderRankingPage();
    // Scroll to where new items were added
    const btn = document.getElementById('load-more-row');
    if (btn) btn.scrollIntoView({ behavior: 'smooth', block: 'start' });
}


function showAbstract(article) {
    if (typeof article === 'number' || typeof article === 'string') {
        const idx = parseInt(article);
        article = GLOBAL_ARTICLES[idx];
    }
    if (!article) return;
    const modal = $('abstract-modal');
    const backdrop = $('modal-backdrop');
    if (!modal || !backdrop) return;
    
    $('modal-title').textContent = article.title || 'Sem título';
    $('modal-authors').textContent = article.author || 'Autor desconhecido';
    $('modal-year').textContent = article.year || '—';
    $('modal-doi').textContent = article.DOI || 'N/A';
    $('modal-journal').textContent = article.journal || 'N/A';
    $('modal-citations').textContent = article.Citacoes || 0;
    $('modal-score').textContent = (article.Score_Final || 0).toFixed(4);
    
    const abstractText = article.abstract || 'Resumo não disponível.';
    $('modal-abstract').textContent = abstractText;
    
    // Store for translation
    $('modal-abstract').dataset.original = abstractText;
    
    const dec = article.Decisao_IA || '';
    const decClass = dec === 'INCLUIR' ? 'badge-incluir' : dec === 'EXCLUIR' ? 'badge-excluir' : dec === 'REVISAR' ? 'badge-revisar' : 'badge-pendente';
    $('modal-decision').innerHTML = dec ? `<span class="px-3 py-1 rounded text-sm font-medium ${decClass}">${dec}</span>` : '<span class="text-gray-400">Pendente</span>';
    
    $('modal-reason').textContent = article.Motivo_IA || 'Nenhum motivo registrado.';
    
    // Store article for override
    $('modal-article-idx').value = article.index || '';
    
    modal.classList.remove('hidden');
    backdrop.classList.remove('hidden');
    document.body.style.overflow = 'hidden';
}

function closeAbstractModal() {
    $('abstract-modal')?.classList.add('hidden');
    $('modal-backdrop')?.classList.add('hidden');
    document.body.style.overflow = '';
}

function overrideDecision(newDecision) {
    const idx = $('modal-article-idx')?.value;
    if (!idx) return;
    // Store override but don't update server yet
    toast(`Decisão alterada para: ${newDecision}`);
    closeAbstractModal();
}

async function translateAbstract() {
    const btn = $('translate-btn');
    const abstractEl = $('modal-abstract');
    if (!abstractEl) return;
    
    const original = abstractEl.dataset.original || abstractEl.textContent;
    if (!original || original.length < 20) {
        toast('Resumo muito curto para traduzir', 'warning');
        return;
    }
    
    loading(btn, true);
    try {
        const data = await apiCall('/api/translate', {
            text: original,
            target_language: $('ai-language')?.value === 'en' ? 'português' : 'inglês',
            provider: $('ai-provider')?.value || 'ollama',
            model: $('ai-model')?.value || 'llama3',
            endpoint: $('ai-endpoint')?.value || '',
            api_key: $('ai-api-key')?.value || '',
        });
        abstractEl.textContent = data.translated_text || original;
        toast('Tradução concluída!');
    } catch (err) {
        toast(err.message, 'error');
    } finally {
        loading(btn, false);
    }
}


function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}


// ──────────────────────────────────────────────
// PASSO 5 — TRIAGEM IA
// ──────────────────────────────────────────────

function updateScreeningView() {
    // Verifica se já tem resultados de IA
    if (STATE.screeningResults && STATE.screeningResults.length) {
        renderScreeningResults(STATE.screeningResults);
    }
}

async function startScreening() {
    savePicoConfig();
    
    const btn = $('start-llm-btn');
    loading(btn, true);
    
    const provider = $('ai-provider')?.value || STATE.config.provider;
    const model = $('ai-model')?.value || STATE.config.model;
    const apiKey = $('ai-api-key')?.value || '';
    const endpoint = $('ai-endpoint')?.value || '';
    const temperature = parseFloat($('ai-temperature')?.value || 0.1);
    const language = $('ai-language')?.value || 'pt-br';
    
    show('llm-progress-container');
    $('llm-status-text').textContent = '🔄 Iniciando triagem...';
    
    try {
        // Try SSE streaming first
        const response = await fetch('/api/screening-stream', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                session_id: STATE.sessionId,
                provider,
                model,
                api_key: apiKey,
                endpoint,
                question: STATE.config.question,
                criterios_inclusao: STATE.config.criteriosInclusao,
                criterios_exclusao: STATE.config.criteriosExclusao,
                temperature,
                language,
            })
        });
        
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        STATE.screeningResults = [];
        
        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            
            const chunk = decoder.decode(value, { stream: true });
            const lines = chunk.split('\n');
            
            for (const line of lines) {
                if (line.startsWith('data: ')) {
                    try {
                        const data = JSON.parse(line.substring(6));
                        
                        if (data.type === 'start') {
                            $('llm-status-text').textContent = `🤖 Triando ${data.total} artigos...`;
                            $('llm-counter').textContent = `0 / ${data.total}`;
                        } else if (data.type === 'progress') {
                            const pct = ((data.current / data.total) * 100).toFixed(0);
                            $('llm-progress-bar').style.width = `${pct}%`;
                            $('llm-counter').textContent = `${data.current} / ${data.total}`;
                            $('llm-current-title').textContent = data.title;
                            
                            STATE.screeningResults.push(data);
                            renderScreeningResults(STATE.screeningResults);
                        } else if (data.type === 'complete') {
                            $('llm-status-text').textContent = '✅ Triagem concluída!';
                            $('llm-progress-bar').style.width = '100%';
                            
                            const cont = data.contagem || {};
                            toast(`✅ Triagem finalizada: ${cont.INCLUIR || 0} incluídos, ${cont.EXCLUIR || 0} excluídos, ${cont.REVISAR || 0} revisar`);
                            
                            $('step5-next')?.classList.remove('hidden');
                        }
                    } catch (e) {}
                }
            }
        }
        
    } catch (err) {
        // Fallback: try non-streaming
        try {
            const data = await apiCall('/api/screening', {
                provider,
                model,
                api_key: apiKey,
                endpoint,
                question: STATE.config.question,
                criterios_inclusao: STATE.config.criteriosInclusao,
                criterios_exclusao: STATE.config.criteriosExclusao,
                temperature,
                language,
            });
            
            STATE.screeningResults = data.resultados || [];
            renderScreeningResults(STATE.screeningResults);
            
            const cont = data.contagem || {};
            toast(`✅ Triagem: ${cont.INCLUIR || 0} incluídos, ${cont.EXCLUIR || 0} excluídos`);
            
            $('step5-next')?.classList.remove('hidden');
        } catch (err2) {
            toast(err2.message, 'error');
        }
    } finally {
        loading(btn, false);
    }
}

function renderScreeningResults(results) {
    const tbody = $('screening-table-body');
    if (!tbody) return;
    
    const grouped = {};
    results.forEach(r => {
        const d = r.decisao || 'PENDENTE';
        if (!grouped[d]) grouped[d] = [];
        grouped[d].push(r);
    });
    
    const order = ['INCLUIR', 'REVISAR', 'EXCLUIR', 'PENDENTE'];
    let html = '';
    
    order.forEach(dec => {
        if (!grouped[dec]) return;
        grouped[dec].forEach((r, i) => {
            const decClass = dec === 'INCLUIR' ? 'badge-incluir' : dec === 'EXCLUIR' ? 'badge-excluir' : dec === 'REVISAR' ? 'badge-revisar' : 'badge-pendente';
            html += `<tr class="hover:bg-gray-50 cursor-pointer" onclick="showAbstract(results.find(a => a.index === ${r.index}))">
                <td class="px-3 py-2 text-xs text-gray-400">${r.index + 1}</td>
                <td class="px-3 py-2"><span class="px-2 py-1 rounded text-xs font-medium ${decClass}">${dec}</span></td>
                <td class="px-3 py-2 text-sm">${escapeHtml(r.title || '').substring(0, 80)}</td>
                <td class="px-3 py-2 text-xs text-gray-600 max-w-xs">${escapeHtml(r.motivo || '')}</td>
            </tr>`;
        });
        
        if (Object.keys(grouped).length > 1) {
            html += `<tr><td colspan="4" class="border-t-2 border-gray-200"></td></tr>`;
        }
    });
    
    tbody.innerHTML = html || '<tr><td colspan="4" class="text-center text-gray-400 py-8">Nenhum resultado de triagem</td></tr>';
}


// ──────────────────────────────────────────────
// PASSO 6 — PRISMA & EXPORTAÇÃO
// ──────────────────────────────────────────────

async function renderPRISMA() {
    try {
        const data = await apiCall('/api/summary');
        const prisma = data.prisma || {};
        const stats = data.stats || {};
        
        // Stats cards
        $('prisma-identified').textContent = stats.total || 0;
        $('prisma-screened').textContent = prisma.registros_triados || 0;
        $('prisma-included').textContent = prisma.estudos_incluidos_revisao || '—';
        $('prisma-excluded').textContent = prisma.registros_excluidos || '—';
        
        // PRISMA details
        $('prisma-details').classList.remove('hidden');
        
        // AI decisions breakdown
        const decisoes = stats.decisoes_ia || {};
        const decHtml = Object.entries(decisoes).map(([k, v]) => 
            `<div class="flex justify-between items-center">
                <span class="px-2 py-1 rounded text-sm font-medium 
                    ${k === 'INCLUIR' ? 'badge-incluir' : k === 'EXCLUIR' ? 'badge-excluir' : k === 'REVISAR' ? 'badge-revisar' : 'badge-pendente'}">${k}</span>
                <span class="font-bold text-lg">${v}</span>
            </div>`
        ).join('');
        $('decisions-breakdown').innerHTML = decHtml || '<div class="text-gray-400">Nenhuma decisão registrada</div>';
        
    } catch (err) {
        console.error('PRISMA error:', err);
    }
}

async function exportData(format) {
    try {
        const resp = await fetch(`/api/export/${format}?session_id=${STATE.sessionId || ''}`);
        if (!resp.ok) throw new Error('Falha na exportação');
        
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `smart_reviewer.${format}`;
        a.click();
        URL.revokeObjectURL(url);
        
        toast(`📥 Exportado como ${format.toUpperCase()}`);
    } catch (err) {
        toast(err.message, 'error');
    }
}

async function compareRayyan() {
    const input = $('rayyan-upload');
    if (!input || !input.files[0]) {
        toast('Selecione um arquivo CSV do Rayyan', 'warning');
        return;
    }
    
    try {
        const text = await input.files[0].text();
        const data = await apiCall('/api/compare', { rayyan_csv: text });
        
        const kappa = data.kappa?.kappa || 0;
        const metrics = data.metrics_include || {};
        
        // Show results
        $('audit-stats').classList.remove('hidden');
        $('kappa-value').textContent = kappa.toFixed(3);
        $('kappa-interpretation').textContent = data.kappa?.interpretation || '';
        $('f1-value').textContent = (metrics.f1_score || 0).toFixed(3);
        $('precision-value').textContent = (metrics.precision || 0).toFixed(3);
        $('recall-value').textContent = (metrics.recall || 0).toFixed(3);
        $('total-compared').textContent = data.total_valido || 0;
        
        toast(`Kappa: ${kappa.toFixed(3)} — ${data.kappa?.interpretation || ''}`);
        
    } catch (err) {
        toast(err.message, 'error');
    }
}


// ──────────────────────────────────────────────
// INIT
// ──────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', function() {
    // Create session
    fetch('/api/session')
        .then(r => r.json())
        .then(d => { STATE.sessionId = d.session_id; })
        .catch(() => {});
    
    initStepNav();
    initStep1();
    updateStepUI();
    
    // Next button
    $('next-btn')?.addEventListener('click', () => {
        if (STATE.currentStep === 3) savePicoConfig();
        if (STATE.currentStep === 4) savePicoConfig();
        goToStep(STATE.currentStep + 1);
    });
    
    // Previous button
    $('prev-btn')?.addEventListener('click', () => {
        goToStep(STATE.currentStep - 1);
    });
    
    // Scoring
    ['alpha', 'beta', 'gamma'].forEach(w => {
        const el = $(`weight-${w}`);
        if (el) el.addEventListener('input', () => updateWeightDisplay(w));
    });
    
    $('reset-weights-btn')?.addEventListener('click', resetWeights);
    $('run-ranking-btn')?.addEventListener('click', runRanking);
    $('start-llm-btn')?.addEventListener('click', startScreening);
    $('test-llm-btn')?.addEventListener('click', testLLM);
    $('fetch-citations-btn')?.addEventListener('click', fetchCitations);
    
    // Export buttons
    document.querySelectorAll('[data-export]').forEach(btn => {
        btn.addEventListener('click', () => exportData(btn.dataset.export));
    });
    
    // Compare Rayyan
    $('compare-rayyan-btn')?.addEventListener('click', compareRayyan);
    
    // Generate prompt preview when fields change
    ['pico-question', 'inc-1', 'inc-2', 'inc-3', 'exc-1', 'exc-2', 'exc-3'].forEach(id => {
        $(id)?.addEventListener('input', generatePromptPreview);
    });
    
    console.log('🔬 Smart Reviewer 2.0 inicializado');
    console.log(`📡 Sessão: ${STATE.sessionId || 'nova'}`);
});
