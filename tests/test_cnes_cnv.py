"""Testes do leitor de .cnv (tabelas de domínio do TabWin)."""

from __future__ import annotations

from pathlib import Path

import pytest

import cnes_cnv as cnv


def escreve_dbf(caminho: Path, registros, larguras=(6, 150),
                encoding: str = "latin-1") -> Path:
    """Escreve um .dbf de duas colunas de texto, como os do TAB_CNES.

    Mínimo, só para os testes: dois campos C, sem memo nem índice.
    """
    import struct

    nomes = ("CHAVE", "DS_REGRA")
    tamanho_cabecalho = 32 + 32 * len(nomes) + 1
    tamanho_registro = 1 + sum(larguras)

    cabecalho = bytearray(32)
    cabecalho[0] = 0x03
    cabecalho[1:4] = bytes((26, 1, 1))          # data qualquer
    struct.pack_into("<IHH", cabecalho, 4,
                     len(registros), tamanho_cabecalho, tamanho_registro)

    descritores = bytearray()
    for nome, largura in zip(nomes, larguras):
        campo = bytearray(32)
        bruto = nome.encode(encoding)[:11]
        campo[0:len(bruto)] = bruto
        campo[11] = ord("C")
        campo[16] = largura
        descritores += campo
    descritores += b"\x0D"

    corpo = bytearray()
    for codigo, descricao in registros:
        corpo += b" "
        for valor, largura in zip((codigo, descricao), larguras):
            corpo += valor.encode(encoding, errors="replace")[:largura].ljust(largura)
    corpo += b"\x1A"

    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(bytes(cabecalho + descritores + corpo))
    return caminho

# Trecho no formato real: contagem na 1ª linha, ordem + descrição + códigos.
# Estrutura do NATJUR.CNV real: a linha de GRUPO, com faixa, vem ANTES das
# linhas específicas. Se a faixa fosse expandida, o grupo tomaria o lugar do
# específico e 1244 viraria "Administracao Publica" em vez de "Municipio".
CNV_NATJUR = """N 5 4
       01  1. Administracao Publica                          1000-1999,
       35  2. Entidades Empresariais                         2000-2999,
   01  24  124-4 Municipio                                   1244
   35  40  206-2 Sociedade Empresaria Limitada                2062
   35  45  212-7 Sociedade em Conta de Participacao           2127
"""

CNV_VINCULO = """    5
  1 VINCULO CONTRATADO / CLT                   010101
  2 VINCULO CONTRATADO / ESTATUTARIO           010301
  3 AUTONOMO                                   021000
  4 SERVIDOR PUBLICO CEDIDO                    080400,080600
  5 INTERMEDIADO POR TERCEIROS                 080200
"""

CNV_CBO = """    6
  1 Enfermeiro                                 223505
  2 Enfermeiro da estrategia de saude da familia 223565
  3 Tecnico de enfermagem                      322205
  4 Auxiliar de enfermagem                     322230
  5 Instrumentador cirurgico                   322225
  6 Auxiliar de saude bucal                    322255
"""


# TP_ESTAB.CNV e NATJUR.CNV reais têm cabeçalho começando com "N".
CNV_TP_ESTAB = """N 3 2 L
        1  POSTO DE SAUDE                                      01
        2  CENTRO DE SAUDE/UNIDADE BASICA                      02
        3  HOSPITAL GERAL                                      05
"""

CNV_ESFERA = """5 2 L
      1  FEDERAL                                            01
      2  ESTADUAL                                           02
"""

# br_municip repete o código dentro da descrição e tem faixa de "ignorado"
CNV_MUNICIP = """5 6
      1   MUNICIPIO IGNORADO - CE                           230000,239999
      2  230440 FORTALEZA                                   230440
      3  231290 SOBRAL                                      231290
"""

# TPGESTAO usa código de LETRA, não de dígito
CNV_GESTAO = """5 1 L
      5  NAO INFORMADO                                       -Z
      1  DUPLA                                              D
      2  ESTADUAL                                           E
      4  SEM GESTAO                                         Z,S
"""


