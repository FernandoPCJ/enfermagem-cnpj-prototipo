"""
Layout dos arquivos de Dados Abertos do CNPJ (Receita Federal) e tabelas de
domínio, conferidos contra docs/cnpj-metadados.pdf.

Este módulo não depende de pandas: só constantes e funções puras, para poder
ser importado tanto pelo preparar_dados.py quanto pelo app.py e pelos testes.
"""

from __future__ import annotations

# --------------------------------------------------------------------------
# Layout das colunas (os CSVs da Receita NÃO têm cabeçalho)
# --------------------------------------------------------------------------

COLUNAS_ESTABELECIMENTOS = [
    "cnpj_basico",
    "cnpj_ordem",
    "cnpj_dv",
    "identificador_matriz_filial",
    "nome_fantasia",
    "situacao_cadastral",
    "data_situacao_cadastral",
    "motivo_situacao_cadastral",
    "nome_cidade_exterior",
    "pais",
    "data_inicio_atividade",
    "cnae_fiscal_principal",
    "cnae_fiscal_secundaria",
    "tipo_logradouro",
    "logradouro",
    "numero",
    "complemento",
    "bairro",
    "cep",
    "uf",
    "municipio",
    "ddd_1",
    "telefone_1",
    "ddd_2",
    "telefone_2",
    "ddd_fax",
    "fax",
    "correio_eletronico",
    "situacao_especial",
    "data_situacao_especial",
]

COLUNAS_EMPRESAS = [
    "cnpj_basico",
    "razao_social",
    "natureza_juridica",
    "qualificacao_responsavel",
    "capital_social",
    "porte_empresa",
    "ente_federativo_responsavel",
]

COLUNAS_SIMPLES = [
    "cnpj_basico",
    "opcao_simples",
    "data_opcao_simples",
    "data_exclusao_simples",
    "opcao_mei",
    "data_opcao_mei",
    "data_exclusao_mei",
]

COLUNAS_TABELA_CODIGOS = ["codigo", "descricao"]

# --------------------------------------------------------------------------
# Domínios
# --------------------------------------------------------------------------
# As chaves estão normalizadas (sem zeros à esquerda) porque o PDF oficial é
# inconsistente na grafia da situação cadastral ("01 – NULA" mas "2 – ATIVA"),
# e os arquivos reais vêm com dois dígitos. Ver normaliza_codigo().

DOMINIO_MATRIZ_FILIAL = {
    "1": "MATRIZ",
    "2": "FILIAL",
}

DOMINIO_SITUACAO_CADASTRAL = {
    "1": "NULA",
    "2": "ATIVA",
    "3": "SUSPENSA",
    "4": "INAPTA",
    "8": "BAIXADA",
}

DOMINIO_PORTE_EMPRESA = {
    "0": "NÃO INFORMADO",
    "1": "MICRO EMPRESA",
    "3": "EMPRESA DE PEQUENO PORTE",
    "5": "DEMAIS",
}

DOMINIO_SIM_NAO = {
    "S": "SIM",
    "N": "NÃO",
}

# --------------------------------------------------------------------------
# CNAE de interesse e UF -> região
# --------------------------------------------------------------------------

CNAE_ENFERMAGEM = "8650001"  # 8650-0/01 Atividades de enfermagem

VINCULO_PRINCIPAL = "PRINCIPAL"
VINCULO_SECUNDARIO = "SECUNDARIO"

UF_PARA_REGIAO = {
    # Norte
    "AC": "NORTE", "AP": "NORTE", "AM": "NORTE", "PA": "NORTE",
    "RO": "NORTE", "RR": "NORTE", "TO": "NORTE",
    # Nordeste
    "AL": "NORDESTE", "BA": "NORDESTE", "CE": "NORDESTE", "MA": "NORDESTE",
    "PB": "NORDESTE", "PE": "NORDESTE", "PI": "NORDESTE", "RN": "NORDESTE",
    "SE": "NORDESTE",
    # Centro-Oeste
    "DF": "CENTRO-OESTE", "GO": "CENTRO-OESTE", "MT": "CENTRO-OESTE",
    "MS": "CENTRO-OESTE",
    # Sudeste
    "ES": "SUDESTE", "MG": "SUDESTE", "RJ": "SUDESTE", "SP": "SUDESTE",
    # Sul
    "PR": "SUL", "RS": "SUL", "SC": "SUL",
    # Estabelecimentos no exterior usam UF "EX" / "FR" nos arquivos da Receita
    "EX": "EXTERIOR", "FR": "EXTERIOR",
}

