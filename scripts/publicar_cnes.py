"""
Grava os agregados do CNES em publicado/cnes_<AAAA-MM>/.

    python scripts/publicar_cnes.py --competencia 2026-08

Só agregados. O modulo de publicação recusa a escrita se encontrar coluna ou
valor que identifique profissional ou estabelecimento.

Esta é a única parte do pipeline do CNES que escreve em publicado/. Rode a
validação antes (scripts/validar_cnes_nacional.py), que não escreve nada.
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
import cnes_publicacao as pub  # noqa: E402
from cnpj_layout import NATUREZA_SCP  # noqa: E402

cnes.prepara_saida_utf8()

PASTA_TABELAS = Path("dados/cnes/tabelas")
PARQUET_CNPJ = Path("dados/processados/estabelecimentos_enfermagem_2026-08.parquet")


def _na_tela(mensagem: str) -> None:
    """Progresso vai para stderr: com "> arquivo.txt" continua na tela."""
    print(mensagem, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Grava publicado/cnes_<AAAA-MM>/ com os agregados.")
    parser.add_argument("--competencia", required=True)
    parser.add_argument("--ufs", nargs="*", default=None)
    parser.add_argument("--processados", type=Path, default=cnes.PASTA_PROCESSADOS)
    parser.add_argument("--tabelas", type=Path, default=PASTA_TABELAS)
    parser.add_argument("--cnpj", type=Path, default=PARQUET_CNPJ)
    parser.add_argument("--publicado", type=Path, default=None,
                        help="raiz de publicado/ (padrão: publicado/)")
    args = parser.parse_args(argv)

    competencia = cnes.normaliza_competencia(args.competencia)
    rotulo = cnes.rotulo_competencia(competencia)
    tabelas = cnes_cnv.carrega_tabelas(args.tabelas)

    disponiveis = [uf for uf in cnes.UFS
                   if cnes.caminho_parquet_enfermagem(
                       uf, competencia, args.processados).is_file()]
    ufs = [u.upper() for u in args.ufs] if args.ufs else disponiveis
    if not ufs:
        print("nenhum parquet encontrado; rode processar_cnes.py primeiro",
              file=sys.stderr)
        return 1
    if len(ufs) < 27:
        print(f"ATENÇÃO: só {len(ufs)} UF(s). O total nacional publicado vai "
              "cobrir só elas.")

    receita_toda = None
    if args.cnpj.is_file():
        receita_toda = pd.read_parquet(args.cnpj, columns=[
            "cnpj_completo", "natureza_juridica", "natureza_juridica_descricao",
            "situacao_cadastral_descricao", "uf"])
    else:
        print(f"sem o parquet da Receita ({args.cnpj}): "
              f"{pub.ARQUIVO_RECEITA} sai vazio")

    print(f"competência {rotulo} · {len(ufs)} UF(s)")
    acumulador = agg.carrega_e_acumula(
        ufs, competencia, args.processados, tabelas, receita_toda, NATUREZA_SCP,
        aviso=_na_tela)

    municipios = agg.tabela_de_municipios(tabelas.get("municipio"))
    _, fusoes = agg.canoniza_municipios(municipios)

    # o total nacional precisa do CNS, então sai antes de esquecê-lo
    nacional = acumulador.nacional()
    try:
        pasta = pub.escreve_publicacao(acumulador, rotulo, args.publicado,
                                       fusoes)
    except pub.VazamentoNaPublicacao as erro:
        print(f"\nPUBLICAÇÃO RECUSADA: {erro}", file=sys.stderr)
        print("Nada foi gravado.", file=sys.stderr)
        return 2
    finally:
        acumulador.esquece_identificadores()

    print(f"\ngravado em {pasta}")
    for arquivo in sorted(pasta.iterdir()):
        print(f"  {arquivo.name:<32} {arquivo.stat().st_size / 1024:>8.1f} KB")
    print(f"\nnacional.json: {nacional['vinculos']:,} vínculos, "
          f"{nacional['profissionais_deduplicados']:,} profissionais")
    print("\nO CNS usado para deduplicar não foi gravado. Confira com:")
    print("  python -m pytest tests/test_cnes_publicacao.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
