"""Testes das agregações do app: Simples/MEI, toggle de ativos, ano parcial,
pontos de atenção e dicionário."""

from __future__ import annotations

import pandas as pd
import pytest

import cnpj_agregados as ag
from cnpj_layout import (
    ORDEM_OPCAO,
    ROTULO_SEM_REGISTRO_SIMPLES,
    TEXTO_OCULTO,
)


@pytest.fixture
def base() -> pd.DataFrame:
    """Conjunto pequeno com os casos que interessam.

    6 linhas: 3 em FORTALEZA/CE (2 ativas, 1 baixada, 1 SCP), 2 em TIBAU/RN
    (nenhuma ativa, as duas SCP, as duas matriz) e 1 em TIBAU/SP, para provar
    que municípios de mesmo nome em UFs diferentes não se misturam.
    """
    return pd.DataFrame({
        "uf": ["CE", "CE", "CE", "RN", "RN", "SP"],
        "municipio_descricao": ["FORTALEZA", "FORTALEZA", "FORTALEZA",
                                "TIBAU", "TIBAU", "TIBAU"],
        "situacao_cadastral_descricao": ["ATIVA", "ATIVA", "BAIXADA",
                                         "BAIXADA", "INAPTA", "ATIVA"],
        "identificador_matriz_filial_descricao": ["MATRIZ", "FILIAL", "MATRIZ",
                                                  "MATRIZ", "MATRIZ", "FILIAL"],
        "natureza_juridica": ["2062", "2062", "2127", "2127", "2127", "2062"],
        "natureza_juridica_descricao": [
            "Sociedade Empresária Limitada", "Sociedade Empresária Limitada",
            "Sociedade em Conta de Participação",
            "Sociedade em Conta de Participação",
            "Sociedade em Conta de Participação",
            "Sociedade Empresária Limitada"],
        "opcao_simples_descricao": ["SIM", "NÃO", ROTULO_SEM_REGISTRO_SIMPLES,
                                    None, "OUTROS", "SIM"],
        "opcao_mei_descricao": ["NÃO", "NÃO", "NÃO", None, "NÃO", "SIM"],
        "ano_inicio_atividade": pd.array([2015, 2020, 2026, 2026, 1999, 2026],
                                         dtype="Int64"),
        "regiao": ["NORDESTE"] * 5 + ["SUDESTE"],
    })


# --------------------------------------------------------------------------
# 1) Simples e MEI
# --------------------------------------------------------------------------


class TestSimplesEMei:
    def test_sem_registro_substitui_outros(self, base):
        serie = ag.serie_opcao(base, "opcao_simples_descricao")
        assert "OUTROS" not in serie.index
        assert ROTULO_SEM_REGISTRO_SIMPLES in serie.index

    def test_outros_nulo_e_vazio_caem_na_mesma_categoria(self, base):
        serie = ag.serie_opcao(base, "opcao_simples_descricao")
        # na base: um já rotulado, um None e um "OUTROS" (parquet antigo)
        assert int(serie[ROTULO_SEM_REGISTRO_SIMPLES]) == 3

    def test_ordem_e_sempre_sim_nao_sem_registro(self, base):
        serie = ag.serie_opcao(base, "opcao_simples_descricao")
        assert list(serie.index) == ORDEM_OPCAO
        assert ORDEM_OPCAO == ["SIM", "NÃO", ROTULO_SEM_REGISTRO_SIMPLES]

    def test_ordem_nao_muda_com_o_filtro(self, base):
        so_fortaleza = base[base["uf"] == "CE"]
        serie = ag.serie_opcao(so_fortaleza, "opcao_simples_descricao")
        assert list(serie.index) == ORDEM_OPCAO

    def test_categoria_zerada_continua_aparecendo(self, base):
        so_sim = base[base["opcao_simples_descricao"] == "SIM"]
        serie = ag.serie_opcao(so_sim, "opcao_simples_descricao")
        assert list(serie.index) == ORDEM_OPCAO
        assert int(serie["NÃO"]) == 0
        assert int(serie[ROTULO_SEM_REGISTRO_SIMPLES]) == 0

    def test_contagem_do_simples(self, base):
        serie = ag.serie_opcao(base, "opcao_simples_descricao")
        assert int(serie["SIM"]) == 2
        assert int(serie["NÃO"]) == 1

    def test_numero_absoluto_de_mei_sim(self, base):
        # o valor que fica invisível no gráfico
        assert ag.conta_opcao(base, "opcao_mei_descricao", "SIM") == 1
        assert ag.conta_opcao(base, "opcao_mei_descricao", "NÃO") == 4

    def test_total_fecha_com_as_linhas(self, base):
        assert int(ag.serie_opcao(base, "opcao_simples_descricao").sum()) == len(base)
        assert int(ag.serie_opcao(base, "opcao_mei_descricao").sum()) == len(base)

    def test_coluna_ausente_devolve_serie_vazia(self, base):
        assert ag.serie_opcao(base.drop(columns=["opcao_mei_descricao"]),
                              "opcao_mei_descricao").empty
        assert ag.conta_opcao(base, "coluna_que_nao_existe", "SIM") == 0


