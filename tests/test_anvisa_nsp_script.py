"""
O script dos Núcleos de Segurança do Paciente (scripts/anvisa_nsp.py).

Roda sobre um CSV sintético — o arquivo da Anvisa fica fora do repositório.
O que os testes fixam é o contrato: a coluna "#UF", UF 99, a data em MM/DD,
CNES inválido e repetido, e a ausência de nome e CNPJ em toda a saída.
"""

from __future__ import annotations

from collections import Counter
import csv
import importlib.util
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
SCRIPT = RAIZ / "scripts" / "anvisa_nsp.py"

# O cabeçalho real do arquivo, com o "#" colado no UF.
CABECALHO = ["#UF", "MUNICIPIO", "NOME_FANTASIA", "NOME_RAZAO_SOCIAL",
             "NU_CNPJ", "CNES", "DT_CADASTRO_PJ", "CATEGORIA",
             "SUB_CATEGORIA", "NU_CNPJ_MANTENEDORA", "TP_CLASSIFICACAO"]

# Valores sintéticos que não podem vazar para tabela nenhuma.
NOME_FALSO = "HOSPITAL SINTETICO DE TESTE"
RAZAO_FALSA = "RAZAO SOCIAL SINTETICA LTDA"
CNPJ_FALSO = "12345678000199"
CNPJ_MANTENEDORA_FALSO = "98765432000111"


