"""
Agregações usadas pelo app. Separadas do app.py para poderem ser testadas sem
subir o Streamlit.

Tudo aqui devolve número agregado. Nenhuma função retorna linha identificável
de estabelecimento (nome, CNPJ, endereço ou contato).
"""

from __future__ import annotations

import pandas as pd

from cnpj_layout import (
    CAMPOS_SENSIVEIS,
    ORDEM_OPCAO,
    TEXTO_OCULTO,
    ano_mes_da_competencia,
    e_scp,
    rotulo_opcao,
)

ROTULO_ATIVA = "ATIVA"
SEM_MUNICIPIO = "(sem município)"


# --------------------------------------------------------------------------
# Situação cadastral
# --------------------------------------------------------------------------


def somente_ativos(df: pd.DataFrame) -> pd.DataFrame:
    """Recorta só os estabelecimentos com situação cadastral ATIVA."""
    if "situacao_cadastral_descricao" not in df.columns:
        return df
    return df[df["situacao_cadastral_descricao"] == ROTULO_ATIVA]


def aplica_recorte_de_situacao(df: pd.DataFrame, apenas_ativos: bool) -> pd.DataFrame:
    return somente_ativos(df) if apenas_ativos else df


# --------------------------------------------------------------------------
# Simples / MEI
# --------------------------------------------------------------------------


def serie_opcao(df: pd.DataFrame, coluna: str) -> pd.Series:
    """Contagem de opcao_simples / opcao_mei com rótulo e ordem fixos.

    A ordem é sempre SIM, NÃO, SEM REGISTRO NO SIMPLES, e as três categorias
    aparecem mesmo quando valem zero — assim o gráfico não muda de forma
    conforme o filtro.
    """
    if coluna not in df.columns:
        return pd.Series(dtype="int64")
    rotulos = df[coluna].map(rotulo_opcao)
    contagem = rotulos.value_counts()
    return contagem.reindex(ORDEM_OPCAO).fillna(0).astype("int64")


def conta_opcao(df: pd.DataFrame, coluna: str, rotulo: str) -> int:
    """Número absoluto de uma das categorias (útil quando a barra é invisível)."""
    return int(serie_opcao(df, coluna).get(rotulo, 0))


# --------------------------------------------------------------------------
# Evolução
# --------------------------------------------------------------------------


def aberturas_por_ano(df: pd.DataFrame, competencia: str) -> tuple[pd.DataFrame, int | None]:
    """Aberturas por ano de início de atividade.

    Devolve (tabela, ano_parcial). `ano_parcial` é o ano da competência quando
    ele aparece nos dados: esse ano está incompleto, porque a competência cobre
    só até o mês dela. O ano sai da competência, nunca fixo no código.
    """
    vazio = pd.DataFrame({"ano": pd.Series(dtype="int64"),
                          "aberturas": pd.Series(dtype="int64"),
                          "parcial": pd.Series(dtype="bool")})
    if "ano_inicio_atividade" not in df.columns:
        return vazio, None

    anos = df["ano_inicio_atividade"].dropna()
    if anos.empty:
        return vazio, None

    ano_competencia, _mes = ano_mes_da_competencia(competencia)
    tabela = (
        anos.astype(int).value_counts().sort_index()
        .rename_axis("ano").reset_index(name="aberturas")
    )
    tabela["parcial"] = tabela["ano"] == ano_competencia
    ano_parcial = ano_competencia if bool(tabela["parcial"].any()) else None
    return tabela, ano_parcial


# --------------------------------------------------------------------------
# Território
# --------------------------------------------------------------------------


def _rotulo_municipio(df: pd.DataFrame) -> pd.Series:
    """"FORTALEZA (CE)" — o nome sozinho se repete entre estados."""
    nome = df["municipio_descricao"].astype("object").fillna("").astype(str).str.strip()
    if "uf" in df.columns:
        uf = df["uf"].astype("object").fillna("").astype(str).str.strip()
    else:
        uf = pd.Series("", index=df.index)
    com_uf = nome.where(uf == "", nome + " (" + uf + ")")
    # município vazio não ganha sufixo de UF: o rótulo tem de ser exatamente
    # SEM_MUNICIPIO para o filtro de tabela_pontos_atencao reconhecê-lo.
    return com_uf.where(nome != "", SEM_MUNICIPIO)


def ranking_municipios(df: pd.DataFrame, top: int = 20) -> pd.Series:
    """Municípios com mais estabelecimentos, por nome + UF."""
    if "municipio_descricao" not in df.columns or df.empty:
        return pd.Series(dtype="int64")
    validos = df[df["municipio_descricao"].astype("object").fillna("").astype(str).str.strip() != ""]
    if validos.empty:
        return pd.Series(dtype="int64")
    return _rotulo_municipio(validos).value_counts().head(top)


