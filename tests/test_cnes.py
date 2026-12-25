"""
Testes da lógica de filtro e contagem do CNES/PF.

Só lógica pura, com dados falsos. Nada aqui toca a rede, o FTP ou a árvore do
projeto — a fixture autouse de proteção continua valendo, e tudo que grava
usa tmp_path.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

import cnes


# --------------------------------------------------------------------------
# Nome de arquivo e competência
# --------------------------------------------------------------------------


class TestNomeDoArquivo:
    @pytest.mark.parametrize("entrada,esperado", [
        ("2608", "2608"), ("2026-08", "2608"), ("202608", "2608"),
        ("2026/08", "2608"), ("0501", "0501"),
    ])
    def test_normaliza_competencia(self, entrada, esperado):
        assert cnes.normaliza_competencia(entrada) == esperado

    @pytest.mark.parametrize("ruim", ["26", "260", "2026", "2613", "2600", ""])
    def test_competencia_invalida(self, ruim):
        with pytest.raises(ValueError):
            cnes.normaliza_competencia(ruim)

    def test_monta_o_nome(self):
        assert cnes.nome_arquivo_pf("CE", "2026-08") == "PFCE2608.dbc"
        assert cnes.nome_arquivo_pf("ce", "2608") == "PFCE2608.dbc"

    @pytest.mark.parametrize("uf", ["C", "CEA", "", "1C", None])
    def test_uf_invalida(self, uf):
        with pytest.raises(ValueError):
            cnes.nome_arquivo_pf(uf, "2608")

    def test_le_as_partes_do_nome(self):
        assert cnes.partes_do_nome("PFCE2608.dbc") == ("CE", "2608")
        assert cnes.partes_do_nome("pfce2608.DBC") == ("CE", "2608")

    @pytest.mark.parametrize("nome", [
        "PFCE2608.dbf", "PFCE260.dbc", "PFC2608.dbc", "BASE_PF.dbc",
        "PFCE2608", "leiame.txt",
    ])
    def test_nome_fora_do_padrao(self, nome):
        assert cnes.partes_do_nome(nome) is None

    def test_rotulo_legivel(self):
        assert cnes.rotulo_competencia("2608") == "2026-08"
        assert cnes.rotulo_competencia("2026-08") == "2026-08"


class TestCompetenciasDisponiveis:
    @pytest.fixture
    def listagem(self) -> list[str]:
        """Como o FTP devolve: todas as UFs misturadas, fora de ordem."""
        return [
            "PFCE2512.dbc", "PFCE2608.dbc", "PFCE2601.dbc", "PFCE2606.dbc",
            "PFCE2607.dbc", "PFCE2605.dbc",
            "PFSP2608.dbc", "PFBA2608.dbc", "PFce2604.dbc",
            "leiame.txt", "PFCE26.dbc",
        ]

    def test_so_a_uf_pedida(self, listagem):
        assert cnes.competencias_da_uf(listagem, "BA") == ["2608"]
        assert cnes.competencias_da_uf(listagem, "SP") == ["2608"]

    def test_mais_recentes_primeiro(self, listagem):
        assert cnes.competencias_da_uf(listagem, "CE") == [
            "2608", "2607", "2606", "2605", "2604", "2601", "2512"]

    def test_as_cinco_mais_recentes(self, listagem):
        """O que o script mostra quando a competência pedida não existe."""
        assert cnes.competencias_da_uf(listagem, "CE")[:5] == [
            "2608", "2607", "2606", "2605", "2604"]

    def test_ignora_nome_fora_do_padrao(self, listagem):
        assert "26" not in cnes.competencias_da_uf(listagem, "CE")

    def test_caixa_mista(self, listagem):
        assert "2604" in cnes.competencias_da_uf(listagem, "ce")

    def test_uf_sem_arquivo(self, listagem):
        assert cnes.competencias_da_uf(listagem, "AC") == []

    def test_aceita_caminho_completo(self):
        caminhos = ["/dissemin/publicos/CNES/200508_/Dados/PF/PFCE2608.dbc"]
        assert cnes.competencias_da_uf(caminhos, "CE") == ["2608"]

    def test_virada_de_ano_ordena_certo(self):
        nomes = ["PFCE2512.dbc", "PFCE2601.dbc", "PFCE2511.dbc"]
        assert cnes.competencias_da_uf(nomes, "CE") == ["2601", "2512", "2511"]


# --------------------------------------------------------------------------
# CBO
# --------------------------------------------------------------------------


class TestNormalizaCbo:
    @pytest.mark.parametrize("entrada,esperado", [
        ("223505", "223505"), (" 223505 ", "223505"),
        ("322205", "322205"), (223505, "223505"),
        ("22350", "022350"), ("2235-05", "223505"),
    ])
    def test_normalizacao(self, entrada, esperado):
        assert cnes.normaliza_cbo(entrada) == esperado

    @pytest.mark.parametrize("vazio", ["", "   ", None, float("nan"), "-/."])
    def test_vazio(self, vazio):
        assert cnes.normaliza_cbo(vazio) == ""

    def test_codigo_alfanumerico_sobrevive(self):
        """A CBO 2002 do TAB_CNES tem 30 códigos como 2235C1 e 3222E1.

        Jogar as letras fora transformaria 2235C1 em 022351.
        """
        assert cnes.normaliza_cbo("2235C1") == "2235C1"
        assert cnes.normaliza_cbo("3222e1") == "3222E1"
        assert cnes.familia_cbo("2235C1") == "2235"
        assert cnes.classifica_cbo("2235C1") == cnes.CLASSE_ENFERMEIRO
        assert cnes.classifica_cbo("3222E1") == cnes.CLASSE_OUTRA_ENFERMAGEM
        assert cnes.e_cbo_enfermagem("2235C1")


class TestFiltroDeEnfermagem:
    def test_familia_2235_entra(self):
        for codigo in ("223505", "223565", "223510", "223599"):
            assert cnes.e_cbo_enfermagem(codigo), codigo

    def test_familia_3222_entra(self):
        for codigo in ("322205", "322230", "322215", "322299"):
            assert cnes.e_cbo_enfermagem(codigo), codigo

    def test_fora_da_enfermagem(self):
        for codigo in ("225125", "223605", "322105", "223405", "515135"):
            assert not cnes.e_cbo_enfermagem(codigo), codigo

    def test_codigo_parecido_nao_entra(self):
        """2234 e 3221 são vizinhos de 2235 e 3222, e não são enfermagem."""
        assert not cnes.e_cbo_enfermagem("223405")
        assert not cnes.e_cbo_enfermagem("322105")

    def test_nao_casa_por_substring(self):
        """"2235" no meio do código não vale: a família é o prefixo."""
        assert not cnes.e_cbo_enfermagem("122350")
        assert not cnes.e_cbo_enfermagem("992235")

    def test_vazio_nao_entra(self):
        assert not cnes.e_cbo_enfermagem("")
        assert not cnes.e_cbo_enfermagem(None)

    def test_classificacao(self):
        assert cnes.classifica_cbo("223505") == cnes.CLASSE_ENFERMEIRO
        assert cnes.classifica_cbo("223565") == cnes.CLASSE_ENFERMEIRO
        assert cnes.classifica_cbo("322205") == cnes.CLASSE_TECNICO
        assert cnes.classifica_cbo("322230") == cnes.CLASSE_AUXILIAR
        # Desde 23/12 a regra é a mesma do rais_enfermagem: técnico e
        # auxiliar de especialidade não caem mais em "outra ocupação".
        assert cnes.classifica_cbo("322215") == cnes.CLASSE_TECNICO
        assert cnes.classifica_cbo("322250") == cnes.CLASSE_AUXILIAR
        assert cnes.classifica_cbo("322240") == cnes.CLASSE_OUTRA_ENFERMAGEM
        assert cnes.classifica_cbo("225125") == cnes.CLASSE_FORA

    def test_rotulo_desconhecido_e_marcado(self):
        assert cnes.rotulo_cbo("223505") == "Enfermeiro"
        assert cnes.rotulo_cbo("322299") == "(rótulo não confirmado)"


@pytest.fixture
def pf() -> pd.DataFrame:
    """PF falso: 10 vínculos, 8 de enfermagem, 4 profissionais de enfermagem.

    - CNS 001: enfermeiro (223505) em 2 estabelecimentos — 30h e 20h
    - CNS 002: técnico (322205) em 3 estabelecimentos — 40h, 12h e 12h
    - CNS 003: auxiliar (322230) — 20h ambulatorial + 20h hospitalar = 40h
    - CNS 004: instrumentador cirúrgico (322215: família 3222, nem técnico
      nem auxiliar) — 24h
    - CNS 005: médico (225125) em 2 vínculos — fora da enfermagem
    - 1 linha de enfermagem (223565) SEM identificador e sem vínculo — testa
      o que acontece com o campo em branco
    """
    return pd.DataFrame({
        "CNES": ["2000001", "2000002", "2000001", "2000003", "2000004",
                 "2000001", "2000002", "2000005", "2000001", "2000002"],
        "CODUFMUN": ["230440", "230440", "230440", "231290", "230440",
                     "230440", "231290", "230440", "230440", "230440"],
        "CNS_PROF": ["001", "001", "002", "002", "002",
                     "003", "004", "005", "", "005"],
        "NOMEPROF": ["ANA", "ANA", "BRUNO", "BRUNO", "BRUNO",
                     "CARLA", "DIEGO", "ELO", "FABIO", "ELO"],
        "CBO": ["223505", "223505", "322205", "322205", "322205",
                "322230", "322215", "225125", "223565", "225125"],
        # VINCULAC real tem 6 dígitos e é hierárquico (ver cnes.py):
        # 01xxxx = contratado, 02xxxx = autônomo, 08xxxx = nenhuma flag.
        # As flags abaixo são coerentes com as famílias, como no CE 2026-08.
        "VINCULAC": ["010101", "080400", "010101", "080400", "080600",
                     "010301", "021000", "010101", "", "010101"],
        "VINCUL_C": ["1", "0", "1", "0", "0", "1", "0", "1", "0", "1"],
        "VINCUL_A": ["0", "0", "0", "0", "0", "0", "1", "0", "0", "0"],

        "HORA_AMB": ["30", "20", "40", "12", "12", "20", "24", "20", "10", "20"],
        "HORAHOSP": ["0", "0", "0", "0", "0", "20", "0", "0", "0", "0"],
        "HORAOUTR": ["0", "0", "0", "0", "0", "0", "0", "0", "", "0"],
        "TP_UNID": ["05", "05", "05", "36", "05", "05", "36", "05", "05", "05"],
    })


class TestFiltraDataFrame:
    def test_mantem_so_enfermagem(self, pf):
        enf = cnes.filtra_enfermagem(pf, "CBO")
        assert len(enf) == 8
        assert set(enf["CBO"]) == {"223505", "322205", "322230", "322215", "223565"}

    def test_descarta_o_medico(self, pf):
        enf = cnes.filtra_enfermagem(pf, "CBO")
        assert "225125" not in set(enf["CBO"])

    def test_nao_altera_o_original(self, pf):
        antes = len(pf)
        cnes.filtra_enfermagem(pf, "CBO")
        assert len(pf) == antes

    def test_coluna_ausente_erra_claro(self, pf):
        with pytest.raises(KeyError, match="CBO"):
            cnes.filtra_enfermagem(pf, "CBO_INEXISTENTE")

    def test_dataframe_vazio(self, pf):
        vazio = pf.iloc[0:0]
        assert cnes.filtra_enfermagem(vazio, "CBO").empty


class TestContagemPorCbo:
    def test_conta_e_classifica(self, pf):
        tabela = cnes.contagem_por_cbo(pf, "CBO").set_index("cbo")
        assert int(tabela.loc["322205", "vinculos"]) == 3
        assert int(tabela.loc["223505", "vinculos"]) == 2
        assert int(tabela.loc["225125", "vinculos"]) == 2
        assert tabela.loc["322205", "classe"] == cnes.CLASSE_TECNICO
        assert tabela.loc["225125", "classe"] == cnes.CLASSE_FORA

    def test_percentual_soma_cem(self, pf):
        tabela = cnes.contagem_por_cbo(pf, "CBO")
        assert tabela["pct"].sum() == pytest.approx(100.0, abs=0.05)

    def test_total_fecha_com_as_linhas(self, pf):
        assert int(cnes.contagem_por_cbo(pf, "CBO")["vinculos"].sum()) == len(pf)

    def test_familia_e_nome(self, pf):
        tabela = cnes.contagem_por_cbo(pf, "CBO").set_index("cbo")
        assert tabela.loc["223505", "familia"] == "2235"
        # nome confirmado no CBO_FAM2.dbf do pacote
        assert tabela.loc["223505", "nome_da_familia"] == "Enfermeiros"
        assert tabela.loc["225125", "nome_da_familia"] == "—"

    def test_lista_todos_os_cbos_de_enfermagem_presentes(self, pf):
        """O pedido: conferir e listar os CBOs que EXISTEM no arquivo."""
        tabela = cnes.contagem_por_cbo(pf, "CBO")
        da_enfermagem = tabela[tabela["classe"] != cnes.CLASSE_FORA]
        assert set(da_enfermagem["cbo"]) == {
            "223505", "223565", "322205", "322230", "322215"}
        assert int(da_enfermagem["vinculos"].sum()) == 8


# --------------------------------------------------------------------------
# Descoberta de colunas
# --------------------------------------------------------------------------


class TestDescobertaDeColunas:
    def test_acha_pelos_candidatos(self, pf):
        assert cnes.acha_coluna(pf, "cbo") == "CBO"
        assert cnes.acha_coluna(pf, "identificador_profissional") == "CNS_PROF"
        assert cnes.acha_coluna(pf, "vinculo") == "VINCULAC"
        assert cnes.acha_coluna(pf, "estabelecimento") == "CNES"

    def test_ausente_devolve_none(self, pf):
        assert cnes.acha_coluna(pf, "competencia") is None
        assert cnes.acha_coluna(pf, "natureza_juridica") is None

    def test_respeita_a_ordem_de_preferencia(self):
        df = pd.DataFrame(columns=["CBOUNICO", "CBO"])
        assert cnes.acha_coluna(df, "cbo") == "CBO"

    def test_segundo_candidato_quando_o_primeiro_falta(self):
        df = pd.DataFrame(columns=["CBOUNICO"])
        assert cnes.acha_coluna(df, "cbo") == "CBOUNICO"

    def test_nome_em_minuscula_tambem_e_achado(self):
        df = pd.DataFrame(columns=["cbo"])
        assert cnes.acha_coluna(df, "cbo") == "cbo"

    def test_papel_desconhecido_erra(self, pf):
        with pytest.raises(KeyError):
            cnes.acha_coluna(pf, "papel_que_nao_existe")

    def test_mapa_cobre_todos_os_papeis(self, pf):
        mapa = cnes.mapa_de_colunas(pf)
        assert set(mapa) == set(cnes.CANDIDATOS_DE_COLUNA)
        assert mapa["cbo"] == "CBO"


class TestPerfilDasColunas:
    def test_uma_linha_por_coluna(self, pf):
        perfil = cnes.perfil_das_colunas(pf)
        assert len(perfil) == len(pf.columns)
        assert list(perfil.columns) == [
            "coluna", "tipo", "pct_preenchido", "distintos", "sensivel",
            "exemplo"]

    def test_preenchimento_desconta_vazio(self, pf):
        perfil = cnes.perfil_das_colunas(pf).set_index("coluna")
        # CNS_PROF tem uma linha em branco de 10
        assert perfil.loc["CNS_PROF", "pct_preenchido"] == 90.0
        assert perfil.loc["CBO", "pct_preenchido"] == 100.0

    def test_distintos(self, pf):
        perfil = cnes.perfil_das_colunas(pf).set_index("coluna")
        assert perfil.loc["CNES", "distintos"] == 5

    def test_campo_que_identifica_pessoa_nao_mostra_exemplo(self, pf):
        perfil = cnes.perfil_das_colunas(pf).set_index("coluna")
        for coluna in ("NOMEPROF", "CNS_PROF"):
            assert perfil.loc[coluna, "sensivel"]
            assert perfil.loc[coluna, "exemplo"] == cnes.TEXTO_OCULTO

    def test_o_nome_real_nunca_aparece(self, pf):
        perfil = cnes.perfil_das_colunas(pf)
        texto = perfil.to_string()
        for nome in ("ANA", "BRUNO", "CARLA", "DIEGO", "FABIO"):
            assert nome not in texto, nome

    def test_campo_comum_mostra_exemplo(self, pf):
        perfil = cnes.perfil_das_colunas(pf).set_index("coluna")
        assert perfil.loc["CBO", "exemplo"] == "223505"
        assert not perfil.loc["CBO", "sensivel"]


# --------------------------------------------------------------------------
# Vínculo
# --------------------------------------------------------------------------


class TestVinculo:
    def test_distribuicao(self, pf):
        enf = cnes.filtra_enfermagem(pf, "CBO")
        tabela = cnes.distribuicao_de_vinculo(enf, "VINCULAC").set_index("codigo")
        assert int(tabela.loc["010101", "vinculos"]) == 2
        assert int(tabela.loc["080400", "vinculos"]) == 2
        assert int(tabela.loc["(em branco)", "vinculos"]) == 1

    def test_familia_sao_os_dois_primeiros_digitos(self):
        assert cnes.familia_vinculo("010101") == "01"
        assert cnes.familia_vinculo("080400") == "08"
        assert cnes.familia_vinculo("") == ""
        assert cnes.familia_vinculo(None) == ""

    def test_sem_tabela_oficial_nao_inventa_rotulo(self):
        """Depois de ver os códigos reais, palpitar rótulo saiu do código."""
        assert cnes.rotulo_vinculo("010101") == "(sem tabela oficial carregada)"
        assert cnes.rotulo_vinculo("") == "(em branco)"
        assert cnes.rotulo_vinculo(None) == "(em branco)"

    def test_usa_a_tabela_oficial_quando_existe(self):
        import cnes_cnv
        tabela = cnes_cnv.le_cnv_de_texto(
            "    2\n  1 VINCULO CONTRATADO               010101\n"
            "  2 AUTONOMO                         021000\n")
        assert cnes.rotulo_vinculo("010101", tabela) == "VINCULO CONTRATADO"

    def test_codigo_de_familia_desconhecida_nao_ganha_nome(self):
        import cnes_cnv
        tabela = cnes_cnv.le_cnv_de_texto(
            "    1\n  1 VINCULO CONTRATADO               010101\n")
        rotulo = cnes.rotulo_vinculo("999999", tabela)
        assert rotulo == f"(sem rótulo) {cnes.MARCA_NAO_DOCUMENTADO}"

    def test_distribuicao_por_familia(self, pf):
        enf = cnes.filtra_enfermagem(pf, "CBO")
        tabela = cnes.distribuicao_por_familia_de_vinculo(
            enf, "VINCULAC").set_index("familia")
        assert int(tabela.loc["01", "vinculos"]) == 3
        assert int(tabela.loc["08", "vinculos"]) == 3
        assert int(tabela.loc["02", "vinculos"]) == 1
        assert int(tabela.loc["(em branco)", "vinculos"]) == 1

    def test_total_fecha(self, pf):
        enf = cnes.filtra_enfermagem(pf, "CBO")
        tabela = cnes.distribuicao_de_vinculo(enf, "VINCULAC")
        assert int(tabela["vinculos"].sum()) == len(enf)

    def test_coluna_ausente_devolve_vazio(self, pf):
        assert cnes.distribuicao_de_vinculo(pf, "NAO_EXISTE").empty


class TestConfereFamiliasContraFlags:
    """No CE 2026-08 a família 01 coincide EXATAMENTE com VINCUL_C = 1.

    Vale como verificação do arquivo contra ele mesmo: se deixar de fechar
    numa competência nova, há algo a entender antes de interpretar.
    """

    def test_confere_quando_bate(self, pf):
        mapa = cnes.mapa_de_colunas(pf)
        tabela = cnes.confere_familias_contra_flags(pf, mapa).set_index("familia")
        assert bool(tabela.loc["01", "confere"]) is True
        assert bool(tabela.loc["02", "confere"]) is True

    def test_acusa_quando_nao_bate(self, pf):
        quebrado = pf.copy()
        quebrado.loc[0, "VINCUL_C"] = "0"
        mapa = cnes.mapa_de_colunas(quebrado)
        tabela = cnes.confere_familias_contra_flags(quebrado, mapa).set_index("familia")
        assert bool(tabela.loc["01", "confere"]) is False

    def test_flag_ausente_nao_quebra(self, pf):
        sem_flag = pf.drop(columns=["VINCUL_C"])
        mapa = cnes.mapa_de_colunas(sem_flag)
        tabela = cnes.confere_familias_contra_flags(sem_flag, mapa).set_index("familia")
        assert tabela.loc["01", "flag"] == "— AUSENTE —"


# --------------------------------------------------------------------------
# Carga horária
# --------------------------------------------------------------------------


class TestCargaHoraria:
    def test_soma_as_colunas_presentes(self, pf):
        mapa = cnes.mapa_de_colunas(pf)
        total = cnes.carga_horaria_total(pf, mapa)
        assert float(total.iloc[0]) == 30.0   # 30 amb
        assert float(total.iloc[5]) == 40.0   # 20 amb + 20 hosp
        assert float(total.iloc[8]) == 10.0   # 10 amb, HORAOUTR em branco

    def test_sem_coluna_de_hora_devolve_nulo(self):
        df = pd.DataFrame({"CBO": ["223505"]})
        total = cnes.carga_horaria_total(df, cnes.mapa_de_colunas(df))
        assert total.isna().all()

    def test_virgula_decimal(self):
        df = pd.DataFrame({"HORA_AMB": ["20,5"], "HORAHOSP": ["0"]})
        total = cnes.carga_horaria_total(df, cnes.mapa_de_colunas(df))
        assert float(total.iloc[0]) == pytest.approx(20.5)

    def test_tudo_vazio_e_nulo(self):
        df = pd.DataFrame({"HORA_AMB": [""], "HORAHOSP": [""]})
        total = cnes.carga_horaria_total(df, cnes.mapa_de_colunas(df))
        assert total.isna().all()

    def test_faixas(self, pf):
        enf = cnes.filtra_enfermagem(pf, "CBO")
        total = cnes.carga_horaria_total(enf, cnes.mapa_de_colunas(pf))
        faixas = cnes.faixas_de_carga(total).set_index("faixa")
        assert int(faixas.loc["30 a 39h", "vinculos"]) == 1   # 30
        assert int(faixas.loc["40 a 44h", "vinculos"]) == 2   # 40 e 20+20
        assert int(faixas.loc["20 a 29h", "vinculos"]) == 2   # 20 e 24
        assert int(faixas.loc["12 a 19h", "vinculos"]) == 2   # 12 e 12
        assert int(faixas.loc["1 a 11h", "vinculos"]) == 1    # 10
        assert int(faixas["vinculos"].sum()) == 8

    def test_faixas_tem_linha_de_sem_informacao(self, pf):
        total = pd.Series([pd.NA, 40.0], dtype="Float64")
        faixas = cnes.faixas_de_carga(total).set_index("faixa")
        assert int(faixas.loc["sem informação", "vinculos"]) == 1

    def test_faixas_sempre_na_mesma_ordem(self, pf):
        total = cnes.carga_horaria_total(pf, cnes.mapa_de_colunas(pf))
        faixas = cnes.faixas_de_carga(total)
        assert list(faixas["faixa"]) == cnes.ROTULOS_CARGA + ["sem informação"]


# --------------------------------------------------------------------------
# Profissionais distintos e vínculos por profissional
# --------------------------------------------------------------------------


class TestResumoDeVinculos:
    def test_conta_profissionais_distintos(self, pf):
        enf = cnes.filtra_enfermagem(pf, "CBO")
        resumo = cnes.resumo_de_vinculos(enf, "CNS_PROF")
        # 001 (2), 002 (3), 003 (1), 004 (1); a linha sem id fica fora
        assert resumo["profissionais_distintos"] == 4
        assert resumo["vinculos"] == 8
        assert resumo["vinculos_com_identificador"] == 7

    def test_media_de_vinculos(self, pf):
        enf = cnes.filtra_enfermagem(pf, "CBO")
        resumo = cnes.resumo_de_vinculos(enf, "CNS_PROF")
        # 7 vínculos com identificador / 4 profissionais distintos
        assert resumo["vinculos_por_profissional"] == pytest.approx(1.75)
        assert resumo["max_vinculos_de_um_profissional"] == 3

    def test_distribuicao(self, pf):
        enf = cnes.filtra_enfermagem(pf, "CBO")
        resumo = cnes.resumo_de_vinculos(enf, "CNS_PROF")
        distribuicao = resumo["distribuicao"].set_index("vinculos_do_profissional")
        assert int(distribuicao.loc[1, "profissionais"]) == 2  # 003 e 004
        assert int(distribuicao.loc[2, "profissionais"]) == 1  # 001
        assert int(distribuicao.loc[3, "profissionais"]) == 1  # 002

    def test_sem_identificador_nao_chuta(self, pf):
        """Sem coluna de id, diz que não dá — em vez de inventar número."""
        resumo = cnes.resumo_de_vinculos(pf, None)
        assert resumo["profissionais_distintos"] is None
        assert resumo["vinculos_por_profissional"] is None
        assert "não é possível contar" in resumo["observacao"]
        assert resumo["vinculos"] == len(pf)

    def test_coluna_inexistente_tratada_como_ausente(self, pf):
        resumo = cnes.resumo_de_vinculos(pf, "NAO_EXISTE")
        assert resumo["profissionais_distintos"] is None

    def test_observacao_conta_as_linhas_sem_id(self, pf):
        enf = cnes.filtra_enfermagem(pf, "CBO")
        resumo = cnes.resumo_de_vinculos(enf, "CNS_PROF")
        assert "1 linha(s)" in resumo["observacao"]
        assert "CNS_PROF" in resumo["observacao"]

    def test_o_identificador_nao_vaza_no_resumo(self, pf):
        """Nenhum valor de identificador no que vai para a tela."""
        enf = cnes.filtra_enfermagem(pf, "CBO")
        resumo = cnes.resumo_de_vinculos(enf, "CNS_PROF")
        texto = str(resumo["distribuicao"].to_string()) + resumo["observacao"]
        for identificador in ("001", "002", "003", "004"):
            assert identificador not in texto, identificador


# --------------------------------------------------------------------------
# Nada é escrito fora do tmp_path
# --------------------------------------------------------------------------


class TestNaoEscreveNoProjeto:
    def test_pastas_do_cnes_estao_sob_dados(self):
        """E `dados/` já está no .gitignore e na proteção dos testes."""
        assert Path("dados") in cnes.PASTA_BRUTOS.parents
        assert Path("dados") in cnes.PASTA_PROCESSADOS.parents

    def test_o_modulo_nao_grava_nada_ao_ser_usado(self, pf, tmp_path):
        """Toda a lógica é de leitura; gravar é só nos scripts."""
        antes = set(tmp_path.rglob("*"))
        enf = cnes.filtra_enfermagem(pf, "CBO")
        cnes.contagem_por_cbo(enf, "CBO")
        cnes.perfil_das_colunas(enf)
        mapa = cnes.mapa_de_colunas(enf)
        cnes.faixas_de_carga(cnes.carga_horaria_total(enf, mapa))
        cnes.resumo_de_vinculos(enf, mapa["identificador_profissional"])
        assert set(tmp_path.rglob("*")) == antes


# --------------------------------------------------------------------------
# Jornada por profissional
# --------------------------------------------------------------------------


class TestJornadaPorProfissional:
    def test_soma_as_horas_de_todos_os_vinculos(self, pf):
        enf = cnes.filtra_enfermagem(pf, "CBO")
        mapa = cnes.mapa_de_colunas(pf)
        pessoas = cnes.jornada_por_profissional(enf, "CNS_PROF", mapa)
        # 001: 30 + 20 = 50h em 2 vínculos; 002: 40 + 12 + 12 = 64h em 3
        horas = sorted(float(h) for h in pessoas["horas_semana"])
        assert 50.0 in horas and 64.0 in horas

    def test_uma_linha_por_profissional(self, pf):
        enf = cnes.filtra_enfermagem(pf, "CBO")
        pessoas = cnes.jornada_por_profissional(
            enf, "CNS_PROF", cnes.mapa_de_colunas(pf))
        assert len(pessoas) == 4   # 001, 002, 003, 004

    def test_nao_devolve_o_identificador(self, pf):
        """O agrupamento usa o CNS, mas ele não sai na tabela."""
        enf = cnes.filtra_enfermagem(pf, "CBO")
        pessoas = cnes.jornada_por_profissional(
            enf, "CNS_PROF", cnes.mapa_de_colunas(pf))
        assert list(pessoas.columns) == ["vinculos", "horas_semana"]
        texto = pessoas.to_string()
        for identificador in ("001", "002", "003", "004"):
            assert identificador not in texto

    def test_linha_sem_identificador_fica_fora(self, pf):
        enf = cnes.filtra_enfermagem(pf, "CBO")
        pessoas = cnes.jornada_por_profissional(
            enf, "CNS_PROF", cnes.mapa_de_colunas(pf))
        assert int(pessoas["vinculos"].sum()) == 7   # 8 vínculos - 1 sem id

    def test_sem_coluna_de_id(self, pf):
        assert cnes.jornada_por_profissional(
            pf, None, cnes.mapa_de_colunas(pf)).empty

    def test_faixas_ate_40_41a60_61a80_acima(self):
        pessoas = pd.DataFrame({
            "vinculos": [1, 2, 3, 4, 1],
            "horas_semana": [40.0, 50.0, 64.0, 120.0, None],
        })
        faixas = cnes.faixas_de_jornada_por_profissional(pessoas).set_index("faixa")
        assert int(faixas.loc["até 40h", "profissionais"]) == 1
        assert int(faixas.loc["41 a 60h", "profissionais"]) == 1
        assert int(faixas.loc["61 a 80h", "profissionais"]) == 1
        assert int(faixas.loc["acima de 80h", "profissionais"]) == 1
        assert int(faixas.loc["sem informação", "profissionais"]) == 1

    def test_40_exato_cai_em_ate_40(self):
        """O corte é <= 40, e isso está no rótulo."""
        pessoas = pd.DataFrame({"vinculos": [1], "horas_semana": [40.0]})
        faixas = cnes.faixas_de_jornada_por_profissional(pessoas).set_index("faixa")
        assert int(faixas.loc["até 40h", "profissionais"]) == 1
        assert int(faixas.loc["41 a 60h", "profissionais"]) == 0

    def test_60_exato_cai_em_41_a_60(self):
        pessoas = pd.DataFrame({"vinculos": [1], "horas_semana": [60.0]})
        faixas = cnes.faixas_de_jornada_por_profissional(pessoas).set_index("faixa")
        assert int(faixas.loc["41 a 60h", "profissionais"]) == 1

    def test_faixas_sempre_na_mesma_ordem(self):
        pessoas = pd.DataFrame({"vinculos": [1], "horas_semana": [40.0]})
        faixas = cnes.faixas_de_jornada_por_profissional(pessoas)
        assert list(faixas["faixa"]) == \
            cnes.ROTULOS_JORNADA_PESSOA + ["sem informação"]

    def test_vazio(self):
        assert cnes.faixas_de_jornada_por_profissional(pd.DataFrame()).empty

    def test_cruzamento_com_numero_de_vinculos(self):
        pessoas = pd.DataFrame({
            "vinculos": [1, 1, 2, 2, 3, 9],
            "horas_semana": [40.0, 20.0, 60.0, 80.0, 90.0, 200.0],
        })
        tabela = cnes.jornada_por_numero_de_vinculos(
            pessoas, maximo=3).set_index("vinculos")
        assert int(tabela.loc["1", "profissionais"]) == 2
        assert float(tabela.loc["1", "horas_medianas"]) == 30.0
        assert int(tabela.loc["2", "profissionais"]) == 2
        assert float(tabela.loc["2", "horas_maximas"]) == 80.0
        assert int(tabela.loc["4 ou mais", "profissionais"]) == 1

    def test_cruzamento_vazio(self):
        assert cnes.jornada_por_numero_de_vinculos(pd.DataFrame()).empty


# --------------------------------------------------------------------------
# Ligação CNES -> Receita
# --------------------------------------------------------------------------


@pytest.fixture
def pf_pj() -> pd.DataFrame:
    """PF com estabelecimentos PF e PJ, para o cruzamento com a Receita.

    - CNPJ ...0001: PJ, 2 vínculos, 2 profissionais — está na Receita
    - CNPJ ...0002: PJ, 1 vínculo — está na Receita, natureza SCP
    - CNPJ ...0003: PJ, 1 vínculo — NÃO está na Receita
    - CPF de 11 dígitos: PF, 1 vínculo — não entra no cruzamento
    """
    return pd.DataFrame({
        "CNES": ["1", "1", "2", "3", "4"],
        "CBO": ["223505", "322205", "223505", "322205", "223505"],
        "PF_PJ": ["3", "3", "3", "3", "1"],
        "CPF_CNPJ": ["11111111000101", "11111111000101", "22222222000102",
                     "33333333000103", "12345678901"],
        "CNS_PROF": ["a", "b", "c", "d", "e"],
        "VINCULAC": ["010101", "080400", "010101", "080400", "010101"],
        "HORA_AMB": [40, 40, 40, 40, 40],
    })


@pytest.fixture
def receita() -> pd.DataFrame:
    """Lado da Receita, no formato do parquet completo do projeto."""
    return pd.DataFrame({
        "cnpj_completo": ["11111111000101", "22222222000102", "99999999000199"],
        "natureza_juridica": ["2062", "2127", "2062"],
        "natureza_juridica_descricao": [
            "Sociedade Empresária Limitada",
            "Sociedade em Conta de Participação",
            "Sociedade Empresária Limitada"],
        "situacao_cadastral_descricao": ["ATIVA", "ATIVA", "ATIVA"],
        "uf": ["CE", "CE", "CE"],
    })


class TestEstabelecimentosPj:
    def test_so_os_pj_com_cnpj_de_14_digitos(self, pf_pj):
        mapa = cnes.mapa_de_colunas(pf_pj)
        tabela = cnes.estabelecimentos_pj(pf_pj, mapa)
        assert len(tabela) == 3
        assert (tabela["cnpj"].str.len() == 14).all()

    def test_conta_vinculos_e_profissionais(self, pf_pj):
        mapa = cnes.mapa_de_colunas(pf_pj)
        tabela = cnes.estabelecimentos_pj(pf_pj, mapa).set_index("cnpj")
        assert int(tabela.loc["11111111000101", "vinculos"]) == 2
        assert int(tabela.loc["11111111000101", "profissionais"]) == 2

    def test_cpf_de_pessoa_fisica_nao_entra(self, pf_pj):
        mapa = cnes.mapa_de_colunas(pf_pj)
        tabela = cnes.estabelecimentos_pj(pf_pj, mapa)
        assert "12345678901" not in set(tabela["cnpj"])

    def test_e_cnpj(self):
        assert cnes.e_cnpj("11111111000101")
        assert cnes.e_cnpj("11.111.111/0001-01")
        assert not cnes.e_cnpj("12345678901")
        assert not cnes.e_cnpj("")
        assert not cnes.e_cnpj(None)

    def test_coluna_ausente(self, pf_pj):
        sem = pf_pj.drop(columns=["CPF_CNPJ"])
        assert cnes.estabelecimentos_pj(sem, cnes.mapa_de_colunas(sem)).empty


class TestLigacaoComReceita:
    def test_resumo_dos_dois_lados(self, pf_pj, receita):
        mapa = cnes.mapa_de_colunas(pf_pj)
        pj = cnes.estabelecimentos_pj(pf_pj, mapa)
        resumo = cnes.resumo_da_ligacao(cnes.liga_com_receita(pj, receita))
        assert resumo["cnes_pj"] == 3
        assert resumo["casados"] == 2
        assert resumo["so_no_cnes"] == 1     # ...0003
        assert resumo["so_na_receita"] == 1  # ...0199, sem CNES
        assert resumo["pct_cnes_casado"] == pytest.approx(66.67, abs=0.01)

    def test_vinculos_dos_casados(self, pf_pj, receita):
        mapa = cnes.mapa_de_colunas(pf_pj)
        pj = cnes.estabelecimentos_pj(pf_pj, mapa)
        resumo = cnes.resumo_da_ligacao(cnes.liga_com_receita(pj, receita))
        assert resumo["vinculos_casados"] == 3   # 2 do ...0001 + 1 do ...0002

    def test_natureza_dos_casados_destaca_a_scp(self, pf_pj, receita):
        mapa = cnes.mapa_de_colunas(pf_pj)
        pj = cnes.estabelecimentos_pj(pf_pj, mapa)
        tabela = cnes.natureza_dos_casados(
            cnes.liga_com_receita(pj, receita)).set_index("natureza_juridica")
        assert bool(tabela.loc["2127", "e_scp"]) is True
        assert bool(tabela.loc["2062", "e_scp"]) is False
        assert int(tabela.loc["2127", "estabelecimentos"]) == 1

    def test_o_resumo_nao_tem_cnpj_nenhum(self, pf_pj, receita):
        mapa = cnes.mapa_de_colunas(pf_pj)
        pj = cnes.estabelecimentos_pj(pf_pj, mapa)
        resumo = cnes.resumo_da_ligacao(cnes.liga_com_receita(pj, receita))
        texto = str(resumo)
        for cnpj in ("11111111000101", "22222222000102", "33333333000103"):
            assert cnpj not in texto

    def test_natureza_dos_casados_nao_tem_cnpj(self, pf_pj, receita):
        mapa = cnes.mapa_de_colunas(pf_pj)
        pj = cnes.estabelecimentos_pj(pf_pj, mapa)
        tabela = cnes.natureza_dos_casados(cnes.liga_com_receita(pj, receita))
        assert "cnpj" not in tabela.columns
        assert "11111111000101" not in tabela.to_string()

    def test_cnpj_com_pontuacao_na_receita_ainda_casa(self, pf_pj):
        formatado = pd.DataFrame({
            "cnpj_completo": ["11.111.111/0001-01"],
            "natureza_juridica": ["2062"],
            "natureza_juridica_descricao": ["Sociedade Empresária Limitada"]})
        mapa = cnes.mapa_de_colunas(pf_pj)
        pj = cnes.estabelecimentos_pj(pf_pj, mapa)
        resumo = cnes.resumo_da_ligacao(cnes.liga_com_receita(pj, formatado))
        assert resumo["casados"] == 1

    def test_lado_cnes_vazio(self, receita):
        assert cnes.resumo_da_ligacao(
            cnes.liga_com_receita(pd.DataFrame(
                columns=["cnpj", "vinculos", "profissionais"]), receita)
        )["casados"] == 0


class TestVinculoPorNatureza:
    def test_conta_por_nat_jur(self):
        df = pd.DataFrame({
            "CBO": ["223505"] * 4,
            "NAT_JUR": ["1244", "1244", "2062", ""],
            "VINCULAC": ["010101", "080400", "010101", "010101"],
        })
        mapa = cnes.mapa_de_colunas(df)
        tabela = cnes.vinculo_por_natureza(df, mapa).set_index("nat_jur")
        assert int(tabela.loc["1244", "vinculos"]) == 2
        assert int(tabela.loc["(em branco)", "vinculos"]) == 1

    def test_usa_a_tabela_oficial(self):
        import cnes_cnv
        tabela_oficial = cnes_cnv.le_cnv_de_texto(
            "   1\n  1 ADMINISTRACAO PUBLICA MUNICIPAL        1244\n")
        df = pd.DataFrame({"CBO": ["223505"], "NAT_JUR": ["1244"],
                           "VINCULAC": ["010101"]})
        tabela = cnes.vinculo_por_natureza(
            df, cnes.mapa_de_colunas(df), tabela_oficial)
        assert tabela.iloc[0]["rotulo"] == "ADMINISTRACAO PUBLICA MUNICIPAL"

    def test_cruzamento_vinculo_x_natureza(self):
        df = pd.DataFrame({
            "CBO": ["223505"] * 4,
            "NAT_JUR": ["1244", "1244", "2062", "2062"],
            "VINCULAC": ["010101", "080400", "010101", "010101"],
        })
        cruz = cnes.cruza_vinculo_e_natureza(df, cnes.mapa_de_colunas(df))
        assert cruz.loc["01", "1244"] == 1
        assert cruz.loc["08", "1244"] == 1
        assert cruz.loc["01", "2062"] == 2

    def test_cruzamento_sem_coluna(self):
        df = pd.DataFrame({"CBO": ["223505"]})
        assert cnes.cruza_vinculo_e_natureza(df, cnes.mapa_de_colunas(df)).empty


# --------------------------------------------------------------------------
# Conferência do filtro de CBO e municípios
# --------------------------------------------------------------------------


class TestAvaliaFiltroCbo:
    @pytest.fixture
    def tabela_cbo(self):
        import cnes_cnv
        return cnes_cnv.le_cnv_de_texto(
            "    4\n"
            "  1 Enfermeiro                                 223505\n"
            "  2 Tecnico de enfermagem                      322205\n"
            "  3 Instrumentador cirurgico                   322225\n"
            "  4 Auxiliar de saude bucal                    322255\n")

    def test_quem_menciona_enfermagem_fica_no_recorte(self, pf, tabela_cbo):
        contagem = cnes.contagem_por_cbo(pf, "CBO")
        avaliacao = cnes.avalia_filtro_cbo(contagem, tabela_cbo).set_index("cbo")
        assert avaliacao.loc["223505", "veredito"] == "no recorte"
        assert avaliacao.loc["322205", "veredito"] == "no recorte"

    def test_os_excluidos_aparecem_como_excluidos(self, tabela_cbo):
        """Já decididos: o veredito não é mais "REVISAR"."""
        df = pd.DataFrame({"CBO": ["322225", "322255", "223505"]})
        contagem = cnes.contagem_por_cbo(df, "CBO")
        avaliacao = cnes.avalia_filtro_cbo(contagem, tabela_cbo).set_index("cbo")
        for codigo in ("322225", "322255"):
            assert bool(avaliacao.loc[codigo, "menciona_enfermagem"]) is False
            assert avaliacao.loc[codigo, "veredito"] == "EXCLUÍDO do recorte"

    def test_codigo_novo_sem_rotulo_de_enfermagem_vira_revisar(self, tabela_cbo):
        """O mecanismo de descoberta continua vivo para código futuro."""
        import cnes_cnv
        tabela = cnes_cnv.le_cnv_de_texto(
            "   1\n  1 Massoterapeuta                          322299\n")
        contagem = cnes.contagem_por_cbo(
            pd.DataFrame({"CBO": ["322299"]}), "CBO")
        avaliacao = cnes.avalia_filtro_cbo(contagem, tabela)
        assert avaliacao.iloc[0]["veredito"].startswith("REVISAR")

    def test_sem_tabela_usa_a_copia_e_declara(self):
        """Os rótulos de reserva foram copiados da tabela oficial, então dá
        para julgar com eles — mas a origem fica dita."""
        contagem = cnes.contagem_por_cbo(
            pd.DataFrame({"CBO": ["322205", "322225", "322255"]}), "CBO")
        avaliacao = cnes.avalia_filtro_cbo(contagem, None).set_index("cbo")
        assert (avaliacao["origem"] == cnes.ORIGEM_COPIA).all()
        assert avaliacao.loc["322205", "veredito"] == "no recorte"
        assert avaliacao.loc["322225", "veredito"] == "EXCLUÍDO do recorte"
        assert avaliacao.loc["322255", "veredito"] == "EXCLUÍDO do recorte"

    def test_codigo_sem_rotulo_nenhum_nao_decide(self):
        contagem = cnes.contagem_por_cbo(
            pd.DataFrame({"CBO": ["322299"]}), "CBO")
        avaliacao = cnes.avalia_filtro_cbo(contagem, None)
        assert avaliacao.iloc[0]["veredito"] == "sem rótulo — não dá para decidir"

    def test_marca_a_origem_do_rotulo(self, pf, tabela_cbo):
        contagem = cnes.contagem_por_cbo(pf, "CBO")
        avaliacao = cnes.avalia_filtro_cbo(contagem, tabela_cbo).set_index("cbo")
        assert avaliacao.loc["223505", "origem"] == "oficial (TAB_CNES)"
        # 223565 não está na tabela falsa, mas está na cópia
        assert avaliacao.loc["223565", "origem"] == cnes.ORIGEM_COPIA

    def test_so_avalia_a_familia_de_enfermagem(self, pf, tabela_cbo):
        contagem = cnes.contagem_por_cbo(pf, "CBO")
        avaliacao = cnes.avalia_filtro_cbo(contagem, tabela_cbo)
        assert "225125" not in set(avaliacao["cbo"])

    def test_ordenado_por_vinculos(self, pf, tabela_cbo):
        avaliacao = cnes.avalia_filtro_cbo(
            cnes.contagem_por_cbo(pf, "CBO"), tabela_cbo)
        assert list(avaliacao["vinculos"]) == sorted(avaliacao["vinculos"],
                                                     reverse=True)

    @pytest.mark.parametrize("rotulo,esperado", [
        ("Tecnico de enfermagem", True),
        ("Técnico de Enfermagem", True),
        ("ENFERMEIRO", True),
        ("Auxiliar de enfermagem do trabalho", True),
        ("Instrumentador cirurgico", False),
        ("Auxiliar de saude bucal", False),
        ("", False),
        (None, False),
    ])
    def test_menciona_enfermagem(self, rotulo, esperado):
        assert cnes.menciona_enfermagem(rotulo) is esperado


class TestTopMunicipios:
    def test_conta_e_ordena(self, pf):
        tabela = cnes.top_municipios(pf, "CODUFMUN", top=5)
        assert int(tabela.iloc[0]["vinculos"]) == 8
        assert tabela.iloc[0]["codigo_ibge"] == "230440"

    def test_decodifica_o_nome(self, pf):
        import cnes_cnv
        tabela_mun = cnes_cnv.le_cnv_de_texto(
            "    2\n  1 FORTALEZA                               230440\n"
            "  2 JUAZEIRO DO NORTE                       231290\n")
        tabela = cnes.top_municipios(pf, "CODUFMUN", tabela_mun).set_index("codigo_ibge")
        assert tabela.loc["230440", "municipio"] == "FORTALEZA"
        assert tabela.loc["231290", "municipio"] == "JUAZEIRO DO NORTE"

    def test_sem_tabela_fica_com_travessao(self, pf):
        tabela = cnes.top_municipios(pf, "CODUFMUN")
        assert (tabela["municipio"] == "—").all()

    def test_codigo_fora_da_tabela(self, pf):
        import cnes_cnv
        vazia = cnes_cnv.le_cnv_de_texto("    1\n  1 OUTRO   999999\n")
        tabela = cnes.top_municipios(pf, "CODUFMUN", vazia)
        assert (tabela["municipio"] == "(sem rótulo na tabela)").all()

    def test_coluna_ausente(self, pf):
        assert cnes.top_municipios(pf, "NAO_EXISTE").empty


class TestColunaTemDado:
    def test_coluna_cheia(self, pf):
        assert cnes.coluna_tem_dado(pf, "CBO")

    def test_coluna_toda_vazia(self, pf):
        """O PF real tem TERCEIRO e NIV_HIER 100% em branco."""
        vazia = pf.assign(TERCEIRO="")
        assert not cnes.coluna_tem_dado(vazia, "TERCEIRO")

    def test_coluna_ausente_ou_none(self, pf):
        assert not cnes.coluna_tem_dado(pf, "NAO_EXISTE")
        assert not cnes.coluna_tem_dado(pf, None)


class TestRotulosConferidosNoPacote:
    """Rótulos copiados do CBO_02.dbf/CBO.dbf reais, com o veredito de cada um.

    São os códigos que apareceram no PF do CE 2026-08 e que estavam sem
    rótulo na primeira rodada.
    """

    @pytest.mark.parametrize("codigo,rotulo,manter", [
        ("322245", "Técnico de enfermagem da estratégia de saúde da família", True),
        ("322250", "Auxiliar de enfermagem da estratégia de saúde da família", True),
        ("322210", "Técnico de enfermagem de terapia intensiva", True),
        ("322215", "Técnico de enfermagem do trabalho", True),
        ("322220", "Técnico de enfermagem psiquiátrica", True),
        ("322235", "Auxiliar de enfermagem do trabalho", True),
        ("223580", "Enfermeiro estomaterapeuta", True),
        # estes três estão na família mas o rótulo não fala de enfermagem
        ("322255", "Tecnico em agente comunitario de saude", False),
        ("322225", "Instrumentador cirúrgico", False),
        ("223570", "Perfusionista", False),
    ])
    def test_rotulo_e_veredito(self, codigo, rotulo, manter):
        assert cnes.ROTULOS_CBO[codigo] == rotulo
        assert cnes.menciona_enfermagem(rotulo) is manter

    def test_os_tres_a_revisar_somam_pouco_mas_nao_nada(self):
        """No CE: 322255 tem 5.004 vínculos, os outros dois 22 juntos."""
        a_revisar = [c for c, r in cnes.ROTULOS_CBO.items()
                     if not cnes.menciona_enfermagem(r)]
        assert set(a_revisar) == {"322255", "322225", "223570", "322240"}


# --------------------------------------------------------------------------
# Exclusões do recorte
# --------------------------------------------------------------------------


class TestCbosExcluidos:
    """Lista de EXCLUSÃO, não de inclusão.

    A diferença importa: com lista de inclusão, um CBO novo de enfermagem
    ficaria de fora em silêncio. Com exclusão, ele entra e só sai se alguém
    olhar o rótulo oficial e decidir.
    """

    @pytest.mark.parametrize("codigo,rotulo", [
        ("322255", "Tecnico em agente comunitario de saude"),
        ("223570", "Perfusionista"),
        ("322225", "Instrumentador cirúrgico"),
    ])
    def test_os_tres_estao_na_lista_com_motivo(self, codigo, rotulo):
        assert codigo in cnes.CBOS_EXCLUIDOS
        assert cnes.motivo_da_exclusao(codigo)
        assert cnes.ROTULOS_CBO[codigo] == rotulo
        assert not cnes.menciona_enfermagem(rotulo)

    def test_sao_exatamente_tres(self):
        assert len(cnes.CBOS_EXCLUIDOS) == 3

    @pytest.mark.parametrize("codigo", ["322255", "223570", "322225"])
    def test_excluido_sai_do_filtro(self, codigo):
        assert cnes.e_cbo_excluido(codigo)
        assert not cnes.e_cbo_enfermagem(codigo)
        assert cnes.classifica_cbo(codigo) == cnes.CLASSE_EXCLUIDA

    @pytest.mark.parametrize("codigo", [
        "223505", "223565", "322205", "322230", "322245", "322250",
        "322210", "322215", "322220", "322235", "223580",
    ])
    def test_quem_e_de_enfermagem_continua_dentro(self, codigo):
        assert cnes.e_cbo_enfermagem(codigo)
        assert not cnes.e_cbo_excluido(codigo)

    def test_322245_e_322250_continuam_dentro(self):
        """Os dois maiores da ESF, que seriam os mais fáceis de perder.

        Até 23/12 caíam em "outra ocupação de enfermagem", onde ninguém os
        via: 100.730 e 14.748 vínculos em 2026-08. Agora são técnico e
        auxiliar, como na RAIS e no SINAN.
        """
        assert cnes.classifica_cbo("322245") == cnes.CLASSE_TECNICO
        assert cnes.classifica_cbo("322250") == cnes.CLASSE_AUXILIAR
        for codigo in ("322245", "322250"):
            assert cnes.e_cbo_enfermagem(codigo), codigo

    def test_codigo_novo_da_familia_entra_automaticamente(self):
        """O ponto da lista de exclusão: 223599 e 3222X9 não existem hoje."""
        for codigo in ("223599", "223575", "223585", "322299", "322260"):
            assert cnes.e_cbo_enfermagem(codigo), codigo
            assert not cnes.e_cbo_excluido(codigo), codigo

    def test_codigo_novo_alfanumerico_tambem_entra(self):
        for codigo in ("2235C1", "2235C9", "3222E1", "3222F9"):
            assert cnes.e_cbo_enfermagem(codigo), codigo

    def test_codigo_de_fora_da_familia_segue_fora(self):
        for codigo in ("225125", "223605", "322105", "223405"):
            assert not cnes.e_cbo_enfermagem(codigo)
            assert cnes.classifica_cbo(codigo) == cnes.CLASSE_FORA

    def test_filtro_no_dataframe_remove_os_excluidos(self):
        df = pd.DataFrame({"CBO": [
            "223505", "322205", "322255", "223570", "322225", "223599",
            "225125"]})
        enf = cnes.filtra_enfermagem(df, "CBO")
        assert sorted(enf["CBO"]) == ["223505", "223599", "322205"]

    def test_contagem_marca_a_classe_excluida(self):
        df = pd.DataFrame({"CBO": ["223505", "322255", "322255", "225125"]})
        contagem = cnes.contagem_por_cbo(df, "CBO").set_index("cbo")
        assert contagem.loc["322255", "classe"] == cnes.CLASSE_EXCLUIDA
        assert contagem.loc["223505", "classe"] == cnes.CLASSE_ENFERMEIRO
        assert contagem.loc["225125", "classe"] == cnes.CLASSE_FORA


class TestTabelaDeExcluidos:
    @pytest.fixture
    def contagem(self) -> pd.DataFrame:
        df = pd.DataFrame({"CBO": (["322255"] * 5 + ["223570"] * 2
                                   + ["322225"] + ["223505"] * 10
                                   + ["225125"] * 3)})
        return cnes.contagem_por_cbo(df, "CBO")

    def test_colunas(self, contagem):
        tabela = cnes.tabela_de_excluidos(contagem)
        assert list(tabela.columns) == [
            "cbo", "rotulo_oficial", "origem", "motivo", "vinculos", "pct"]

    def test_so_os_excluidos(self, contagem):
        tabela = cnes.tabela_de_excluidos(contagem)
        assert set(tabela["cbo"]) == {"322255", "223570", "322225"}

    def test_ordenado_por_vinculos(self, contagem):
        tabela = cnes.tabela_de_excluidos(contagem)
        assert list(tabela["cbo"]) == ["322255", "223570", "322225"]
        assert list(tabela["vinculos"]) == [5, 2, 1]

    def test_traz_o_motivo(self, contagem):
        tabela = cnes.tabela_de_excluidos(contagem).set_index("cbo")
        assert "agente comunitário" in tabela.loc["322255", "motivo"]
        assert "circulação extracorpórea" in tabela.loc["223570", "motivo"]

    def test_rotulo_oficial_quando_a_tabela_existe(self, contagem):
        import cnes_cnv
        tabela_cbo = cnes_cnv.le_cnv_de_texto(
            "   1\n  1 Tecnico em agente comunitario de saude      322255\n")
        tabela = cnes.tabela_de_excluidos(contagem, tabela_cbo).set_index("cbo")
        assert tabela.loc["322255", "origem"] == "oficial (TAB_CNES)"
        assert tabela.loc["223570", "origem"] == cnes.ORIGEM_COPIA

    def test_vazia_quando_nao_ha_excluido_no_arquivo(self):
        contagem = cnes.contagem_por_cbo(
            pd.DataFrame({"CBO": ["223505", "322205"]}), "CBO")
        assert cnes.tabela_de_excluidos(contagem).empty

    def test_contagem_vazia(self):
        assert cnes.tabela_de_excluidos(pd.DataFrame()).empty


# --------------------------------------------------------------------------
# Códigos de vínculo sem rótulo oficial
# --------------------------------------------------------------------------


@pytest.fixture
def tabela_vinculo(tmp_path):
    """Recorte do VINCULO.dbf real: a família 08 sem o subtipo 07.

    É exatamente a situação do 080701, que aparece no PF do CE com 22
    vínculos e não está em nenhuma das duas fontes do TAB_CNES.

    Escrito como .dbf, não como .cnv, porque é de lá que vem o original — e
    porque o parser de .cnv tira números do começo da descrição (coluna de
    hierarquia), o que comeria o "08" de "08 INTERMEDIADO".
    """
    import cnes_cnv
    from test_cnes_cnv import escreve_dbf
    caminho = escreve_dbf(tmp_path / "VINCULO.dbf", [
        ("010101", "01 VINCULO EMPREGATICIO / 01 ESTATUTARIO / 01 SERVIDOR PROPRIO"),
        ("080400", "08 INTERMEDIADO / 04 CELETISTA / 00 NAO SE APLICA"),
        ("080501", "08 INTERMEDIADO / 05 AUTONOMO / 01 PESSOA JURIDICA"),
        ("080600", "08 INTERMEDIADO / 06 COOPERADO / 00 NAO SE APLICA"),
        ("021000", "02 AUTONOMO / 10 PESSOA FISICA / 00 NAO SE APLICA"),
    ])
    # carrega_tabelas usa o nome do arquivo como origem; aqui igual
    return cnes_cnv.le_dbf_dominio(caminho, nome=caminho.name)


class TestPartesDoVinculo:
    def test_quebra_em_familia_tipo_subtipo(self):
        assert cnes.partes_do_vinculo("080701") == ("08", "07", "01")
        assert cnes.partes_do_vinculo("010101") == ("01", "01", "01")

    def test_vazio(self):
        assert cnes.partes_do_vinculo("") == ("", "", "")
        assert cnes.partes_do_vinculo(None) == ("", "", "")


class TestRotuloPelaHierarquia:
    def test_monta_com_a_familia_documentada(self, tabela_vinculo):
        """080701: família 08 existe, subtipo 07 não."""
        rotulo = cnes.rotulo_vinculo("080701", tabela_vinculo)
        assert "08 INTERMEDIADO" in rotulo
        assert "07 (subtipo não documentado)" in rotulo
        assert cnes.MARCA_NAO_DOCUMENTADO in rotulo

    def test_nao_inventa_nome_para_o_subtipo(self, tabela_vinculo):
        rotulo = cnes.rotulo_vinculo("080701", tabela_vinculo)
        for palavra in ("COOPERADO", "CELETISTA", "AUTONOMO", "TEMPORARIO"):
            assert palavra not in rotulo.upper(), palavra

    def test_usa_o_subtipo_quando_a_familia_o_documenta(self, tabela_vinculo):
        """080502 não tem linha, mas 080501 documenta o subtipo 05."""
        rotulo = cnes.rotulo_vinculo("080502", tabela_vinculo)
        assert "08 INTERMEDIADO" in rotulo
        assert "05 AUTONOMO" in rotulo
        assert cnes.MARCA_NAO_DOCUMENTADO in rotulo

    def test_familia_desconhecida_nao_monta_nada(self, tabela_vinculo):
        assert cnes.rotulo_vinculo_por_hierarquia("990101", tabela_vinculo) is None

    def test_codigo_oficial_nao_passa_pela_hierarquia(self, tabela_vinculo):
        rotulo = cnes.rotulo_vinculo("080400", tabela_vinculo)
        assert rotulo == "08 INTERMEDIADO / 04 CELETISTA / 00 NAO SE APLICA"
        assert cnes.MARCA_NAO_DOCUMENTADO not in rotulo

    def test_sem_tabela_nao_monta(self):
        assert cnes.rotulo_vinculo_por_hierarquia("080701", None) is None


class TestOrigemDoRotulo:
    def test_oficial_diz_o_arquivo(self, tabela_vinculo):
        assert cnes.origem_do_rotulo_de_vinculo("080400", tabela_vinculo) == \
            "VINCULO.dbf"

    def test_hierarquia_e_declarada(self, tabela_vinculo):
        assert cnes.origem_do_rotulo_de_vinculo("080701", tabela_vinculo) == \
            "hierarquia do código"

    def test_sem_nada(self, tabela_vinculo):
        assert cnes.origem_do_rotulo_de_vinculo("990101", tabela_vinculo) == "—"
        assert cnes.origem_do_rotulo_de_vinculo("080400", None) == "—"

    def test_funde_duas_fontes_e_diz_qual_respondeu(self, tmp_path):
        """Como na CBO: código exato de qualquer das duas ganha."""
        import cnes_cnv
        pasta = tmp_path / "t"
        pasta.mkdir()
        (pasta / "Vinculo.cnv").write_text(
            "   1\n  1 Profissional CONTRATADO            1\n",
            encoding="latin-1")
        from test_cnes_cnv import escreve_dbf
        escreve_dbf(pasta / "VINCULO.dbf",
                    [("080400", "08 INTERMEDIADO / 04 CELETISTA")])
        tabela = cnes_cnv.carrega_tabelas(pasta)["vinculo"]
        assert tabela.fontes == ["VINCULO.dbf", "Vinculo.cnv"]
        assert cnes.origem_do_rotulo_de_vinculo("080400", tabela) == "VINCULO.dbf"
        assert cnes.origem_do_rotulo_de_vinculo("1", tabela) == "Vinculo.cnv"


class TestDistribuicaoComOrigem:
    def test_coluna_de_origem(self, tabela_vinculo):
        df = pd.DataFrame({"CBO": ["223505"] * 3,
                           "VINCULAC": ["080400", "080701", "080701"]})
        tabela = cnes.distribuicao_de_vinculo(
            df, "VINCULAC", tabela_vinculo).set_index("codigo")
        assert tabela.loc["080400", "origem"] == "VINCULO.dbf"
        assert tabela.loc["080701", "origem"] == "hierarquia do código"

    def test_tabela_sem_rotulo_oficial(self, tabela_vinculo):
        df = pd.DataFrame({"VINCULAC": ["080400"] * 10 + ["080701"] * 22})
        distribuicao = cnes.distribuicao_de_vinculo(
            df, "VINCULAC", tabela_vinculo)
        fora = cnes.tabela_sem_rotulo_oficial(distribuicao)
        assert list(fora["codigo"]) == ["080701"]
        assert int(fora.iloc[0]["vinculos"]) == 22
        assert "subtipos 01 a 06" in fora.iloc[0]["motivo"]

    def test_codigo_novo_sem_rotulo_e_acusado(self, tabela_vinculo):
        """Fora da lista de exceções, o motivo grita."""
        df = pd.DataFrame({"VINCULAC": ["080900"]})
        distribuicao = cnes.distribuicao_de_vinculo(
            df, "VINCULAC", tabela_vinculo)
        fora = cnes.tabela_sem_rotulo_oficial(distribuicao)
        assert fora.iloc[0]["motivo"].startswith("NÃO ESPERADO")

    def test_vazia_quando_tudo_tem_rotulo(self, tabela_vinculo):
        df = pd.DataFrame({"VINCULAC": ["080400", "080600"]})
        distribuicao = cnes.distribuicao_de_vinculo(
            df, "VINCULAC", tabela_vinculo)
        assert cnes.tabela_sem_rotulo_oficial(distribuicao).empty

    def test_em_branco_nao_entra(self, tabela_vinculo):
        df = pd.DataFrame({"VINCULAC": ["", "080400"]})
        distribuicao = cnes.distribuicao_de_vinculo(
            df, "VINCULAC", tabela_vinculo)
        assert cnes.tabela_sem_rotulo_oficial(distribuicao).empty


class TestExcecoesConhecidas:
    def test_080701_esta_documentado_como_excecao(self):
        assert "080701" in cnes.VINCULOS_SEM_ROTULO_OFICIAL
        motivo = cnes.VINCULOS_SEM_ROTULO_OFICIAL["080701"]
        assert "VINCULO.dbf" in motivo and "Vinculo.cnv" in motivo
        assert "subtipos 01 a 06" in motivo

    def test_e_a_unica_excecao(self):
        assert len(cnes.VINCULOS_SEM_ROTULO_OFICIAL) == 1

    def test_consulta_por_codigo(self):
        assert cnes.e_vinculo_sem_rotulo_oficial("080701")
        assert not cnes.e_vinculo_sem_rotulo_oficial("080400")
        assert cnes.motivo_sem_rotulo("080400") == ""


# --------------------------------------------------------------------------
# Rótulo do nível da família
# --------------------------------------------------------------------------


class TestRotuloDaFamilia:
    """A família 08 é "08 INTERMEDIADO", não "08 INTERMEDIADO / 06 COOPERADO".

    O rótulo do VINCULO.dbf é hierárquico; pegar o rótulo inteiro de um
    código qualquer da família mostrava o subtipo daquele código.
    """

    def test_so_o_primeiro_nivel(self, tabela_vinculo):
        assert cnes.rotulo_da_familia_de_vinculo("08", tabela_vinculo) == \
            "08 INTERMEDIADO"
        assert cnes.rotulo_da_familia_de_vinculo("01", tabela_vinculo) == \
            "01 VINCULO EMPREGATICIO"
        assert cnes.rotulo_da_familia_de_vinculo("02", tabela_vinculo) == \
            "02 AUTONOMO"

    def test_nao_vaza_subtipo(self, tabela_vinculo):
        rotulo = cnes.rotulo_da_familia_de_vinculo("08", tabela_vinculo)
        for subtipo in ("COOPERADO", "CELETISTA", "AUTONOMO", "/"):
            assert subtipo not in rotulo, subtipo

    def test_usa_a_linha_da_propria_familia_quando_existe(self, tmp_path):
        """010000 é a linha da família; tem prioridade sobre um irmão."""
        import cnes_cnv
        from test_cnes_cnv import escreve_dbf
        caminho = escreve_dbf(tmp_path / "V.dbf", [
            ("010101", "01 VINCULO EMPREGATICIO / 01 ESTATUTARIO / 01 PROPRIO"),
            ("010000", "01 VINCULO EMPREGATICIO / 00 SEM TIPO / 00 SEM SUBTIPO"),
        ])
        tabela = cnes_cnv.le_dbf_dominio(caminho)
        assert cnes.rotulo_da_familia_de_vinculo("01", tabela) == \
            "01 VINCULO EMPREGATICIO"

    def test_familia_desconhecida(self, tabela_vinculo):
        assert cnes.rotulo_da_familia_de_vinculo("99", tabela_vinculo) is None

    def test_sem_tabela_ou_sem_familia(self, tabela_vinculo):
        assert cnes.rotulo_da_familia_de_vinculo("08", None) is None
        assert cnes.rotulo_da_familia_de_vinculo("", tabela_vinculo) is None

    def test_na_distribuicao_por_familia(self, tabela_vinculo):
        df = pd.DataFrame({"VINCULAC": ["080400", "080600", "010101"]})
        tabela = cnes.distribuicao_por_familia_de_vinculo(
            df, "VINCULAC", tabela_vinculo).set_index("familia")
        assert tabela.loc["08", "rotulo_da_familia"] == "08 INTERMEDIADO"
        assert tabela.loc["01", "rotulo_da_familia"] == "01 VINCULO EMPREGATICIO"
        assert "COOPERADO" not in tabela.loc["08", "rotulo_da_familia"]


# --------------------------------------------------------------------------
# Diagnóstico: a tabela apontada decodifica a coluna?
# --------------------------------------------------------------------------


class TestCoberturaDaTabela:
    """ESFERA_A vem com letras e EsferAdm.CNV usa 01/02/03.

    Em vez de encher o relatório de "(sem rótulo na tabela)", o script mede
    a cobertura e diz que a tabela apontada não serve.
    """

    @pytest.fixture
    def tabela_numerica(self):
        import cnes_cnv
        return cnes_cnv.le_cnv_de_texto(
            "   3\n  1 FEDERAL        01\n  2 ESTADUAL      02\n"
            "  3 MUNICIPAL     03\n", nome="EsferAdm.CNV")

    @pytest.fixture
    def tabela_de_letras(self):
        import cnes_cnv
        return cnes_cnv.le_cnv_de_texto(
            "   3\n  1 DUPLA       D\n  2 ESTADUAL    E\n"
            "  3 MUNICIPAL   M\n", nome="TPGESTAO.CNV")

    def test_cobertura_total(self, tabela_de_letras):
        df = pd.DataFrame({"ESFERA_A": ["M", "E", "D", "M"]})
        cobertura, fora = cnes.cobertura_da_tabela(
            df, "ESFERA_A", tabela_de_letras)
        assert cobertura == 100.0 and fora == []

    def test_cobertura_zero_aponta_os_valores(self, tabela_numerica):
        df = pd.DataFrame({"ESFERA_A": ["M", "E", "D"]})
        cobertura, fora = cnes.cobertura_da_tabela(
            df, "ESFERA_A", tabela_numerica)
        assert cobertura == 0.0
        assert fora == ["D", "E", "M"]

    def test_cobertura_parcial(self, tabela_de_letras):
        df = pd.DataFrame({"X": ["M", "M", "Z", "Z"]})
        cobertura, fora = cnes.cobertura_da_tabela(df, "X", tabela_de_letras)
        assert cobertura == 50.0 and fora == ["Z"]

    def test_vazios_nao_contam(self, tabela_de_letras):
        df = pd.DataFrame({"X": ["M", "", "  ", None]})
        cobertura, _fora = cnes.cobertura_da_tabela(df, "X", tabela_de_letras)
        assert cobertura == 100.0

    def test_coluna_ou_tabela_ausente(self, tabela_de_letras):
        df = pd.DataFrame({"X": ["M"]})
        assert cnes.cobertura_da_tabela(df, "NAO_EXISTE", tabela_de_letras) == (0.0, [])
        assert cnes.cobertura_da_tabela(df, "X", None) == (0.0, [])

    def test_acha_a_melhor_tabela(self, tabela_numerica, tabela_de_letras):
        df = pd.DataFrame({"ESFERA_A": ["M", "E", "D"]})
        tabelas = {"esfera": tabela_numerica, "gestao": tabela_de_letras}
        melhores = cnes.melhor_tabela_para_coluna(df, "ESFERA_A", tabelas)
        assert melhores == [("gestao", 100.0)]

    def test_nenhuma_tabela_serve(self, tabela_numerica):
        df = pd.DataFrame({"X": ["ZZZ"]})
        assert cnes.melhor_tabela_para_coluna(
            df, "X", {"esfera": tabela_numerica}) == []

    def test_ignora_papel_sem_tabela(self, tabela_de_letras):
        df = pd.DataFrame({"X": ["M"]})
        melhores = cnes.melhor_tabela_para_coluna(
            df, "X", {"gestao": tabela_de_letras, "cbo": None})
        assert melhores == [("gestao", 100.0)]


class TestChavesDeCnpj:
    """CPF_CNPJ e CNPJ_MAN respondem perguntas diferentes.

    O cruzamento usava só o CPF_CNPJ, que é o CNPJ do estabelecimento de
    saúde. Procurar uma empresa interposta por ali pergunta "ela é um
    estabelecimento de saúde?", não "ela emprega enfermeiros?".
    """

    @pytest.fixture
    def pf(self):
        return pd.DataFrame({
            "CNES": ["1", "1", "2", "2"],
            "CBO": ["223505", "322205", "223505", "322205"],
            "CNS_PROF": ["a", "b", "c", "d"],
            "CPF_CNPJ": ["11111111000101"] * 2 + ["22222222000102"] * 2,
            "CNPJ_MAN": ["99999999000199"] * 4,
            "PF_PJ": ["3"] * 4,
            "VINCULAC": ["080600", "010101", "080400", "010101"],
            "TERCEIRO": ["1", "0", "1", "0"],
            "NAT_JUR": ["2127", "1244", "2127", "1244"],
            "HORA_AMB": [40] * 4})

    def test_estabelecimento_e_mantenedora_sao_chaves_diferentes(self, pf):
        mapa = cnes.mapa_de_colunas(pf)
        estab = set(cnes.estabelecimentos_pj(pf, mapa)["cnpj"])
        mant = set(cnes.por_mantenedora(pf, mapa)["cnpj"])
        assert estab == {"11111111000101", "22222222000102"}
        assert mant == {"99999999000199"}
        assert not (estab & mant)

    def test_mantenedora_agrega_os_estabelecimentos(self, pf):
        mant = cnes.por_mantenedora(pf, cnes.mapa_de_colunas(pf))
        assert int(mant.iloc[0]["vinculos"]) == 4
        assert int(mant.iloc[0]["profissionais"]) == 4

    def test_sem_coluna_de_mantenedora(self, pf):
        sem = pf.drop(columns=["CNPJ_MAN"])
        assert cnes.por_mantenedora(sem, cnes.mapa_de_colunas(sem)).empty

    def test_mantenedora_nao_filtra_por_pf_pj(self, pf):
        """PF_PJ é marca do estabelecimento, não da mantenedora."""
        pessoa_fisica = pf.copy()
        pessoa_fisica["PF_PJ"] = "1"
        mapa = cnes.mapa_de_colunas(pessoa_fisica)
        assert cnes.estabelecimentos_pj(pessoa_fisica, mapa).empty
        assert not cnes.por_mantenedora(pessoa_fisica, mapa).empty


class TestTerceiroEVinculo:
    @pytest.fixture
    def pf(self):
        return pd.DataFrame({
            "CBO": ["223505"] * 6,
            "TERCEIRO": ["1", "1", "0", "0", "1", ""],
            "VINCULAC": ["080600", "010101", "010101", "080400",
                         "080600", "010101"],
            "HORA_AMB": [40] * 6})

    def test_cruza_as_duas_marcas(self, pf):
        tabela = cnes.cruza_terceiro_e_vinculo(pf, cnes.mapa_de_colunas(pf))
        assert int(tabela["vinculos"].sum()) == 6
        assert "(em branco)" in set(tabela["terceiro"])

    def test_terceiro_fora_da_familia_08_aparece(self, pf):
        """O caso que interessa: terceiro que a família 08 não pega."""
        tabela = cnes.cruza_terceiro_e_vinculo(
            pf, cnes.mapa_de_colunas(pf)).set_index(["terceiro", "familia"])
        assert int(tabela.loc[("1", "01"), "vinculos"]) == 1

    def test_sem_a_coluna(self, pf):
        sem = pf.drop(columns=["TERCEIRO"])
        assert cnes.cruza_terceiro_e_vinculo(
            sem, cnes.mapa_de_colunas(sem)).empty


class TestNaturezaDeQuemRecebeIntermediado:
    @pytest.fixture
    def pf(self):
        return pd.DataFrame({
            "CBO": ["223505"] * 6,
            "VINCULAC": ["080600", "080400", "080600", "010101",
                         "010101", "080600"],
            "NAT_JUR": ["1244", "1244", "2062", "2127", "1244", "1244"],
            "HORA_AMB": [40] * 6})

    def test_so_conta_a_familia_08(self, pf):
        tabela = cnes.natureza_de_quem_recebe_intermediado(
            pf, cnes.mapa_de_colunas(pf))
        assert int(tabela["intermediados"].sum()) == 4

    def test_percentual_sobre_o_intermediado(self, pf):
        tabela = cnes.natureza_de_quem_recebe_intermediado(
            pf, cnes.mapa_de_colunas(pf)).set_index("natureza")
        assert int(tabela.loc["1244", "intermediados"]) == 3
        assert tabela.loc["1244", "pct_do_intermediado"] == 75.0

    def test_natureza_sem_intermediado_fica_fora(self, pf):
        tabela = cnes.natureza_de_quem_recebe_intermediado(
            pf, cnes.mapa_de_colunas(pf))
        assert "2127" not in set(tabela["natureza"])

    def test_sem_intermediado_nenhum(self, pf):
        direto = pf.copy()
        direto["VINCULAC"] = "010101"
        assert cnes.natureza_de_quem_recebe_intermediado(
            direto, cnes.mapa_de_colunas(direto)).empty


class TestFormaDeInsercao:
    """A pergunta do coordenador: PJ ou não, que não é direto ou intermediado."""

    @pytest.mark.parametrize("codigo,esperado", [
        ("020900", cnes.FORMA_PJ),              # autônomo / pessoa jurídica
        ("080501", cnes.FORMA_PJ),              # intermediado / autônomo / PJ
        ("021100", cnes.FORMA_COOPERADO),
        ("020800", cnes.FORMA_COOPERADO),
        ("030000", cnes.FORMA_COOPERADO),
        ("080600", cnes.FORMA_COOPERADO),
        ("021000", cnes.FORMA_AUTONOMO_PF),     # autônomo / pessoa física
        ("020700", cnes.FORMA_AUTONOMO_PF),     # RPA
        ("080502", cnes.FORMA_AUTONOMO_PF),
        ("040300", cnes.FORMA_PROPRIETARIO),
        ("010101", cnes.FORMA_EMPREGATICIO),
        ("010500", cnes.FORMA_EMPREGATICIO),
        ("100100", cnes.FORMA_EMPREGATICIO),
        ("080100", cnes.FORMA_EMPREGATICIO_TERCEIRA),
        ("080200", cnes.FORMA_EMPREGATICIO_TERCEIRA),
        ("080400", cnes.FORMA_EMPREGATICIO_TERCEIRA),
        ("050101", cnes.FORMA_FORMACAO),
        ("060101", cnes.FORMA_FORMACAO),
        ("070101", cnes.FORMA_FORMACAO),
        ("090100", cnes.FORMA_INFORMAL),
    ])
    def test_classifica(self, codigo, esperado):
        assert cnes.classifica_forma_de_insercao(codigo) == esperado

    def test_celetista_via_terceira_nao_e_pejotizacao(self):
        """080400 é CLT contratada por empresa terceira: tem carteira."""
        assert cnes.classifica_forma_de_insercao("080400") == \
            cnes.FORMA_EMPREGATICIO_TERCEIRA
        assert cnes.FORMA_EMPREGATICIO_TERCEIRA not in \
            cnes.FORMAS_SEM_VINCULO_DE_EMPREGO

    def test_pejotizacao_e_o_conjunto_sem_emprego(self):
        assert cnes.FORMA_PJ in cnes.FORMAS_SEM_VINCULO_DE_EMPREGO
        assert cnes.FORMA_EMPREGATICIO not in cnes.FORMAS_SEM_VINCULO_DE_EMPREGO

    def test_nenhum_codigo_cai_em_outra_por_engano(self):
        """Todo código real do VINCULAC tem de ter classificação."""
        reais = ["010000", "010100", "010101", "010500", "020000", "020100",
                 "020500", "020700", "020800", "020900", "021000", "021100",
                 "030000", "040100", "040300", "050101", "060101", "070101",
                 "080100", "080400", "080501", "080502", "080600", "090100",
                 "100100"]
        sem_classe = [c for c in reais
                      if cnes.classifica_forma_de_insercao(c) == cnes.FORMA_OUTRA]
        assert sem_classe == [], f"sem classificação: {sem_classe}"

    @pytest.mark.parametrize("codigo", [
        "020000", "020100", "020200", "020300", "020400", "020500", "020600"])
    def test_autonomo_sem_forma_declarada(self, codigo):
        """Zona cinzenta: autônomo, mas o CNES não diz se PJ ou PF."""
        assert cnes.classifica_forma_de_insercao(codigo) == \
            cnes.FORMA_AUTONOMO_SEM_FORMA

    def test_a_zona_cinzenta_conta_como_sem_emprego(self):
        """São autônomos: não têm vínculo de emprego, qualquer que seja a forma."""
        assert cnes.FORMA_AUTONOMO_SEM_FORMA in \
            cnes.FORMAS_SEM_VINCULO_DE_EMPREGO

    def test_empregado_publico_intermediado_nao_e_pejotizacao(self):
        assert cnes.classifica_forma_de_insercao("080100") != cnes.FORMA_PJ

    def test_familia_08_inteira_superestimaria(self):
        """É por isso que o recorte é por código, não por família."""
        da_familia_08 = ["080100", "080200", "080300", "080400",
                         "080501", "080502", "080600"]
        pejotizados = [c for c in da_familia_08
                       if cnes.classifica_forma_de_insercao(c) == cnes.FORMA_PJ]
        assert pejotizados == ["080501"]

    def test_pj_e_pf_do_mesmo_subtipo_se_separam(self):
        """080501 e 080502 só diferem no último par de dígitos."""
        assert cnes.classifica_forma_de_insercao("080501") == cnes.FORMA_PJ
        assert cnes.classifica_forma_de_insercao("080502") == \
            cnes.FORMA_AUTONOMO_PF

    def test_codigo_desconhecido_vai_para_outra(self):
        assert cnes.classifica_forma_de_insercao("990000") == cnes.FORMA_OUTRA

    def test_vazio(self):
        assert cnes.classifica_forma_de_insercao("") == cnes.FORMA_OUTRA


class TestTabelaDePejotizacao:
    @pytest.fixture
    def pf(self):
        return pd.DataFrame({
            "CBO": ["223505"] * 10,
            "CNS_PROF": ["a", "a", "b", "c", "d", "e", "f", "g", "h", "i"],
            "VINCULAC": ["020900", "080501", "020900", "080600", "021000",
                         "010101", "010101", "010500", "080400", "040300"],
            "UF_ARQUIVO": ["PE"] * 10,
            "HORA_AMB": [40] * 10})

    def test_conta_as_formas(self, pf):
        tabela = cnes.tabela_de_pejotizacao(
            pf, cnes.mapa_de_colunas(pf)).set_index("forma")
        assert int(tabela.loc[cnes.FORMA_PJ, "vinculos"]) == 3
        assert int(tabela.loc[cnes.FORMA_COOPERADO, "vinculos"]) == 1
        assert int(tabela.loc[cnes.FORMA_AUTONOMO_PF, "vinculos"]) == 1
        assert int(tabela.loc[cnes.FORMA_EMPREGATICIO, "vinculos"]) == 3
        # 080400 tem carteira, só que por empresa terceira
        assert int(
            tabela.loc[cnes.FORMA_EMPREGATICIO_TERCEIRA, "vinculos"]) == 1

    def test_percentuais_somam_cem(self, pf):
        tabela = cnes.tabela_de_pejotizacao(pf, cnes.mapa_de_colunas(pf))
        assert round(tabela["pct"].sum()) == 100
        assert int(tabela["vinculos"].sum()) == len(pf)

    def test_ordem_estavel(self, pf):
        tabela = cnes.tabela_de_pejotizacao(pf, cnes.mapa_de_colunas(pf))
        posicoes = [cnes.ORDEM_DAS_FORMAS.index(f) for f in tabela["forma"]]
        assert posicoes == sorted(posicoes)

    def test_por_grupo(self, pf):
        tabela = cnes.tabela_de_pejotizacao(
            pf, cnes.mapa_de_colunas(pf), coluna_grupo="UF_ARQUIVO")
        assert set(tabela["grupo"]) == {"PE"}
        assert round(tabela["pct"].sum()) == 100

    def test_profissionais_distintos_por_forma(self, pf):
        """O profissional 'a' tem 020900 e 080501: duas vezes PJ, uma pessoa."""
        tabela = cnes.profissionais_por_forma(
            pf, cnes.mapa_de_colunas(pf)).set_index("forma")
        assert int(tabela.loc[cnes.FORMA_PJ, "profissionais"]) == 2

    def test_pessoa_com_dois_tipos_conta_nos_dois(self):
        misto = pd.DataFrame({
            "CBO": ["223505"] * 2, "CNS_PROF": ["x", "x"],
            "VINCULAC": ["010101", "020900"], "HORA_AMB": [40, 40]})
        tabela = cnes.profissionais_por_forma(
            misto, cnes.mapa_de_colunas(misto)).set_index("forma")
        assert int(tabela.loc[cnes.FORMA_PJ, "profissionais"]) == 1
        assert int(tabela.loc[cnes.FORMA_EMPREGATICIO, "profissionais"]) == 1

    def test_sem_coluna_de_vinculo(self, pf):
        sem = pf.drop(columns=["VINCULAC"])
        assert cnes.tabela_de_pejotizacao(sem, cnes.mapa_de_colunas(sem)).empty
