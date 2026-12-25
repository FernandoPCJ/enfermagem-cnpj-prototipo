"""
Leitura dos agregados da RAIS publicados em publicado/rais/<ano>/.

A RAIS responde o que o CNES não responde: emprego FORMAL (CLT e
estatutário), com remuneração, raça/cor, afastamentos e desligamentos. O
CNES diz onde a pessoa atende; a RAIS diz como ela é contratada e quanto
recebe.

Unidade: VÍNCULO ativo em 31/12, não pessoa. Quem tem dois empregos
formais aparece duas vezes — a mesma ressalva do CNES, por motivo
diferente.

Nenhum número fica fixo aqui: tudo sai dos CSVs. O módulo valida as
colunas esperadas na leitura, para um CSV trocado falhar na hora em vez de
produzir gráfico errado.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

import cbo_enfermagem

PASTA_RAIS = Path("publicado") / "rais"
ANO_PADRAO = "2025"

SEPARADOR = ";"
ENCODING = "utf-8-sig"     # os CSVs têm BOM
DECIMAL = "."

# Os CSVs gravam as categorias sem acento; a tela mostra com.
# Valores COMO ESTÃO GRAVADOS nos CSV (sem acento em "Tecnico", porque o
# script da RAIS grava de um Windows em cp1252). Vêm do cbo_enfermagem.py
# para não haver duas definições do mesmo valor; o que a tela mostra são os
# ROTULOS logo abaixo.
CATEGORIA_ENFERMEIRO = cbo_enfermagem.ENFERMEIRO
CATEGORIA_TECNICO = cbo_enfermagem.TECNICO
CATEGORIA_AUXILIAR = cbo_enfermagem.AUXILIAR
CATEGORIA_OUTROS = cbo_enfermagem.OUTROS_3222

# As três que vão aos gráficos. "Outros 3222" fica de fora: são ocupações
# da família 3222 que não são enfermagem (instrumentador cirúrgico e
# afins), citadas só na nota de método.
CATEGORIAS_PRINCIPAIS = (CATEGORIA_ENFERMEIRO, CATEGORIA_TECNICO,
                         CATEGORIA_AUXILIAR)

# Os rótulos vêm do cbo_enfermagem.py: fonte única para todas as abas.
# Copiá-los aqui foi o que deixou a aba CNES mostrando "ENFERMEIRO".
ROTULOS = {
    CATEGORIA_ENFERMEIRO: cbo_enfermagem.ROTULO_ENFERMEIRO,
    CATEGORIA_TECNICO: cbo_enfermagem.ROTULO_TECNICO,
    CATEGORIA_AUXILIAR: cbo_enfermagem.ROTULO_AUXILIAR,
    CATEGORIA_OUTROS: cbo_enfermagem.ROTULO_OUTROS,
}

# Ordem das faixas, que não é alfabética. "Ate 17" existe nos dados e sai
# dos gráficos: são poucos vínculos e a faixa não é comparável às outras.
FAIXAS_ETARIAS = ("18 a 24", "25 a 29", "30 a 39", "40 a 49", "50 a 59",
                  "60 ou mais")
FAIXA_ETARIA_IGNORADA = "Ate 17"
FAIXAS_HORAS = ("Ate 20 h", "21 a 30 h", "31 a 36 h", "37 a 40 h",
                "41 a 44 h")

SEM_AFASTAMENTO = "Sem afastamento"
GRUPO_TEMPORARIO_PUBLICO = (
    "Contrato temporario do setor publico "
    "(lei federal, estadual ou municipal)")
RECORTE_TOTAL = "total"
RECORTE_RACA = "raca"
RECORTE_UF = "uf"

# Grupo de tipo de vínculo abaixo deste piso vira "Outros" no gráfico.
PISO_GRUPO_PCT = 1.0
ROTULO_OUTROS_GRUPOS = "Outros"

# arquivo -> colunas que ele tem de ter
COLUNAS_ESPERADAS: dict[str, tuple[str, ...]] = {
    "00_controle": ("item", "valor"),
    "01_vinculos_por_uf": ("categoria", "uf", "ativos_31_12",
                           "vinculos_no_ano", "desligados_no_ano"),
    "02_faixa_etaria": ("categoria", "faixa_etaria", "ativos_31_12",
                        "pct_da_categoria"),
    "02b_idade_resumo": ("categoria", "idade_media", "idade_mediana"),
    "03_sexo": ("categoria", "sexo", "ativos_31_12", "pct_da_categoria"),
    "04_raca_cor": ("categoria", "raca_cor", "ativos_31_12",
                    "pct_da_categoria"),
    "05_horas_contratadas": ("categoria", "faixa_horas_semanais",
                             "ativos_31_12", "pct_da_categoria"),
    "05b_horas_media": ("categoria", "horas_semanais_media"),
    "06_natureza_juridica": ("categoria", "natureza_juridica",
                             "ativos_31_12", "pct_da_categoria"),
    "07_tipo_vinculo": ("categoria", "grupo", "codigo_rais", "ativos_31_12",
                        "pct_da_categoria"),
    "07b_intermitente_parcial": ("categoria", "trabalho_intermitente",
                                 "trabalho_parcial", "pct_intermitente",
                                 "pct_parcial"),
    "08_afastamentos": ("categoria", "causa_principal", "vinculos",
                        "pct_da_categoria", "dias_afastados_total",
                        "dias_medios"),
    "09_remuneracao_dezembro": ("categoria", "recorte", "grupo",
                                "n_vinculos", "media_reais",
                                "mediana_reais"),
}


class RaisIndisponivel(Exception):
    """A pasta ou um arquivo da RAIS não está no lugar esperado."""


class EsquemaInesperado(RaisIndisponivel):
    """Um CSV não tem as colunas que deveria ter.

    Subclasse de `RaisIndisponivel` para a aba tratar as duas com um aviso
    só: em ambos os casos o que ela pode fazer é não desenhar o gráfico.
    """


def pasta_do_ano(ano: str = ANO_PADRAO, raiz=None) -> Path:
    base = Path(raiz) if raiz is not None else PASTA_RAIS
    return base / ano


def existe(ano: str = ANO_PADRAO, raiz=None) -> bool:
    """Se há publicação da RAIS para o ano. A aba checa antes de desenhar."""
    pasta = pasta_do_ano(ano, raiz)
    return pasta.is_dir() and (pasta / "00_controle.csv").is_file()


def anos_publicados(raiz=None) -> list[str]:
    base = Path(raiz) if raiz is not None else PASTA_RAIS
    if not base.is_dir():
        return []
    return sorted((p.name for p in base.iterdir()
                   if p.is_dir() and (p / "00_controle.csv").is_file()),
                  reverse=True)


def le(nome: str, ano: str = ANO_PADRAO, raiz=None) -> pd.DataFrame:
    """Lê um CSV da publicação e confere as colunas.

    Levanta em vez de devolver vazio: um CSV com esquema diferente do
    esperado produziria gráfico silenciosamente errado, que é pior que uma
    aba que avisa.
    """
    caminho = pasta_do_ano(ano, raiz) / f"{nome}.csv"
    if not caminho.is_file():
        raise RaisIndisponivel(f"não encontrei {caminho}")
    tabela = pd.read_csv(caminho, sep=SEPARADOR, encoding=ENCODING,
                         decimal=DECIMAL)
    esperadas = COLUNAS_ESPERADAS.get(nome)
    if esperadas:
        faltando = [c for c in esperadas if c not in tabela.columns]
        if faltando:
            raise EsquemaInesperado(
                f"{nome}.csv: faltam as colunas {faltando}; "
                f"tem {list(tabela.columns)}")
    return tabela


def so_principais(tabela: pd.DataFrame) -> pd.DataFrame:
    """Enfermeiro, técnico e auxiliar — sem "Outros 3222"."""
    if "categoria" not in tabela.columns:
        return tabela
    return tabela[tabela["categoria"].isin(CATEGORIAS_PRINCIPAIS)].copy()


def com_rotulo(tabela: pd.DataFrame) -> pd.DataFrame:
    """Acrescenta a coluna `rotulo`, que é a categoria com acento."""
    if "categoria" not in tabela.columns:
        return tabela
    saida = tabela.copy()
    saida["rotulo"] = saida["categoria"].map(
        lambda c: ROTULOS.get(c, str(c)))
    return saida


# --------------------------------------------------------------------------
# Uma função por tabela
# --------------------------------------------------------------------------


def controle(ano: str = ANO_PADRAO, raiz=None) -> dict[str, float]:
    """O 00_controle em dicionário: item -> valor."""
    tabela = le("00_controle", ano, raiz)
    return dict(zip(tabela["item"].astype(str),
                    pd.to_numeric(tabela["valor"], errors="coerce")))


def ativos_por_categoria(ano: str = ANO_PADRAO, raiz=None) -> dict[str, int]:
    """Vínculos ativos em 31/12 de cada categoria, do 00_controle."""
    prefixo = "ativos_31_12 - "
    return {item[len(prefixo):]: int(valor)
            for item, valor in controle(ano, raiz).items()
            if item.startswith(prefixo) and valor == valor}


def total_de_vinculos(ano: str = ANO_PADRAO, raiz=None) -> int:
    """Soma das três categorias principais. 'Outros 3222' fica de fora."""
    ativos = ativos_por_categoria(ano, raiz)
    return int(sum(ativos.get(c, 0) for c in CATEGORIAS_PRINCIPAIS))


def por_uf(ano: str = ANO_PADRAO, raiz=None) -> pd.DataFrame:
    return com_rotulo(so_principais(le("01_vinculos_por_uf", ano, raiz)))


def faixa_etaria(ano: str = ANO_PADRAO, raiz=None) -> pd.DataFrame:
    """Faixas na ordem etária, sem "Ate 17"."""
    tabela = so_principais(le("02_faixa_etaria", ano, raiz))
    tabela = tabela[tabela["faixa_etaria"] != FAIXA_ETARIA_IGNORADA]
    return com_rotulo(tabela)


def idade_resumo(ano: str = ANO_PADRAO, raiz=None) -> pd.DataFrame:
    return com_rotulo(so_principais(le("02b_idade_resumo", ano, raiz)))


def sexo(ano: str = ANO_PADRAO, raiz=None) -> pd.DataFrame:
    return com_rotulo(so_principais(le("03_sexo", ano, raiz)))


def pct_mulheres(ano: str = ANO_PADRAO, raiz=None) -> float:
    """% de vínculos femininos nas três categorias, somadas.

    Recalculado da contagem, não da média dos percentuais por categoria:
    as categorias têm tamanhos muito diferentes.
    """
    tabela = sexo(ano, raiz)
    total = float(tabela["ativos_31_12"].sum())
    if not total:
        return 0.0
    feminino = float(
        tabela[tabela["sexo"].str.lower().str.startswith("f")]
        ["ativos_31_12"].sum())
    return round(feminino / total * 100, 1)


def raca_cor(ano: str = ANO_PADRAO, raiz=None) -> pd.DataFrame:
    return com_rotulo(so_principais(le("04_raca_cor", ano, raiz)))


def horas_contratadas(ano: str = ANO_PADRAO, raiz=None) -> pd.DataFrame:
    return com_rotulo(so_principais(le("05_horas_contratadas", ano, raiz)))


def horas_media(ano: str = ANO_PADRAO, raiz=None) -> pd.DataFrame:
    return com_rotulo(so_principais(le("05b_horas_media", ano, raiz)))


def natureza_juridica(ano: str = ANO_PADRAO, raiz=None) -> pd.DataFrame:
    return com_rotulo(so_principais(le("06_natureza_juridica", ano, raiz)))


def tipo_vinculo(ano: str = ANO_PADRAO, raiz=None) -> pd.DataFrame:
    """Tipo de vínculo somado por grupo (o CSV traz um código por linha)."""
    tabela = so_principais(le("07_tipo_vinculo", ano, raiz))
    agrupado = (tabela.groupby(["categoria", "grupo"], as_index=False)
                [["ativos_31_12", "pct_da_categoria"]].sum())
    return com_rotulo(agrupado)


def tipo_vinculo_agrupado(ano: str = ANO_PADRAO, raiz=None,
                          piso: float = PISO_GRUPO_PCT) -> pd.DataFrame:
    """O mesmo, com os grupos pequenos juntos em "Outros".

    Um grupo entra em "Outros" quando fica abaixo do piso em TODAS as
    categorias: assim um tipo que é raro entre auxiliares mas comum entre
    enfermeiros continua visível.
    """
    tabela = tipo_vinculo(ano, raiz)
    if tabela.empty:
        return tabela
    maximo = tabela.groupby("grupo")["pct_da_categoria"].max()
    pequenos = set(maximo[maximo < piso].index)
    tabela["grupo"] = tabela["grupo"].map(
        lambda g: ROTULO_OUTROS_GRUPOS if g in pequenos else g)
    agrupado = (tabela.groupby(["categoria", "rotulo", "grupo"],
                               as_index=False)
                [["ativos_31_12", "pct_da_categoria"]].sum())
    return agrupado


def pct_temporario_publico(categoria: str = CATEGORIA_ENFERMEIRO,
                           ano: str = ANO_PADRAO, raiz=None) -> float:
    """% da categoria em contrato temporário do setor público."""
    tabela = tipo_vinculo(ano, raiz)
    linha = tabela[(tabela["categoria"] == categoria)
                   & (tabela["grupo"] == GRUPO_TEMPORARIO_PUBLICO)]
    if linha.empty:
        return 0.0
    return round(float(linha["pct_da_categoria"].sum()), 2)


def intermitente_parcial(ano: str = ANO_PADRAO, raiz=None) -> pd.DataFrame:
    return com_rotulo(so_principais(
        le("07b_intermitente_parcial", ano, raiz)))


def afastamentos(ano: str = ANO_PADRAO, raiz=None,
                 com_sem_afastamento: bool = False) -> pd.DataFrame:
    """Causas de afastamento. Por padrão sem a linha "Sem afastamento",
    que é 80-90% e achataria as causas num gráfico."""
    tabela = so_principais(le("08_afastamentos", ano, raiz))
    if not com_sem_afastamento:
        tabela = tabela[tabela["causa_principal"] != SEM_AFASTAMENTO]
    return com_rotulo(tabela)


def pct_com_afastamento(ano: str = ANO_PADRAO, raiz=None) -> pd.DataFrame:
    """100 menos o % sem afastamento, por categoria."""
    tabela = so_principais(le("08_afastamentos", ano, raiz))
    sem = tabela[tabela["causa_principal"] == SEM_AFASTAMENTO]
    if sem.empty:
        return pd.DataFrame(columns=["categoria", "rotulo", "pct"])
    saida = sem[["categoria"]].copy()
    saida["pct"] = (100 - sem["pct_da_categoria"]).round(2).to_numpy()
    return com_rotulo(saida)


def remuneracao(recorte: str = RECORTE_TOTAL, ano: str = ANO_PADRAO,
                raiz=None) -> pd.DataFrame:
    """Remuneração de dezembro num recorte: total, raca, sexo, uf…"""
    tabela = so_principais(le("09_remuneracao_dezembro", ano, raiz))
    return com_rotulo(tabela[tabela["recorte"] == recorte].copy())


def mediana_da_categoria(categoria: str = CATEGORIA_ENFERMEIRO,
                         ano: str = ANO_PADRAO, raiz=None) -> float | None:
    """Mediana da remuneração de dezembro, recorte total."""
    tabela = remuneracao(RECORTE_TOTAL, ano, raiz)
    linha = tabela[tabela["categoria"] == categoria]
    if linha.empty:
        return None
    valor = float(linha["mediana_reais"].iloc[0])
    return valor if valor == valor else None


def rotatividade(ano: str = ANO_PADRAO, raiz=None) -> pd.DataFrame:
    """Desligados no ano sobre vínculos no ano, por categoria e UF.

    É rotatividade aparente: o denominador é o total de vínculos que
    existiram no ano, não a média de estoque. Serve para comparar UFs e
    categorias entre si, não para citar como taxa absoluta.
    """
    tabela = por_uf(ano, raiz)
    if tabela.empty:
        return tabela
    saida = tabela.copy()
    saida["pct_desligados"] = [
        round(d / v * 100, 1) if v else 0.0
        for d, v in zip(saida["desligados_no_ano"], saida["vinculos_no_ano"])]
    return saida


def rotatividade_por_categoria(ano: str = ANO_PADRAO,
                               raiz=None) -> pd.DataFrame:
    """A mesma taxa, somando as UFs de cada categoria."""
    tabela = por_uf(ano, raiz)
    if tabela.empty:
        return pd.DataFrame(columns=["categoria", "rotulo", "pct_desligados"])
    agrupado = (tabela.groupby("categoria", as_index=False)
                [["vinculos_no_ano", "desligados_no_ano"]].sum())
    agrupado["pct_desligados"] = [
        round(d / v * 100, 1) if v else 0.0
        for d, v in zip(agrupado["desligados_no_ano"],
                        agrupado["vinculos_no_ano"])]
    return com_rotulo(agrupado)