def tabela_pontos_atencao(df: pd.DataFrame, top: int = 20) -> pd.DataFrame:
    """Indicadores agregados dos municípios com mais estabelecimentos.

    Serve para investigar concentração incomum: um município pequeno com muitos
    registros, poucos ativos, muita Sociedade em Conta de Participação ou quase
    só matrizes merece um olhar. Só agregados — nenhuma coluna identifica
    estabelecimento.
    """
    colunas = ["Município", "Total", "% ativos", "% SCP", "% matriz",
               "Natureza jurídica mais comum"]
    if df.empty or "municipio_descricao" not in df.columns:
        return pd.DataFrame(columns=colunas)

    trabalho = df.copy()
    trabalho["_municipio"] = _rotulo_municipio(trabalho)
    trabalho = trabalho[trabalho["_municipio"] != SEM_MUNICIPIO]
    if trabalho.empty:
        return pd.DataFrame(columns=colunas)

    codigos = trabalho.get("natureza_juridica")
    descricoes = trabalho.get("natureza_juridica_descricao")
    trabalho["_scp"] = [
        e_scp(c, d)
        for c, d in zip(
            codigos if codigos is not None else [None] * len(trabalho),
            descricoes if descricoes is not None else [None] * len(trabalho),
        )
    ]
    trabalho["_ativa"] = trabalho.get(
        "situacao_cadastral_descricao", pd.Series(index=trabalho.index, dtype="object")
    ) == ROTULO_ATIVA
    trabalho["_matriz"] = trabalho.get(
        "identificador_matriz_filial_descricao",
        pd.Series(index=trabalho.index, dtype="object"),
    ) == "MATRIZ"

    maiores = trabalho["_municipio"].value_counts().head(top).index

    linhas = []
    for municipio in maiores:
        recorte = trabalho[trabalho["_municipio"] == municipio]
        total = len(recorte)
        linhas.append({
            "Município": municipio,
            "Total": total,
            "% ativos": round(recorte["_ativa"].mean() * 100, 1),
            "% SCP": round(recorte["_scp"].mean() * 100, 1),
            "% matriz": round(recorte["_matriz"].mean() * 100, 1),
            "Natureza jurídica mais comum": _natureza_mais_comum(recorte),
        })
    return pd.DataFrame(linhas, columns=colunas)


def _natureza_mais_comum(df: pd.DataFrame) -> str:
    if "natureza_juridica_descricao" not in df.columns:
        return "—"
    valores = df["natureza_juridica_descricao"].astype("object").fillna("").astype(str).str.strip()
    valores = valores[valores != ""]
    if valores.empty:
        return "—"
    return str(valores.mode().iloc[0])


# --------------------------------------------------------------------------
# Dicionário de dados (lógica pura; a exibição fica no app)
# --------------------------------------------------------------------------


def exemplo_do_campo(serie: pd.Series, campo: str) -> str:
    """Um exemplo de valor, ou o aviso de dado sensível."""
    if campo in CAMPOS_SENSIVEIS:
        return TEXTO_OCULTO
    validos = serie.dropna()
    if pd.api.types.is_datetime64_any_dtype(serie):
        if validos.empty:
            return "—"
        # sem o "00:00:00": a Receita só informa a data
        return pd.Timestamp(validos.iloc[0]).strftime("%Y-%m-%d")
    validos = validos[validos.astype(str).str.strip() != ""]
    if validos.empty:
        return "—"
    valor = str(validos.iloc[0]).strip()
    return valor[:60] + ("…" if len(valor) > 60 else "")


def preenchimento_do_campo(serie: pd.Series) -> float:
    """% de linhas com valor útil (nulo e string vazia não contam)."""
    if len(serie) == 0:
        return 0.0
    preenchidos = serie.notna()
    e_texto = not (
        pd.api.types.is_numeric_dtype(serie)
        or pd.api.types.is_datetime64_any_dtype(serie)
        or pd.api.types.is_bool_dtype(serie)
    )
    if e_texto:
        # string vazia não conta como preenchido
        preenchidos &= serie.astype("object").fillna("").astype(str).str.strip() != ""
    return float(preenchidos.mean() * 100)


def tipo_amigavel(serie: pd.Series) -> str:
    if pd.api.types.is_datetime64_any_dtype(serie):
        return "data"
    if pd.api.types.is_integer_dtype(serie):
        return "número inteiro"
    if pd.api.types.is_float_dtype(serie):
        return "número decimal"
    if pd.api.types.is_bool_dtype(serie):
        return "booleano"
    return "texto"
