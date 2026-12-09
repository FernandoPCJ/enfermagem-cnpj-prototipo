"""
Conversão .dbc -> DataFrame.

O .dbc do DATASUS é um DBF comprimido com PKWare DCL implode, e nenhuma
biblioteca comum de DBF abre direto. São duas etapas: descomprimir e ler.

Instalação no Windows:

    pip install datasus-dbc dbfread

`datasus-dbc` distribui wheel pronta (núcleo em Rust), então não exige
compilador nem Visual C++ Build Tools. `pyreaddbc` serve de alternativa, mas
depende de extensão em C e costuma falhar na instalação no Windows.

Separado do script de conversão porque o processamento em lote precisa da
mesma coisa, sem passar por arquivo de linha de comando.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

ENCODING_PADRAO = "latin-1"


class SemDescompressor(RuntimeError):
    """Nenhum backend de .dbc instalado."""


class SemLeitorDbf(RuntimeError):
    """dbfread não instalado."""


MENSAGEM_INSTALACAO = (
    "pip install datasus-dbc dbfread\n"
    "(alternativa para o .dbc: pip install pyreaddbc)"
)


def descomprime(caminho_dbc, caminho_dbf) -> str:
    """.dbc -> .dbf com o backend que estiver instalado. Devolve qual usou."""
    try:
        import datasus_dbc
    except ImportError:
        pass
    else:
        datasus_dbc.decompress(str(caminho_dbc), str(caminho_dbf))
        return "datasus-dbc"

    try:
        from pyreaddbc import dbc2dbf
    except ImportError:
        pass
    else:
        dbc2dbf(str(caminho_dbc), str(caminho_dbf))
        return "pyreaddbc"

    raise SemDescompressor(
        "nenhum descompressor de .dbc instalado.\n" + MENSAGEM_INSTALACAO)


def le_dbf(caminho_dbf, encoding: str = ENCODING_PADRAO) -> pd.DataFrame:
    try:
        from dbfread import DBF
    except ImportError as erro:
        raise SemLeitorDbf(
            "falta o leitor de DBF.\n" + MENSAGEM_INSTALACAO) from erro
    tabela = DBF(str(caminho_dbf), encoding=encoding,
                 char_decode_errors="replace")
    return pd.DataFrame(iter(tabela))


def para_dataframe(caminho_dbc, pasta_trabalho, encoding: str = ENCODING_PADRAO,
                   manter_dbf: bool = False) -> tuple[pd.DataFrame, str]:
    """.dbc -> (DataFrame, backend usado), com o .dbf como intermediário."""
    caminho_dbc = Path(caminho_dbc)
    pasta_trabalho = Path(pasta_trabalho)
    pasta_trabalho.mkdir(parents=True, exist_ok=True)
    caminho_dbf = pasta_trabalho / (caminho_dbc.stem + ".dbf")

    backend = descomprime(caminho_dbc, caminho_dbf)
    try:
        df = le_dbf(caminho_dbf, encoding)
    finally:
        if not manter_dbf and caminho_dbf.exists():
            caminho_dbf.unlink()
    return df, backend
