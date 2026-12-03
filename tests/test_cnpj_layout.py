"""Testes das funções puras de layout e domínio."""

import pytest

from cnpj_layout import (
    CNAE_ENFERMAGEM,
    DOMINIO_PORTE_EMPRESA,
    DOMINIO_SITUACAO_CADASTRAL,
    VINCULO_PRINCIPAL,
    VINCULO_SECUNDARIO,
    classifica_vinculo_cnae,
    decodifica,
    lista_cnaes_secundarios,
    monta_cnpj_completo,
    normaliza_codigo,
    regiao_da_uf,
    tem_cnae_secundario,
)


class TestNormalizaCodigo:
    @pytest.mark.parametrize("entrada,esperado", [
        ("02", "2"), ("2", "2"), (" 02 ", "2"),
        ("00", "0"), ("0", "0"), ("", ""), (None, ""),
        ("08", "8"), ("1389", "1389"), ("0427", "427"),
    ])
    def test_normalizacao(self, entrada, esperado):
        assert normaliza_codigo(entrada) == esperado


class TestValoresAusentes:
    """Depois do left join, colunas de Empresas/Simples vêm como NaN."""

    def test_normaliza_codigo_com_nan(self):
        nan = float("nan")
        assert normaliza_codigo(nan) == ""

    def test_decodifica_nan_cai_no_padrao(self):
        nan = float("nan")
        assert decodifica(nan, DOMINIO_PORTE_EMPRESA) == "NÃO INFORMADO"

    def test_cnae_secundaria_nan(self):
        assert tem_cnae_secundario(float("nan")) is False
        assert lista_cnaes_secundarios(float("nan")) == []

    def test_regiao_com_nan(self):
        assert regiao_da_uf(float("nan")) == "NÃO INFORMADO"


class TestDecodifica:
    def test_situacao_com_e_sem_zero_a_esquerda(self):
        # O PDF oficial escreve "01 – NULA" mas "2 – ATIVA"; os arquivos usam
        # dois dígitos. As duas grafias têm de dar o mesmo resultado.
        assert decodifica("02", DOMINIO_SITUACAO_CADASTRAL) == "ATIVA"
        assert decodifica("2", DOMINIO_SITUACAO_CADASTRAL) == "ATIVA"
        assert decodifica("08", DOMINIO_SITUACAO_CADASTRAL) == "BAIXADA"
        assert decodifica("01", DOMINIO_SITUACAO_CADASTRAL) == "NULA"

    def test_porte_zero_e_vazio(self):
        assert decodifica("00", DOMINIO_PORTE_EMPRESA) == "NÃO INFORMADO"
        assert decodifica("01", DOMINIO_PORTE_EMPRESA) == "MICRO EMPRESA"
        assert decodifica("05", DOMINIO_PORTE_EMPRESA) == "DEMAIS"
        assert decodifica("", DOMINIO_PORTE_EMPRESA) == "NÃO INFORMADO"

    def test_codigo_desconhecido_cai_no_padrao(self):
        assert decodifica("77", DOMINIO_SITUACAO_CADASTRAL) == "NÃO INFORMADO"


class TestCnaeSecundaria:
    def test_quebra_a_lista(self):
        assert lista_cnaes_secundarios("8650001,8630504") == ["8650001", "8630504"]
        assert lista_cnaes_secundarios(" 8650001 , 8630504 ") == ["8650001", "8630504"]
        assert lista_cnaes_secundarios("8650001,,8630504") == ["8650001", "8630504"]

    def test_item_exato_no_meio_da_lista(self):
        assert tem_cnae_secundario("8640202,8650001,8630504") is True

    def test_item_exato_no_comeco_e_no_fim(self):
        assert tem_cnae_secundario("8650001,8690999") is True
        assert tem_cnae_secundario("8690999,8650001") is True

    def test_nao_casa_por_substring(self):
        # "86500010" contém "8650001" como texto, mas não é o mesmo código.
        assert tem_cnae_secundario("86500010,8650003") is False
        assert tem_cnae_secundario("18650001") is False

    def test_codigo_parecido_nao_entra(self):
        assert tem_cnae_secundario("8650002") is False

    def test_lista_vazia(self):
        assert tem_cnae_secundario("") is False
        assert tem_cnae_secundario(None) is False

    def test_tolera_espacos(self):
        assert tem_cnae_secundario("8640202, 8650001 ,8630504") is True


class TestClassificaVinculo:
    def test_principal_tem_prioridade(self):
        assert classifica_vinculo_cnae("8650001", "8650001,8630504") == VINCULO_PRINCIPAL

    def test_secundario(self):
        assert classifica_vinculo_cnae("8630501", "8640202,8650001") == VINCULO_SECUNDARIO

    def test_fora_do_recorte(self):
        assert classifica_vinculo_cnae("8650002", "86500010") is None

    def test_cnae_configuravel(self):
        assert classifica_vinculo_cnae("8630501", "8630501", cnae="8630501") == VINCULO_PRINCIPAL
        assert CNAE_ENFERMAGEM == "8650001"


