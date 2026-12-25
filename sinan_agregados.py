"""
Leitura dos agregados do SINAN publicados em publicado/sinan/.

O SINAN responde o que as outras bases não respondem: o que ACONTECE com
quem trabalha — acidente com material biológico, acidente grave, LER/DORT,
transtorno mental e violência no trabalho. O CNES diz onde a pessoa atende, a
RAIS como ela é contratada; aqui está o adoecimento e o acidente.

Unidade: NOTIFICAÇÃO, não caso e não pessoa. A mesma pessoa notificada duas
vezes conta duas vezes, e caso não notificado não existe aqui. Por isso o
vocabulário desta base é sempre "notificações" ou "casos notificados".

Nenhum número fica fixo neste módulo: tudo sai dos CSV. As colunas são
validadas na leitura, para um arquivo trocado falhar na hora em vez de
produzir gráfico errado.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

import cbo_enfermagem

PASTA_SINAN = Path("publicado") / "sinan"

SEPARADOR = ";"
ENCODING = "utf-8-sig"
DECIMAL = "."

# --------------------------------------------------------------- agravos --

ACBI = "ACBI"
ACGR = "ACGR"
LERD = "LERD"
MENT = "MENT"
VIOL = "VIOL"

AGRAVOS = (ACBI, ACGR, LERD, MENT, VIOL)

NOMES_DE_AGRAVO = {
    ACBI: "Acidente com material biológico",
    ACGR: "Acidente de trabalho grave",
    LERD: "LER/DORT",
    MENT: "Transtorno mental relacionado ao trabalho",
    VIOL: "Violência relacionada ao trabalho",
}

# Nome curto, para caber na legenda de um gráfico
NOMES_CURTOS = {
    ACBI: "Material biológico",
    ACGR: "Acidente grave",
    LERD: "LER/DORT",
    MENT: "Transtorno mental",
    VIOL: "Violência",
}

# ------------------------------------------------------------ categorias --

# Valores COMO ESTÃO GRAVADOS nos CSV (sem acento em "Tecnico", porque o
# script da RAIS grava de um Windows em cp1252). Vêm do cbo_enfermagem.py
# para não haver duas definições do mesmo valor; o que a tela mostra são os
# ROTULOS logo abaixo.
CATEGORIA_ENFERMEIRO = cbo_enfermagem.ENFERMEIRO
CATEGORIA_TECNICO = cbo_enfermagem.TECNICO
CATEGORIA_AUXILIAR = cbo_enfermagem.AUXILIAR
CATEGORIA_OUTROS = cbo_enfermagem.OUTROS_3222

# Enfermagem é só estas três. "Outros 3222" existe nos CSV e fica fora de
# todo gráfico e de todo total desta aba.
CATEGORIAS_ENFERMAGEM = (CATEGORIA_ENFERMEIRO, CATEGORIA_TECNICO,
                         CATEGORIA_AUXILIAR)

# Os rótulos vêm do cbo_enfermagem.py: fonte única para todas as abas.
# Copiá-los aqui foi o que deixou a aba CNES mostrando "ENFERMEIRO".
ROTULOS = {
    CATEGORIA_ENFERMEIRO: cbo_enfermagem.ROTULO_ENFERMEIRO,
    CATEGORIA_TECNICO: cbo_enfermagem.ROTULO_TECNICO,
    CATEGORIA_AUXILIAR: cbo_enfermagem.ROTULO_AUXILIAR,
    CATEGORIA_OUTROS: cbo_enfermagem.ROTULO_OUTROS,
}

# ---------------------------------------------------------------- séries --

FINAL = "final"
PRELIMINAR = "preliminar"

ORDEM_FAIXAS = ("até 24", "25 a 34", "35 a 44", "45 a 54", "55+", "Ignorada")
ORDEM_SEXO = ("Feminino", "Masculino", "Ignorado")
ORDEM_RACA = ("Branca", "Preta", "Parda", "Amarela", "Indígena",
              "Ignorado", "Sem informação")

# ------------------------------------------------------- esquema dos CSV --

COLUNAS_ESPERADAS: dict[str, tuple[str, ...]] = {
    "sinan_por_ano": ("agravo", "agravo_nome", "ano", "situacao", "categoria",
                      "notificacoes", "notificacoes_do_agravo_no_ano",
                      "pct_do_agravo_no_ano"),
    "sinan_por_uf": ("agravo", "ano", "uf_codigo", "uf", "categoria",
                     "notificacoes"),
    "sinan_por_sexo": ("agravo", "ano", "categoria", "grupo", "notificacoes"),
    "sinan_por_faixa_etaria": ("agravo", "ano", "categoria", "grupo",
                               "notificacoes"),
    "sinan_por_raca": ("agravo", "ano", "categoria", "grupo", "notificacoes"),
    "sinan_evolucao": ("agravo", "ano", "categoria", "evolucao",
                       "notificacoes"),
    "sinan_completude": ("agravo", "agravo_nome", "ano", "situacao",
                         "total_notificacoes", "sem_ocupacao",
                         "pct_sem_ocupacao"),
}

ARQUIVO_DE_REFERENCIA = "sinan_por_ano"


class SinanIndisponivel(Exception):
    """A pasta ou um arquivo do SINAN não está no lugar esperado."""


class EsquemaInesperado(SinanIndisponivel):
    """Um CSV não tem as colunas que deveria ter.

    Subclasse de `SinanIndisponivel` para a aba tratar as duas com um aviso
    só: em ambos os casos o que ela pode fazer é não desenhar o gráfico.
    """


def pasta(raiz=None) -> Path:
    return Path(raiz) if raiz is not None else PASTA_SINAN


def existe(raiz=None) -> bool:
    """Se há publicação do SINAN. A aba checa antes de desenhar."""
    base = pasta(raiz)
    return base.is_dir() and (base / f"{ARQUIVO_DE_REFERENCIA}.csv").is_file()


def le(nome: str, raiz=None) -> pd.DataFrame:
    """Lê um CSV da publicação e confere as colunas.

    Levanta em vez de devolver vazio: um CSV com esquema diferente do
    esperado produziria gráfico silenciosamente errado, que é pior que uma
    aba que avisa.
    """
    caminho = pasta(raiz) / f"{nome}.csv"
    if not caminho.is_file():
        raise SinanIndisponivel(f"não encontrei {caminho}")
    tabela = pd.read_csv(caminho, sep=SEPARADOR, encoding=ENCODING,
                         decimal=DECIMAL, dtype={"ano": str,
                                                 "uf_codigo": str})
    esperadas = COLUNAS_ESPERADAS.get(nome)
    if esperadas:
        faltando = [c for c in esperadas if c not in tabela.columns]
        if faltando:
            raise EsquemaInesperado(
                f"{nome}.csv: faltam as colunas {faltando}; "
                f"tem {list(tabela.columns)}")
    return tabela


def so_enfermagem(tabela: pd.DataFrame) -> pd.DataFrame:
    """Enfermeiro, técnico e auxiliar — sem "Outros 3222"."""
    if "categoria" not in tabela.columns:
        return tabela
    return tabela[tabela["categoria"].isin(CATEGORIAS_ENFERMAGEM)].copy()


def com_rotulo(tabela: pd.DataFrame) -> pd.DataFrame:
    """Acrescenta `rotulo` (categoria com acento) e `agravo_curto`."""
    saida = tabela.copy()
    if "categoria" in saida.columns:
        saida["rotulo"] = saida["categoria"].map(
            lambda c: ROTULOS.get(c, str(c)))
    if "agravo" in saida.columns:
        saida["agravo_curto"] = saida["agravo"].map(
            lambda a: NOMES_CURTOS.get(a, str(a)))
    return saida


# --------------------------------------------------------------------------
# Uma função por tabela
# --------------------------------------------------------------------------


def por_ano(raiz=None) -> pd.DataFrame:
    return com_rotulo(so_enfermagem(le("sinan_por_ano", raiz)))


def por_uf(raiz=None) -> pd.DataFrame:
    return com_rotulo(so_enfermagem(le("sinan_por_uf", raiz)))


def por_sexo(raiz=None) -> pd.DataFrame:
    return com_rotulo(so_enfermagem(le("sinan_por_sexo", raiz)))


def por_faixa_etaria(raiz=None) -> pd.DataFrame:
    return com_rotulo(so_enfermagem(le("sinan_por_faixa_etaria", raiz)))


def por_raca(raiz=None) -> pd.DataFrame:
    return com_rotulo(so_enfermagem(le("sinan_por_raca", raiz)))


def evolucao(raiz=None) -> pd.DataFrame:
    return com_rotulo(so_enfermagem(le("sinan_evolucao", raiz)))


def completude(raiz=None) -> pd.DataFrame:
    """Completude da ocupação. Não tem coluna `categoria`: é do agravo todo."""
    return com_rotulo(le("sinan_completude", raiz))


# --------------------------------------------------------------------------
# Derivados
# --------------------------------------------------------------------------


def anos(raiz=None) -> list[str]:
    return sorted(le("sinan_completude", raiz)["ano"].astype(str).unique())


def anos_preliminares(raiz=None) -> list[str]:
    """Anos com base preliminar, lidos da coluna `situacao`.

    Não é lista fixa: o corte muda de agravo para agravo (o VIOL fecha um ano
    depois) e muda a cada atualização do DATASUS.
    """
    tabela = le("sinan_completude", raiz)
    preliminares = tabela[tabela["situacao"] == PRELIMINAR]["ano"]
    return sorted(preliminares.astype(str).unique())


def preliminar_por_agravo(raiz=None) -> dict[tuple[str, str], bool]:
    """(agravo, ano) -> é preliminar. O gráfico marca a barra por aqui."""
    tabela = le("sinan_completude", raiz)
    return {(str(l["agravo"]), str(l["ano"])): l["situacao"] == PRELIMINAR
            for _, l in tabela.iterrows()}


def ultimo_ano(raiz=None) -> str:
    return anos(raiz)[-1]


def ultimo_ano_final(agravo: str = ACBI, raiz=None) -> str | None:
    """Último ano com base final de um agravo."""
    tabela = le("sinan_completude", raiz)
    finais = tabela[(tabela["agravo"] == agravo)
                    & (tabela["situacao"] == FINAL)]["ano"]
    return sorted(finais.astype(str).unique())[-1] if len(finais) else None


def total_de_notificacoes(raiz=None) -> int:
    """Notificações de enfermagem somando os cinco agravos e todos os anos."""
    return int(por_ano(raiz)["notificacoes"].sum())


def notificacoes_por_agravo_e_ano(raiz=None) -> pd.DataFrame:
    """Enfermagem somada por agravo e ano, com o total do agravo ao lado.

    O percentual é recalculado da soma das três categorias: o
    `pct_do_agravo_no_ano` do CSV é por categoria, e somá-lo daria o mesmo
    número só por acaso (mesmo denominador) — recalcular deixa explícito de
    onde vem.
    """
    tabela = por_ano(raiz)
    if tabela.empty:
        return tabela
    agrupado = (tabela.groupby(["agravo", "agravo_curto", "ano", "situacao"],
                               as_index=False)
                .agg(notificacoes=("notificacoes", "sum"),
                     total_do_agravo=("notificacoes_do_agravo_no_ano",
                                      "first")))
    agrupado["pct"] = [
        round(n / t * 100, 2) if t else 0.0
        for n, t in zip(agrupado["notificacoes"], agrupado["total_do_agravo"])]
    agrupado["preliminar"] = agrupado["situacao"] == PRELIMINAR
    return agrupado


def participacao(agravo: str, ano: str, raiz=None) -> float | None:
    """% da enfermagem no total do agravo, num ano."""
    tabela = notificacoes_por_agravo_e_ano(raiz)
    linha = tabela[(tabela["agravo"] == agravo) & (tabela["ano"] == str(ano))]
    return float(linha["pct"].iloc[0]) if len(linha) else None


def participacao_na_violencia(raiz=None) -> dict:
    """Os DOIS percentuais da violência — nunca um só.

    Sobre todas as notificações relacionadas ao trabalho, e sobre as que têm
    ocupação informada. No VIOL metade não tem ocupação, então os dois números
    são muito diferentes e apresentar só um escolhe a conclusão.

    O valor verdadeiro está entre os dois; onde exatamente depende de a
    ausência de ocupação ser aleatória ou não, o que não dá para saber daqui.
    """
    anual = notificacoes_por_agravo_e_ano(raiz)
    do_viol = anual[anual["agravo"] == VIOL]
    tabela = completude(raiz)
    comp = tabela[tabela["agravo"] == VIOL]

    enfermagem = int(do_viol["notificacoes"].sum())
    total = int(comp["total_notificacoes"].sum())
    sem_ocupacao = int(comp["sem_ocupacao"].sum())
    com_ocupacao = total - sem_ocupacao

    return {
        "enfermagem": enfermagem,
        "total": total,
        "com_ocupacao": com_ocupacao,
        "sem_ocupacao": sem_ocupacao,
        "pct_sobre_todas": round(enfermagem / total * 100, 1) if total else 0.0,
        "pct_sobre_com_ocupacao": (round(enfermagem / com_ocupacao * 100, 1)
                                   if com_ocupacao else 0.0),
    }


def completude_do_agravo(agravo: str = VIOL, raiz=None) -> pd.DataFrame:
    """Série de % sem ocupação informada de um agravo."""
    tabela = completude(raiz)
    recorte = tabela[tabela["agravo"] == agravo].copy()
    recorte["preliminar"] = recorte["situacao"] == PRELIMINAR
    return recorte.sort_values("ano")


def perfil(tabela: pd.DataFrame, agravo: str, ordem=None) -> pd.DataFrame:
    """Perfil acumulado de um agravo: soma os anos, % dentro da categoria.

    Acumular 2019–2025 é o que torna o recorte legível: por ano, agravos
    pequenos como o transtorno mental teriam dezenas de notificações por
    célula.
    """
    recorte = tabela[tabela["agravo"] == agravo]
    if recorte.empty:
        return recorte
    somado = (recorte.groupby(["categoria", "rotulo", "grupo"],
                              as_index=False)["notificacoes"].sum())
    totais = somado.groupby("categoria")["notificacoes"].transform("sum")
    somado["pct"] = (somado["notificacoes"] / totais * 100).round(2)
    if ordem:
        presentes = [g for g in ordem if g in set(somado["grupo"])]
        extras = [g for g in somado["grupo"].unique() if g not in presentes]
        categorias = presentes + sorted(extras)
        somado["grupo"] = pd.Categorical(somado["grupo"], categorias,
                                         ordered=True)
        somado = somado.sort_values(["categoria", "grupo"])
    return somado


def evolucao_do_agravo(agravo: str, ano: str, raiz=None) -> pd.DataFrame:
    """Desfecho das notificações de enfermagem de um agravo num ano."""
    tabela = evolucao(raiz)
    recorte = tabela[(tabela["agravo"] == agravo)
                     & (tabela["ano"] == str(ano))]
    if recorte.empty:
        return recorte
    somado = (recorte.groupby("evolucao", as_index=False)["notificacoes"]
              .sum().sort_values("notificacoes"))
    total = somado["notificacoes"].sum()
    somado["pct"] = (somado["notificacoes"] / total * 100).round(2)
    return somado


def uf_do_agravo(agravo: str, ano: str, raiz=None) -> pd.DataFrame:
    """Notificações de enfermagem por UF, num agravo e ano. Só contagem."""
    tabela = por_uf(raiz)
    recorte = tabela[(tabela["agravo"] == agravo)
                     & (tabela["ano"] == str(ano))]
    if recorte.empty:
        return recorte
    somado = (recorte.groupby("uf", as_index=False)["notificacoes"].sum()
              .sort_values("notificacoes", ascending=False))
    return somado
