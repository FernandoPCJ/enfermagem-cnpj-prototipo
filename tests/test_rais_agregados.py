"""
Testes da leitura dos agregados da RAIS.

Os testes de esquema e de soma de percentual rodam contra os CSVs reais
publicados em publicado/rais/2025/ — são agregados, não têm dado pessoal e
estão versionados, então valem como fixture. Os de ausência e de esquema
quebrado usam tmp_path.
"""

from __future__ import annotations

import pandas as pd
import pytest

import rais_agregados as rais
from protecao import RAIZ_PROJETO

RAIZ_RAIS = RAIZ_PROJETO / "publicado" / "rais"
TEM_DADOS = rais.existe(rais.ANO_PADRAO, RAIZ_RAIS)
precisa_dos_csvs = pytest.mark.skipif(
    not TEM_DADOS, reason="publicado/rais/2025 não está no repositório")


# --------------------------------------------------------------------------
# Cada CSV é lido com as colunas esperadas
# --------------------------------------------------------------------------


@precisa_dos_csvs
class TestEsquemaDosCsvs:
    @pytest.mark.parametrize("nome", sorted(rais.COLUNAS_ESPERADAS))
    def test_le_com_as_colunas_esperadas(self, nome):
        tabela = rais.le(nome, rais.ANO_PADRAO, RAIZ_RAIS)
        assert not tabela.empty, nome
        for coluna in rais.COLUNAS_ESPERADAS[nome]:
            assert coluna in tabela.columns, f"{nome}: falta {coluna}"

    def test_sao_treze_arquivos(self):
        assert len(rais.COLUNAS_ESPERADAS) == 13
        pasta = rais.pasta_do_ano(rais.ANO_PADRAO, RAIZ_RAIS)
        assert len(list(pasta.glob("*.csv"))) == 13

    @pytest.mark.parametrize("nome", sorted(rais.COLUNAS_ESPERADAS))
    def test_a_categoria_nao_veio_com_bom(self, nome):
        """O CSV tem BOM; sem utf-8-sig a primeira coluna vira '\\ufeffcategoria'."""
        tabela = rais.le(nome, rais.ANO_PADRAO, RAIZ_RAIS)
        assert not any(c.startswith("\ufeff") for c in tabela.columns), (
            f"{nome}: BOM na coluna — encoding errado")

    def test_as_quatro_categorias_conhecidas(self):
        tabela = rais.le("03_sexo", rais.ANO_PADRAO, RAIZ_RAIS)
        assert set(tabela["categoria"]) == {
            rais.CATEGORIA_ENFERMEIRO, rais.CATEGORIA_TECNICO,
            rais.CATEGORIA_AUXILIAR, rais.CATEGORIA_OUTROS}


# --------------------------------------------------------------------------
# Os percentuais fecham
# --------------------------------------------------------------------------


@precisa_dos_csvs
class TestPercentuaisFecham:
    """Cada recorte tem de somar ~100% dentro da categoria.

    É o teste que pega CSV truncado, categoria faltando ou percentual
    calculado sobre o denominador errado na geração.
    """

    RECORTES = {
        "02_faixa_etaria": "faixa_etaria",
        "03_sexo": "sexo",
        "04_raca_cor": "raca_cor",
        "05_horas_contratadas": "faixa_horas_semanais",
        "06_natureza_juridica": "natureza_juridica",
        "07_tipo_vinculo": "grupo",
    }

    @pytest.mark.parametrize("arquivo,coluna", RECORTES.items())
    def test_soma_entre_99_5_e_100_5(self, arquivo, coluna):
        tabela = rais.le(arquivo, rais.ANO_PADRAO, RAIZ_RAIS)
        soma = tabela.groupby("categoria")["pct_da_categoria"].sum()
        for categoria, valor in soma.items():
            assert 99.5 <= valor <= 100.5, (
                f"{arquivo} · {categoria}: soma {valor:.2f}%")

    @pytest.mark.parametrize("arquivo,coluna", RECORTES.items())
    def test_todas_as_categorias_presentes(self, arquivo, coluna):
        tabela = rais.le(arquivo, rais.ANO_PADRAO, RAIZ_RAIS)
        for categoria in rais.CATEGORIAS_PRINCIPAIS:
            assert categoria in set(tabela["categoria"]), (
                f"{arquivo}: falta {categoria}")

    def test_as_contagens_batem_com_o_controle(self):
        """ativos_31_12 do 00_controle tem de bater com a soma dos recortes."""
        ativos = rais.ativos_por_categoria(rais.ANO_PADRAO, RAIZ_RAIS)
        sexo = rais.le("03_sexo", rais.ANO_PADRAO, RAIZ_RAIS)
        soma = sexo.groupby("categoria")["ativos_31_12"].sum()
        for categoria, esperado in ativos.items():
            assert int(soma[categoria]) == int(esperado), categoria


