"""
Testes do processamento em lote e da comparação entre UFs.

Dados falsos e tmp_path. Nada toca a rede, nem dados/, nem publicado/.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

import cnes


# --------------------------------------------------------------------------
# Caminhos e lista de UFs
# --------------------------------------------------------------------------


class TestCaminhos:
    def test_parquet_de_enfermagem(self, tmp_path):
        caminho = cnes.caminho_parquet_enfermagem("ce", "2026-08", tmp_path)
        assert caminho.name == "pf_enfermagem_CE_2608.parquet"

    def test_parquet_completo(self, tmp_path):
        caminho = cnes.caminho_parquet_completo("PE", "2608", tmp_path)
        assert caminho.name == "pf_PE_2608.parquet"

    def test_os_dois_nao_colidem(self, tmp_path):
        assert (cnes.caminho_parquet_enfermagem("CE", "2608", tmp_path)
                != cnes.caminho_parquet_completo("CE", "2608", tmp_path))

    def test_as_27_ufs(self):
        assert len(cnes.UFS) == 27
        for uf in ("CE", "PE", "RN", "SP", "DF"):
            assert uf in cnes.UFS
        assert "EX" not in cnes.UFS


# --------------------------------------------------------------------------
# Intermediação
# --------------------------------------------------------------------------


@pytest.fixture
def pf_pe() -> pd.DataFrame:
    """10 vínculos: 5 intermediados (3 cooperados, 1 celetista, 1 temporário)."""
    return pd.DataFrame({
        "CNES": ["1", "1", "2", "2", "2", "3", "3", "4", "4", "5"],
        "CBO": ["223505", "322205"] * 5,
        "CNS_PROF": list("abcdefghij"),
        "CPF_CNPJ": (["11111111000101"] * 2 + ["22222222000102"] * 3
                     + ["33333333000103"] * 2 + ["44444444000104"] * 2
                     + ["12345678901"]),
        "PF_PJ": ["3"] * 9 + ["1"],
        "VINCULAC": ["010101", "080600", "080600", "080600", "080400",
                     "010500", "080200", "010101", "021000", "010101"],
        "NAT_JUR": ["1244", "2127", "2127", "2127", "2127",
                    "2062", "2062", "1244", "2062", "2062"],
        "CODUFMUN": ["260410"] * 5 + ["260900"] * 3 + ["260410"] * 2,
        "HORA_AMB": [40] * 10,
    })


class TestResumoDeIntermediacao:
    def test_conta_a_familia_08(self, pf_pe):
        resumo = cnes.resumo_de_intermediacao(pf_pe, cnes.mapa_de_colunas(pf_pe))
        assert resumo["vinculos"] == 10
        assert resumo["intermediados"] == 5
        assert resumo["pct_intermediado"] == 50.0

    def test_separa_celetista_e_cooperado(self, pf_pe):
        resumo = cnes.resumo_de_intermediacao(pf_pe, cnes.mapa_de_colunas(pf_pe))
        assert resumo["cod_080600"] == 3 and resumo["pct_080600"] == 30.0
        assert resumo["cod_080400"] == 1 and resumo["pct_080400"] == 10.0

    def test_codigos_destacados_configuraveis(self, pf_pe):
        resumo = cnes.resumo_de_intermediacao(
            pf_pe, cnes.mapa_de_colunas(pf_pe), codigos_destacados=("080200",))
        assert resumo["cod_080200"] == 1
        assert "cod_080400" not in resumo

    def test_sem_coluna_de_vinculo(self, pf_pe):
        sem = pf_pe.drop(columns=["VINCULAC"])
        resumo = cnes.resumo_de_intermediacao(sem, cnes.mapa_de_colunas(sem))
        assert resumo["vinculos"] == 10 and resumo["intermediados"] == 0

    def test_dataframe_vazio(self, pf_pe):
        vazio = pf_pe.iloc[0:0]
        resumo = cnes.resumo_de_intermediacao(vazio, cnes.mapa_de_colunas(vazio))
        assert resumo["vinculos"] == 0 and resumo["pct_intermediado"] == 0.0


class TestOndeOIntermediadoSeConcentra:
    def test_duas_perguntas_diferentes(self, pf_pe):
        tabela = cnes.onde_o_intermediado_se_concentra(
            pf_pe, cnes.mapa_de_colunas(pf_pe)).set_index("nat_jur")
        # SCP: 4 vínculos, todos intermediados
        assert int(tabela.loc["2127", "vinculos_total"]) == 4
        assert int(tabela.loc["2127", "intermediados"]) == 4
        assert tabela.loc["2127", "pct_na_natureza"] == 100.0
        assert tabela.loc["2127", "pct_do_intermediado"] == 80.0
        # 2062: 4 vínculos, 1 intermediado (o 080200)
        assert int(tabela.loc["2062", "vinculos_total"]) == 4
        assert tabela.loc["2062", "pct_na_natureza"] == 25.0
        assert tabela.loc["2062", "pct_do_intermediado"] == 20.0
        # 1244: 2 vínculos, nenhum intermediado
        assert int(tabela.loc["1244", "intermediados"]) == 0

    def test_ordenado_por_intermediados(self, pf_pe):
        tabela = cnes.onde_o_intermediado_se_concentra(
            pf_pe, cnes.mapa_de_colunas(pf_pe))
        assert list(tabela["intermediados"]) == sorted(
            tabela["intermediados"], reverse=True)

    def test_usa_a_tabela_oficial(self, pf_pe):
        import cnes_cnv
        oficial = cnes_cnv.le_cnv_de_texto(
            "   1\n  1 Sociedade em Conta de Participacao     2127\n")
        tabela = cnes.onde_o_intermediado_se_concentra(
            pf_pe, cnes.mapa_de_colunas(pf_pe), oficial).set_index("nat_jur")
        assert tabela.loc["2127", "rotulo"] == \
            "Sociedade em Conta de Participacao"

    def test_sem_coluna_devolve_vazio(self, pf_pe):
        sem = pf_pe.drop(columns=["NAT_JUR"])
        assert cnes.onde_o_intermediado_se_concentra(
            sem, cnes.mapa_de_colunas(sem)).empty


# --------------------------------------------------------------------------
# SCP
# --------------------------------------------------------------------------


@pytest.fixture
def receita_pe() -> pd.DataFrame:
    """4 estabelecimentos: 2 SCP (1 no CNES, 1 só na Receita) e 2 comuns."""
    return pd.DataFrame({
        "cnpj_completo": ["22222222000102", "99999999000199",
                          "11111111000101", "88888888000188"],
        "natureza_juridica": ["2127", "2127", "1244", "2127"],
        "natureza_juridica_descricao": ["Sociedade em Conta de Participação"] * 2
        + ["Município", "Sociedade em Conta de Participação"],
        "situacao_cadastral_descricao": ["ATIVA", "ATIVA", "ATIVA", "BAIXADA"],
        "uf": ["PE"] * 4,
        "municipio_descricao": ["CARUARU"] * 4,
    })


class TestScp:
    @pytest.fixture
    def ligado(self, pf_pe, receita_pe):
        mapa = cnes.mapa_de_colunas(pf_pe)
        pj = cnes.estabelecimentos_pj(pf_pe, mapa)
        return cnes.liga_com_receita(pj, receita_pe)

    def test_acha_os_cnpjs_scp_que_casaram(self, ligado):
        cnpjs = cnes.cnpjs_por_natureza(ligado, "2127")
        assert cnpjs == {"22222222000102"}

    def test_vinculos_dentro_das_scp(self, pf_pe, ligado):
        mapa = cnes.mapa_de_colunas(pf_pe)
        cnpjs = cnes.cnpjs_por_natureza(ligado, "2127")
        recorte = cnes.recorte_por_cnpj(pf_pe, mapa, cnpjs)
        assert len(recorte) == 3
        assert set(recorte["VINCULAC"]) == {"080600", "080400"}

    def test_tipo_de_vinculo_dentro_das_scp(self, pf_pe, ligado):
        mapa = cnes.mapa_de_colunas(pf_pe)
        recorte = cnes.recorte_por_cnpj(
            pf_pe, mapa, cnes.cnpjs_por_natureza(ligado, "2127"))
        distribuicao = cnes.distribuicao_de_vinculo(
            recorte, "VINCULAC").set_index("codigo")
        assert int(distribuicao.loc["080600", "vinculos"]) == 2
        assert int(distribuicao.loc["080400", "vinculos"]) == 1

    def test_scp_ativa_sem_vinculo_no_cnes(self, ligado):
        """99999999000199 é SCP ATIVA e não aparece no CNES."""
        assert cnes.scp_sem_vinculo_no_cnes(ligado, "2127") == 1

    def test_scp_baixada_nao_conta(self, ligado):
        """88888888000188 é SCP mas BAIXADA: fora da contagem de ativas."""
        assert cnes.scp_sem_vinculo_no_cnes(ligado, "2127", so_ativos=True) == 1
        assert cnes.scp_sem_vinculo_no_cnes(ligado, "2127", so_ativos=False) == 2

    def test_recorte_vazio_sem_cnpj(self, pf_pe):
        mapa = cnes.mapa_de_colunas(pf_pe)
        assert cnes.recorte_por_cnpj(pf_pe, mapa, set()).empty

    def test_nenhum_cnpj_individual_nos_resultados(self, pf_pe, ligado):
        """O recorte é interno; o que vai para a tela é contagem."""
        mapa = cnes.mapa_de_colunas(pf_pe)
        recorte = cnes.recorte_por_cnpj(
            pf_pe, mapa, cnes.cnpjs_por_natureza(ligado, "2127"))
        distribuicao = cnes.distribuicao_de_vinculo(recorte, "VINCULAC")
        texto = distribuicao.to_string()
        for cnpj in ("22222222000102", "11111111000101"):
            assert cnpj not in texto


# --------------------------------------------------------------------------
# Municípios
# --------------------------------------------------------------------------


class TestResumoDeMunicipios:
    @pytest.fixture
    def tabela_municipio(self):
        import cnes_cnv
        return cnes_cnv.le_cnv_de_texto(
            "   3\n"
            "  1 260410 CARUARU                       260410\n"
            "  2 260900 LIMOEIRO                      260900\n"
            "  3 240940 TIBAU                         240940\n")

    def test_acha_pelo_nome(self, pf_pe, tabela_municipio):
        resumo = cnes.resumo_de_municipios(
            pf_pe, cnes.mapa_de_colunas(pf_pe),
            ["Caruaru", "Limoeiro"], tabela_municipio).set_index("municipio")
        assert int(resumo.loc["Caruaru", "vinculos"]) == 7
        assert int(resumo.loc["Limoeiro", "vinculos"]) == 3

    def test_conta_profissionais_e_estabelecimentos(self, pf_pe, tabela_municipio):
        resumo = cnes.resumo_de_municipios(
            pf_pe, cnes.mapa_de_colunas(pf_pe),
            ["Caruaru"], tabela_municipio).set_index("municipio")
        assert int(resumo.loc["Caruaru", "profissionais"]) == 7
        # CNES 1, 2, 4 e 5 têm vínculo em Caruaru nesta fixture
        assert int(resumo.loc["Caruaru", "estabelecimentos"]) == 4

    def test_intermediados_por_municipio(self, pf_pe, tabela_municipio):
        resumo = cnes.resumo_de_municipios(
            pf_pe, cnes.mapa_de_colunas(pf_pe),
            ["Caruaru", "Limoeiro"], tabela_municipio).set_index("municipio")
        assert int(resumo.loc["Caruaru", "intermediados"]) == 4
        assert int(resumo.loc["Limoeiro", "intermediados"]) == 1

    def test_municipio_de_outra_uf_fica_em_zero(self, pf_pe, tabela_municipio):
        resumo = cnes.resumo_de_municipios(
            pf_pe, cnes.mapa_de_colunas(pf_pe),
            ["Tibau"], tabela_municipio).set_index("municipio")
        assert int(resumo.loc["Tibau", "vinculos"]) == 0
        assert resumo.loc["Tibau", "codigo_ibge"] == "240940"

    def test_nome_com_acento_e_caixa(self, pf_pe, tabela_municipio):
        resumo = cnes.resumo_de_municipios(
            pf_pe, cnes.mapa_de_colunas(pf_pe),
            ["caruarú", "LIMOEIRO"], tabela_municipio)
        assert int(resumo["vinculos"].sum()) == 10

    def test_nome_inexistente(self, pf_pe, tabela_municipio):
        resumo = cnes.resumo_de_municipios(
            pf_pe, cnes.mapa_de_colunas(pf_pe),
            ["Narnia"], tabela_municipio)
        assert resumo.iloc[0]["codigo_ibge"] == "(não achado)"
        assert int(resumo.iloc[0]["vinculos"]) == 0

    def test_sem_tabela_de_municipio(self, pf_pe):
        assert cnes.resumo_de_municipios(
            pf_pe, cnes.mapa_de_colunas(pf_pe), ["Caruaru"], None).empty

    def test_nao_expoe_identificador(self, pf_pe, tabela_municipio):
        resumo = cnes.resumo_de_municipios(
            pf_pe, cnes.mapa_de_colunas(pf_pe),
            ["Caruaru"], tabela_municipio)
        assert list(resumo.columns) == [
            "municipio", "codigo_ibge", "vinculos", "profissionais",
            "estabelecimentos", "intermediados", "pct_intermediado"]


# --------------------------------------------------------------------------
# Orquestrador: retomada e reaproveitamento
# --------------------------------------------------------------------------


@pytest.fixture
def processar(monkeypatch):
    """Importa processar_cnes.py como módulo, sem rede e sem .dbc."""
    import importlib.util
    from protecao import RAIZ_PROJETO

    caminho = RAIZ_PROJETO / "scripts" / "processar_cnes.py"
    spec = importlib.util.spec_from_file_location("processar_cnes", caminho)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)

    def nao_deve_baixar(*_a, **_k):
        raise AssertionError("não deveria ter ido ao FTP")

    def nao_deve_converter(*_a, **_k):
        raise AssertionError("não deveria ter convertido o .dbc")

    monkeypatch.setattr(modulo.cnes_ftp, "baixa", nao_deve_baixar)
    monkeypatch.setattr(modulo.cnes_dbc, "para_dataframe", nao_deve_converter)
    return modulo


@pytest.fixture
def pf_para_gravar(pf_pe) -> pd.DataFrame:
    return pf_pe


class TestRetomada:
    def test_pula_uf_com_parquet_de_enfermagem(self, processar, tmp_path, pf_pe):
        pytest.importorskip("pyarrow", reason="o parquet exige pyarrow")
        proc = tmp_path / "proc"
        proc.mkdir()
        destino = cnes.caminho_parquet_enfermagem("PE", "2608", proc)
        pf_pe.to_parquet(destino, index=False)

        resumo = processar.processa_uf(
            None, "PE", "2608", tmp_path / "brutos", proc,
            guardar_completo=False, apagar_brutos=False, refazer=False)
        assert "já existia" in resumo["situacao"]
        assert resumo["vinculos_enfermagem"] == len(pf_pe)

    def test_aproveita_o_parquet_completo(self, processar, tmp_path, pf_pe):
        """Evita reconverter o .dbc, que custa minutos por UF."""
        pytest.importorskip("pyarrow", reason="o parquet exige pyarrow")
        proc = tmp_path / "proc"
        proc.mkdir()
        pf_pe.to_parquet(
            cnes.caminho_parquet_completo("PE", "2608", proc), index=False)

        resumo = processar.processa_uf(
            None, "PE", "2608", tmp_path / "brutos", proc,
            guardar_completo=False, apagar_brutos=False, refazer=False)
        assert resumo["situacao"] == "ok"
        assert "pf_PE_2608.parquet" in resumo["origem"]
        # 8 de 10 são enfermagem na fixture (2 são médicos... na verdade 0)
        assert resumo["vinculos_enfermagem"] == len(
            cnes.filtra_enfermagem(pf_pe, "CBO"))
        assert cnes.caminho_parquet_enfermagem("PE", "2608", proc).is_file()

    def test_refazer_ignora_o_parquet_de_enfermagem(self, processar, tmp_path, pf_pe):
        pytest.importorskip("pyarrow", reason="o parquet exige pyarrow")
        proc = tmp_path / "proc"
        proc.mkdir()
        cnes.caminho_parquet_enfermagem("PE", "2608", proc).write_bytes(b"velho")
        pf_pe.to_parquet(
            cnes.caminho_parquet_completo("PE", "2608", proc), index=False)

        resumo = processar.processa_uf(
            None, "PE", "2608", tmp_path / "brutos", proc,
            guardar_completo=False, apagar_brutos=False, refazer=True)
        assert resumo["situacao"] == "ok"


class TestLinhaDeComando:
    def test_uf_desconhecida(self, processar):
        with pytest.raises(SystemExit):
            processar.main(["--competencia", "2026-08", "--ufs", "XX"])

    def test_competencia_invalida(self, processar):
        with pytest.raises(SystemExit):
            processar.main(["--competencia", "2026-13"])

    def test_sem_ufs_usa_as_27(self, processar, monkeypatch, tmp_path):
        """Sem --ufs, processa todas; aqui o FTP indisponível corta antes."""
        def ftp_fora(*_a, **_k):
            raise processar.cnes_ftp.FtpIndisponivel("teste")
        monkeypatch.setattr(processar.cnes_ftp, "conecta", ftp_fora)
        assert processar.main([
            "--competencia", "2026-08",
            "--brutos", str(tmp_path / "b"),
            "--processados", str(tmp_path / "p")]) == 2