class TestRegiao:
    @pytest.mark.parametrize("uf,regiao", [
        ("CE", "NORDESTE"), ("SP", "SUDESTE"), ("PA", "NORTE"),
        ("RS", "SUL"), ("DF", "CENTRO-OESTE"), ("ce", "NORDESTE"),
        (" MG ", "SUDESTE"), ("XX", "NÃO INFORMADO"), ("", "NÃO INFORMADO"),
        (None, "NÃO INFORMADO"),
    ])
    def test_mapa(self, uf, regiao):
        assert regiao_da_uf(uf) == regiao

    def test_todas_as_27_ufs_mapeadas(self):
        ufs = ["AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA",
               "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN",
               "RS", "RO", "RR", "SC", "SP", "SE", "TO"]
        assert len(ufs) == 27
        for uf in ufs:
            assert regiao_da_uf(uf) != "NÃO INFORMADO", uf


class TestCnpjCompleto:
    def test_monta_14_digitos(self):
        assert monta_cnpj_completo("00000001", "0001", "01") == "00000001000101"

    def test_completa_com_zeros(self):
        assert monta_cnpj_completo("1", "1", "1") == "00000001000101"
        assert len(monta_cnpj_completo("123", "2", "7")) == 14


# --------------------------------------------------------------------------
# Rótulos de opção pelo Simples / MEI
# --------------------------------------------------------------------------


class TestRotuloOpcao:
    @pytest.mark.parametrize("entrada", ["S", "s", "SIM", " sim "])
    def test_sim(self, entrada):
        from cnpj_layout import rotulo_opcao
        assert rotulo_opcao(entrada) == "SIM"

    @pytest.mark.parametrize("entrada", ["N", "n", "NÃO", "NAO", " nao "])
    def test_nao(self, entrada):
        from cnpj_layout import rotulo_opcao
        assert rotulo_opcao(entrada) == "NÃO"

    @pytest.mark.parametrize("entrada", ["", "   ", None, float("nan"), "OUTROS", "X"])
    def test_sem_registro(self, entrada):
        from cnpj_layout import ROTULO_SEM_REGISTRO_SIMPLES, rotulo_opcao
        assert rotulo_opcao(entrada) == ROTULO_SEM_REGISTRO_SIMPLES

    def test_rotulo_e_a_frase_pedida(self):
        from cnpj_layout import ROTULO_SEM_REGISTRO_SIMPLES
        assert ROTULO_SEM_REGISTRO_SIMPLES == "SEM REGISTRO NO SIMPLES"

    def test_ordem_fixa(self):
        from cnpj_layout import ORDEM_OPCAO, ROTULO_SEM_REGISTRO_SIMPLES
        assert ORDEM_OPCAO == ["SIM", "NÃO", ROTULO_SEM_REGISTRO_SIMPLES]

    def test_idempotente(self):
        """Rotular duas vezes dá o mesmo resultado (parquet novo e antigo)."""
        from cnpj_layout import rotulo_opcao
        for valor in ["S", "N", "", "OUTROS"]:
            uma = rotulo_opcao(valor)
            assert rotulo_opcao(uma) == uma


# --------------------------------------------------------------------------
# Sociedade em Conta de Participação
# --------------------------------------------------------------------------


class TestScp:
    def test_codigo_confirmado_na_tabela_da_receita(self):
        from cnpj_layout import NATUREZA_SCP
        # conferido contra a tabela Naturezas da competência 2026-08
        assert NATUREZA_SCP == "2127"

    def test_reconhece_pelo_codigo(self):
        from cnpj_layout import e_scp
        assert e_scp("2127") is True
        assert e_scp("2062") is False

    def test_reconhece_pela_descricao(self):
        from cnpj_layout import e_scp
        assert e_scp(None, "Sociedade em Conta de Participação") is True
        assert e_scp(None, "Sociedade Empresária Limitada") is False

    def test_descricao_sem_acento_tambem_casa(self):
        """O trecho comparado para antes do acento, de propósito: se a
        descrição chegar sem acento, o reconhecimento não se perde."""
        from cnpj_layout import e_scp
        assert e_scp(None, "SOCIEDADE EM CONTA DE PARTICIPACAO") is True
        assert e_scp(None, "sociedade em conta de participação") is True

    def test_codigo_tem_prioridade(self):
        from cnpj_layout import e_scp
        assert e_scp("2127", "Sociedade Empresária Limitada") is True

    def test_ausente(self):
        from cnpj_layout import e_scp
        assert e_scp(None, None) is False
        assert e_scp(float("nan"), float("nan")) is False


# --------------------------------------------------------------------------
# Competência -> ano e mês
# --------------------------------------------------------------------------


