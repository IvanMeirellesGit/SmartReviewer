"""
comparer.py — Ferramentas de Auditoria e Comparação do Smart Reviewer

Funcionalidades:
  - Cohen's Kappa (concordância inter-revisores)
  - Matriz de confusão (incluir/excluir/revisar)
  - Precisão, Recall, F1-Score
  - Comparação com Rayyan CSV
  - Geração de dados para diagrama PRISMA
  - Estatísticas descritivas
"""

import json
import math
from typing import Optional

import pandas as pd
import numpy as np


class ReviewAuditor:
    """
    Auditor de revisões: compara decisões entre revisores/ferramentas.
    """

    @staticmethod
    def confusion_matrix(y_true: list[str], y_pred: list[str]) -> dict:
        """
        Gera matriz de confusão 3x3 (INCLUIR, EXCLUIR, REVISAR).
        """
        classes = ['INCLUIR', 'EXCLUIR', 'REVISAR']
        matrix = {c1: {c2: 0 for c2 in classes} for c1 in classes}
        
        for t, p in zip(y_true, y_pred):
            t = t.upper().strip()
            p = p.upper().strip()
            if t not in classes:
                t = 'REVISAR'
            if p not in classes:
                p = 'REVISAR'
            matrix[t][p] += 1
        
        return matrix

    @staticmethod
    def cohens_kappa(y_true: list[str], y_pred: list[str]) -> dict:
        """
        Calcula o coeficiente Kappa de Cohen para concordância inter-revisores.
        """
        if len(y_true) != len(y_pred) or len(y_true) == 0:
            return {'kappa': 0.0, 'agreement': 0.0, 'n': 0}
        
        n = len(y_true)
        classes = ['INCLUIR', 'EXCLUIR', 'REVISAR']
        
        # Matriz de confusão
        matrix = ReviewAuditor.confusion_matrix(y_true, y_pred)
        
        # Proporção observada de concordância
        po = sum(matrix[c][c] for c in classes) / n
        
        # Proporção esperada por acaso
        pe = 0.0
        for c in classes:
            # Total real e predito para cada classe
            n_true = sum(matrix[t][c] for t in classes)  # column sum (t predito como c)
            n_pred = sum(matrix[c][p] for p in classes)  # row sum (c real)
            pe += (n_true / n) * (n_pred / n)
        
        # Kappa
        kappa = (po - pe) / (1 - pe) if (1 - pe) != 0 else 0.0
        
        # Interpretação
        interpretacao = ""
        k = abs(kappa)
        if k < 0.0:
            interpretacao = "Concordância menor que o acaso"
        elif k < 0.20:
            interpretacao = "Concordância muito baixa"
        elif k < 0.40:
            interpretacao = "Concordância baixa"
        elif k < 0.60:
            interpretacao = "Concordância moderada"
        elif k < 0.80:
            interpretacao = "Concordância substancial"
        else:
            interpretacao = "Concordância quase perfeita"
        
        return {
            'kappa': round(kappa, 4),
            'agreement': round(po * 100, 2),
            'expected_agreement': round(pe * 100, 2),
            'n': n,
            'interpretation': interpretacao,
            'confusion_matrix': matrix
        }

    @staticmethod
    def classification_metrics(y_true: list[str], y_pred: list[str], positive_class: str = 'INCLUIR') -> dict:
        """
        Calcula Precisão, Recall e F1 para uma classe específica.
        Utiliza one-vs-all approach.
        """
        # Binariza
        y_true_bin = [1 if c.upper().strip() == positive_class else 0 for c in y_true]
        y_pred_bin = [1 if c.upper().strip() == positive_class else 0 for c in y_pred]
        
        tp = sum(1 for t, p in zip(y_true_bin, y_pred_bin) if t == 1 and p == 1)
        fp = sum(1 for t, p in zip(y_true_bin, y_pred_bin) if t == 0 and p == 1)
        fn = sum(1 for t, p in zip(y_true_bin, y_pred_bin) if t == 1 and p == 0)
        tn = sum(1 for t, p in zip(y_true_bin, y_pred_bin) if t == 0 and p == 0)
        
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
        specificity = tn / (tn + fp) if (tn + fp) > 0 else 0.0
        accuracy = (tp + tn) / (tp + tn + fp + fn) if (tp + tn + fp + fn) > 0 else 0.0
        
        return {
            'class': positive_class,
            'precision': round(precision, 4),
            'recall': round(recall, 4),
            'f1_score': round(f1, 4),
            'specificity': round(specificity, 4),
            'accuracy': round(accuracy, 4),
            'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn
        }

    @staticmethod
    def fleiss_kappa(ratings: list[list[str]]) -> dict:
        """
        Calcula o Kappa de Fleiss para múltiplos revisores (>= 2).
        ratings: lista de listas, cada sublista é a decisão de um revisor.
        """
        n_subjects = len(ratings[0]) if ratings else 0
        n_raters = len(ratings)
        if n_subjects == 0 or n_raters < 2:
            return {'kappa': 0.0, 'error': 'Dados insuficientes'}
        
        classes = ['INCLUIR', 'EXCLUIR', 'REVISAR']
        
        # Matriz: subjects x categories (contagem de revisores por categoria)
        mat = np.zeros((n_subjects, len(classes)), dtype=int)
        class_to_idx = {c: i for i, c in enumerate(classes)}
        
        for revisor_idx, decisoes in enumerate(ratings):
            for subject_idx, dec in enumerate(decisoes):
                d = dec.upper().strip()
                if d in class_to_idx:
                    mat[subject_idx, class_to_idx[d]] += 1
        
        # Proporção de concordância para cada sujeito
        pi = np.sum(mat * (mat - 1), axis=1) / (n_raters * (n_raters - 1))
        p_bar = np.mean(pi)
        
        # Proporção de cada categoria
        p_j = np.sum(mat, axis=0) / (n_subjects * n_raters)
        p_e = np.sum(p_j ** 2)
        
        kappa = (p_bar - p_e) / (1 - p_e) if (1 - p_e) > 0 else 0.0
        
        return {
            'kappa': round(float(kappa), 4),
            'n_subjects': n_subjects,
            'n_raters': n_raters,
            'p_bar': round(float(p_bar), 4),
            'p_e': round(float(p_e), 4)
        }

    @staticmethod
    def import_rayyan_csv(filepath_or_content: str) -> pd.DataFrame:
        """
        Importa CSV exportado do Rayyan (sistema de revisão).
        Retorna DataFrame com colunas padronizadas.
        """
        import io
        
        if '\n' in filepath_or_content:
            # É conteúdo
            df = pd.read_csv(io.StringIO(filepath_or_content))
        else:
            # É caminho de arquivo
            df = pd.read_csv(filepath_or_content)
        
        # Normaliza colunas do Rayyan
        rayan_map = {}
        for col in df.columns:
            col_lower = col.lower().strip()
            if col_lower == 'title':
                rayan_map[col] = 'title'
            elif col_lower == 'doi':
                rayan_map[col] = 'DOI'
            elif 'abstract' in col_lower:
                rayan_map[col] = 'abstract'
            elif col_lower in ('inclusion', 'decision', 'status', 'label'):
                rayan_map[col] = 'Decision_Rayyan'
            elif 'author' in col_lower:
                rayan_map[col] = 'author'
            elif 'year' in col_lower:
                rayan_map[col] = 'year'
        
        df = df.rename(columns=rayan_map)
        
        # Normaliza decisões do Rayyan
        if 'Decision_Rayyan' in df.columns:
            def norm_rayyan(d):
                d = str(d).upper().strip()
                if d in ('INCLUDE', 'INCLUDED', 'YES', 'Y', 'INCLUIR'):
                    return 'INCLUIR'
                elif d in ('EXCLUDE', 'EXCLUDED', 'NO', 'N', 'NOT INCLUDE', 'EXCLUIR'):
                    return 'EXCLUIR'
                elif d in ('MAYBE', 'UNCERTAIN', 'UNDECIDED', 'REVISAR', 'REVIEW'):
                    return 'REVISAR'
                return d
            df['Decision_Rayyan'] = df['Decision_Rayyan'].apply(norm_rayyan)
        
        return df

    @staticmethod
    def compare_with_rayyan(
        df_smart: pd.DataFrame,
        rayyan_source: str,
        doi_col: str = 'DOI',
        decision_col: str = 'Decision_Rayyan'
    ) -> dict:
        """
        Compara decisões do Smart Reviewer com decisões do Rayyan.
        """
        df_rayyan = ReviewAuditor.import_rayyan_csv(rayyan_source)
        
        if doi_col not in df_smart.columns or 'DOI' not in df_rayyan.columns:
            return {'error': 'Coluna DOI não encontrada em um dos DataFrames'}
        
        if 'Decisao_IA' not in df_smart.columns:
            return {'error': 'Coluna Decisao_IA não encontrada no Smart Reviewer'}
        
        # Merge por DOI
        merged = df_smart[['DOI', 'Decisao_IA']].merge(
            df_rayyan[['DOI', decision_col]],
            on='DOI', how='inner'
        )
        
        if len(merged) == 0:
            return {'error': 'Nenhum DOI correspondente encontrado'}
        
        # Filtra valores válidos
        valid = merged[
            merged['Decisao_IA'].isin(['INCLUIR', 'EXCLUIR', 'REVISAR']) &
            merged[decision_col].isin(['INCLUIR', 'EXCLUIR', 'REVISAR'])
        ]
        
        if len(valid) == 0:
            return {'error': 'Nenhuma decisão correspondente encontrada'}
        
        # Métricas
        kappa_result = ReviewAuditor.cohens_kappa(
            valid[decision_col].tolist(),
            valid['Decisao_IA'].tolist()
        )
        
        metrics = ReviewAuditor.classification_metrics(
            valid[decision_col].tolist(),
            valid['Decisao_IA'].tolist(),
            positive_class='INCLUIR'
        )
        
        return {
            'total_comparado': len(merged),
            'total_valido': len(valid),
            'kappa': kappa_result,
            'metrics_include': metrics,
            'conflictos': merged[merged['Decisao_IA'] != merged[decision_col]].to_dict('records')[:20]
        }

    @staticmethod
    def generate_prisma_data(df: pd.DataFrame) -> dict:
        """
        Gera dados para o diagrama de fluxo PRISMA 2020.
        """
        total = len(df)
        
        prisma = {
            'identificacao': {
                'registros_identificados_bases': total,
                'registros_identificados_outras': 0,
                'total_identificado': total,
            },
            'triagem': {
                'duplicatas_removidas': 0,
                'registros_triados': total,
                'registros_excluidos': 0,
            },
            'elegibilidade': {
                'artigos_texto_integral_buscados': total,
                'artigos_texto_integral_recuperados': total,
                'artigos_avaliados_elegibilidade': total,
                'artigos_excluidos': 0,
                'razoes_exclusao': {},
            },
            'incluidos': {
                'estudos_incluidos_revisao': 0,
                'estudos_incluidos_sintese': 0,
            }
        }
        
        if 'Decisao_IA' in df.columns and not df['Decisao_IA'].isna().all():
            dec = df['Decisao_IA'].fillna('PENDENTE')
            incluidos = int((dec == 'INCLUIR').sum())
            excluidos = int((dec == 'EXCLUIR').sum())
            revisar = int((dec == 'REVISAR').sum())
            
            prisma['triagem']['registros_excluidos'] = excluidos
            prisma['elegibilidade']['artigos_avaliados_elegibilidade'] = total - excluidos
            prisma['elegibilidade']['artigos_excluidos'] = revisar + excluidos
            prisma['incluidos']['estudos_incluidos_revisao'] = incluidos
            prisma['incluidos']['estudos_incluidos_sintese'] = incluidos
        
        return prisma