@pytest.fixture(scope="module")
def nsp():
    if not SCRIPT.is_file():
        pytest.skip("scripts/anvisa_nsp.py não está no repositório")
    if str(RAIZ) not in sys.path:
        sys.path.insert(0, str(RAIZ))
    spec = importlib.util.spec_from_file_location("anvisa_nsp", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def linha(uf="35", municipio="SAO PAULO", cnes="2077485",
          data="12/25/2019 14:30:00", categoria="Hospital",
          subcategoria="Hospital Geral", classificacao="Serviço de Saúde"):
    """Uma linha do arquivo, com os campos sensíveis sempre preenchidos.

    Eles vão preenchidos de propósito: o teste de vazamento só vale se
    houver o que vazar.
    """
    return [uf, municipio, NOME_FALSO, RAZAO_FALSA, CNPJ_FALSO, cnes, data,
            categoria, subcategoria, CNPJ_MANTENEDORA_FALSO, classificacao]


def escreve_csv(pasta: Path, linhas, nome="TA_NUCLEO_SEGURANCA.csv") -> Path:
    caminho = pasta / nome
    with caminho.open("w", newline="", encoding="cp1252") as fh:
        escritor = csv.writer(fh, delimiter=";")
        escritor.writerow(CABECALHO)
        escritor.writerows(linhas)
    return caminho


def roda(nsp, pasta: Path, linhas) -> dict:
    """Processa e devolve as saídas já lidas."""
    entrada = escreve_csv(pasta, linhas)
    saida = pasta / "agregados"
    contagens, resumo = nsp.processa_linhas(nsp.le_linhas(entrada))
    nsp.exporta(contagens, resumo, saida)
    saidas = {}
    for arquivo in sorted(saida.glob("*.csv")):
        with arquivo.open(encoding="utf-8-sig", newline="") as fh:
            saidas[arquivo.name] = list(csv.DictReader(fh, delimiter=";"))
    for arquivo in sorted(saida.glob("*.txt")):
        saidas[arquivo.name] = arquivo.read_text(encoding="utf-8")
    return saidas


# --------------------------------------------------------------------------
# A coluna "#UF"
# --------------------------------------------------------------------------


class TestCabecalho:
    def test_normaliza_o_jogo_da_velha(self, nsp):
        assert nsp.normaliza_cabecalho("#UF") == "UF"

    def test_normaliza_bom_e_aspas(self, nsp):
        assert nsp.normaliza_cabecalho('\ufeff"#UF"') == "UF"
        assert nsp.normaliza_cabecalho("  MUNICIPIO  ") == "MUNICIPIO"

    def test_le_o_arquivo_com_a_coluna_uf(self, nsp, tmp_path):
        """Sem normalizar, a coluna viria como "#UF" e o UF sairia vazio."""
        entrada = escreve_csv(tmp_path, [linha()])
        lidas = list(nsp.le_linhas(entrada))
        assert len(lidas) == 1
        assert lidas[0]["UF"] == "35"

    def test_cabecalho_sem_as_colunas_esperadas_para_o_script(self, nsp,
                                                              tmp_path):
        caminho = tmp_path / "errado.csv"
        caminho.write_text("A;B\n1;2\n", encoding="cp1252")
        with pytest.raises(SystemExit):
            list(nsp.le_linhas(caminho))


# --------------------------------------------------------------------------
# UF
# --------------------------------------------------------------------------


class TestUf:
    @pytest.mark.parametrize("valor,sigla", [
        ("35", "SP"), ("23", "CE"), ("53", "DF"), ("11", "RO"),
        ("SP", "SP"), ("ce", "CE"), (" 35 ", "SP"), (35, "SP"),
    ])
    def test_converte_codigo_e_sigla(self, nsp, valor, sigla):
        """O arquivo pode trazer qualquer um dos dois."""
        assert nsp.sigla_da_uf(valor) == sigla

    @pytest.mark.parametrize("valor", ["99", 99, "", None, "  ", "00", "XX"])
    def test_nao_informada(self, nsp, valor):
        """99 é o código de não informado e não está no mapa do IBGE."""
        assert nsp.sigla_da_uf(valor) == nsp.SEM_INFORMACAO

    def test_o_99_e_contado_no_resumo(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [
            linha(uf="35"), linha(uf="99"), linha(uf="99"),
        ])
        assert "UF não informada (99):   2" in saidas["nsp_resumo.txt"]

    def test_o_csv_por_uf_traz_sigla(self, nsp, tmp_path):
        """CNES distintos por UF; aqui cada linha tem um código próprio."""
        saidas = roda(nsp, tmp_path, [
            linha(uf="SP", cnes="2077485"), linha(uf="SP", cnes="3000001"),
            linha(uf="CE", cnes="4000002"), linha(uf="99", cnes="5000003"),
        ])
        por_uf = {l["uf"]: (l["cadastros"], l["estabelecimentos"])
                  for l in saidas["nsp_por_uf.csv"]}
        assert por_uf == {"SP": ("2", "2"), "CE": ("1", "1"),
                          nsp.SEM_INFORMACAO: ("1", "1")}

    def test_reusa_o_mapa_do_projeto(self, nsp):
        from cnpj_layout import UF_PARA_CODIGO_IBGE

        assert len(nsp.CODIGO_PARA_UF) == len(UF_PARA_CODIGO_IBGE) == 27
        fonte = SCRIPT.read_text(encoding="utf-8")
        assert "CODIGO_PARA_UF = {codigo: uf" in fonte, (
            "mapa de UF recriado em vez de invertido do projeto")


# --------------------------------------------------------------------------
# A data em MM/DD/YYYY
# --------------------------------------------------------------------------


class TestData:
    @pytest.mark.parametrize("valor,ano", [
        ("12/25/2019 14:30:00", "2019"),   # 25 de dezembro: MM/DD
        ("01/31/2020 00:00:00", "2020"),
        ("07/04/2021", "2021"),
        ("2022-03-15", "2022"),            # algumas extrações vêm assim
    ])
    def test_extrai_o_ano(self, nsp, valor, ano):
        assert nsp.ano_do_cadastro(valor) == ano

    @pytest.mark.parametrize("valor", ["", None, "   ", "sem data", "25/12"])
    def test_sem_ano(self, nsp, valor):
        assert nsp.ano_do_cadastro(valor) == ""

    def test_o_dia_25_nao_vira_mes(self, nsp):
        """Em MM/DD, "12/25" é 25 de dezembro — não mês 25.

        Só o ano é usado, então a troca não muda o resultado; o teste fixa
        isso para quem um dia quiser mês ou dia.
        """
        assert nsp.ano_do_cadastro("12/25/2019 14:30:00") == "2019"

    def test_nao_ha_tabela_por_ano(self, nsp, tmp_path):
        """Removida em 23/12: as datas vão de 2001 a 2026 e o NSP só é
        obrigatório desde a RDC 36/2013.

        Uma série por ano seria lida como criação de núcleos, quando a data
        é o cadastro da empresa na Anvisa.
        """
        saidas = roda(nsp, tmp_path, [linha(data="01/15/2019")])
        assert "nsp_por_ano_cadastro.csv" not in saidas

    def test_o_ano_ainda_e_lido_para_a_inspecao(self, nsp, tmp_path):
        """A faixa de anos continua no --inspecionar, só não vira tabela."""
        entrada = escreve_csv(tmp_path, [linha(data="01/15/2019"),
                                         linha(data="06/20/2026")])
        contagens, _ = nsp.processa_linhas(nsp.le_linhas(entrada))
        assert set(contagens["ano"]) == {"2019", "2026"}


# --------------------------------------------------------------------------
# CNES
# --------------------------------------------------------------------------


class TestCnes:
    @pytest.mark.parametrize("valor", ["2077485", " 2077485 ", "2077485.0",
                                       "0012345"])
    def test_valido(self, nsp, valor):
        assert nsp.cnes_valido(valor) == valor.strip().replace(".0", "")

    @pytest.mark.parametrize("valor", ["", None, "123", "12345678", "ABCDEFG",
                                       "207748X", "   "])
    def test_invalido(self, nsp, valor):
        """Sete dígitos ou nada: não completa com zero à esquerda."""
        assert nsp.cnes_valido(valor) == ""

    def test_nao_completa_com_zero(self, nsp):
        """"12345" não vira "0012345": inventaria um estabelecimento."""
        assert nsp.cnes_valido("12345") == ""

    def test_ausente_e_invalido_sao_contados_a_parte(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [
            linha(cnes="2077485"), linha(cnes=""), linha(cnes="123"),
        ])
        resumo = saidas["nsp_resumo.txt"]
        assert "CNES ausente:            1" in resumo
        assert "CNES inválido:           1" in resumo

    def test_conta_os_repetidos(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [
            linha(cnes="2077485"), linha(cnes="2077485"),
            linha(cnes="2077485"), linha(cnes="3000001"),
        ])
        resumo = saidas["nsp_resumo.txt"]
        assert "CNES distintos válidos:  2" in resumo
        assert "CNES repetidos:          1" in resumo

    def test_a_lista_de_cnes_e_distinta_e_ordenada(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [
            linha(cnes="3000001"), linha(cnes="2077485"),
            linha(cnes="2077485"), linha(cnes=""),
        ])
        codigos = saidas["nsp_cnes.txt"].split()
        assert codigos == ["2077485", "3000001"]

    def test_a_lista_de_cnes_nao_e_csv(self, nsp, tmp_path):
        """Vai para o cruzamento, não para tabela: um código por linha."""
        saidas = roda(nsp, tmp_path, [linha()])
        assert "nsp_cnes.txt" in saidas
        assert ";" not in saidas["nsp_cnes.txt"]


# --------------------------------------------------------------------------
# Nada de dado individual na saída
# --------------------------------------------------------------------------


class TestSaidaSemDadoPessoal:
    def test_nenhuma_saida_tem_nome_ou_cnpj(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha() for _ in range(5)])
        assert saidas, "o script não gerou saída nenhuma"
        for nome, conteudo in saidas.items():
            texto = (conteudo if isinstance(conteudo, str)
                     else " ".join(str(v) for r in conteudo
                                   for v in r.values()))
            for proibido in (NOME_FALSO, RAZAO_FALSA, CNPJ_FALSO,
                             CNPJ_MANTENEDORA_FALSO):
                assert proibido not in texto, f"{nome}: vazou {proibido!r}"

    def test_nenhuma_coluna_de_saida_e_identificadora(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha()])
        proibidas = ("nome", "razao", "cnpj", "fantasia", "mantenedora")
        for nome, conteudo in saidas.items():
            if not isinstance(conteudo, list) or not conteudo:
                continue
            for coluna in conteudo[0]:
                for proibida in proibidas:
                    assert proibida not in coluna.lower(), f"{nome}: {coluna}"

    def test_as_colunas_sensiveis_estao_declaradas(self, nsp):
        for coluna in ("NOME_FANTASIA", "NOME_RAZAO_SOCIAL", "NU_CNPJ",
                       "NU_CNPJ_MANTENEDORA"):
            assert coluna in nsp.COLUNAS_SENSIVEIS

    def test_o_municipio_sai_so_agregado(self, nsp, tmp_path):
        """Município é permitido com contagem; estabelecimento nomeado, não."""
        saidas = roda(nsp, tmp_path, [
            linha(municipio="SAO PAULO"), linha(municipio="SAO PAULO"),
            linha(municipio="FORTALEZA", uf="23"),
        ])
        linhas = {(l["uf"], l["municipio"]): l["cadastros"]
                  for l in saidas["nsp_por_municipio.csv"]}
        assert linhas == {("SP", "SAO PAULO"): "2", ("CE", "FORTALEZA"): "1"}

    def test_nenhum_valor_parece_cnpj(self, nsp, tmp_path):
        import re

        saidas = roda(nsp, tmp_path, [linha() for _ in range(3)])
        padrao = re.compile(r"\b\d{14}\b")
        for nome, conteudo in saidas.items():
            texto = (conteudo if isinstance(conteudo, str)
                     else " ".join(str(v) for r in conteudo
                                   for v in r.values()))
            assert not padrao.search(texto), f"{nome}: valor de 14 dígitos"


