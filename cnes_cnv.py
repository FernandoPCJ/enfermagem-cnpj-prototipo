"""
Leitor de arquivos .cnv (tabelas de domínio do TabWin / DATASUS).

Formato
-------
Texto puro, latin-1, com uma linha de cabeçalho com o número de categorias e
depois uma linha por categoria:

      29
     1 ADMINISTRACAO PUBLICA                      1000-1999
     2 ENTIDADES EMPRESARIAIS                     2000-2999
     3 Enfermeiro                                 223505
     4 Varios                                     0101,0102,0205

Três campos: ordem, descrição e lista de códigos. A descrição tem espaços
dentro, então o corte é feito por **dois ou mais espaços** — tentar cortar no
último espaço simples erra em descrição que termina em número ("SUS 1").
Linha que não encaixar é devolvida em `nao_parseadas` em vez de ser
descartada em silêncio.

A lista de códigos aceita item simples, faixa (`1000-1999`) e vários
separados por vírgula. Faixa grande não é expandida: fica guardada como
intervalo e a busca cai nela quando o código exato não está no dicionário —
senão uma faixa como `0001-9999` encheria a memória de nada.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# corte por 2+ espaços; o resto é tratado depois
_CORTE = re.compile(r"\s{2,}")
_SO_NUMERO = re.compile(r"^\d+$")
# Formas de cabeçalho vistas no TAB_CNES real: "5598 6", "5 2 L", "38 5 L",
# "N 103 4", "N 45 2 L". O "N" inicial aparece em alguns arquivos; o 2º
# número é a largura do código e a letra final é o alinhamento.
_CABECALHO = re.compile(r"^\s*(?:[A-Za-z]\s+)?(\d+)\s+(\d+)(?:\s+[A-Za-z])?\s*$")
_ITEM_FAIXA = re.compile(r"^([0-9A-Za-z]+)\s*-\s*([0-9A-Za-z]+)$")

# Faixas (1000-1999) nunca são expandidas para dentro do dicionário: ficam
# guardadas como intervalo e só são consultadas quando o código exato falha.
# Isso não é economia de memória, é correção — o NATJUR real traz a linha de
# GRUPO "1. Administracao Publica  1000-1999" antes da linha específica
# "124-4 Municipio  1244". Expandindo a faixa, o grupo tomava o lugar do
# específico e NAT_JUR 1244 era decodificado como "Administracao Publica".

ORIGEM_OFICIAL = "oficial (TAB_CNES)"
ORIGEM_PALPITE = "palpite — confira"


@dataclass
class TabelaCnv:
    """Um .cnv lido: código -> rótulo, mais as faixas não expandidas."""

    nome: str
    rotulos: dict[str, str] = field(default_factory=dict)
    faixas: list[tuple[str, str, str]] = field(default_factory=list)
    categorias_declaradas: int | None = None
    largura_do_codigo: int | None = None
    nao_parseadas: list[str] = field(default_factory=list)
    fontes: list[str] = field(default_factory=list)
    # código -> nome do arquivo de onde o rótulo veio. Com duas fontes
    # fundidas (VINCULO.dbf + Vinculo.cnv, CBO_02.dbf + CBO.dbf) não basta
    # dizer que a tabela é oficial: é preciso dizer qual arquivo respondeu.
    origem_do_codigo: dict[str, str] = field(default_factory=dict)
    origem: str = ORIGEM_OFICIAL

    def __len__(self) -> int:
        return len(self.rotulos)

    def busca_com_origem(self, codigo) -> tuple[str | None, str | None]:
        """(rótulo, arquivo de origem). Origem None quando não achou."""
        rotulo = self.busca(codigo)
        if rotulo is None:
            return None, None
        chave = normaliza_codigo(codigo)
        origem = self.origem_do_codigo.get(chave)
        if origem is None:
            for variante in (chave.lstrip("0"), chave.zfill(6), chave.zfill(4)):
                if variante in self.origem_do_codigo:
                    origem = self.origem_do_codigo[variante]
                    break
        return rotulo, origem or self.nome

    def busca(self, codigo) -> str | None:
        """Rótulo do código, ou None. Tenta exato, depois as faixas."""
        chave = normaliza_codigo(codigo)
        if not chave:
            return None
        direto = self.rotulos.get(chave)
        if direto is not None:
            return direto
        for inicio, fim, rotulo in self.faixas:
            if _dentro_da_faixa(chave, inicio, fim):
                return rotulo
        # o DBF às vezes perde zero à esquerda; tenta com e sem
        for variante in (chave.lstrip("0"), chave.zfill(6), chave.zfill(4)):
            if variante and variante != chave and variante in self.rotulos:
                return self.rotulos[variante]
        return None


def normaliza_codigo(valor) -> str:
    if valor is None or valor != valor:
        return ""
    return str(valor).strip().upper()


def _dentro_da_faixa(codigo: str, inicio: str, fim: str) -> bool:
    """O código está no intervalo?

    Faixa numérica só casa com código numérico. Sem essa regra, a comparação
    textual dava falso positivo grosseiro: a faixa 000001-009999 da tabela de
    municípios "cobria" os códigos de letra M, E e D, porque
    "000001" <= "00000M" <= "009999" é verdade em ordem alfabética.
    """
    faixa_numerica = bool(_SO_NUMERO.match(inicio) and _SO_NUMERO.match(fim))
    if faixa_numerica:
        if not _SO_NUMERO.match(codigo):
            return False
        return int(inicio) <= int(codigo) <= int(fim)
    largura = max(len(inicio), len(fim), len(codigo))
    return inicio.zfill(largura) <= codigo.zfill(largura) <= fim.zfill(largura)


def expande_lista_de_codigos(texto: str) -> tuple[list[str], list[tuple[str, str]]]:
    """"1000-1999,2501" -> (["2501"], [("1000", "1999")]).

    Devolve (códigos exatos, faixas). Faixa alguma é expandida: ver o
    comentário em LIMITE_DE_EXPANSAO acima.
    """
    exatos: list[str] = []
    faixas: list[tuple[str, str]] = []
    for item in str(texto).split(","):
        bruto = item.strip().upper()
        if not bruto:
            continue
        faixa = _ITEM_FAIXA.match(bruto)
        if faixa:
            faixas.append((faixa.group(1), faixa.group(2)))
        else:
            exatos.append(bruto)
    return exatos, faixas


def le_cnv(caminho, encoding: str = "latin-1", nome: str | None = None) -> TabelaCnv:
    """Lê um .cnv e devolve a tabela de domínio."""
    caminho = Path(caminho)
    tabela = TabelaCnv(nome=nome or caminho.stem.upper())
    texto = caminho.read_text(encoding=encoding, errors="replace")
    return _monta(texto, tabela)


def le_cnv_de_texto(texto: str, nome: str = "TESTE") -> TabelaCnv:
    """Mesma coisa, a partir de texto já em memória (usado nos testes)."""
    return _monta(texto, TabelaCnv(nome=nome))


def _monta(texto: str, tabela: TabelaCnv) -> TabelaCnv:
    primeira = True
    for linha in texto.splitlines():
        if not linha.strip():
            continue
        if primeira:
            cabecalho = _CABECALHO.match(linha.strip())
            if cabecalho:
                tabela.categorias_declaradas = int(cabecalho.group(1))
                tabela.largura_do_codigo = int(cabecalho.group(2))
                primeira = False
                continue
            if _SO_NUMERO.match(linha.strip()):
                tabela.categorias_declaradas = int(linha.strip())
                primeira = False
                continue
        primeira = False

        partes = _CORTE.split(linha.strip())
        corte_por_espacos_largos = len(partes) >= 2
        if not corte_por_espacos_largos:
            # última tentativa: cabeça "N descrição" e código no fim
            pedacos = linha.strip().rsplit(" ", 1)
            if len(pedacos) != 2:
                tabela.nao_parseadas.append(linha.rstrip())
                continue
            partes = [pedacos[0], pedacos[1]]

        # A lista de códigos pode ter espaços no meio. O br_municip real traz
        #   "000000 IGNORADO OU EXTERIOR    000000,      ,000001-009999,999999"
        # e o corte por 2+ espaços parte a lista em dois, deixando "000000,"
        # preso no fim da descrição. Junta de volta enquanto houver vírgula na
        # emenda.
        while len(partes) > 2 and (partes[-1].lstrip().startswith(",")
                                   or partes[-2].rstrip().endswith(",")):
            partes[-2:] = [partes[-2].strip() + partes[-1].strip()]

        codigos_texto = partes[-1].strip()
        cabeca = " ".join(partes[:-1]).strip()

        # A cabeça começa com o número de ordem, e em vários arquivos reais
        # vem seguida de colunas de hierarquia e até do próprio código
        # repetido: NATJUR traz "01  24  124-4 Municipio" e BR_municip traz
        # "110001 ALTA FLORESTA D'OESTE". Tira-se o número de ordem e até
        # duas colunas puramente numéricas depois dele.
        pedacos = cabeca.split(None, 1)
        descricao = pedacos[1].strip() if len(pedacos) == 2 else cabeca
        for _vez in range(2):
            partido = descricao.split(None, 1)
            if len(partido) == 2 and _SO_NUMERO.match(partido[0]):
                resto = partido[1].strip()
                if resto:
                    descricao = resto
                    continue
            break

        # O campo de código aceita letra: TPGESTAO.CNV usa "D", "E", "M",
        # "Z,S". Mas quando a linha NÃO tinha dois espaços seguidos, o corte
        # foi um palpite, e aí exige-se pelo menos um dígito — senão uma
        # linha torta como "linha torta sem nada" entraria com "nada" de
        # código, que foi o que um teste pegou.
        if not re.fullmatch(r"[0-9A-Za-z,\-]+", codigos_texto or ""):
            tabela.nao_parseadas.append(linha.rstrip())
            continue
        if not corte_por_espacos_largos and not re.search(r"\d", codigos_texto):
            tabela.nao_parseadas.append(linha.rstrip())
            continue

        exatos, faixas = expande_lista_de_codigos(codigos_texto)
        if not exatos and not faixas:
            tabela.nao_parseadas.append(linha.rstrip())
            continue
        for codigo in exatos:
            if codigo not in tabela.rotulos:
                tabela.rotulos[codigo] = descricao
                tabela.origem_do_codigo[codigo] = tabela.nome
        for inicio, fim in faixas:
            tabela.faixas.append((inicio, fim, descricao))
    return tabela


# --------------------------------------------------------------------------
# Tabelas de domínio em .dbf
# --------------------------------------------------------------------------
# O TAB_CNES guarda as tabelas mais importantes em .dbf, não em .cnv:
# CBO.dbf e CBO_02.dbf têm a CBO 2002 de 6 dígitos (os .cnv de ocupação só
# têm a CBO 1994, de 5 dígitos), e VINCULO.dbf tem a hierarquia completa do
# VINCULAC. São tabelas de duas colunas — código e descrição — e o formato
# DBF é simples, então o leitor abaixo é de biblioteca padrão: não obriga a
# instalar dbfread só para ler domínio.

_FIM_DOS_CAMPOS = 0x0D


def le_dbf_dominio(caminho, encoding: str = "latin-1",
                   nome: str | None = None) -> TabelaCnv:
    """Lê um .dbf de duas colunas (código, descrição) como tabela de domínio.

    Usa só a biblioteca padrão. Não serve para DBF grande ou com tipos
    numéricos/data — para o PF em si, o conversor usa dbfread.
    """
    import struct

    caminho = Path(caminho)
    tabela = TabelaCnv(nome=nome or caminho.stem.upper())
    bruto = caminho.read_bytes()
    if len(bruto) < 32:
        tabela.nao_parseadas.append(f"{caminho.name}: arquivo curto demais")
        return tabela

    n_registros, tamanho_cabecalho, tamanho_registro = struct.unpack(
        "<IHH", bruto[4:12])

    campos: list[tuple[str, int]] = []
    posicao = 32
    while posicao < len(bruto) and bruto[posicao] != _FIM_DOS_CAMPOS:
        nome_campo = bruto[posicao:posicao + 11].split(b"\x00")[0].decode(
            encoding, errors="replace").strip()
        largura = bruto[posicao + 16]
        campos.append((nome_campo, largura))
        posicao += 32

    if len(campos) < 2:
        tabela.nao_parseadas.append(
            f"{caminho.name}: esperadas 2+ colunas, achei {len(campos)}")
        return tabela

    for indice in range(n_registros):
        inicio = tamanho_cabecalho + indice * tamanho_registro
        if inicio + tamanho_registro > len(bruto):
            break
        if bruto[inicio:inicio + 1] == b"*":   # registro marcado como apagado
            continue
        valores = []
        deslocamento = inicio + 1
        for _nome_campo, largura in campos[:2]:
            valores.append(bruto[deslocamento:deslocamento + largura].decode(
                encoding, errors="replace").strip())
            deslocamento += largura
        codigo, descricao = valores[0].upper(), valores[1]
        if codigo and descricao and codigo not in tabela.rotulos:
            tabela.rotulos[codigo] = descricao
            tabela.origem_do_codigo[codigo] = tabela.nome
    return tabela


def le_tabela(caminho, **kwargs) -> TabelaCnv:
    """Lê .cnv ou .dbf pela extensão."""
    caminho = Path(caminho)
    if caminho.suffix.lower() == ".dbf":
        return le_dbf_dominio(caminho, **kwargs)
    return le_cnv(caminho, **kwargs)


# --------------------------------------------------------------------------
# Onde cada tabela mora dentro do pacote TAB_CNES
# --------------------------------------------------------------------------
# Não sei os nomes exatos dos .cnv do pacote (não pude abri-lo), então cada
# papel lista candidatos e `acha_cnv` procura por nome; o que não aparecer é
# relatado como ausente.

# Nomes de arquivo COM extensão, em ordem de preferência, conferidos contra o
# TAB_CNES.zip de verdade (777 .cnv + .dbf). A comparação ignora a caixa, que
# no pacote é bem misturada: "Vinculo.cnv", "NATJUR.CNV", "TP_ESTAB.CNV",
# "EsferAdm.CNV", "br_municip_completo.cnv".
#
# Quando um papel lista mais de uma fonte, todas são lidas e fundidas na
# ordem: a primeira ganha, as seguintes só preenchem o que faltou.
CANDIDATOS_CNV = {
    # VINCULO.dbf tem os 58 códigos hierárquicos de 6 dígitos
    # ("08 INTERMEDIADO / 06 COOPERADO / 00 NAO SE APLICA"); Vinculo.cnv tem
    # só 3 categorias de 1 dígito e não serve para decodificar VINCULAC.
    "vinculo": ["VINCULO.dbf", "Vinculo.cnv"],
    "tipo_unidade": ["TP_ESTAB.CNV", "TPUNID.CNV", "TIPOUNID.CNV"],
    # só NATJUR.CNV: NATJURC e NATUREZA são outros domínios e, fundidos,
    # enchiam a tabela com 5.000 códigos que não são natureza jurídica
    "natureza_juridica": ["NATJUR.CNV"],
    # CBO_02.dbf vem com acento; CBO.dbf tem 108 códigos a mais (inclusive
    # 322255 e 223580, que aparecem no PF do CE). Lendo os dois na ordem,
    # fica o acento de um e a cobertura do outro.
    "cbo": ["CBO_02.dbf", "CBO.dbf"],
    "cbo_familia": ["CBO_FAM2.dbf", "CBO_FAM.dbf"],
    # o "completo" tem 5.657 municípios contra 5.598 do outro
    "municipio": ["br_municip_completo.cnv", "BR_municip.cnv"],
    "esfera": ["EsferAdm.CNV"],
    "gestao": ["TPGESTAO.CNV"],
}

# Arquivos de ocupação que NÃO servem para a CBO 2002 do PF: são da CBO 1994,
# com código de 5 dígitos. Usá-los traduziria 322205 errado ou não traduziria.
CNV_DE_CBO_ANTIGA = ("CBO_94.cnv", "TECNICOS.cnv", "MEDICOS.cnv")


def arquivos_cnv(pasta) -> list[Path]:
    """Todos os .cnv de uma pasta, em qualquer caixa, recursivamente."""
    base = Path(pasta)
    if not base.is_dir():
        return []
    achados = [c for c in base.rglob("*") if c.is_file()
               and c.suffix.lower() == ".cnv"]
    return sorted(achados, key=lambda c: c.name.upper())


def arquivos_de_dominio(pasta) -> list[Path]:
    """Todos os .cnv e .dbf de uma pasta, recursivamente."""
    base = Path(pasta)
    if not base.is_dir():
        return []
    achados = [c for c in base.rglob("*") if c.is_file()
               and c.suffix.lower() in (".cnv", ".dbf")]
    return sorted(achados, key=lambda c: c.name.upper())


def fontes_do_papel(pasta, papel: str) -> list[Path]:
    """Arquivos daquele papel presentes na pasta, na ordem de preferência.

    A comparação é pelo nome completo em maiúsculas, então a caixa misturada
    do pacote ("EsferAdm.CNV", "br_municip_completo.cnv") não importa.
    """
    if papel not in CANDIDATOS_CNV:
        raise KeyError(f"papel desconhecido: {papel}")
    por_nome = {c.name.upper(): c for c in arquivos_de_dominio(pasta)}
    achados = []
    for candidato in CANDIDATOS_CNV[papel]:
        caminho = por_nome.get(candidato.upper())
        if caminho is not None:
            achados.append(caminho)
    return achados


def acha_cnv(pasta, papel: str) -> Path | None:
    """Arquivo preferencial daquele papel, ou None."""
    fontes = fontes_do_papel(pasta, papel)
    return fontes[0] if fontes else None


def funde(tabelas: list[TabelaCnv], nome: str) -> TabelaCnv:
    """Funde tabelas na ordem: a primeira ganha, as outras preenchem falhas."""
    resultado = TabelaCnv(nome=nome)
    for tabela in tabelas:
        for codigo, rotulo in tabela.rotulos.items():
            if codigo not in resultado.rotulos:
                resultado.rotulos[codigo] = rotulo
                resultado.origem_do_codigo[codigo] = (
                    tabela.origem_do_codigo.get(codigo, tabela.nome))
        resultado.faixas.extend(tabela.faixas)
        resultado.nao_parseadas.extend(tabela.nao_parseadas)
        if resultado.categorias_declaradas is None:
            resultado.categorias_declaradas = tabela.categorias_declaradas
        if resultado.largura_do_codigo is None:
            resultado.largura_do_codigo = tabela.largura_do_codigo
    resultado.fontes = [t.nome for t in tabelas]
    return resultado


def carrega_tabelas(pasta) -> dict[str, TabelaCnv | None]:
    """Papel -> tabela (fundida, se houver mais de uma fonte) ou None."""
    resultado: dict[str, TabelaCnv | None] = {}
    for papel in CANDIDATOS_CNV:
        fontes = fontes_do_papel(pasta, papel)
        if not fontes:
            resultado[papel] = None
            continue
        lidas = [le_tabela(caminho, nome=caminho.name) for caminho in fontes]
        resultado[papel] = funde(lidas, nome=papel.upper())
    return resultado


# --------------------------------------------------------------------------
# Rótulo com origem declarada
# --------------------------------------------------------------------------


def rotulo_com_origem(codigo, tabela: TabelaCnv | None,
                      palpites: dict[str, str] | None = None) -> tuple[str, str]:
    """(rótulo, origem). Oficial quando a tabela responde; palpite se não.

    A origem anda junto com o rótulo de propósito: um palpite meu não pode
    chegar a um texto de pesquisa parecendo dado oficial.
    """
    if tabela is not None:
        oficial = tabela.busca(codigo)
        if oficial:
            return oficial, ORIGEM_OFICIAL
    if palpites:
        chave = normaliza_codigo(codigo)
        for variante in (chave, chave.lstrip("0") or "0"):
            if variante in palpites:
                return palpites[variante], ORIGEM_PALPITE
    return "(sem rótulo na tabela)", "—"
