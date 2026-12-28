"""
Converte as tabelas da TIC Saúde (Cetic.br) para CSV longo.

    python scripts/tic_saude.py --inspecionar <proporcao.xlsx>
    python scripts/tic_saude.py --proporcao <p.xlsx> --margem <m.xlsx> \
        --publico enfermeiros --ano 2024 --saida publicado/tic_saude

O que esta base É: pesquisa AMOSTRAL com profissionais, tabelas prontas
(não microdados). Toda célula é uma PROPORÇÃO com margem de erro, estimada
a partir de amostra.

O que ela NÃO é: contagem. Nada daqui se soma nem se compara com CNES,
COFEN ou RAIS, que contam registros. Por isso as tabelas `tabela_total` e
`margem_de_erro_total` do mesmo pacote ficam de fora: são estimativas de
população da amostra e, postas ao lado dos números do CNES, seriam lidas
como contagem concorrente. O script se recusa a lê-las.

O hífen ("-") é NÃO RESPOSTA AO ITEM. Está no relatório metodológico do
Cetic, repetido em todas as pesquisas da casa — não é "não se aplica" nem
"sem casos na amostra". "Não se aplica" é outra coisa: aparece como opção
de resposta própria, com coluna própria, em E6B e F2A.

Layout das planilhas, descoberto lendo o arquivo (não suposto):

    linha 1, col A   "E5 - ENFERMEIROS, POR DISPONIBILIDADE..."
    linha 2, col A   denominador ("Total de enfermeiros")
    linhas 3..n      cabeçalho, 1 ou 2 níveis, com mesclas horizontais
                     (grupo em cima, resposta embaixo) e verticais
                     (resposta sem grupo)
    linha do TOTAL   col A = "TOTAL", mesclada com B
    linhas seguintes col A = recorte (mesclado na vertical),
                     col B = categoria
    última linha     "Fonte: ..." com as notas de rodapé juntas

Só openpyxl além da biblioteca padrão.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import unicodedata
from pathlib import Path

try:
    import openpyxl
    import openpyxl.reader.excel as leitor_excel
except ImportError:  # pragma: no cover - ambiente sem openpyxl
    openpyxl = None
    leitor_excel = None


class TicSaudeIndisponivel(Exception):
    """Arquivo ausente, ilegível ou que não se deve ler."""


class LayoutInesperado(TicSaudeIndisponivel):
    """A planilha não tem o formato das tabelas do Cetic."""


# Os arquivos de TOTAL do mesmo pacote. Ver a docstring: não entram.
ARQUIVOS_PROIBIDOS = ("tabela_total", "margem_de_erro_total")

SIGNIFICADO_DO_HIFEN = (
    "não resposta ao item (hífen, conforme o relatório metodológico do "
    "Cetic.br)")

MARCAS_DE_AUSENCIA = ("-", "–", "—")

# A linha que abre os dados. É o começo do corpo em todas as abas.
ROTULO_TOTAL = "TOTAL"

LINHA_DO_CODIGO = 1
LINHA_DO_DENOMINADOR = 2
PRIMEIRA_COLUNA_DE_RESPOSTA = 3

CABECALHO_LONGO = ("ano", "publico", "tabela", "titulo", "denominador",
                   "recorte", "categoria", "resposta", "proporcao",
                   "margem_erro")
CABECALHO_TABELAS = ("tabela", "titulo", "denominador", "notas")


# ------------------------------------------------------------- utilidades --

def limpa(valor) -> str:
    """Texto sem espaço de sobra, inclusive o não separável das planilhas."""
    if valor is None:
        return ""
    texto = str(valor).replace("\xa0", " ").replace("\n", " ")
    return " ".join(texto.split())


def sem_acento(texto: str) -> str:
    normalizado = unicodedata.normalize("NFD", limpa(texto).upper())
    return "".join(c for c in normalizado if not unicodedata.combining(c))


def e_ausente(valor) -> bool:
    """Se a célula é hífen ou vazia — ou seja, não resposta."""
    return limpa(valor) in ("",) + MARCAS_DE_AUSENCIA


def numero(valor):
    """Número da célula, ou None quando é ausência.

    A proporção vem em % como número (98.3003). Não divide por 100 nem
    arredonda: quem publica decide o formato, o conversor não.
    """
    if e_ausente(valor):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = limpa(valor).replace("%", "").replace(",", ".")
    try:
        return float(texto)
    except ValueError:
        return None


def confere_arquivo(caminho) -> Path:
    """Recusa os arquivos de TOTAL antes de abrir."""
    arquivo = Path(caminho)
    nome = arquivo.name.lower()
    for proibido in ARQUIVOS_PROIBIDOS:
        if proibido in nome:
            raise TicSaudeIndisponivel(
                f"{arquivo.name} é tabela de TOTAL: estimativa de população "
                f"da amostra, que seria confundida com a contagem do CNES. "
                f"Use a tabela de proporção.")
    if not arquivo.is_file():
        raise TicSaudeIndisponivel(f"não encontrei {arquivo}")
    return arquivo


def abre(caminho):
    """Abre a planilha do Cetic.

    As pastas de trabalho do Cetic declaram um desenho que não está dentro
    do zip, e o openpyxl quebra ao procurá-lo. Desligar a leitura de imagem
    é o jeito de ler a planilha inteira: o modo `read_only`, que também
    contorna, perde as mesclas — e sem mesclas não há como saber a que
    recorte pertence cada linha.
    """
    if openpyxl is None:
        raise TicSaudeIndisponivel(
            "openpyxl não está instalado: pip install openpyxl")
    arquivo = confere_arquivo(caminho)
    original = leitor_excel.find_images
    leitor_excel.find_images = lambda *a, **k: ([], [])
    try:
        return openpyxl.load_workbook(arquivo, data_only=True)
    finally:
        leitor_excel.find_images = original


def valores_com_mesclas(aba) -> dict:
    """(linha, coluna) -> valor, com a mescla preenchida inteira.

    O openpyxl guarda o valor só na célula de cima e à esquerda da mescla;
    as outras vêm vazias. Sem isto, o recorte de cada linha e o grupo de
    cada coluna somem.
    """
    celulas = {}
    for linha in aba.iter_rows():
        for celula in linha:
            celulas[(celula.row, celula.column)] = celula.value
    for faixa in aba.merged_cells.ranges:
        valor = celulas.get((faixa.min_row, faixa.min_col))
        for i in range(faixa.min_row, faixa.max_row + 1):
            for j in range(faixa.min_col, faixa.max_col + 1):
                celulas[(i, j)] = valor
    return celulas


# -------------------------------------------------------------- estrutura --

def codigo_e_titulo(texto: str):
    """"E5 - ENFERMEIROS, POR X" -> ("E5", "ENFERMEIROS, POR X")."""
    bruto = limpa(texto)
    casado = re.match(r"^([A-Z]+\d+[A-Z]?)\s*[-–—]\s*(.+)$", bruto)
    if casado:
        return casado.group(1), casado.group(2)
    return "", bruto


def linha_do_total(celulas, max_linha: int) -> int:
    """A linha que abre o corpo. Descoberta, não suposta."""
    for i in range(1, max_linha + 1):
        if sem_acento(celulas.get((i, 1))) == ROTULO_TOTAL:
            return i
    raise LayoutInesperado(
        "não achei a linha TOTAL: a aba não tem o formato das tabelas do "
        "Cetic")


def colunas_de_resposta(celulas, linhas_de_cabecalho, max_coluna):
    """[(coluna, rótulo)] — grupo e resposta juntos quando há os dois.

    Cabeçalho de dois níveis vira "Grupo — Resposta"; de um nível, só a
    resposta. O CSV tem uma coluna `resposta` só, então o grupo entra nela:
    sem ele, "Sempre" apareceria seis vezes por aba, sem dizer de quê.
    """
    colunas = []
    for j in range(PRIMEIRA_COLUNA_DE_RESPOSTA, max_coluna + 1):
        niveis = []
        for i in linhas_de_cabecalho:
            texto = limpa(celulas.get((i, j)))
            if texto and texto not in niveis:
                niveis.append(texto)
        if niveis:
            colunas.append((j, " — ".join(niveis)))
    return colunas


def blocos_de_recorte(celulas, linha_total, ultima_linha):
    """[(recorte, categoria, linha)], do TOTAL ao fim do corpo."""
    blocos = [(ROTULO_TOTAL, "", linha_total)]
    for i in range(linha_total + 1, ultima_linha + 1):
        recorte = limpa(celulas.get((i, 1)))
        categoria = limpa(celulas.get((i, 2)))
        if not recorte and not categoria:
            continue
        blocos.append((recorte, categoria, i))
    return blocos


def fim_do_corpo(celulas, linha_total, max_linha) -> int:
    """Última linha de dado: antes das notas.

    A nota ocupa a coluna A e deixa a B vazia, igual a um recorte mesclado;
    o que a distingue é não ter nenhum número à frente.
    """
    ultima = linha_total
    for i in range(linha_total + 1, max_linha + 1):
        tem_numero = any(
            not e_ausente(celulas.get((i, j))) or
            limpa(celulas.get((i, j))) in MARCAS_DE_AUSENCIA
            for j in range(PRIMEIRA_COLUNA_DE_RESPOSTA, 200)
            if (i, j) in celulas)
        if tem_numero:
            ultima = i
    return ultima


def notas_da_aba(celulas, ultima_do_corpo, max_linha) -> str:
    """O rodapé inteiro: fonte e notas de rodapé, que vêm na mesma célula."""
    pedacos = []
    for i in range(ultima_do_corpo + 1, max_linha + 1):
        for j in (1, 2):
            texto = limpa(celulas.get((i, j)))
            if texto and texto not in pedacos:
                pedacos.append(texto)
    return " ".join(pedacos)


def estrutura_da_aba(aba) -> dict:
    """Tudo que a aba diz sobre si mesma, sem ler os números."""
    celulas = valores_com_mesclas(aba)
    codigo, titulo = codigo_e_titulo(celulas.get((LINHA_DO_CODIGO, 1)))
    denominador = limpa(celulas.get((LINHA_DO_DENOMINADOR, 1)))

    linha_total = linha_do_total(celulas, aba.max_row)
    linhas_de_cabecalho = list(range(LINHA_DO_DENOMINADOR + 1, linha_total))
    ultima = fim_do_corpo(celulas, linha_total, aba.max_row)

    return {
        "aba": aba.title,
        "tabela": codigo or aba.title,
        "titulo": titulo,
        "denominador": denominador,
        "linhas_de_cabecalho": linhas_de_cabecalho,
        "linha_total": linha_total,
        "ultima_linha": ultima,
        "colunas": colunas_de_resposta(celulas, linhas_de_cabecalho,
                                       aba.max_column),
        "blocos": blocos_de_recorte(celulas, linha_total, ultima),
        "notas": notas_da_aba(celulas, ultima, aba.max_row),
        "celulas": celulas,
    }


# ------------------------------------------------------------- conversão --

def recortes_nomeados(blocos):
    """Preenche o recorte das linhas que vêm vazias por causa da mescla."""
    atual = ""
    saida = []
    for recorte, categoria, linha in blocos:
        if recorte:
            atual = recorte
        saida.append((atual, categoria, linha))
    return saida


def linhas_da_aba(estrutura, celulas_da_margem, publico, ano):
    """Uma linha de CSV por célula: recorte × categoria × resposta."""
    celulas = estrutura["celulas"]
    linhas = []
    for recorte, categoria, i in recortes_nomeados(estrutura["blocos"]):
        for j, resposta in estrutura["colunas"]:
            proporcao = numero(celulas.get((i, j)))
            margem = numero((celulas_da_margem or {}).get((i, j)))
            linhas.append({
                "ano": ano,
                "publico": publico,
                "tabela": estrutura["tabela"],
                "titulo": estrutura["titulo"],
                "denominador": estrutura["denominador"],
                "recorte": recorte,
                "categoria": categoria,
                "resposta": resposta,
                "proporcao": "" if proporcao is None else proporcao,
                "margem_erro": "" if margem is None else margem,
            })
    return linhas


def converte(caminho_proporcao, caminho_margem, publico, ano):
    """Todas as abas das duas planilhas em duas listas de linhas."""
    livro = abre(caminho_proporcao)
    livro_margem = abre(caminho_margem) if caminho_margem else None

    if livro_margem is not None:
        faltando = [n for n in livro.sheetnames
                    if n not in livro_margem.sheetnames]
        if faltando:
            raise LayoutInesperado(
                f"a planilha de margem não tem as abas {faltando}: as duas "
                f"têm que ser da mesma edição")

    longo, tabelas = [], []
    for nome in livro.sheetnames:
        estrutura = estrutura_da_aba(livro[nome])
        da_margem = None
        if livro_margem is not None:
            da_margem = valores_com_mesclas(livro_margem[nome])
        longo += linhas_da_aba(estrutura, da_margem, publico, ano)
        tabelas.append({
            "tabela": estrutura["tabela"],
            "titulo": estrutura["titulo"],
            "denominador": estrutura["denominador"],
            "notas": estrutura["notas"],
        })
    return longo, tabelas


def grava(pasta, nome, cabecalho, linhas) -> Path:
    destino = Path(pasta)
    destino.mkdir(parents=True, exist_ok=True)
    caminho = destino / nome
    with caminho.open("w", newline="", encoding="utf-8-sig") as fh:
        escritor = csv.DictWriter(fh, fieldnames=list(cabecalho),
                                  delimiter=";")
        escritor.writeheader()
        escritor.writerows(linhas)
    return caminho


def exporta(pasta, publico, ano, longo, tabelas):
    base = f"tic_saude_{publico}_{ano}"
    return [
        grava(pasta, f"{base}.csv", CABECALHO_LONGO, longo),
        grava(pasta, f"{base}_tabelas.csv", CABECALHO_TABELAS, tabelas),
    ]


# ----------------------------------------------------------- inspecionar --

def texto_da_inspecao(caminho) -> str:
    """O que cada aba tem, para conferir antes de converter."""
    livro = abre(caminho)
    linhas = [f"{Path(caminho).name}", "=" * 70,
              f"  {len(livro.sheetnames)} aba(s)", ""]

    for nome in livro.sheetnames:
        estrutura = estrutura_da_aba(livro[nome])
        linhas.append(f"[{estrutura['tabela']}] {estrutura['titulo']}")
        linhas.append(f"    denominador: {estrutura['denominador']}")
        linhas.append(
            f"    cabeçalho nas linhas "
            f"{estrutura['linhas_de_cabecalho']}; corpo da "
            f"{estrutura['linha_total']} à {estrutura['ultima_linha']}")

        linhas.append(f"    {len(estrutura['colunas'])} coluna(s) "
                      f"de resposta:")
        for _, rotulo in estrutura["colunas"]:
            linhas.append(f"        {rotulo}")

        por_recorte = {}
        for recorte, categoria, _ in recortes_nomeados(estrutura["blocos"]):
            por_recorte.setdefault(recorte, [])
            if categoria:
                por_recorte[recorte].append(categoria)
        linhas.append(f"    {len(por_recorte)} bloco(s) de recorte:")
        for recorte, categorias in por_recorte.items():
            dentro = ", ".join(categorias) if categorias else "(sem divisão)"
            linhas.append(f"        {recorte}: {dentro}")

        linhas.append(f"    notas: {estrutura['notas'] or '(sem notas)'}")
        linhas.append("")

    linhas += [
        "Convenção das células", "-" * 70,
        f'  "-" e célula vazia: {SIGNIFICADO_DO_HIFEN}.',
        '  NÃO é "não se aplica": essa é opção de resposta, com coluna',
        "  própria, em E6B e F2A.", "",
    ]
    return "\n".join(linhas)


def main(argumentos=None) -> int:
    ap = argparse.ArgumentParser(
        description="Converte as tabelas da TIC Saúde (Cetic.br).")
    ap.add_argument("--inspecionar", help="mostra a estrutura e sai")
    ap.add_argument("--proporcao", help="planilha de proporção")
    ap.add_argument("--margem", help="planilha de margem de erro")
    ap.add_argument("--publico", default="enfermeiros")
    ap.add_argument("--ano", type=int, default=2024)
    ap.add_argument("--saida", default=str(Path("publicado") / "tic_saude"))
    a = ap.parse_args(argumentos)

    try:
        if a.inspecionar:
            print(texto_da_inspecao(a.inspecionar))
            return 0

        if not a.proporcao:
            ap.error("informe --proporcao ou --inspecionar")

        longo, tabelas = converte(a.proporcao, a.margem, a.publico, a.ano)
        escritos = exporta(a.saida, a.publico, a.ano, longo, tabelas)
    except TicSaudeIndisponivel as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 2

    sem_valor = sum(1 for linha in longo if linha["proporcao"] == "")
    print(f"{len(longo)} linha(s) de {len(tabelas)} tabela(s).")
    print(f"{sem_valor} sem proporção — {SIGNIFICADO_DO_HIFEN}.")
    for caminho in escritos:
        print(f"  {caminho}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
