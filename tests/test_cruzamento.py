"""Testes dos indicadores que cruzam CNPJ e COFEN."""

from __future__ import annotations

import pandas as pd
import pytest

import cruzamento


@pytest.fixture
def cnpj() -> pd.DataFrame:
    """6 estabelecimentos: 3 em Fortaleza/CE, 2 em Assu/RN, 1 em Campinas/SP."""
    return pd.DataFrame({
        "uf": ["CE", "CE", "CE", "RN", "RN", "SP"],
        "municipio_descricao": ["FORTALEZA", "FORTALEZA", "FORTALEZA",
                                "ASSU", "ASSU", "CAMPINAS"],
        "situacao_cadastral_descricao": ["ATIVA", "ATIVA", "BAIXADA",
                                         "ATIVA", "ATIVA", "ATIVA"],
        "natureza_juridica": ["2062", "2127", "2062", "2127", "2127", "2062"],
        "natureza_juridica_descricao": [
            "Sociedade Empresária Limitada",
            "Sociedade em Conta de Participação",
            "Sociedade Empresária Limitada",
            "Sociedade em Conta de Participação",
            "Sociedade em Conta de Participação",
            "Sociedade Empresária Limitada"],
    })


@pytest.fixture
def uf_cofen() -> pd.DataFrame:
    return pd.DataFrame({
        "uf": ["CE", "RN", "SP"],
        "total_profissionais": [1000, 500, 0],
    })


@pytest.fixture
def mun_cofen() -> pd.DataFrame:
    return pd.DataFrame({
        "uf": ["CE", "RN", "SP", "CE"],
        "municipio_cofen": ["FORTALEZA", "AÇU", "CAMPINAS", "SOBRAL"],
        "municipio_normalizado": ["FORTALEZA", "ASSU", "CAMPINAS", "SOBRAL"],
        "total_profissionais": [1000, 500, 2000, 300],
    })


@pytest.fixture
def nacional() -> dict:
    return {"totalizadores": {
        "total_profissionais": 2670650, "enfermeiros": 713913,
        "tecnicos": 1750165, "outros": 471131, "nao_localizados": 72698,
        "auxiliares": 459307, "demais_categorias": 11837}}


# --------------------------------------------------------------------------
# Cards nacionais
# --------------------------------------------------------------------------


class TestCardsNacionais:
    def test_profissionais_vem_do_arquivo_nacional(self, cnpj, nacional):
        """Nunca da soma das UFs."""
        cards = cruzamento.cards_nacionais(cnpj, nacional)
        assert cards["profissionais"] == 2670650
        assert cards["enfermeiros"] == 713913
        assert cards["tecnicos"] == 1750165
        assert cards["auxiliares"] == 459307
        assert cards["nao_localizados"] == 72698

    def test_estabelecimentos_vem_do_recorte_de_cnpj(self, cnpj, nacional):
        cards = cruzamento.cards_nacionais(cnpj, nacional)
        assert cards["estabelecimentos"] == 6
        assert cards["estabelecimentos_ativos"] == 5

    def test_razao_por_mil(self, cnpj, nacional):
        """A razão é arredondada em 2 casas (ver cofen.por_mil)."""
        cards = cruzamento.cards_nacionais(cnpj, nacional)
        assert cards["ativos_por_mil_prof"] == round(5 / 2670650 * 1000, 2)

    def test_razao_por_mil_em_escala_real(self, nacional):
        """Com os números reais de 2026-08: 50.705 ativos, 2.670.650 prof."""
        import cofen
        assert cofen.por_mil(50_705, 2_670_650) == pytest.approx(18.99, abs=0.01)

    def test_nacional_vazio_nao_quebra(self, cnpj):
        cards = cruzamento.cards_nacionais(cnpj, {})
        assert cards["profissionais"] == 0
        assert cards["ativos_por_mil_prof"] is None

    def test_cnpj_vazio(self, nacional):
        vazio = pd.DataFrame(columns=["uf", "situacao_cadastral_descricao"])
        cards = cruzamento.cards_nacionais(vazio, nacional)
        assert cards["estabelecimentos"] == 0
        assert cards["estabelecimentos_ativos"] == 0
        assert cards["ativos_por_mil_prof"] == 0.0


# --------------------------------------------------------------------------
# Tabela por UF
# --------------------------------------------------------------------------


