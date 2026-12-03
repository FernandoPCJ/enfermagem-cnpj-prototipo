"""
Gera a versão PUBLICÁVEL do conjunto: o que pode ir para o GitHub e rodar no
Streamlit Community Cloud.

O parquet completo (dados/processados/) tem razão social, nome fantasia, CNPJ,
endereço, telefones e e-mail. Ele fica só na máquina e é ignorado pelo git.
O que vai para o repositório é o que este módulo escreve em publicado/:

  publicado/<AAAA-MM>/estabelecimentos_<AAAA-MM>.parquet
      sem nenhum campo da lista CAMPOS_SENSIVEIS, com empresa_id no lugar
      do cnpj_basico
  publicado/<AAAA-MM>/dicionario_<AAAA-MM>.json
      estatísticas de TODOS os campos, inclusive os sensíveis (tipo, %
      preenchido, nº de distintos e um exemplo já mascarado), calculadas
      sobre o parquet completo

Sobre o empresa_id
------------------
A contagem de "empresas distintas" precisa agrupar por empresa, não precisa
saber qual empresa. Um sha256 com sal fixo no código NÃO resolve isso: o
cnpj_basico tem 8 dígitos, ou seja 100 milhões de valores possíveis, e o sal
estaria no repositório junto com os dados — qualquer pessoa percorre os 10^8
candidatos em segundos e reverte o hash inteiro. Hash salgado só protege
quando o sal fica fora do que se publica.

Então aqui o cnpj_basico é trocado por um id sequencial denso (1, 2, 3...).
A ordem em que os ids são distribuídos vem de um sha256 com sal — só para
embaralhar, e o hash é descartado em seguida. O que sobra no arquivo é
"1..N", que agrupa perfeitamente e não guarda nenhuma informação sobre o
CNPJ: saber todos os ids não diz nada sobre quais empresas estão ali, mesmo
com o sal em mãos.

O id vale dentro de uma competência. A mesma empresa pode receber ids
diferentes em competências diferentes, porque o conjunto muda.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from cnpj_agregados import (
    exemplo_do_campo,
    preenchimento_do_campo,
    tipo_amigavel,
)
from cnpj_dicionario import DESCRICOES, origem_do_campo
from cnpj_layout import CAMPOS_SENSIVEIS

PASTA_PUBLICADO = Path("publicado")

COLUNA_EMPRESA_ID = "empresa_id"

# Sal do embaralhamento dos ids. Pode ficar no repositório: ele só decide a
# ORDEM dos ids, e a ordem não é reversível (ver o docstring do módulo).
SAL_EMPRESA_ID = "enfermagem-cnpj-prototipo"


# --------------------------------------------------------------------------
# Caminhos
# --------------------------------------------------------------------------


def pasta_da_competencia(competencia: str, raiz: Path = PASTA_PUBLICADO) -> Path:
    return Path(raiz) / competencia


def caminho_parquet_publicado(competencia: str, raiz: Path = PASTA_PUBLICADO) -> Path:
    return pasta_da_competencia(competencia, raiz) / f"estabelecimentos_{competencia}.parquet"


def caminho_dicionario(competencia: str, raiz: Path = PASTA_PUBLICADO) -> Path:
    return pasta_da_competencia(competencia, raiz) / f"dicionario_{competencia}.json"


# --------------------------------------------------------------------------
# empresa_id
# --------------------------------------------------------------------------


def monta_empresa_id(cnpj_basico: pd.Series, sal: str = SAL_EMPRESA_ID) -> pd.Series:
    """Troca o cnpj_basico por um id sequencial denso (1..N).

    Os ids são distribuídos na ordem do sha256(sal + cnpj_basico), só para
    não seguir a ordem dos arquivos (que acompanha o próprio CNPJ e deixaria
    vazar a ordenação). O hash não vai para lugar nenhum.
    """
    texto = cnpj_basico.astype("object").fillna("").astype(str).str.strip()
    distintos = [c for c in pd.unique(texto) if c != ""]
    embaralhados = sorted(
        distintos,
        key=lambda c: hashlib.sha256(f"{sal}{c}".encode("utf-8")).hexdigest(),
    )
    mapa = {cnpj: posicao + 1 for posicao, cnpj in enumerate(embaralhados)}
    return texto.map(mapa).astype("Int64")


# --------------------------------------------------------------------------
# Parquet publicável
# --------------------------------------------------------------------------


def colunas_publicaveis(colunas) -> list[str]:
    """As colunas que sobrevivem, na ordem original."""
    return [c for c in colunas if c not in CAMPOS_SENSIVEIS]


def dataframe_publicavel(df: pd.DataFrame) -> pd.DataFrame:
    """Remove todo campo sensível e põe empresa_id no lugar do cnpj_basico."""
    publicavel = df[colunas_publicaveis(df.columns)].copy()
    if "cnpj_basico" in df.columns:
        publicavel.insert(0, COLUNA_EMPRESA_ID, monta_empresa_id(df["cnpj_basico"]))
    confere_parquet_publicavel(publicavel)
    return publicavel


def confere_parquet_publicavel(df: pd.DataFrame) -> None:
    """Última barreira antes de gravar: nenhuma coluna sensível passou.

    Erra alto de propósito. É melhor falhar a geração do que publicar dado
    pessoal por causa de uma coluna nova que ninguém classificou.
    """
    vazadas = sorted(set(df.columns) & CAMPOS_SENSIVEIS)
    if vazadas:
        raise ValueError(
            "campo sensível no parquet de publicação: " + ", ".join(vazadas)
        )


# --------------------------------------------------------------------------
# Dicionário em JSON
# --------------------------------------------------------------------------


def estatisticas_dos_campos(df: pd.DataFrame) -> list[dict]:
    """Estatísticas de todos os campos do parquet COMPLETO.

    O exemplo de um campo sensível já sai mascarado (exemplo_do_campo troca
    por TEXTO_OCULTO), então o JSON pode ir para o repositório.
    """
    publicaveis = set(colunas_publicaveis(df.columns))
    campos = []
    for campo in df.columns:
        serie = df[campo]
        campos.append({
            "campo": campo,
            "origem": origem_do_campo(campo),
            "descricao": DESCRICOES.get(campo, "—"),
            "tipo": tipo_amigavel(serie),
            "preenchido_pct": round(preenchimento_do_campo(serie), 1),
            "distintos": int(serie.nunique(dropna=True)),
            "exemplo": exemplo_do_campo(serie, campo),
            "sensivel": campo in CAMPOS_SENSIVEIS,
            "no_parquet_publicado": campo in publicaveis,
        })
    # empresa_id não existe no parquet completo, mas existe no publicado
    campos.append({
        "campo": COLUNA_EMPRESA_ID,
        "origem": "Derivado neste projeto",
        "descricao": DESCRICOES.get(COLUNA_EMPRESA_ID, "—"),
        "tipo": "número inteiro",
        "preenchido_pct": 100.0 if "cnpj_basico" in df.columns else 0.0,
        "distintos": int(df["cnpj_basico"].nunique()) if "cnpj_basico" in df.columns else 0,
        "exemplo": "1",
        "sensivel": False,
        "no_parquet_publicado": True,
    })
    return campos


def monta_dicionario(df: pd.DataFrame, competencia: str) -> dict:
    return {
        "competencia": competencia,
        "gerado_em": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_linhas": int(len(df)),
        "empresas_distintas": (
            int(df["cnpj_basico"].nunique()) if "cnpj_basico" in df.columns else None
        ),
        "observacao": (
            "Estatísticas calculadas sobre o conjunto completo da competência, "
            "antes da remoção dos campos sensíveis. Campos sensíveis aparecem "
            "aqui com exemplo mascarado e não estão no parquet publicado."
        ),
        "campos": estatisticas_dos_campos(df),
    }


def confere_dicionario(dicionario: dict) -> None:
    """Nenhum exemplo de campo sensível pode ter escapado sem máscara."""
    from cnpj_layout import TEXTO_OCULTO

    for campo in dicionario["campos"]:
        if campo["sensivel"] and campo["exemplo"] != TEXTO_OCULTO:
            raise ValueError(
                f"exemplo não mascarado no dicionário: {campo['campo']}"
            )


# --------------------------------------------------------------------------
# Escrita
# --------------------------------------------------------------------------


def escreve_publicacao(df: pd.DataFrame, competencia: str,
                       raiz: Path = PASTA_PUBLICADO) -> dict[str, Path]:
    """Grava o parquet limpo e o dicionário JSON. Devolve os caminhos."""
    pasta = pasta_da_competencia(competencia, raiz)
    pasta.mkdir(parents=True, exist_ok=True)

    publicavel = dataframe_publicavel(df)
    destino_parquet = caminho_parquet_publicado(competencia, raiz)
    publicavel.to_parquet(destino_parquet, index=False)

    dicionario = monta_dicionario(df, competencia)
    confere_dicionario(dicionario)
    destino_json = caminho_dicionario(competencia, raiz)
    with destino_json.open("w", encoding="utf-8") as fh:
        json.dump(dicionario, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    return {"parquet": destino_parquet, "dicionario": destino_json}


def le_dicionario(competencia: str, raiz: Path = PASTA_PUBLICADO) -> dict:
    with caminho_dicionario(competencia, raiz).open(encoding="utf-8") as fh:
        return json.load(fh)