# --------------------------------------------------------------------------
# 2) Toggle "Somente ativos"
# --------------------------------------------------------------------------


class TestToggleDeAtivos:
    def test_somente_ativos_recorta(self, base):
        assert len(ag.somente_ativos(base)) == 3
        assert set(ag.somente_ativos(base)["situacao_cadastral_descricao"]) == {"ATIVA"}

    def test_toggle_desligado_mantem_tudo(self, base):
        assert len(ag.aplica_recorte_de_situacao(base, False)) == len(base)

    def test_toggle_ligado_recorta(self, base):
        assert len(ag.aplica_recorte_de_situacao(base, True)) == 3

    def test_toggle_afeta_uf_regiao_e_municipios(self, base):
        tudo = ag.aplica_recorte_de_situacao(base, False)
        ativos = ag.aplica_recorte_de_situacao(base, True)
        assert tudo["uf"].value_counts().to_dict() == {"CE": 3, "RN": 2, "SP": 1}
        assert ativos["uf"].value_counts().to_dict() == {"CE": 2, "SP": 1}
        assert tudo["regiao"].value_counts()["NORDESTE"] == 5
        assert ativos["regiao"].value_counts().to_dict() == {"NORDESTE": 2, "SUDESTE": 1}
        assert ag.ranking_municipios(ativos).to_dict() == {
            "FORTALEZA (CE)": 2, "TIBAU (SP)": 1}

    def test_sem_a_coluna_de_situacao_nao_quebra(self, base):
        sem = base.drop(columns=["situacao_cadastral_descricao"])
        assert len(ag.somente_ativos(sem)) == len(sem)


# --------------------------------------------------------------------------
# 3) Ano parcial
# --------------------------------------------------------------------------


class TestAnoParcial:
    def test_marca_o_ano_da_competencia(self, base):
        tabela, parcial = ag.aberturas_por_ano(base, "2026-08")
        assert parcial == 2026
        assert tabela.loc[tabela["ano"] == 2026, "parcial"].all()
        assert not tabela.loc[tabela["ano"] != 2026, "parcial"].any()

    def test_nao_fixa_2026(self, base):
        """Com outra competência, o ano parcial muda junto."""
        _tabela, parcial = ag.aberturas_por_ano(base, "2020-03")
        assert parcial == 2020
        _tabela, parcial = ag.aberturas_por_ano(base, "2015-12")
        assert parcial == 2015

    def test_sem_ano_parcial_quando_a_competencia_nao_aparece(self, base):
        tabela, parcial = ag.aberturas_por_ano(base, "2031-01")
        assert parcial is None
        assert not tabela["parcial"].any()

    def test_contagem_por_ano(self, base):
        tabela, _ = ag.aberturas_por_ano(base, "2026-08")
        assert dict(zip(tabela["ano"], tabela["aberturas"])) == {
            1999: 1, 2015: 1, 2020: 1, 2026: 3}

    def test_anos_em_ordem_crescente(self, base):
        tabela, _ = ag.aberturas_por_ano(base, "2026-08")
        assert list(tabela["ano"]) == sorted(tabela["ano"])

    def test_sem_datas_devolve_vazio(self, base):
        vazio = base.assign(ano_inicio_atividade=pd.array([None] * 6, dtype="Int64"))
        tabela, parcial = ag.aberturas_por_ano(vazio, "2026-08")
        assert tabela.empty and parcial is None

    def test_coluna_ausente_devolve_vazio(self, base):
        tabela, parcial = ag.aberturas_por_ano(
            base.drop(columns=["ano_inicio_atividade"]), "2026-08")
        assert tabela.empty and parcial is None

    def test_competencia_invalida_levanta(self, base):
        with pytest.raises(ValueError):
            ag.aberturas_por_ano(base, "2026/08")


