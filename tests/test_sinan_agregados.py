"""
Testes da leitura dos agregados do SINAN.

Os testes de esquema rodam contra os CSV reais de publicado/sinan/ — são
agregados, sem dado pessoal, e estão versionados, então valem como fixture.
Os de ausência e de esquema quebrado usam tmp_path.
"""

from __future__ import annotations

import pandas as pd
import pytest

import sinan_agregados as sinan
from protecao import RAIZ_PROJETO

RAIZ_SINAN = RAIZ_PROJETO / "publicado" / "sinan"
TEM_DADOS = sinan.existe(RAIZ_SINAN)
precisa_dos_csvs = pytest.mark.skipif(
    not TEM_DADOS, reason="publicado/sinan não está no repositório")


@precisa_dos_csvs
class TestEsquemaDosCsvs:
    @pytest.mark.parametrize("nome", sorted(sinan.COLUNAS_ESPERADAS))
    def test_le_com_as_colunas_esperadas(self, nome):
        tabela = sinan.le(nome, RAIZ_SINAN)
        assert not tabela.empty, nome
        for coluna in sinan.COLUNAS_ESPERADAS[nome]:
            assert coluna in tabela.columns, f"{nome}: falta {coluna}"

    def test_sao_sete_arquivos(self):
        assert len(sinan.COLUNAS_ESPERADAS) == 7
        assert len(list(sinan.pasta(RAIZ_SINAN).glob("*.csv"))) == 7

    @pytest.mark.parametrize("nome", sorted(sinan.COLUNAS_ESPERADAS))
    def test_a_coluna_nao_veio_com_bom(self, nome):
        tabela = sinan.le(nome, RAIZ_SINAN)
        assert not any(str(c).startswith("\ufeff") for c in tabela.columns), (
            f"{nome}: BOM na coluna — encoding errado")

    def test_o_ano_e_texto(self):
        """Ano como número viraria 2019.0 no eixo do gráfico."""
        tabela = sinan.le("sinan_por_ano", RAIZ_SINAN)
        assert tabela["ano"].map(type).eq(str).all()

    def test_os_cinco_agravos_estao_la(self):
        tabela = sinan.le("sinan_por_ano", RAIZ_SINAN)
        assert set(tabela["agravo"]) == set(sinan.AGRAVOS)

    def test_as_quatro_categorias_estao_la(self):
        tabela = sinan.le("sinan_por_ano", RAIZ_SINAN)
        assert set(tabela["categoria"]) == {
            sinan.CATEGORIA_ENFERMEIRO, sinan.CATEGORIA_TECNICO,
            sinan.CATEGORIA_AUXILIAR, sinan.CATEGORIA_OUTROS}


@precisa_dos_csvs
class TestRecorteDeEnfermagem:
    FUNCOES = ("por_ano", "por_uf", "por_sexo", "por_faixa_etaria",
               "por_raca", "evolucao")

    @pytest.mark.parametrize("nome", FUNCOES)
    def test_outros_3222_fica_fora(self, nome):
        tabela = getattr(sinan, nome)(RAIZ_SINAN)
        assert sinan.CATEGORIA_OUTROS not in set(tabela["categoria"]), nome

    @pytest.mark.parametrize("nome", FUNCOES)
    def test_as_tres_categorias_ficam(self, nome):
        tabela = getattr(sinan, nome)(RAIZ_SINAN)
        assert set(tabela["categoria"]) == set(sinan.CATEGORIAS_ENFERMAGEM)

    def test_o_total_nao_inclui_outros_3222(self):
        """O total da aba é só das três categorias de enfermagem."""
        bruto = sinan.le("sinan_por_ano", RAIZ_SINAN)
        outros = bruto[bruto["categoria"] == sinan.CATEGORIA_OUTROS]
        total = sinan.total_de_notificacoes(RAIZ_SINAN)
        assert total + int(outros["notificacoes"].sum()) == int(
            bruto["notificacoes"].sum())

    def test_rotulo_tem_acento(self):
        rotulos = set(sinan.por_ano(RAIZ_SINAN)["rotulo"])
        assert "Técnico de enfermagem" in rotulos
        assert "Tecnico de enfermagem" not in rotulos

    def test_a_completude_nao_e_filtrada(self):
        """É do agravo todo, não só da enfermagem: não tem categoria."""
        tabela = sinan.completude(RAIZ_SINAN)
        assert "categoria" not in tabela.columns
        assert len(tabela) == 35          # 5 agravos x 7 anos