# --------------------------------------------------------------------------
# As funções de leitura
# --------------------------------------------------------------------------


@precisa_dos_csvs
class TestFuncoes:
    def test_total_e_a_soma_das_tres(self):
        ativos = rais.ativos_por_categoria(rais.ANO_PADRAO, RAIZ_RAIS)
        esperado = sum(ativos[c] for c in rais.CATEGORIAS_PRINCIPAIS)
        assert rais.total_de_vinculos(rais.ANO_PADRAO, RAIZ_RAIS) == esperado

    def test_o_total_nao_inclui_outros_3222(self):
        ativos = rais.ativos_por_categoria(rais.ANO_PADRAO, RAIZ_RAIS)
        total = rais.total_de_vinculos(rais.ANO_PADRAO, RAIZ_RAIS)
        assert total + ativos[rais.CATEGORIA_OUTROS] == sum(ativos.values())

    def test_outros_3222_fica_fora_dos_graficos(self):
        for funcao in (rais.sexo, rais.faixa_etaria, rais.raca_cor,
                       rais.horas_contratadas, rais.natureza_juridica,
                       rais.tipo_vinculo, rais.afastamentos, rais.por_uf):
            tabela = funcao(rais.ANO_PADRAO, RAIZ_RAIS)
            assert rais.CATEGORIA_OUTROS not in set(tabela["categoria"]), (
                funcao.__name__)

    def test_rotulo_tem_acento(self):
        tabela = rais.sexo(rais.ANO_PADRAO, RAIZ_RAIS)
        rotulos = set(tabela["rotulo"])
        assert "Técnico de enfermagem" in rotulos
        assert "Tecnico de enfermagem" not in rotulos

    def test_pct_mulheres_e_recalculado_da_contagem(self):
        """Média dos percentuais daria outro número: as categorias têm
        tamanhos muito diferentes."""
        tabela = rais.sexo(rais.ANO_PADRAO, RAIZ_RAIS)
        total = tabela["ativos_31_12"].sum()
        feminino = tabela[tabela["sexo"] == "Feminino"]["ativos_31_12"].sum()
        assert rais.pct_mulheres(rais.ANO_PADRAO, RAIZ_RAIS) == round(
            feminino / total * 100, 1)

    def test_faixa_etaria_sem_ate_17(self):
        tabela = rais.faixa_etaria(rais.ANO_PADRAO, RAIZ_RAIS)
        assert rais.FAIXA_ETARIA_IGNORADA not in set(tabela["faixa_etaria"])

    def test_as_faixas_declaradas_existem_nos_dados(self):
        tabela = rais.faixa_etaria(rais.ANO_PADRAO, RAIZ_RAIS)
        assert set(tabela["faixa_etaria"]) == set(rais.FAIXAS_ETARIAS)

    def test_as_faixas_de_hora_declaradas_existem(self):
        tabela = rais.horas_contratadas(rais.ANO_PADRAO, RAIZ_RAIS)
        assert set(tabela["faixa_horas_semanais"]) == set(rais.FAIXAS_HORAS)

    def test_afastamentos_sem_a_linha_sem_afastamento(self):
        tabela = rais.afastamentos(rais.ANO_PADRAO, RAIZ_RAIS)
        assert rais.SEM_AFASTAMENTO not in set(tabela["causa_principal"])
        com = rais.afastamentos(rais.ANO_PADRAO, RAIZ_RAIS,
                                com_sem_afastamento=True)
        assert rais.SEM_AFASTAMENTO in set(com["causa_principal"])

    def test_pct_com_afastamento_e_o_complemento(self):
        tabela = rais.le("08_afastamentos", rais.ANO_PADRAO, RAIZ_RAIS)
        sem = tabela[tabela["causa_principal"] == rais.SEM_AFASTAMENTO]
        calculado = rais.pct_com_afastamento(rais.ANO_PADRAO, RAIZ_RAIS)
        for categoria in rais.CATEGORIAS_PRINCIPAIS:
            esperado = 100 - float(
                sem[sem["categoria"] == categoria]["pct_da_categoria"].iloc[0])
            achado = float(
                calculado[calculado["categoria"] == categoria]["pct"].iloc[0])
            assert abs(achado - round(esperado, 2)) < 0.01, categoria

    def test_grupo_pequeno_vira_outros(self):
        detalhado = rais.tipo_vinculo(rais.ANO_PADRAO, RAIZ_RAIS)
        agrupado = rais.tipo_vinculo_agrupado(rais.ANO_PADRAO, RAIZ_RAIS)
        assert len(set(agrupado["grupo"])) < len(set(detalhado["grupo"]))
        assert rais.ROTULO_OUTROS_GRUPOS in set(agrupado["grupo"])

    def test_agrupar_nao_perde_vinculo(self):
        detalhado = rais.tipo_vinculo(rais.ANO_PADRAO, RAIZ_RAIS)
        agrupado = rais.tipo_vinculo_agrupado(rais.ANO_PADRAO, RAIZ_RAIS)
        assert int(agrupado["ativos_31_12"].sum()) == int(
            detalhado["ativos_31_12"].sum())

    def test_grupo_grande_em_uma_categoria_sobrevive(self):
        """O piso é pelo máximo entre categorias, não pela média."""
        agrupado = rais.tipo_vinculo_agrupado(rais.ANO_PADRAO, RAIZ_RAIS)
        assert rais.GRUPO_TEMPORARIO_PUBLICO in set(agrupado["grupo"])

    def test_pct_temporario_publico_vem_dos_dados(self):
        tabela = rais.tipo_vinculo(rais.ANO_PADRAO, RAIZ_RAIS)
        linha = tabela[(tabela["categoria"] == rais.CATEGORIA_ENFERMEIRO)
                       & (tabela["grupo"] == rais.GRUPO_TEMPORARIO_PUBLICO)]
        assert rais.pct_temporario_publico(
            rais.CATEGORIA_ENFERMEIRO, rais.ANO_PADRAO, RAIZ_RAIS) == round(
            float(linha["pct_da_categoria"].sum()), 2)

    def test_mediana_do_enfermeiro(self):
        valor = rais.mediana_da_categoria(
            rais.CATEGORIA_ENFERMEIRO, rais.ANO_PADRAO, RAIZ_RAIS)
        assert valor and valor > 0

    @pytest.mark.parametrize("recorte", ["total", "raca", "sexo", "uf"])
    def test_recortes_de_remuneracao_existem(self, recorte):
        tabela = rais.remuneracao(recorte, rais.ANO_PADRAO, RAIZ_RAIS)
        assert not tabela.empty, recorte
        assert set(tabela["recorte"]) == {recorte}

    def test_rotatividade_e_desligados_sobre_vinculos(self):
        tabela = rais.rotatividade(rais.ANO_PADRAO, RAIZ_RAIS)
        linha = tabela.iloc[0]
        esperado = round(linha["desligados_no_ano"]
                         / linha["vinculos_no_ano"] * 100, 1)
        assert linha["pct_desligados"] == esperado

    def test_rotatividade_por_categoria_soma_as_ufs(self):
        por_categoria = rais.rotatividade_por_categoria(
            rais.ANO_PADRAO, RAIZ_RAIS)
        assert len(por_categoria) == len(rais.CATEGORIAS_PRINCIPAIS)
        assert (por_categoria["pct_desligados"] > 0).all()


