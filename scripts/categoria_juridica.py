"""
Com que figura jurídica o enfermeiro abre empresa?

    python scripts/categoria_juridica.py --competencia 2026-08

A pergunta do coordenador tem duas metades. O `pejotizacao.py` responde a do
CNES: o profissional que atua como PJ dentro de um estabelecimento. Este
responde a da Receita: o CNPJ que ele abre para isso.

Enfermagem é profissão regulamentada e NÃO pode ser MEI — a Resolução CGSN
140/2018 lista as ocupações permitidas e nenhuma profissão com conselho de
classe está nela. Então um CNPJ com CNAE 8650-0/01 optante pelo MEI é
irregularidade, e esta é uma das coisas que o script conta.

Só imprime. Não grava nada e nenhum CNPJ individual aparece.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import cnes  # noqa: E402
from cnpj_layout import NATUREZA_SCP, ROTULO_SEM_REGISTRO_SIMPLES  # noqa: E402

cnes.prepara_saida_utf8()

LARGURA = 78
ROTULO_ATIVA = "ATIVA"

# Naturezas em que cabe um profissional sozinho. Não é lista fechada de
# legalidade — é recorte de leitura, para separar "empresa de uma pessoa"
# de "empresa com sócios ou ente público".
# Rótulos copiados da tabela Naturezas da Receita (91 códigos), conferidos
# um a um. Eu tinha escrito 4014 como EIRELI — é "Empresa Individual
# Imobiliária" — e invertido 2232 com 2240.
NATUREZAS_DE_UMA_PESSOA = {
    "2135": "Empresário (Individual)",
    "2305": "Empresa Individual de Resp. Limitada (de Natureza Empresária)",
    "2313": "Empresa Individual de Resp. Limitada (de Natureza Simples)",
    "2062": "Sociedade Empresária Limitada",      # inclui a unipessoal (SLU)
    "2232": "Sociedade Simples Pura",
    "2240": "Sociedade Simples Limitada",
}

# A Sociedade Limitada Unipessoal não tem código próprio na Receita: é
# registrada como 2062, junto com a limitada de dois ou mais sócios. Por
# isso 2062 não pode ser lido como "empresa de uma pessoa".
NATUREZA_LIMITADA = "2062"


def titulo(texto: str) -> None:
    print("\n" + "=" * LARGURA)
    print(texto)
    print("=" * LARGURA)


def imprime(df: pd.DataFrame, limite: int | None = None) -> None:
    print((df.head(limite) if limite else df).to_string(index=False)
          if not df.empty else "  (vazio)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Figura jurídica dos CNPJs de enfermagem.")
    parser.add_argument("--competencia", required=True)
    parser.add_argument("--cnpj", type=Path, default=None)
    parser.add_argument("--somente-ativos", action="store_true")
    args = parser.parse_args(argv)

    caminho = args.cnpj or Path(
        f"dados/processados/estabelecimentos_enfermagem_{args.competencia}.parquet")
    if not caminho.is_file():
        print(f"parquet não encontrado: {caminho}", file=sys.stderr)
        return 1

    colunas = ["natureza_juridica", "natureza_juridica_descricao",
               "situacao_cadastral_descricao", "opcao_mei_descricao",
               "opcao_simples_descricao", "porte_empresa_descricao", "uf"]
    df = pd.read_parquet(caminho, columns=colunas)
    if args.somente_ativos:
        df = df[df["situacao_cadastral_descricao"] == ROTULO_ATIVA]

    titulo(f"Figura jurídica dos CNPJs de enfermagem — {args.competencia}")
    print(f"  CNAE 8650-0/01 · {len(df):,} estabelecimentos"
          .replace(",", "."))
    ativos = int((df["situacao_cadastral_descricao"] == ROTULO_ATIVA).sum())
    print(f"  ativos: {ativos:,}".replace(",", "."))
    if args.somente_ativos:
        print("  (recorte: só ativos)")

    titulo("1. Natureza jurídica")
    contagem = (df.groupby(["natureza_juridica",
                            "natureza_juridica_descricao"], as_index=False)
                .size().rename(columns={"size": "estabelecimentos"})
                .sort_values("estabelecimentos", ascending=False))
    contagem["pct"] = (contagem["estabelecimentos"]
                       / len(df) * 100).round(2)
    imprime(contagem, limite=20)

    titulo("2. Empresa de uma pessoa só")
    print("  Estas são as figuras em que cabe um profissional sozinho —")
    print("  é por aqui que a pejotização aparece do lado da Receita.\n")
    de_uma = contagem[contagem["natureza_juridica"].isin(
        NATUREZAS_DE_UMA_PESSOA)]
    imprime(de_uma)
    total_uma = int(de_uma["estabelecimentos"].sum())
    print(f"\n  soma: {total_uma:,} ({total_uma / len(df) * 100:.1f}% do total)"
          .replace(",", "."))
    sem_limitada = de_uma[de_uma["natureza_juridica"] != NATUREZA_LIMITADA]
    total_sem = int(sem_limitada["estabelecimentos"].sum())
    print(f"  sem a 2062: {total_sem:,} "
          f"({total_sem / len(df) * 100:.1f}%)".replace(",", "."))
    print("\n  CUIDADO: a Sociedade Limitada Unipessoal (SLU) não tem código")
    print("  próprio — entra como 2062, junto com a limitada de vários")
    print("  sócios. Logo o primeiro número é TETO e o segundo é PISO: o")
    print("  valor real de empresas de uma pessoa está entre os dois.")

    titulo("3. MEI — que não deveria existir aqui")
    print("  Enfermagem é profissão regulamentada e está fora da lista de")
    print("  ocupações do MEI (Resolução CGSN 140/2018). Um CNPJ de")
    print("  enfermagem optante pelo MEI é irregularidade.\n")
    mei = df["opcao_mei_descricao"].value_counts(dropna=False)
    imprime(mei.rename_axis("opcao_mei").reset_index(name="estabelecimentos"))
    sim = int(mei.get("SIM", 0))
    if sim:
        print(f"\n  >>> {sim:,} estabelecimento(s) de enfermagem optantes pelo"
              " MEI.".replace(",", "."))
        print("  Vale conferir o que são: podem ser CNAE secundário de")
        print("  enfermagem em empresa de outra atividade, erro de cadastro,")
        print("  ou irregularidade mesmo. O dado sozinho não distingue.")
        por_uf = (df[df["opcao_mei_descricao"] == "SIM"]["uf"]
                  .value_counts().rename_axis("uf")
                  .reset_index(name="mei"))
        print()
        imprime(por_uf, limite=10)
    else:
        print("\n  Nenhum optante pelo MEI — consistente com a regra.")

    titulo("4. Simples Nacional")
    simples = df["opcao_simples_descricao"].value_counts(dropna=False)
    imprime(simples.rename_axis("opcao_simples")
            .reset_index(name="estabelecimentos"))
    print(f"\n  '{ROTULO_SEM_REGISTRO_SIMPLES}' é ausência de registro na")
    print("  tabela do Simples, não recusa.")

    titulo("5. Porte")
    porte = df["porte_empresa_descricao"].value_counts(dropna=False)
    imprime(porte.rename_axis("porte").reset_index(name="estabelecimentos"))

    titulo("6. SCP, para comparação")
    scp = int((df["natureza_juridica"] == NATUREZA_SCP).sum())
    scp_ativa = int(((df["natureza_juridica"] == NATUREZA_SCP)
                     & (df["situacao_cadastral_descricao"]
                        == ROTULO_ATIVA)).sum())
    print(f"  Sociedade em Conta de Participação: {scp:,} "
          f"({scp_ativa:,} ativas)".replace(",", "."))
    print(f"  {scp / len(df) * 100:.1f}% dos estabelecimentos de enfermagem")

    titulo("Nada foi gravado")
    print("  Só impressão. publicado/ e dados/ não foram tocados.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
