"""
Compara o recorte de enfermagem do CNES entre UFs, com foco em intermediação
e em Sociedade em Conta de Participação.

    python scripts/comparar_cnes_ufs.py --competencia 2026-08 --ufs CE PE RN

Lê os parquets intermediários gravados por processar_cnes.py. Só imprime: não
grava nada, não publica nada.

Nunca imprime CPF, CNS, nome ou CNPJ individual — só contagens.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import cnes  # noqa: E402
import cnes_cnv  # noqa: E402
from cnpj_layout import NATUREZA_SCP  # noqa: E402

cnes.prepara_saida_utf8()

LARGURA = 78
PASTA_TABELAS = Path("dados/cnes/tabelas")
PARQUET_CNPJ = Path("dados/processados/estabelecimentos_enfermagem_2026-08.parquet")
MUNICIPIOS_PADRAO = ["Caruaru", "Limoeiro", "Tibau"]


def titulo(texto: str) -> None:
    print()
    print("=" * LARGURA)
    print(texto)
    print("=" * LARGURA)


def subtitulo(texto: str) -> None:
    print()
    print(texto)
    print("-" * min(len(texto), LARGURA))


def imprime(df: pd.DataFrame) -> None:
    print(df.to_string(index=False) if not df.empty else "  (vazio)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compara o CNES entre UFs, com foco em SCP.")
    parser.add_argument("--competencia", required=True)
    parser.add_argument("--ufs", nargs="+", required=True)
    parser.add_argument("--processados", type=Path, default=cnes.PASTA_PROCESSADOS)
    parser.add_argument("--tabelas", type=Path, default=PASTA_TABELAS)
    parser.add_argument("--cnpj", type=Path, default=PARQUET_CNPJ)
    parser.add_argument("--municipios", nargs="*", default=MUNICIPIOS_PADRAO)
    args = parser.parse_args(argv)

    competencia = cnes.normaliza_competencia(args.competencia)
    ufs = [u.upper() for u in args.ufs]
    tabelas = cnes_cnv.carrega_tabelas(args.tabelas)

    dados: dict[str, pd.DataFrame] = {}
    mapas: dict[str, dict] = {}
    for uf in ufs:
        caminho = cnes.caminho_parquet_enfermagem(uf, competencia, args.processados)
        if not caminho.is_file():
            print(f"{uf}: parquet não encontrado ({caminho}). "
                  "Rode scripts/processar_cnes.py primeiro.", file=sys.stderr)
            continue
        dados[uf] = pd.read_parquet(caminho)
        mapas[uf] = cnes.mapa_de_colunas(dados[uf])
    if not dados:
        return 1

    titulo(f"CNES × Receita — enfermagem, competência "
           f"{cnes.rotulo_competencia(competencia)}")
    print(f"  UFs: {', '.join(dados)}")
    print(f"  recorte: famílias {' e '.join(cnes.PREFIXOS_ENFERMAGEM)} menos "
          f"{len(cnes.CBOS_EXCLUIDOS)} CBOs excluídos")
    faltando = [p for p, t in tabelas.items() if t is None]
    if faltando:
        print(f"  tabelas ausentes: {', '.join(faltando)}")

    # ------------------------------------------------ 1. intermediação
    titulo("1. Vínculos intermediados (família 08)")
    linhas = []
    for uf, df in dados.items():
        resumo = cnes.resumo_de_intermediacao(df, mapas[uf])
        coluna_id = mapas[uf].get("identificador_profissional")
        linhas.append({
            "UF": uf,
            "vínculos": resumo["vinculos"],
            "profissionais": (int(df[coluna_id].nunique())
                              if coluna_id and coluna_id in df.columns else 0),
            "intermediados": resumo["intermediados"],
            "% interm.": resumo["pct_intermediado"],
            "080400 celetista/terceira": resumo["cod_080400"],
            "% 080400": resumo["pct_080400"],
            "080600 cooperado": resumo["cod_080600"],
            "% 080600": resumo["pct_080600"],
        })
    imprime(pd.DataFrame(linhas))
    print("\n  080400 = 08 INTERMEDIADO / 04 CELETISTA")
    print("  080600 = 08 INTERMEDIADO / 06 COOPERADO")
    print("  Rótulos do VINCULO.dbf. 'Intermediado' é a classificação do")
    print("  próprio CNES, declarada pelo estabelecimento.")

    for uf, df in dados.items():
        subtitulo(f"{uf} — todas as famílias de vínculo")
        imprime(cnes.distribuicao_por_familia_de_vinculo(
            df, mapas[uf]["vinculo"], tabelas["vinculo"]))

    # -------------------------------- 2. natureza jurídica × intermediação
    titulo("2. Onde o intermediado se concentra (natureza jurídica)")
    print("  'pct_na_natureza' = quanto dos vínculos DAQUELA natureza é da")
    print("  família 08. 'pct_do_intermediado' = quanto do total intermediado")
    print("  da UF está naquela natureza. São perguntas diferentes.")
    for uf, df in dados.items():
        subtitulo(f"{uf}")
        imprime(cnes.onde_o_intermediado_se_concentra(
            df, mapas[uf], tabelas["natureza_juridica"]))

    # ------------------------------------------- 3. ligação com a Receita
    titulo("3. Ligação CNES → Receita, com foco em SCP "
           f"(natureza {NATUREZA_SCP})")
    if not args.cnpj.is_file():
        print(f"  Parquet de CNPJ não encontrado: {args.cnpj}")
        print("  Sem ele não há cruzamento. Passe --cnpj <caminho>.")
    else:
        receita_toda = pd.read_parquet(args.cnpj, columns=[
            "cnpj_completo", "natureza_juridica", "natureza_juridica_descricao",
            "situacao_cadastral_descricao", "uf", "municipio_descricao"])
        resumo_geral = []
        for uf, df in dados.items():
            receita = receita_toda[receita_toda["uf"] == uf]
            pj = cnes.estabelecimentos_pj(df, mapas[uf])
            ligado = cnes.liga_com_receita(pj, receita)
            resumo = cnes.resumo_da_ligacao(ligado)

            cnpjs_scp = cnes.cnpjs_por_natureza(ligado, NATUREZA_SCP)
            vinculos_scp = cnes.recorte_por_cnpj(df, mapas[uf], cnpjs_scp)
            coluna_id = mapas[uf].get("identificador_profissional")
            resumo_geral.append({
                "UF": uf,
                "SCP ativas na Receita": int(
                    ((receita["natureza_juridica"] == NATUREZA_SCP)
                     & (receita["situacao_cadastral_descricao"] == "ATIVA")).sum()),
                "SCP no CNES": len(cnpjs_scp),
                "vínculos nas SCP": int(len(vinculos_scp)),
                "profissionais nas SCP": (
                    int(vinculos_scp[coluna_id].nunique())
                    if coluna_id and coluna_id in vinculos_scp.columns else 0),
                "SCP ativas sem CNES": cnes.scp_sem_vinculo_no_cnes(
                    ligado, NATUREZA_SCP),
                "estab. casados": resumo["casados"],
                "% do CNES casado": resumo["pct_cnes_casado"],
            })

            if not vinculos_scp.empty:
                subtitulo(f"{uf} — tipo de vínculo dentro das SCP")
                imprime(cnes.distribuicao_de_vinculo(
                    vinculos_scp, mapas[uf]["vinculo"], tabelas["vinculo"]))
        subtitulo("Resumo por UF")
        imprime(pd.DataFrame(resumo_geral))
        print("\n  'SCP ativas sem CNES' = SCP com CNAE 8650-0/01 ATIVA na")
        print("  Receita e sem nenhum vínculo de enfermagem no CNES. Nenhum")
        print("  CNPJ individual foi impresso.")

    # ------------------------------------------------- 4. municípios
    titulo("4. Municípios que se destacaram na Receita")
    if tabelas["municipio"] is None:
        print("  Sem a tabela de municípios: não dá para achar por nome.")
    else:
        for uf, df in dados.items():
            resumo = cnes.resumo_de_municipios(
                df, mapas[uf], args.municipios, tabelas["municipio"])
            achados = resumo[resumo["vinculos"] > 0]
            if achados.empty:
                continue
            subtitulo(f"{uf}")
            imprime(achados)
        print(f"\n  Procurados: {', '.join(args.municipios)}.")
        print("  Nome igual em UFs diferentes aparece na UF de cada parquet.")
        print("  Só contagens: nenhum profissional ou estabelecimento é")
        print("  identificado.")

    titulo("Leitura")
    print("  'Intermediado' e 'cooperado' são o que o estabelecimento declara")
    print("  ao CNES, não o contrato de fato. A concentração de SCP com")
    print("  vínculo de enfermagem torna a hipótese de contratação via PJ")
    print("  verificável, não verificada: para fechar falta dado de vínculo")
    print("  trabalhista (RAIS, CAGED, eSocial).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
