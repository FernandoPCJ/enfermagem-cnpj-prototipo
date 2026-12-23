"""
SINAN - agravos relacionados ao trabalho em enfermagem (OBEnf).

Le os .dbc do SINAN, separa as notificacoes de profissionais de enfermagem
pelo CBO da ocupacao (ID_OCUPA_N) e grava tabelas AGREGADAS em CSV - so
contagens, nenhuma linha individual.

Cinco agravos:
  ACBI  acidente de trabalho com exposicao a material biologico
  ACGR  acidente de trabalho grave
  LERD  LER/DORT
  MENT  transtorno mental relacionado ao trabalho
  VIOL  violencia interpessoal/autoprovocada (so os casos com REL_TRAB = 1)

Uso (PowerShell):
  python scripts/sinan_enfermagem.py --inspecionar C:\\...\\09_sinan\\brutos
  python scripts/sinan_enfermagem.py --entrada C:\\...\\brutos --saida C:\\...\\agregados

O filtro de enfermagem e importado do scripts/rais_enfermagem.py: uma regra
so para as duas bases. Nada de CBO e redefinido aqui.

A leitura do .dbc reusa o cnes_dbc, o mesmo modulo que o cnes.py usa
(datasus-dbc + dbfread). Nenhuma dependencia nova.

ATENCAO na leitura dos numeros: aumento de notificacoes nao significa
necessariamente aumento de casos. Ver docs/notas_metodo.md.
"""

from __future__ import annotations

import argparse
import csv
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cnes_dbc  # noqa: E402
import rais_enfermagem  # noqa: E402
from cnes_agregados import CODIGO_IBGE_PARA_UF  # noqa: E402

# ---------------------------------------------------------------- agravos --

# prefixo do arquivo -> (sigla curta, nome por extenso)
AGRAVOS = {
    "ACBI": ("ACBI", "Acidente com material biológico"),
    "ACGR": ("ACGR", "Acidente de trabalho grave"),
    "LERD": ("LERD", "LER/DORT"),
    "MENT": ("MENT", "Transtorno mental relacionado ao trabalho"),
    "VIOL": ("VIOL", "Violência interpessoal/autoprovocada"),
}

# Ultimo ano com base FINAL. Daí em diante, PRELIMINAR. O VIOL fecha um ano
# depois dos demais.
ULTIMO_ANO_FINAL = 22
ULTIMO_ANO_FINAL_POR_AGRAVO = {"VIOL": 24}

FINAL = "final"
PRELIMINAR = "preliminar"


def situacao_do_ano(agravo: str, ano: int) -> str:
    """Base final ou preliminar, pelo ano de dois dígitos do nome do arquivo."""
    corte = ULTIMO_ANO_FINAL_POR_AGRAVO.get(agravo, ULTIMO_ANO_FINAL)
    return FINAL if ano <= corte else PRELIMINAR


def ano_completo(ano: int) -> int:
    return 2000 + ano


def identifica_arquivo(nome: str):
    """"ACBIBR19.dbc" -> ("ACBI", 19). Nome fora do padrão -> None."""
    caule = Path(nome).stem.upper()
    for prefixo in AGRAVOS:
        if caule.startswith(prefixo) and len(caule) >= len(prefixo) + 4:
            sufixo = caule[len(prefixo):]
            ano = sufixo[-2:]
            if ano.isdigit():
                return prefixo, int(ano)
    return None


def arquivos_da_pasta(pasta) -> list[tuple[Path, str, int]]:
    """(caminho, agravo, ano) de cada .dbc reconhecido, em ordem."""
    achados = []
    for caminho in sorted(Path(pasta).glob("*.dbc")):
        identificado = identifica_arquivo(caminho.name)
        if identificado:
            achados.append((caminho, identificado[0], identificado[1]))
    return achados


# ----------------------------------------------------------------- colunas --

COLUNA_CBO = "ID_OCUPA_N"
COLUNA_SEXO = "CS_SEXO"
COLUNA_RACA = "CS_RACA"
COLUNA_IDADE = "NU_IDADE_N"
COLUNA_UF = "SG_UF_NOT"
COLUNA_EVOLUCAO = "EVOLUCAO"
COLUNA_REL_TRAB = "REL_TRAB"