# --------------------------------------------------------------------------
# Ausência e esquema quebrado
# --------------------------------------------------------------------------


class TestSemOsDados:
    """A aba tem de avisar, não quebrar."""

    def test_existe_e_falso_sem_a_pasta(self, tmp_path):
        assert not rais.existe("2025", tmp_path / "nao_existe")

    def test_existe_e_falso_com_pasta_vazia(self, tmp_path):
        (tmp_path / "2025").mkdir()
        assert not rais.existe("2025", tmp_path)

    def test_anos_publicados_vazio(self, tmp_path):
        assert rais.anos_publicados(tmp_path / "nao_existe") == []

    def test_le_levanta_com_mensagem_util(self, tmp_path):
        with pytest.raises(rais.RaisIndisponivel, match="03_sexo"):
            rais.le("03_sexo", "2025", tmp_path)

    def test_esquema_quebrado_levanta(self, tmp_path):
        pasta = tmp_path / "2025"
        pasta.mkdir()
        (pasta / "03_sexo.csv").write_text(
            "categoria;outra_coisa\nEnfermeiro;1\n", encoding="utf-8-sig")
        with pytest.raises(rais.EsquemaInesperado, match="sexo"):
            rais.le("03_sexo", "2025", tmp_path)

    def test_esquema_inesperado_e_rais_indisponivel(self):
        """A aba trata as duas com um aviso só."""
        assert issubclass(rais.EsquemaInesperado, rais.RaisIndisponivel)

    def test_arquivo_sem_esquema_declarado_passa(self, tmp_path):
        pasta = tmp_path / "2025"
        pasta.mkdir()
        (pasta / "99_novo.csv").write_text("a;b\n1;2\n", encoding="utf-8-sig")
        assert not rais.le("99_novo", "2025", tmp_path).empty


@precisa_dos_csvs
class TestAnosPublicados:
    def test_acha_o_ano(self):
        assert rais.ANO_PADRAO in rais.anos_publicados(RAIZ_RAIS)

    def test_existe_e_verdadeiro(self):
        assert rais.existe(rais.ANO_PADRAO, RAIZ_RAIS)
