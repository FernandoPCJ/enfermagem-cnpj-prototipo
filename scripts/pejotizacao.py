"""
Responde a pergunta do coordenador: quantos profissionais de enfermagem nos
estabelecimentos estão lá como PESSOA JURÍDICA.

    python scripts/pejotizacao.py --competencia 2026-08

O CNES tem código próprio para isso no VINCULAC — não é proxy, é o campo:

    020900  02 AUTONOMO / 09 PESSOA JURIDICA
    080501  08 INTERMEDIADO / 05 AUTONOMO / 01 PESSOA JURIDICA

Atenção ao que NÃO é pejotização: 080400 (celetista via empresa terceira)
tem carteira assinada. A família 08 inteira mistura as duas coisas e
superestima; por isso o recorte é por código.

Só imprime. Não grava nada, não publica nada, nenhum identificador aparece.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import cnes  # noqa: E402
import cnes_cnv  # noqa: E402

cnes.prepara_saida_utf8()

LARGURA = 78
PASTA_TABELAS = Path("dados/cnes/tabelas")


def titulo(texto: str) -> None:
    print("\n" + "=" * LARGURA)
    print(texto)
    print("=" * LARGURA)


def imprime(df: pd.DataFrame, limite: int | None = None) -> None:
    print((df.head(limite) if limite else df).to_string(index=False)
          if not df.empty else "  (vazio)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Mede pejotização pelo código de vínculo do CNES.")
    parser.add_argument("--competencia", required=True)
    parser.add_argument("--ufs", nargs="*", default=None)
    parser.add_argument("--processados", type=Path, default=cnes.PASTA_PROCESSADOS)
    parser.add_argument("--tabelas", type=Path, default=PASTA_TABELAS)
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

    titulo(f"Pejotização na enfermagem — CNES "
           f"{cnes.rotulo_competencia(competencia)}")
    print("  Pergunta: quantos profissionais de enfermagem nos")
    print("  estabelecimentos estão lá como pessoa jurídica?")
    print("\n  Códigos que respondem (VINCULAC):")
    for codigo in sorted(cnes.CODIGOS_PESSOA_JURIDICA):
        rotulo = cnes.rotulo_vinculo(codigo, tabelas.get("vinculo"))
        print(f"    {codigo}  {rotulo}")

    formas = []
    pessoas = []
    por_uf = []
    por_cbo = []
    codigos = []

    for posicao, uf in enumerate(ufs, start=1):
        df = pd.read_parquet(cnes.caminho_parquet_enfermagem(
            uf, competencia, args.processados))
        mapa = cnes.mapa_de_colunas(df)
        # uma passada só: a mesma tabela serve ao total e ao recorte por UF
        tabela_uf = cnes.tabela_de_pejotizacao(df, mapa)
        formas.append(tabela_uf)
        pessoas.append(cnes.profissionais_por_forma(df, mapa))
        por_uf.append(tabela_uf.assign(uf=uf))
        coluna_cbo = mapa.get("cbo")
        if coluna_cbo:
            recorte = df.assign(
                _classe=df[coluna_cbo].map(cnes.classifica_cbo))
            por_cbo.append(cnes.tabela_de_pejotizacao(
                recorte, mapa, coluna_grupo="_classe"))
        coluna_vinculo = mapa.get("vinculo")
        if coluna_vinculo:
            contagem = (df[coluna_vinculo].astype(str).str.strip()
                        .value_counts().rename_axis("codigo")
                        .reset_index(name="vinculos"))
            codigos.append(contagem)
        print(f"  [{posicao}/{len(ufs)}] {uf}", file=sys.stderr)
        del df

    titulo("1. Brasil — como o profissional está inserido")
    junto = (pd.concat(formas, ignore_index=True)
             .groupby("forma", as_index=False)["vinculos"].sum())
    total = int(junto["vinculos"].sum())
    junto["pct"] = (junto["vinculos"] / total * 100).round(2)
    ordem = {f: i for i, f in enumerate(cnes.ORDEM_DAS_FORMAS)}
    imprime(junto.sort_values("forma", key=lambda s: s.map(ordem))
            .reset_index(drop=True))
    print(f"\n  total de vínculos: {total:,}".replace(",", "."))

    pj = int(junto[junto["forma"] == cnes.FORMA_PJ]["vinculos"].sum())
    coop = int(junto[junto["forma"] == cnes.FORMA_COOPERADO]["vinculos"].sum())
    cinza = int(junto[junto["forma"]
                      == cnes.FORMA_AUTONOMO_SEM_FORMA]["vinculos"].sum())
    sem_emprego = int(junto[junto["forma"].isin(
        cnes.FORMAS_SEM_VINCULO_DE_EMPREGO)]["vinculos"].sum())

    print(f"\n  PESSOA JURÍDICA declarada:      {pj:>9,} "
          f"({pj / total * 100:.2f}%)".replace(",", "."))
    print(f"  + cooperado:                    {pj + coop:>9,} "
          f"({(pj + coop) / total * 100:.2f}%)".replace(",", "."))
    if cinza:
        print(f"  + autônomo sem forma declarada: {pj + coop + cinza:>9,} "
              f"({(pj + coop + cinza) / total * 100:.2f}%)".replace(",", "."))
    print(f"  sem vínculo de emprego (tudo):  {sem_emprego:>9,} "
          f"({sem_emprego / total * 100:.2f}%)".replace(",", "."))

    terceira = int(junto[junto["forma"]
                         == cnes.FORMA_EMPREGATICIO_TERCEIRA]["vinculos"].sum())
    print(f"\n  Para comparar, com carteira via empresa terceira: "
          f"{terceira:,}".replace(",", "."))
    print(f"  ({terceira / total * 100:.2f}%) — {terceira / pj:.0f}x o número")
    print("  de PJ. A terceirização na enfermagem é grande, mas é")
    print("  contratação COM vínculo de emprego, não pejotização.")

    if cinza:
        print("\n  O número de PJ é piso: parte do 'autônomo sem forma")
        print("  declarada' pode ser PJ que o estabelecimento não detalhou.")
    else:
        print("\n  Nenhum vínculo usa os códigos de autônomo sem forma")
        print("  declarada, então a zona cinzenta está vazia: o número de")
        print("  PJ não está escondendo nada ali.")

    titulo("2. Brasil — profissionais distintos por forma")
    print("  Soma mais que o total de pessoas: quem tem um vínculo CLT e")
    print("  outro como PJ aparece nas duas linhas.\n")
    distintos = (pd.concat(pessoas, ignore_index=True)
                 .groupby("forma", as_index=False)["profissionais"].sum())
    imprime(distintos.sort_values("forma", key=lambda s: s.map(ordem))
            .reset_index(drop=True))
    print("\n  ATENÇÃO: a soma entre UFs conta duas vezes quem trabalha em")
    print("  duas UFs. Para o número nacional exato é preciso deduplicar")
    print("  pelo CNS lendo tudo de uma vez.")

    titulo("3. Por UF — % de pessoa jurídica")
    tabela_uf = pd.concat(por_uf, ignore_index=True)
    so_pj = tabela_uf[tabela_uf["forma"] == cnes.FORMA_PJ]
    totais = tabela_uf.groupby("uf")["vinculos"].sum()
    quadro = so_pj.set_index("uf")[["vinculos"]].rename(
        columns={"vinculos": "pj"}).join(totais.rename("total"))
    quadro["pct"] = (quadro["pj"] / quadro["total"] * 100).round(2)
    imprime(quadro.sort_values("pct", ascending=False).reset_index())

    titulo("4. Por categoria — enfermeiro, técnico, auxiliar")
    if por_cbo:
        junto_cbo = (pd.concat(por_cbo, ignore_index=True)
                     .groupby(["grupo", "forma"], as_index=False)
                     ["vinculos"].sum())
        total_cbo = junto_cbo.groupby("grupo")["vinculos"].transform("sum")
        junto_cbo["pct"] = (junto_cbo["vinculos"] / total_cbo * 100).round(2)
        imprime(junto_cbo[junto_cbo["forma"].isin(
            cnes.FORMAS_SEM_VINCULO_DE_EMPREGO)]
            .sort_values(["grupo", "vinculos"], ascending=[True, False]))
        print("\n  Se o enfermeiro pejotiza mais que o técnico, isso é")
        print("  informação sobre quem tem poder de negociar a forma.")

    titulo("5. Códigos de vínculo, do maior para o menor")
    junto_cod = (pd.concat(codigos, ignore_index=True)
                 .groupby("codigo", as_index=False)["vinculos"].sum()
                 .sort_values("vinculos", ascending=False))
    junto_cod["forma"] = junto_cod["codigo"].map(
        cnes.classifica_forma_de_insercao)
    junto_cod["rotulo"] = junto_cod["codigo"].map(
        lambda c: cnes.rotulo_vinculo(c, tabelas.get("vinculo")))
    imprime(junto_cod, limite=25)

    titulo("Nada foi gravado")
    print("  Só impressão. publicado/ e dados/ não foram tocados.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
