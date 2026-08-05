"""
processor.py — Motor de Processamento, Parsing e Scoring do Smart Reviewer

Responsabilidades:
  - Parsing de arquivos RIS, BibTeX, CSV, PubMed XML
  - Deduplicação inteligente (DOI + título fuzzy)
  - Enriquecimento via Crossref/Semantic Scholar
  - Cálculo de scores com múltiplos métodos
  - Exportação nos formatos suportados
"""

import re
import io
import csv
import json
import math
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Optional
from difflib import SequenceMatcher

import pandas as pd
import numpy as np


# ──────────────────────────────────────────────
# CONSTANTES
# ──────────────────────────────────────────────
ANO_CORRENTE = datetime.now().year
FORMATOS_SUPORTADOS = {'.ris', '.bib', '.bibtex', '.csv', '.txt', '.xml', '.json'}
TAG_MAP_RIS = {
    'TI': 'title', 'T1': 'title', 'CT': 'title',
    'AU': 'author', 'A1': 'author',
    'AB': 'abstract', 'N2': 'abstract',
    'PY': 'year', 'Y1': 'year', 'Y2': 'year',
    'DO': 'DOI', 'UR': 'url',
    'T2': 'journal', 'JO': 'journal', 'JF': 'journal', 'JA': 'journal',
    'VL': 'volume', 'IS': 'issue', 'SP': 'pages_start', 'EP': 'pages_end',
    'TY': 'type', 'KW': 'keywords', 'PB': 'publisher',
    'SN': 'issn', 'M1': 'notes', 'N1': 'notes',
    'L1': 'pdf_url', 'L2': 'fulltext_url',
    'DA': 'date',
}


# ──────────────────────────────────────────────
# FUNÇÕES AUXILIARES
# ──────────────────────────────────────────────

def limpar_abstract(texto: str) -> str:
    """Remove tags HTML, quebras excessivas e normaliza espaços."""
    if not texto:
        return ""
    texto = re.sub(r'<[^>]+>', '', texto)
    texto = re.sub(r'\s+', ' ', texto)
    return texto.strip()


def similaridade_titulo(t1: str, t2: str) -> float:
    """Similaridade fuzzy entre dois títulos."""
    t1 = re.sub(r'[^a-z0-9\s]', '', t1.lower()).strip()
    t2 = re.sub(r'[^a-z0-9\s]', '', t2.lower()).strip()
    return SequenceMatcher(None, t1, t2).ratio()


def extrair_ano(texto: str) -> Optional[int]:
    """Extrai o primeiro ano de 4 dígitos de uma string."""
    if not texto:
        return None
    match = re.search(r'\b(19\d\d|20\d\d)\b', str(texto))
    return int(match.group(1)) if match else None


def normalizar_doi(doi: str) -> str:
    """Normaliza DOI removendo prefixos de URL."""
    if not doi:
        return ""
    doi = doi.strip().lower()
    if 'doi.org/' in doi:
        doi = doi.split('doi.org/')[-1]
    # Remove trailing punctuation
    doi = re.sub(r'[\.;,\s]+$', '', doi)
    return doi


# ──────────────────────────────────────────────
# PARSERS
# ──────────────────────────────────────────────

class RISParser:
    """Parser para arquivos no formato RIS."""

    @staticmethod
    def parse(texto: str) -> list[dict]:
        """Extrai registros de texto RIS bruto."""
        records = []
        # Separa blocos por TY ... ER
        blocos = re.split(r'\n(?=TY\s+-)', texto) if 'TY  -' in texto else [texto]
        
        for bloco in blocos:
            bloco = bloco.strip()
            if not bloco or 'TY  -' not in bloco:
                # Try older format without double space
                blocos_alt = re.split(r'\n(?=TY\s+)', texto)
                if len(blocos_alt) > 1:
                    continue
            
            rec = {}
            lines = bloco.split('\n')
            for line in lines:
                line = line.strip()
                # RIS format: TAG  - value
                match = re.match(r'^([A-Z0-9]{2,4})\s{2,}-\s+(.+)$', line)
                if not match:
                    match = re.match(r'^([A-Z0-9]{2,4})\s+-\s+(.+)$', line)
                if match:
                    tag = match.group(1).strip()
                    valor = match.group(2).strip()
                    campo = TAG_MAP_RIS.get(tag)
                    
                    if campo == 'author':
                        rec.setdefault('author_list', []).append(valor)
                    elif campo == 'keywords':
                        rec.setdefault('keywords_list', []).append(valor)
                    elif campo:
                        # Multiple values for some fields
                        if campo in ('title', 'abstract', 'DOI', 'url'):
                            rec[campo] = valor
                        elif campo == 'year':
                            ano = extrair_ano(valor)
                            if ano:
                                rec['year'] = ano
                        elif campo == 'notes':
                            # Extract citations count from M1/notes
                            cits = re.search(r'Citations?:\s*(\d+)', valor, re.IGNORECASE)
                            if cits:
                                rec['citations_raw'] = int(cits.group(1))
                        else:
                            rec[campo] = valor
            
            if 'title' in rec or 'author' in rec:
                # Build author string
                if 'author_list' in rec:
                    rec['author'] = ' and '.join(rec['author_list'])
                # Build keywords string
                if 'keywords_list' in rec:
                    rec['keywords'] = '; '.join(rec['keywords_list'])
                # Clean abstract
                if 'abstract' in rec:
                    rec['abstract'] = limpar_abstract(rec['abstract'])
                # Ensure year
                if 'year' not in rec:
                    rec['year'] = ANO_CORRENTE
                # Normalize DOI
                if 'DOI' in rec:
                    rec['DOI'] = normalizar_doi(rec['DOI'])
                
                records.append(rec)
        
        return records