class TestTabelaPorUf:
    def test_colunas(self, cnpj, uf_cofen):
        tabela = cruzamento.tabela_por_uf(cnpj, uf_cofen)
        for coluna in ("uf", "profissionais", "estabelecimentos", "ativos",
                       "ativos_por_mil_prof", "pct_scp", "scp_por_mil_prof"):
            assert coluna in tabela.columns, coluna

    def test_numeros_do_ce(self, cnpj, uf_cofen):
        linha = cruzamento.tabela_por_uf(cnpj, uf_cofen).set_index("uf").loc["CE"]
        assert linha["profissionais"] == 1000
        assert linha["estabelecimentos"] == 3
        assert linha["ativos"] == 2
        assert linha["ativos_por_mil_prof"] == 2.0
        assert linha["pct_scp"] == pytest.approx(33.3, abs=0.1)
        assert linha["scp_por_mil_prof"] == 1.0

    def test_numeros_do_rn(self, cnpj, uf_cofen):
        linha = cruzamento.tabela_por_uf(cnpj, uf_cofen).set_index("uf").loc["RN"]
        assert linha["ativos"] == 2
        assert linha["ativos_por_mil_prof"] == 4.0
        assert linha["pct_scp"] == 100.0
        assert linha["scp_por_mil_prof"] == 4.0

    def test_uf_com_zero_profissionais_nao_vira_infinito(self, cnpj, uf_cofen):
        """SP tem estabelecimento e zero profissional na fixture."""
        linha = cruzamento.tabela_por_uf(cnpj, uf_cofen).set_index("uf").loc["SP"]
        assert linha["profissionais"] == 0
        assert linha["estabelecimentos"] == 1
        # por_mil devolve None, que numa coluna de float vira NaN
        assert pd.isna(linha["ativos_por_mil_prof"])
        assert pd.isna(linha["scp_por_mil_prof"])

    def test_uf_so_no_cofen_aparece_com_zero(self, cnpj, uf_cofen):
        sem_sp = cnpj[cnpj["uf"] != "SP"]
        linha = cruzamento.tabela_por_uf(sem_sp, uf_cofen).set_index("uf").loc["SP"]
        assert linha["estabelecimentos"] == 0
        assert pd.isna(linha["ativos_por_mil_prof"])

    def test_ordenado_por_profissionais(self, cnpj, uf_cofen):
        tabela = cruzamento.tabela_por_uf(cnpj, uf_cofen)
        assert list(tabela["profissionais"]) == sorted(tabela["profissionais"],
                                                       reverse=True)


# --------------------------------------------------------------------------
# Tabela por município
# --------------------------------------------------------------------------


class TestTabelaPorMunicipio:
    def test_casa_pelo_nome_normalizado(self, cnpj, mun_cofen):
        tabela = cruzamento.tabela_por_municipio(cnpj, mun_cofen)
        municipios = set(tabela["municipio"])
        # AÇU no COFEN, ASSU na Receita: tem de ser uma linha só
        assert "AÇU (RN)" in municipios
        assert len(tabela) == 3  # Fortaleza, Açu, Campinas (Sobral não tem CNPJ)

    def test_rotulo_com_uf(self, cnpj, mun_cofen):
        tabela = cruzamento.tabela_por_municipio(cnpj, mun_cofen)
        assert "FORTALEZA (CE)" in set(tabela["municipio"])

    def test_numeros(self, cnpj, mun_cofen):
        tabela = cruzamento.tabela_por_municipio(cnpj, mun_cofen).set_index("municipio")
        forta = tabela.loc["FORTALEZA (CE)"]
        assert forta["profissionais"] == 1000
        assert forta["estabelecimentos"] == 3 and forta["ativos"] == 2
        assert forta["ativos_por_mil_prof"] == 2.0

    def test_municipio_sem_cnpj_fica_fora(self, cnpj, mun_cofen):
        """Inner join: a tela compara os dois lados, não lista um só."""
        tabela = cruzamento.tabela_por_municipio(cnpj, mun_cofen)
        assert "SOBRAL (CE)" not in set(tabela["municipio"])

    def test_cnpj_vazio_devolve_tabela_vazia(self, mun_cofen):
        vazio = pd.DataFrame(columns=[
            "uf", "municipio_descricao", "situacao_cadastral_descricao",
            "natureza_juridica", "natureza_juridica_descricao"])
        assert cruzamento.tabela_por_municipio(vazio, mun_cofen).empty