# --------------------------------------------------------------------------
# Resumo e avisos
# --------------------------------------------------------------------------


class TestResumo:
    def test_tem_os_dois_avisos(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha()])
        resumo = saidas["nsp_resumo.txt"]
        assert "NSP CADASTRADO na Anvisa" in resumo
        assert "não mede se o núcleo funciona" in resumo
        assert "não necessariamente da criação do núcleo" in resumo

    def test_tem_a_fonte_e_a_data_do_download(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha()])
        resumo = saidas["nsp_resumo.txt"]
        assert "dados.anvisa.gov.br" in resumo
        assert "23/12/2026" in resumo

    def test_conta_as_linhas(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha() for _ in range(7)])
        assert "Linhas lidas:     7" in saidas["nsp_resumo.txt"]

    def test_linha_em_branco_nao_conta(self, nsp, tmp_path):
        entrada = tmp_path / "TA_NUCLEO_SEGURANCA.csv"
        with entrada.open("w", newline="", encoding="cp1252") as fh:
            escritor = csv.writer(fh, delimiter=";")
            escritor.writerow(CABECALHO)
            escritor.writerow(linha())
            escritor.writerow([""] * len(CABECALHO))
        _, resumo = nsp.processa_linhas(nsp.le_linhas(entrada))
        assert resumo.linhas == 1

    def test_o_percentual_sai_em_pt_br(self, nsp):
        assert nsp.pct(1, 3) == "33,3%"
        assert nsp.pct(0, 0) == "—"