class SensitivityAnalyzer:
    """
    Análise de sensibilidade dos pesos do ranking.
    """

    @staticmethod
    def weight_sensitivity(
        df: pd.DataFrame,
        termos_pico: list[str],
        weight_ranges: Optional[dict] = None
    ) -> list[dict]:
        """
        Testa diferentes combinações de pesos e retorna o impacto no ranking.
        """
        if weight_ranges is None:
            weight_ranges = {
                'alpha': [0.2, 0.4, 0.6],
                'beta': [0.2, 0.3, 0.4],
                'gamma': [0.2, 0.3, 0.4]
            }
        
        results = []
        
        for a in weight_ranges['alpha']:
            for b in weight_ranges['beta']:
                for g in weight_ranges['gamma']:
                    total = a + b + g
                    if abs(total - 1.0) > 0.01:
                        continue
                    
                    # Calcula score
                    from processor import LiteratureProcessor
                    proc = LiteratureProcessor()
                    proc.df = df.copy()
                    proc.records = proc.df.to_dict(orient='records')
                    proc.calculate_scores(termos_pico, a, b, g)
                    
                    top5 = proc.df.head(5)['title'].tolist()
                    
                    results.append({
                        'alpha': a,
                        'beta': b,
                        'gamma': g,
                        'top5_titles': top5,
                        'top5_scores': proc.df.head(5)['Score_Final'].tolist(),
                        'score_medio': float(proc.df['Score_Final'].mean()),
                        'score_std': float(proc.df['Score_Final'].std()),
                    })
        
        return results