COLUNAS_INSPECAO = (COLUNA_CBO, COLUNA_SEXO, COLUNA_RACA, COLUNA_IDADE,
                    COLUNA_UF, COLUNA_EVOLUCAO)

# Esperadas em todo agravo. REL_TRAB é cobrado só do VIOL.
COLUNAS_ESPERADAS = (COLUNA_CBO, COLUNA_SEXO, COLUNA_RACA, COLUNA_IDADE,
                     COLUNA_UF, COLUNA_EVOLUCAO)

# ----------------------------------------------------------------- rótulos --
#
# Conferidos no dicionário de dados do SINAN NET (Notificação Individual,
# revisão de novembro/2018, portalsinan.saude.gov.br) em 22/12/2026.

SEXO = {"M": "Masculino", "F": "Feminino", "I": "Ignorado"}

RACA = {"1": "Branca", "2": "Preta", "3": "Amarela", "4": "Parda",
        "5": "Indígena", "9": "Ignorado"}

REL_TRAB = {"1": "Sim", "2": "Não", "9": "Ignorado"}
REL_TRAB_SIM = "1"

# EVOLUCAO muda de agravo para agravo — é o campo mais fácil de errar aqui.
EVOLUCAO_ACBI = {
    "1": "Alta com conversão sorológica",
    "2": "Alta sem conversão sorológica",
    "3": "Alta paciente fonte negativo",
    "4": "Abandono",
    "5": "Óbito por acidente com exposição a material biológico",
    "6": "Óbito por outra causa",
    "9": "Ignorado",
}
EVOLUCAO_ACGR = {
    "1": "Cura",
    "2": "Incapacidade temporária",
    "3": "Incapacidade parcial permanente",
    "4": "Incapacidade total permanente",
    "5": "Óbito por acidente de trabalho grave",
    "6": "Óbito por outras causas",
    "7": "Outro",
    "9": "Ignorado",
}
# LER e transtornos mentais compartilham a mesma escala no dicionário.
EVOLUCAO_DOENCA_DO_TRABALHO = {
    "1": "Cura",
    "2": "Cura não confirmada",
    "3": "Incapacidade temporária",
    "4": "Incapacidade permanente parcial",
    "5": "Incapacidade permanente total",
    "6": "Óbito por doença relacionada ao trabalho",
    "7": "Óbito por outra causa",
    "8": "Outro",
    "9": "Ignorado",
}

EVOLUCAO_POR_AGRAVO = {
    "ACBI": EVOLUCAO_ACBI,
    "ACGR": EVOLUCAO_ACGR,
    "LERD": EVOLUCAO_DOENCA_DO_TRABALHO,
    "MENT": EVOLUCAO_DOENCA_DO_TRABALHO,
}

# O VIOL não entra na tabela acima: a inspeção dos 35 arquivos reais (22/12)
# mostrou EVOLUCAO vazio em 99,9% das notificações — 616.466 vazios em
# 616.548 no ano de 2024. Não é código a conferir, é campo que a base não
# preenche. Publicar uma distribuição a partir de 0,1% das linhas daria uma
# tabela que parece dado e não é.
AGRAVOS_SEM_EVOLUCAO = {"VIOL"}


def tem_evolucao(agravo: str) -> bool:
    return agravo not in AGRAVOS_SEM_EVOLUCAO


def rotula(codigo, tabela: dict | None, agravo: str = "") -> tuple[str, bool]:
    """(rótulo, precisa_conferir). Sem tabela, devolve o código cru."""
    texto = "" if codigo is None else str(codigo).strip()
    if not texto:
        return "Sem informação", False
    if tabela is None:
        return f"código {texto}", True
    if texto in tabela:
        return tabela[texto], False
    return f"código {texto}", True


# ------------------------------------------------------------------ idade --

# NU_IDADE_N vem codificado: o 1º dígito é a unidade, os demais a quantidade.
# 4035 = 35 anos. Unidades abaixo de ano viram 0 — para profissionais em
# atividade é resíduo, mas não some sem aviso: entra como "menos de 1 ano".
UNIDADE_ANO = "4"
UNIDADES_ABAIXO_DE_UM_ANO = {"1": "hora", "2": "dia", "3": "mês"}

FAIXAS_ETARIAS = ("até 24", "25 a 34", "35 a 44", "45 a 54", "55+")
FAIXA_IGNORADA = "Ignorada"


