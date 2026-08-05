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
// CRITÉRIOS DINÂMICOS (INCLUSÃO / EXCLUSÃO)
// ──────────────────────────────────────────────

function addCriteria(type) {
    const listId = type === 'inclusion' ? 'inclusion-list' : 'exclusion-list';
    const list = $(listId);
    if (!list) return;
    
    const count = list.children.length + 1;
    const colorClass = type === 'inclusion' ? 'green' : 'red';
    const placeholder = type === 'inclusion' ? 'Critério de inclusão' : 'Critério de exclusão';
    
    const div = document.createElement('div');
    div.className = 'flex gap-2 items-start';
    div.innerHTML = `
        <input type="text" 
               class="criteria-${type} flex-1 border border-${colorClass}-200 p-2.5 text-sm rounded-lg focus:ring-2 focus:ring-${colorClass}-500 focus:border-transparent" 
               placeholder="${placeholder} ${count}">
        <button type="button" 
                onclick="removeCriteria(this)" 
                class="w-7 h-7 rounded-full bg-gray-300 hover:bg-gray-400 text-white text-sm font-bold flex items-center justify-center flex-shrink-0 transition-colors mt-0.5" 
                title="Remover">×</button>
    `;
    list.appendChild(div);
    
    // Foca no novo campo
    const input = div.querySelector('input');
    if (input) setTimeout(() => input.focus(), 50);
}

function removeCriteria(btn) {
    const list = btn.closest('[id$="-list"]');
    btn.parentElement.remove();
    // Se ficar vazio, adiciona um campo
    if (list && list.children.length === 0) {
        const type = list.id === 'inclusion-list' ? 'inclusion' : 'exclusion';
        addCriteria(type);
    }
}

