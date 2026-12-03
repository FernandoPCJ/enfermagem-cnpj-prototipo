"""Garantias sobre o dicionário de dados exibido no app."""

from cnpj_dicionario import DESCRICOES, ORIGEM_CAMPO, origem_do_campo
from cnpj_layout import (
    CAMPOS_SENSIVEIS,
    COLUNAS_EMPRESAS,
    COLUNAS_ESTABELECIMENTOS,
    COLUNAS_SIMPLES,
)


def test_todo_campo_de_origem_tem_descricao():
    for coluna in COLUNAS_ESTABELECIMENTOS + COLUNAS_EMPRESAS + COLUNAS_SIMPLES:
        assert coluna in DESCRICOES, coluna


def test_descricoes_sao_em_portugues_e_nao_vazias():
    for campo, texto in DESCRICOES.items():
        assert texto.strip(), campo
        assert texto[0].isupper() or texto[0].isdigit(), campo


def test_todo_campo_descrito_tem_uma_origem():
    for campo in DESCRICOES:
        assert origem_do_campo(campo) != "Outro", campo


def test_campos_pessoais_estao_marcados_como_sensiveis():
    esperados = {
        "razao_social", "nome_fantasia", "logradouro", "numero", "complemento",
        "bairro", "cep", "telefone_1", "telefone_2", "correio_eletronico",
        "cnpj_basico", "cnpj_completo", "fax",
    }
    assert esperados <= CAMPOS_SENSIVEIS


def test_campos_agregaveis_nao_sao_sensiveis():
    # o que o protótipo precisa poder exibir
    for campo in ("uf", "regiao", "municipio_descricao", "situacao_cadastral_descricao",
                  "porte_empresa_descricao", "tipo_vinculo_cnae",
                  "ano_inicio_atividade", "capital_social"):
        assert campo not in CAMPOS_SENSIVEIS, campo


def test_sem_campo_duplicado_entre_origens():
    vistos = []
    for campos in ORIGEM_CAMPO.values():
        vistos.extend(campos)
    assert len(vistos) == len(set(vistos))