ORDEM_REGIOES = ["NORTE", "NORDESTE", "CENTRO-OESTE", "SUDESTE", "SUL", "EXTERIOR"]

# --------------------------------------------------------------------------
# Datas inválidas usadas pela Receita para representar nulo
# --------------------------------------------------------------------------

DATAS_NULAS = {"", "0", "00000000", "0000-00-00", "99999999"}

# --------------------------------------------------------------------------
# Campos sensíveis: nunca exibir exemplo real no dicionário de dados
# --------------------------------------------------------------------------

CAMPOS_SENSIVEIS = {
    "cnpj_basico",
    "cnpj_ordem",
    "cnpj_dv",
    "cnpj_completo",
    "razao_social",
    "nome_fantasia",
    "tipo_logradouro",
    "logradouro",
    "numero",
    "complemento",
    "bairro",
    "cep",
    "ddd_1",
    "telefone_1",
    "ddd_2",
    "telefone_2",
    "ddd_fax",
    "fax",
    "correio_eletronico",
    "nome_cidade_exterior",
}

TEXTO_OCULTO = "(dado sensível – oculto)"

# --------------------------------------------------------------------------
# Funções puras
# --------------------------------------------------------------------------


def normaliza_codigo(valor) -> str:
    """Normaliza um código de domínio para comparação.

    Remove espaços e zeros à esquerda ("02" -> "2", "0" -> "0"), para que o
    mesmo mapa funcione tanto com a grafia do PDF quanto com a dos arquivos.
    """
    if valor is None or valor != valor:  # None ou NaN
        return ""
    texto = str(valor).strip()
    if not texto:
        return ""
    if texto.lstrip("0") == "":
        return "0"
    return texto.lstrip("0")


def decodifica(valor, dominio: dict, padrao: str = "NÃO INFORMADO") -> str:
    """Traduz um código para a descrição do domínio."""
    chave = normaliza_codigo(valor)
    if chave == "":
        return padrao
    return dominio.get(chave, padrao)


def lista_cnaes_secundarios(valor) -> list[str]:
    """Quebra a lista de CNAEs secundários (separada por vírgula) em itens."""
    if valor is None or valor != valor:  # None ou NaN
        return []
    texto = str(valor).strip()
    if not texto:
        return []
    return [item.strip() for item in texto.split(",") if item.strip()]


def tem_cnae_secundario(valor, cnae: str = CNAE_ENFERMAGEM) -> bool:
    """True se `cnae` aparece como item da lista de secundários.

    Comparação item a item: "8650002" ou "86500010" NÃO contam, ainda que
    contenham o texto "8650001" como substring.
    """
    return cnae in lista_cnaes_secundarios(valor)


def classifica_vinculo_cnae(cnae_principal, cnae_secundaria,
                            cnae: str = CNAE_ENFERMAGEM) -> str | None:
    """Classifica o vínculo do estabelecimento com o CNAE de interesse.

    Retorna VINCULO_PRINCIPAL, VINCULO_SECUNDARIO ou None (não é do CNAE).
    """
    if cnae_principal is not None and str(cnae_principal).strip() == cnae:
        return VINCULO_PRINCIPAL
    if tem_cnae_secundario(cnae_secundaria, cnae):
        return VINCULO_SECUNDARIO
    return None


def regiao_da_uf(uf) -> str:
    if uf is None or uf != uf:
        return "NÃO INFORMADO"
    return UF_PARA_REGIAO.get(str(uf).strip().upper(), "NÃO INFORMADO")


def monta_cnpj_completo(basico, ordem, dv) -> str:
    """CNPJ de 14 dígitos a partir das três partes."""
    b = str(basico or "").strip().zfill(8)
    o = str(ordem or "").strip().zfill(4)
    d = str(dv or "").strip().zfill(2)
    return f"{b}{o}{d}"


# --------------------------------------------------------------------------
# Rótulos de opção pelo Simples / MEI
# --------------------------------------------------------------------------
# Quem não aparece no arquivo Simples (ou aparece com a opção em branco) não é
# "OUTROS": é quem não tem registro naquele arquivo. O rótulo abaixo diz isso.

ROTULO_SEM_REGISTRO_SIMPLES = "SEM REGISTRO NO SIMPLES"

ORDEM_OPCAO = ["SIM", "NÃO", ROTULO_SEM_REGISTRO_SIMPLES]