class BibTeXParser:
    """Parser para arquivos no formato BibTeX (.bib)."""

    @staticmethod
    def _find_balanced_braces(text, start):
        """Encontra a chave de fechamento correspondente."""
        if text[start] != '{':
            return -1
        depth = 0
        for i in range(start, len(text)):
            if text[i] == '{':
                depth += 1
            elif text[i] == '}':
                depth -= 1
                if depth == 0:
                    return i
        return -1

    @staticmethod
    def parse(texto: str) -> list[dict]:
        """Extrai registros de texto BibTeX, lidando com chaves aninhadas."""
        records = []
        i = 0
        while i < len(texto):
            m = re.search(r'@(\w+)\s*\{', texto[i:])
            if not m:
                break
            entry_start = i + m.start()
            entry_type = m.group(1).lower()
            brace_pos = entry_start + len(m.group(0)) - 1

            # Extract key (up to first comma at brace level 0)
            j = brace_pos + 1
            key_chars = []
            depth = 0
            while j < len(texto):
                ch = texto[j]
                if ch == '{':
                    depth += 1
                elif ch == '}':
                    depth -= 1
                    if depth < 0:
                        break
                elif ch == ',' and depth == 0:
                    j += 1
                    break
                key_chars.append(ch)
                j += 1
            key = ''.join(key_chars).strip()
            if not key:
                i = j
                continue

            # Find closing brace for the whole entry
            entry_end = BibTeXParser._find_balanced_braces(texto, brace_pos)
            if entry_end == -1:
                i = j
                continue

            body = texto[j:entry_end]

            rec = {
                'type': entry_type,
                'bibkey': key,
            }

            # Extract fields: field = {value} or field = "value"
            # Using balanced brace counting for values
            fpos = 0
            while fpos < len(body):
                fm = re.search(r'(\w+)\s*=\s*', body[fpos:])
                if not fm:
                    break
                fname = fm.group(1).lower()
                vstart = fpos + fm.end()
                if vstart >= len(body):
                    break

                ch = body[vstart]
                if ch == '{':
                    end = BibTeXParser._find_balanced_braces(body, vstart)
                    if end == -1:
                        break
                    value = body[vstart+1:end]
                    next_pos = end + 1
                elif ch == '"':
                    end = body.find('"', vstart + 1)
                    if end == -1:
                        break
                    value = body[vstart+1:end]
                    next_pos = end + 1
                else:
                    end = body.find(',', vstart)
                    if end == -1:
                        value = body[vstart:].strip()
                        next_pos = len(body)
                    else:
                        value = body[vstart:end].strip()
                        next_pos = end + 1

                value = value.strip().strip('{}"').strip()

                mapping = {
                    'title': 'title', 'author': 'author', 'abstract': 'abstract',
                    'year': 'year', 'doi': 'DOI', 'url': 'url',
                    'journal': 'journal', 'booktitle': 'journal',
                    'volume': 'volume', 'number': 'issue', 'pages': 'pages',
                    'publisher': 'publisher', 'isbn': 'isbn', 'issn': 'issn',
                    'keywords': 'keywords', 'note': 'notes',
                }

                if fname == 'year':
                    ano = extrair_ano(value)
                    if ano:
                        rec['year'] = ano
                elif fname == 'author':
                    rec.setdefault('author_list', []).append(value)
                elif fname == 'keywords':
                    rec.setdefault('keywords_list', []).append(value)
                elif fname in mapping:
                    rec[mapping[fname]] = value

                fpos = next_pos

            if 'author_list' in rec:
                rec['author'] = ' and '.join(rec['author_list'])
            if 'keywords_list' in rec:
                rec['keywords'] = '; '.join(rec['keywords_list'])
            if 'year' not in rec:
                rec['year'] = ANO_CORRENTE
            if 'abstract' in rec:
                rec['abstract'] = limpar_abstract(rec['abstract'])
            if 'DOI' in rec:
                rec['DOI'] = normalizar_doi(rec['DOI'])

            records.append(rec)
            i = entry_end + 1

        return records