@pytest.fixture
def pasta_cnv(tmp_path: Path) -> Path:
    """Pasta com .cnv falsos, como o TAB_CNES descompactado."""
    pasta = tmp_path / "tabelas"
    pasta.mkdir()
    # nomes e caixa como no TAB_CNES de verdade
    (pasta / "NATJUR.CNV").write_text(CNV_NATJUR, encoding="latin-1")
    (pasta / "Vinculo.cnv").write_text(CNV_VINCULO, encoding="latin-1")
    (pasta / "TP_ESTAB.CNV").write_text(CNV_TP_ESTAB, encoding="latin-1")
    (pasta / "EsferAdm.CNV").write_text(CNV_ESFERA, encoding="latin-1")
    (pasta / "br_municip_completo.cnv").write_text(CNV_MUNICIP, encoding="latin-1")
    (pasta / "TPGESTAO.CNV").write_text(CNV_GESTAO, encoding="latin-1")
    (pasta / "leiame.txt").write_text("nada", encoding="latin-1")
    return pasta


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------


class TestParse:
    def test_le_o_cabecalho(self):
        tabela = cnv.le_cnv_de_texto(CNV_VINCULO)
        assert tabela.categorias_declaradas == 5

    def test_codigo_simples(self):
        tabela = cnv.le_cnv_de_texto(CNV_VINCULO)
        assert tabela.busca("010101") == "VINCULO CONTRATADO / CLT"
        assert tabela.busca("021000") == "AUTONOMO"

    def test_descricao_com_espacos_dentro(self):
        """O corte é por 2+ espaços, então a descrição não se parte."""
        tabela = cnv.le_cnv_de_texto(CNV_VINCULO)
        assert tabela.busca("080200") == "INTERMEDIADO POR TERCEIROS"

    def test_varios_codigos_separados_por_virgula(self):
        tabela = cnv.le_cnv_de_texto(CNV_VINCULO)
        assert tabela.busca("080400") == "SERVIDOR PUBLICO CEDIDO"
        assert tabela.busca("080600") == "SERVIDOR PUBLICO CEDIDO"

    def test_codigo_exato_ganha_da_faixa(self):
        """O bug que apareceu com o NATJUR real.

        1244, 2062 e 2127 estão dentro das faixas de grupo E têm linha
        própria. A linha própria tem de ganhar, mesmo vindo depois.
        """
        tabela = cnv.le_cnv_de_texto(CNV_NATJUR)
        assert tabela.busca("1244") == "124-4 Municipio"
        assert tabela.busca("2062") == "206-2 Sociedade Empresaria Limitada"
        assert tabela.busca("2127") == "212-7 Sociedade em Conta de Participacao"

    def test_faixa_atende_quem_nao_tem_linha_propria(self):
        tabela = cnv.le_cnv_de_texto(CNV_NATJUR)
        assert tabela.busca("1150") == "1. Administracao Publica"
        assert tabela.busca("2500") == "2. Entidades Empresariais"

    def test_faixa_nao_entra_no_dicionario(self):
        """Senão ela sobrescreve o código específico (ver teste acima)."""
        tabela = cnv.le_cnv_de_texto(CNV_NATJUR)
        assert "1150" not in tabela.rotulos
        assert len(tabela.faixas) == 2

    def test_coluna_de_hierarquia_sai_da_descricao(self):
        """"01  24  124-4 Municipio" -> descrição "124-4 Municipio"."""
        tabela = cnv.le_cnv_de_texto(CNV_NATJUR)
        assert tabela.busca("1244") == "124-4 Municipio"

    def test_cabecalho_com_n_na_frente(self):
        tabela = cnv.le_cnv_de_texto(CNV_NATJUR)
        assert tabela.categorias_declaradas == 5
        assert tabela.largura_do_codigo == 4

    def test_codigo_fora_de_tudo(self):
        tabela = cnv.le_cnv_de_texto(CNV_NATJUR)
        assert tabela.busca("9999") is None
        assert tabela.busca("") is None
        assert tabela.busca(None) is None

    def test_descricao_terminando_em_numero(self):
        """"SUS 1" não pode ter o "1" confundido com o código."""
        tabela = cnv.le_cnv_de_texto(
            "   1\n  1 ATENDE SUS 1                               05\n")
        assert tabela.busca("05") == "ATENDE SUS 1"

    def test_linha_sem_codigo_vai_para_nao_parseadas(self):
        tabela = cnv.le_cnv_de_texto("   1\nlinha torta sem nada\n")
        assert tabela.rotulos == {}
        assert len(tabela.nao_parseadas) == 1

    def test_linhas_vazias_sao_ignoradas(self):
        tabela = cnv.le_cnv_de_texto(
            "   1\n\n  1 ALGO                                      01\n\n")
        assert len(tabela) == 1
        assert tabela.nao_parseadas == []

    def test_sem_cabecalho_tambem_funciona(self):
        tabela = cnv.le_cnv_de_texto("  1 ALGO                        01\n")
        assert tabela.categorias_declaradas is None
        assert tabela.busca("01") == "ALGO"

    def test_le_de_arquivo_latin1(self, pasta_cnv):
        tabela = cnv.le_cnv(pasta_cnv / "NATJUR.CNV")
        assert tabela.nome == "NATJUR"
        assert tabela.busca("2127") is not None

    def test_acentos_latin1(self, tmp_path):
        caminho = tmp_path / "X.cnv"
        caminho.write_text(
            "   1\n  1 ADMINISTRAÇÃO PÚBLICA                 1000\n",
            encoding="latin-1")
        assert cnv.le_cnv(caminho).busca("1000") == "ADMINISTRAÇÃO PÚBLICA"


