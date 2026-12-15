"""
Testes dos agregados publicáveis do CNES.

Dados falsos e tmp_path. O teste central é o de fuga: nada que sai daqui
pode conter CNS, CPF, nome, registro de conselho ou CNPJ individual.
"""

from __future__ import annotations

import re

import pandas as pd
import pytest

import cnes
import cnes_agregados as agg
import cnes_cnv


# --------------------------------------------------------------------------
# Supressão
# --------------------------------------------------------------------------


class TestSuprimeCelulasPequenas:
    def test_de_1_a_4_viram_marca(self):
        assert agg.suprime_celulas_pequenas(
            [1, 2, 3, 4, 100], complementar=False) == [
            "<5", "<5", "<5", "<5", "100"]

    def test_5_passa(self):
        assert agg.suprime_celulas_pequenas([5, 100], complementar=False) == \
            ["5", "100"]

    def test_zero_nao_e_suprimido(self):
        """"Nenhum" não identifica ninguém."""
        assert agg.suprime_celulas_pequenas([0, 100], complementar=False) == \
            ["0", "100"]

    def test_complementar_fecha_a_subtracao(self):
        """Com uma só célula suprimida o valor volta por subtração."""
        assert agg.suprime_celulas_pequenas([3, 97]) == ["<5", "<5"]

    def test_complementar_escolhe_a_menor(self):
        resultado = agg.suprime_celulas_pequenas([3, 10, 90])
        assert resultado == ["<5", "<5", "90"]

    def test_complementar_dispensavel_com_duas_suprimidas(self):
        resultado = agg.suprime_celulas_pequenas([3, 2, 90, 80])
        assert resultado == ["<5", "<5", "90", "80"]

    def test_complementar_nao_age_sem_supressao_primaria(self):
        assert agg.suprime_celulas_pequenas([10, 90]) == ["10", "90"]

    def test_complementar_ignora_zeros_como_candidatos(self):
        """Suprimir um zero não esconde nada; tem de pegar o menor positivo."""
        assert agg.suprime_celulas_pequenas([3, 0, 50]) == ["<5", "0", "<5"]

    def test_celula_unica_e_suprimida_sozinha(self):
        assert agg.suprime_celulas_pequenas([3]) == ["<5"]

    def test_limite_configuravel(self):
        assert agg.suprime_celulas_pequenas(
            [8, 100], limite=10, complementar=False) == ["<5", "100"]

    def test_nulos_viram_zero(self):
        assert agg.suprime_celulas_pequenas(
            [None, 100], complementar=False) == ["0", "100"]


class TestAplicaSupressao:
    @pytest.fixture
    def longa(self):
        return pd.DataFrame({
            "municipio": ["A", "A", "B", "B"],
            "recorte": ["familia"] * 4,
            "categoria": ["08", "01"] * 2,
            "valor": [2, 500, 300, 400],
        })

    def test_suprime_dentro_do_grupo(self, longa):
        saida = agg.aplica_supressao(
            longa, ["municipio", "recorte"], "valor").set_index(
            ["municipio", "categoria"])
        assert saida.loc[("A", "08"), "valor"] == agg.MARCA_SUPRIMIDO
        assert saida.loc[("A", "01"), "valor"] == agg.MARCA_SUPRIMIDO
        assert saida.loc[("B", "08"), "valor"] == "300"

    def test_valor_vira_texto(self, longa):
        saida = agg.aplica_supressao(longa, ["municipio", "recorte"], "valor")
        assert all(isinstance(v, str) for v in saida["valor"])

    def test_tabela_vazia(self):
        vazia = pd.DataFrame(columns=["municipio", "recorte", "valor"])
        assert agg.aplica_supressao(vazia, ["municipio"], "valor").empty


# --------------------------------------------------------------------------
# Municípios
# --------------------------------------------------------------------------


@pytest.fixture
def tabela_municipio():
    return cnes_cnv.le_cnv_de_texto(
        "   6\n"
        "  1 CARUARU                        260410\n"
        "  2 LIMOEIRO                       260900\n"
        "  3 TIBAU                          240940\n"
        "  4 FORTALEZA                      230440\n"
        "  5 MUNICIPIO IGNORADO - PE        260000\n"
        "  6 IGNORADO OU EXTERIOR           999999\n")


class TestTabelaDeMunicipios:
    def test_uf_vem_do_prefixo_do_codigo(self, tabela_municipio):
        tabela = agg.tabela_de_municipios(tabela_municipio).set_index(
            "codigo_ibge")
        assert tabela.loc["260410", "uf"] == "PE"
        assert tabela.loc["240940", "uf"] == "RN"
        assert tabela.loc["230440", "uf"] == "CE"

    def test_marca_os_sinteticos(self, tabela_municipio):
        tabela = agg.tabela_de_municipios(tabela_municipio).set_index(
            "codigo_ibge")
        assert bool(tabela.loc["260000", "sintetico"])
        assert bool(tabela.loc["999999", "sintetico"])
        assert not bool(tabela.loc["260410", "sintetico"])

    def test_sem_tabela(self):
        assert agg.tabela_de_municipios(None).empty

    def test_fernando_de_noronha(self):
        """Código de Território Federal que o CNES mantém; hoje é PE."""
        assert agg.uf_do_codigo_ibge("200010") == "PE"

    def test_codigo_desconhecido_nao_tem_uf(self):
        assert agg.uf_do_codigo_ibge("990000") == ""

    def test_codigo_sujo(self):
        assert agg.uf_do_codigo_ibge(" 26.0410 ") == "PE"


class TestChavesDeMunicipio:
    """A função que o bug de casamento zero obrigou a existir."""

    def test_aceita_conjunto_de_tuplas(self):
        assert agg.chaves_de_municipio({("PE", "CARUARU")}) == \
            {("PE", "CARUARU")}

    def test_aceita_dataframe_do_cofen(self):
        df = pd.DataFrame({"uf": ["ce", "PE"],
                           "municipio_normalizado": ["FORTALEZA", "CARUARU"]})
        assert agg.chaves_de_municipio(df) == {("CE", "FORTALEZA"),
                                               ("PE", "CARUARU")}

    def test_aceita_dataframe_da_receita_e_normaliza(self):
        df = pd.DataFrame({"uf": ["CE"], "municipio_descricao": ["Fortaleza"]})
        assert agg.chaves_de_municipio(df) == {("CE", "FORTALEZA")}

    def test_dataframe_sem_coluna_de_nome_estoura(self):
        """Era isto que passava silenciosamente e dava casamento zero."""
        df = pd.DataFrame({"uf": ["CE"], "outra_coisa": ["x"]})
        with pytest.raises(ValueError, match="municipio_normalizado"):
            agg.chaves_de_municipio(df)

    def test_dataframe_sem_uf_estoura(self):
        with pytest.raises(ValueError, match="'uf'"):
            agg.chaves_de_municipio(pd.DataFrame({"municipio": ["X"]}))

    def test_tipo_desconhecido_estoura(self):
        with pytest.raises(TypeError):
            agg.chaves_de_municipio("CE,FORTALEZA")

    def test_tupla_errada_estoura(self):
        with pytest.raises(ValueError, match="inesperada"):
            agg.chaves_de_municipio([("CE", "FORTALEZA", "demais")])

    def test_none_e_vazio(self):
        assert agg.chaves_de_municipio(None) == set()


