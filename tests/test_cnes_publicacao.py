"""
Testes da publicação do CNES.

O teste que importa é o de fuga: nenhum arquivo em publicado/cnes_* pode
conter CNS, CPF, nome, registro de conselho ou CNPJ individual. Tudo em
tmp_path — a proteção de publicado/ e dados/ do projeto continua valendo.
"""

from __future__ import annotations

import json
import re

import pandas as pd
import pytest

import cnes
import cnes_agregados as agg
import cnes_cnv
import cnes_publicacao as pub

@pytest.fixture
def municipios():
    tabela = cnes_cnv.le_cnv_de_texto(
        "   3\n  1 CARUARU                        260410\n"
        "  2 LIMOEIRO                       260900\n"
        "  3 FORTALEZA                      230440\n")
    return agg.tabela_de_municipios(tabela)


@pytest.fixture
def pf_com_dado_pessoal():
    """PF falso, mas com a forma dos campos sensíveis reais."""
    return pd.DataFrame({
        "CNES": ["7654321", "7654321", "1234567", "1234567", "1234567",
                 "9999999", "9999999", "8888888"],
        "CBO": ["223505", "322205", "322230", "223505", "322205",
                "322230", "223505", "322205"],
        "CNS_PROF": ["700000000000001", "700000000000002", "700000000000003",
                     "700000000000001", "700000000000004", "700000000000005",
                     "700000000000006", "700000000000003"],
        "NOMEPROF": ["MARIA DA SILVA", "JOAO SOUZA", "ANA LIMA",
                     "MARIA DA SILVA", "PEDRO ALVES", "RITA COSTA",
                     "CARLOS DIAS", "ANA LIMA"],
        "CPF_CNPJ": ["11222333000144"] * 5 + ["55666777000188"] * 3,
        "CNPJ_MAN": ["99888777000166"] * 8,
        "PF_PJ": ["3"] * 8,
        "VINCULAC": ["080600", "010101", "080400", "010101", "080600",
                     "010500", "021000", "010101"],
        "NAT_JUR": ["2127"] * 5 + ["1244"] * 3,
        "CODUFMUN": ["260410"] * 5 + ["230440"] * 3,
        "HORA_AMB": [40, 30, 20, 40, 44, 40, 12, 40],
    })


@pytest.fixture
def receita():
    return pd.DataFrame({
        "cnpj_completo": ["11222333000144", "44555666000177"],
        "natureza_juridica": ["2127", "2127"],
        "natureza_juridica_descricao": ["SCP", "SCP"],
        "situacao_cadastral_descricao": ["ATIVA", "ATIVA"],
        "uf": ["PE", "PE"]})


@pytest.fixture
def publicado(tmp_path, pf_com_dado_pessoal, municipios, receita):
    # só a escrita precisa de parquet; confere_publicavel roda sem
    pytest.importorskip("pyarrow", reason="escrever parquet exige pyarrow")
    acumulador = agg.Acumulador()
    mapa = cnes.mapa_de_colunas(pf_com_dado_pessoal)
    acumulador.junta_uf("PE", pf_com_dado_pessoal, mapa, municipios, {},
                        receita, "2127")
    pasta = pub.escreve_publicacao(acumulador, "2026-08", tmp_path / "publicado")
    return pasta


# --------------------------------------------------------------------------
# Fuga
# --------------------------------------------------------------------------