class TestTpClassificacao:
    """O campo vem preenchido em 8 das 11.417 linhas: ficou fora das saídas."""

    def test_ha_tabela_por_tp_classificacao(self, nsp, tmp_path):
        """Restaurada em 23/12: o campo está ~98% preenchido."""
        saidas = roda(nsp, tmp_path, [linha()])
        assert "nsp_por_tipo.csv" in saidas

    def test_o_resumo_mostra_preenchimento_e_distintos(self, nsp, tmp_path):
        """Os dois números juntos, porque confundi-los custou uma decisão.

        A inspeção mostrava "8 valores distintos" e isso foi lido como "8
        linhas preenchidas" — daí a tabela ter sido removida. Agora o resumo
        diz as duas coisas, com o percentual.
        """
        saidas = roda(nsp, tmp_path, [
            linha(classificacao="Serviço de Saúde"),
            linha(classificacao="Vigilância"), linha(classificacao=""),
        ])
        resumo = saidas["nsp_resumo.txt"]
        assert "preenchido em 2 de 3 linhas (66,7%)" in resumo
        assert "2 valor(es) distinto(s)" in resumo


class TestFormatoDosNumeros:
    """O replace do milhar não pode desfazer a vírgula do percentual.

    Foi o que aconteceu na primeira versão: a linha montava
    `f"{n:,} ({pct(...)})".replace(",", ".")`, e o replace, aplicado à linha
    inteira, transformava "20,0%" de volta em "20.0%".
    """

    def test_mil_poe_ponto_no_milhar(self, nsp):
        assert nsp.mil(11417) == "11.417"
        assert nsp.mil(7) == "7"
        assert nsp.mil(1000000) == "1.000.000"

    def test_pct_poe_virgula_no_decimal(self, nsp):
        assert nsp.pct(1, 5) == "20,0%"
        assert nsp.pct(1, 3) == "33,3%"
        assert nsp.pct(0, 0) == "—"

    def test_nenhum_percentual_do_resumo_sai_com_ponto(self, nsp, tmp_path):
        import re

        saidas = roda(nsp, tmp_path, [
            linha(uf="99"), linha(cnes=""), linha(cnes="123"),
            linha(), linha(),
        ])
        resumo = saidas["nsp_resumo.txt"]
        achados = re.findall(r"\d+\.\d+%", resumo)
        assert not achados, f"percentual com ponto: {achados}"
        assert "20,0%" in resumo

    def test_o_replace_do_milhar_nao_encadeia_no_percentual(self, nsp):
        """Guarda contra o bug voltar num copiar-colar."""
        import re

        fonte = SCRIPT.read_text(encoding="utf-8")
        for trecho in re.findall(r'f"[^"]*pct\([^"]*"[^\n]*', fonte):
            assert 'replace(",", ".")' not in trecho, trecho


