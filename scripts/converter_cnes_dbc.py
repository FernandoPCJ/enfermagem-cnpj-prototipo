"""
Converte PF<UF><AAMM>.dbc em parquet legível.

    python scripts/converter_cnes_dbc.py --arquivo dados/cnes/brutos/PFCE2608.dbc

O .dbc do DATASUS é um DBF comprimido com PKWare DCL implode — nenhuma
biblioteca comum de DBF abre direto. São duas etapas: descomprimir para .dbf
e depois ler o .dbf.

Instalação no Windows (uma linha):

    pip install datasus-dbc dbfread

`datasus-dbc` é a escolha mais simples: distribui wheel pronta (o núcleo é em
Rust), então não precisa de compilador nem de Visual C++ Build Tools. Foi por
isso que preferi a ela em vez de `pyreaddbc`, que depende de extensão em C e
costuma falhar na instalação no Windows.

Se a wheel não existir para a sua versão de Python, a alternativa é:

    pip install pyreaddbc

O script tenta os backends disponíveis em ordem e diz qual usou. Não consegui
testar nenhum dos dois: este ambiente está sem internet e sem os pacotes.

ATENÇÃO — dado pessoal. O PF traz nome e, dependendo da competência, CPF e CNS
de profissionais reais. O parquet vai para `dados/cnes/processados/`, que o
`.gitignore` cobre inteiro. Nada disto pode ir para `publicado/`.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import cnes  # noqa: E402
import cnes_dbc  # noqa: E402

cnes.prepara_saida_utf8()

ENCODING_PADRAO = "latin-1"


def descomprime(caminho_dbc: Path, caminho_dbf: Path) -> str:
    return cnes_dbc.descomprime(caminho_dbc, caminho_dbf)


def le_dbf(caminho_dbf: Path, encoding: str) -> pd.DataFrame:
    return cnes_dbc.le_dbf(caminho_dbf, encoding)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Converte um PF .dbc do CNES em parquet.")
    parser.add_argument("--arquivo", required=True, type=Path,
                        help="caminho do .dbc baixado")
    parser.add_argument("--destino", type=Path, default=cnes.PASTA_PROCESSADOS,
                        help=f"pasta de saída (padrão: {cnes.PASTA_PROCESSADOS})")
    parser.add_argument("--encoding", default=ENCODING_PADRAO,
                        help=f"encoding do DBF (padrão: {ENCODING_PADRAO}; "
                             "tente cp850 se os acentos saírem errados)")
    parser.add_argument("--manter-dbf", action="store_true",
                        help="não apaga o .dbf intermediário")
    args = parser.parse_args(argv)

    if not args.arquivo.is_file():
        parser.error(f"arquivo não encontrado: {args.arquivo}")

    partes = cnes.partes_do_nome(args.arquivo.name)
    if partes is None:
        parser.error(
            f"nome fora do padrão PF<UF><AAMM>.dbc: {args.arquivo.name}")
    uf, competencia = partes

    destino_pasta = Path(args.destino)
    destino_pasta.mkdir(parents=True, exist_ok=True)
    caminho_dbf = destino_pasta / f"pf_{uf}_{competencia}.dbf"
    caminho_parquet = destino_pasta / f"pf_{uf}_{competencia}.parquet"

    inicio = time.perf_counter()
    print(f"descomprimindo {args.arquivo.name}")
    backend = descomprime(args.arquivo, caminho_dbf)
    print(f"  backend: {backend} -> {caminho_dbf.name} "
          f"({caminho_dbf.stat().st_size / 1_048_576:.1f} MB)")

    print("lendo o DBF")
    df = le_dbf(caminho_dbf, args.encoding)
    print(f"  {len(df):,} linhas, {len(df.columns)} colunas")

    df.to_parquet(caminho_parquet, index=False)
    print(f"gravado: {caminho_parquet} "
          f"({caminho_parquet.stat().st_size / 1_048_576:.1f} MB)")

    if not args.manter_dbf:
        caminho_dbf.unlink()
        print(f"  .dbf intermediário apagado (use --manter-dbf para guardar)")

    print(f"\ntempo total: {time.perf_counter() - inicio:.0f}s")
    print("\nAVISO: este parquet tem nome e possivelmente CPF/CNS de pessoas "
          "reais.\nEle fica em dados/, que está inteiro no .gitignore. "
          "Não publique.")
    print("\nPróximo passo:")
    print(f"  python scripts/explorar_cnes_pf.py --arquivo {caminho_parquet}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