class TestCasamentoDoCnes:
    def test_conta_os_dois_sentidos(self, tabela_municipio):
        municipios = agg.tabela_de_municipios(tabela_municipio)
        chaves = {("PE", "CARUARU"), ("PE", "LIMOEIRO"), ("CE", "FORTALEZA"),
                  ("SP", "SAO PAULO")}
        relatorio = agg.casamento_do_cnes(municipios, chaves, fonte="teste")
        assert relatorio["municipios_cnes"] == 4     # sem os 2 sintéticos
        assert relatorio["cnes_casados"] == 3
        assert relatorio["pct_cnes"] == 75.0
        # SAO PAULO está na fonte e não no CNES de teste
        assert relatorio["municipios_fonte"] == 4
        assert relatorio["fonte_casada"] == 3

    def test_lista_os_sem_par_dos_dois_lados(self, tabela_municipio):
        municipios = agg.tabela_de_municipios(tabela_municipio)
        relatorio = agg.casamento_do_cnes(
            municipios, {("PE", "CARUARU"), ("SP", "SAO PAULO")})
        assert set(relatorio["sem_par_no_cnes"]["municipio"]) == {
            "FORTALEZA", "LIMOEIRO", "TIBAU"}
        assert list(relatorio["sem_par_na_fonte"]["municipio"]) == ["SAO PAULO"]

    def test_ordena_os_sem_par_por_profissionais(self, tabela_municipio):
        municipios = agg.tabela_de_municipios(tabela_municipio)
        contagens = pd.DataFrame({
            "uf": ["PE", "RN", "CE"],
            "municipio": ["LIMOEIRO", "TIBAU", "FORTALEZA"],
            "profissionais": [10, 900, 50]})
        relatorio = agg.casamento_do_cnes(
            municipios, {("PE", "CARUARU")}, contagens)
        assert list(relatorio["sem_par_no_cnes"]["municipio"]) == [
            "TIBAU", "FORTALEZA", "LIMOEIRO"]

    def test_total_suprimido_ordena_como_quatro(self, tabela_municipio):
        municipios = agg.tabela_de_municipios(tabela_municipio)
        contagens = pd.DataFrame({
            "uf": ["PE", "RN"], "municipio": ["LIMOEIRO", "TIBAU"],
            "profissionais": ["<5", "2"]})
        relatorio = agg.casamento_do_cnes(
            municipios, {("PE", "CARUARU")}, contagens)
        ordem = list(relatorio["sem_par_no_cnes"]["municipio"])
        assert ordem.index("LIMOEIRO") < ordem.index("TIBAU")

    def test_sinteticos_nao_entram(self, tabela_municipio):
        municipios = agg.tabela_de_municipios(tabela_municipio)
        relatorio = agg.casamento_do_cnes(municipios, {("PE", "CARUARU")})
        assert "IGNORADO OU EXTERIOR" not in set(
            relatorio["sem_par_no_cnes"]["municipio"])

    def test_fonte_vazia(self, tabela_municipio):
        municipios = agg.tabela_de_municipios(tabela_municipio)
        relatorio = agg.casamento_do_cnes(municipios, set())
        assert relatorio["cnes_casados"] == 0
        assert relatorio["municipios_cnes"] == 4


class TestComposicaoComOCofen:
    """O teste que faltava: compor com a função real, não com um set meu.

    O bug de casamento zero passou porque o teste de unidade passava um
    conjunto de tuplas e o chamador passava o DataFrame de
    `cofen.chaves_da_receita`. O teste concordou comigo em vez de conferir o
    chamador. Estes exercitam a composição de verdade.
    """

    @pytest.fixture
    def municipios(self, tabela_municipio):
        return agg.tabela_de_municipios(tabela_municipio)

    def test_com_o_retorno_de_chaves_da_receita(self, municipios):
        from cofen import chaves_da_receita
        receita = pd.DataFrame({
            "uf": ["PE", "PE", "CE"],
            "municipio_descricao": ["Caruaru", "Limoeiro", "Fortaleza"]})
        relatorio = agg.casamento_do_cnes(
            municipios, chaves_da_receita(receita))
        assert relatorio["cnes_casados"] == 3, (
            "a composição com chaves_da_receita voltou a quebrar")
        assert relatorio["pct_fonte"] == 100.0

    def test_com_o_formato_do_parquet_publicado_do_cofen(self, municipios):
        """profissionais_municipio.parquet tem uf + municipio_normalizado."""
        publicado = pd.DataFrame({
            "uf": ["PE", "PE", "CE", "RN"],
            "municipio_normalizado": ["CARUARU", "LIMOEIRO", "FORTALEZA",
                                      "TIBAU"],
            "municipio_cofen": ["Caruaru", "Limoeiro", "Fortaleza", "Tibau"],
            "total_profissionais": [100, 20, 5000, 7]})
        relatorio = agg.casamento_do_cnes(municipios, publicado)
        assert relatorio["cnes_casados"] == 4
        assert relatorio["pct_cnes"] == 100.0

    def test_dataframe_de_chaves_nao_e_mais_tratado_como_conjunto(self):
        """`tupla in DataFrame` olha os NOMES DE COLUNA: sempre False."""
        from cofen import chaves_da_receita
        df = chaves_da_receita(pd.DataFrame({
            "uf": ["CE"], "municipio_descricao": ["Fortaleza"]}))
        assert ("CE", "FORTALEZA") not in df        # o bug, documentado
        assert ("CE", "FORTALEZA") in agg.chaves_de_municipio(df)