function initCriteriaLists() {
    // Inicializa com campos vazios ou carregados do STATE
    ['inclusion', 'exclusion'].forEach(type => {
        const listId = type + '-list';
        const list = $(listId);
        if (!list) return;
        list.innerHTML = '';
        
        const saved = type === 'inclusion' 
            ? STATE.config.criteriosInclusao 
            : STATE.config.criteriosExclusao;
        
        if (saved && saved.length > 0) {
            saved.forEach(val => {
                addCriteria(type);
                const inputs = list.querySelectorAll('input');
                const lastInput = inputs[inputs.length - 1];
                if (lastInput) lastInput.value = val;
            });
        } else {
            // Pelo menos 1 campo vazio
            addCriteria(type);
        }
    });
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
        { id: 4, label: '🔍 Triagem' },
        { id: 5, label: '📊 Ranking' },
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
    if (step === 4) updateScreeningView();
    if (step === 5) refreshRanking();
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

function renderImportDashboard(parsingLog, stats) {
    const dashboard = $('import-dashboard');
    if (!dashboard) return;
    
    // Limpa conteúdo anterior, preservando o container de progresso de citações
    const progressDiv = $('citations-progress');
    dashboard.innerHTML = '';
    if (progressDiv) dashboard.appendChild(progressDiv);
    
    // Painel principal
    const panel = document.createElement('div');
    panel.className = 'bg-white border rounded-xl p-4 space-y-3 shadow-sm';
    
    // Parse do log
    const files = [];
    let currentFile = null;
    let duplicates = 0;
    let rawTotal = 0;
    
    (parsingLog || []).forEach(line => {
        const fileMatch = line.match(/Arquivo ['"]([^'"]+)['"] detectado como:\s*(\w+)/i);
        if (fileMatch) {
            currentFile = { name: fileMatch[1], format: fileMatch[2], count: 0 };
            files.push(currentFile);
            return;
        }
        
        const recordsMatch = line.match(/→\s*(\d+)\s+registros?\s+extraídos?/i);
        if (recordsMatch && currentFile) {
            const count = parseInt(recordsMatch[1], 10);
            currentFile.count = count;
            rawTotal += count;
            return;
        }
        
        const dupMatch = line.match(/(?:🧹\s*)?(\d+)\s+duplicatas?\s+removidas?/i);
        if (dupMatch) {
            duplicates = parseInt(dupMatch[1], 10);
        }
    });
    
    const uniqueTotal = Math.max(0, rawTotal - duplicates);
    
    // Cabeçalho
    const header = document.createElement('div');
    header.className = 'font-bold text-gray-800 flex items-center gap-2';
    header.innerHTML = '<span>📊</span> Painel de Importação';
    panel.appendChild(header);
    
    // Lista de arquivos
    const logContainer = document.createElement('div');
    logContainer.className = 'space-y-1';
    logContainer.id = 'import-log';
    
    files.forEach(file => {
        const row = document.createElement('div');
        row.className = 'flex justify-between text-sm text-gray-700 bg-gray-50 rounded px-3 py-1.5';
        row.innerHTML = `
            <span>📄 ${escapeHtml(file.name)} <span class="text-gray-400">(${escapeHtml(file.format)})</span></span>
            <span class="font-mono font-medium">${file.count} registros</span>
        `;
        logContainer.appendChild(row);
    });
    
    if (files.length === 0) {
        const empty = document.createElement('div');
        empty.className = 'text-sm text-gray-500 italic';
        empty.textContent = 'Nenhum detalhe de parsing disponível.';
        logContainer.appendChild(empty);
    }
    
    panel.appendChild(logContainer);
    
    // Resumo
    const summary = document.createElement('div');
    summary.className = 'border-t pt-2 space-y-1';
    summary.innerHTML = `
        <div class="flex justify-between text-sm">
            <span class="text-gray-500">Total bruto:</span>
            <span class="font-mono font-medium">${rawTotal} artigos</span>
        </div>
        <div class="flex justify-between text-sm text-amber-600">
            <span>🧹 Duplicatas removidas:</span>
            <span class="font-mono font-medium">${duplicates}</span>
        </div>
        <div class="flex justify-between text-sm font-bold text-green-700">
            <span>✅ Total único:</span>
            <span class="font-mono">${uniqueTotal} artigos</span>
        </div>
    `;
    panel.appendChild(summary);
    
    // Stats extras
    const statsRow = document.createElement('div');
    statsRow.className = 'border-t pt-2 flex gap-4 text-xs text-gray-500';
    statsRow.innerHTML = `
        <span>📊 ${stats?.com_abstract || 0} com resumo</span>
        <span>🔗 ${stats?.com_doi || 0} com DOI</span>
    `;
    panel.appendChild(statsRow);
    
    // Insere o painel antes do progresso de citacoes
    if (progressDiv) {
        dashboard.insertBefore(panel, progressDiv);
    } else {
        dashboard.appendChild(panel);
    }
    dashboard.classList.remove('hidden');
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
        renderImportDashboard(data.parsing_log, data.stats);
        
        // Habilita botões
        $('fetch-citations-btn')?.classList.remove('hidden');
        $('step1-next')?.classList.remove('hidden');
        
        // Busca citações automaticamente em background
        fetchCitations(true);
        
        STATE.articles = data.preview || [];
        
    } catch (err) {
        toast(err.message || 'Erro ao fazer upload', 'error');
    } finally {
        loading(btn, false);
    }
}

// AbortController global para cancelar streams anteriores
let _citationsAbortController = null;