@precisa_dos_csvs
class TestSeries:
    def test_anos(self):
        assert sinan.anos(RAIZ_SINAN) == ["2019", "2020", "2021", "2022",
                                          "2023", "2024", "2025"]

    def test_preliminares_vem_da_coluna_situacao(self):
        """Não é lista fixa: o corte muda por agravo e a cada atualização."""
        assert sinan.anos_preliminares(RAIZ_SINAN) == ["2023", "2024", "2025"]

    def test_o_viol_fecha_um_ano_depois(self):
        """2023 e 2024 são finais no VIOL e preliminares nos outros."""
        mapa = sinan.preliminar_por_agravo(RAIZ_SINAN)
        assert mapa[(sinan.VIOL, "2024")] is False
        assert mapa[(sinan.ACBI, "2024")] is True
        assert mapa[(sinan.VIOL, "2025")] is True

    def test_ultimo_ano_final_do_acbi(self):
        assert sinan.ultimo_ano_final(sinan.ACBI, RAIZ_SINAN) == "2022"

    def test_ultimo_ano(self):
        assert sinan.ultimo_ano(RAIZ_SINAN) == "2025"

    def test_participacao_bate_com_a_soma(self):
        anual = sinan.notificacoes_por_agravo_e_ano(RAIZ_SINAN)
        linha = anual[(anual["agravo"] == sinan.ACBI)
                      & (anual["ano"] == "2025")].iloc[0]
        esperado = round(linha["notificacoes"] / linha["total_do_agravo"]
                         * 100, 2)
        assert linha["pct"] == esperado

    def test_o_denominador_e_do_proprio_sinan(self):
        """Nunca vínculo da RAIS nem profissional do CNES."""
        anual = sinan.notificacoes_por_agravo_e_ano(RAIZ_SINAN)
        comp = sinan.completude(RAIZ_SINAN)
        for _, linha in anual.iterrows():
            no_completude = comp[(comp["agravo"] == linha["agravo"])
                                 & (comp["ano"] == linha["ano"])]
            assert int(linha["total_do_agravo"]) == int(
                no_completude["total_notificacoes"].iloc[0])

    def test_a_participacao_do_acbi_e_alta(self):
        """Metade das notificações de material biológico é da enfermagem."""
        pct = sinan.participacao(sinan.ACBI, "2025", RAIZ_SINAN)
        assert 45 < pct < 65, pct


@precisa_dos_csvs
class TestViolencia:
    """O card duplo: os dois denominadores, sempre."""

    def test_devolve_os_dois_percentuais(self):
        dados = sinan.participacao_na_violencia(RAIZ_SINAN)
        assert dados["pct_sobre_todas"] > 0
        assert dados["pct_sobre_com_ocupacao"] > 0

    def test_o_de_com_ocupacao_e_maior(self):
        """Metade do VIOL não tem ocupação, então o segundo é ~2x o primeiro."""
        dados = sinan.participacao_na_violencia(RAIZ_SINAN)
        assert dados["pct_sobre_com_ocupacao"] > dados["pct_sobre_todas"]

    def test_os_denominadores_sao_diferentes(self):
        dados = sinan.participacao_na_violencia(RAIZ_SINAN)
        assert dados["com_ocupacao"] < dados["total"]
        assert dados["com_ocupacao"] + dados["sem_ocupacao"] == dados["total"]

    def test_os_percentuais_batem_com_as_contagens(self):
        d = sinan.participacao_na_violencia(RAIZ_SINAN)
        assert d["pct_sobre_todas"] == round(
            d["enfermagem"] / d["total"] * 100, 1)
        assert d["pct_sobre_com_ocupacao"] == round(
            d["enfermagem"] / d["com_ocupacao"] * 100, 1)

    def test_a_completude_do_viol_esta_melhorando(self):
        """Por isso a série do VIOL não se compara consigo mesma."""
        serie = sinan.completude_do_agravo(sinan.VIOL, RAIZ_SINAN)
        primeiro = float(serie.iloc[0]["pct_sem_ocupacao"])
        ultimo = float(serie.iloc[-1]["pct_sem_ocupacao"])
        assert ultimo < primeiro, (primeiro, ultimo)

    def test_metade_do_viol_nao_tem_ocupacao(self):
        serie = sinan.completude_do_agravo(sinan.VIOL, RAIZ_SINAN)
        assert (serie["pct_sem_ocupacao"] > 40).all()