class TestCasosReaisDeCasamento:
    """Municípios que já deram trabalho, com a grafia dos dois lados.

    Estes não dependem de arquivo real: fixam a grafia que o CNES usa contra
    a que a Receita/COFEN usa, que é onde o casamento quebra.
    """

    # (código IBGE, nome COMO O CNES ESCREVE, UF, nome como a Receita
    # escreve). Os códigos e as grafias do lado do CNES foram conferidos
    # contra o br_municip_completo.cnv real — eu havia inventado dois
    # (353060 é MOGI DAS CRUZES, 240100 é APODI) e o teste passava porque a
    # tabela falsa era montada do meu próprio par.
    CASOS = [
        ("120040", "RIO BRANCO", "AC", "Rio Branco"),
        ("230440", "FORTALEZA", "CE", "Fortaleza"),
        ("260545", "FERNANDO DE NORONHA", "PE", "Fernando de Noronha"),
        ("353080", "MOGI MIRIM", "SP", "Mogi-Mirim"),
        ("240020", "ACU", "RN", "Açu"),
        ("330380", "PARATY", "RJ", "Paraty"),
    ]

    @pytest.mark.parametrize("codigo,nome_cnes,uf,nome_receita", CASOS)
    def test_casa(self, codigo, nome_cnes, uf, nome_receita):
        from cofen import chave_municipio
        tabela = cnes_cnv.le_cnv_de_texto(
            f"   1\n  1 {nome_cnes:<34} {codigo}\n")
        municipios = agg.tabela_de_municipios(tabela)
        assert municipios.iloc[0]["uf"] == uf, "UF errada pelo código"
        chaves = {chave_municipio(uf, nome_receita)}
        relatorio = agg.casamento_do_cnes(municipios, chaves)
        assert relatorio["cnes_casados"] == 1, (
            f"{nome_cnes} ({codigo}) não casou com {nome_receita!r}")

    def test_noronha_pelo_codigo_historico_tambem(self):
        """O CNES tem Noronha nos dois códigos: 200010 e 260545."""
        from cofen import chave_municipio
        tabela = cnes_cnv.le_cnv_de_texto(
            "   1\n  1 FERNANDO DE NORONHA                200010\n")
        municipios = agg.tabela_de_municipios(tabela)
        relatorio = agg.casamento_do_cnes(
            municipios, {chave_municipio("PE", "Fernando de Noronha")})
        assert relatorio["cnes_casados"] == 1

    def test_todos_de_uma_vez(self):
        from cofen import chave_municipio
        linhas = "".join(f"  {i} {nome:<34} {codigo}\n" for i, (codigo, nome, _, _)
                         in enumerate(self.CASOS, start=1))
        tabela = cnes_cnv.le_cnv_de_texto(f"   {len(self.CASOS)}\n{linhas}")
        municipios = agg.tabela_de_municipios(tabela)
        chaves = {chave_municipio(uf, nome)
                  for _, _, uf, nome in self.CASOS}
        relatorio = agg.casamento_do_cnes(municipios, chaves)
        assert relatorio["pct_cnes"] == 100.0
        assert relatorio["pct_fonte"] == 100.0


# --------------------------------------------------------------------------
# Recortes
# --------------------------------------------------------------------------


@pytest.fixture
def pf():
    """12 vínculos de 8 profissionais em 2 municípios de PE."""
    return pd.DataFrame({
        "CNES": ["1", "1", "2", "2", "2", "3", "3", "4", "4", "5", "5", "6"],
        "CBO": ["223505", "322205", "322230", "223505", "322205", "322230",
                "223505", "322205", "223505", "322230", "223505", "322205"],
        "CNS_PROF": ["p1", "p2", "p3", "p1", "p4", "p5",
                     "p6", "p7", "p8", "p2", "p1", "p3"],
        "NOMEPROF": [f"NOME {i}" for i in range(12)],
        "CPF_CNPJ": ["11111111000101"] * 6 + ["22222222000102"] * 6,
        "PF_PJ": ["3"] * 12,
        "VINCULAC": ["080600", "010101", "080400", "010101", "080600",
                     "010500", "021000", "080600", "010101", "080400",
                     "010101", "010101"],
        "NAT_JUR": ["2127"] * 6 + ["1244"] * 6,
        "CODUFMUN": ["260410"] * 7 + ["260900"] * 5,
        "HORA_AMB": [40, 30, 20, 40, 44, 40, 12, 40, 40, 30, 20, 40],
    })


@pytest.fixture
def mapa(pf):
    return cnes.mapa_de_colunas(pf)


class TestRecortesDaUf:
    def test_tem_os_seis_recortes(self, pf, mapa):
        recortes = agg.recortes_da_uf(pf, mapa)
        assert set(recortes["recorte"]) == {
            agg.RECORTE_CLASSE, agg.RECORTE_FAMILIA, agg.RECORTE_CODIGO,
            agg.RECORTE_FORMA, agg.RECORTE_JORNADA, agg.RECORTE_VINCULOS}

    def test_a_forma_soma_o_total_de_vinculos(self, pf, mapa):
        recortes = agg.recortes_da_uf(pf, mapa)
        forma = recortes[recortes["recorte"] == agg.RECORTE_FORMA]
        assert int(forma["valor"].sum()) == len(pf)
        assert set(forma["unidade"]) == {agg.UNIDADE_VINCULOS}

    def test_a_forma_separa_pj_de_intermediado(self, pf, mapa):
        """080400 é intermediado e NÃO é PJ; 080501 seria PJ."""
        recortes = agg.recortes_da_uf(pf, mapa)
        forma = dict(zip(
            recortes[recortes["recorte"] == agg.RECORTE_FORMA]["categoria"],
            recortes[recortes["recorte"] == agg.RECORTE_FORMA]["valor"]))
        familia = dict(zip(
            recortes[recortes["recorte"] == agg.RECORTE_FAMILIA]["categoria"],
            recortes[recortes["recorte"] == agg.RECORTE_FAMILIA]["valor"]))
        assert familia.get("08", 0) > 0
        assert cnes.FORMA_PJ not in forma

    def test_classe_separa_enfermeiro_tecnico_auxiliar(self, pf, mapa):
        recortes = agg.recortes_da_uf(pf, mapa)
        classe = recortes[recortes["recorte"] == agg.RECORTE_CLASSE]
        contagem = dict(zip(classe["categoria"], classe["valor"]))
        assert contagem[cnes.CLASSE_ENFERMEIRO] == 5
        assert contagem[cnes.CLASSE_TECNICO] == 4
        assert contagem[cnes.CLASSE_AUXILIAR] == 3

    def test_vinculos_somam_o_total_em_cada_recorte_de_vinculo(self, pf, mapa):
        recortes = agg.recortes_da_uf(pf, mapa)
        for recorte in (agg.RECORTE_CLASSE, agg.RECORTE_FAMILIA,
                        agg.RECORTE_CODIGO, agg.RECORTE_FORMA):
            linhas = recortes[recortes["recorte"] == recorte]
            assert set(linhas["unidade"]) == {agg.UNIDADE_VINCULOS}, recorte
            assert int(linhas["valor"].sum()) == len(pf), recorte

    def test_profissionais_somam_os_distintos(self, pf, mapa):
        recortes = agg.recortes_da_uf(pf, mapa)
        distintos = pf["CNS_PROF"].nunique()
        for recorte in (agg.RECORTE_JORNADA, agg.RECORTE_VINCULOS):
            linhas = recortes[recortes["recorte"] == recorte]
            assert set(linhas["unidade"]) == {agg.UNIDADE_PROFISSIONAIS}, recorte
            assert int(linhas["valor"].sum()) == distintos, recorte

    def test_familia_usa_so_o_primeiro_nivel(self, pf, mapa, tmp_path):
        # o .dbf é a fonte real dos rótulos de vínculo; o .cnv tira o "08"
        # da frente, tratando-o como coluna de hierarquia
        from test_cnes_cnv import escreve_dbf
        caminho = tmp_path / "VINCULO.dbf"
        escreve_dbf(caminho, [
            ("080000", "08 INTERMEDIADO"),
            ("080600", "08 INTERMEDIADO / 06 COOPERADO")])
        tabela = cnes_cnv.le_dbf_dominio(caminho)
        recortes = agg.recortes_da_uf(pf, mapa, tabela)
        familia = recortes[recortes["recorte"] == agg.RECORTE_FAMILIA]
        assert "08 INTERMEDIADO" in set(familia["categoria"])
        assert not any("COOPERADO" in c for c in familia["categoria"])

    def test_familia_sem_tabela_usa_os_dois_digitos(self, pf, mapa):
        recortes = agg.recortes_da_uf(pf, mapa)
        familia = recortes[recortes["recorte"] == agg.RECORTE_FAMILIA]
        assert set(familia["categoria"]) == {"08", "01", "02"}

    def test_vazio(self, pf, mapa):
        assert agg.recortes_da_uf(pf.iloc[0:0], mapa).empty


