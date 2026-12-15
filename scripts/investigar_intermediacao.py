"""
Testa a hipótese levantada pela Dirlândia: se o CNES é um cadastro de
ESTABELECIMENTOS, procurar a SCP pelo CNPJ do estabelecimento responde a
pergunta errada.

    python scripts/investigar_intermediacao.py --competencia 2026-08

Três testes, sobre os parquets que já estão em dados/cnes/processados/:

  1. SCP pela MANTENEDORA (CNPJ_MAN) em vez do estabelecimento (CPF_CNPJ).
     Se aparecer SCP aqui, o "zero" vira um número.
  2. TERCEIRO × família de vínculo. Se as duas marcas contarem a mesma
     coisa, uma confirma a outra; se divergirem, há intermediação que a
     família 08 não pega.
  3. Natureza jurídica de ONDE o intermediado acontece — o local de
     atendimento, que é coisa diferente de quem contratou.

Só imprime. Não grava nada, não publica nada, e nenhum CNPJ individual
aparece — só contagens.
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
NATUREZA_COOPERATIVA = "2143"


def titulo(texto: str) -> None:
    print("\n" + "=" * LARGURA)
    print(texto)
    print("=" * LARGURA)


def imprime(df: pd.DataFrame, limite: int | None = None) -> None:
    print((df.head(limite) if limite else df).to_string(index=False)
          if not df.empty else "  (vazio)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Procura a intermediação pelos campos que faltaram.")
    parser.add_argument("--competencia", required=True)
    parser.add_argument("--ufs", nargs="*", default=None)
    parser.add_argument("--processados", type=Path, default=cnes.PASTA_PROCESSADOS)
    parser.add_argument("--tabelas", type=Path, default=PASTA_TABELAS)
    parser.add_argument("--cnpj", type=Path, default=PARQUET_CNPJ)
    args = parser.parse_args(argv)

    competencia = cnes.normaliza_competencia(args.competencia)
    tabelas = cnes_cnv.carrega_tabelas(args.tabelas)
    disponiveis = [uf for uf in cnes.UFS
                   if cnes.caminho_parquet_enfermagem(
                       uf, competencia, args.processados).is_file()]
    ufs = [u.upper() for u in args.ufs] if args.ufs else disponiveis
    if not ufs:
        print("nenhum parquet; rode processar_cnes.py primeiro", file=sys.stderr)
        return 1

    receita = None
    if args.cnpj.is_file():
        receita = pd.read_parquet(args.cnpj, columns=[
            "cnpj_completo", "natureza_juridica", "natureza_juridica_descricao",
            "situacao_cadastral_descricao", "uf"])
    else:
        print(f"sem o parquet da Receita ({args.cnpj}): teste 1 fica de fora")

    titulo(f"Intermediação — {cnes.rotulo_competencia(competencia)} · "
           f"{len(ufs)} UF(s)")
    print("  Hipótese: o CNES é cadastro de ESTABELECIMENTOS, então a empresa")
    print("  que contrata não aparece como empregadora. Se ela aparecer em")
    print("  algum lugar, é como mantenedora ou como tipo de vínculo.")

    por_estabelecimento = []
    por_mantenedora = []
    terceiro = []
    natureza_inter = []
    sem_mantenedora = []

    for posicao, uf in enumerate(ufs, start=1):
        caminho = cnes.caminho_parquet_enfermagem(uf, competencia, args.processados)
        df = pd.read_parquet(caminho)
        mapa = cnes.mapa_de_colunas(df)
        if not mapa.get("cnpj_mantenedora"):
            sem_mantenedora.append(uf)

        if receita is not None:
            da_uf = receita[receita["uf"] == uf]
            for extrator, destino in ((cnes.estabelecimentos_pj,
                                       por_estabelecimento),
                                      (cnes.por_mantenedora, por_mantenedora)):
                chaves = extrator(df, mapa)
                ligado = cnes.liga_com_receita(chaves, da_uf)
                cnpjs = cnes.cnpjs_por_natureza(ligado, NATUREZA_SCP)
                recorte = cnes.recorte_por_cnpj(df, mapa, cnpjs) if cnpjs \
                    else df.iloc[0:0]
                destino.append({
                    "uf": uf,
                    "cnpjs no CNES": int(len(chaves)),
                    "casados": cnes.resumo_da_ligacao(ligado)["casados"],
                    "SCP achadas": len(cnpjs),
                    "vínculos nas SCP": int(len(recorte))})

        terceiro.append(cnes.cruza_terceiro_e_vinculo(
            df, mapa, tabelas.get("vinculo")).assign(uf=uf))
        natureza_inter.append(cnes.natureza_de_quem_recebe_intermediado(
            df, mapa, tabelas.get("natureza_juridica"), top=50).assign(uf=uf))
        print(f"  [{posicao}/{len(ufs)}] {uf}", file=sys.stderr)
        del df

    titulo("1. SCP: pelo estabelecimento vs. pela mantenedora")
    if receita is None:
        print("  (sem o parquet da Receita)")
    else:
        for nome, linhas in (("CPF_CNPJ — estabelecimento de saúde",
                              por_estabelecimento),
                             ("CNPJ_MAN — mantenedora", por_mantenedora)):
            tabela = pd.DataFrame(linhas)
            print(f"\n  {nome}")
            if tabela.empty:
                print("    (vazio)")
                continue
            total = tabela.drop(columns=["uf"]).sum()
            print(f"    SCP achadas no Brasil: {int(total['SCP achadas']):,}")
            print(f"    vínculos nessas SCP:   "
                  f"{int(total['vínculos nas SCP']):,}")
            com_scp = tabela[tabela["SCP achadas"] > 0]
            if not com_scp.empty:
                imprime(com_scp.sort_values("SCP achadas", ascending=False),
                        limite=15)
        if sem_mantenedora:
            print(f"\n  UFs sem coluna de mantenedora: "
                  f"{', '.join(sem_mantenedora)}")
        print("\n  Se a mantenedora também der zero, a conclusão muda de")
        print("  'as SCP não empregam' para 'o CNES não registra empregador")
        print("  em campo nenhum' — que é afirmação sobre a base, não sobre")
        print("  as empresas.")

    titulo("2. TERCEIRO × família de vínculo")
    junto = pd.concat(terceiro, ignore_index=True) if terceiro else pd.DataFrame()
    if junto.empty:
        print("  (sem a coluna TERCEIRO no PF)")
    else:
        resumo = (junto.groupby(["terceiro", "familia"], as_index=False)
                  ["vinculos"].sum().sort_values("vinculos", ascending=False))
        imprime(resumo, limite=20)
        marcados = junto[junto["terceiro"].isin(["1", "S", "SIM"])]
        if not marcados.empty:
            total_marcado = int(marcados["vinculos"].sum())
            na_08 = int(marcados[marcados["familia"].str.startswith("08")]
                        ["vinculos"].sum())
            print(f"\n  marcados como terceiro: {total_marcado:,}")
            print(f"  destes, na família 08:  {na_08:,} "
                  f"({na_08 / total_marcado * 100:.1f}%)")
            print("\n  Diferença grande entre as duas marcas = intermediação")
            print("  que a família 08 não pega, e o número de 20,1% está baixo.")

    titulo("3. Onde o intermediado acontece (natureza do local)")
    junto = pd.concat(natureza_inter, ignore_index=True) if natureza_inter \
        else pd.DataFrame()
    if junto.empty:
        print("  (vazio)")
    else:
        resumo = (junto.groupby(["natureza", "rotulo"], as_index=False)
                  ["intermediados"].sum()
                  .sort_values("intermediados", ascending=False))
        total = int(resumo["intermediados"].sum())
        resumo["pct"] = (resumo["intermediados"] / total * 100).round(1)
        imprime(resumo, limite=15)
        print(f"\n  total de vínculos intermediados: {total:,}")
        scp = resumo[resumo["natureza"] == NATUREZA_SCP]["intermediados"].sum()
        coop = resumo[resumo["natureza"]
                      == NATUREZA_COOPERATIVA]["intermediados"].sum()
        print(f"  em estabelecimento que é SCP:        {int(scp):,}")
        print(f"  em estabelecimento que é cooperativa: {int(coop):,}")
        print("\n  Esta é a natureza do LOCAL de atendimento, não de quem")
        print("  contratou. O CNES não tem o segundo.")

    titulo("Nada foi gravado")
    print("  Só impressão. publicado/ e dados/ não foram tocados.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
