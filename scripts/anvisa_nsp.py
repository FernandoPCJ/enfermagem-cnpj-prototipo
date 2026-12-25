"""
Anvisa - Nucleos de Seguranca do Paciente (NSP).

Le o TA_NUCLEO_SEGURANCA.csv da Anvisa, onde cada linha e um ESTABELECIMENTO
com NSP cadastrado, e grava tabelas AGREGADAS em CSV - so contagens.

Uso (PowerShell):
  python scripts/anvisa_nsp.py --inspecionar C:\\...\\TA_NUCLEO_SEGURANCA.csv
  python scripts/anvisa_nsp.py --entrada C:\\...\\TA_NUCLEO_SEGURANCA.csv --saida C:\\...\\agregados

Tres armadilhas do arquivo, confirmadas no cabecalho:
  - a 1a coluna vem como "#UF", com o jogo da velha colado;
  - UF = 99 significa nao informado;
  - DT_CADASTRO_PJ vem em MM/DD/YYYY, nao DD/MM/YYYY.

O arquivo traz NOME_FANTASIA, NOME_RAZAO_SOCIAL, NU_CNPJ e
NU_CNPJ_MANTENEDORA. Nenhum deles sai nas tabelas, em nenhum modo.

Dois avisos de leitura, repetidos no resumo:
  - conta estabelecimento com NSP CADASTRADO, nao nucleo que funciona;
  - DT_CADASTRO_PJ e a data do cadastro da empresa na Anvisa, nao
    necessariamente da criacao do nucleo.

So biblioteca padrao, como os outros scripts de coleta.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from cnpj_layout import UF_PARA_CODIGO_IBGE  # noqa: E402

# UF chega como código do IBGE OU como sigla, dependendo da extração — o
# script aceita os dois. O mapa é o do projeto, invertido aqui porque o
# cnes_agregados puxa pandas e este script é só biblioteca padrão.
CODIGO_PARA_UF = {codigo: uf for uf, codigo in UF_PARA_CODIGO_IBGE.items()}
SIGLAS = set(UF_PARA_CODIGO_IBGE)

UF_NAO_INFORMADA = "99"
SEM_INFORMACAO = "Não informada"

SEPARADOR = ";"
ENCODING = "cp1252"

# O cabeçalho real começa com "#UF" — o jogo da velha é do arquivo, não
# comentário. Lido como nome de coluna e normalizado aqui.
COLUNA_UF = "UF"
COLUNA_MUNICIPIO = "MUNICIPIO"
COLUNA_CNES = "CNES"
COLUNA_DATA = "DT_CADASTRO_PJ"
COLUNA_CATEGORIA = "CATEGORIA"
COLUNA_SUBCATEGORIA = "SUB_CATEGORIA"
COLUNA_CLASSIFICACAO = "TP_CLASSIFICACAO"

# Nunca saem em tabela nenhuma.
COLUNAS_SENSIVEIS = ("NOME_FANTASIA", "NOME_RAZAO_SOCIAL", "NU_CNPJ",
                     "NU_CNPJ_MANTENEDORA")

COLUNAS_ESPERADAS = (COLUNA_UF, COLUNA_MUNICIPIO, COLUNA_CNES, COLUNA_DATA,
                     COLUNA_CATEGORIA, COLUNA_SUBCATEGORIA,
                     COLUNA_CLASSIFICACAO)

# ----------------------------------------------------- grupos de categoria --
#
# CATEGORIA tem 26 valores e mistura serviço de saúde com órgão de gestão:
# somar tudo junto daria "estabelecimentos com NSP" contando secretaria e
# prefeitura. O grupo fica ao lado da categoria original, nunca no lugar
# dela.

GRUPO_HOSPITAL = "Serviço de saúde – hospital"
GRUPO_SERVICO = "Serviço de saúde – outros"
GRUPO_GESTAO = "Gestão e vigilância"
GRUPO_OUTROS = "Outros"

GRUPOS = (GRUPO_HOSPITAL, GRUPO_SERVICO, GRUPO_GESTAO, GRUPO_OUTROS)

CATEGORIAS_POR_GRUPO = {
    GRUPO_HOSPITAL: (
        "Hospital", "Hospital Sentinela", "Hospital Colaborador",
    ),
    GRUPO_SERVICO: (
        "Estabelecimento de Assistência a Saúde", "Ambulatorio",
        "Servico de Hemoterapia", "Hemocentro",
        "Laboratório de Análises Clínicas", "Laboratório de saúde pública",
        "Farmacia Publica", "Banco de células e Tecidos Germinativos",
    ),
    GRUPO_GESTAO: (
        "Secretaria Municipal de Saúde", "Secretaria Estadual de Saúde",
        "Prefeitura Municipal", "Fundo Municipal", "Visa Municipal",
        "Visa Estadual", "Visa Regional Estadual", "Ministério",
        "Vigilância epidemiológica", "CIAT",
    ),
    GRUPO_OUTROS: (
        "Empresa", "Associação", "Universidades/centros de pesquisa",
        "Centro de Orientação de Viajantes",
        # as duas grafias: o arquivo traz a abreviada e a completa
        "Centro de Equivalência Farmacêutica e/ou Bioeq",
        "Centro de Equivalência Farmacêutica e/ou Bioequivalência",
    ),
}


def chave_de_categoria(texto: str) -> str:
    """Sem acento, sem caixa e sem espaço dobrado.

    O arquivo mistura grafias ("Laboratório" e "Laboratorio", "Farmacia
    Publica" sem acento), então a comparação é feita por esta chave.
    """
    import unicodedata

    sem_acento = unicodedata.normalize("NFKD", str(texto))
    sem_acento = sem_acento.encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


GRUPO_DE_CATEGORIA = {
    chave_de_categoria(categoria): grupo
    for grupo, categorias in CATEGORIAS_POR_GRUPO.items()
    for categoria in categorias
}


def grupo_da_categoria(valor) -> str:
    """Grupo da categoria. Fora da lista cai em "Outros" e vira aviso."""
    texto = limpa(valor)
    if not texto:
        return GRUPO_OUTROS
    return GRUPO_DE_CATEGORIA.get(chave_de_categoria(texto), GRUPO_OUTROS)


def categoria_conhecida(valor) -> bool:
    return chave_de_categoria(limpa(valor)) in GRUPO_DE_CATEGORIA


FONTE = "https://dados.anvisa.gov.br/dados/TA_NUCLEO_SEGURANCA.csv"
DATA_DOWNLOAD = "23/12/2026"

AVISO_CADASTRO = (
    "Conta estabelecimentos com NSP CADASTRADO na Anvisa; não mede se o "
    "núcleo funciona. DT_CADASTRO_PJ é a data do cadastro da empresa na "
    "Anvisa, não necessariamente da criação do núcleo."
)


def normaliza_cabecalho(nome: str) -> str:
    """"#UF" -> "UF". Tira BOM, jogo da velha, aspas e espaço."""
    return str(nome).lstrip("\ufeff").strip().strip('"').lstrip("#").strip()


def limpa(valor) -> str:
    """O valor da célula, sem espaço, aspas nem espaço inquebrável.

    Célula só com espaço, tabulação, `\xa0` (comum em exportação cp1252) ou
    aspas vazias vira "" — e "" é o único conceito de ausente no script. Vale
    para TODO campo: UF, CNES, CATEGORIA, TP_CLASSIFICACAO, data, município.
    """
    if valor is None:
        return ""
    return str(valor).strip().strip('"').strip()


def vazio(valor) -> bool:
    """Se a célula não tem conteúdo. Único critério de ausente no script."""
    return not limpa(valor)


def sigla_da_uf(valor) -> str:
    """Sigla da UF, venha ela como sigla ou como código do IBGE.

    99 é não informado e não está no mapa do IBGE, então cai aqui mesmo.
    """
    texto = limpa(valor).upper()
    if not texto or texto == UF_NAO_INFORMADA:
        return SEM_INFORMACAO
    if texto in SIGLAS:
        return texto
    if texto.isdigit():
        return CODIGO_PARA_UF.get(texto.zfill(2), SEM_INFORMACAO)
    return SEM_INFORMACAO


def cnes_valido(valor) -> str:
    """O CNES do estabelecimento, se tiver 7 dígitos. Senão, "".

    Não completa com zero à esquerda: um código mais curto não é CNES, e
    completar inventaria um estabelecimento que o arquivo não trouxe.
    """
    texto = limpa(valor)
    if texto.endswith(".0"):
        texto = texto[:-2]
    return texto if len(texto) == 7 and texto.isdigit() else ""


def ano_do_cadastro(valor) -> str:
    """Ano de DT_CADASTRO_PJ, que vem em MM/DD/YYYY hh:mm:ss.

    Só o ano interessa, então a troca mês/dia não muda o resultado — exceto
    na virada do ano, e aí a data inteira estaria errada de qualquer jeito.
    O formato fica documentado porque quem for usar mês ou dia precisa saber.
    """
    texto = limpa(valor)
    if not texto:
        return ""
    data = texto.split()[0]
    partes = data.split("/")
    if len(partes) == 3 and len(partes[2]) == 4 and partes[2].isdigit():
        return partes[2]
    # algumas extrações saem como AAAA-MM-DD
    if len(data) >= 4 and data[:4].isdigit():
        return data[:4]
    return ""


# -------------------------------------------------------------- leitura --

def le_linhas(caminho):
    """Gera as linhas do CSV como dicionários, com o cabeçalho normalizado."""
    with open(caminho, encoding=ENCODING, errors="replace", newline="") as fh:
        leitor = csv.reader(fh, delimiter=SEPARADOR)
        try:
            cabecalho = [normaliza_cabecalho(c) for c in next(leitor)]
        except StopIteration:
            return
        faltando = [c for c in COLUNAS_ESPERADAS if c not in cabecalho]
        if faltando:
            sys.exit(f"ERRO: faltam as colunas {faltando} no cabeçalho. "
                     f"Achei: {cabecalho}")
        for campos in leitor:
            if not any(limpa(c) for c in campos):
                continue
            yield dict(zip(cabecalho, campos))


class Resumo:
    def __init__(self):
        self.linhas = 0
        self.uf_nao_informada = 0
        self.cnes_ausente = 0
        self.cnes_invalido = 0
        self.cnes_repetidos = 0
        self.cnes_distintos = 0
        self.cnes_curtos = 0
        self.classificacao_preenchida = 0
        self.categorias_desconhecidas = Counter()
        self.cadastros = 0
        self.estabelecimentos = 0
        self.classificacoes_distintas: set[str] = set()


def processa_linhas(linhas):
    """Percorre o arquivo e devolve as contagens e o resumo.

    Conta DUAS coisas diferentes, porque 1.046 códigos de CNES aparecem em
    mais de uma linha:

      cadastros        — linhas do arquivo
      estabelecimentos — CNES distintos; linha sem CNES vira um
                         estabelecimento próprio, já que não dá para saber
                         se é repetida

    Somar cadastros como se fossem estabelecimentos superestima; descartar
    as linhas sem CNES subestima. As duas colunas saem lado a lado.
    """
    por_uf = defaultdict(lambda: {"cadastros": 0, "estabelecimentos": 0})
    por_grupo = defaultdict(lambda: {"cadastros": 0, "estabelecimentos": 0})
    por_categoria = Counter()
    por_classificacao = defaultdict(
        lambda: {"cadastros": 0, "estabelecimentos": 0})
    por_subcategoria = Counter()
    por_municipio = Counter()
    anos = Counter()
    vistos = Counter()
    primeira_vez = set()
    grupo_do_cnes: dict[str, str] = {}
    resumo = Resumo()

    for linha in linhas:
        resumo.linhas += 1
        resumo.cadastros += 1

        uf = sigla_da_uf(linha.get(COLUNA_UF))
        if uf == SEM_INFORMACAO:
            resumo.uf_nao_informada += 1

        anos[ano_do_cadastro(linha.get(COLUNA_DATA)) or SEM_INFORMACAO] += 1

        classificacao = limpa(linha.get(COLUNA_CLASSIFICACAO))
        if classificacao:
            resumo.classificacao_preenchida += 1
            resumo.classificacoes_distintas.add(classificacao)
        classificacao = classificacao or SEM_INFORMACAO

        categoria = limpa(linha.get(COLUNA_CATEGORIA)) or SEM_INFORMACAO
        grupo = grupo_da_categoria(categoria)
        if categoria != SEM_INFORMACAO and not categoria_conhecida(categoria):
            resumo.categorias_desconhecidas[categoria] += 1
        por_categoria[(grupo, categoria)] += 1

        bruto = limpa(linha.get(COLUNA_CNES))
        codigo = cnes_valido(bruto)
        if not codigo:
            if bruto:
                resumo.cnes_invalido += 1
                if bruto.isdigit() and len(bruto) < 7:
                    resumo.cnes_curtos += 1
            else:
                resumo.cnes_ausente += 1
            # sem código não dá para saber se é repetida: conta como própria
            novo_estabelecimento = True
        else:
            vistos[codigo] += 1
            novo_estabelecimento = codigo not in primeira_vez
            primeira_vez.add(codigo)
            # o grupo do primeiro cadastro do código
            grupo_do_cnes.setdefault(codigo, grupo)

        por_uf[uf]["cadastros"] += 1
        por_grupo[grupo]["cadastros"] += 1
        por_classificacao[classificacao]["cadastros"] += 1
        if novo_estabelecimento:
            resumo.estabelecimentos += 1
            por_uf[uf]["estabelecimentos"] += 1
            por_grupo[grupo]["estabelecimentos"] += 1
            por_classificacao[classificacao]["estabelecimentos"] += 1

        por_subcategoria[limpa(linha.get(COLUNA_SUBCATEGORIA))
                         or SEM_INFORMACAO] += 1

        municipio = limpa(linha.get(COLUNA_MUNICIPIO)).upper()
        if municipio:
            por_municipio[(uf, municipio)] += 1

    resumo.cnes_distintos = len(vistos)
    resumo.cnes_repetidos = sum(1 for n in vistos.values() if n > 1)
    return {
        "uf": dict(por_uf), "grupo": dict(por_grupo),
        "categoria": por_categoria, "municipio": por_municipio,
        "classificacao": dict(por_classificacao),
        "subcategoria": por_subcategoria,
        "ano": anos, "cnes": vistos, "cnes_grupo": dict(grupo_do_cnes),
    }, resumo


# ---------------------------------------------------------------- saída --

def grava(pasta, nome, cabecalho, linhas) -> None:
    caminho = Path(pasta) / nome
    with caminho.open("w", newline="", encoding="utf-8-sig") as fh:
        escritor = csv.writer(fh, delimiter=SEPARADOR)
        escritor.writerow(cabecalho)
        escritor.writerows(linhas)


def exporta(contagens, resumo: Resumo, saida) -> None:
    """Grava as tabelas. Só contagens, nenhum nome e nenhum CNPJ.

    Não há tabela por ano de cadastro: as datas vão de 2001 a 2026 e o NSP
    só é obrigatório desde a RDC 36/2013, o que confirma que
    DT_CADASTRO_PJ é o cadastro da empresa na Anvisa, não a criação do
    núcleo. Uma série por ano ali seria lida como criação de núcleos.

    TP_CLASSIFICACAO tem tabela de apoio (nsp_por_tipo.csv). É uma
    classificação da própria Anvisa, diferente da CATEGORIA: as duas não
    batem e a principal do painel é a CATEGORIA agrupada.
    """
    saida = Path(saida)
    saida.mkdir(parents=True, exist_ok=True)

    # (a) por UF, com as duas contagens
    grava(saida, "nsp_por_uf.csv",
          ["uf", "cadastros", "estabelecimentos"],
          [[uf, d["cadastros"], d["estabelecimentos"]]
           for uf, d in sorted(contagens["uf"].items())])

    # (b) por grupo de categoria, com as duas contagens
    grava(saida, "nsp_por_grupo.csv",
          ["grupo", "cadastros", "estabelecimentos"],
          [[grupo, d["cadastros"], d["estabelecimentos"]]
           for grupo, d in sorted(contagens["grupo"].items())])

    # (c) por categoria, com o grupo ao lado — a categoria original fica
    grava(saida, "nsp_por_categoria.csv",
          ["grupo", "categoria", "cadastros"],
          [[grupo, cat, n] for (grupo, cat), n
           in sorted(contagens["categoria"].items())])

    # (c2) TP_CLASSIFICACAO: tabela de apoio. É uma classificação da própria
    # Anvisa, DIFERENTE da CATEGORIA — "Hospital" aqui e "hospitais" no
    # agrupamento de categoria não são o mesmo recorte e não batem.
    grava(saida, "nsp_por_tipo.csv",
          ["tp_classificacao", "cadastros", "estabelecimentos"],
          [[tipo, d["cadastros"], d["estabelecimentos"]]
           for tipo, d in sorted(contagens["classificacao"].items())])

    # município agregado, sem nome de estabelecimento
    grava(saida, "nsp_por_municipio.csv",
          ["uf", "municipio", "cadastros"],
          [[uf, mun, n] for (uf, mun), n
           in sorted(contagens["municipio"].items())])

    # (d) a lista de CNES, para o cruzamento. É código de estabelecimento,
    # não de pessoa — mas fica FORA de publicado/ do mesmo jeito.
    (saida / "nsp_cnes.txt").write_text(
        "\n".join(sorted(contagens["cnes"])) + "\n", encoding="utf-8")

    # código -> grupo, para o cruzamento saber por que um estabelecimento com
    # NSP não aparece no CNES. Códigos de estabelecimento, como o
    # nsp_cnes.txt: também fora do git.
    grava(saida, "nsp_cnes_grupo.csv", ["cnes", "grupo"],
          sorted(contagens["cnes_grupo"].items()))

    # (e) resumo
    (saida / "nsp_resumo.txt").write_text(texto_do_resumo(resumo),
                                          encoding="utf-8")


def mil(valor: int) -> str:
    """Inteiro com ponto no milhar: 11.417."""
    return f"{int(valor):,}".replace(",", ".")


def pct(parte: int, total: int) -> str:
    """Percentual com vírgula decimal: 20,0%.

    Nunca encadeie `.replace(",", ".")` numa linha que já contém um destes:
    o replace do milhar desfaz a vírgula do percentual. Use `mil()` para o
    inteiro e monte a linha com os dois já formatados.
    """
    if not total:
        return "—"
    return f"{parte / total * 100:.1f}".replace(".", ",") + "%"


def texto_do_resumo(resumo: Resumo) -> str:
    total = resumo.linhas
    linhas = [
        "Anvisa - Núcleos de Segurança do Paciente (NSP)",
        "=" * 62, "",
        f"  Fonte:            {FONTE}",
        f"  Baixado em:       {DATA_DOWNLOAD}",
        f"  Linhas lidas:     {mil(total)}",
        "",
        "Qualidade dos campos",
        "-" * 62,
        f"  UF não informada (99):   {mil(resumo.uf_nao_informada)} "
        f"({pct(resumo.uf_nao_informada, total)})",
        f"  CNES ausente:            {mil(resumo.cnes_ausente)} "
        f"({pct(resumo.cnes_ausente, total)})",
        f"  CNES inválido:           {mil(resumo.cnes_invalido)} "
        f"({pct(resumo.cnes_invalido, total)})",
        f"  CNES distintos válidos:  {mil(resumo.cnes_distintos)}",
        f"  CNES repetidos:          {mil(resumo.cnes_repetidos)} "
        f"(código que aparece em mais de uma linha)",
        "",
        "Cadastros x estabelecimentos",
        "-" * 62,
        f"  cadastros (linhas):      {mil(resumo.cadastros)}",
        f"  estabelecimentos:        {mil(resumo.estabelecimentos)} "
        f"(CNES distintos; linha sem CNES conta como um)",
        "",
        "  Somar cadastros como se fossem estabelecimentos superestima;",
        "  descartar as linhas sem CNES subestima. As tabelas trazem as",
        "  duas colunas.",
        "",
        "Campos que não viraram tabela",
        "-" * 62,
        f"  TP_CLASSIFICACAO: preenchido em "
        f"{mil(resumo.classificacao_preenchida)} de {mil(total)} linhas "
        f"({pct(resumo.classificacao_preenchida, total)}), com "
        f"{len(resumo.classificacoes_distintas)} valor(es) distinto(s). "
        f"Tem tabela de apoio (nsp_por_tipo.csv): é classificação da própria "
        f"Anvisa, diferente da CATEGORIA, e as duas não batem.",
        "  DT_CADASTRO_PJ: sem tabela por ano — ver o aviso abaixo.",
        "",]
    if resumo.cnes_curtos:
        linhas += [
            "Atenção: CNES com menos de 7 dígitos",
            "-" * 62,
            f"  {mil(resumo.cnes_curtos)} valor(es) só com dígitos e menos de",
            "  7 deles. Pode ser zero à esquerda perdido na exportação. Eles",
            "  contam como inválidos; se forem muitos, vale conferir antes do",
            "  cruzamento com o CNES.",
            "",]
    if resumo.categorias_desconhecidas:
        linhas += ["Categorias fora da lista de grupos", "-" * 62]
        for categoria, quantos in sorted(
                resumo.categorias_desconhecidas.items()):
            linhas.append(f"  {categoria}: {mil(quantos)}")
        linhas += ["", "  Caíram em “Outros”. Se forem relevantes, acrescente",
                   "  em CATEGORIAS_POR_GRUPO.", ""]
    linhas += [
        "Leitura dos números",
        "-" * 62,
    ]
    for pedaco in AVISO_CADASTRO.split(". "):
        texto = pedaco if pedaco.endswith(".") else pedaco + "."
        linhas.append(f"  {texto}")
    linhas += [
        "",
        "  O arquivo traz nome, razão social e CNPJ. Nenhum sai nas tabelas.",
        "  O nsp_cnes.txt tem só códigos de estabelecimento, para o",
        "  cruzamento com o CNES, e NÃO vai para publicado/.",
        "",
    ]
    return "\n".join(linhas)


# ------------------------------------------------------------ inspeção --

def perfil_dos_repetidos(caminho) -> dict:
    """Por que o mesmo CNES aparece mais de uma vez.

    Lê CNPJ e categoria para comparar, e devolve SÓ contagens — nenhum
    valor sai daqui. Três perguntas:

      cnpj_diferente  — mesmo estabelecimento, empresas diferentes (troca de
                        mantenedora, filial cadastrada à parte)
      mesma_categoria — recadastro do mesmo tipo
      identicas       — a linha inteira repetida (duplicata de verdade)
    """
    linhas_por_cnes = defaultdict(list)
    for linha in le_linhas(caminho):
        codigo = cnes_valido(linha.get(COLUNA_CNES))
        if codigo:
            linhas_por_cnes[codigo].append(linha)

    perfil = {"repetidos": 0, "cnpj_diferente": 0, "mesma_categoria": 0,
              "identicas": 0, "cadastros_repetidos": 0}
    for codigo, grupo in linhas_por_cnes.items():
        if len(grupo) < 2:
            continue
        perfil["repetidos"] += 1
        perfil["cadastros_repetidos"] += len(grupo)
        cnpjs = {limpa(l.get("NU_CNPJ")) for l in grupo}
        if len(cnpjs) > 1:
            perfil["cnpj_diferente"] += 1
        categorias = {limpa(l.get(COLUNA_CATEGORIA)) for l in grupo}
        if len(categorias) == 1:
            perfil["mesma_categoria"] += 1
        assinaturas = {tuple(sorted(l.items())) for l in grupo}
        if len(assinaturas) == 1:
            perfil["identicas"] += 1
    return perfil


def inspeciona(caminho) -> int:
    """Descreve o arquivo. Nenhum nome, CNPJ ou linha individual."""
    arquivo = Path(caminho)
    if not arquivo.is_file():
        print(f"ERRO: não encontrei {arquivo}", file=sys.stderr)
        return 1

    contagens, resumo = processa_linhas(le_linhas(arquivo))
    total = resumo.linhas

    print("=" * 72)
    print(f"{arquivo.name}  —  Núcleos de Segurança do Paciente (Anvisa)")
    print("=" * 72)
    print(f"  linhas: {mil(total)}")
    print()

    def mostra(titulo, contador, limite=None):
        # "valores distintos" E a soma: só o primeiro número já foi lido uma
        # vez como se fosse a contagem de linhas preenchidas.
        print(f"  {titulo} — {len(contador)} valores distintos, "
              f"{mil(sum(contador.values()))} cadastros")
        itens = contador.most_common()
        for valor, quantos in itens[:limite] if limite else itens:
            rotulo = valor if isinstance(valor, str) else " · ".join(valor)
            print(f"      {rotulo[:46]:46s} {mil(quantos):>7s} "
                  f"{pct(quantos, total):>7s}")
        if limite and len(itens) > limite:
            print(f"      ... e mais {len(itens) - limite} valor(es)")
        print()

    mostra("UF", Counter({uf: d["cadastros"]
                          for uf, d in contagens["uf"].items()}))
    mostra("GRUPO DE CATEGORIA",
           Counter({g: d["cadastros"] for g, d in contagens["grupo"].items()}))
    mostra("CATEGORIA",
           Counter({cat: n for (_, cat), n in contagens["categoria"].items()}))

    # Tudo abaixo sai da MESMA passada que gera as tabelas. Antes havia uma
    # segunda leitura do arquivo só para estes dois campos, e dois caminhos
    # de contagem para o mesmo número é como eles passam a divergir sem
    # ninguém ver.
    mostra("TP_CLASSIFICACAO (tabela de apoio: nsp_por_tipo.csv)",
           Counter({tipo: d["cadastros"]
                    for tipo, d in contagens["classificacao"].items()}))
    mostra("SUB_CATEGORIA (fora das saídas)", contagens["subcategoria"],
           limite=20)

    print("  Qualidade dos campos")
    print(f"      UF = 99 (não informada): {mil(resumo.uf_nao_informada)} "
          f"({pct(resumo.uf_nao_informada, total)})")
    sem_cnes = resumo.cnes_ausente + resumo.cnes_invalido
    print(f"      CNES vazio ou inválido:  {mil(sem_cnes)} "
          f"({pct(sem_cnes, total)})")
    print(f"        ausente:  {mil(resumo.cnes_ausente)}")
    print(f"        inválido: {mil(resumo.cnes_invalido)} "
          f"(não tem 7 dígitos)")
    print(f"      CNES distintos válidos:  {mil(resumo.cnes_distintos)}")
    print(f"      CNES repetidos:          {mil(resumo.cnes_repetidos)}")
    if resumo.cnes_curtos:
        print(f"        com menos de 7 dígitos: {mil(resumo.cnes_curtos)} "
              f"(zero à esquerda perdido?)")
    print()

    print(f"  cadastros (linhas):        {mil(resumo.cadastros)}")
    print(f"  estabelecimentos (CNES):   {mil(resumo.estabelecimentos)}")
    print()

    perfil = perfil_dos_repetidos(arquivo)
    if perfil["repetidos"]:
        print("  Por que o CNES se repete (só contagens)")
        print(f"      códigos repetidos:        "
              f"{mil(perfil['repetidos'])}")
        print(f"      cadastros envolvidos:     "
              f"{mil(perfil['cadastros_repetidos'])}")
        print(f"      com CNPJ diferente:       "
              f"{mil(perfil['cnpj_diferente'])} "
              f"({pct(perfil['cnpj_diferente'], perfil['repetidos'])})")
        print(f"      com a mesma categoria:    "
              f"{mil(perfil['mesma_categoria'])} "
              f"({pct(perfil['mesma_categoria'], perfil['repetidos'])})")
        print(f"      linhas idênticas:         "
              f"{mil(perfil['identicas'])} "
              f"({pct(perfil['identicas'], perfil['repetidos'])})")
        print()

    anos = sorted(a for a in contagens["ano"] if a != SEM_INFORMACAO)
    if anos:
        print(f"  DT_CADASTRO_PJ: de {anos[0]} a {anos[-1]} "
              f"(formato MM/DD/YYYY no arquivo)")
        sem_data = contagens["ano"].get(SEM_INFORMACAO, 0)
        if sem_data:
            print(f"      sem data: {mil(sem_data)} "
                  f"({pct(sem_data, total)})")
    print()
    print(f"  {AVISO_CADASTRO}")
    return 0


# ---------------------------------------------------------------- main --

def processa(entrada, saida) -> int:
    arquivo = Path(entrada)
    if not arquivo.is_file():
        print(f"ERRO: não encontrei {arquivo}", file=sys.stderr)
        return 1
    print(f"lendo {arquivo.name}...", file=sys.stderr)
    contagens, resumo = processa_linhas(le_linhas(arquivo))
    exporta(contagens, resumo, saida)
    print(texto_do_resumo(resumo))
    print(f"Tabelas gravadas em: {saida}")
    return 0


def main(argumentos=None) -> int:
    ap = argparse.ArgumentParser(
        description="Anvisa - Núcleos de Segurança do Paciente (agregados)")
    ap.add_argument("--inspecionar", metavar="ARQUIVO",
                    help="só descreve o arquivo, sem gravar nada")
    ap.add_argument("--entrada", metavar="ARQUIVO",
                    help="o TA_NUCLEO_SEGURANCA.csv")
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