def idade_em_anos(valor) -> int | None:
    """Decodifica NU_IDADE_N para anos. Devolve None se não der para ler."""
    if valor is None:
        return None
    texto = str(valor).strip()
    if texto.endswith(".0"):          # pandas devolve 4035.0 em coluna float
        texto = texto[:-2]
    # O campo tem exatamente 4 dígitos: 1 de unidade + 3 de quantidade.
    # Qualquer outro tamanho não é NU_IDADE_N válido e vira idade ignorada —
    # completar com zero à esquerda inventaria uma unidade que não existe.
    if len(texto) != 4 or not texto.isdigit():
        return None
    unidade, quantidade = texto[0], texto[1:]
    if unidade == UNIDADE_ANO:
        return int(quantidade)
    if unidade in UNIDADES_ABAIXO_DE_UM_ANO:
        return 0
    return None


def faixa_etaria(anos: int | None) -> str:
    if anos is None:
        return FAIXA_IGNORADA
    if anos < 25:
        return "até 24"
    if anos < 35:
        return "25 a 34"
    if anos < 45:
        return "35 a 44"
    if anos < 55:
        return "45 a 54"
    return "55+"


# ------------------------------------------------------------------- CBO ---

# Valores que a base usa para "ocupação não informada". Têm 6 dígitos, então
# passariam por CBO se não estivessem listados aqui. Vistos na inspeção dos
# arquivos reais em 22/12/2026.
CBOS_DE_IGNORADO = {"999991", "999992", "999993", "999994", "998999"}


def normaliza_cbo(valor) -> str:
    """CBO de 6 dígitos, ou "" quando a ocupação não foi informada.

    Exige exatamente 6 dígitos. Não completa com zero à esquerda: um valor
    com menos dígitos não é CBO, e completar inventaria um código que a base
    não trouxe — mesmo erro que o `zfill` causava na idade.

    Fora os vazios, a base traz sentinelas de 6 dígitos (999991…999994,
    998999) e lixo como "XXX" e "9999.9". Todos viram "".
    """
    if valor is None:
        return ""
    texto = str(valor).strip()
    if not texto or texto.lower() in ("nan", "none"):
        return ""
    if texto.endswith(".0"):             # 223505.0 -> 223505
        texto = texto[:-2]
    if len(texto) != 6 or not texto.isdigit():
        return ""
    if texto in CBOS_DE_IGNORADO:
        return ""
    return texto


def sigla_da_uf(codigo) -> str:
    """Código IBGE de 2 dígitos -> sigla. "35" -> "SP".

    `SG_UF_NOT` vem como código, apesar do nome. O mapa é o que o projeto já
    tem (`cnes_agregados.CODIGO_IBGE_PARA_UF`, invertido de
    `cnpj_layout.UF_PARA_CODIGO_IBGE`) — nenhuma tabela nova.
    """
    if codigo is None:
        return ""
    texto = str(codigo).strip()
    if texto.endswith(".0"):
        texto = texto[:-2]
    texto = texto.zfill(2) if texto.isdigit() and len(texto) == 1 else texto
    return CODIGO_IBGE_PARA_UF.get(texto[:2], "")


def categoria_do_cbo(valor) -> str | None:
    """Categoria de enfermagem, pela MESMA regra do rais_enfermagem.py."""
    cbo = normaliza_cbo(valor)
    if not cbo:
        return None
    return rais_enfermagem.categoria(cbo)


# -------------------------------------------------------------- contagem ---

class Resumo:
    """O que o resumo em texto precisa saber, acumulado pelo caminho."""

    def __init__(self):
        self.linhas_por_arquivo: list[tuple[str, int, int]] = []
        self.por_categoria: dict[str, int] = defaultdict(int)
        self.cbo_ausente = 0
        self.cbo_fora_do_recorte = 0
        self.excluidos = defaultdict(int)
        self.colunas_faltando: dict[str, list[str]] = {}
        self.conferir: set[str] = set()
        self.nao_preenchido: set[str] = set()
        self.arquivos_ilegiveis: list[tuple[str, str]] = []
        self.viol_fora_do_trabalho = 0
        self.ufs_desconhecidas: dict[str, int] = defaultdict(int)