async function fetchCitations(silent = false) {
    const btn = $('fetch-citations-btn');
    if (!silent) loading(btn, true);
    
    // Cancela stream anterior se existir
    if (_citationsAbortController) {
        _citationsAbortController.abort();
    }
    _citationsAbortController = new AbortController();
    
    const progressDiv = $('citations-progress');
    if (progressDiv) progressDiv.classList.remove('hidden');
    
    let totalCitations = 0;
    let foundArticles = 0;
    let totalArticles = 0;
    
    try {
        const response = await fetch('/api/citations-stream', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                session_id: STATE.sessionId,
                email: 'pesquisador@exemplo.com'
            }),
            signal: _citationsAbortController.signal
        });
        
        if (!response.ok) {
            const errText = await response.text();
            let errMsg = `Erro ${response.status}`;
            try {
                const errJson = JSON.parse(errText);
                errMsg = errJson.detail || errMsg;
            } catch (_) {}
            throw new Error(errMsg);
        }
        
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        
        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            // Ultima linha pode estar incompleta (chunk boundary)
            buffer = lines.pop() || '';
            
            for (const line of lines) {
                if (!line.startsWith('data: ')) continue;
                
                try {
                    const data = JSON.parse(line.substring(6));
                    
                    if (data.type === 'start') {
                        totalArticles = data.total_dois || 0;
                        if (progressDiv) progressDiv.classList.remove('hidden');
                    } else if (data.type === 'progress') {
                        totalArticles = data.total || totalArticles;
                        totalCitations += (data.citations || 0);
                        foundArticles = data.found_count || foundArticles;
                        
                        const pct = totalArticles > 0 ? (data.current / totalArticles * 100).toFixed(0) : 0;
                        const bar = $('citations-bar');
                        if (bar) bar.value = pct;
                        
                        const counter = $('citations-counter');
                        if (counter) counter.textContent = `${data.current} / ${totalArticles}`;
                        
                        const found = $('citations-found');
                        if (found) found.textContent = `${foundArticles} artigos · ${totalCitations} citações`;
                    } else if (data.type === 'complete') {
                        totalCitations = data.total_citations || totalCitations;
                        foundArticles = data.with_citations || foundArticles;
                        totalArticles = data.total_dois || totalArticles;
                        
                        const bar = $('citations-bar');
                        if (bar) bar.value = 100;
                        
                        const counter = $('citations-counter');
                        if (counter) counter.textContent = `${totalArticles} / ${totalArticles}`;
                        
                        const found = $('citations-found');
                        if (found) found.textContent = `${foundArticles} artigos · ${totalCitations} citações`;
                        
                        if (btn) {
                            btn.innerHTML = `✅ Citações carregadas (${totalCitations})`;
                            btn.classList.remove('bg-amber-500', 'hover:bg-amber-600');
                            btn.classList.add('bg-green-600', 'hover:bg-green-700');
                        }
                        
                        if (!silent) {
                            toast(`📊 ${totalCitations} citações encontradas em ${foundArticles}/${totalArticles} artigos`);
                        }
                    }
                } catch (e) {
                    // Ignora linhas de dados malformadas
                }
            }
        }
    } catch (err) {
        if (err.name !== 'AbortError') {
            if (!silent) {
                toast(err.message, 'error');
            } else {
                console.warn('Busca de citacoes em background falhou:', err.message);
                // Atualiza botao para estado de erro mesmo em modo silent
                if (btn) {
                    btn.innerHTML = '⚠️ Buscar citações (falhou)';
                    btn.classList.remove('bg-amber-500', 'hover:bg-amber-600');
                    btn.classList.add('bg-red-500', 'hover:bg-red-600');
                }
            }
        }
    } finally {
        _citationsAbortController = null;
        if (!silent) loading(btn, false);
    }
}


// ──────────────────────────────────────────────
// PASSO 2 — CRITÉRIOS PICOS
// ──────────────────────────────────────────────