@precisa_dos_csvs
class TestPerfilEEvolucao:
    def test_o_perfil_soma_100_por_categoria(self):
        tabela = sinan.perfil(sinan.por_sexo(RAIZ_SINAN), sinan.ACBI,
                              sinan.ORDEM_SEXO)
        soma = tabela.groupby("categoria")["pct"].sum()
        for categoria, valor in soma.items():
            assert 99.5 <= valor <= 100.5, (categoria, valor)

    @pytest.mark.parametrize("funcao,ordem", [
        ("por_sexo", sinan.ORDEM_SEXO),
        ("por_faixa_etaria", sinan.ORDEM_FAIXAS),
        ("por_raca", sinan.ORDEM_RACA),
    ])
    def test_a_ordem_pedida_e_respeitada(self, funcao, ordem):
        tabela = sinan.perfil(getattr(sinan, funcao)(RAIZ_SINAN), sinan.MENT,
                              ordem)
        for categoria in tabela["categoria"].unique():
            grupos = list(tabela[tabela["categoria"] == categoria]["grupo"])
            posicoes = [ordem.index(g) for g in grupos if g in ordem]
            assert posicoes == sorted(posicoes), grupos

    def test_o_perfil_acumula_os_anos(self):
        """Por ano, o transtorno mental teria dezenas por célula."""
        tabela = sinan.perfil(sinan.por_sexo(RAIZ_SINAN), sinan.MENT,
                              sinan.ORDEM_SEXO)
        bruto = sinan.por_sexo(RAIZ_SINAN)
        do_agravo = bruto[bruto["agravo"] == sinan.MENT]
        assert int(tabela["notificacoes"].sum()) == int(
            do_agravo["notificacoes"].sum())

    def test_a_evolucao_do_acbi_usa_a_escala_do_acbi(self):
        tabela = sinan.evolucao_do_agravo(sinan.ACBI, "2025", RAIZ_SINAN)
        rotulos = set(tabela["evolucao"])
        assert "Alta com conversão sorológica" in rotulos
        assert "Cura" not in rotulos, "escala do ACGR vazando no ACBI"

    def test_o_viol_nao_tem_evolucao(self):
        """EVOLUCAO está vazio em 99,9% das notificações do VIOL."""
        tabela = sinan.evolucao(RAIZ_SINAN)
        assert sinan.VIOL not in set(tabela["agravo"])

    def test_por_uf_traz_sigla(self):
        tabela = sinan.uf_do_agravo(sinan.ACBI, "2025", RAIZ_SINAN)
        assert "SP" in set(tabela["uf"])
        assert len(tabela) <= 28          # 27 UFs + sem informação

    def test_por_uf_e_so_contagem(self):
        """Nada de taxa: não há denominador de outra base aqui."""
        tabela = sinan.uf_do_agravo(sinan.ACBI, "2025", RAIZ_SINAN)
        assert list(tabela.columns) == ["uf", "notificacoes"]


class TestSemOsDados:
    """A aba tem de avisar, não quebrar."""

    def test_existe_e_falso_sem_a_pasta(self, tmp_path):
        assert not sinan.existe(tmp_path / "nao_existe")

    def test_existe_e_falso_com_pasta_vazia(self, tmp_path):
        assert not sinan.existe(tmp_path)

    def test_le_levanta_com_mensagem_util(self, tmp_path):
        with pytest.raises(sinan.SinanIndisponivel, match="sinan_por_ano"):
            sinan.le("sinan_por_ano", tmp_path)

    def test_esquema_quebrado_levanta(self, tmp_path):
        (tmp_path / "sinan_por_ano.csv").write_text(
            "agravo;outra_coisa\nACBI;1\n", encoding="utf-8-sig")
        with pytest.raises(sinan.EsquemaInesperado, match="por_ano"):
            sinan.le("sinan_por_ano", tmp_path)

    def test_esquema_inesperado_e_sinan_indisponivel(self):
        """A aba trata as duas com um aviso só."""
        assert issubclass(sinan.EsquemaInesperado, sinan.SinanIndisponivel)

    def test_arquivo_sem_esquema_declarado_passa(self, tmp_path):
        (tmp_path / "sinan_novo.csv").write_text("a;b\n1;2\n",
                                                 encoding="utf-8-sig")
        assert not sinan.le("sinan_novo", tmp_path).empty

    def test_perfil_de_tabela_vazia_nao_quebra(self):
        vazia = pd.DataFrame(columns=["agravo", "categoria", "rotulo",
                                      "grupo", "notificacoes"])
        assert sinan.perfil(vazia, sinan.ACBI, sinan.ORDEM_SEXO).empty