# --------------------------------------------------------------------------
# 4) Pontos de atenção
# --------------------------------------------------------------------------


class TestPontosAtencao:
    def test_colunas_da_tabela(self, base):
        tabela = ag.tabela_pontos_atencao(base)
        assert list(tabela.columns) == [
            "Município", "Total", "% ativos", "% SCP", "% matriz",
            "Natureza jurídica mais comum"]

    def test_nao_expoe_dado_identificavel(self, base):
        tabela = ag.tabela_pontos_atencao(base)
        proibidas = {"razao_social", "nome_fantasia", "cnpj_basico",
                     "cnpj_completo", "logradouro", "telefone_1",
                     "correio_eletronico"}
        assert not proibidas & set(tabela.columns)

    def test_ordenado_por_total(self, base):
        tabela = ag.tabela_pontos_atencao(base)
        assert list(tabela["Total"]) == sorted(tabela["Total"], reverse=True)
        assert tabela.iloc[0]["Município"] == "FORTALEZA (CE)"

    def test_municipios_de_mesmo_nome_nao_se_misturam(self, base):
        tabela = ag.tabela_pontos_atencao(base)
        municipios = set(tabela["Município"])
        assert {"TIBAU (RN)", "TIBAU (SP)"} <= municipios

    def test_percentual_de_ativos(self, base):
        tabela = ag.tabela_pontos_atencao(base).set_index("Município")
        assert tabela.loc["FORTALEZA (CE)", "% ativos"] == pytest.approx(66.7, abs=0.1)
        assert tabela.loc["TIBAU (RN)", "% ativos"] == 0.0
        assert tabela.loc["TIBAU (SP)", "% ativos"] == 100.0

    def test_percentual_de_scp(self, base):
        tabela = ag.tabela_pontos_atencao(base).set_index("Município")
        assert tabela.loc["TIBAU (RN)", "% SCP"] == 100.0
        assert tabela.loc["FORTALEZA (CE)", "% SCP"] == pytest.approx(33.3, abs=0.1)
        assert tabela.loc["TIBAU (SP)", "% SCP"] == 0.0

    def test_percentual_de_matriz(self, base):
        tabela = ag.tabela_pontos_atencao(base).set_index("Município")
        assert tabela.loc["TIBAU (RN)", "% matriz"] == 100.0
        assert tabela.loc["FORTALEZA (CE)", "% matriz"] == pytest.approx(66.7, abs=0.1)

    def test_natureza_mais_comum(self, base):
        tabela = ag.tabela_pontos_atencao(base).set_index("Município")
        assert tabela.loc["TIBAU (RN)", "Natureza jurídica mais comum"] == \
            "Sociedade em Conta de Participação"
        assert tabela.loc["FORTALEZA (CE)", "Natureza jurídica mais comum"] == \
            "Sociedade Empresária Limitada"

    def test_scp_pelo_codigo_mesmo_sem_descricao(self, base):
        sem_descricao = base.drop(columns=["natureza_juridica_descricao"])
        tabela = ag.tabela_pontos_atencao(sem_descricao).set_index("Município")
        assert tabela.loc["TIBAU (RN)", "% SCP"] == 100.0
        assert tabela.loc["TIBAU (RN)", "Natureza jurídica mais comum"] == "—"

    def test_scp_pela_descricao_mesmo_sem_codigo(self, base):
        sem_codigo = base.drop(columns=["natureza_juridica"])
        tabela = ag.tabela_pontos_atencao(sem_codigo).set_index("Município")
        assert tabela.loc["TIBAU (RN)", "% SCP"] == 100.0

    def test_limite_de_linhas(self, base):
        muitos = pd.concat([
            base.assign(municipio_descricao=f"CIDADE {i}") for i in range(30)
        ], ignore_index=True)
        assert len(ag.tabela_pontos_atencao(muitos, top=20)) == 20
        assert len(ag.tabela_pontos_atencao(muitos, top=5)) == 5

    def test_municipio_vazio_fica_fora(self, base):
        com_vazio = base.copy()
        com_vazio.loc[0, "municipio_descricao"] = ""
        tabela = ag.tabela_pontos_atencao(com_vazio)
        assert not any("sem município" in m for m in tabela["Município"])
        assert tabela.set_index("Município").loc["FORTALEZA (CE)", "Total"] == 2

    def test_dataframe_vazio(self, base):
        tabela = ag.tabela_pontos_atencao(base.iloc[0:0])
        assert tabela.empty
        assert list(tabela.columns)[0] == "Município"


