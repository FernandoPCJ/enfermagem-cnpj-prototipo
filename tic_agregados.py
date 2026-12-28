"""
Leitura dos agregados da TIC Saúde (Cetic.br) de publicado/tic_saude/.

Pesquisa AMOSTRAL. Cada número é uma proporção estimada, com margem de
erro — nunca uma contagem. As três regras que isso impõe, e que este
módulo sustenta:

1. Nenhum número daqui se soma nem se compara com CNES, COFEN ou RAIS,
   que contam registros.
2. Toda proporção viaja com a sua margem. `proporcao` e `margem_erro`
   saem juntas de todas as funções: uma diferença de poucos pontos entre
   recortes pode não existir.
3. Só os recortes com amostra que sustente leitura (TOTAL, esfera
   administrativa, tipo de estabelecimento). Região, faixa etária,
   localização e UBS existem nos CSV e ficam de fora.

As tabelas de TOTAL (estimativa de população) não chegam aqui: o
`scripts/tic_saude.py` se recusa a convertê-las.

Duas edições, duas populações, que NÃO formam série:
    enfermeiros 2024     — profissionais (só enfermeiros)
    estabelecimentos 2025 — gestores de estabelecimentos
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

PASTA_TIC = Path("publicado") / "tic_saude"

SEPARADOR = ";"
ENCODING = "utf-8-sig"

PUBLICO_ENFERMEIROS = "enfermeiros"
PUBLICO_ESTABELECIMENTOS = "estabelecimentos"

ANO_DOS_ENFERMEIROS = 2024
ANO_DOS_ESTABELECIMENTOS = 2025

EDICOES = {
    PUBLICO_ENFERMEIROS: ANO_DOS_ENFERMEIROS,
    PUBLICO_ESTABELECIMENTOS: ANO_DOS_ESTABELECIMENTOS,
}

# ------------------------------------------------------------- recortes --

RECORTE_TOTAL = "TOTAL"
RECORTE_ESFERA = "ESFERA ADMINISTRATIVA"
RECORTE_TIPO = "TIPO DE ESTABELECIMENTO"

# Os únicos que a aba desenha. Região, faixa etária, localização e UBS
# existem nos CSV, mas a amostra por célula é pequena demais: as margens
# passam de 15 pontos e o gráfico mostraria ruído com cara de achado.
RECORTES_PERMITIDOS = (RECORTE_TOTAL, RECORTE_ESFERA, RECORTE_TIPO)

CATEGORIA_PUBLICO = "Público"
CATEGORIA_PRIVADO = "Privado"
ORDEM_DA_ESFERA = (CATEGORIA_PUBLICO, CATEGORIA_PRIVADO)

# ------------------------------------------------------------- respostas --

# Vão em cinza e no fim da barra, como a raça/cor do SINAN: não são
# resposta ao que se perguntou.
RESPOSTAS_SEM_INFORMACAO = ("Não sabe", "Não respondeu", "Não se aplica")

# Acima disto a estimativa não sustenta leitura, e a barra sai mais clara
# com o aviso. Em pontos percentuais.
MARGEM_IMPRECISA = 10.0

COLUNAS_ESPERADAS = ("ano", "publico", "tabela", "titulo", "denominador",
                     "recorte", "categoria", "resposta", "proporcao",
                     "margem_erro")

# Se alguma destas aparecer num CSV, algo gravou dado que não devia estar
# publicado: a TIC Saúde é tabela agregada, sem identificação.
COLUNAS_PROIBIDAS = ("cnes", "cnpj", "nome", "razao_social", "municipio")


class TicIndisponivel(Exception):
    """A pasta ou um arquivo da TIC Saúde não está no lugar esperado."""


class EsquemaInesperado(TicIndisponivel):
    """Um CSV não tem as colunas que deveria ter.

    Subclasse para a aba tratar as duas com um aviso só: em ambos os casos
    o que ela pode fazer é não desenhar.
    """


class TabelaAusente(TicIndisponivel):
    """Pediram uma tabela que a edição não tem."""


def pasta(raiz=None) -> Path:
    return Path(raiz) if raiz is not None else PASTA_TIC


def nome_do_arquivo(publico: str, ano=None) -> str:
    ano = ano or EDICOES[publico]
    return f"tic_saude_{publico}_{ano}.csv"


def existe(raiz=None) -> bool:
    """Se há publicação da TIC Saúde. A aba checa antes de desenhar."""
    base = pasta(raiz)
    return base.is_dir() and all(
        (base / nome_do_arquivo(p)).is_file() for p in EDICOES)


def le(publico: str, raiz=None, ano=None) -> pd.DataFrame:
    """Lê uma edição inteira e confere as colunas.

    Levanta em vez de devolver vazio: CSV com esquema diferente produziria
    gráfico silenciosamente errado, pior que uma aba que avisa.
    """
    caminho = pasta(raiz) / nome_do_arquivo(publico, ano)
    if not caminho.is_file():
        raise TicIndisponivel(f"não encontrei {caminho}")

    tabela = pd.read_csv(caminho, sep=SEPARADOR, encoding=ENCODING,
                         dtype={"tabela": str, "recorte": str,
                                "categoria": str, "resposta": str})

    proibidas = [c for c in tabela.columns
                 if c.strip().lower() in COLUNAS_PROIBIDAS]
    if proibidas:
        raise EsquemaInesperado(
            f"{caminho.name} traz coluna que não devia estar publicada: "
            f"{proibidas}")

    faltando = [c for c in COLUNAS_ESPERADAS if c not in tabela.columns]
    if faltando:
        raise EsquemaInesperado(
            f"{caminho.name}: faltam as colunas {faltando}; "
            f"tem {list(tabela.columns)}")
    return tabela


# ------------------------------------------------------------- consultas --

def tabela(codigo: str, publico: str, recorte: str = RECORTE_TOTAL,
           raiz=None) -> pd.DataFrame:
    """Uma tabela num recorte: resposta, proporção e margem.

    O recorte tem que estar entre os permitidos. Pedir "REGIÃO" levanta em
    vez de devolver dado: o jeito de uma margem de 20 pontos virar gráfico
    é alguém conseguir pedi-la sem perceber.
    """
    if recorte not in RECORTES_PERMITIDOS:
        raise TicIndisponivel(
            f"recorte {recorte!r} não entra na aba: amostra pequena demais. "
            f"Use um de {list(RECORTES_PERMITIDOS)}.")

    dados = le(publico, raiz)
    recortado = dados[(dados["tabela"] == codigo)
                      & (dados["recorte"] == recorte)]
    if recortado.empty:
        raise TabelaAusente(
            f"a edição {publico} não tem a tabela {codigo} no recorte "
            f"{recorte}")
    return recortado.reset_index(drop=True)


def titulo_de(codigo: str, publico: str, raiz=None) -> str:
    return str(tabela(codigo, publico, raiz=raiz)["titulo"].iloc[0])


def denominador_de(codigo: str, publico: str, raiz=None) -> str:
    """De quem é o percentual. Muda de tabela para tabela."""
    return str(tabela(codigo, publico, raiz=raiz)["denominador"].iloc[0])


def grupo_e_resposta(rotulo: str):
    """"Educação a distância — Sempre" -> ("Educação a distância", "Sempre").

    Sem grupo, devolve ("", rótulo).
    """
    texto = str(rotulo)
    if " — " in texto:
        grupo, resposta = texto.split(" — ", 1)
        return grupo, resposta
    return "", texto


def com_grupo(codigo: str, publico: str, grupo: str,
              recorte: str = RECORTE_TOTAL, raiz=None) -> pd.DataFrame:
    """Só as linhas de um grupo do cabeçalho, já sem o prefixo.

    As tabelas de cabeçalho duplo repetem "Sim/Não/Não sabe" por grupo;
    um gráfico que misture dois grupos soma coisas diferentes.
    """
    recortado = tabela(codigo, publico, recorte, raiz).copy()
    partes = recortado["resposta"].map(grupo_e_resposta)
    recortado["grupo"] = [g for g, _ in partes]
    recortado["resposta"] = [r for _, r in partes]
    do_grupo = recortado[recortado["grupo"] == grupo]
    if do_grupo.empty:
        raise TabelaAusente(
            f"{codigo} não tem o grupo {grupo!r}; tem "
            f"{sorted(set(recortado['grupo']))}")
    return do_grupo.drop(columns="grupo").reset_index(drop=True)


def grupos_de(codigo: str, publico: str, raiz=None) -> list[str]:
    """Os grupos do cabeçalho de uma tabela, como estão no CSV."""
    recortado = tabela(codigo, publico, raiz=raiz)
    vistos = []
    for rotulo in recortado["resposta"]:
        grupo, _ = grupo_e_resposta(rotulo)
        if grupo and grupo not in vistos:
            vistos.append(grupo)
    return vistos


def grupo_por_trecho(codigo: str, publico: str, trecho: str,
                     raiz=None) -> str:
    """Acha o grupo pelo trecho, em vez de exigir a frase inteira.

    As afirmações do F2A têm 90 caracteres e mudam de redação entre
    edições. Casar pela frase inteira some com o bloco calado quando uma
    vírgula muda; casar por trecho e exigir UM resultado falha alto se a
    redação ficar ambígua.
    """
    procurado = trecho.strip().lower()
    achados = [g for g in grupos_de(codigo, publico, raiz)
               if procurado in g.lower()]
    if len(achados) != 1:
        raise TabelaAusente(
            f"{codigo}: o trecho {trecho!r} casou com {len(achados)} "
            f"grupo(s); precisa casar com exatamente um")
    return achados[0]


def resposta_unica(codigo: str, publico: str, resposta: str,
                   recorte: str = RECORTE_TOTAL, raiz=None) -> pd.DataFrame:
    """Uma resposta de cada grupo — o "Sim" de cada item, por exemplo.

    O rótulo que sobra é o GRUPO, que é o que distingue as linhas.
    """
    recortado = tabela(codigo, publico, recorte, raiz).copy()
    partes = recortado["resposta"].map(grupo_e_resposta)
    recortado["grupo"] = [g for g, _ in partes]
    recortado["item"] = [r for _, r in partes]
    escolhidas = recortado[recortado["item"] == resposta]
    if escolhidas.empty:
        raise TabelaAusente(
            f"{codigo} não tem a resposta {resposta!r}")
    escolhidas = escolhidas.copy()
    escolhidas["resposta"] = escolhidas["grupo"]
    return escolhidas.drop(columns=["grupo", "item"]).reset_index(drop=True)


def valor(codigo: str, publico: str, resposta: str, raiz=None):
    """(proporção, margem) de uma resposta no TOTAL.

    Devolve os dois sempre: é o que impede um número de ser citado sozinho.
    Proporção ausente (hífen do Cetic) vem como (None, None).
    """
    recortado = tabela(codigo, publico, raiz=raiz)
    linha = recortado[recortado["resposta"] == resposta]
    if linha.empty:
        raise TabelaAusente(
            f"{codigo} não tem a resposta {resposta!r}; tem "
            f"{list(recortado['resposta'])[:8]}")
    proporcao = linha["proporcao"].iloc[0]
    margem = linha["margem_erro"].iloc[0]
    if pd.isna(proporcao):
        return None, None
    return float(proporcao), (None if pd.isna(margem) else float(margem))


# ---------------------------------------------------------- apresentação --

def e_sem_informacao(resposta) -> bool:
    """"Não sabe", "Não respondeu", "Não se aplica" — não são resposta."""
    _, limpa = grupo_e_resposta(resposta)
    return limpa.strip() in RESPOSTAS_SEM_INFORMACAO


def imprecisa(margem) -> bool:
    """Margem larga demais para a estimativa sustentar leitura."""
    if margem is None or pd.isna(margem):
        return False
    return float(margem) > MARGEM_IMPRECISA


def ordena_respostas(tabela_lida: pd.DataFrame) -> pd.DataFrame:
    """As de "sem informação" por último, na ordem em que o Cetic as traz."""
    copia = tabela_lida.copy()
    copia["_sem_info"] = copia["resposta"].map(e_sem_informacao)
    return (copia.sort_values("_sem_info", kind="stable")
            .drop(columns="_sem_info").reset_index(drop=True))


def tem_alguma_imprecisa(tabela_lida: pd.DataFrame) -> bool:
    return bool(tabela_lida["margem_erro"].map(imprecisa).any())


# Vocabulário que afirma ordem entre barras. Só pode ser usado quando os
# intervalos NÃO se sobrepõem.
PALAVRAS_DE_ORDEM = ("mais citado", "mais citada", "o maior", "a maior",
                     "lidera", "lideram", "à frente", "mais comum",
                     "o menor", "a menor", "principal motivo")


def intervalo(proporcao, margem):
    """(mínimo, máximo) de uma estimativa. Sem margem, é um ponto."""
    if proporcao is None or pd.isna(proporcao):
        return None
    meia = 0.0 if margem is None or pd.isna(margem) else float(margem)
    return float(proporcao) - meia, float(proporcao) + meia


def se_sobrepoem(primeiro, segundo) -> bool:
    """Se dois intervalos têm algum ponto em comum."""
    if primeiro is None or segundo is None:
        return False
    return primeiro[0] <= segundo[1] and segundo[0] <= primeiro[1]


def ordem_e_indistinguivel(tabela_lida: pd.DataFrame) -> bool:
    """Se as duas maiores barras não podem ser postas em ordem.

    É a pergunta que decide se uma nota pode dizer "o mais citado". Com
    margens largas, duas barras de 49% e 47% podem estar invertidas na
    população: afirmar ordem aí é ler ruído como achado.
    """
    com_valor = tabela_lida[tabela_lida["proporcao"].notna()]
    if len(com_valor) < 2:
        return False
    maiores = com_valor.nlargest(2, "proporcao")
    intervalos = [intervalo(linha["proporcao"], linha["margem_erro"])
                  for _, linha in maiores.iterrows()]
    return se_sobrepoem(intervalos[0], intervalos[1])


def afirma_ordem(texto: str) -> list[str]:
    """As palavras de ordem que aparecem num texto.

    Casa por palavra inteira, não por substring: "quanto maior" contém
    "o maior" e "são menores" contém "o menor", e as duas frases não
    afirmam ordem entre barras. Procurar substring reprovava nota correta
    e treinava quem lê o resultado a ignorar o teste.

    NÃO entende negação, de propósito: isso é problema aberto, e um
    detector que erra para o lado permissivo seria pior que nenhum. A
    saída é a nota não usar o vocabulário.
    """
    minusculo = str(texto).lower()
    achadas = []
    for palavra in PALAVRAS_DE_ORDEM:
        if re.search(rf"(?<![\w]){re.escape(palavra)}(?![\w])", minusculo):
            achadas.append(palavra)
    return achadas


def por_esfera(codigo: str, publico: str, resposta: str,
               raiz=None) -> pd.DataFrame:
    """Uma resposta, público × privado. Para o bloco de inovações."""
    recortado = tabela(codigo, publico, RECORTE_ESFERA, raiz)
    escolhidas = recortado[recortado["resposta"] == resposta]
    if escolhidas.empty:
        raise TabelaAusente(f"{codigo} não tem a resposta {resposta!r}")
    ordem = {c: i for i, c in enumerate(ORDEM_DA_ESFERA)}
    copia = escolhidas.copy()
    copia["_ordem"] = copia["categoria"].map(
        lambda c: ordem.get(c, len(ordem)))
    return (copia.sort_values("_ordem").drop(columns="_ordem")
            .reset_index(drop=True))
