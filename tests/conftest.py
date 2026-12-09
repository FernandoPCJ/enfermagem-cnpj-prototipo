"""
Infraestrutura dos testes: gera zips falsos minúsculos no mesmo formato dos
arquivos da Receita (sem cabeçalho, separador ";", aspas, latin-1).
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from protecao import (  # noqa: E402
    RAIZ_PROJETO,
    compara_retratos,
    mensagem_de_falha,
    tira_retrato,
    tira_retrato_da_zona,
)


# --------------------------------------------------------------------------
# Proteção da árvore do projeto (ver tests/protecao.py)
# --------------------------------------------------------------------------


@pytest.fixture(scope="session")
def retrato_inicial() -> dict:
    """Retratos de referência, tirados antes do primeiro teste.

    Dois: um da ZONA_DE_RISCO, conferido depois de cada teste, e um das
    pastas protegidas inteiras, conferido uma única vez no fim da sessão.
    Ver tests/protecao.py para o motivo da divisão (a varredura completa
    custava ~150 ms por teste depois do TAB_CNES).

    Guardados dentro de um dicionário para poder ser atualizados: depois de
    acusar uma violação, a referência passa a ser o estado novo, senão todos
    os testes seguintes acusariam a mesma mudança e o culpado se perderia
    numa cascata de centenas de erros iguais.
    """
    estado = {
        "zona": tira_retrato_da_zona(RAIZ_PROJETO),
        "completo": tira_retrato(RAIZ_PROJETO),
    }

    yield estado

    # conferência final: cobre o que ficou fora da zona de risco
    mudancas = compara_retratos(estado["completo"], tira_retrato(RAIZ_PROJETO))
    if mudancas:
        raise AssertionError(mensagem_de_falha(mudancas, no_fim_da_sessao=True))


@pytest.fixture(autouse=True)
def arvore_do_projeto_intacta(retrato_inicial, tmp_path, monkeypatch):
    """Roda todo teste fora do projeto e falha se a zona de risco mudar.

    Camada 1 (prevenção): o diretório de trabalho de cada teste é um tmp_path
    próprio, então qualquer caminho relativo que escape de um default — e há
    vários: `publicado`, `dados/processados`, `dados/geo` — cai no
    descartável em vez de na árvore do projeto.

    Camada 2 (detecção): se mesmo assim algo mudar na zona de risco, o teste
    que mudou falha, com o arquivo e os tamanhos na mensagem. O resto das
    pastas protegidas é conferido no fim da sessão.
    """
    trabalho = tmp_path / "cwd"
    trabalho.mkdir(exist_ok=True)
    monkeypatch.chdir(trabalho)

    yield

    agora = tira_retrato_da_zona(RAIZ_PROJETO)
    mudancas = compara_retratos(retrato_inicial["zona"], agora)
    if mudancas:
        # rebaselina os dois, para o culpado ser acusado uma vez só
        retrato_inicial["zona"] = agora
        retrato_inicial["completo"] = tira_retrato(RAIZ_PROJETO)
        pytest.fail(mensagem_de_falha(mudancas), pytrace=False)


def escreve_zip(destino: Path, nome_interno: str, linhas: list[list[str]]) -> Path:
    """Grava um zip com um único CSV no formato da Receita.

    Todos os campos saem entre aspas, como nos arquivos reais, e o texto é
    codificado em latin-1 para que os acentos sejam exercitados de verdade.
    """
    corpo = "\n".join(
        ";".join(f'"{campo}"' for campo in linha) for linha in linhas
    ) + "\n"
    destino.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(nome_interno, corpo.encode("latin-1"))
    return destino


def linha_estabelecimento(**campos) -> list[str]:
    """Linha de Estabelecimentos com 30 colunas, preenchendo o que foi passado."""
    from cnpj_layout import COLUNAS_ESTABELECIMENTOS

    padrao = {
        "cnpj_basico": "00000001",
        "cnpj_ordem": "0001",
        "cnpj_dv": "01",
        "identificador_matriz_filial": "1",
        "nome_fantasia": "",
        "situacao_cadastral": "02",
        "data_situacao_cadastral": "20200101",
        "motivo_situacao_cadastral": "00",
        "nome_cidade_exterior": "",
        "pais": "",
        "data_inicio_atividade": "20150310",
        "cnae_fiscal_principal": "8650001",
        "cnae_fiscal_secundaria": "",
        "tipo_logradouro": "RUA",
        "logradouro": "DAS FLORES",
        "numero": "100",
        "complemento": "",
        "bairro": "CENTRO",
        "cep": "60000000",
        "uf": "CE",
        "municipio": "1389",
        "ddd_1": "",
        "telefone_1": "",
        "ddd_2": "",
        "telefone_2": "",
        "ddd_fax": "",
        "fax": "",
        "correio_eletronico": "",
        "situacao_especial": "",
        "data_situacao_especial": "",
    }
    padrao.update(campos)
    return [padrao[coluna] for coluna in COLUNAS_ESTABELECIMENTOS]


def linha_empresa(**campos) -> list[str]:
    from cnpj_layout import COLUNAS_EMPRESAS

    padrao = {
        "cnpj_basico": "00000001",
        "razao_social": "CLÍNICA SÃO JOSÉ LTDA",
        "natureza_juridica": "2062",
        "qualificacao_responsavel": "49",
        "capital_social": "1000,00",
        "porte_empresa": "01",
        "ente_federativo_responsavel": "",
    }
    padrao.update(campos)
    return [padrao[coluna] for coluna in COLUNAS_EMPRESAS]


def linha_simples(**campos) -> list[str]:
    from cnpj_layout import COLUNAS_SIMPLES

    padrao = {
        "cnpj_basico": "00000001",
        "opcao_simples": "S",
        "data_opcao_simples": "20160101",
        "data_exclusao_simples": "00000000",
        "opcao_mei": "N",
        "data_opcao_mei": "0",
        "data_exclusao_mei": "",
    }
    padrao.update(campos)
    return [padrao[coluna] for coluna in COLUNAS_SIMPLES]


@pytest.fixture
def arquivos_cofen(tmp_path: Path):
    """Dois JSON do COFEN no formato real (reexportado de test_cofen)."""
    from test_cofen import arquivos_cofen as _fabrica  # noqa: F401
    # a fixture de test_cofen depende só de tmp_path; reaproveita a função
    return _fabrica.__wrapped__(tmp_path)


@pytest.fixture
def origem(tmp_path: Path) -> Path:
    """Pasta com um conjunto completo de zips falsos.

    Conteúdo pensado para exercitar os casos de borda:
      00000001  CNAE principal 8650001, Simples S, acentos na razão social
      00000002  CNAE principal outro, 8650001 no MEIO dos secundários
      00000003  CNAE principal 8650002 (parecido) e secundário 86500010
                -> NÃO deve entrar
      00000004  8650001 como primeiro item dos secundários, filial, baixada,
                sem linha em Empresas nem no Simples (testa o left join)
    """
    pasta = tmp_path / "brutos"

    escreve_zip(
        pasta / "Estabelecimentos0.zip",
        "K3241.K03200Y0.D60808.ESTABELE",
        [
            linha_estabelecimento(
                cnpj_basico="00000001",
                cnae_fiscal_principal="8650001",
                cnae_fiscal_secundaria="8630504,8640202",
                uf="CE",
                municipio="1389",
                nome_fantasia="ENFERMAGEM AÇÃO",
            ),
            linha_estabelecimento(
                cnpj_basico="00000002",
                cnae_fiscal_principal="8630501",
                cnae_fiscal_secundaria="8640202,8650001,8630504",
                situacao_cadastral="04",
                uf="SP",
                municipio="7107",
                data_inicio_atividade="20010715",
            ),
            linha_estabelecimento(
                cnpj_basico="00000003",
                cnae_fiscal_principal="8650002",
                cnae_fiscal_secundaria="86500010,8650003",
                uf="RS",
            ),
            linha_estabelecimento(
                cnpj_basico="00000004",
                cnpj_ordem="0002",
                identificador_matriz_filial="2",
                cnae_fiscal_principal="8712300",
                cnae_fiscal_secundaria="8650001,8690999",
                situacao_cadastral="08",
                data_inicio_atividade="0",
                uf="PA",
                municipio="0427",
            ),
        ],
    )

    escreve_zip(
        pasta / "Empresas0.zip",
        "K3241.K03200Y0.D60808.EMPRECSV",
        [
            linha_empresa(cnpj_basico="00000001",
                          razao_social="CLÍNICA SÃO JOSÉ LTDA",
                          capital_social="1000,00",
                          porte_empresa="01"),
            linha_empresa(cnpj_basico="00000002",
                          razao_social="ASSOCIAÇÃO ANÁLISE E CUIDADO",
                          capital_social="1234567,89",
                          porte_empresa="05",
                          natureza_juridica="3999"),
            # 00000003 existe em Empresas mas não é de enfermagem: não deve
            # aparecer no resultado final.
            linha_empresa(cnpj_basico="00000003", razao_social="OUTRA EMPRESA"),
            # 00000004 de propósito ausente, para testar o left join.
        ],
    )

    escreve_zip(
        pasta / "Simples.zip",
        "F.K03200$W.SIMPLES.CSV.D60808",
        [
            linha_simples(cnpj_basico="00000001", opcao_simples="S", opcao_mei="N"),
            linha_simples(cnpj_basico="00000002", opcao_simples="N", opcao_mei="N",
                          data_opcao_simples="00000000"),
            # 00000004 ausente também aqui.
        ],
    )

    escreve_zip(pasta / "Cnaes.zip", "F.K03200$Z.D60808.CNAECSV", [
        ["8650001", "Atividades de enfermagem"],
        ["8650002", "Atividades de profissionais da nutrição"],
        ["8630501", "Atividade médica ambulatorial"],
        ["8712300", "Atividades de assistência a idosos"],
    ])
    escreve_zip(pasta / "Municipios.zip", "F.K03200$Z.D60808.MUNICCSV", [
        ["1389", "FORTALEZA"],
        ["7107", "SÃO PAULO"],
        ["0427", "BELÉM"],
    ])
    escreve_zip(pasta / "Naturezas.zip", "F.K03200$Z.D60808.NATJUCSV", [
        ["2062", "Sociedade Empresária Limitada"],
        ["3999", "Associação Privada"],
    ])
    escreve_zip(pasta / "Motivos.zip", "F.K03200$Z.D60808.MOTICSV", [
        ["00", "SEM MOTIVO"],
        ["01", "EXTINCAO POR ENCERRAMENTO LIQUIDACAO VOLUNTARIA"],
    ])
    escreve_zip(pasta / "Paises.zip", "F.K03200$Z.D60808.PAISCSV", [
        ["105", "BRASIL"],
        ["639", "PARAGUAI"],
    ])
    escreve_zip(pasta / "Qualificacoes.zip", "F.K03200$Z.D60808.QUALSCSV", [
        ["49", "Sócio-Administrador"],
    ])

    return pasta
