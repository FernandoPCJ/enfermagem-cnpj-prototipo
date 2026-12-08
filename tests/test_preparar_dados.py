"""Testes do pipeline de preparação, sobre os zips falsos do conftest."""

from pathlib import Path

import pandas as pd
import pytest

from conftest import escreve_zip, linha_estabelecimento
from cnpj_layout import (
    COLUNAS_ESTABELECIMENTOS,
    VINCULO_PRINCIPAL,
    VINCULO_SECUNDARIO,
)
import preparar_dados as pd_mod


@pytest.fixture
def preparado(origem: Path, tmp_path: Path) -> pd.DataFrame:
    """Roda só as etapas que não dependem de pyarrow."""
    estabelecimentos = pd_mod.carrega_estabelecimentos(origem, chunksize=2)
    cnpjs = set(estabelecimentos["cnpj_basico"])
    empresas = pd_mod.carrega_por_cnpj_basico(
        origem, "Empresas", pd_mod.COLUNAS_EMPRESAS, cnpjs, chunksize=2)
    simples = pd_mod.carrega_por_cnpj_basico(
        origem, "Simples", pd_mod.COLUNAS_SIMPLES, cnpjs, chunksize=2)
    df = estabelecimentos.merge(empresas, on="cnpj_basico", how="left")
    df = df.merge(simples, on="cnpj_basico", how="left")
    df = pd_mod.aplica_descricoes(df, origem)
    return pd_mod.adiciona_derivadas(df, "2026-08")


# --------------------------------------------------------------------------
# Leitura dos zips
# --------------------------------------------------------------------------


class TestLeituraDoZip:
    def test_le_sem_cabecalho_e_com_todas_as_colunas(self, origem: Path):
        pedacos = list(pd_mod.le_csv_do_zip(
            origem / "Estabelecimentos0.zip", COLUNAS_ESTABELECIMENTOS, chunksize=None))
        tabela = pedacos[0]
        assert list(tabela.columns) == COLUNAS_ESTABELECIMENTOS
        assert len(tabela) == 4  # nenhuma linha foi consumida como cabeçalho

    def test_tudo_como_texto_preservando_zeros_a_esquerda(self, origem: Path):
        tabela = next(pd_mod.le_csv_do_zip(
            origem / "Estabelecimentos0.zip", COLUNAS_ESTABELECIMENTOS, chunksize=None))
        assert tabela["cnpj_basico"].iloc[0] == "00000001"
        assert tabela["situacao_cadastral"].iloc[0] == "02"
        assert tabela["municipio"].iloc[3] == "0427"
        # pandas 2 devolve dtype object e pandas 3 devolve StringDtype para
        # dtype=str; o que importa é que os valores sejam texto.
        assert all(isinstance(v, str) for v in tabela["cnpj_basico"])

    def test_campos_vazios_viram_string_vazia(self, origem: Path):
        tabela = next(pd_mod.le_csv_do_zip(
            origem / "Estabelecimentos0.zip", COLUNAS_ESTABELECIMENTOS, chunksize=None))
        assert tabela["complemento"].iloc[0] == ""
        assert tabela["complemento"].notna().all()

    def test_chunksize_pequeno_devolve_varios_pedacos(self, origem: Path):
        pedacos = list(pd_mod.le_csv_do_zip(
            origem / "Estabelecimentos0.zip", COLUNAS_ESTABELECIMENTOS, chunksize=2))
        assert len(pedacos) == 2
        assert sum(len(p) for p in pedacos) == 4

    def test_membro_sem_extensao_csv_e_encontrado(self, origem: Path):
        # Os arquivos da Receita se chamam, por ex., "...D60808.ESTABELE".
        tabela = next(pd_mod.le_csv_do_zip(
            origem / "Simples.zip", pd_mod.COLUNAS_SIMPLES, chunksize=None))
        assert len(tabela) == 2

    def test_acentos_latin1(self, origem: Path):
        tabela = next(pd_mod.le_csv_do_zip(
            origem / "Empresas0.zip", pd_mod.COLUNAS_EMPRESAS, chunksize=None))
        razoes = set(tabela["razao_social"])
        assert "CLÍNICA SÃO JOSÉ LTDA" in razoes
        assert "ASSOCIAÇÃO ANÁLISE E CUIDADO" in razoes

    def test_acentos_nas_tabelas_de_codigo(self, origem: Path):
        tabela = pd_mod.carrega_tabela_codigos(origem, "Municipios")
        assert "SÃO PAULO" in set(tabela["descricao"])
        assert "BELÉM" in set(tabela["descricao"])