class TestGruposDeCategoria:
    """CATEGORIA mistura serviço de saúde com órgão de gestão.

    Somar tudo junto daria "estabelecimentos com NSP" contando secretaria e
    prefeitura — o grupo separa isso, sem substituir a categoria original.
    """

    # As 26 categorias que o arquivo real traz, como vieram na inspeção.
    CATEGORIAS_REAIS = (
        "Hospital", "Hospital Sentinela", "Hospital Colaborador",
        "Estabelecimento de Assistência a Saúde", "Ambulatorio",
        "Servico de Hemoterapia", "Hemocentro",
        "Laboratório de Análises Clínicas", "Laboratório de saúde pública",
        "Farmacia Publica", "Banco de células e Tecidos Germinativos",
        "Secretaria Municipal de Saúde", "Secretaria Estadual de Saúde",
        "Prefeitura Municipal", "Fundo Municipal", "Visa Municipal",
        "Visa Estadual", "Visa Regional Estadual", "Ministério",
        "Vigilância epidemiológica", "CIAT", "Empresa", "Associação",
        "Universidades/centros de pesquisa", "Centro de Orientação de Viajantes",
        "Centro de Equivalência Farmacêutica e/ou Bioeq",
    )

    def test_sao_26_categorias(self):
        assert len(self.CATEGORIAS_REAIS) == 26
        assert len(set(self.CATEGORIAS_REAIS)) == 26

    @pytest.mark.parametrize("categoria", CATEGORIAS_REAIS)
    def test_toda_categoria_real_cai_num_grupo(self, nsp, categoria):
        """O teste que importa: nenhuma das 26 cai em "Outros" por descuido."""
        assert nsp.categoria_conhecida(categoria), categoria
        assert nsp.grupo_da_categoria(categoria) in nsp.GRUPOS

    def test_o_mapa_cobre_as_26_reais(self, nsp):
        """Pode ter entrada a mais (grafia alternativa), nunca a menos."""
        mapeadas = {c for grupo in nsp.CATEGORIAS_POR_GRUPO.values()
                    for c in grupo}
        faltando = set(self.CATEGORIAS_REAIS) - mapeadas
        assert not faltando, faltando

    def test_as_duas_grafias_do_centro_de_equivalencia(self, nsp):
        """O arquivo traz a abreviada; a completa entrou em 23/12."""
        for grafia in ("Centro de Equivalência Farmacêutica e/ou Bioeq",
                       "Centro de Equivalência Farmacêutica e/ou "
                       "Bioequivalência"):
            assert nsp.categoria_conhecida(grafia), grafia
            assert nsp.grupo_da_categoria(grafia) == "Outros"

    @pytest.mark.parametrize("categoria,grupo", [
        ("Hospital", "Serviço de saúde – hospital"),
        ("Hospital Sentinela", "Serviço de saúde – hospital"),
        ("Ambulatorio", "Serviço de saúde – outros"),
        ("Hemocentro", "Serviço de saúde – outros"),
        ("Secretaria Municipal de Saúde", "Gestão e vigilância"),
        ("Visa Estadual", "Gestão e vigilância"),
        ("CIAT", "Gestão e vigilância"),
        ("Empresa", "Outros"),
        ("Associação", "Outros"),
    ])
    def test_o_grupo_de_cada_tipo(self, nsp, categoria, grupo):
        assert nsp.grupo_da_categoria(categoria) == grupo

    @pytest.mark.parametrize("grafia", [
        "laboratorio de analises clinicas", "LABORATÓRIO DE ANÁLISES CLÍNICAS",
        "  Laboratório  de  Análises  Clínicas  ", "Farmácia Pública",
        "associacao",
    ])
    def test_a_grafia_nao_importa(self, nsp, grafia):
        """O arquivo mistura acentuação: a comparação é sem acento e sem caixa."""
        assert nsp.categoria_conhecida(grafia), grafia

    def test_categoria_fora_da_lista_vai_para_outros(self, nsp):
        assert nsp.grupo_da_categoria("Categoria Nova da Anvisa") == "Outros"
        assert not nsp.categoria_conhecida("Categoria Nova da Anvisa")

    def test_categoria_desconhecida_vira_aviso(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [
            linha(categoria="Hospital"),
            linha(categoria="Categoria Nova da Anvisa"),
        ])
        resumo = saidas["nsp_resumo.txt"]
        assert "Categorias fora da lista de grupos" in resumo
        assert "Categoria Nova da Anvisa: 1" in resumo

    def test_sem_desconhecida_nao_ha_aviso(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha(categoria="Hospital")])
        assert "Categorias fora da lista" not in saidas["nsp_resumo.txt"]

    def test_a_categoria_original_fica_na_tabela(self, nsp, tmp_path):
        """O grupo entra AO LADO, não no lugar."""
        saidas = roda(nsp, tmp_path, [linha(categoria="Hospital Sentinela")])
        linha_csv = saidas["nsp_por_categoria.csv"][0]
        assert linha_csv["categoria"] == "Hospital Sentinela"
        assert linha_csv["grupo"] == "Serviço de saúde – hospital"

    def test_a_tabela_por_grupo_agrega(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [
            linha(categoria="Hospital", cnes="2077485"),
            linha(categoria="Hospital Sentinela", cnes="3000001"),
            linha(categoria="Visa Municipal", cnes="4000002"),
        ])
        por_grupo = {l["grupo"]: l["estabelecimentos"]
                     for l in saidas["nsp_por_grupo.csv"]}
        assert por_grupo["Serviço de saúde – hospital"] == "2"
        assert por_grupo["Gestão e vigilância"] == "1"


class TestCadastrosEEstabelecimentos:
    """1.046 códigos de CNES aparecem em mais de uma linha."""

    def test_as_duas_contagens_diferem(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [
            linha(cnes="2077485"), linha(cnes="2077485"),
            linha(cnes="2077485"), linha(cnes="3000001"),
        ])
        linha_uf = saidas["nsp_por_uf.csv"][0]
        assert linha_uf["cadastros"] == "4"
        assert linha_uf["estabelecimentos"] == "2"

    def test_linha_sem_cnes_conta_como_estabelecimento_proprio(self, nsp,
                                                               tmp_path):
        """Sem código não dá para saber se é repetida: descartar subestima."""
        saidas = roda(nsp, tmp_path, [
            linha(cnes=""), linha(cnes=""), linha(cnes="2077485"),
        ])
        linha_uf = saidas["nsp_por_uf.csv"][0]
        assert linha_uf["cadastros"] == "3"
        assert linha_uf["estabelecimentos"] == "3"

    def test_cnes_invalido_tambem_conta_como_proprio(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha(cnes="123"), linha(cnes="456")])
        linha_uf = saidas["nsp_por_uf.csv"][0]
        assert linha_uf["estabelecimentos"] == "2"

    def test_o_resumo_traz_as_duas(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [
            linha(cnes="2077485"), linha(cnes="2077485"),
        ])
        resumo = saidas["nsp_resumo.txt"]
        assert "cadastros (linhas):      2" in resumo
        assert "estabelecimentos:        1" in resumo

    def test_o_estabelecimento_conta_na_uf_da_primeira_linha(self, nsp,
                                                             tmp_path):
        """Mesmo CNES em duas UFs: o estabelecimento é um só."""
        saidas = roda(nsp, tmp_path, [
            linha(uf="SP", cnes="2077485"), linha(uf="CE", cnes="2077485"),
        ])
        total = sum(int(l["estabelecimentos"])
                    for l in saidas["nsp_por_uf.csv"])
        assert total == 1
        assert sum(int(l["cadastros"]) for l in saidas["nsp_por_uf.csv"]) == 2