class CSVParser:
    """Parser para arquivos CSV com metadados."""

    @staticmethod
    def parse(texto: str) -> tuple[list[dict], list[str]]:
        """
        Tenta detectar colunas automaticamente.
        Retorna (records, colunas_nao_mapeadas).
        """
        reader = csv.DictReader(io.StringIO(texto))
        if not reader.fieldnames:
            return [], []
        
        rows = list(reader)
        if not rows:
            return [], []
        
        # Mapa de colunas conhecidas (case-insensitive)
        col_map = {}
        col_unknown = []
        synonyms = {
            'title': ['title', 'titulo', 'título', 'article title', 'articletitle', 'ti', 'name'],
            'author': ['author', 'authors', 'autor', 'autores', 'au', 'creator', 'creators'],
            'abstract': ['abstract', 'resumo', 'ab', 'summary', 'description'],
            'year': ['year', 'ano', 'year published', 'publication year', 'py', 'date', 'publication date'],
            'DOI': ['doi', 'digital object identifier', 'identifier', 'id'],
            'journal': ['journal', 'journal name', 'source', 'publication', 'container', 'periodico', 'periódico'],
            'volume': ['volume', 'vol', 'vl'],
            'issue': ['issue', 'number', 'is', 'no', 'edition'],
            'pages': ['pages', 'page', 'pg', 'sp', 'start page', 'end page'],
            'url': ['url', 'link', 'uri', 'full text link'],
            'keywords': ['keywords', 'keyword', 'palavras-chave', 'palavras chave', 'kw', 'subject', 'subjects'],
            'publisher': ['publisher', 'editora', 'pb'],
            'issn': ['issn', 'issn number'],
            'isbn': ['isbn', 'isbn number'],
            'citations': ['citations', 'cited by', 'citacoes', 'citações', 'times cited', 'ncited'],
        }
        
        for col in reader.fieldnames:
            col_clean = col.strip().lower()
            mapped = False
            for target, variants in synonyms.items():
                if col_clean in variants or col_clean.replace(' ', '') in variants:
                    col_map[col] = target
                    mapped = True
                    break
            if not mapped:
                col_unknown.append(col)
        
        records = []
        for row in rows:
            rec = {}
            for orig_col, value in row.items():
                if orig_col in col_map:
                    target = col_map[orig_col]
                    if target == 'year':
                        ano = extrair_ano(value)
                        if ano:
                            rec['year'] = ano
                    elif target == 'citations':
                        try:
                            rec['citations_raw'] = int(re.sub(r'[^\d]', '', str(value)))
                        except (ValueError, TypeError):
                            pass
                    else:
                        rec[target] = value.strip() if value else value
            
            # Ensure required fields
            if 'year' not in rec:
                rec['year'] = ANO_CORRENTE
            if 'abstract' in rec:
                rec['abstract'] = limpar_abstract(rec['abstract'])
            if 'DOI' in rec:
                rec['DOI'] = normalizar_doi(rec['DOI'])
            if 'title' in rec:
                rec['title'] = rec['title'].strip()
            
            if 'title' in rec and rec['title']:
                records.append(rec)
        
        return records, col_unknown


class PubMedXMLParser:
    """Parser para arquivos PubMed XML (.xml / .txt)."""

    @staticmethod
    def parse(texto: str) -> list[dict]:
        """Extrai registros de PubMed XML."""
        records = []
        try:
            root = ET.fromstring(texto)
        except ET.ParseError:
            # Try with namespace
            texto = re.sub(r'\sxmlns[^=]*="[^"]*"', '', texto)
            try:
                root = ET.fromstring(texto)
            except ET.ParseError:
                return records
        
        # Handle PubmedArticleSet
        articles = root.findall('.//PubmedArticle')
        if not articles:
            articles = root.findall('.//Article')
        
        for article in articles:
            rec = {}
            
            # Title
            title_el = article.find('.//ArticleTitle')
            if title_el is not None and title_el.text:
                rec['title'] = title_el.text.strip()
            
            # Abstract
            abs_parts = []
            for abs_el in article.findall('.//AbstractText'):
                if abs_el.text:
                    abs_parts.append(abs_el.text.strip())
            if abs_parts:
                rec['abstract'] = ' '.join(abs_parts)
            
            # Authors
            authors = []
            for author_el in article.findall('.//Author'):
                last = author_el.find('LastName')
                fore = author_el.find('ForeName')
                if last is not None:
                    name = last.text or ''
                    if fore is not None and fore.text:
                        name += ', ' + fore.text
                    authors.append(name)
            if authors:
                rec['author'] = ' and '.join(authors)
            
            # Year
            year_el = article.find('.//PubDate/Year')
            if year_el is not None and year_el.text:
                rec['year'] = int(year_el.text)
            else:
                medline_date = article.find('.//PubDate/MedlineDate')
                if medline_date is not None and medline_date.text:
                    ano = extrair_ano(medline_date.text)
                    if ano:
                        rec['year'] = ano
            
            # Journal
            journal_el = article.find('.//Journal/Title')
            if journal_el is not None and journal_el.text:
                rec['journal'] = journal_el.text.strip()
            
            # Volume/Issue/Pages
            vol_el = article.find('.//Journal/JournalIssue/Volume')
            if vol_el is not None and vol_el.text:
                rec['volume'] = vol_el.text.strip()
            iss_el = article.find('.//Journal/JournalIssue/Issue')
            if iss_el is not None and iss_el.text:
                rec['issue'] = iss_el.text.strip()
            pages_el = article.find('.//Pagination/MedlinePgn')
            if pages_el is not None and pages_el.text:
                rec['pages'] = pages_el.text.strip()
            
            # DOI
            for eid in article.findall('.//ArticleId'):
                if eid.get('IdType') == 'doi' and eid.text:
                    rec['DOI'] = normalizar_doi(eid.text)
                    break
            
            # PMID
            pmid_el = article.find('.//PMID')
            if pmid_el is not None and pmid_el.text:
                rec['pmid'] = pmid_el.text.strip()
            
            # Keywords
            kwds = []
            for kw in article.findall('.//Keyword'):
                if kw.text:
                    kwds.append(kw.text.strip())
            if kwds:
                rec['keywords'] = '; '.join(kwds)
            
            if 'year' not in rec:
                rec['year'] = ANO_CORRENTE
            if 'abstract' in rec:
                rec['abstract'] = limpar_abstract(rec['abstract'])
            
            if 'title' in rec and rec['title']:
                records.append(rec)
        
        return records