# --------------------------------------------------------------------------
# Filtro do CNAE
# --------------------------------------------------------------------------


class TestFiltroCnae:
    def test_mantem_apenas_enfermagem(self, preparado: pd.DataFrame):
        assert sorted(preparado["cnpj_basico"]) == ["00000001", "00000002", "00000004"]

    def test_cnae_parecido_8650002_nao_entra(self, preparado: pd.DataFrame):
        assert "00000003" not in set(preparado["cnpj_basico"])

    def test_tipo_vinculo(self, preparado: pd.DataFrame):
        vinculo = dict(zip(preparado["cnpj_basico"], preparado["tipo_vinculo_cnae"]))
        assert vinculo["00000001"] == VINCULO_PRINCIPAL
        assert vinculo["00000002"] == VINCULO_SECUNDARIO  # 8650001 no meio da lista
        assert vinculo["00000004"] == VINCULO_SECUNDARIO  # 8650001 no começo

    def test_filtro_em_pedacos_nao_perde_linhas(self, origem: Path):
        de_uma_vez = pd_mod.carrega_estabelecimentos(origem, chunksize=1000)
        em_pedacos = pd_mod.carrega_estabelecimentos(origem, chunksize=1)
        assert len(de_uma_vez) == len(em_pedacos) == 3

    def test_chunk_sem_nenhuma_linha_de_enfermagem(self, tmp_path: Path):
        pasta = tmp_path / "vazio"
        escreve_zip(pasta / "Estabelecimentos0.zip", "X.ESTABELE", [
            linha_estabelecimento(cnpj_basico="00000009",
                                  cnae_fiscal_principal="4712100",
                                  cnae_fiscal_secundaria=""),
        ])
        resultado = pd_mod.carrega_estabelecimentos(pasta, chunksize=10)
        assert resultado.empty
        assert "tipo_vinculo_cnae" in resultado.columns


# --------------------------------------------------------------------------
# Joins
# --------------------------------------------------------------------------


class TestJoins:
    def test_traz_dados_de_empresas(self, preparado: pd.DataFrame):
        linha = preparado.set_index("cnpj_basico").loc["00000001"]
        assert linha["razao_social"] == "CLÍNICA SÃO JOSÉ LTDA"
        assert linha["natureza_juridica"] == "2062"

    def test_traz_dados_do_simples(self, preparado: pd.DataFrame):
        linha = preparado.set_index("cnpj_basico").loc["00000001"]
        assert linha["opcao_simples"] == "S"
        assert linha["opcao_simples_descricao"] == "SIM"
        assert linha["opcao_mei_descricao"] == "NÃO"

    def test_left_join_preserva_linha_sem_empresa_nem_simples(self, preparado: pd.DataFrame):
        linha = preparado.set_index("cnpj_basico").loc["00000004"]
        assert pd.isna(linha["razao_social"])
        assert pd.isna(linha["opcao_simples"])
        assert pd.isna(linha["capital_social"])
        # mas os dados do próprio estabelecimento continuam lá
        assert linha["uf"] == "PA"

    def test_nao_multiplica_linhas(self, preparado: pd.DataFrame):
        assert len(preparado) == 3
        assert preparado["cnpj_completo"].is_unique

    def test_empresa_fora_do_recorte_nao_e_carregada(self, origem: Path):
        cnpjs = {"00000001"}
        empresas = pd_mod.carrega_por_cnpj_basico(
            origem, "Empresas", pd_mod.COLUNAS_EMPRESAS, cnpjs, chunksize=2)
        assert set(empresas["cnpj_basico"]) == {"00000001"}

    def test_grupo_de_arquivos_ausente_nao_quebra(self, tmp_path: Path):
        pasta = tmp_path / "so_estab"
        escreve_zip(pasta / "Estabelecimentos0.zip", "X.ESTABELE",
                    [linha_estabelecimento()])
        vazio = pd_mod.carrega_por_cnpj_basico(
            pasta, "Empresas", pd_mod.COLUNAS_EMPRESAS, {"00000001"}, chunksize=10)
        assert vazio.empty
        assert list(vazio.columns) == pd_mod.COLUNAS_EMPRESAS