# --------------------------------------------------------------------------
# Destaques e ranking
# --------------------------------------------------------------------------


class TestDestaques:
    def test_marca_quem_esta_muito_acima(self):
        tabela = pd.DataFrame({
            "municipio": ["NORMAL (XX)", "FORA (YY)"],
            "profissionais": [10000, 1000],
            "estabelecimentos": [20, 300],
            "ativos": [20, 300],
            "scp": [0, 0],
            "ativos_por_mil_prof": [2.0, 300.0],
            "pct_scp": [0.0, 0.0],
        })
        marcada = cruzamento.marca_destaques(tabela, fator=4.0,
                                             minimo_profissionais=200)
        por_municipio = marcada.set_index("municipio")["destaque"]
        assert bool(por_municipio["FORA (YY)"]) is True
        assert bool(por_municipio["NORMAL (XX)"]) is False

    def test_municipio_pequeno_nao_e_destaque(self):
        """Razão alta com poucos profissionais não significa nada."""
        tabela = pd.DataFrame({
            "municipio": ["GRANDE (XX)", "MINUSCULO (YY)"],
            "profissionais": [10000, 10],
            "estabelecimentos": [20, 5], "ativos": [20, 5], "scp": [0, 0],
            "ativos_por_mil_prof": [2.0, 500.0], "pct_scp": [0.0, 0.0],
        })
        marcada = cruzamento.marca_destaques(tabela, minimo_profissionais=200)
        assert not marcada.set_index("municipio")["destaque"]["MINUSCULO (YY)"]

    def test_guarda_a_referencia_usada(self):
        tabela = pd.DataFrame({
            "municipio": ["A (XX)"], "profissionais": [1000],
            "estabelecimentos": [5], "ativos": [5], "scp": [0],
            "ativos_por_mil_prof": [5.0], "pct_scp": [0.0]})
        marcada = cruzamento.marca_destaques(tabela)
        assert marcada.attrs["referencia_por_mil"] == 5.0

    def test_sem_profissionais_nao_quebra(self):
        tabela = pd.DataFrame({
            "municipio": ["A (XX)"], "profissionais": [0],
            "estabelecimentos": [5], "ativos": [5], "scp": [0],
            "ativos_por_mil_prof": [None], "pct_scp": [0.0]})
        marcada = cruzamento.marca_destaques(tabela)
        assert not marcada["destaque"].any()
        assert marcada.attrs["referencia_por_mil"] is None


class TestRanking:
    @pytest.fixture
    def tabela(self) -> pd.DataFrame:
        return pd.DataFrame({
            "municipio": ["GRANDE (XX)", "MEDIO (YY)", "PEQUENO (ZZ)"],
            "profissionais": [10000, 600, 50],
            "estabelecimentos": [20, 30, 25], "ativos": [20, 30, 25],
            "scp": [1, 10, 5],
            "ativos_por_mil_prof": [2.0, 50.0, 500.0],
            "pct_scp": [5.0, 33.3, 20.0],
        })

    def test_respeita_o_minimo(self, tabela):
        ranking = cruzamento.ranking_por_mil(tabela, minimo_profissionais=500)
        assert list(ranking["municipio"]) == ["MEDIO (YY)", "GRANDE (XX)"]
        assert "PEQUENO (ZZ)" not in set(ranking["municipio"])

    def test_minimo_zero_inclui_todos(self, tabela):
        assert len(cruzamento.ranking_por_mil(tabela, minimo_profissionais=0)) == 3

    def test_ordenado_decrescente(self, tabela):
        ranking = cruzamento.ranking_por_mil(tabela, minimo_profissionais=0)
        assert list(ranking["ativos_por_mil_prof"]) == [500.0, 50.0, 2.0]

    def test_limite_de_linhas(self, tabela):
        assert len(cruzamento.ranking_por_mil(tabela, 0, top=2)) == 2

    def test_minimo_alto_demais_devolve_vazio(self, tabela):
        assert cruzamento.ranking_por_mil(tabela, minimo_profissionais=99999).empty

    def test_razao_nula_fica_fora(self):
        tabela = pd.DataFrame({
            "municipio": ["A (XX)"], "profissionais": [0],
            "estabelecimentos": [5], "ativos": [5], "scp": [0],
            "ativos_por_mil_prof": [None], "pct_scp": [0.0]})
        assert cruzamento.ranking_por_mil(tabela, 0).empty
