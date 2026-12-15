"""
Números nacionais do CNES para validação, antes de publicar qualquer coisa.

    python scripts/validar_cnes_nacional.py --competencia 2026-08

Lê os parquets intermediários de dados/cnes/processados/ e IMPRIME os
agregados. Não escreve nada: nem em publicado/, nem em dados/. A publicação
só acontece depois que estes números forem validados.

Nunca imprime CNS, CPF, nome, registro de conselho ou CNPJ individual.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import cnes  # noqa: E402
import cnes_agregados as agg  # noqa: E402
import cnes_cnv  # noqa: E402
from cnpj_layout import NATUREZA_SCP  # noqa: E402

cnes.prepara_saida_utf8()

LARGURA = 78
PASTA_TABELAS = Path("dados/cnes/tabelas")
PARQUET_CNPJ = Path("dados/processados/estabelecimentos_enfermagem_2026-08.parquet")


def titulo(texto: str) -> None:
    print("\n" + "=" * LARGURA)
    print(texto)
    print("=" * LARGURA)


def imprime(df: pd.DataFrame, limite: int | None = None) -> None:
    if df.empty:
        print("  (vazio)")
        return
    print((df.head(limite) if limite else df).to_string(index=False))
    if limite and len(df) > limite:
        print(f"  ... {len(df) - limite} linha(s) a mais")


def _na_tela(mensagem: str) -> None:
    """Progresso vai para stderr: com "> arquivo.txt" continua na tela."""
    print(mensagem, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Imprime os agregados nacionais do CNES, sem publicar.")
    parser.add_argument("--competencia", required=True)
    parser.add_argument("--ufs", nargs="*", default=None,
                        help="sem isto, todas as UFs com parquet na pasta")
    parser.add_argument("--processados", type=Path, default=cnes.PASTA_PROCESSADOS)
    parser.add_argument("--tabelas", type=Path, default=PASTA_TABELAS)
    parser.add_argument("--cnpj", type=Path, default=PARQUET_CNPJ)
    parser.add_argument("--cofen", default=None,
                        help="data da publicação do COFEN, ex. 2026-12-08")
    parser.add_argument("--publicado", type=Path, default=None,
                        help="raiz de publicado/ (só para LER o COFEN)")
    parser.add_argument("--sem-supressao-complementar", action="store_true",
                        help="só a supressão primária de 1 a 4")
    args = parser.parse_args(argv)

    competencia = cnes.normaliza_competencia(args.competencia)
    tabelas = cnes_cnv.carrega_tabelas(args.tabelas)
    municipios = agg.tabela_de_municipios(tabelas.get("municipio"))

    disponiveis = [uf for uf in cnes.UFS
                   if cnes.caminho_parquet_enfermagem(
                       uf, competencia, args.processados).is_file()]
    ufs = [u.upper() for u in args.ufs] if args.ufs else disponiveis
    faltando = [u for u in ufs if u not in disponiveis]
    if faltando:
        print(f"sem parquet para: {', '.join(faltando)}", file=sys.stderr)
        ufs = [u for u in ufs if u in disponiveis]
    if not ufs:
        print("nenhum parquet encontrado; rode processar_cnes.py primeiro",
              file=sys.stderr)
        return 1

    receita_toda = None
    if args.cnpj.is_file():
        receita_toda = pd.read_parquet(args.cnpj, columns=[
            "cnpj_completo", "natureza_juridica", "natureza_juridica_descricao",
            "situacao_cadastral_descricao", "uf"])

    titulo(f"CNES — enfermagem, competência "
           f"{cnes.rotulo_competencia(competencia)}")
    print(f"  {len(ufs)} UF(s): {' '.join(ufs)}")
    print(f"  municípios na tabela do TAB_CNES: {len(municipios)} "
          f"({int(municipios['sintetico'].sum())} códigos sintéticos)")
    if receita_toda is None:
        print(f"  SEM o parquet da Receita ({args.cnpj}): "
              "a seção de ligação sai vazia")

    acumulador = agg.carrega_e_acumula(
        ufs, competencia, args.processados, tabelas, receita_toda, NATUREZA_SCP,
        aviso=_na_tela,
        acumulador=agg.Acumulador(
            complementar=not args.sem_supressao_complementar))

    titulo("1. Brasil")
    nacional = acumulador.nacional()
    for chave, valor in nacional.items():
        print(f"  {chave:.<34} {valor:>12,}")
    diferenca = (nacional["profissionais_somando_ufs"]
                 - nacional["profissionais_deduplicados"])
    print(f"\n  Somar as UFs conta {diferenca:,} profissional(is) duas vezes:")
    print(f"  {nacional['em_mais_de_uma_uf']:,} têm vínculo em mais de uma UF.")
    print("  O número a publicar como 'profissionais com vínculo no CNES' é o")
    print("  deduplicado. O CNS que permitiu deduplicar não vai para disco.")

    titulo("2. Por UF")
    imprime(acumulador.tabela_ufs().sort_values("vinculos", ascending=False))

    titulo("3. Recortes nacionais (por pessoa deduplicada)")
    imprime(acumulador.recortes_nacionais())

    titulo("4. Família de vínculo por UF (% de intermediado)")
    recortes = acumulador.tabela_recortes_uf()
    familia = recortes[recortes["recorte"] == agg.RECORTE_FAMILIA]
    if not familia.empty:
        total = familia.groupby("uf")["valor"].sum()
        inter = (familia[familia["categoria"].str.startswith("08")]
                 .groupby("uf")["valor"].sum())
        quadro = pd.DataFrame({"vinculos": total, "intermediados": inter})
        quadro["intermediados"] = quadro["intermediados"].fillna(0).astype(int)
        quadro["pct"] = (quadro["intermediados"] / quadro["vinculos"] * 100
                         ).round(2)
        imprime(quadro.sort_values("pct", ascending=False).reset_index())

    titulo("5. Ligação com a Receita")
    ligacao = acumulador.tabela_ligacao()
    if ligacao.empty:
        print("  (sem o parquet da Receita)")
    else:
        imprime(ligacao.sort_values("scp_ativas_receita", ascending=False))
        print(f"\n  SCP ativas de enfermagem no Brasil: "
              f"{int(ligacao['scp_ativas_receita'].sum()):,}")
        print(f"  com algum vínculo de enfermagem no CNES: "
              f"{int(ligacao['scp_com_vinculo_cnes'].sum()):,}")
        print(f"  vínculos declarados em cooperativa: "
              f"{int(ligacao['vinculos_em_cooperativa'].sum()):,}")

    titulo("6. Casamento de municípios")
    contagens = acumulador.tabela_municipios()
    if municipios.empty:
        print("  (sem a tabela de municípios do TAB_CNES)")
    else:
        fontes = []
        if args.cofen:
            from cofen import caminho_municipios
            caminho = caminho_municipios(args.cofen, args.publicado)
            if caminho.is_file():
                fontes.append(("COFEN (tem os 5.570 municípios)",
                               pd.read_parquet(caminho)))
            else:
                print(f"  COFEN não encontrado em {caminho}")
        if receita_toda is not None:
            fontes.append((
                "Receita (só município com estabelecimento de enfermagem)",
                pd.read_parquet(args.cnpj,
                                columns=["uf", "municipio_descricao"])))
        if not fontes:
            print("  (nenhuma fonte para casar; use --cofen e/ou --cnpj)")
        _, fusoes = agg.canoniza_municipios(municipios)
        if not fusoes.empty:
            print(f"\n  {len(fusoes)} município(s) com mais de um código no "
                  "TAB_CNES, fundidos no canônico")
            print("  (sem isto Manaus e João Pessoa sairiam partidas em duas "
                  "linhas):")
            imprime(fusoes)

        for nome, fonte in fontes:
            relatorio = agg.casamento_do_cnes(
                municipios, fonte, contagens, fonte=nome)
            print(f"\n  {nome}")
            print(f"    municípios do CNES (reais):  "
                  f"{relatorio['municipios_cnes']:>6,}")
            print(f"    deles, casados:              "
                  f"{relatorio['cnes_casados']:>6,} "
                  f"({relatorio['pct_cnes']}%)")
            print(f"    municípios da fonte:         "
                  f"{relatorio['municipios_fonte']:>6,}")
            print(f"    deles, achados no CNES:      "
                  f"{relatorio['fonte_casada']:>6,} "
                  f"({relatorio['pct_fonte']}%)")
            sem_par = relatorio["sem_par_no_cnes"]
            if not sem_par.empty:
                com_gente = sem_par[sem_par["profissionais"] > 0]
                print(f"\n    {len(sem_par)} município(s) do CNES sem par"
                      f" ({len(com_gente)} com profissionais),"
                      " do maior para o menor:")
                imprime(sem_par.head(30))
                if len(sem_par) > 30:
                    print(f"    ... {len(sem_par) - 30} a mais")
            na_fonte = relatorio["sem_par_na_fonte"]
            if not na_fonte.empty:
                print(f"\n    {len(na_fonte)} município(s) da fonte que o CNES"
                      " não tem:")
                imprime(na_fonte, limite=20)

    titulo("7. Supressão de células pequenas (município)")
    municipais = acumulador.tabela_recortes_municipio()
    if municipais.empty:
        print("  (vazio)")
    else:
        municipais = municipais.copy()
        municipais["_sup"] = municipais["valor"] == agg.MARCA_SUPRIMIDO
        total = int(municipais["_sup"].sum())
        print(f"  células no nível de município: {len(municipais):,}")
        print(f"  suprimidas ('{agg.MARCA_SUPRIMIDO}'): {total:,} "
              f"({total / len(municipais) * 100:.1f}%)")
        print("\n  por recorte:")
        por_recorte = municipais.groupby("recorte", as_index=False).agg(
            celulas=("_sup", "size"), suprimidas=("_sup", "sum"))
        por_recorte["pct"] = (por_recorte["suprimidas"]
                              / por_recorte["celulas"] * 100).round(1)
        imprime(por_recorte.sort_values("pct", ascending=False))
        totais_mun = acumulador.tabela_municipios()
        if not totais_mun.empty:
            suprimidos = int((totais_mun["vinculos"]
                              == agg.MARCA_SUPRIMIDO).sum())
            print(f"\n  totais de município suprimidos: {suprimidos:,} de "
                  f"{len(totais_mun):,} ({suprimidos / len(totais_mun) * 100:.1f}%)")
        print("\n  No município vão só categorias grossas: vínculo em 3 grupos")
        print("  (direto 01/10, intermediado 08, outros) e jornada em 2 faixas.")
        print("  Famílias, códigos, 4 faixas de jornada e natureza jurídica só")
        print("  por UF e Brasil, onde não há supressão nenhuma.")
        if args.sem_supressao_complementar:
            print("\n  Supressão complementar DESLIGADA: só a regra primária.")
            print("  Atenção: num recorte de duas categorias a célula")
            print("  suprimida volta por subtração contra o total.")

    return _fecha(acumulador)


def _fecha(acumulador) -> int:
    acumulador.esquece_identificadores()
    titulo("Nada foi gravado")
    print("  Este script só imprime. publicado/ e dados/ não foram tocados.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