class TestFaixaDeJornada:
    @pytest.mark.parametrize("horas,esperado", [
        (40, "até 40h"), (20, "até 40h"), (41, "41 a 60h"), (60, "41 a 60h"),
        (61, "61 a 80h"), (80, "61 a 80h"), (81, "acima de 80h"),
        (200, "acima de 80h"), (None, "sem informação")])
    def test_cortes(self, horas, esperado):
        assert agg.faixa_de_jornada(horas) == esperado


class TestRotuloDeNumeroDeVinculos:
    @pytest.mark.parametrize("quantos,esperado", [
        (1, "1"), (2, "2"), (3, "3"), (4, "4 ou mais"), (9, "4 ou mais")])
    def test_rotulos(self, quantos, esperado):
        assert agg.rotulo_de_numero_de_vinculos(quantos) == esperado


class TestTotaisDaUf:
    def test_conta_tudo(self, pf, mapa):
        totais = agg.totais_da_uf(pf, mapa)
        assert totais == {"vinculos": 12, "profissionais": 8,
                          "estabelecimentos": 6}


class TestMunicipios:
    @pytest.fixture
    def municipios(self, tabela_municipio):
        return agg.tabela_de_municipios(tabela_municipio)

    def test_totais_por_municipio(self, pf, mapa, municipios):
        tabela = agg.totais_do_municipio(
            pf, mapa, municipios, suprimir_totais=False).set_index("municipio")
        assert int(tabela.loc["CARUARU", "vinculos"]) == 7
        assert int(tabela.loc["LIMOEIRO", "vinculos"]) == 5
        assert tabela.loc["CARUARU", "uf"] == "PE"

    def test_totais_pequenos_suprimidos(self, pf, mapa, municipios):
        pequeno = pf.head(3).copy()
        pequeno["CODUFMUN"] = "260900"
        tabela = agg.totais_do_municipio(pequeno, mapa, municipios)
        assert tabela.iloc[0]["vinculos"] == agg.MARCA_SUPRIMIDO

    def test_profissionais_podem_se_repetir_entre_municipios(
            self, pf, mapa, municipios):
        """p1 e p2 trabalham nos dois: a soma passa do total da UF."""
        tabela = agg.totais_do_municipio(
            pf, mapa, municipios, suprimir_totais=False)
        assert int(tabela["profissionais"].sum()) > 8

    def test_codigo_sintetico_vira_sem_municipio(self, pf, mapa, municipios):
        sujo = pf.copy()
        sujo.loc[0, "CODUFMUN"] = "999999"
        tabela = agg.totais_do_municipio(
            sujo, mapa, municipios, suprimir_totais=False)
        assert agg.ROTULO_SEM_MUNICIPIO in set(tabela["municipio"])

    def test_recortes_do_municipio_sao_texto(self, pf, mapa, municipios):
        recortes = agg.recortes_do_municipio(pf, mapa, municipios)
        assert all(isinstance(v, str) for v in recortes["valor"])

    def test_celulas_pequenas_suprimidas_no_municipio(
            self, pf, mapa, municipios):
        recortes = agg.recortes_do_municipio(pf, mapa, municipios)
        assert agg.MARCA_SUPRIMIDO in set(recortes["valor"])

    def test_sem_supressao_complementar(self, pf, mapa, municipios):
        com = agg.recortes_do_municipio(pf, mapa, municipios)
        sem = agg.recortes_do_municipio(pf, mapa, municipios,
                                        complementar=False)
        quantas = lambda t: int((t["valor"] == agg.MARCA_SUPRIMIDO).sum())
        assert quantas(com) >= quantas(sem)