# --------------------------------------------------------------------------
# Domínios e descrições
# --------------------------------------------------------------------------


class TestDominiosEDescricoes:
    def test_situacao_cadastral(self, preparado: pd.DataFrame):
        situacoes = dict(zip(preparado["cnpj_basico"],
                             preparado["situacao_cadastral_descricao"]))
        assert situacoes["00000001"] == "ATIVA"
        assert situacoes["00000002"] == "INAPTA"
        assert situacoes["00000004"] == "BAIXADA"

    def test_matriz_filial(self, preparado: pd.DataFrame):
        valores = dict(zip(preparado["cnpj_basico"],
                           preparado["identificador_matriz_filial_descricao"]))
        assert valores["00000001"] == "MATRIZ"
        assert valores["00000004"] == "FILIAL"

    def test_porte(self, preparado: pd.DataFrame):
        valores = dict(zip(preparado["cnpj_basico"], preparado["porte_empresa_descricao"]))
        assert valores["00000001"] == "MICRO EMPRESA"
        assert valores["00000002"] == "DEMAIS"

    def test_descricao_do_cnae_e_do_municipio(self, preparado: pd.DataFrame):
        linha = preparado.set_index("cnpj_basico").loc["00000001"]
        assert linha["cnae_fiscal_principal_descricao"] == "Atividades de enfermagem"
        assert linha["municipio_descricao"] == "FORTALEZA"

    def test_municipio_com_zero_a_esquerda(self, preparado: pd.DataFrame):
        # município "0427" na base, "0427" na tabela: a normalização dos dois
        # lados tem de casar.
        linha = preparado.set_index("cnpj_basico").loc["00000004"]
        assert linha["municipio_descricao"] == "BELÉM"

    def test_natureza_juridica(self, preparado: pd.DataFrame):
        linha = preparado.set_index("cnpj_basico").loc["00000002"]
        assert linha["natureza_juridica_descricao"] == "Associação Privada"

    def test_codigo_sem_descricao_fica_vazio(self, preparado: pd.DataFrame):
        # o país não foi preenchido em nenhuma linha
        assert (preparado["pais_descricao"] == "").all()

    def test_regiao_derivada_da_uf(self, preparado: pd.DataFrame):
        regioes = dict(zip(preparado["uf"], preparado["regiao"]))
        assert regioes["CE"] == "NORDESTE"
        assert regioes["SP"] == "SUDESTE"
        assert regioes["PA"] == "NORTE"


# --------------------------------------------------------------------------
# Datas e números
# --------------------------------------------------------------------------


class TestDatasENumeros:
    def test_data_valida_virou_data(self, preparado: pd.DataFrame):
        linha = preparado.set_index("cnpj_basico").loc["00000001"]
        assert linha["data_inicio_atividade"] == pd.Timestamp("2015-03-10")
        assert linha["ano_inicio_atividade"] == 2015

    def test_data_zero_e_nula(self, preparado: pd.DataFrame):
        linha = preparado.set_index("cnpj_basico").loc["00000004"]
        assert pd.isna(linha["data_inicio_atividade"])
        assert pd.isna(linha["ano_inicio_atividade"])

    def test_data_00000000_e_nula(self, preparado: pd.DataFrame):
        linha = preparado.set_index("cnpj_basico").loc["00000001"]
        assert pd.isna(linha["data_exclusao_simples"])

    def test_data_vazia_e_nula(self, preparado: pd.DataFrame):
        assert preparado["data_situacao_especial"].isna().all()

    def test_ano_inicio_e_inteiro_anulavel(self, preparado: pd.DataFrame):
        assert str(preparado["ano_inicio_atividade"].dtype) == "Int64"

    def test_capital_com_virgula_decimal(self, preparado: pd.DataFrame):
        valores = dict(zip(preparado["cnpj_basico"], preparado["capital_social"]))
        assert valores["00000001"] == pytest.approx(1000.00)
        assert valores["00000002"] == pytest.approx(1234567.89)

    def test_cnpj_completo_tem_14_digitos(self, preparado: pd.DataFrame):
        assert (preparado["cnpj_completo"].str.len() == 14).all()
        linha = preparado.set_index("cnpj_basico").loc["00000004"]
        assert linha["cnpj_completo"] == "00000004000201"

    def test_competencia_gravada(self, preparado: pd.DataFrame):
        assert (preparado["competencia"] == "2026-08").all()