class TestPerfilDosRepetidos:
    """Por que o CNES se repete — só contagens, nenhum valor."""

    def test_conta_cnpj_diferente(self, nsp, tmp_path):
        entrada = escreve_csv(tmp_path, [
            linha(cnes="2077485"), linha(cnes="2077485"),
        ])
        # as duas linhas têm o mesmo CNPJ sintético
        perfil = nsp.perfil_dos_repetidos(entrada)
        assert perfil["repetidos"] == 1
        assert perfil["cnpj_diferente"] == 0

    def test_cnpj_diferente_e_detectado(self, nsp, tmp_path):
        a = linha(cnes="2077485")
        b = linha(cnes="2077485")
        b[CABECALHO.index("NU_CNPJ")] = "99999999000199"
        entrada = escreve_csv(tmp_path, [a, b])
        perfil = nsp.perfil_dos_repetidos(entrada)
        assert perfil["cnpj_diferente"] == 1

    def test_conta_mesma_categoria(self, nsp, tmp_path):
        entrada = escreve_csv(tmp_path, [
            linha(cnes="2077485", categoria="Hospital"),
            linha(cnes="2077485", categoria="Ambulatorio"),
            linha(cnes="3000001", categoria="Hospital"),
            linha(cnes="3000001", categoria="Hospital"),
        ])
        perfil = nsp.perfil_dos_repetidos(entrada)
        assert perfil["repetidos"] == 2
        assert perfil["mesma_categoria"] == 1

    def test_conta_linhas_identicas(self, nsp, tmp_path):
        entrada = escreve_csv(tmp_path, [
            linha(cnes="2077485"), linha(cnes="2077485"),
            linha(cnes="3000001", categoria="Hospital"),
            linha(cnes="3000001", categoria="Ambulatorio"),
        ])
        perfil = nsp.perfil_dos_repetidos(entrada)
        assert perfil["identicas"] == 1

    def test_sem_repetido_o_perfil_e_zero(self, nsp, tmp_path):
        entrada = escreve_csv(tmp_path, [
            linha(cnes="2077485"), linha(cnes="3000001"),
        ])
        perfil = nsp.perfil_dos_repetidos(entrada)
        assert perfil["repetidos"] == 0

    def test_o_perfil_nao_devolve_valor_nenhum(self, nsp, tmp_path):
        """Só contagens: nada de CNPJ ou nome no retorno."""
        entrada = escreve_csv(tmp_path, [
            linha(cnes="2077485"), linha(cnes="2077485"),
        ])
        perfil = nsp.perfil_dos_repetidos(entrada)
        assert all(isinstance(v, int) for v in perfil.values())


class TestCnesCurto:
    def test_conta_os_com_menos_de_7_digitos(self, nsp, tmp_path):
        """Pode ser zero à esquerda perdido na exportação."""
        saidas = roda(nsp, tmp_path, [
            linha(cnes="2077485"), linha(cnes="439924"), linha(cnes="12345"),
            linha(cnes="ABCDEFG"),
        ])
        resumo = saidas["nsp_resumo.txt"]
        assert "CNES com menos de 7 dígitos" in resumo
        assert "2 valor(es)" in resumo

    def test_sem_curtos_nao_ha_aviso(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha(cnes="2077485")])
        assert "menos de 7 dígitos" not in saidas["nsp_resumo.txt"]