class TestFaixas:
    def test_faixa_grande_nao_e_expandida(self):
        soltos, faixas = cnv.expande_lista_de_codigos("000001-999999")
        assert soltos == []
        assert faixas == [("000001", "999999")]

    def test_faixa_grande_e_encontrada(self):
        tabela = cnv.le_cnv_de_texto(
            "   1\n  1 QUALQUER COISA                   000001-999999\n")
        assert tabela.rotulos == {}
        assert tabela.busca("230440") == "QUALQUER COISA"

    def test_nenhuma_faixa_e_expandida(self):
        exatos, faixas = cnv.expande_lista_de_codigos("0008-0010")
        assert exatos == []
        assert faixas == [("0008", "0010")]

    def test_mistura_de_faixa_e_exato(self):
        exatos, faixas = cnv.expande_lista_de_codigos("0001-0003,0099")
        assert exatos == ["0099"]
        assert faixas == [("0001", "0003")]

    def test_virgula_sobrando_no_fim(self):
        """O NATJUR real termina as listas com vírgula."""
        exatos, faixas = cnv.expande_lista_de_codigos("1000-1999,")
        assert exatos == [] and faixas == [("1000", "1999")]

    def test_comparacao_numerica_na_faixa(self):
        """"0999" < "1000" tem de valer como número, não como texto."""
        tabela = cnv.le_cnv_de_texto(
            "   1\n  1 FAIXA GRANDE                     000100-200000\n")
        assert tabela.busca("000999") == "FAIXA GRANDE"
        assert tabela.busca("300000") is None


class TestBuscaTolerante:
    def test_zero_a_esquerda_perdido_no_dbf(self):
        tabela = cnv.le_cnv_de_texto(
            "   1\n  1 ALGUMA COISA                     010101\n")
        assert tabela.busca("10101") == "ALGUMA COISA"

    def test_espacos_em_volta(self):
        tabela = cnv.le_cnv_de_texto(
            "   1\n  1 ALGUMA COISA                     010101\n")
        assert tabela.busca("  010101  ") == "ALGUMA COISA"


# --------------------------------------------------------------------------
# Descoberta dos arquivos
# --------------------------------------------------------------------------


