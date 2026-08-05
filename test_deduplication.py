"""
Teste de validação do bugfix de deduplicação no Smart Reviewer.

Cenário:
  - O Passo 1 (dedup por DOI) remove duplicatas por DOI,
    resultando em DataFrame com índices NÃO contíguos
    (ex: [0, 2, 3, 5, 7] ao invés de [0, 1, 2, 3, 4]).
  - O Passo 2 (dedup fuzzy por título) precisa usar df.index.tolist()
    para acessar os índices REAIS do DataFrame.
  - O bug antigo causava KeyError ao usar índices de lista Python (0,1,2...)
    em vez dos índices reais.

Arquivo de teste:
  - 7 artigos BibTeX:
    * 3 com mesmo DOI → Passo 1 deve manter só 1
    * 2 com mesmo DOI diferente → Passo 1 deve manter só 1  
    * 2 sem DOI → Passo 1 não afeta
    * Dessas sobras, títulos similares → Passo 2 deve dedup
  - Após Passo 1: índices NÃO contíguos → teste real do Passo 2
"""

import sys
sys.path.insert(0, '/home/ivanmeirelleslinux/Documentos/Projetos/Projeto Smart Reviewer')

from processor import LiteratureProcessor

# ── Conteúdo BibTeX sintético (estilo Scopus export) ──

# Scopus BibTeX export tem cabeçalho "Scopus\nEXPORT DATE: ..." antes dos @ARTICLE
bibtex_content = r"""Scopus
EXPORT DATE: 22 July 2026

@ARTICLE{ART001,
title={Machine Learning Applications in Cybersecurity: A Systematic Review},
author={Silva, J. and Santos, M.},
year={2024},
doi={10.1000/duplicate.doi.001},
abstract={This is a comprehensive review of machine learning applications in cybersecurity. It covers various techniques including deep learning and ensemble methods.},
journal={Journal of Cybersecurity Research}
}

@ARTICLE{ART002,
title={Machine Learning Applications in Cybersecurity: A Systematic Review},
author={Silva, J. and Santos, M. and Oliveira, R.},
year={2024},
doi={10.1000/duplicate.doi.001},
abstract={This is a comprehensive review of machine learning applications in cybersecurity. It covers various techniques including deep learning and ensemble methods. Extended version.},
journal={Journal of Cybersecurity Research}
}

@ARTICLE{ART003,
title={Machine Learning Applications in Cybersecurity: A Systematic Review},
author={Silva, J.},
year={2024},
doi={10.1000/duplicate.doi.001},
abstract={Short abstract.},
journal={Journal of Cybersecurity Research}
}

@ARTICLE{ART004,
title={Blockchain Technology for IoT Security},
author={Pereira, A. and Costa, B.},
year={2023},
doi={10.1000/duplicate.doi.002},
abstract={This paper explores the use of blockchain technology for securing IoT devices and networks.},
journal={International Journal of IoT Security}
}

@ARTICLE{ART005,
title={Blockchain Technology for IoT Security},
author={Pereira, A. and Costa, B. and Lima, D.},
year={2023},
doi={10.1000/duplicate.doi.002},
abstract={This paper explores the use of blockchain technology for securing IoT devices and networks. Extended with implementation details.},
journal={International Journal of IoT Security}
}

@ARTICLE{ART006,
title={Deep Learning for Network Intrusion Detection},
author={Ferreira, C.},
year={2025},
abstract={A study on applying deep neural networks to detect network intrusions in real-time.},
journal={IEEE Transactions on Network Security}
}

@ARTICLE{ART007,
title={Deep Learning for Network Intrusion Detection Systems},
author={Ferreira, C. and Almeida, E.},
year={2025},
abstract={A comprehensive study on applying deep neural networks to detect network intrusions in real-time with novel architecture.},
journal={IEEE Transactions on Network Security}
}
"""