# --------------------------------------------------------------------------
# 6) Dicionário: datas sem hora
# --------------------------------------------------------------------------


class TestDicionario:
    def test_exemplo_de_data_sem_hora(self):
        serie = pd.to_datetime(pd.Series(["2025-01-20", "2020-03-10"]))
        assert ag.exemplo_do_campo(serie, "data_inicio_atividade") == "2025-01-20"
        assert "00:00:00" not in ag.exemplo_do_campo(serie, "data_inicio_atividade")

    def test_exemplo_de_data_pula_os_nulos(self):
        serie = pd.to_datetime(pd.Series([None, "2019-07-02"]))
        assert ag.exemplo_do_campo(serie, "data_opcao_simples") == "2019-07-02"

    def test_data_toda_nula(self):
        serie = pd.to_datetime(pd.Series([None, None]))
        assert ag.exemplo_do_campo(serie, "data_situacao_especial") == "—"

    def test_campo_sensivel_nao_mostra_exemplo(self):
        serie = pd.Series(["CLÍNICA SÃO JOSÉ LTDA"])
        assert ag.exemplo_do_campo(serie, "razao_social") == TEXTO_OCULTO

    def test_data_sensivel_tambem_fica_oculta(self):
        """A regra de sigilo vem antes da formatação."""
        serie = pd.to_datetime(pd.Series(["2025-01-20"]))
        assert ag.exemplo_do_campo(serie, "cep") == TEXTO_OCULTO

    def test_exemplo_de_texto_e_numero(self):
        assert ag.exemplo_do_campo(pd.Series(["", "CE"]), "uf") == "CE"
        assert ag.exemplo_do_campo(pd.Series([1000.5]), "capital_social") == "1000.5"

    def test_preenchimento(self):
        assert ag.preenchimento_do_campo(pd.Series(["a", "", None])) == pytest.approx(33.3, abs=0.1)
        assert ag.preenchimento_do_campo(pd.Series([1.0, None])) == 50.0
        assert ag.preenchimento_do_campo(pd.Series([], dtype="object")) == 0.0

    def test_tipo_amigavel(self):
        assert ag.tipo_amigavel(pd.to_datetime(pd.Series(["2020-01-01"]))) == "data"
        assert ag.tipo_amigavel(pd.Series([1], dtype="Int64")) == "número inteiro"
        assert ag.tipo_amigavel(pd.Series([1.5])) == "número decimal"
        assert ag.tipo_amigavel(pd.Series(["x"])) == "texto"