def colunas_que_faltam(colunas, agravo: str) -> list[str]:
    esperadas = list(COLUNAS_ESPERADAS)
    if agravo == "VIOL":
        esperadas.append(COLUNA_REL_TRAB)
    return [c for c in esperadas if c not in colunas]


def conta_quadro(quadro, agravo: str, ano: int, contagens: dict,
                 resumo: Resumo) -> None:
    """Percorre um arquivo já lido e soma tudo nas contagens.

    `quadro` é um DataFrame; o acesso é por coluna, com `.get`, para um
    arquivo sem alguma delas não derrubar a rodada.
    """
    colunas = set(quadro.columns)
    faltando = colunas_que_faltam(colunas, agravo)
    if faltando:
        resumo.colunas_faltando[f"{agravo}{ano:02d}"] = faltando

    situacao = situacao_do_ano(agravo, ano)
    rotulo_ano = ano_completo(ano)
    tabela_evolucao = EVOLUCAO_POR_AGRAVO.get(agravo)
    if agravo in AGRAVOS_SEM_EVOLUCAO:
        resumo.nao_preenchido.add(
            f"{COLUNA_EVOLUCAO} em {agravo}: campo não preenchido na base")

    total_do_arquivo = len(quadro)
    de_enfermagem = 0

    if COLUNA_CBO not in colunas:
        # sem a ocupação não há recorte possível: conta o total e sai
        contagens["total_agravo"][agravo, rotulo_ano] += total_do_arquivo
        resumo.linhas_por_arquivo.append(
            (f"{agravo}{ano:02d}", total_do_arquivo, 0))
        return

    cbos = quadro[COLUNA_CBO].tolist()
    sexos = quadro[COLUNA_SEXO].tolist() if COLUNA_SEXO in colunas else None
    racas = quadro[COLUNA_RACA].tolist() if COLUNA_RACA in colunas else None
    idades = quadro[COLUNA_IDADE].tolist() if COLUNA_IDADE in colunas else None
    ufs = quadro[COLUNA_UF].tolist() if COLUNA_UF in colunas else None
    evolucoes = (quadro[COLUNA_EVOLUCAO].tolist()
                 if COLUNA_EVOLUCAO in colunas else None)
    rel_trab = (quadro[COLUNA_REL_TRAB].tolist()
                if COLUNA_REL_TRAB in colunas else None)

    contados_no_total = 0

    for i, bruto in enumerate(cbos):
        # No VIOL, só violência relacionada ao trabalho entra — inclusive no
        # denominador: o total do agravo tem de ser comparável ao numerador.
        if agravo == "VIOL":
            if rel_trab is None:
                continue
            valor = "" if rel_trab[i] is None else str(rel_trab[i]).strip()
            if valor != REL_TRAB_SIM:
                resumo.viol_fora_do_trabalho += 1
                continue
        contados_no_total += 1

        cbo = normaliza_cbo(bruto)
        if not cbo:
            resumo.cbo_ausente += 1
            contagens["sem_ocupacao"][agravo, rotulo_ano] += 1
            continue
        if cbo in rais_enfermagem.CBOS_EXCLUIDOS:
            resumo.excluidos[cbo] += 1
            continue
        categoria = rais_enfermagem.categoria(cbo)
        if categoria is None:
            resumo.cbo_fora_do_recorte += 1
            continue

        de_enfermagem += 1
        resumo.por_categoria[categoria] += 1
        chave = (agravo, rotulo_ano, situacao, categoria)
        contagens["por_ano"][chave] += 1

        if ufs is not None:
            codigo = str(ufs[i]).strip() if ufs[i] is not None else ""
            if codigo.endswith(".0"):
                codigo = codigo[:-2]
            sigla = sigla_da_uf(codigo)
            if codigo and not sigla:
                resumo.ufs_desconhecidas[codigo] += 1
            contagens["por_uf"][agravo, rotulo_ano, codigo or "",
                                sigla or "Sem informação", categoria] += 1
        if sexos is not None:
            grupo, _ = rotula(sexos[i], SEXO)
            contagens["por_sexo"][agravo, rotulo_ano, categoria, grupo] += 1
        if idades is not None:
            faixa = faixa_etaria(idade_em_anos(idades[i]))
            contagens["por_faixa"][agravo, rotulo_ano, categoria, faixa] += 1
        if racas is not None:
            grupo, duvida = rotula(racas[i], RACA)
            if duvida:
                resumo.conferir.add(f"{COLUNA_RACA} em {agravo}: {grupo}")
            contagens["por_raca"][agravo, rotulo_ano, categoria, grupo] += 1
        if evolucoes is not None and tem_evolucao(agravo):
            grupo, duvida = rotula(evolucoes[i], tabela_evolucao, agravo)
            if duvida:
                resumo.conferir.add(f"{COLUNA_EVOLUCAO} em {agravo}: {grupo}")
            contagens["por_evolucao"][agravo, rotulo_ano, categoria,
                                      grupo] += 1

    contagens["total_agravo"][agravo, rotulo_ano] += contados_no_total
    resumo.linhas_por_arquivo.append(
        (f"{agravo}{ano:02d}", total_do_arquivo, de_enfermagem))