class TestDescoberta:
    def test_lista_so_cnv_e_dbf(self, pasta_cnv):
        nomes = [c.name for c in cnv.arquivos_de_dominio(pasta_cnv)]
        assert "leiame.txt" not in nomes
        assert len(nomes) == 6

    def test_acha_por_papel(self, pasta_cnv):
        assert cnv.acha_cnv(pasta_cnv, "natureza_juridica").name == "NATJUR.CNV"
        assert cnv.acha_cnv(pasta_cnv, "vinculo").name == "Vinculo.cnv"
        assert cnv.acha_cnv(pasta_cnv, "tipo_unidade").name == "TP_ESTAB.CNV"
        assert cnv.acha_cnv(pasta_cnv, "esfera").name == "EsferAdm.CNV"
        assert cnv.acha_cnv(pasta_cnv, "municipio").name == \
            "br_municip_completo.cnv"
        assert cnv.acha_cnv(pasta_cnv, "gestao").name == "TPGESTAO.CNV"

    def test_papel_sem_arquivo(self, pasta_cnv):
        """CBO vem em .dbf, que esta fixture não tem."""
        assert cnv.acha_cnv(pasta_cnv, "cbo") is None

    @pytest.mark.parametrize("nome", [
        "natjur.cnv", "NATJUR.CNV", "NatJur.Cnv", "NATJUR.cnv"])
    def test_caixa_do_nome_nao_importa(self, tmp_path, nome):
        """A caixa no pacote real é bem misturada."""
        pasta = tmp_path / "t"
        pasta.mkdir()
        (pasta / nome).write_text(CNV_NATJUR, encoding="latin-1")
        assert cnv.acha_cnv(pasta, "natureza_juridica") is not None

    def test_ordem_de_preferencia(self, tmp_path):
        """VINCULO.dbf ganha de Vinculo.cnv: o .cnv só tem 3 categorias."""
        pasta = tmp_path / "t"
        pasta.mkdir()
        (pasta / "Vinculo.cnv").write_text(CNV_VINCULO, encoding="latin-1")
        escreve_dbf(pasta / "VINCULO.dbf",
                    [("010101", "01 VINCULO EMPREGATICIO / 01 ESTATUTARIO")])
        assert cnv.acha_cnv(pasta, "vinculo").name == "VINCULO.dbf"
        assert cnv.fontes_do_papel(pasta, "vinculo")[1].name == "Vinculo.cnv"

    def test_papel_desconhecido_erra(self, pasta_cnv):
        with pytest.raises(KeyError):
            cnv.acha_cnv(pasta_cnv, "papel_inexistente")

    def test_pasta_inexistente(self, tmp_path):
        assert cnv.arquivos_de_dominio(tmp_path / "nao_existe") == []
        assert cnv.acha_cnv(tmp_path / "nao_existe", "cbo") is None

    def test_carrega_todas(self, pasta_cnv):
        tabelas = cnv.carrega_tabelas(pasta_cnv)
        assert set(tabelas) == set(cnv.CANDIDATOS_CNV)
        assert tabelas["natureza_juridica"] is not None
        assert tabelas["cbo"] is None

    def test_os_cnv_de_cbo_antiga_nao_entram(self, tmp_path):
        """CBO_94/TECNICOS/MEDICOS são CBO 1994, de 5 dígitos.

        Usá-los para a CBO 2002 do PF traduziria errado.
        """
        pasta = tmp_path / "t"
        pasta.mkdir()
        for nome in cnv.CNV_DE_CBO_ANTIGA:
            (pasta / nome).write_text(
                "   1\n  1 ACUPUNTURISTA                 07915\n",
                encoding="latin-1")
        assert cnv.acha_cnv(pasta, "cbo") is None
        assert cnv.carrega_tabelas(pasta)["cbo"] is None


# --------------------------------------------------------------------------
# Origem do rótulo
# --------------------------------------------------------------------------


class TestOrigemDoRotulo:
    def test_oficial_quando_a_tabela_responde(self, pasta_cnv):
        tabela = cnv.le_cnv(pasta_cnv / "Vinculo.cnv")
        rotulo, origem = cnv.rotulo_com_origem("010101", tabela)
        assert rotulo == "VINCULO CONTRATADO / CLT"
        assert origem == cnv.ORIGEM_OFICIAL

    def test_palpite_e_marcado_como_palpite(self):
        rotulo, origem = cnv.rotulo_com_origem(
            "999999", None, {"999999": "chute meu"})
        assert rotulo == "chute meu"
        assert origem == cnv.ORIGEM_PALPITE

    def test_oficial_tem_prioridade_sobre_palpite(self, pasta_cnv):
        tabela = cnv.le_cnv(pasta_cnv / "Vinculo.cnv")
        rotulo, origem = cnv.rotulo_com_origem(
            "010101", tabela, {"010101": "chute meu"})
        assert rotulo == "VINCULO CONTRATADO / CLT"
        assert origem == cnv.ORIGEM_OFICIAL

    def test_sem_nada_diz_que_nao_sabe(self):
        rotulo, origem = cnv.rotulo_com_origem("010101", None, None)
        assert rotulo == "(sem rótulo na tabela)"
        assert origem == "—"

    def test_a_origem_nunca_fica_implicita(self):
        """Palpite e oficial têm de ser distinguíveis sempre."""
        assert cnv.ORIGEM_OFICIAL != cnv.ORIGEM_PALPITE
        assert "confira" in cnv.ORIGEM_PALPITE


# --------------------------------------------------------------------------
# Tabelas de domínio em .dbf
# --------------------------------------------------------------------------
# As tabelas que mais importam vêm em .dbf no TAB_CNES: CBO.dbf / CBO_02.dbf
# (CBO 2002, 6 dígitos) e VINCULO.dbf (hierarquia do VINCULAC).


