"""
Leitura dos agregados da Anvisa publicados em publicado/anvisa_nsp/.

O Núcleo de Segurança do Paciente (NSP) é obrigatório nos serviços de saúde
desde a RDC 36/2013. Esta base responde quantos serviços têm NSP CADASTRADO
na Anvisa — e, cruzando com o CNES, quanto da enfermagem trabalha neles.

Duas unidades, que NÃO são a mesma coisa e saem sempre lado a lado:

  cadastros        — linhas do arquivo da Anvisa
  estabelecimentos — códigos CNES distintos

Um mesmo CNES aparece em mais de uma linha quando o cadastro foi feito por
CNPJs diferentes. Somar cadastros como se fossem estabelecimentos
superestima; por isso os dois números viajam juntos.

O denominador do cruzamento é SEMPRE vínculo do próprio CNES. A Anvisa só
marca o estabelecimento como tendo núcleo cadastrado: não diz que o núcleo
funciona, nem que o profissional participa dele.

Nenhum número fica fixo neste módulo: tudo sai dos CSV. As colunas são
validadas na leitura, para um arquivo trocado falhar na hora em vez de
produzir gráfico errado.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

import cbo_enfermagem

PASTA_ANVISA = Path("publicado") / "anvisa_nsp"

SEPARADOR = ";"
ENCODING = "utf-8-sig"
DECIMAL = "."

# ---------------------------------------------------------------- grupos --

GRUPO_HOSPITAL = "Serviço de saúde – hospital"
GRUPO_SERVICO = "Serviço de saúde – outros"
GRUPO_GESTAO = "Gestão e vigilância"
GRUPO_OUTROS = "Outros"

# Ordem de exibição: serviço de saúde primeiro, porque é o que responde a
# pergunta; gestão e vigilância por último, porque não é estabelecimento de
# atendimento e só está aqui por ter cadastro.
ORDEM_DOS_GRUPOS = (GRUPO_HOSPITAL, GRUPO_SERVICO, GRUPO_GESTAO, GRUPO_OUTROS)

# ------------------------------------------------------------ categorias --

# Do cbo_enfermagem.py: fonte única dos rótulos de todas as abas.
CATEGORIA_ENFERMEIRO = cbo_enfermagem.ROTULO_ENFERMEIRO
CATEGORIA_TECNICO = cbo_enfermagem.ROTULO_TECNICO
CATEGORIA_AUXILIAR = cbo_enfermagem.ROTULO_AUXILIAR

CATEGORIAS_ENFERMAGEM = (CATEGORIA_ENFERMEIRO, CATEGORIA_TECNICO,
                         CATEGORIA_AUXILIAR)

# A linha do país no nsp_x_cnes_vinculos.csv. Não é UF e nunca entra num
# gráfico por UF.
LINHA_BRASIL = "BR"

# ----------------------------------------------------------------- CSVs --

COLUNAS_ESPERADAS: dict[str, tuple[str, ...]] = {
    "nsp_por_uf": ("uf", "cadastros", "estabelecimentos"),
    "nsp_por_grupo": ("grupo", "cadastros", "estabelecimentos"),
    "nsp_por_categoria": ("grupo", "categoria", "cadastros"),
    "nsp_por_tipo": ("tp_classificacao", "cadastros", "estabelecimentos"),
    "nsp_por_municipio": ("uf", "municipio", "cadastros"),
    "nsp_x_cnes_vinculos": ("uf", "categoria", "vinculos_total",
                            "vinculos_em_estab_com_nsp", "pct"),
}

# Os arquivos sem os quais a aba não tem o que desenhar. O
# nsp_por_municipio e o nsp_por_tipo são de apoio: a aba funciona sem eles.
ARQUIVOS_NECESSARIOS = ("nsp_por_uf", "nsp_por_grupo", "nsp_x_cnes_vinculos")

# Colunas que NUNCA podem aparecer num agregado publicado. O arquivo bruto
# da Anvisa tem razão social, nome fantasia, CNPJ e o código do CNES; se
# alguma dessas vazar para publicado/, a aba se recusa a ler.
COLUNAS_PROIBIDAS = ("cnes", "cnpj", "nu_cnpj", "nome", "nome_fantasia",
                     "razao_social", "nome_razao_social",
                     "nu_cnpj_mantenedora")


class AnvisaIndisponivel(Exception):
    """A pasta ou um arquivo da Anvisa não está no lugar esperado."""


class EsquemaInesperado(AnvisaIndisponivel):
    """Um CSV não tem as colunas que deveria ter, ou tem coluna proibida.

    Subclasse de `AnvisaIndisponivel` para a aba tratar as duas com um aviso
    só: em ambos os casos o que ela pode fazer é não desenhar o gráfico.
    """


def pasta(raiz=None) -> Path:
    return Path(raiz) if raiz is not None else PASTA_ANVISA


def existe(raiz=None) -> bool:
    """Se há publicação da Anvisa. A aba checa antes de desenhar."""
    base = pasta(raiz)
    return base.is_dir() and all(
        (base / f"{nome}.csv").is_file() for nome in ARQUIVOS_NECESSARIOS)


def le(nome: str, raiz=None) -> pd.DataFrame:
    """Lê um CSV da publicação e confere as colunas.

    Levanta em vez de devolver vazio: um CSV com esquema diferente do
    esperado produziria gráfico silenciosamente errado, que é pior que uma
    aba que avisa.
    """
    caminho = pasta(raiz) / f"{nome}.csv"
    if not caminho.is_file():
        raise AnvisaIndisponivel(f"não encontrei {caminho}")

    tabela = pd.read_csv(caminho, sep=SEPARADOR, encoding=ENCODING,
                         decimal=DECIMAL, dtype={"uf": str})

    proibidas = [c for c in tabela.columns
                 if c.strip().lower() in COLUNAS_PROIBIDAS]
    if proibidas:
        raise EsquemaInesperado(
            f"{nome}.csv traz coluna que não pode ser publicada: "
            f"{proibidas}. Agregado não leva código nem nome.")

    esperadas = COLUNAS_ESPERADAS.get(nome)
    if esperadas:
        faltando = [c for c in esperadas if c not in tabela.columns]
        if faltando:
            raise EsquemaInesperado(
                f"{nome}.csv: faltam as colunas {faltando}; "
                f"tem {list(tabela.columns)}")
    return tabela


# ------------------------------------------------------------- consultas --

def totais(raiz=None) -> dict:
    """Cadastros e estabelecimentos do país, somados do CSV por UF."""
    tabela = le("nsp_por_uf", raiz)
    return {
        "cadastros": int(tabela["cadastros"].sum()),
        "estabelecimentos": int(tabela["estabelecimentos"].sum()),
    }


def por_grupo(raiz=None) -> pd.DataFrame:
    """Estabelecimentos e cadastros por grupo, na ordem de exibição."""
    tabela = le("nsp_por_grupo", raiz).copy()
    ordem = {g: i for i, g in enumerate(ORDEM_DOS_GRUPOS)}
    tabela["_ordem"] = tabela["grupo"].map(
        lambda g: ordem.get(g, len(ordem)))
    return (tabela.sort_values(["_ordem", "grupo"])
            .drop(columns="_ordem").reset_index(drop=True))


# A linha que o anvisa_nsp.py grava quando a UF vem em branco ou como 99.
UF_SEM_INFORMACAO = "Não informada"


def e_uf_sem_informacao(valor) -> bool:
    """Se a "UF" não é UF. Vai para o fim do gráfico, em cinza."""
    return str(valor).strip().lower().startswith("não informada")


def por_uf(raiz=None) -> pd.DataFrame:
    """Estabelecimentos por UF, do maior para o menor."""
    return (le("nsp_por_uf", raiz)
            .sort_values("estabelecimentos", ascending=False)
            .reset_index(drop=True))


def por_tipo(raiz=None) -> pd.DataFrame:
    """TP_CLASSIFICACAO — tabela de apoio.

    É outra classificação da própria Anvisa, com recorte diferente da
    CATEGORIA: as duas não batem e não devem ser somadas nem comparadas.
    """
    return (le("nsp_por_tipo", raiz)
            .sort_values("cadastros", ascending=False)
            .reset_index(drop=True))


def cobertura_do_brasil(raiz=None) -> pd.DataFrame:
    """% dos vínculos de enfermagem em estabelecimento com NSP, por categoria.

    Só a linha BR, que é o país — nunca uma UF.
    """
    tabela = le("nsp_x_cnes_vinculos", raiz)
    brasil = tabela[tabela["uf"] == LINHA_BRASIL]
    return _ordena_categorias(brasil).reset_index(drop=True)


def cobertura_geral(raiz=None) -> float:
    """% do total de vínculos de enfermagem, calculado do CSV.

    Nunca fixo: soma as três categorias do país e divide.
    """
    brasil = cobertura_do_brasil(raiz)
    total = int(brasil["vinculos_total"].sum())
    if not total:
        return 0.0
    return int(brasil["vinculos_em_estab_com_nsp"].sum()) / total * 100


def cobertura_por_uf(raiz=None) -> pd.DataFrame:
    """Mesmo indicador por UF, sem a linha do país."""
    tabela = le("nsp_x_cnes_vinculos", raiz)
    return (tabela[tabela["uf"] != LINHA_BRASIL]
            .pipe(_ordena_categorias).reset_index(drop=True))


def tem_uf(raiz=None) -> bool:
    """Se o cruzamento traz UF além da linha do país."""
    try:
        return not cobertura_por_uf(raiz).empty
    except AnvisaIndisponivel:
        return False


def cobertura_total_por_uf(raiz=None) -> pd.DataFrame:
    """% das três categorias juntas, por UF, do maior para o menor."""
    tabela = cobertura_por_uf(raiz)
    if tabela.empty:
        return tabela
    somas = tabela.groupby("uf", as_index=False)[
        ["vinculos_total", "vinculos_em_estab_com_nsp"]].sum()
    somas["pct"] = (somas["vinculos_em_estab_com_nsp"]
                    / somas["vinculos_total"] * 100)
    return somas.sort_values("pct", ascending=False).reset_index(drop=True)


def _ordena_categorias(tabela: pd.DataFrame) -> pd.DataFrame:
    """Enfermeiro, Técnico, Auxiliar — a ordem usada em todo o painel."""
    ordem = {c: i for i, c in enumerate(CATEGORIAS_ENFERMAGEM)}
    copia = tabela.copy()
    copia["_ordem"] = copia["categoria"].map(
        lambda c: ordem.get(c, len(ordem)))
    return copia.sort_values(["uf", "_ordem"]).drop(columns="_ordem")