class TestNadaDeIdentificadorEmPublicado:
    def test_nenhum_arquivo_tem_cns_nome_ou_cnpj(self, publicado,
                                                 pf_com_dado_pessoal):
        proibidos = (set(pf_com_dado_pessoal["CNS_PROF"])
                     | set(pf_com_dado_pessoal["NOMEPROF"])
                     | set(pf_com_dado_pessoal["CPF_CNPJ"])
                     | set(pf_com_dado_pessoal["CNPJ_MAN"])
                     | set(pf_com_dado_pessoal["CNES"]))
        for arquivo in publicado.iterdir():
            bruto = arquivo.read_bytes().decode("latin-1")
            for valor in proibidos:
                assert valor not in bruto, f"{arquivo.name}: {valor}"

    def test_nenhum_numero_longo_nos_parquets(self, publicado):
        """11, 14 ou 15 dígitos seguidos: CPF, CNPJ ou CNS."""
        for arquivo in sorted(publicado.glob("*.parquet")):
            tabela = pd.read_parquet(arquivo)
            for coluna in tabela.columns:
                if pd.api.types.is_numeric_dtype(tabela[coluna]):
                    continue
                for valor in tabela[coluna].astype(str):
                    assert not pub.PADRAO_IDENTIFICADOR.search(valor), (
                        f"{arquivo.name}.{coluna}: {valor}")

    def test_nenhum_identificador_nos_json(self, publicado):
        for arquivo in sorted(publicado.glob("*.json")):
            texto = arquivo.read_text(encoding="utf-8")
            assert not pub.PADRAO_IDENTIFICADOR.search(texto), arquivo.name

    def test_nenhuma_coluna_proibida(self, publicado):
        for arquivo in sorted(publicado.glob("*.parquet")):
            tabela = pd.read_parquet(arquivo)
            cruas = {c.strip().lower() for c in tabela.columns}
            assert not (cruas & pub.COLUNAS_PROIBIDAS), arquivo.name