class TestRecortesGrossosDoMunicipio:
    """Item 2: no município o detalhe sai e entram categorias grossas."""

    @pytest.fixture
    def municipios(self, tabela_municipio):
        return agg.tabela_de_municipios(tabela_municipio)

    def test_municipio_nao_tem_familia_nem_codigo(self, pf, mapa, municipios):
        recortes = agg.recortes_do_municipio(pf, mapa, municipios)
        assert agg.RECORTE_FAMILIA not in set(recortes["recorte"])
        assert agg.RECORTE_CODIGO not in set(recortes["recorte"])

    def test_municipio_tem_vinculo_em_tres_grupos(self, pf, mapa, municipios):
        recortes = agg.recortes_do_municipio(pf, mapa, municipios)
        grupos = recortes[recortes["recorte"] == agg.RECORTE_VINCULO_GRUPO]
        assert set(grupos["categoria"]) <= set(agg.ORDEM_DOS_GRUPOS)

    def test_municipio_tem_jornada_em_duas_faixas(self, pf, mapa, municipios):
        recortes = agg.recortes_do_municipio(pf, mapa, municipios)
        jornada = recortes[recortes["recorte"] == agg.RECORTE_JORNADA_CURTA]
        assert set(jornada["categoria"]) <= set(agg.ROTULOS_JORNADA_CURTA)
        assert agg.RECORTE_JORNADA not in set(recortes["recorte"])

    def test_uf_mantem_o_detalhe(self, pf, mapa):
        recortes = agg.recortes_da_uf(pf, mapa)
        assert agg.RECORTE_FAMILIA in set(recortes["recorte"])
        assert agg.RECORTE_CODIGO in set(recortes["recorte"])
        assert agg.RECORTE_JORNADA in set(recortes["recorte"])

    def test_agrupar_salva_celulas_que_o_detalhe_suprimiria(self, municipios):
        """É o motivo do item 2, demonstrado.

        21 vínculos num município, espalhados por 6 códigos de 3 grupos: cada
        código tem 3 ou 4 vínculos (suprimido), mas cada grupo tem 7
        (publicado). No detalhe não sobraria nada; agrupado sobra tudo.
        """
        codigos = (["010101"] * 4 + ["010500"] * 3      # emprego direto: 7
                   + ["080400"] * 4 + ["080200"] * 3    # via terceira: 7
                   + ["021000"] * 4 + ["020900"] * 3)   # sem emprego: 7
        grande = pd.DataFrame({
            "CNES": [str(i) for i in range(21)],
            "CBO": ["223505"] * 21,
            "CNS_PROF": [f"q{i}" for i in range(21)],
            "VINCULAC": codigos,
            "CODUFMUN": ["260410"] * 21,
            "HORA_AMB": [40] * 21})
        mapa_grande = cnes.mapa_de_colunas(grande)

        agrupado = agg.recortes_do_municipio(grande, mapa_grande, municipios)
        grupos = agrupado[agrupado["recorte"] == agg.RECORTE_VINCULO_GRUPO]
        assert len(grupos) == 3
        assert agg.MARCA_SUPRIMIDO not in set(grupos["valor"])
        assert sorted(grupos["valor"]) == ["7", "7", "7"]

        # o mesmo recorte no detalhe: todos os 6 códigos cairiam
        detalhe = agg.aplica_supressao(
            pd.DataFrame({"g": ["m"] * 6, "valor": [4, 3, 4, 3, 4, 3]}),
            ["g"], "valor")
        assert set(detalhe["valor"]) == {agg.MARCA_SUPRIMIDO}

    def test_tem_menos_celulas_que_o_detalhe(self, pf, mapa, municipios):
        grosso = agg.recortes_do_municipio(pf, mapa, municipios)
        por_uf = agg.recortes_da_uf(pf, mapa)
        categorias_municipio = grosso.groupby("recorte")["categoria"].nunique()
        categorias_uf = por_uf.groupby("recorte")["categoria"].nunique()
        assert categorias_municipio[agg.RECORTE_VINCULO_GRUPO] <= 3
        assert categorias_uf[agg.RECORTE_CODIGO] > 3

    def test_unidade_presente_no_municipio(self, pf, mapa, municipios):
        recortes = agg.recortes_do_municipio(pf, mapa, municipios)
        assert set(recortes["unidade"]) == {agg.UNIDADE_VINCULOS,
                                           agg.UNIDADE_PROFISSIONAIS}


class TestGrupoDoVinculo:
    @pytest.mark.parametrize("codigo,esperado", [
        ("010101", agg.GRUPO_DIRETO), ("100100", agg.GRUPO_DIRETO),
        ("080400", agg.GRUPO_TERCEIRA), ("080100", agg.GRUPO_TERCEIRA),
        ("020900", agg.GRUPO_SEM_EMPREGO),   # pessoa jurídica
        ("080501", agg.GRUPO_SEM_EMPREGO),   # pessoa jurídica
        ("080600", agg.GRUPO_SEM_EMPREGO),   # cooperado
        ("021000", agg.GRUPO_SEM_EMPREGO),   # autônomo PF
        ("050101", agg.GRUPO_OUTROS), ("090100", agg.GRUPO_OUTROS),
    ])
    def test_grupos(self, codigo, esperado):
        assert agg.grupo_do_vinculo(codigo) == esperado

    def test_familia_nova_cai_em_outros_e_nao_desaparece(self):
        """Código novo do DATASUS não pode sumir da contagem."""
        assert agg.grupo_do_vinculo("990000") == agg.GRUPO_OUTROS

    def test_via_terceira_nao_se_mistura_com_sem_emprego(self):
        """O erro que o recorte corrige: 080400 tem carteira, 080501 não."""
        assert agg.grupo_do_vinculo("080400") == agg.GRUPO_TERCEIRA
        assert agg.grupo_do_vinculo("080501") == agg.GRUPO_SEM_EMPREGO

    def test_vazio(self):
        assert agg.grupo_do_vinculo("") == agg.GRUPO_OUTROS


class TestFaixaDeJornadaCurta:
    @pytest.mark.parametrize("horas,esperado", [
        (40, "até 60h"), (60, "até 60h"), (60.5, "acima de 60h"),
        (61, "acima de 60h"), (200, "acima de 60h"),
        (None, "sem informação")])
    def test_corte_em_60_inclusive(self, horas, esperado):
        assert agg.faixa_de_jornada_curta(horas) == esperado


class TestNaturezaPorFamilia:
    def test_cruza(self, pf, mapa):
        tabela = agg.natureza_por_familia(pf, mapa)
        assert int(tabela["vinculos"].sum()) == len(pf)
        assert set(tabela["natureza"]) == {"2127", "1244"}

    def test_sem_coluna(self, pf, mapa):
        assert agg.natureza_por_familia(
            pf.drop(columns=["NAT_JUR"]), mapa).empty


# --------------------------------------------------------------------------
# Acumulador e dedup nacional
# --------------------------------------------------------------------------


