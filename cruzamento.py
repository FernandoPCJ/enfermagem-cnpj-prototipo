"""
Indicadores que cruzam as duas bases: CNPJ (estabelecimentos) × COFEN
(profissionais inscritos).

As duas bases contam coisas diferentes e em datas diferentes. O COFEN conta
PROFISSIONAIS inscritos nos Conselhos Regionais; o CNPJ conta
ESTABELECIMENTOS com CNAE 8650-0/01. Um profissional não é um
estabelecimento, e um estabelecimento pode ter muitos profissionais ou
nenhum. Nada aqui soma as duas, e todo indicador é uma razão explícita
("estabelecimentos por 1.000 profissionais"), nunca uma diferença.
"""

from __future__ import annotations

import pandas as pd

from cnpj_layout import e_scp
from cofen import normaliza_nome_municipio, por_mil, chave_municipio

ROTULO_ATIVA = "ATIVA"


# --------------------------------------------------------------------------
# Lado do CNPJ
# --------------------------------------------------------------------------


def _marca_colunas(df: pd.DataFrame) -> pd.DataFrame:
    trabalho = df.copy()
    trabalho["_ativa"] = trabalho.get(
        "situacao_cadastral_descricao",
        pd.Series(index=trabalho.index, dtype="object")) == ROTULO_ATIVA
    codigos = trabalho.get("natureza_juridica")
    descricoes = trabalho.get("natureza_juridica_descricao")
    trabalho["_scp"] = [
        e_scp(c, d)
        for c, d in zip(
            codigos if codigos is not None else [None] * len(trabalho),
            descricoes if descricoes is not None else [None] * len(trabalho),
        )
    ]
    return trabalho


def agrega_cnpj_por_uf(df: pd.DataFrame) -> pd.DataFrame:
    trabalho = _marca_colunas(df)
    return (
        trabalho.groupby("uf", as_index=False)
        .agg(estabelecimentos=("uf", "size"),
             ativos=("_ativa", "sum"),
             scp=("_scp", "sum"))
    )


def agrega_cnpj_por_municipio(df: pd.DataFrame) -> pd.DataFrame:
    trabalho = _marca_colunas(df)
    trabalho["municipio_normalizado"] = [
        chave_municipio(uf, nome)[1]
        for uf, nome in zip(trabalho["uf"], trabalho["municipio_descricao"])
    ]
    trabalho = trabalho[trabalho["municipio_normalizado"] != ""]
    return (
        trabalho.groupby(["uf", "municipio_normalizado"], as_index=False)
        .agg(municipio_receita=("municipio_descricao", "first"),
             estabelecimentos=("uf", "size"),
             ativos=("_ativa", "sum"),
             scp=("_scp", "sum"))
    )


# --------------------------------------------------------------------------
# Tabelas cruzadas
# --------------------------------------------------------------------------


def _acrescenta_indicadores(tabela: pd.DataFrame) -> pd.DataFrame:
    tabela["ativos_por_mil_prof"] = [
        por_mil(a, p) for a, p in zip(tabela["ativos"], tabela["profissionais"])
    ]
    tabela["scp_por_mil_prof"] = [
        por_mil(s, p) for s, p in zip(tabela["scp"], tabela["profissionais"])
    ]
    tabela["pct_scp"] = [
        round(s / e * 100, 1) if e else None
        for s, e in zip(tabela["scp"], tabela["estabelecimentos"])
    ]
    return tabela