# --------------------------------------------------------------------------
# Resumo de validação e execução ponta a ponta
# --------------------------------------------------------------------------


class TestResumo:
    def test_resumo_traz_os_numeros(self, preparado: pd.DataFrame):
        texto = pd_mod.resumo_validacao(preparado, "2026-08")
        assert "RESUMO DE VALIDAÇÃO" in texto
        assert "ATIVA" in texto and "PRINCIPAL" in texto
        assert "empresas distintas" in texto

    def test_mostra_diferenca_para_o_painel_em_2026_08(self, preparado: pd.DataFrame):
        texto = pd_mod.resumo_validacao(preparado, "2026-08")
        assert "painel:" in texto and "dif:" in texto

    def test_sem_referencia_em_outra_competencia(self, preparado: pd.DataFrame):
        texto = pd_mod.resumo_validacao(preparado, "2026-09")
        assert "painel:" not in texto

    def test_situacao_esperada_e_ausente_aparece_como_zero(self, preparado: pd.DataFrame):
        texto = pd_mod.resumo_validacao(preparado, "2026-08")
        assert "SUSPENSA" in texto  # existe na referência, não nos dados falsos


class TestExecucaoCompleta:
    def test_prepara_grava_parquet(self, origem: Path, tmp_path: Path):
        pytest.importorskip("pyarrow", reason="parquet exige pyarrow")
        saida = tmp_path / "processados"
        # raiz_publicacao é OBRIGATÓRIA aqui: no default ela é Path("publicado"),
        # relativa ao cwd, e foi assim que uma rodada de pytest na raiz do
        # projeto sobrescreveu o parquet publicado de verdade.
        df = pd_mod.prepara("2026-08", origem, saida, chunksize=2,
                            raiz_publicacao=tmp_path / "publicado")
        destino = saida / "estabelecimentos_enfermagem_2026-08.parquet"
        assert destino.exists()
        relido = pd.read_parquet(destino)
        assert len(relido) == len(df) == 3
        assert relido["razao_social"].iloc[0] == "CLÍNICA SÃO JOSÉ LTDA"
        # a publicação foi para o tmp, e não para publicado/ do projeto
        assert (tmp_path / "publicado" / "2026-08" /
                "estabelecimentos_2026-08.parquet").exists()

    def test_main_rejeita_competencia_invalida(self, origem: Path):
        with pytest.raises(SystemExit):
            pd_mod.main(["--competencia", "2026/08", "--origem", str(origem)])

    def test_main_rejeita_origem_inexistente(self, tmp_path: Path):
        with pytest.raises(SystemExit):
            pd_mod.main(["--competencia", "2026-08",
                         "--origem", str(tmp_path / "nao_existe")])


class TestOrdemDosArquivos:
    def test_ordem_numerica_e_nao_alfabetica(self, tmp_path: Path):
        pasta = tmp_path / "varios"
        for i in (0, 1, 2, 10):
            escreve_zip(pasta / f"Estabelecimentos{i}.zip", "X.ESTABELE",
                        [linha_estabelecimento()])
        nomes = [p.name for p in pd_mod.arquivos_do_grupo(pasta, "Estabelecimentos")]
        assert nomes == ["Estabelecimentos0.zip", "Estabelecimentos1.zip",
                         "Estabelecimentos2.zip", "Estabelecimentos10.zip"]