class TestCelulaVazia:
    """Um único conceito de ausente, em todo campo."""

    @pytest.mark.parametrize("valor", ["", " ", "   ", "\t", "\xa0", '""',
                                       ' " " ', None])
    def test_vazio_reconhece(self, nsp, valor):
        assert nsp.vazio(valor), repr(valor)

    @pytest.mark.parametrize("valor", ["SP", "0", "Hospital", " SP "])
    def test_nao_vazio(self, nsp, valor):
        assert not nsp.vazio(valor)

    def test_uf_so_com_espaco_e_nao_informada(self, nsp):
        assert nsp.sigla_da_uf(" ") == nsp.SEM_INFORMACAO
        assert nsp.sigla_da_uf("\xa0") == nsp.SEM_INFORMACAO

    def test_cnes_so_com_espaco_e_ausente(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha(cnes="   "), linha(cnes="\xa0")])
        assert "CNES ausente:            2" in saidas["nsp_resumo.txt"]
        assert "CNES inválido:           0" in saidas["nsp_resumo.txt"]

    def test_categoria_so_com_espaco_nao_vira_desconhecida(self, nsp,
                                                           tmp_path):
        """Célula em branco é ausência, não categoria nova."""
        saidas = roda(nsp, tmp_path, [linha(categoria="  ")])
        assert "Categorias fora da lista" not in saidas["nsp_resumo.txt"]

    def test_classificacao_so_com_espaco_nao_conta_preenchida(self, nsp,
                                                              tmp_path):
        """O caso que o ajuste de 23/12 pediu."""
        saidas = roda(nsp, tmp_path, [
            linha(classificacao="Serviço de Saúde"),
            linha(classificacao=" "), linha(classificacao="\xa0"),
            linha(classificacao='""'),
        ])
        assert "preenchido em 1 de 4 linhas" in saidas["nsp_resumo.txt"]

    def test_data_so_com_espaco_nao_vira_ano(self, nsp):
        assert nsp.ano_do_cadastro("  ") == ""
        assert nsp.ano_do_cadastro("\xa0") == ""

    def test_municipio_so_com_espaco_fica_fora(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha(municipio="  "), linha()])
        assert len(saidas["nsp_por_municipio.csv"]) == 1


class TestArquivoDeGrupo:
    """código -> grupo, para o cruzamento explicar quem não achou."""

    def test_gera_o_arquivo(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [
            linha(cnes="2077485", categoria="Hospital"),
            linha(cnes="3000001", categoria="Visa Municipal"),
        ])
        linhas = {l["cnes"]: l["grupo"]
                  for l in saidas["nsp_cnes_grupo.csv"]}
        assert linhas == {"2077485": "Serviço de saúde – hospital",
                          "3000001": "Gestão e vigilância"}

    def test_so_tem_codigo_e_grupo(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha()])
        assert list(saidas["nsp_cnes_grupo.csv"][0]) == ["cnes", "grupo"]

    def test_cnes_invalido_fica_de_fora(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha(cnes="123"), linha(cnes="")])
        assert saidas["nsp_cnes_grupo.csv"] == []

    def test_repetido_fica_com_o_grupo_do_primeiro(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [
            linha(cnes="2077485", categoria="Hospital"),
            linha(cnes="2077485", categoria="Visa Municipal"),
        ])
        assert len(saidas["nsp_cnes_grupo.csv"]) == 1
        assert saidas["nsp_cnes_grupo.csv"][0]["grupo"] == (
            "Serviço de saúde – hospital")


# ---------------------------------------------------------------------
# O --inspecionar contra uma contagem direta do mesmo arquivo.
#
# Motivo: o inspecionar relia o arquivo numa segunda passada para
# TP_CLASSIFICACAO e SUB_CATEGORIA, separada da que gera as tabelas, e
# dois caminhos de contagem para o mesmo número divergem sem ninguém ver.
# Aqui cada bloco impresso é comparado com um Counter montado direto do
# CSV, para TODAS as colunas exibidas.
# ---------------------------------------------------------------------

# bloco impresso -> posição da coluna em CABECALHO
BLOCOS_DO_INSPECIONAR = {
    "UF": 0,
    "CATEGORIA": 7,
    "TP_CLASSIFICACAO": 10,
    "SUB_CATEGORIA": 8,
}


def contagem_impressa(saida: str, bloco: str) -> dict:
    """Lê de volta o que o --inspecionar imprimiu num bloco."""
    linhas = saida.splitlines()
    inicio = None
    for i, texto in enumerate(linhas):
        limpo = texto.strip()
        if limpo.startswith(bloco + " ") or limpo == bloco:
            inicio = i + 1
            break
    assert inicio is not None, f"bloco {bloco!r} não saiu em:\n{saida}"

    contagem = {}
    for texto in linhas[inicio:]:
        if not texto.strip():
            break
        if texto.strip().startswith("..."):
            continue
        # "      rótulo                 1.234   12,3%"
        partes = texto.rstrip().rsplit(None, 2)
        assert len(partes) == 3, f"linha inesperada: {texto!r}"
        rotulo, quantos, _ = partes
        contagem[rotulo.strip()] = int(quantos.replace(".", ""))
    return contagem


def contagem_direta(nsp, linhas, posicao: int) -> dict:
    """O value_counts do mesmo dado, sem passar pelas contagens do script."""
    contagem = Counter()
    for campos in linhas:
        valor = nsp.limpa(campos[posicao])
        if posicao == 0:
            valor = nsp.sigla_da_uf(valor)
        contagem[valor or nsp.SEM_INFORMACAO] += 1
    return dict(contagem)