class TestLeDbfDominio:
    @pytest.fixture
    def dbf_vinculo(self, tmp_path: Path) -> Path:
        return escreve_dbf(tmp_path / "VINCULO.dbf", [
            ("010000", "01 VINCULO EMPREGATICIO / 00 SEM TIPO / 00 SEM SUBTIPO"),
            ("010101", "01 VINCULO EMPREGATICIO / 01 ESTATUTARIO / 01 SERVIDOR PROPRIO"),
            ("080400", "08 INTERMEDIADO / 04 CELETISTA / 00 NAO SE APLICA"),
            ("080600", "08 INTERMEDIADO / 06 COOPERADO / 00 NAO SE APLICA"),
        ])

    def test_le_codigos_e_rotulos(self, dbf_vinculo):
        tabela = cnv.le_dbf_dominio(dbf_vinculo)
        assert len(tabela) == 4
        assert tabela.busca("080600") == \
            "08 INTERMEDIADO / 06 COOPERADO / 00 NAO SE APLICA"

    def test_nome_da_tabela(self, dbf_vinculo):
        assert cnv.le_dbf_dominio(dbf_vinculo).nome == "VINCULO"

    def test_acentos_latin1(self, tmp_path):
        caminho = escreve_dbf(tmp_path / "X.dbf",
                              [("322205", "Técnico de enfermagem")])
        assert cnv.le_dbf_dominio(caminho).busca("322205") == \
            "Técnico de enfermagem"

    def test_codigo_alfanumerico(self, tmp_path):
        """A CBO 2002 do pacote tem 30 códigos como 2235C1 e 3222E1."""
        caminho = escreve_dbf(tmp_path / "CBO_02.dbf",
                              [("2235C1", "Enfermeiro saude da familia")])
        assert cnv.le_dbf_dominio(caminho).busca("2235C1") == \
            "Enfermeiro saude da familia"

    def test_le_tabela_escolhe_pela_extensao(self, dbf_vinculo, pasta_cnv):
        assert len(cnv.le_tabela(dbf_vinculo)) == 4
        assert len(cnv.le_tabela(pasta_cnv / "EsferAdm.CNV")) == 2

    def test_arquivo_vazio_nao_quebra(self, tmp_path):
        caminho = tmp_path / "vazio.dbf"
        caminho.write_bytes(b"")
        tabela = cnv.le_dbf_dominio(caminho)
        assert len(tabela) == 0 and tabela.nao_parseadas


class TestFusaoDeFontes:
    def test_primeira_fonte_ganha_e_a_segunda_completa(self, tmp_path):
        """CBO_02.dbf tem acento; CBO.dbf tem mais códigos."""
        pasta = tmp_path / "t"
        escreve_dbf(pasta / "CBO_02.dbf", [
            ("322205", "Técnico de enfermagem"),
            ("223505", "Enfermeiro")])
        escreve_dbf(pasta / "CBO.dbf", [
            ("322205", "Tecnico de enfermagem"),     # sem acento: perde
            ("223505", "Enfermeiro"),
            ("322255", "Tecnico em agente comunitario de saude")])  # só aqui
        tabela = cnv.carrega_tabelas(pasta)["cbo"]
        assert tabela.busca("322205") == "Técnico de enfermagem"
        assert tabela.busca("322255") == "Tecnico em agente comunitario de saude"
        assert tabela.fontes == ["CBO_02.dbf", "CBO.dbf"]

    def test_fontes_ficam_registradas(self, tmp_path):
        pasta = tmp_path / "t"
        escreve_dbf(pasta / "CBO.dbf", [("223505", "Enfermeiro")])
        assert cnv.carrega_tabelas(pasta)["cbo"].fontes == ["CBO.dbf"]

    def test_funde_lista_vazia(self):
        assert len(cnv.funde([], nome="X")) == 0