def contagens_vazias() -> dict:
    return {nome: defaultdict(int) for nome in
            ("por_ano", "por_uf", "por_sexo", "por_faixa", "por_raca",
             "por_evolucao", "total_agravo", "sem_ocupacao")}


# ---------------------------------------------------------------- saída ---

def grava(pasta, nome: str, cabecalho, linhas) -> None:
    caminho = Path(pasta) / nome
    with caminho.open("w", newline="", encoding="utf-8-sig") as fh:
        escritor = csv.writer(fh, delimiter=";")
        escritor.writerow(cabecalho)
        escritor.writerows(linhas)


def nome_do_agravo(agravo: str) -> str:
    return AGRAVOS.get(agravo, (agravo, agravo))[1]


def exporta(contagens: dict, resumo: Resumo, saida) -> None:
    saida = Path(saida)
    saida.mkdir(parents=True, exist_ok=True)

    # (a) por ano, com o total do agravo ao lado — é o que mostra a
    #     participação da enfermagem dentro do próprio SINAN
    linhas = []
    for (agravo, ano, situacao, categoria), quantos in sorted(
            contagens["por_ano"].items()):
        total = contagens["total_agravo"].get((agravo, ano), 0)
        linhas.append([agravo, nome_do_agravo(agravo), ano, situacao,
                       categoria, quantos, total,
                       round(quantos / total * 100, 2) if total else ""])
    grava(saida, "sinan_por_ano.csv",
          ["agravo", "agravo_nome", "ano", "situacao", "categoria",
           "notificacoes", "notificacoes_do_agravo_no_ano",
           "pct_do_agravo_no_ano"], linhas)

    # (b) por UF — código e sigla lado a lado: a sigla é o que se lê, o
    #     código é o que está no arquivo, e quem for conferir precisa dos dois
    grava(saida, "sinan_por_uf.csv",
          ["agravo", "ano", "uf_codigo", "uf", "categoria", "notificacoes"],
          [[a, ano, codigo, sigla, cat, n]
           for (a, ano, codigo, sigla, cat), n
           in sorted(contagens["por_uf"].items())])

    # (c) sexo e faixa etária
    for chave, arquivo in (("por_sexo", "sinan_por_sexo.csv"),
                           ("por_faixa", "sinan_por_faixa_etaria.csv")):
        grava(saida, arquivo,
              ["agravo", "ano", "categoria", "grupo", "notificacoes"],
              [[a, ano, cat, grupo, n] for (a, ano, cat, grupo), n
               in sorted(contagens[chave].items())])

    # (d) raça/cor
    grava(saida, "sinan_por_raca.csv",
          ["agravo", "ano", "categoria", "grupo", "notificacoes"],
          [[a, ano, cat, grupo, n] for (a, ano, cat, grupo), n
           in sorted(contagens["por_raca"].items())])

    # (e2) completude da ocupação: sem isto, todo número de enfermagem aqui
    #      parece menor do que é, e não dá para saber o quanto
    linhas = []
    for (agravo, ano), total in sorted(contagens["total_agravo"].items()):
        sem = contagens["sem_ocupacao"].get((agravo, ano), 0)
        linhas.append([agravo, nome_do_agravo(agravo), ano,
                       situacao_do_ano(agravo, int(str(ano)[-2:])),
                       total, sem,
                       round(sem / total * 100, 2) if total else ""])
    grava(saida, "sinan_completude.csv",
          ["agravo", "agravo_nome", "ano", "situacao", "total_notificacoes",
           "sem_ocupacao", "pct_sem_ocupacao"], linhas)

    # (e) evolução
    grava(saida, "sinan_evolucao.csv",
          ["agravo", "ano", "categoria", "evolucao", "notificacoes"],
          [[a, ano, cat, ev, n] for (a, ano, cat, ev), n
           in sorted(contagens["por_evolucao"].items())])

    # (f) resumo em texto
    (saida / "sinan_resumo.txt").write_text(texto_do_resumo(resumo),
                                            encoding="utf-8")