@pytest.fixture
def linhas_variadas():
    """Repetição de CNES, célula em branco, UF por código IBGE e 99."""
    linhas = []
    for _ in range(9):
        linhas.append(linha(uf="23", cnes="0000001", categoria="Hospital",
                            subcategoria="Hospital Geral",
                            classificacao="Hospital"))
    for i in range(4):
        linhas.append(linha(uf="35", cnes=f"200000{i}",
                            categoria="Serviço de Diálise",
                            subcategoria="", classificacao="Instituição"))
    for i in range(3):
        linhas.append(linha(uf="  ", cnes=f"300000{i}", categoria="  ",
                            subcategoria="\t", classificacao="\xa0"))
    linhas.append(linha(uf="99", cnes="4000001", categoria="Orgão de gestão",
                        subcategoria="Porte II", classificacao="Orgão"))
    return linhas


class TestInspecionarBateComContagemDireta:
    """Cada número impresso tem que sair igual a um value_counts direto."""

    @pytest.mark.parametrize("bloco,posicao",
                             sorted(BLOCOS_DO_INSPECIONAR.items()))
    def test_o_bloco_bate(self, nsp, tmp_path, capsys, linhas_variadas,
                          bloco, posicao):
        nsp.inspeciona(escreve_csv(tmp_path, linhas_variadas))
        saida = capsys.readouterr().out

        assert (contagem_impressa(saida, bloco)
                == contagem_direta(nsp, linhas_variadas, posicao))

    def test_cada_bloco_soma_o_total_de_linhas(self, nsp, tmp_path, capsys,
                                               linhas_variadas):
        """Cada campo tem um valor por linha: a soma é o total, sempre."""
        nsp.inspeciona(escreve_csv(tmp_path, linhas_variadas))
        saida = capsys.readouterr().out

        for bloco in BLOCOS_DO_INSPECIONAR:
            assert (sum(contagem_impressa(saida, bloco).values())
                    == len(linhas_variadas))

    def test_o_detector_pega_uma_contagem_errada(self, nsp, tmp_path,
                                                 linhas_variadas):
        """Se imprimisse estabelecimentos, a comparação acima falharia."""
        caminho = escreve_csv(tmp_path, linhas_variadas)
        contagens, _ = nsp.processa_linhas(nsp.le_linhas(caminho))
        por_estabelecimento = {t: d["estabelecimentos"] for t, d
                               in contagens["classificacao"].items()}

        assert (por_estabelecimento
                != contagem_direta(nsp, linhas_variadas, 10))

    def test_nenhum_bloco_depende_de_uma_segunda_passada(
            self, nsp, tmp_path, capsys, monkeypatch, linhas_variadas):
        """Os blocos saem da mesma passada que gera as tabelas.

        O `inspeciona` ainda relê o arquivo uma vez, para o perfil dos CNES
        repetidos — isso é outra pergunta e não alimenta bloco nenhum. Aqui
        a segunda leitura é esvaziada: se algum bloco exibido dependesse
        dela, sairia zerado e a comparação abaixo falharia. Foi exatamente
        assim que TP_CLASSIFICACAO e SUB_CATEGORIA divergiram.
        """
        caminho = escreve_csv(tmp_path, linhas_variadas)
        chamadas = []
        original = nsp.le_linhas

        def so_a_primeira(c):
            chamadas.append(c)
            return original(c) if len(chamadas) == 1 else iter(())

        monkeypatch.setattr(nsp, "le_linhas", so_a_primeira)
        nsp.inspeciona(caminho)
        saida = capsys.readouterr().out

        assert len(chamadas) > 1, "o teste não exerce nada se houver 1 só"
        for bloco, posicao in BLOCOS_DO_INSPECIONAR.items():
            assert (contagem_impressa(saida, bloco)
                    == contagem_direta(nsp, linhas_variadas, posicao))

    def test_o_titulo_mostra_distintos_e_total(self, nsp, tmp_path, capsys,
                                               linhas_variadas):
        """Só "N valores distintos" já foi lido como contagem de linhas."""
        nsp.inspeciona(escreve_csv(tmp_path, linhas_variadas))
        saida = capsys.readouterr().out

        assert "4 valores distintos, 17 cadastros" in saida


class TestTabelaPorTipo:
    """nsp_por_tipo.csv — tabela de apoio, com as duas contagens."""

    def test_sai_com_as_duas_colunas(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path,
                      [linha(cnes="0000001", classificacao="Hospital")] * 3)
        tabela = saidas["nsp_por_tipo.csv"]

        assert tabela[0]["tp_classificacao"] == "Hospital"
        assert tabela[0]["cadastros"] == "3"
        assert tabela[0]["estabelecimentos"] == "1"

    def test_celula_em_branco_vira_sem_informacao(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha(classificacao=" ")])

        assert (saidas["nsp_por_tipo.csv"][0]["tp_classificacao"]
                == nsp.SEM_INFORMACAO)

    def test_nenhum_dado_pessoal_na_tabela(self, nsp, tmp_path):
        saidas = roda(nsp, tmp_path, [linha()])
        texto = str(saidas["nsp_por_tipo.csv"])

        for sensivel in (NOME_FALSO, RAZAO_FALSA, CNPJ_FALSO,
                         CNPJ_MANTENEDORA_FALSO):
            assert sensivel not in texto