function loadPicoDefaults() {
    // Carrega valores salvos se existirem
    $('pico-question').value = STATE.config.question || '';
    
    // Inicializa listas dinâmicas de critérios
    initCriteriaLists();
    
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
    
    // Inclusion (dinâmico)
    STATE.config.criteriosInclusao = [];
    document.querySelectorAll('#inclusion-list input.criteria-inclusion').forEach(el => {
        const v = el.value.trim();
        if (v) STATE.config.criteriosInclusao.push(v);
    });
    
    // Exclusion (dinâmico)
    STATE.config.criteriosExclusao = [];
    document.querySelectorAll('#exclusion-list input.criteria-exclusion').forEach(el => {
        const v = el.value.trim();
        if (v) STATE.config.criteriosExclusao.push(v);
    })
    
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
        const isOpenCode = provider === 'opencode';
        const modelSelect = $('ai-model');

        const DEFAULT_MODEL_OPTIONS = `
            <option value="llama3">🦙 llama3</option>
            <option value="qwen3.5:9b">🦙 qwen3.5:9b</option>
            <option value="mistral">🦙 mistral</option>
            <option value="gemma3">🦙 gemma3</option>
            <option value="gpt-4">🤖 gpt-4</option>
            <option value="gpt-3.5-turbo">🤖 gpt-3.5-turbo</option>
            <option value="claude-sonnet-4">🧠 claude-sonnet-4</option>
            <option value="__manual__">✏️ Digitar manualmente...</option>
        `;
        const LOCAL_MODEL_OPTIONS = `
            <option value="llama3">🦙 llama3</option>
            <option value="qwen3.5:9b">🦙 qwen3.5:9b</option>
            <option value="mistral">🦙 mistral</option>
            <option value="gemma3">🦙 gemma3</option>
            <option value="__manual__">✏️ Digitar manualmente...</option>
        `;

        // OpenCode: usa CLI local, não precisa de endpoint nem API key
        if (isOpenCode) {
            $('api-key-group')?.classList.add('hidden');
            $('endpoint-group')?.classList.add('hidden');

            // ATUALIZAR select de modelos para OpenCode
            const modelSelect = $('ai-model');
            modelSelect.innerHTML = `
                <option value="opencode/deepseek-v4-pro">⚡ Go (deepseek-v4-pro)</option>
                <option value="opencode/deepseek-v4-flash-free" selected>⚡ Zen (deepseek-v4-flash-free)</option>
                <option value="__manual__">✏️ Digitar manualmente...</option>
            `;
            STATE.config.model = 'opencode/deepseek-v4-flash-free';
        }
        // Ollama: hide API key, show endpoint for localhost
        else if (isOllama) {
            $('api-key-group')?.classList.add('hidden');
            $('endpoint-group')?.classList.remove('hidden');
            $('ai-endpoint').value = STATE.config.endpoint || 'http://localhost:11434';
            modelSelect.innerHTML = LOCAL_MODEL_OPTIONS;
            detectModels();
        }
        // Other providers (openai, openrouter, anthropic): show API key, hide endpoint
        else {
            $('api-key-group')?.classList.remove('hidden');
            $('endpoint-group')?.classList.add('hidden');
            $('ai-endpoint').value = provider === 'openai' ? 'https://api.openai.com/v1'
                : provider === 'openrouter' ? 'https://openrouter.ai/api/v1'
                : '';
            modelSelect.innerHTML = DEFAULT_MODEL_OPTIONS;
        }
    });
    
    // Trigger initial state
    $('ai-provider')?.dispatchEvent(new Event('change'));
}

async function detectModels() {
    const provider = $('ai-provider')?.value;
    if (provider === 'opencode') return;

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
    document.querySelectorAll('#inclusion-list input.criteria-inclusion').forEach(el => {
        const v = el.value.trim();
        if (v) inc.push(`${inc.length + 1}. ${v}`);
    });
    document.querySelectorAll('#exclusion-list input.criteria-exclusion').forEach(el => {
        const v = el.value.trim();
        if (v) exc.push(`${exc.length + 1}. ${v}`);
    })
    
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
                            
                            $('step4-next')?.classList.remove('hidden');
                            
                            // Atualiza ranking automaticamente após triagem
                            refreshRankingAfterScreening();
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
            
            $('step4-next')?.classList.remove('hidden');
            refreshRankingAfterScreening();
        } catch (err2) {
            toast(err2.message, 'error');
        }
    } finally {
        loading(btn, false);
    }
}

/**
 * Atualiza o ranking automaticamente após a triagem IA concluir.
 * Usa os parâmetros de scoring salvos na sessão via /api/ranking/recalculate.
 */
async function refreshRankingAfterScreening() {
    try {
        const data = await apiCall('/api/ranking/recalculate');
        if (data.records && data.records.length > 0) {
            STATE.articles = data.records;
            renderRanking(STATE.articles);
            $('ranking-export-area')?.classList.remove('hidden');
            $('step5-next')?.classList.remove('hidden');
            console.log(`📊 Ranking atualizado automaticamente: ${data.total} artigos`);
        }
    } catch (err) {
        console.warn('Ranking auto-refresh failed:', err);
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
    // Prompt preview atualiza com qualquer mudança nos critérios (delegado via evento global)
    document.addEventListener('input', function(e) {
        if (e.target.matches('#pico-question, .criteria-inclusion, .criteria-exclusion')) {
            generatePromptPreview();
        }
    });
    
    console.log('🔬 Smart Reviewer 2.0 inicializado');
    console.log(`📡 Sessão: ${STATE.sessionId || 'nova'}`);
});
