"""
Descrições em português de cada campo disponível no parquet, para a aba
"Dicionário de dados". Baseado em docs/cnpj-metadados.pdf.
"""

from __future__ import annotations

DESCRICOES = {
    # --- Estabelecimentos (arquivo ESTABELE) ---
    "cnpj_basico": "Número base de inscrição no CNPJ (8 primeiros dígitos).",
    "cnpj_ordem": "Número do estabelecimento (9º ao 12º dígito do CNPJ).",
    "cnpj_dv": "Dígito verificador do CNPJ (2 últimos dígitos).",
    "identificador_matriz_filial": "Código matriz/filial: 1 = matriz, 2 = filial.",
    "identificador_matriz_filial_descricao": "Matriz ou filial, já decodificado.",
    "nome_fantasia": "Nome fantasia do estabelecimento.",
    "situacao_cadastral": "Código da situação cadastral (01 nula, 02 ativa, 03 suspensa, 04 inapta, 08 baixada).",
    "situacao_cadastral_descricao": "Situação cadastral, já decodificada.",
    "data_situacao_cadastral": "Data do evento da situação cadastral.",
    "motivo_situacao_cadastral": "Código do motivo da situação cadastral.",
    "motivo_situacao_cadastral_descricao": "Motivo da situação cadastral, por extenso.",
    "nome_cidade_exterior": "Nome da cidade no exterior, quando aplicável.",
    "pais": "Código do país (tabela de domínio Países).",
    "pais_descricao": "Nome do país.",
    "data_inicio_atividade": "Data de início da atividade do estabelecimento.",
    "cnae_fiscal_principal": "Código da atividade econômica principal (CNAE).",
    "cnae_fiscal_principal_descricao": "Nome da atividade econômica principal.",
    "cnae_fiscal_secundaria": "Lista de CNAEs secundários, separados por vírgula.",
    "tipo_logradouro": "Tipo do logradouro (rua, avenida, etc.).",
    "logradouro": "Nome do logradouro do estabelecimento.",
    "numero": "Número do endereço ('S/N' quando não informado).",
    "complemento": "Complemento do endereço.",
    "bairro": "Bairro do estabelecimento.",
    "cep": "CEP do estabelecimento.",
    "uf": "Sigla da unidade da federação.",
    "municipio": "Código do município na tabela da Receita (NÃO é o código do IBGE).",
    "municipio_descricao": "Nome do município.",
    "ddd_1": "DDD do telefone 1.",
    "telefone_1": "Número do telefone 1.",
    "ddd_2": "DDD do telefone 2.",
    "telefone_2": "Número do telefone 2.",
    "ddd_fax": "DDD do fax.",
    "fax": "Número do fax.",
    "correio_eletronico": "E-mail do contribuinte.",
    "situacao_especial": "Situação especial da empresa, quando houver.",
    "data_situacao_especial": "Data de entrada na situação especial.",

    # --- Empresas (arquivo EMPRECSV) ---
    "razao_social": "Nome empresarial da pessoa jurídica.",
    "natureza_juridica": "Código da natureza jurídica.",
    "natureza_juridica_descricao": "Natureza jurídica por extenso.",
    "qualificacao_responsavel": "Código da qualificação da pessoa física responsável.",
    "qualificacao_responsavel_descricao": "Qualificação do responsável por extenso.",
    "capital_social": "Capital social declarado da empresa, em reais.",
    "porte_empresa": "Código do porte (00 não informado, 01 micro, 03 pequeno porte, 05 demais).",
    "porte_empresa_descricao": "Porte da empresa, já decodificado.",
    "ente_federativo_responsavel": "Ente federativo responsável (só para naturezas jurídicas 1XXX).",

    # --- Simples / MEI (arquivo SIMPLES) ---
    "opcao_simples": "Indicador de opção pelo Simples Nacional (S, N ou vazio).",
    "opcao_simples_descricao": "Opção pelo Simples, já decodificada.",
    "data_opcao_simples": "Data de opção pelo Simples Nacional.",
    "data_exclusao_simples": "Data de exclusão do Simples Nacional.",
    "opcao_mei": "Indicador de opção pelo MEI (S, N ou vazio).",
    "opcao_mei_descricao": "Opção pelo MEI, já decodificada.",
    "data_opcao_mei": "Data de opção pelo MEI.",
    "data_exclusao_mei": "Data de exclusão do MEI.",

    # --- Derivadas por este projeto ---
    "competencia": "Competência (AAAA-MM) do conjunto de arquivos da Receita.",
    "cnpj_completo": "CNPJ de 14 dígitos, montado a partir de básico + ordem + DV.",
    "tipo_vinculo_cnae": "Como o estabelecimento se liga ao CNAE 8650-0/01: PRINCIPAL ou SECUNDARIO.",
    "regiao": "Região do país, derivada da UF.",
    "ano_inicio_atividade": "Ano de início da atividade, extraído da data.",
    "empresa_id": (
        "Identificador sequencial da empresa, só dentro desta competência. "
        "Substitui o cnpj_basico no arquivo publicado: serve para contar "
        "empresas distintas sem expor o CNPJ, e não é reversível."
    ),
}

# Grupos para organizar a exibição do dicionário
ORIGEM_CAMPO = {
    "Estabelecimentos (Receita)": [
        "cnpj_basico", "cnpj_ordem", "cnpj_dv", "identificador_matriz_filial",
        "identificador_matriz_filial_descricao", "nome_fantasia",
        "situacao_cadastral", "situacao_cadastral_descricao",
        "data_situacao_cadastral", "motivo_situacao_cadastral",
        "motivo_situacao_cadastral_descricao", "nome_cidade_exterior",
        "pais", "pais_descricao", "data_inicio_atividade",
        "cnae_fiscal_principal", "cnae_fiscal_principal_descricao",
        "cnae_fiscal_secundaria", "tipo_logradouro", "logradouro", "numero",
        "complemento", "bairro", "cep", "uf", "municipio",
        "municipio_descricao", "ddd_1", "telefone_1", "ddd_2", "telefone_2",
        "ddd_fax", "fax", "correio_eletronico", "situacao_especial",
        "data_situacao_especial",
    ],
    "Empresas (Receita)": [
        "razao_social", "natureza_juridica", "natureza_juridica_descricao",
        "qualificacao_responsavel", "qualificacao_responsavel_descricao",
        "capital_social", "porte_empresa", "porte_empresa_descricao",
        "ente_federativo_responsavel",
    ],
    "Simples / MEI (Receita)": [
        "opcao_simples", "opcao_simples_descricao", "data_opcao_simples",
        "data_exclusao_simples", "opcao_mei", "opcao_mei_descricao",
        "data_opcao_mei", "data_exclusao_mei",
    ],
    "Derivado neste projeto": [
        "competencia", "cnpj_completo", "tipo_vinculo_cnae", "regiao",
        "ano_inicio_atividade", "empresa_id",
    ],
}


def origem_do_campo(campo: str) -> str:
    for origem, campos in ORIGEM_CAMPO.items():
        if campo in campos:
            return origem
    return "Outro"