def rotulo_opcao(valor) -> str:
    """Normaliza opcao_simples / opcao_mei para exibição.

    Aceita o código cru da Receita ("S", "N", vazio), o rótulo novo e também
    o "OUTROS" que as primeiras versões do pipeline gravavam — assim um
    parquet antigo continua sendo lido sem precisar reprocessar.
    """
    if valor is None or valor != valor:  # None ou NaN
        return ROTULO_SEM_REGISTRO_SIMPLES
    texto = str(valor).strip().upper()
    if texto in {"S", "SIM"}:
        return "SIM"
    if texto in {"N", "NAO", "NÃO"}:
        return "NÃO"
    return ROTULO_SEM_REGISTRO_SIMPLES


# --------------------------------------------------------------------------
# Natureza jurídica de interesse para a análise de concentração
# --------------------------------------------------------------------------
# Conferido contra a tabela Naturezas da própria competência: o código da
# Sociedade em Conta de Participação é 2127 (não 2240).

NATUREZA_SCP = "2127"
DESCRICAO_SCP = "Sociedade em Conta de Participação"


def e_scp(codigo=None, descricao=None) -> bool:
    """True se a natureza jurídica é Sociedade em Conta de Participação.

    Confere o código e, como rede de segurança (caso a tabela de domínio não
    tenha sido carregada), também a descrição.
    """
    if codigo is not None and codigo == codigo and normaliza_codigo(codigo) == NATUREZA_SCP:
        return True
    if descricao is not None and descricao == descricao:
        return "conta de participa" in str(descricao).strip().lower()
    return False


# --------------------------------------------------------------------------
# Competência: ano e mês
# --------------------------------------------------------------------------

NOME_DO_MES = {
    1: "janeiro", 2: "fevereiro", 3: "março", 4: "abril", 5: "maio",
    6: "junho", 7: "julho", 8: "agosto", 9: "setembro", 10: "outubro",
    11: "novembro", 12: "dezembro",
}


def ano_mes_da_competencia(competencia: str) -> tuple[int, int]:
    """"2026-08" -> (2026, 8). Levanta ValueError se o formato não bater."""
    texto = str(competencia).strip()
    partes = texto.split("-")
    if len(partes) != 2 or len(partes[0]) != 4 or len(partes[1]) != 2:
        raise ValueError(f"competência fora do formato AAAA-MM: {competencia!r}")
    ano, mes = int(partes[0]), int(partes[1])
    if not 1 <= mes <= 12:
        raise ValueError(f"mês inválido na competência: {competencia!r}")
    return ano, mes


def rotulo_ano_parcial(competencia: str) -> str:
    """Legenda do ano incompleto, derivada da competência (nada fixo)."""
    ano, mes = ano_mes_da_competencia(competencia)
    return f"{ano} parcial, até a competência {competencia} ({NOME_DO_MES[mes]})"


# --------------------------------------------------------------------------
# UF -> código do IBGE (para a malha territorial do IBGE)
# --------------------------------------------------------------------------
# A malha do IBGE identifica a UF pelo código de 2 dígitos em
# properties.codarea; os arquivos da Receita só traem a sigla.

UF_PARA_CODIGO_IBGE = {
    "RO": "11", "AC": "12", "AM": "13", "RR": "14", "PA": "15",
    "AP": "16", "TO": "17",
    "MA": "21", "PI": "22", "CE": "23", "RN": "24", "PB": "25",
    "PE": "26", "AL": "27", "SE": "28", "BA": "29",
    "MG": "31", "ES": "32", "RJ": "33", "SP": "35",
    "PR": "41", "SC": "42", "RS": "43",
    "MS": "50", "MT": "51", "GO": "52", "DF": "53",
}


def codigo_ibge_da_uf(uf) -> str | None:
    """Código IBGE de 2 dígitos da UF, ou None se não for uma das 27."""
    if uf is None or uf != uf:
        return None
    return UF_PARA_CODIGO_IBGE.get(str(uf).strip().upper())


# Propriedades de geojson que este protótipo sabe usar, em ordem de preferência
CHAVES_GEOJSON = ("codarea", "sigla")


def detecta_chave_geojson(geojson) -> str | None:
    """Descobre por qual propriedade o geojson identifica cada UF.

    Devolve "codarea" (malha do IBGE), "sigla" (geojsons que trazem a sigla)
    ou None se não reconhecer o formato.
    """
    if not isinstance(geojson, dict):
        return None
    features = geojson.get("features") or []
    if not features:
        return None
    propriedades = features[0].get("properties") or {}
    for chave in CHAVES_GEOJSON:
        if chave in propriedades:
            return chave
    return None