class TestAcumulador:
    @pytest.fixture
    def municipios(self, tabela_municipio):
        return agg.tabela_de_municipios(tabela_municipio)

    @pytest.fixture
    def duas_ufs(self, pf, mapa, municipios):
        """PE e um RN que compartilha p1 e p2 com PE."""
        rn = pf.copy()
        rn["CODUFMUN"] = "240940"
        rn["CNS_PROF"] = ["p1", "p2"] + [f"r{i}" for i in range(10)]
        acumulador = agg.Acumulador()
        acumulador.junta_uf("PE", pf, mapa, municipios, {})
        acumulador.junta_uf("RN", rn, cnes.mapa_de_colunas(rn), municipios, {})
        return acumulador

    def test_dedup_nacional_pelo_cns(self, duas_ufs):
        nacional = duas_ufs.nacional()
        assert nacional["vinculos"] == 24
        assert nacional["profissionais_somando_ufs"] == 20   # 8 + 12
        assert nacional["profissionais_deduplicados"] == 18  # p1 e p2 repetem
        assert nacional["em_mais_de_uma_uf"] == 2

    def test_recortes_nacionais_somam_as_duas_ufs(self, duas_ufs):
        recortes = duas_ufs.recortes_nacionais()
        distintos = duas_ufs.nacional()["profissionais_deduplicados"]
        for recorte in (agg.RECORTE_JORNADA, agg.RECORTE_VINCULOS):
            linhas = recortes[recortes["recorte"] == recorte]
            assert int(linhas["valor"].sum()) == distintos, recorte

    def test_jornada_nacional_soma_as_ufs_da_pessoa(self, duas_ufs):
        """p1 tem 3 vínculos em PE e 1 em RN: 4 no Brasil."""
        recortes = duas_ufs.recortes_nacionais()
        quantos = recortes[recortes["recorte"] == agg.RECORTE_VINCULOS]
        assert "4 ou mais" in set(quantos["categoria"])

    def test_tabela_de_ufs(self, duas_ufs):
        tabela = duas_ufs.tabela_ufs()
        assert list(tabela["uf"]) == ["PE", "RN"]

    def test_esquece_identificadores(self, duas_ufs):
        duas_ufs.esquece_identificadores()
        assert duas_ufs.nacional()["profissionais_deduplicados"] == 0

    def test_acumulador_vazio(self):
        vazio = agg.Acumulador()
        assert vazio.nacional()["vinculos"] == 0
        assert vazio.tabela_ufs().empty
        assert vazio.recortes_nacionais().empty


class TestLigacaoDaUf:
    def test_quadro_da_uf(self, pf, mapa):
        receita = pd.DataFrame({
            "cnpj_completo": ["11111111000101", "33333333000103"],
            "natureza_juridica": ["2127", "2127"],
            "natureza_juridica_descricao": ["SCP"] * 2,
            "situacao_cadastral_descricao": ["ATIVA", "ATIVA"],
            "uf": ["PE", "PE"]})
        linha = agg.ligacao_da_uf(pf, mapa, receita, "PE", "2127")
        assert linha["uf"] == "PE"
        assert linha["scp_ativas_receita"] == 2
        assert linha["scp_com_vinculo_cnes"] == 1
        assert linha["scp_ativas_sem_vinculo"] == 1

    def test_conta_vinculos_em_cooperativa(self, pf, mapa):
        cooperativa = pf.copy()
        cooperativa["NAT_JUR"] = agg.NATUREZA_COOPERATIVA
        receita = pd.DataFrame(columns=[
            "cnpj_completo", "natureza_juridica",
            "natureza_juridica_descricao", "situacao_cadastral_descricao", "uf"])
        linha = agg.ligacao_da_uf(cooperativa, mapa, receita, "PE", "2127")
        assert linha["vinculos_em_cooperativa"] == len(pf)


# --------------------------------------------------------------------------
# Fuga de dado pessoal
# --------------------------------------------------------------------------


class TestNadaDePessoal:
    """O teste que importa: nenhum agregado pode conter identificador."""

    @pytest.fixture
    def tudo(self, pf, mapa, tabela_municipio):
        municipios = agg.tabela_de_municipios(tabela_municipio)
        acumulador = agg.Acumulador()
        receita = pd.DataFrame({
            "cnpj_completo": ["11111111000101"],
            "natureza_juridica": ["2127"],
            "natureza_juridica_descricao": ["SCP"],
            "situacao_cadastral_descricao": ["ATIVA"],
            "uf": ["PE"]})
        acumulador.junta_uf("PE", pf, mapa, municipios, {}, receita, "2127")
        return {
            "ufs": acumulador.tabela_ufs(),
            "recortes_uf": acumulador.tabela_recortes_uf(),
            "municipios": acumulador.tabela_municipios(),
            "recortes_municipio": acumulador.tabela_recortes_municipio(),
            "natureza": acumulador.tabela_natureza(),
            "ligacao": acumulador.tabela_ligacao(),
            "nacionais": acumulador.recortes_nacionais(),
        }

    def test_nenhuma_coluna_sensivel(self, tudo):
        proibidas = {"CNS_PROF", "NOMEPROF", "CPF_CNPJ", "CNPJ_MAN",
                     "_id", "cns", "cpf", "nome"}
        for nome, tabela in tudo.items():
            cruas = {c.lower() for c in tabela.columns}
            assert not (cruas & {p.lower() for p in proibidas}), nome

    def test_nenhum_cns_nos_valores(self, tudo, pf):
        identificadores = set(pf["CNS_PROF"]) | set(pf["NOMEPROF"])
        for nome, tabela in tudo.items():
            texto = tabela.to_string()
            for identificador in identificadores:
                assert identificador not in texto, f"{nome}: {identificador}"

    def test_nenhum_cnpj_de_14_digitos(self, tudo):
        padrao = re.compile(r"\d{14}")
        for nome, tabela in tudo.items():
            achados = padrao.findall(tabela.to_string())
            assert not achados, f"{nome}: {achados}"

    def test_recortes_de_municipio_nao_tem_valor_numerico_cru(self, tudo):
        """Guardar o inteiro ao lado desfaria a supressão."""
        tabela = tudo["recortes_municipio"]
        numericas = [c for c in tabela.columns
                     if pd.api.types.is_numeric_dtype(tabela[c])]
        assert not numericas


class TestInvarianteDaSupressao:
    """A propriedade que a supressão precisa garantir, em muitos casos."""

    @staticmethod
    def _quantas(valores):
        saida = agg.suprime_celulas_pequenas(valores)
        return sum(1 for v in saida if v == agg.MARCA_SUPRIMIDO)

    @pytest.mark.parametrize("valores", [
        [1, 99], [4, 96], [2, 3, 95], [1, 1], [3, 3, 3],
        [1, 50, 50], [4, 4, 4, 4], [2, 1000, 1000, 1000],
        [1, 2, 3, 4, 5, 6], [0, 1, 99], [0, 0, 2, 98], [7, 8, 9],
        [5, 5], [100],
    ])
    def test_nunca_sobra_exatamente_uma_suprimida(self, valores):
        """Uma só célula suprimida volta por subtração contra o total."""
        assert self._quantas(valores) != 1

    @pytest.mark.parametrize("valores", [[1], [1, 0, 0], [3, 0]])
    def test_grupo_sem_segunda_celula_positiva(self, valores):
        """Aqui a supressão do recorte não basta: o total tem de cair também.

        Não existe segunda célula positiva para suprimir, então o total do
        município devolveria a célula por subtração. É por isso que
        `suprime_total` existe.
        """
        assert self._quantas(valores) == 1
        total = sum(valores)
        assert agg.suprime_total(total) == agg.MARCA_SUPRIMIDO


    @pytest.mark.parametrize("valores", [[5, 5], [100], [7, 8, 9], [0, 10]])
    def test_nada_suprimido_quando_tudo_passa(self, valores):
        assert self._quantas(valores) == 0

    def test_grupo_de_duas_categorias_e_o_caso_critico(self):
        """Intermediado x resto: sem complementar a regra não protege nada."""
        primaria = agg.suprime_celulas_pequenas([3, 97], complementar=False)
        assert primaria == ["<5", "97"]      # 100 - 97 = 3, recuperado
        com = agg.suprime_celulas_pequenas([3, 97])
        assert com == ["<5", "<5"]