def texto_do_resumo(resumo: Resumo) -> str:
    linhas = ["SINAN - agravos relacionados ao trabalho em enfermagem",
              "=" * 62, ""]

    linhas.append("Linhas lidas por arquivo")
    linhas.append("-" * 62)
    linhas.append(f"  {'arquivo':10s} {'linhas':>12s} {'enfermagem':>12s}")
    for nome, total, enfermagem in resumo.linhas_por_arquivo:
        linhas.append(f"  {nome:10s} {total:12,} {enfermagem:12,}"
                      .replace(",", "."))
    if resumo.arquivos_ilegiveis:
        linhas.append("")
        linhas.append("  Arquivos que não abriram:")
        for nome, erro in resumo.arquivos_ilegiveis:
            linhas.append(f"    {nome}: {erro}")

    linhas += ["", "Notificações de enfermagem por categoria", "-" * 62]
    total_enfermagem = sum(resumo.por_categoria.values())
    for categoria, quantos in sorted(resumo.por_categoria.items()):
        linhas.append(f"  {categoria:40s} {quantos:10,}".replace(",", "."))
    linhas.append(f"  {'TOTAL':40s} {total_enfermagem:10,}"
                  .replace(",", "."))

    linhas += ["", "Ocupação (ID_OCUPA_N)", "-" * 62,
               f"  sem ocupação informada:        {resumo.cbo_ausente:,}"
               .replace(",", "."),
               f"  CBO fora do recorte:          {resumo.cbo_fora_do_recorte:,}"
               .replace(",", ".")]
    for cbo, quantos in sorted(resumo.excluidos.items()):
        motivo = rais_enfermagem.CBOS_EXCLUIDOS.get(cbo, "")
        linhas.append(f"  excluído {cbo}: {quantos:,}".replace(",", "."))
        if motivo:
            linhas.append(f"      {motivo}")
    if resumo.viol_fora_do_trabalho:
        linhas.append(
            f"  VIOL fora do trabalho (REL_TRAB != 1), descartados: "
            f"{resumo.viol_fora_do_trabalho:,}".replace(",", "."))

    linhas += ["", "Colunas esperadas que não existiam", "-" * 62]
    if resumo.colunas_faltando:
        for arquivo, colunas in sorted(resumo.colunas_faltando.items()):
            linhas.append(f"  {arquivo}: {', '.join(colunas)}")
    else:
        linhas.append("  nenhuma: todos os arquivos tinham todas.")

    if resumo.ufs_desconhecidas:
        linhas += ["", "Códigos de UF fora da tabela do IBGE", "-" * 62]
        for codigo, quantos in sorted(resumo.ufs_desconhecidas.items()):
            linhas.append(f"  {codigo}: {quantos:,}".replace(",", "."))

    linhas += ["", "Campos não preenchidos na base", "-" * 62]
    if resumo.nao_preenchido:
        for aviso in sorted(resumo.nao_preenchido):
            linhas.append(f"  {aviso}")
        linhas.append("")
        linhas.append("  Não é código a conferir: a base não preenche o campo.")
        linhas.append("  Nenhuma tabela é gerada a partir dele.")
    else:
        linhas.append("  nenhum.")

    linhas += ["", "A conferir no dicionário do SINAN", "-" * 62]
    if resumo.conferir:
        for aviso in sorted(resumo.conferir):
            linhas.append(f"  {aviso}")
        linhas.append("")
        linhas.append("  Código que o dicionário conferido não cobre. O valor")
        linhas.append("  sai cru nos CSV, não chutado.")
    else:
        linhas.append("  nenhum código fora das tabelas de rótulo.")

    linhas += ["", "Leitura dos números", "-" * 62,
               "  Ocupação não informada: ver sinan_completude.csv. Onde o",
               "  percentual é alto, o número de enfermagem é PISO, não",
               "  total — e a comparação entre agravos fica distorcida.",
               "  Aumento de notificações NÃO significa necessariamente",
               "  aumento de casos: pode ser mais notificação do mesmo.",
               "  Bases de 2023 em diante são PRELIMINARES (VIOL: 2025).",
               "  Ver docs/notas_metodo.md, seção SINAN.", ""]
    return "\n".join(linhas)