# ──────────────────────────────────────────────
# PROCESSADOR PRINCIPAL
# ──────────────────────────────────────────────

class LiteratureProcessor:
    """
    Processador central: parsing, deduplicação, scoring e exportação.
    """

    def __init__(self):
        self.df: pd.DataFrame = pd.DataFrame()
        self.records: list[dict] = []
        self.parsing_log: list[str] = []
        self.weights = {'alpha': 0.4, 'beta': 0.3, 'gamma': 0.3}
        self._max_k_tema = 1.0
        self._max_idade = 1
        self._min_idade = 0
        self._denominador_recencia = 1.0
        self._max_log_cit = 1.0

    # ── PARSING ──

    def identify_format(self, filename: str, content: str) -> str:
        """Identifica o formato do arquivo pelo conteúdo e extensão."""
        ext = '.' + filename.lower().split('.')[-1] if '.' in filename else ''
        
        # Content-based detection
        if 'TY  -' in content[:200] or re.search(r'TY\s+-', content[:200]):
            return 'ris'
        if content.strip().startswith('@') and '{' in content[:100]:
            return 'bibtex'
        # Scopus BibTeX starts with "Scopus\nEXPORT DATE" then @CONFERENCE
        if '@' in content[:200] and '{' in content[:200]:
            return 'bibtex'
        if content.strip().startswith('<?xml') or '<PubmedArticle' in content[:500]:
            return 'pubmed'
        if ext == '.csv' or ',' in content[:200]:
            return 'csv'
        if ext == '.json':
            return 'json'
        
        # Fallback by extension
        if ext in ('.ris',):
            return 'ris'
        if ext in ('.bib', '.bibtex'):
            return 'bibtex'
        if ext in ('.csv',):
            return 'csv'
        if ext in ('.txt', '.xml'):
            return 'pubmed'
        
        return 'unknown'

    def parse_content(self, content: str, filename: str = "unknown") -> list[dict]:
        """Parseia conteúdo de acordo com o formato detectado."""
        fmt = self.identify_format(filename, content)
        self.parsing_log.append(f"📄 Arquivo '{filename}' detectado como: {fmt}")
        
        records = []
        if fmt == 'ris':
            records = RISParser.parse(content)
        elif fmt == 'bibtex':
            records = BibTeXParser.parse(content)
        elif fmt == 'pubmed':
            records = PubMedXMLParser.parse(content)
        elif fmt == 'csv':
            records, unknown_cols = CSVParser.parse(content)
            if unknown_cols:
                self.parsing_log.append(f"Colunas não mapeadas no CSV: {', '.join(unknown_cols[:10])}")
        elif fmt == 'json':
            try:
                data = json.loads(content)
                if isinstance(data, list):
                    records = data
                elif isinstance(data, dict) and 'articles' in data:
                    records = data['articles']
                elif isinstance(data, dict) and 'results' in data:
                    records = data['results']
            except json.JSONDecodeError:
                self.parsing_log.append(f"Erro: JSON inválido em '{filename}'")
        
        self.parsing_log.append(f"  → {len(records)} registros extraídos")
        return records

    def load_files(self, files_content: list[tuple[str, str]]) -> int:
        """
        Carrega múltiplos arquivos e faz MERGE com dados existentes.
        files_content: lista de (filename, content_string)
        Retorna número de registros únicos após deduplicação.
        """
        all_records = []
        for filename, content in files_content:
            records = self.parse_content(content, filename)
            all_records.extend(records)
        
        if not all_records:
            self.parsing_log.append("  → Nenhum registro extraído deste arquivo.")
            return len(self.df) if not self.df.empty else 0
        
        # Merge com dados existentes
        if not self.df.empty:
            existing = self.df.to_dict(orient='records')
            all_records = existing + all_records
            self.parsing_log.append(f"  → Merge com {len(existing)} registros existentes")
        
        df = pd.DataFrame(all_records)
        if df.empty:
            self.parsing_log.append("  → Nenhum registro extraído deste arquivo.")
            if self.df.empty:
                self.records = []
            return len(self.df) if not self.df.empty else 0
        
        # Garante colunas obrigatórias
        for col in ['title', 'author', 'year', 'abstract', 'DOI', 'journal']:
            if col not in df.columns:
                df[col] = ''
        
        df['year'] = pd.to_numeric(df['year'], errors='coerce').fillna(ANO_CORRENTE).astype(int)
        
        # Preenche citacoes
        if 'citations_raw' in df.columns:
            df['Citacoes'] = pd.to_numeric(df['citations_raw'], errors='coerce').fillna(0).astype(int)
        else:
            df['Citacoes'] = 0
        
        # Remove colunas auxiliares
        for col in ['citations_raw', 'author_list', 'keywords_list', 'bibkey']:
            if col in df.columns:
                df = df.drop(columns=[col])
        
        # Colunas padrao
        for col in ['Score', 'Score_Final', 'Termos_Encontrados_Titulo', 'Termos_Encontrados_Resumo',
                     'Decisao_IA', 'Motivo_IA', 'fonte']:
            if col not in df.columns:
                df[col] = '' if col in ('Termos_Encontrados_Titulo', 'Termos_Encontrados_Resumo', 'Decisao_IA', 'Motivo_IA', 'fonte') else 0.0
        
        # Deduplicacao inteligente
        df = self._deduplicate(df)
        
        self.df = df.reset_index(drop=True)
        self.records = self.df.to_dict(orient='records')
        return len(self.df)

    def _deduplicate(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Deduplicação: primeiro por DOI, depois por similaridade de título.
        """
        n_before = len(df)
        
        # Marca quem tem DOI válido
        has_doi = df['DOI'].astype(str).str.len() > 3
        
        # Passo 1: Deduplicação por DOI
        doi_groups = df[has_doi].groupby('DOI')
        keep_indices = []
        seen_dois = set()
        
        for doi, group in doi_groups:
            if doi in seen_dois:
                continue
            seen_dois.add(doi)
            # Keep the one with the most info (abstract + citations)
            best_idx = group.index[0]
            best_score = 0
            for idx in group.index:
                row = df.loc[idx]
                score = (len(str(row.get('abstract', ''))) + 
                         10 * int(row.get('Citacoes', 0)))
                if score > best_score:
                    best_score = score
                    best_idx = idx
            keep_indices.append(best_idx)
        
        # Add records without DOI
        no_doi = df[~has_doi]
        for idx in no_doi.index:
            keep_indices.append(idx)
        
        df = df.loc[keep_indices].copy()
        
        # Passo 2: Deduplicação fuzzy por título (entre registros sem DOI)
        if len(df) > 1:
            to_drop = set()
            df_indices = df.index.tolist()  # índices REAIS do DataFrame
            n = len(df_indices)

            for pos_i in range(n):
                idx_i = df_indices[pos_i]
                if idx_i in to_drop:
                    continue
                t1 = str(df.loc[idx_i, 'title']) if 'title' in df.columns else ''
                if not t1 or t1 == 'nan':
                    continue

                for pos_j in range(pos_i + 1, n):
                    idx_j = df_indices[pos_j]
                    if idx_j in to_drop:
                        continue
                    t2 = str(df.loc[idx_j, 'title']) if 'title' in df.columns else ''
                    if not t2 or t2 == 'nan':
                        continue

                    if similaridade_titulo(t1, t2) > 0.85:
                        s1 = len(str(df.loc[idx_i, 'abstract'] if 'abstract' in df.columns else '')) + \
                             10 * int(df.loc[idx_i, 'Citacoes'] if 'Citacoes' in df.columns else 0)
                        s2 = len(str(df.loc[idx_j, 'abstract'] if 'abstract' in df.columns else '')) + \
                             10 * int(df.loc[idx_j, 'Citacoes'] if 'Citacoes' in df.columns else 0)
                        if s2 > s1:
                            to_drop.add(idx_i)  # índice REAL do DataFrame
                            break
                        else:
                            to_drop.add(idx_j)  # índice REAL do DataFrame

            if to_drop:
                df = df.drop(list(to_drop))
        
        n_dedup = n_before - len(df)
        if n_dedup > 0:
            self.parsing_log.append(f"🧹 {n_dedup} duplicatas removidas (DOI + título fuzzy)")
        
        return df

    # ── ENRIQUECIMENTO ──

    def update_from_crossref(self, index: int, api_data: dict) -> None:
        """Atualiza metadados de um registro com dados do Crossref."""
        if index >= len(self.records):
            return
        
        record = self.records[index]
        try:
            cits = int(api_data.get('is-referenced-by-count', 0))
            record['Citacoes'] = cits
            self.df.at[index, 'Citacoes'] = cits
        except (ValueError, TypeError):
            pass
        
        # Preenche campos vazios
        if not record.get('abstract') and api_data.get('abstract'):
            clean = re.sub(r'<[^>]+>', '', api_data['abstract'])
            record['abstract'] = clean.strip()
            self.df.at[index, 'abstract'] = clean.strip()
        
        for field, api_field in [('volume', 'volume'), ('issue', 'issue'), 
                                  ('pages', 'page'), ('journal', 'container-title')]:
            if not record.get(field) and api_data.get(api_field):
                val = api_data[api_field]
                if isinstance(val, list):
                    val = val[0]
                record[field] = str(val).replace('-', '--') if field == 'pages' else str(val)
                self.df.at[index, field] = record[field]

    # ── SCORING ──

    def calculate_normalization_params(self, termos_pico: list[str]) -> dict:
        """
        Calcula os parâmetros de normalização para o scoring.
        Retorna dict com max_k_tema, max_idade, min_idade, denominador_recencia, max_log_cit.
        """
        if not self.records:
            return {
                'max_k_tema': 1.0, 'max_idade': 1, 'min_idade': 0,
                'denominador_recencia': 1.0, 'max_log_cit': 1.0
            }
        
        lista_k_temas = []
        lista_idades = []
        lista_log_cits = []
        
        for rec in self.records:
            titulo = str(rec.get('title', '')).lower()
            resumo = str(rec.get('abstract', '')).lower()
            
            matches_titulo = [t for t in termos_pico if t in titulo] if termos_pico else []
            matches_resumo = [t for t in termos_pico if t in resumo] if termos_pico else []
            
            k_tema = (2 * len(matches_titulo)) + len(matches_resumo)
            lista_k_temas.append(k_tema)
            
            idade = max(0, ANO_CORRENTE - int(rec.get('year', ANO_CORRENTE)))
            lista_idades.append(idade)
            
            log_cits = np.log1p(float(rec.get('Citacoes', 0)))
            lista_log_cits.append(log_cits)
        
        max_k = max(lista_k_temas) if lista_k_temas else 1
        max_id = max(lista_idades) if lista_idades else 1
        min_id = min(lista_idades) if lista_idades else 0
        max_log = max(lista_log_cits) if lista_log_cits else 1
        denom_rec = max_id - min_id + 1
        if denom_rec <= 0:
            denom_rec = 1
        
        params = {
            'max_k_tema': max_k,
            'max_idade': max_id,
            'min_idade': min_id,
            'denominador_recencia': denom_rec,
            'max_log_cit': max_log
        }
        
        # Cache
        self._max_k_tema = max_k
        self._max_idade = max_id
        self._min_idade = min_id
        self._denominador_recencia = denom_rec
        self._max_log_cit = max_log
        
        return params

    def calculate_scores(
        self,
        termos_pico: list[str],
        alpha: float = 0.4,
        beta: float = 0.3,
        gamma: float = 0.3,
        params: Optional[dict] = None
    ) -> pd.DataFrame:
        """
        Aplica as equações de scoring com normalização Min-Max.

        Score = α * Tema_Norm + β * Recência_Norm + γ * Impacto_Norm

        Onde:
          Tema_Norm = (2*match_titulo + match_resumo) / max_k_tema
          Recência_Norm = (max_idade - idade + 1) / (max_idade - min_idade + 1)
          Impacto_Norm = log1p(citacoes) / max_log_cit
        """
        if not self.records:
            return pd.DataFrame()
        
        # Calcula parâmetros de normalização se não fornecidos
        if params is None:
            params = self.calculate_normalization_params(termos_pico)
        
        max_k = params['max_k_tema']
        denom_rec = params['denominador_recencia']
        max_log = params['max_log_cit']
        max_id = params['max_idade']
        
        # Normaliza pesos (garante soma = 1.0)
        total = alpha + beta + gamma
        if total > 0:
            alpha, beta, gamma = alpha / total, beta / total, gamma / total
        else:
            alpha, beta, gamma = 0.4, 0.3, 0.3
        
        for i, rec in enumerate(self.records):
            titulo = str(rec.get('title', '')).lower()
            resumo = str(rec.get('abstract', '')).lower()
            
            matches_titulo = [t for t in termos_pico if t in titulo] if termos_pico else []
            matches_resumo = [t for t in termos_pico if t in resumo] if termos_pico else []
            
            rec['Termos_Encontrados_Titulo'] = ', '.join(matches_titulo) if matches_titulo else 'Nenhum'
            rec['Termos_Encontrados_Resumo'] = ', '.join(matches_resumo) if matches_resumo else 'Nenhum'
            
            k_tema = (2 * len(matches_titulo)) + len(matches_resumo)
            idade = max(0, ANO_CORRENTE - int(rec.get('year', ANO_CORRENTE)))
            log_cits = np.log1p(float(rec.get('Citacoes', 0)))
            
            # Normalização
            tema_norm = k_tema / max_k if max_k > 0 else 0
            recencia_norm = (max_id - idade + 1) / denom_rec if denom_rec > 0 else 0
            impacto_norm = log_cits / max_log if max_log > 0 else 0
            
            # Score final (ponderado)
            score = (alpha * tema_norm) + (beta * recencia_norm) + (gamma * impacto_norm)
            score = round(score, 4)
            
            rec['Score'] = score
            rec['Score_Final'] = score
            self.df.at[i, 'Score'] = score
            self.df.at[i, 'Score_Final'] = score
            self.df.at[i, 'Termos_Encontrados_Titulo'] = rec['Termos_Encontrados_Titulo']
            self.df.at[i, 'Termos_Encontrados_Resumo'] = rec['Termos_Encontrados_Resumo']
        
        # Ordena por score decrescente
        self.df = self.df.sort_values(by='Score_Final', ascending=False).reset_index(drop=True)
        self.records = self.df.to_dict(orient='records')
        
        return self.df

    def calculate_scores_topsis(
        self,
        termos_pico: list[str],
        alpha: float = 0.4,
        beta: float = 0.3,
        gamma: float = 0.3
    ) -> pd.DataFrame:
        """
        Método TOPSIS: Technique for Order of Preference by Similarity to Ideal Solution.
        Alternativa ao scoring linear ponderado.
        """
        if not self.records:
            return pd.DataFrame()
        
        # Calcula matriz de decisão
        n = len(self.records)
        if n == 0:
            return self.df
        
        criterios = []
        for rec in self.records:
            titulo = str(rec.get('title', '')).lower()
            resumo = str(rec.get('abstract', '')).lower()
            
            matches_titulo = [t for t in termos_pico if t in titulo] if termos_pico else []
            matches_resumo = [t for t in termos_pico if t in resumo] if termos_pico else []
            
            k_tema = (2 * len(matches_titulo)) + len(matches_resumo)
            idade = max(0, ANO_CORRENTE - int(rec.get('year', ANO_CORRENTE)))
            log_cits = np.log1p(float(rec.get('Citacoes', 0)))
            
            criterios.append([k_tema, -idade, log_cits])  # -idade porque menor = melhor
        
        mat = np.array(criterios, dtype=float)
        
        # Vetor de pesos
        pesos = np.array([alpha, beta, gamma])
        pesos = pesos / pesos.sum()
        
        # Normalização vetorial
        normas = np.sqrt((mat ** 2).sum(axis=0))
        normas[normas == 0] = 1
        mat_norm = mat / normas
        
        # Matriz ponderada
        mat_pond = mat_norm * pesos
        
        # Solução ideal (benefício) e anti-ideal (custo)
        ideal = mat_pond.max(axis=0)
        anti_ideal = mat_pond.min(axis=0)
        
        # Distâncias
        dist_ideal = np.sqrt(((mat_pond - ideal) ** 2).sum(axis=1))
        dist_anti = np.sqrt(((mat_pond - anti_ideal) ** 2).sum(axis=1))
        
        # Proximidade relativa
        with np.errstate(divide='ignore', invalid='ignore'):
            scores = np.where(dist_ideal + dist_anti > 0, dist_anti / (dist_ideal + dist_anti), 0)
        
        for i, rec in enumerate(self.records):
            rec['Score'] = round(float(scores[i]), 4)
            rec['Score_Final'] = round(float(scores[i]), 4)
            rec['Metodo_Score'] = 'TOPSIS'
            self.df.at[i, 'Score'] = rec['Score']
            self.df.at[i, 'Score_Final'] = rec['Score_Final']
            self.df.at[i, 'Metodo_Score'] = 'TOPSIS'
        
        self.df = self.df.sort_values(by='Score_Final', ascending=False).reset_index(drop=True)
        self.records = self.df.to_dict(orient='records')
        
        return self.df

    # ── EXPORTAÇÃO ──

    def to_csv(self, include_ia: bool = True) -> str:
        """Exporta para CSV."""
        export_df = self.df.copy()
        cols = ['title', 'author', 'year', 'journal', 'DOI', 'abstract', 
                'Citacoes', 'Score_Final', 'Termos_Encontrados_Titulo', 'Termos_Encontrados_Resumo']
        if include_ia and 'Decisao_IA' in export_df.columns:
            cols.extend(['Decisao_IA', 'Motivo_IA'])
        cols = [c for c in cols if c in export_df.columns]
        return export_df[cols].to_csv(index=False, encoding='utf-8-sig')

    def to_bibtex(self, include_scores: bool = True) -> str:
        """Exporta para BibTeX."""
        if not self.records:
            return ""
        
        data_hoje = datetime.now().strftime('%Y-%m-%d')
        bib_entries = []
        
        for i, rec in enumerate(self.records):
            score = rec.get('Score_Final', 0.0)
            extra_parts = [
                f"Citations: {rec.get('Citacoes', 0)} (Crossref/DOI) [{data_hoje}]",
                f"Score: {score}"
            ]
            if rec.get('Termos_Encontrados_Titulo'):
                extra_parts.append(f"Keywords_Title: ({rec['Termos_Encontrados_Titulo']})")
            if rec.get('Termos_Encontrados_Resumo'):
                extra_parts.append(f"Keywords_Abstract: ({rec['Termos_Encontrados_Resumo']})")
            if rec.get('Decisao_IA'):
                extra_parts.append(f"IA_Decision: {rec['Decisao_IA']}")
            
            info_extra = ' | '.join(extra_parts)
            
            # Generate citation key
            sobrenome = str(rec.get('author', 'Unknown')).split(',')[0].split(' ')[0].replace('{', '').strip().lower()
            if not sobrenome or sobrenome == 'unknown':
                sobrenome = 'ref'
            chave = f"{sobrenome}_{rec.get('year', ANO_CORRENTE)}_{i}"
            
            tipo = 'inproceedings' if 'CONF' in str(rec.get('type', '')) else 'article'
            
            entry = [f"@{tipo}{{{chave},"]
            if rec.get('title'):
                entry.append(f"\ttitle = {{{rec['title']}}},")
            if rec.get('author'):
                entry.append(f"\tauthor = {{{rec['author']}}},")
            if rec.get('year'):
                entry.append(f"\tyear = {{{rec['year']}}},")
            if rec.get('journal'):
                campo = 'booktitle' if tipo == 'inproceedings' else 'journal'
                entry.append(f"\t{campo} = {{{rec['journal']}}},")
            if rec.get('DOI') and rec['DOI'] != 'N/A':
                entry.append(f"\tdoi = {{{rec['DOI']}}},")
            val_vol = rec.get('volume')
            if val_vol and pd.notna(val_vol) and str(val_vol).strip():
                entry.append(f"\tvolume = {{{val_vol}}},")
            val_iss = rec.get('issue')
            if val_iss and pd.notna(val_iss) and str(val_iss).strip() and str(val_iss) != 'nan':
                entry.append(f"\tnumber = {{{val_iss}}},")
            if rec.get('pages'):
                entry.append(f"\tpages = {{{rec['pages']}}},")
            if rec.get('abstract'):
                abs_clean = rec['abstract'].replace('{', '').replace('}', '')
                entry.append(f"\tabstract = {{{abs_clean}}},")
            if rec.get('keywords'):
                entry.append(f"\tkeywords = {{{rec['keywords']}}},")
            
            entry.append(f"\tnote = {{{info_extra}}}")
            entry.append("}")
            bib_entries.append('\n'.join(entry))
        
        return '\n\n'.join(bib_entries)

    def to_ris(self) -> str:
        """Exporta para RIS."""
        if not self.records:
            return ""
        
        lines = []
        for rec in self.records:
            lines.append("TY  - " + rec.get('type', 'JOUR'))
            if rec.get('title'):
                lines.append(f"TI  - {rec['title']}")
                lines.append(f"T1  - {rec['title']}")
            if rec.get('author'):
                for auth in str(rec['author']).split(' and '):
                    lines.append(f"AU  - {auth.strip()}")
            if rec.get('year'):
                lines.append(f"PY  - {rec['year']}")
            if rec.get('journal'):
                lines.append(f"JO  - {rec['journal']}")
                lines.append(f"T2  - {rec['journal']}")
            if rec.get('abstract'):
                lines.append(f"AB  - {rec['abstract']}")
            if rec.get('DOI') and rec['DOI'] != 'N/A':
                lines.append(f"DO  - {rec['DOI']}")
                lines.append(f"UR  - https://doi.org/{rec['DOI']}")
            if rec.get('volume'):
                lines.append(f"VL  - {rec['volume']}")
            if rec.get('issue'):
                lines.append(f"IS  - {rec['issue']}")
            if rec.get('pages'):
                sp, ep = rec['pages'].split('--') if '--' in rec['pages'] else (rec['pages'], '')
                if sp:
                    lines.append(f"SP  - {sp}")
                if ep:
                    lines.append(f"EP  - {ep}")
            if rec.get('keywords'):
                for kw in str(rec['keywords']).split(';'):
                    lines.append(f"KW  - {kw.strip()}")
            if rec.get('citations') or rec.get('Citacoes'):
                lines.append(f"M1  - Citations: {rec.get('Citacoes', 0)}")
            
            # Score info
            score = rec.get('Score_Final', 0.0)
            lines.append(f"N1  - SmartReviewer_Score: {score}")
            if rec.get('Decisao_IA'):
                lines.append(f"N1  - IA_Decision: {rec['Decisao_IA']}")
                if rec.get('Motivo_IA'):
                    lines.append(f"N1  - IA_Reason: {rec['Motivo_IA'][:200]}")
            
            lines.append("ER  - ")
            lines.append("")
        
        return '\n'.join(lines)

    def to_excel(self, filepath: str) -> None:
        """Exporta para Excel (.xlsx)."""
        self.df.to_excel(filepath, index=False, engine='openpyxl')

    def get_summary_stats(self) -> dict:
        """Estatísticas resumidas do conjunto de dados."""
        if self.df.empty:
            return {'total': 0}
        
        stats = {
            'total': len(self.df),
            'com_abstract': int((self.df['abstract'].fillna('').astype(str).str.len() > 20).sum()),
            'com_doi': int((self.df['DOI'].fillna('').astype(str).str.len() > 3).sum()),
            'media_citacoes': float(self.df['Citacoes'].mean()),
            'mediana_citacoes': float(self.df['Citacoes'].median()),
            'ano_min': int(self.df['year'].min()),
            'ano_max': int(self.df['year'].max()),
            'score_medio': float(self.df['Score_Final'].mean()) if 'Score_Final' in self.df.columns else 0.0,
            'score_max': float(self.df['Score_Final'].max()) if 'Score_Final' in self.df.columns else 0.0,
        }
        
        if 'Decisao_IA' in self.df.columns:
            decisoes = self.df['Decisao_IA'].replace('', 'PENDENTE').value_counts().to_dict()
            stats['decisoes_ia'] = {str(k): int(v) for k, v in decisoes.items()}
        
        return stats

    def get_prisma_data(self) -> dict:
        """Gera dados para o diagrama PRISMA."""
        total = len(self.df)
        
        # Registros após remoção de duplicatas
        prisma = {
            'registros_identificados': total,
            'duplicatas_removidas': 0,  # Já foram removidas no load
            'registros_triados': total,
            'excluidos_triagem': 0,
            'artigos_avaliados': total,
            'excluidos_avaliacao': 0,
            'incluidos': 0
        }
        
        if 'Decisao_IA' in self.df.columns and not self.df['Decisao_IA'].isna().all():
            dec = self.df['Decisao_IA'].fillna('PENDENTE')
            prisma['incluidos'] = int((dec == 'INCLUIR').sum())
            prisma['excluidos_triagem'] = int((dec == 'EXCLUIR').sum())
            prisma['artigos_avaliados'] = total - prisma['excluidos_triagem']
            prisma['excluidos_avaliacao'] = int((dec == 'EXCLUIR').sum())
            prisma['revisar'] = int((dec == 'REVISAR').sum())
        
        return prisma