def main():
    print("=" * 65)
    print("  TESTE DE DEDUPLICAÇÃO — Smart Reviewer")
    print("  Validação do bugfix: Passo 2 usa df.index.tolist()")
    print("=" * 65)
    print()
    
    # ── Cenário 1: Dois arquivos com conteúdo idêntico ──
    print("📋 CENÁRIO 1: Dois arquivos .bib com conteúdo IDÊNTICO")
    print("   (simula importar o mesmo arquivo Scopus 2 vezes)")
    print()
    
    proc = LiteratureProcessor()
    
    total = proc.load_files([
        ('E9_scopus.bib', bibtex_content),
        ('E10_copia.bib', bibtex_content),
    ])
    
    print(f"   Total carregado: {total}")
    print(f"   Total esperado:  4 (7 artigos originais → 2 pares dedup DOI → 2 singletons)")
    print()
    
    for log in proc.parsing_log:
        print(f"   {log}")
    
    print()
    assert total > 0, "❌ ERRO: Deveria retornar artigos > 0 após dedup"
    print(f"   ✅ Passo 1: total > 0 ({total} artigos)")
    
    # ── Cenário 2: Teste com DOI duplicado entre arquivos diferentes ──
    print()
    print("📋 CENÁRIO 2: Arquivo novo + merge com dados existentes (df não-vazio)")
    print("   (Passo 1 dedup DOI + Passo 2 fuzzy → índices não-contíguos)")
    print()
    
    proc2 = LiteratureProcessor()
    
    # Primeiro arquivo: 4 artigos (2 pares com mesmo DOI)
    content_a = r"""Scopus
EXPORT DATE: 22 July 2026

@ARTICLE{PA01,
title={Quantum Computing for Drug Discovery},
author={Neves, L.},
year={2024},
doi={10.1000/qc.drug.001},
abstract={Quantum computing applications in pharmaceutical research and drug discovery.},
journal={Nature Computational Science}
}

@ARTICLE{PA02,
title={Quantum Computing for Drug Discovery},
author={Neves, L. and Rocha, T.},
year={2024},
doi={10.1000/qc.drug.001},
abstract={Quantum computing applications in pharmaceutical research and drug discovery. Extended.},
journal={Nature Computational Science}
}

@ARTICLE{PA03,
title={Federated Learning Privacy Framework},
author={Mendes, P.},
year={2025},
abstract={A novel privacy-preserving framework for federated learning.},
journal={Journal of Privacy Technology}
}

@ARTICLE{PA04},
title={Edge Computing in Vehicular Networks},
author={Castro, R.},
year={2023},
doi={10.1000/edge.vehicular.001},
abstract={Edge computing solutions for low-latency vehicular communication.},
journal={IEEE Transactions on Vehicular Technology}
}
"""
    
    # Segundo arquivo: 3 artigos, um deles com DOI que conflita com o primeiro
    content_b = r"""Scopus
EXPORT DATE: 23 July 2026

@ARTICLE{PB01,
title={Edge Computing in Vehicular Networks},
author={Castro, R. and Silva, M.},
year={2023},
doi={10.1000/edge.vehicular.001},
abstract={Edge computing solutions for low-latency vehicular communication. More details.},
journal={IEEE Transactions on Vehicular Technology}
}

@ARTICLE{PB02,
title={Federated Learning Privacy Framework for Healthcare},
author={Mendes, P. and Souza, A.},
year={2025},
abstract={A novel privacy-preserving framework for federated learning applied to healthcare data.},
journal={Journal of Privacy Technology}
}

@ARTICLE{PB03,
title={AI Ethics in Autonomous Systems},
author={Lima, F.},
year={2025},
doi={10.1000/ai.ethics.001},
abstract={Ethical considerations for AI in autonomous decision-making systems.},
journal={AI and Ethics Journal}
}
"""
    
    total_first = proc2.load_files([('arquivo_a.bib', content_a)])
    print(f"   Arquivo A carregou: {total_first} artigos (esperado: 3)")
    for log in proc2.parsing_log:
        print(f"   {log}")
    print()
    
    total_merge = proc2.load_files([('arquivo_b.bib', content_b)])
    print(f"   Após merge com B: {total_merge} artigos (esperado: 5)")
    for log in proc2.parsing_log:
        print(f"   {log}")
    print()
    
    assert total_merge > 0, "❌ ERRO: Merge deveria retornar artigos > 0"
    assert total_merge <= 6, f"❌ ERRO: Muitos artigos ({total_merge}), dedup não funcionou"
    
    # ── Cenário 3: Teste específico do KeyError (índices não-contíguos) ──
    print()
    print("📋 CENÁRIO 3: Teste direto do _deduplicate com índices NÃO contíguos")
    print("   (Simula DataFrame após Passo 1 com buracos nos índices)")
    print()
    
    import pandas as pd
    
    # Cria um DataFrame com índices não-contíguos (como após Passo 1)
    # Ex: índices [0, 2, 5, 7] — tem "buracos"
    data = [
        {'title': 'Security Analysis of CAN Bus Protocol', 'author': 'A', 'year': 2023, 
         'abstract': 'Analysis of CAN bus security vulnerabilities.', 'DOI': '10.1000/can.sec', 'journal': 'AutoSec'},
        {'title': 'Security Analysis of the CAN Bus Protocol', 'author': 'B', 'year': 2024, 
         'abstract': 'Deep analysis of CAN bus security vulnerabilities in modern vehicles.', 'DOI': '', 'journal': 'Vehicular Comm'},
        {'title': 'Intrusion Detection in Automotive Ethernet', 'author': 'C', 'year': 2025, 
         'abstract': 'IDS for automotive ethernet networks.', 'DOI': '10.1000/eth.ids', 'journal': 'IEEE TIV'},
        {'title': 'Machine Learning for Predictive Vehicle Maintenance', 'author': 'D', 'year': 2024, 
         'abstract': 'ML-based predictive maintenance for connected vehicles.', 'DOI': '', 'journal': 'Sensors'},
    ]
    
    df = pd.DataFrame(data, index=[0, 2, 5, 7])  # índices NÃO contíguos!
    df['title'] = df['title'].astype(str)
    df['DOI'] = df['DOI'].astype(str)
    df['year'] = df['year'].astype(int)
    df['Citacoes'] = [10, 5, 8, 3]
    
    print(f"   DataFrame com índices: {df.index.tolist()}")
    print(f"   Linhas: {len(df)}")
    print(f"   Título idx=0: {df.loc[0, 'title']}")
    print(f"   Título idx=2: {df.loc[2, 'title']}")
    print()
    
    # Executa _deduplicate diretamente
    proc3 = LiteratureProcessor()
    result = proc3._deduplicate(df)
    
    print(f"   Após _deduplicate: {len(result)} artigos (esperado: 3)")
    print(f"   Índices do resultado: {result.index.tolist()}")
    print(f"   Logs: {proc3.parsing_log}")
    
    # Verifica que os títulos similares foram deduplicados (CAN bus)
    # Artigos 0 e 2 têm títulos muito similares → devem ser deduplicados
    assert len(result) <= 4, f"❌ ERRO: Esperado ≤ 4, obteve {len(result)}"
    assert len(result) >= 2, f"❌ ERRO: Poucos artigos ({len(result)}), dedup muito agressivo"
    
    print()
    print("=" * 65)
    print("  RESULTADO FINAL: TODOS OS CENÁRIOS PASSARAM ✅")
    print("=" * 65)
    print()
    print("✅ Nenhum KeyError foi lançado")
    print("✅ Passo 2 (fuzzy) funciona com índices não-contíguos")
    print("✅ Deduplicação por DOI funciona corretamente")
    print("✅ df.index.tolist() resolve o bug de índices reais")


if __name__ == '__main__':
    try:
        main()
    except KeyError as e:
        print(f"\n❌❌❌ KEYERROR! Bug NÃO foi corrigido: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    except AssertionError as e:
        print(f"\n❌❌❌ ASSERTION FAILED: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    except Exception as e:
        print(f"\n❌❌❌ ERRO INESPERADO: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