# ------------------------------------------------------------- inspeção ---

def inspeciona(pasta) -> int:
    """Imprime estrutura e categorias frequentes. Nenhuma linha individual."""
    achados = arquivos_da_pasta(pasta)
    if not achados:
        print(f"nenhum .dbc reconhecido em {pasta}", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory() as trabalho:
        for caminho, agravo, ano in achados:
            print("=" * 72)
            print(f"{caminho.name}  —  {nome_do_agravo(agravo)} "
                  f"({ano_completo(ano)}, {situacao_do_ano(agravo, ano)})")
            print("=" * 72)
            try:
                quadro, _ = cnes_dbc.para_dataframe(caminho, trabalho)
            except Exception as erro:   # noqa: BLE001 - relata e segue
                print(f"  não abriu: {type(erro).__name__}: {erro}\n")
                continue

            print(f"  linhas:  {len(quadro):,}".replace(",", "."))
            print(f"  colunas: {len(quadro.columns)}")
            print("  " + ", ".join(map(str, quadro.columns)))
            print()

            interesse = list(COLUNAS_INSPECAO)
            if agravo == "VIOL":
                interesse.append(COLUNA_REL_TRAB)
            for coluna in interesse:
                if coluna not in quadro.columns:
                    print(f"  {coluna}: AUSENTE neste arquivo")
                    continue
                contagem = quadro[coluna].astype(str).str.strip().value_counts()
                print(f"  {coluna}: {quadro[coluna].notna().sum():,} "
                      f"preenchidos, {contagem.size} distintos"
                      .replace(",", "."))
                for valor, quantos in contagem.head(10).items():
                    mostrado = valor if valor not in ("", "nan") else "(vazio)"
                    print(f"      {mostrado:>12s}  {quantos:>10,}"
                          .replace(",", "."))
                print()
    return 0


# ----------------------------------------------------------------- main ---

def processa(entrada, saida) -> int:
    achados = arquivos_da_pasta(entrada)
    if not achados:
        print(f"nenhum .dbc reconhecido em {entrada}", file=sys.stderr)
        return 1

    contagens = contagens_vazias()
    resumo = Resumo()

    with tempfile.TemporaryDirectory() as trabalho:
        for caminho, agravo, ano in achados:
            print(f"lendo {caminho.name}...", file=sys.stderr)
            try:
                quadro, _ = cnes_dbc.para_dataframe(caminho, trabalho)
            except Exception as erro:   # noqa: BLE001 - relata e segue
                resumo.arquivos_ilegiveis.append(
                    (caminho.name, f"{type(erro).__name__}: {erro}"))
                print(f"  não abriu: {erro}", file=sys.stderr)
                continue
            conta_quadro(quadro, agravo, ano, contagens, resumo)

    exporta(contagens, resumo, saida)
    print(texto_do_resumo(resumo))
    print(f"Tabelas gravadas em: {saida}")
    return 0


def main(argumentos=None) -> int:
    ap = argparse.ArgumentParser(
        description="SINAN - agravos do trabalho em enfermagem (agregados)")
    ap.add_argument("--inspecionar", metavar="PASTA",
                    help="só descreve os arquivos, sem gravar nada")
    ap.add_argument("--entrada", metavar="PASTA",
                    help="pasta com os .dbc do SINAN")
    ap.add_argument("--saida", metavar="PASTA",
                    help="pasta onde gravar as tabelas")
    a = ap.parse_args(argumentos)

    if a.inspecionar:
        return inspeciona(a.inspecionar)
    if not (a.entrada and a.saida):
        ap.error("informe --inspecionar, ou --entrada e --saida juntos")
    return processa(a.entrada, a.saida)


if __name__ == "__main__":
    raise SystemExit(main())