class TestCodigoDeLetra:
    """TPGESTAO.CNV usa D, E, M, "Z,S" e "-Z" como código."""

    def test_letra_e_aceita(self, pasta_cnv):
        tabela = cnv.le_cnv(pasta_cnv / "TPGESTAO.CNV")
        assert tabela.busca("D") == "DUPLA"
        assert tabela.busca("E") == "ESTADUAL"

    def test_lista_de_letras(self, pasta_cnv):
        tabela = cnv.le_cnv(pasta_cnv / "TPGESTAO.CNV")
        assert tabela.busca("Z") == "SEM GESTAO"
        assert tabela.busca("S") == "SEM GESTAO"

    def test_linha_torta_continua_rejeitada(self):
        """Aceitar letra não pode fazer "nada" virar código."""
        tabela = cnv.le_cnv_de_texto("   1\nlinha torta sem nada\n")
        assert tabela.rotulos == {}
        assert len(tabela.nao_parseadas) == 1


class TestMunicipio:
    def test_codigo_repetido_sai_da_descricao(self, pasta_cnv):
        tabela = cnv.le_cnv(pasta_cnv / "br_municip_completo.cnv")
        assert tabela.busca("230440") == "FORTALEZA"
        assert tabela.busca("231290") == "SOBRAL"

    def test_faixa_de_ignorado_nao_atropela(self, pasta_cnv):
        """"MUNICIPIO IGNORADO - CE" cobre 230000-239999."""
        tabela = cnv.le_cnv(pasta_cnv / "br_municip_completo.cnv")
        assert tabela.busca("230440") == "FORTALEZA"
        assert tabela.busca("239999") == "MUNICIPIO IGNORADO - CE"

    def test_codigo_ibge_de_6_digitos(self, pasta_cnv):
        tabela = cnv.le_cnv(pasta_cnv / "br_municip_completo.cnv")
        assert tabela.largura_do_codigo == 6


class TestFaixaNumericaNaoCasaComLetra:
    """Bug real: a faixa 000001-009999 da tabela de municípios "cobria" M/E/D.

    A comparação textual dizia que "000001" <= "00000M" <= "009999", e o
    diagnóstico de cobertura apontou a tabela de municípios como capaz de
    decodificar a coluna ESFERA_A.
    """

    @pytest.fixture
    def tabela(self):
        return cnv.le_cnv_de_texto(
            "   2\n  1 IGNORADO OU EXTERIOR        000001-009999\n"
            "  2 FORTALEZA                    230440\n")

    @pytest.mark.parametrize("letra", ["M", "E", "D", "Z", "ZZZ", "A1"])
    def test_letra_nao_casa_com_faixa_numerica(self, tabela, letra):
        assert tabela.busca(letra) is None, letra

    def test_numero_na_faixa_casa(self, tabela):
        assert tabela.busca("005000") == "IGNORADO OU EXTERIOR"
        assert tabela.busca("000001") == "IGNORADO OU EXTERIOR"
        assert tabela.busca("009999") == "IGNORADO OU EXTERIOR"

    def test_numero_fora_da_faixa_nao_casa(self, tabela):
        assert tabela.busca("010000") is None

    def test_codigo_exato_continua_funcionando(self, tabela):
        assert tabela.busca("230440") == "FORTALEZA"

    def test_faixa_alfanumerica_ainda_compara_como_texto(self):
        tabela = cnv.le_cnv_de_texto("   1\n  1 QUALQUER        A1-A9\n")
        assert tabela.busca("A5") == "QUALQUER"
        assert tabela.busca("B5") is None


class TestListaDeCodigosQuebrada:
    """O br_municip real tem espaços DENTRO da lista de códigos.

        5657  000000 IGNORADO OU EXTERIOR   000000,      ,000001-009999,999999

    Sem juntar os pedaços, "000000," ficava preso no fim da descrição.
    """

    @pytest.fixture
    def tabela(self):
        return cnv.le_cnv_de_texto(
            "5657 6\n"
            "   5657  000000 IGNORADO OU EXTERIOR                        "
            "000000,      ,000001-009999,999999\n")

    def test_descricao_sai_limpa(self, tabela):
        assert tabela.busca("000000") == "IGNORADO OU EXTERIOR"
        assert "," not in tabela.busca("000000")

    def test_todos_os_pedacos_da_lista_entram(self, tabela):
        assert tabela.busca("999999") == "IGNORADO OU EXTERIOR"
        assert tabela.busca("005000") == "IGNORADO OU EXTERIOR"

    def test_nada_fica_sem_parsear(self, tabela):
        assert tabela.nao_parseadas == []

    def test_linha_normal_nao_e_afetada(self):
        tabela = cnv.le_cnv_de_texto(
            "   1\n  2  230440 FORTALEZA                       230440\n")
        assert tabela.busca("230440") == "FORTALEZA"