class TestConferePublicavel:
    def test_recusa_coluna_proibida(self):
        tabela = pd.DataFrame({"uf": ["PE"], "cns": ["700000000000001"]})
        with pytest.raises(pub.VazamentoNaPublicacao, match="coluna proibida"):
            pub.confere_publicavel("teste", tabela)

    @pytest.mark.parametrize("valor", [
        "11222333000144", "70000000000000", "700000000000001",
        "12345678901"])
    def test_recusa_valor_que_parece_identificador(self, valor):
        tabela = pd.DataFrame({"uf": ["PE"], "qualquer": [valor]})
        with pytest.raises(pub.VazamentoNaPublicacao, match="identificador"):
            pub.confere_publicavel("teste", tabela)

    @pytest.mark.parametrize("valor", [
        "260410", "080600", "2127", "<5", "até 60h", "130260, 132603"])
    def test_aceita_o_que_e_agregado(self, valor):
        """Código IBGE, de vínculo e de natureza têm 6 dígitos ou menos."""
        pub.confere_publicavel("teste", pd.DataFrame({"x": [valor]}))

    def test_nao_olha_coluna_numerica(self):
        """Uma contagem grande não é identificador."""
        pub.confere_publicavel(
            "teste", pd.DataFrame({"vinculos": [11222333000144]}))

    @pytest.fixture
    def acumulador(self, pf_com_dado_pessoal, municipios):
        junto = agg.Acumulador()
        junto.junta_uf("PE", pf_com_dado_pessoal,
                       cnes.mapa_de_colunas(pf_com_dado_pessoal),
                       municipios, {})
        return junto

    @staticmethod
    def _sem_parquet():
        """Só para os testes que chegam a escrever de verdade.

        Os de recusa estouram na conferência, antes de qualquer
        `to_parquet`, então rodam sem pyarrow — e são justamente os que
        guardam o bug da ordem.
        """
        return pytest.importorskip(
            "pyarrow", reason="escrever parquet exige pyarrow")

    def test_tabela_normal_com_coluna_suspeita(self, tmp_path, acumulador,
                                               monkeypatch):
        """O caso realista: o esquema está certo e vazou uma coluna a mais."""
        vazada = acumulador.tabela_ufs().assign(cns="700000000000001")
        monkeypatch.setattr(acumulador, "tabela_ufs", lambda: vazada)
        raiz = tmp_path / "publicado"
        with pytest.raises(pub.VazamentoNaPublicacao, match="coluna proibida"):
            pub.escreve_publicacao(acumulador, "2026-08", raiz)
        assert not pub.pasta_publicacao("2026-08", raiz).exists()

    def test_tabela_normal_com_valor_suspeito(self, tmp_path, acumulador,
                                              monkeypatch):
        """Coluna de nome inocente, valor que é identificador."""
        vazada = acumulador.tabela_ufs().assign(
            observacao="ref 700000000000001")
        monkeypatch.setattr(acumulador, "tabela_ufs", lambda: vazada)
        raiz = tmp_path / "publicado"
        with pytest.raises(pub.VazamentoNaPublicacao, match="identificador"):
            pub.escreve_publicacao(acumulador, "2026-08", raiz)
        assert not pub.pasta_publicacao("2026-08", raiz).exists()

    def test_esquema_quebrado_nao_da_keyerror(self, tmp_path, acumulador,
                                              monkeypatch):
        """Era aqui que estourava KeyError: 'vinculos'.

        A tabela de UFs sem as colunas de contagem fazia o total nacional,
        calculado antes da conferência, quebrar num KeyError genérico em vez
        de recusar a publicação.
        """
        monkeypatch.setattr(
            acumulador, "tabela_ufs",
            lambda: pd.DataFrame({"uf": ["PE"], "cns": ["700000000000001"]}))
        raiz = tmp_path / "publicado"
        with pytest.raises(pub.EsquemaInesperado, match="vinculos"):
            pub.escreve_publicacao(acumulador, "2026-08", raiz)
        assert not pub.pasta_publicacao("2026-08", raiz).exists()

    def test_esquema_quebrado_e_recusa_de_publicacao(self, tmp_path,
                                                     acumulador, monkeypatch):
        """Quem chama trata uma exceção só, então a de esquema é subclasse."""
        monkeypatch.setattr(acumulador, "tabela_ufs",
                            lambda: pd.DataFrame({"uf": ["PE"]}))
        with pytest.raises(pub.VazamentoNaPublicacao):
            pub.escreve_publicacao(acumulador, "2026-08",
                                   tmp_path / "publicado")

    @pytest.mark.parametrize("arquivo,metodo", [
        (pub.ARQUIVO_MUNICIPIOS, "tabela_municipios"),
        (pub.ARQUIVO_NATUREZA, "tabela_natureza"),
        (pub.ARQUIVO_RECEITA, "tabela_ligacao"),
    ])
    def test_esquema_conferido_em_todas_as_tabelas(self, tmp_path, acumulador,
                                                   monkeypatch, arquivo,
                                                   metodo):
        monkeypatch.setattr(acumulador, metodo,
                            lambda: pd.DataFrame({"uf": ["PE"]}))
        with pytest.raises(pub.EsquemaInesperado, match=arquivo):
            pub.escreve_publicacao(acumulador, "2026-08",
                                   tmp_path / "publicado")

    def test_publicacao_boa_sobrevive_a_recusa(self, tmp_path, acumulador,
                                               monkeypatch):
        """Recusar não pode destruir a publicação que já estava lá."""
        self._sem_parquet()
        raiz = tmp_path / "publicado"
        pasta = pub.escreve_publicacao(acumulador, "2026-08", raiz)
        antes = {p.name: p.stat().st_size for p in pasta.iterdir()}

        monkeypatch.setattr(
            acumulador, "tabela_ufs",
            lambda: acumulador.tabela_municipios().assign(
                cns="700000000000001"))
        with pytest.raises(pub.VazamentoNaPublicacao):
            pub.escreve_publicacao(acumulador, "2026-08", raiz)
        assert {p.name: p.stat().st_size for p in pasta.iterdir()} == antes

    def test_nao_deixa_pasta_provisoria(self, tmp_path, acumulador):
        self._sem_parquet()
        raiz = tmp_path / "publicado"
        pub.escreve_publicacao(acumulador, "2026-08", raiz)
        pub.escreve_publicacao(acumulador, "2026-08", raiz)
        assert sorted(p.name for p in raiz.iterdir()) == ["cnes_2026-08"]


class TestConfereEsquema:
    def test_coluna_faltando(self):
        with pytest.raises(pub.EsquemaInesperado, match="vinculos"):
            pub.confere_esquema(pub.ARQUIVO_UFS, pd.DataFrame({"uf": ["PE"]}))

    def test_coluna_a_mais_passa(self):
        """Coluna extra inocente é permitida; a proibida cai no outro teste."""
        pub.confere_esquema(
            pub.ARQUIVO_UFS,
            pd.DataFrame({"uf": ["PE"], "vinculos": [1], "profissionais": [1],
                          "estabelecimentos": [1], "extra": ["x"]}))

    def test_arquivo_desconhecido_nao_e_conferido(self):
        pub.confere_esquema("outro.parquet", pd.DataFrame({"x": [1]}))

    def test_todos_os_arquivos_de_parquet_tem_esquema(self):
        esperados = {pub.ARQUIVO_UFS, pub.ARQUIVO_UFS_RECORTES,
                     pub.ARQUIVO_MUNICIPIOS, pub.ARQUIVO_MUNICIPIOS_RECORTES,
                     pub.ARQUIVO_NATUREZA, pub.ARQUIVO_FORMA_CLASSE,
                     pub.ARQUIVO_RECEITA}
        assert set(pub.COLUNAS_ESPERADAS) == esperados