def tabela_por_uf(df_cnpj: pd.DataFrame, df_uf_cofen: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por UF, com os dois lados e as razões entre eles."""
    cnpj = agrega_cnpj_por_uf(df_cnpj)
    cofen_uf = df_uf_cofen[["uf", "total_profissionais"]].rename(
        columns={"total_profissionais": "profissionais"})
    tabela = cofen_uf.merge(cnpj, on="uf", how="outer")
    for coluna in ("estabelecimentos", "ativos", "scp", "profissionais"):
        tabela[coluna] = tabela[coluna].fillna(0).astype("int64")
    tabela = _acrescenta_indicadores(tabela)
    return tabela.sort_values("profissionais", ascending=False).reset_index(drop=True)


def tabela_por_municipio(df_cnpj: pd.DataFrame,
                         df_mun_cofen: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por município presente nas duas bases."""
    cnpj = agrega_cnpj_por_municipio(df_cnpj)
    cofen_mun = df_mun_cofen[
        ["uf", "municipio_normalizado", "municipio_cofen", "total_profissionais"]
    ].rename(columns={"total_profissionais": "profissionais"})
    tabela = cofen_mun.merge(cnpj, on=["uf", "municipio_normalizado"], how="inner")
    for coluna in ("estabelecimentos", "ativos", "scp", "profissionais"):
        tabela[coluna] = tabela[coluna].fillna(0).astype("int64")
    tabela["municipio"] = tabela["municipio_cofen"].astype(str) + " (" + tabela["uf"] + ")"
    tabela = _acrescenta_indicadores(tabela)
    return tabela.sort_values("profissionais", ascending=False).reset_index(drop=True)


# --------------------------------------------------------------------------
# Cards nacionais
# --------------------------------------------------------------------------


def cards_nacionais(df_cnpj: pd.DataFrame, nacional: dict) -> dict:
    """Números do topo da aba.

    Os de profissionais vêm do arquivo nacional do COFEN (que inclui os sem
    UF); os de estabelecimentos, do recorte de CNPJ que estiver na tela.
    """
    totais = nacional.get("totalizadores") or {}
    profissionais = int(totais.get("total_profissionais") or 0)
    ativos = int((df_cnpj.get(
        "situacao_cadastral_descricao",
        pd.Series(dtype="object")) == ROTULO_ATIVA).sum())
    return {
        "profissionais": profissionais,
        "enfermeiros": int(totais.get("enfermeiros") or 0),
        "tecnicos": int(totais.get("tecnicos") or 0),
        "auxiliares": int(totais.get("auxiliares") or 0),
        "nao_localizados": int(totais.get("nao_localizados") or 0),
        "estabelecimentos": int(len(df_cnpj)),
        "estabelecimentos_ativos": ativos,
        "ativos_por_mil_prof": por_mil(ativos, profissionais),
    }


# --------------------------------------------------------------------------
# Fora do padrão
# --------------------------------------------------------------------------


def marca_destaques(tabela: pd.DataFrame, fator: float = 4.0,
                    minimo_profissionais: int = 200) -> pd.DataFrame:
    """Marca municípios muito acima da razão nacional de ativos por mil.

    Critério explícito, para poder ser contestado: município com pelo menos
    `minimo_profissionais` profissionais e razão `fator` vezes maior que a
    razão do conjunto todo.
    """
    resultado = tabela.copy()
    total_ativos = int(resultado["ativos"].sum())
    total_prof = int(resultado["profissionais"].sum())
    referencia = por_mil(total_ativos, total_prof)
    if referencia is None:
        resultado["destaque"] = False
        resultado.attrs["referencia_por_mil"] = None
        return resultado

    limite = referencia * fator
    resultado["destaque"] = [
        bool(p >= minimo_profissionais and r is not None and r >= limite)
        for p, r in zip(resultado["profissionais"], resultado["ativos_por_mil_prof"])
    ]
    resultado.attrs["referencia_por_mil"] = referencia
    resultado.attrs["limite_por_mil"] = limite
    return resultado


def ranking_por_mil(tabela: pd.DataFrame, minimo_profissionais: int = 500,
                    top: int = 20) -> pd.DataFrame:
    """Municípios com mais estabelecimentos ativos por 1.000 profissionais.

    O mínimo de profissionais existe para o ranking não ser tomado por
    município pequeno, onde dois ou três estabelecimentos produzem uma razão
    enorme sem significar nada.
    """
    recorte = tabela[
        (tabela["profissionais"] >= minimo_profissionais)
        & tabela["ativos_por_mil_prof"].notna()
    ]
    return (
        recorte.sort_values("ativos_por_mil_prof", ascending=False)
        .head(top).reset_index(drop=True)
    )