class TestSuprimeTotal:
    @pytest.mark.parametrize("valor,esperado", [
        (0, "0"), (1, "<5"), (4, "<5"), (5, "5"), (900, "900"), (None, "0")])
    def test_cortes(self, valor, esperado):
        assert agg.suprime_total(valor) == esperado


class TestCanonizaMunicipios:
    def test_funde_codigos_do_mesmo_municipio(self):
        tabela = cnes_cnv.le_cnv_de_texto(
            "   3\n  1 MANAUS                         130260\n"
            "  2 MANAUS                         132603\n"
            "  3 FORTALEZA                      230440\n")
        municipios = agg.tabela_de_municipios(tabela)
        mapa, fusoes = agg.canoniza_municipios(municipios)
        assert mapa["130260"] == "130260"
        assert mapa["132603"] == "130260"       # o menor ganha
        assert mapa["230440"] == "230440"
        assert list(fusoes["municipio"]) == ["MANAUS"]
        assert fusoes.iloc[0]["codigos_fundidos"] == "130260, 132603"

    def test_prefere_o_codigo_nao_historico(self):
        """Noronha: 200010 é de Território Federal, 260545 é o do IBGE."""
        tabela = cnes_cnv.le_cnv_de_texto(
            "   2\n  1 FERNANDO DE NORONHA            200010\n"
            "  2 FERNANDO DE NORONHA            260545\n")
        mapa, fusoes = agg.canoniza_municipios(
            agg.tabela_de_municipios(tabela))
        assert mapa["200010"] == "260545"
        assert mapa["260545"] == "260545"

    def test_nome_igual_em_ufs_diferentes_nao_funde(self):
        """Rio Branco existe no AC e no MT: são municípios diferentes."""
        tabela = cnes_cnv.le_cnv_de_texto(
            "   2\n  1 RIO BRANCO                     120040\n"
            "  2 RIO BRANCO                     510720\n")
        mapa, fusoes = agg.canoniza_municipios(
            agg.tabela_de_municipios(tabela))
        assert mapa["120040"] == "120040"
        assert mapa["510720"] == "510720"
        assert fusoes.empty

    def test_sem_fusao_nao_reporta_nada(self, tabela_municipio):
        _, fusoes = agg.canoniza_municipios(
            agg.tabela_de_municipios(tabela_municipio))
        assert fusoes.empty

    def test_tabela_vazia(self):
        mapa, fusoes = agg.canoniza_municipios(pd.DataFrame())
        assert mapa == {} and fusoes.empty

    def test_agregacao_usa_o_canonico(self):
        """Manaus nos dois códigos tem de sair numa linha só."""
        tabela = cnes_cnv.le_cnv_de_texto(
            "   2\n  1 MANAUS                         130260\n"
            "  2 MANAUS                         132603\n")
        municipios = agg.tabela_de_municipios(tabela)
        df = pd.DataFrame({
            "CNES": ["1", "2", "3", "4", "5", "6"],
            "CBO": ["223505"] * 6,
            "CNS_PROF": [f"p{i}" for i in range(6)],
            "VINCULAC": ["010101"] * 6,
            "CODUFMUN": ["130260", "130260", "130260",
                         "132603", "132603", "132603"],
            "HORA_AMB": [40] * 6})
        totais = agg.totais_do_municipio(
            df, cnes.mapa_de_colunas(df), municipios, suprimir_totais=False)
        assert len(totais) == 1, "Manaus saiu partida em duas linhas"
        assert int(totais.iloc[0]["vinculos"]) == 6
        assert totais.iloc[0]["codigo_ibge"] == "130260"