class TestConfereTexto:
    def test_recusa_identificador_no_json(self):
        with pytest.raises(pub.VazamentoNaPublicacao, match="identificador"):
            pub.confere_texto("nacional.json", '{"x": "700000000000001"}')

    def test_aceita_contagem(self):
        pub.confere_texto("nacional.json", '{"vinculos": 1818920}')

    def test_aceita_codigo_de_municipio(self):
        pub.confere_texto("dicionario.json", '{"canonico": "130260"}')


# --------------------------------------------------------------------------
# Conteúdo
# --------------------------------------------------------------------------


class TestConteudo:
    def test_grava_todos_os_arquivos(self, publicado):
        esperados = {pub.ARQUIVO_UFS, pub.ARQUIVO_UFS_RECORTES,
                     pub.ARQUIVO_MUNICIPIOS, pub.ARQUIVO_MUNICIPIOS_RECORTES,
                     pub.ARQUIVO_NATUREZA, pub.ARQUIVO_FORMA_CLASSE,
                     pub.ARQUIVO_RECEITA,
                     pub.ARQUIVO_NACIONAL, pub.ARQUIVO_DICIONARIO}
        assert {p.name for p in publicado.iterdir()} == esperados

    def test_le_de_volta(self, publicado, tmp_path):
        dados = pub.le_publicacao("2026-08", tmp_path / "publicado")
        assert int(dados["ufs"].iloc[0]["vinculos"]) == 8
        assert dados["nacional"]["profissionais_deduplicados"] == 6

    def test_recortes_de_uf_tem_a_linha_do_brasil(self, publicado, tmp_path):
        dados = pub.le_publicacao("2026-08", tmp_path / "publicado")
        assert "BR" in set(dados["ufs_recortes"]["uf"])

    def test_dicionario_explica_os_recortes(self, publicado, tmp_path):
        dados = pub.le_publicacao("2026-08", tmp_path / "publicado")
        recortes = dados["dicionario"]["recortes"]
        for nome in (agg.RECORTE_CLASSE, agg.RECORTE_FAMILIA,
                     agg.RECORTE_VINCULO_GRUPO, agg.RECORTE_JORNADA_CURTA,
                     agg.RECORTE_VINCULOS_CURTO, agg.RECORTE_FORMA):
            assert nome in recortes

    def test_dicionario_traz_as_ressalvas(self, publicado, tmp_path):
        dados = pub.le_publicacao("2026-08", tmp_path / "publicado")
        texto = " ".join(dados["dicionario"]["ressalvas"]).lower()
        assert "declaração do estabelecimento" in texto
        assert "80h" in texto
        assert "estabelecimento de saúde" in texto

    def test_dicionario_explica_a_supressao(self, publicado, tmp_path):
        dados = pub.le_publicacao("2026-08", tmp_path / "publicado")
        supressao = dados["dicionario"]["supressao"]
        assert supressao["marca"] == agg.MARCA_SUPRIMIDO
        assert "subtração" in supressao["regra"]

    def test_competencias_publicadas(self, publicado, tmp_path):
        assert pub.competencias_publicadas(tmp_path / "publicado") == ["2026-08"]

    def test_municipio_tem_recorte_grosso_e_uf_o_detalhado(self, publicado,
                                                           tmp_path):
        dados = pub.le_publicacao("2026-08", tmp_path / "publicado")
        no_municipio = set(dados["municipios_recortes"]["recorte"])
        na_uf = set(dados["ufs_recortes"]["recorte"])
        assert agg.RECORTE_VINCULO_GRUPO in no_municipio
        assert agg.RECORTE_FAMILIA not in no_municipio
        assert agg.RECORTE_FAMILIA in na_uf

    def test_fusoes_vao_para_o_dicionario(self, tmp_path, municipios,
                                          pf_com_dado_pessoal):
        pytest.importorskip("pyarrow", reason="escrever parquet exige pyarrow")
        acumulador = agg.Acumulador()
        acumulador.junta_uf("PE", pf_com_dado_pessoal,
                            cnes.mapa_de_colunas(pf_com_dado_pessoal),
                            municipios, {})
        fusoes = pd.DataFrame([{"uf": "AM", "municipio": "MANAUS",
                                "canonico": "130260",
                                "codigos_fundidos": "130260, 132603"}])
        pasta = pub.escreve_publicacao(
            acumulador, "2026-08", tmp_path / "publicado", fusoes)
        with (pasta / pub.ARQUIVO_DICIONARIO).open(encoding="utf-8") as fh:
            dicionario = json.load(fh)
        assert dicionario["municipios_fundidos"][0]["municipio"] == "MANAUS"