class TestCompetencia:
    def test_separa_ano_e_mes(self):
        from cnpj_layout import ano_mes_da_competencia
        assert ano_mes_da_competencia("2026-08") == (2026, 8)
        assert ano_mes_da_competencia("1999-01") == (1999, 1)
        assert ano_mes_da_competencia(" 2026-12 ") == (2026, 12)

    @pytest.mark.parametrize("ruim", ["2026/08", "2026-8", "26-08", "2026",
                                      "2026-13", "2026-00", ""])
    def test_formato_invalido(self, ruim):
        from cnpj_layout import ano_mes_da_competencia
        with pytest.raises(ValueError):
            ano_mes_da_competencia(ruim)

    def test_legenda_do_ano_parcial_sai_da_competencia(self):
        from cnpj_layout import rotulo_ano_parcial
        legenda = rotulo_ano_parcial("2026-08")
        assert legenda.startswith("2026 parcial")
        assert "2026-08" in legenda and "agosto" in legenda

    def test_legenda_nao_fixa_nenhum_ano(self):
        from cnpj_layout import rotulo_ano_parcial
        assert rotulo_ano_parcial("2031-03").startswith("2031 parcial")
        assert "março" in rotulo_ano_parcial("2031-03")


# --------------------------------------------------------------------------
# UF -> código do IBGE
# --------------------------------------------------------------------------


class TestCodigoIbge:
    def test_as_27_ufs_estao_mapeadas(self):
        from cnpj_layout import UF_PARA_CODIGO_IBGE, codigo_ibge_da_uf
        ufs = ["AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA",
               "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN",
               "RS", "RO", "RR", "SC", "SP", "SE", "TO"]
        assert len(ufs) == 27
        assert len(UF_PARA_CODIGO_IBGE) == 27
        for uf in ufs:
            assert codigo_ibge_da_uf(uf) is not None, uf

    def test_codigos_conhecidos(self):
        from cnpj_layout import codigo_ibge_da_uf
        assert codigo_ibge_da_uf("CE") == "23"
        assert codigo_ibge_da_uf("SP") == "35"
        assert codigo_ibge_da_uf("RJ") == "33"
        assert codigo_ibge_da_uf("DF") == "53"
        assert codigo_ibge_da_uf("RO") == "11"
        assert codigo_ibge_da_uf("RS") == "43"

    def test_codigos_sao_unicos_e_de_dois_digitos(self):
        from cnpj_layout import UF_PARA_CODIGO_IBGE
        codigos = list(UF_PARA_CODIGO_IBGE.values())
        assert len(set(codigos)) == 27
        for codigo in codigos:
            assert len(codigo) == 2 and codigo.isdigit(), codigo

    def test_primeiro_digito_combina_com_a_regiao(self):
        """No IBGE o 1º dígito do código da UF é a região: 1 norte, 2
        nordeste, 3 sudeste, 4 sul, 5 centro-oeste."""
        from cnpj_layout import UF_PARA_CODIGO_IBGE, regiao_da_uf
        por_digito = {"1": "NORTE", "2": "NORDESTE", "3": "SUDESTE",
                      "4": "SUL", "5": "CENTRO-OESTE"}
        for uf, codigo in UF_PARA_CODIGO_IBGE.items():
            assert regiao_da_uf(uf) == por_digito[codigo[0]], uf

    def test_normaliza_a_entrada(self):
        from cnpj_layout import codigo_ibge_da_uf
        assert codigo_ibge_da_uf("ce") == "23"
        assert codigo_ibge_da_uf(" sp ") == "35"

    def test_uf_fora_das_27(self):
        from cnpj_layout import codigo_ibge_da_uf
        # "EX"/"FR" marcam estabelecimento no exterior: não tem código do IBGE
        assert codigo_ibge_da_uf("EX") is None
        assert codigo_ibge_da_uf("") is None
        assert codigo_ibge_da_uf(None) is None
        assert codigo_ibge_da_uf(float("nan")) is None


# --------------------------------------------------------------------------
# Detecção do formato do geojson
# --------------------------------------------------------------------------


class TestDetectaChaveGeojson:
    def test_malha_do_ibge(self):
        from cnpj_layout import detecta_chave_geojson
        malha = {"type": "FeatureCollection", "features": [
            {"properties": {"codarea": "23"}, "geometry": {}}]}
        assert detecta_chave_geojson(malha) == "codarea"

    def test_geojson_com_sigla(self):
        from cnpj_layout import detecta_chave_geojson
        outro = {"features": [{"properties": {"sigla": "CE", "nome": "Ceará"}}]}
        assert detecta_chave_geojson(outro) == "sigla"

    def test_codarea_tem_prioridade(self):
        from cnpj_layout import detecta_chave_geojson
        ambos = {"features": [{"properties": {"sigla": "CE", "codarea": "23"}}]}
        assert detecta_chave_geojson(ambos) == "codarea"

    def test_formato_nao_reconhecido(self):
        from cnpj_layout import detecta_chave_geojson
        assert detecta_chave_geojson({"features": [{"properties": {"id": 1}}]}) is None
        assert detecta_chave_geojson({"features": []}) is None
        assert detecta_chave_geojson({}) is None
        assert detecta_chave_geojson(None) is None

    def test_feature_sem_properties(self):
        from cnpj_layout import detecta_chave_geojson
        assert detecta_chave_geojson({"features": [{"geometry": {}}]}) is None