class TestBaseDoRanking:
    """A correção do item 3: '<5' não pode contar como zero."""

    @pytest.fixture
    def municipios(self):
        return pd.DataFrame({
            "uf": ["PE", "PE", "PE", "CE"],
            "codigo_ibge": ["260410", "260900", "260005", "230440"],
            "municipio": ["CARUARU", "LIMOEIRO", "PEQUENO", "FORTALEZA"],
            "vinculos": ["900", "200", "<5", "5000"],
            "profissionais": ["800", "150", "<5", "4000"],
            "estabelecimentos": ["40", "12", "<5", "300"]})

    @pytest.fixture
    def recortes(self):
        """CARUARU e FORTALEZA completos; LIMOEIRO e PEQUENO com supressão."""
        linhas = [
            # Caruaru: 300 direto, 600 intermediado -> 66,7%
            ("PE", "260410", "CARUARU", "emprego direto", "300"),
            ("PE", "260410", "CARUARU", "emprego via terceira", "600"),
            # Limoeiro: direto suprimido, 196 intermediado
            # tratado como zero daria 100%; na verdade não se sabe
            ("PE", "260900", "LIMOEIRO", "emprego direto", "<5"),
            ("PE", "260900", "LIMOEIRO", "emprego via terceira", "196"),
            # Pequeno: tudo suprimido
            ("PE", "260005", "PEQUENO", "emprego direto", "<5"),
            ("PE", "260005", "PEQUENO", "emprego via terceira", "<5"),
            # Fortaleza: 4000 direto, 1000 intermediado -> 20%
            ("CE", "230440", "FORTALEZA", "emprego direto", "4000"),
            ("CE", "230440", "FORTALEZA", "emprego via terceira", "1000"),
        ]
        return pd.DataFrame(linhas, columns=[
            "uf", "codigo_ibge", "municipio", "categoria", "valor"]).assign(
            recorte=agg.RECORTE_VINCULO_GRUPO, unidade=agg.UNIDADE_VINCULOS)

    def test_municipio_com_celula_suprimida_fica_fora(self, recortes,
                                                      municipios):
        tabela, fora = agg.base_do_ranking(recortes, municipios)
        assert set(tabela["municipio"]) == {"CARUARU", "FORTALEZA"}
        assert fora == 2

    def test_nao_trata_suprimido_como_zero(self, recortes, municipios):
        """Limoeiro daria 100% se '<5' virasse zero (196 de 196)."""
        tabela, _ = agg.base_do_ranking(recortes, municipios)
        assert "LIMOEIRO" not in set(tabela["municipio"])
        assert 100.0 not in set(tabela["pct"])

    def test_percentuais_corretos(self, recortes, municipios):
        tabela, _ = agg.base_do_ranking(recortes, municipios)
        por_municipio = tabela.set_index("municipio")
        assert por_municipio.loc["CARUARU", "pct"] == pytest.approx(66.7)
        assert por_municipio.loc["FORTALEZA", "pct"] == 20.0
        assert int(por_municipio.loc["CARUARU", "via_terceira"]) == 600
        assert int(por_municipio.loc["CARUARU", "vinculos"]) == 900

    def test_traz_profissionais_para_o_hover(self, recortes, municipios):
        tabela, _ = agg.base_do_ranking(recortes, municipios)
        por_municipio = tabela.set_index("municipio")
        assert int(por_municipio.loc["CARUARU", "profissionais"]) == 800
        assert int(por_municipio.loc["FORTALEZA", "profissionais"]) == 4000

    def test_rotulo_tem_uf(self, recortes, municipios):
        tabela, _ = agg.base_do_ranking(recortes, municipios)
        assert "CARUARU (PE)" in set(tabela["rotulo"])

    def test_total_suprimido_tambem_sai(self, recortes, municipios):
        """Sem nº de profissionais não há mínimo nem desempate."""
        recortes = recortes.copy()
        recortes.loc[recortes["municipio"] == "PEQUENO", "valor"] = "10"
        tabela, _ = agg.base_do_ranking(recortes, municipios)
        assert "PEQUENO" not in set(tabela["municipio"])

    def test_colunas_do_ranking(self, recortes, municipios):
        tabela, _ = agg.base_do_ranking(recortes, municipios)
        assert list(tabela.columns) == agg.COLUNAS_RANKING

    def test_tabelas_vazias(self):
        vazia = pd.DataFrame(columns=["uf", "codigo_ibge", "municipio",
                                      "recorte", "categoria", "valor"])
        tabela, fora = agg.base_do_ranking(vazia, vazia)
        assert tabela.empty and fora == 0

    def test_tudo_suprimido(self, municipios):
        recortes = pd.DataFrame([
            ("PE", "260410", "CARUARU", "emprego direto", "<5"),
            ("PE", "260410", "CARUARU", "emprego via terceira", "<5")],
            columns=["uf", "codigo_ibge", "municipio", "categoria",
                     "valor"]).assign(recorte=agg.RECORTE_VINCULO_GRUPO)
        tabela, fora = agg.base_do_ranking(recortes, municipios)
        assert tabela.empty and fora == 1

    def test_ignora_outros_recortes(self, recortes, municipios):
        outro = recortes.copy()
        outro["recorte"] = agg.RECORTE_CLASSE
        tabela, _ = agg.base_do_ranking(
            pd.concat([recortes, outro], ignore_index=True), municipios)
        assert len(tabela) == 2


class TestRankingsDeMunicipio:
    @pytest.fixture
    def tabela(self):
        return pd.DataFrame({
            "uf": ["PE", "RN", "CE", "SP"],
            "codigo_ibge": ["260410", "240940", "230440", "355030"],
            "municipio": ["A", "B", "C", "D"],
            "rotulo": ["A (PE)", "B (RN)", "C (CE)", "D (SP)"],
            "profissionais": [100, 900, 50, 20000],
            "via_terceira": [90, 90, 45, 2000],
            "vinculos": [100, 100, 50, 20000],
            "pct": [90.0, 90.0, 90.0, 10.0]})

    def test_percentual_desempata_por_profissionais(self, tabela):
        """Três empatados em 90%: o maior em profissionais vem primeiro."""
        ordem = list(agg.ranking_por_percentual(tabela)["municipio"])
        assert ordem == ["B", "A", "C", "D"]

    def test_volume_ordena_por_absoluto(self, tabela):
        ordem = list(agg.ranking_por_volume(tabela)["municipio"])
        assert ordem[0] == "D"

    def test_os_dois_rankings_respondem_perguntas_diferentes(self, tabela):
        """É o motivo do segundo gráfico existir."""
        topo_pct = agg.ranking_por_percentual(tabela).iloc[0]["municipio"]
        topo_volume = agg.ranking_por_volume(tabela).iloc[0]["municipio"]
        assert topo_pct != topo_volume

    def test_top_limita(self, tabela):
        assert len(agg.ranking_por_percentual(tabela, top=2)) == 2
        assert len(agg.ranking_por_volume(tabela, top=2)) == 2

    def test_vazio(self):
        vazia = pd.DataFrame(columns=agg.COLUNAS_RANKING)
        assert agg.ranking_por_percentual(vazia).empty
        assert agg.ranking_por_volume(vazia).empty


class TestFormaPorClasse:
    @pytest.fixture
    def pf(self):
        return pd.DataFrame({
            "CBO": ["223505", "223505", "322205", "322205", "322230"],
            "CNS_PROF": ["a", "b", "c", "d", "e"],
            "VINCULAC": ["020900", "010101", "010101", "080501", "010500"],
            "HORA_AMB": [40] * 5})

    def test_cruza_classe_e_forma(self, pf):
        tabela = agg.forma_por_classe(pf, cnes.mapa_de_colunas(pf))
        assert int(tabela["vinculos"].sum()) == len(pf)
        por_chave = tabela.set_index(["classe", "forma"])
        assert int(por_chave.loc[
            (cnes.CLASSE_ENFERMEIRO, cnes.FORMA_PJ), "vinculos"]) == 1
        assert int(por_chave.loc[
            (cnes.CLASSE_TECNICO, cnes.FORMA_PJ), "vinculos"]) == 1

    def test_conta_profissionais_distintos(self, pf):
        tabela = agg.forma_por_classe(pf, cnes.mapa_de_colunas(pf))
        assert int(tabela["profissionais"].sum()) == 5

    def test_colunas(self, pf):
        tabela = agg.forma_por_classe(
            pf, cnes.mapa_de_colunas(pf)).assign(uf="PE")
        assert set(agg.COLUNAS_FORMA_CLASSE) <= set(tabela.columns)

    def test_sem_cbo(self, pf):
        sem = pf.drop(columns=["CBO"])
        assert agg.forma_por_classe(sem, cnes.mapa_de_colunas(sem)).empty

    def test_no_acumulador(self, pf):
        acumulador = agg.Acumulador()
        acumulador.junta_uf("PE", pf, cnes.mapa_de_colunas(pf),
                            pd.DataFrame(columns=["codigo_ibge", "uf",
                                                  "municipio", "sintetico"]),
                            {})
        tabela = acumulador.tabela_forma_classe()
        assert list(tabela.columns) == agg.COLUNAS_FORMA_CLASSE
        assert set(tabela["uf"]) == {"PE"}