class TestFugaSemParquet:
    """O mesmo teste de fuga, com a escrita trocada por CSV.

    Existe porque este ambiente não tem pyarrow: sem isto, os testes de
    fuga ficariam todos pulados e eu estaria entregando uma rede de
    segurança que nunca rodou. O caminho exercitado é o mesmo
    (`escreve_publicacao`, `confere_publicavel`, os dois JSON); só o
    formato do arquivo muda.
    """

    @pytest.fixture
    def em_csv(self, tmp_path, pf_com_dado_pessoal, municipios, receita,
               monkeypatch):
        monkeypatch.setattr(
            pd.DataFrame, "to_parquet",
            lambda self, caminho, **k: self.to_csv(caminho, index=False))
        acumulador = agg.Acumulador()
        acumulador.junta_uf("PE", pf_com_dado_pessoal,
                            cnes.mapa_de_colunas(pf_com_dado_pessoal),
                            municipios, {}, receita, "2127")
        return pub.escreve_publicacao(acumulador, "2026-08",
                                      tmp_path / "publicado")

    def test_nenhum_identificador_em_arquivo_nenhum(self, em_csv,
                                                    pf_com_dado_pessoal):
        proibidos = (set(pf_com_dado_pessoal["CNS_PROF"])
                     | set(pf_com_dado_pessoal["NOMEPROF"])
                     | set(pf_com_dado_pessoal["CPF_CNPJ"])
                     | set(pf_com_dado_pessoal["CNPJ_MAN"])
                     | set(pf_com_dado_pessoal["CNES"]))
        arquivos = sorted(em_csv.iterdir())
        assert len(arquivos) == 9
        for arquivo in arquivos:
            texto = arquivo.read_text(encoding="utf-8")
            for valor in proibidos:
                assert valor not in texto, f"{arquivo.name}: {valor}"
            achado = pub.PADRAO_IDENTIFICADOR.search(texto)
            assert achado is None, f"{arquivo.name}: {achado.group()}"

    def test_os_numeros_agregados_sobrevivem(self, em_csv):
        ufs = pd.read_csv(em_csv / pub.ARQUIVO_UFS, dtype=str)
        assert int(ufs.iloc[0]["vinculos"]) == 8
        assert int(ufs.iloc[0]["profissionais"]) == 6
        with (em_csv / pub.ARQUIVO_NACIONAL).open(encoding="utf-8") as fh:
            nacional = json.load(fh)
        assert nacional["profissionais_deduplicados"] == 6

    def test_municipio_vem_suprimido(self, em_csv):
        recortes = pd.read_csv(em_csv / pub.ARQUIVO_MUNICIPIOS_RECORTES,
                               dtype=str)
        assert agg.MARCA_SUPRIMIDO in set(recortes["valor"])

    def test_scp_sem_vinculo_aparece(self, em_csv):
        receita = pd.read_csv(em_csv / pub.ARQUIVO_RECEITA, dtype=str)
        assert int(receita.iloc[0]["scp_ativas_receita"]) == 2
        assert int(receita.iloc[0]["scp_com_vinculo_cnes"]) == 1
        assert int(receita.iloc[0]["scp_ativas_sem_vinculo"]) == 1
