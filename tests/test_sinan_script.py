"""
O script dos agravos do SINAN (scripts/sinan_enfermagem.py).

Roda sobre DataFrames sintéticos — nenhum .dbc real, que fica fora do
repositório. O que os testes fixam é o contrato: quem entra no recorte, como
a idade é decodificada, o filtro REL_TRAB do VIOL, a marca final/preliminar
pelo ano e o aviso de coluna ausente.

O filtro de CBO é importado do rais_enfermagem.py, então aqui ele é
verificado como integração: se as duas regras se separarem, estes testes
caem junto com os de lá.
"""

from __future__ import annotations

import csv
import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parents[1]
SCRIPT = RAIZ / "scripts" / "sinan_enfermagem.py"


@pytest.fixture(scope="module")
def sinan():
    """Carrega o script como módulo, sem executar o main()."""
    if not SCRIPT.is_file():
        pytest.skip("scripts/sinan_enfermagem.py não está no repositório")
    if str(RAIZ) not in sys.path:
        sys.path.insert(0, str(RAIZ))
    spec = importlib.util.spec_from_file_location("sinan_enfermagem", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


COLUNAS = ["ID_OCUPA_N", "CS_SEXO", "CS_RACA", "NU_IDADE_N", "SG_UF_NOT",
           "EVOLUCAO"]

# SG_UF_NOT vem como código IBGE, apesar do nome: 23 = CE.
UF_CE = "23"


def quadro(linhas, colunas=None) -> pd.DataFrame:
    """DataFrame sintético no formato que o script espera."""
    return pd.DataFrame(linhas, columns=colunas or COLUNAS)


def registro(cbo="223505", sexo="F", raca="4", idade="4035", uf=UF_CE,
             evolucao="1"):
    return [cbo, sexo, raca, idade, uf, evolucao]


def roda(sinan, quadros, saida: Path) -> dict[str, list[dict]]:
    """Conta vários arquivos e devolve os CSV gerados, já lidos."""
    contagens = sinan.contagens_vazias()
    resumo = sinan.Resumo()
    for q, agravo, ano in quadros:
        sinan.conta_quadro(q, agravo, ano, contagens, resumo)
    sinan.exporta(contagens, resumo, saida)
    tabelas = {}
    for arquivo in sorted(saida.glob("*.csv")):
        with arquivo.open(encoding="utf-8-sig", newline="") as fh:
            tabelas[arquivo.name] = list(csv.DictReader(fh, delimiter=";"))
    tabelas["sinan_resumo.txt"] = (saida / "sinan_resumo.txt").read_text(
        encoding="utf-8")
    return tabelas


# --------------------------------------------------------------------------
# Filtro de CBO — a mesma regra da RAIS
# --------------------------------------------------------------------------


class TestFiltroDeCbo:
    def test_a_regra_vem_do_rais_e_nao_e_copiada(self, sinan):
        """Se alguém recriar as listas aqui, este teste cai."""
        import rais_enfermagem

        assert sinan.rais_enfermagem is not None
        assert sinan.categoria_do_cbo("223505") == rais_enfermagem.categoria(
            "223505")
        fonte = SCRIPT.read_text(encoding="utf-8")
        for lista in ("TECNICOS = {", "AUXILIARES = {", "CBOS_EXCLUIDOS = {"):
            assert lista not in fonte, (
                f"{lista} redefinido no SINAN em vez de importado")

    @pytest.mark.parametrize("cbo", ["223505", "223520", "223565"])
    def test_enfermeiro(self, sinan, cbo):
        assert sinan.categoria_do_cbo(cbo) == "Enfermeiro"

    @pytest.mark.parametrize("cbo", ["322205", "322210", "322215", "322220",
                                     "322245"])
    def test_tecnico(self, sinan, cbo):
        assert sinan.categoria_do_cbo(cbo) == "Tecnico de enfermagem"

    @pytest.mark.parametrize("cbo", ["322230", "322235", "322250"])
    def test_auxiliar(self, sinan, cbo):
        assert sinan.categoria_do_cbo(cbo) == "Auxiliar de enfermagem"

    def test_o_322240_vai_para_outros_3222(self, sinan):
        """Auxiliar de saúde (navegação marítima): na família, fora da
        enfermagem. Entra como "Outros 3222", que não vai aos gráficos."""
        assert sinan.categoria_do_cbo("322240") == (
            "Outros 3222 (instrumentador etc.)")

    @pytest.mark.parametrize("cbo", ["322225", "322255"])
    def test_instrumentador_e_acs_estao_excluidos(self, sinan, cbo):
        """Desde 23/12, pela regra única: fora do recorte, não "Outros"."""
        assert sinan.categoria_do_cbo(cbo) is None

    def test_o_perfusionista_fica_fora(self, sinan):
        """223570: mesma exclusão do cnes.py e do rais_enfermagem.py."""
        assert sinan.categoria_do_cbo("223570") is None

    @pytest.mark.parametrize("cbo", ["225125", "515105", "999999"])
    def test_fora_do_recorte(self, sinan, cbo):
        assert sinan.categoria_do_cbo(cbo) is None

    @pytest.mark.parametrize("bruto,esperado", [
        ("223505", "223505"), (" 223505 ", "223505"), ("223505.0", "223505"),
        (223505, "223505"), ("", ""), (None, ""), ("abc", ""), ("nan", ""),
    ])
    def test_normaliza_cbo(self, sinan, bruto, esperado):
        assert sinan.normaliza_cbo(bruto) == esperado

    @pytest.mark.parametrize("bruto", ["999991", "999992", "999993", "999994",
                                       "998999"])
    def test_sentinela_de_ignorado_nao_vira_cbo(self, sinan, bruto):
        """Têm 6 dígitos: sem a lista, passariam por ocupação de verdade."""
        assert sinan.normaliza_cbo(bruto) == ""
        assert sinan.categoria_do_cbo(bruto) is None

    @pytest.mark.parametrize("bruto", ["XXX", "9999.9", "23505", "2235055",
                                       "22350", "   "])
    def test_o_que_nao_tem_6_digitos_e_ignorado(self, sinan, bruto):
        """Não completa com zero à esquerda: inventaria um código.

        "23505" virava "023505" antes de 22/12 — um CBO que a base não
        trouxe. Mesmo erro que o zfill causava na idade.
        """
        assert sinan.normaliza_cbo(bruto) == ""

    def test_o_perfusionista_nao_entra_em_nenhuma_tabela(self, sinan, tmp_path):
        tabelas = roda(sinan, [(quadro([
            registro(cbo="223505"),
            registro(cbo="223570"),
            registro(cbo="223570"),
        ]), "ACBI", 19)], tmp_path)
        linhas = tabelas["sinan_por_ano.csv"]
        assert len(linhas) == 1
        assert linhas[0]["categoria"] == "Enfermeiro"
        assert linhas[0]["notificacoes"] == "1"
        assert "excluído 223570: 2" in tabelas["sinan_resumo.txt"]

    def test_ocupacao_ausente_entra_no_resumo(self, sinan, tmp_path):
        tabelas = roda(sinan, [(quadro([
            registro(cbo="223505"), registro(cbo=""), registro(cbo=None),
            registro(cbo="999991"), registro(cbo="XXX"),
        ]), "ACBI", 19)], tmp_path)
        assert "sem ocupação informada:        4" in tabelas["sinan_resumo.txt"]


# --------------------------------------------------------------------------
# Idade
# --------------------------------------------------------------------------


class TestIdade:
    @pytest.mark.parametrize("bruto,anos", [
        ("4035", 35), ("4001", 1), ("4099", 99), ("4000", 0),
        (4035, 35), ("4035.0", 35), (" 4035 ", 35),
    ])
    def test_unidade_ano(self, sinan, bruto, anos):
        assert sinan.idade_em_anos(bruto) == anos

    @pytest.mark.parametrize("bruto", ["1012", "2015", "3006"])
    def test_abaixo_de_um_ano_vira_zero(self, sinan, bruto):
        """Hora, dia e mês: resíduo nesta população, mas não some calado."""
        assert sinan.idade_em_anos(bruto) == 0

    @pytest.mark.parametrize("bruto", ["", None, "abc", "9999x", "035",
                                       "04035", "5035", "0035"])
    def test_ilegivel_vira_none(self, sinan, bruto):
        """Fora de 4 dígitos, ou unidade desconhecida, é idade ignorada.

        Completar com zero à esquerda inventaria uma unidade inexistente: o
        "0" não é unidade no SINAN.
        """
        assert sinan.idade_em_anos(bruto) is None

    @pytest.mark.parametrize("anos,faixa", [
        (0, "até 24"), (24, "até 24"), (25, "25 a 34"), (34, "25 a 34"),
        (35, "35 a 44"), (44, "35 a 44"), (45, "45 a 54"), (54, "45 a 54"),
        (55, "55+"), (80, "55+"),
    ])
    def test_faixas(self, sinan, anos, faixa):
        assert sinan.faixa_etaria(anos) == faixa

    def test_idade_desconhecida_tem_faixa_propria(self, sinan):
        assert sinan.faixa_etaria(None) == sinan.FAIXA_IGNORADA

    def test_as_bordas_da_faixa_no_csv(self, sinan, tmp_path):
        """24 e 25 em faixas diferentes — o erro clássico de borda."""
        tabelas = roda(sinan, [(quadro([
            registro(idade="4024"), registro(idade="4025"),
            registro(idade="4055"),
        ]), "ACBI", 19)], tmp_path)
        faixas = {l["grupo"]: l["notificacoes"]
                  for l in tabelas["sinan_por_faixa_etaria.csv"]}
        assert faixas == {"até 24": "1", "25 a 34": "1", "55+": "1"}


# --------------------------------------------------------------------------
# VIOL: só o que é relacionado ao trabalho
# --------------------------------------------------------------------------


class TestRelTrabNoViol:
    COLUNAS_VIOL = COLUNAS + ["REL_TRAB"]

    def _viol(self, rel_trab, cbo="223505"):
        return registro(cbo=cbo) + [rel_trab]

    def test_so_rel_trab_1_entra(self, sinan, tmp_path):
        q = quadro([self._viol("1"), self._viol("2"), self._viol("9"),
                    self._viol("")], self.COLUNAS_VIOL)
        tabelas = roda(sinan, [(q, "VIOL", 19)], tmp_path)
        linhas = tabelas["sinan_por_ano.csv"]
        assert len(linhas) == 1
        assert linhas[0]["notificacoes"] == "1"

    def test_o_descarte_aparece_no_resumo(self, sinan, tmp_path):
        q = quadro([self._viol("1"), self._viol("2"), self._viol("9")],
                   self.COLUNAS_VIOL)
        tabelas = roda(sinan, [(q, "VIOL", 19)], tmp_path)
        assert "REL_TRAB != 1" in tabelas["sinan_resumo.txt"]

    def test_o_total_do_agravo_tambem_e_so_do_trabalho(self, sinan, tmp_path):
        """O denominador tem de ser comparável ao numerador.

        Se o total contasse toda violência e o numerador só a do trabalho, a
        participação da enfermagem sairia diluída por um fator enorme.
        """
        q = quadro([self._viol("1"), self._viol("1", cbo="999999"),
                    self._viol("2"), self._viol("2", cbo="999999")],
                   self.COLUNAS_VIOL)
        tabelas = roda(sinan, [(q, "VIOL", 19)], tmp_path)
        linha = tabelas["sinan_por_ano.csv"][0]
        assert linha["notificacoes"] == "1"
        assert linha["notificacoes_do_agravo_no_ano"] == "2"
        assert linha["pct_do_agravo_no_ano"] == "50.0"

    def test_viol_sem_a_coluna_nao_conta_nada(self, sinan, tmp_path):
        """Sem REL_TRAB não dá para saber o que é do trabalho: não chuta."""
        q = quadro([registro(), registro()])
        tabelas = roda(sinan, [(q, "VIOL", 19)], tmp_path)
        assert tabelas["sinan_por_ano.csv"] == []
        assert "REL_TRAB" in tabelas["sinan_resumo.txt"]

    def test_nos_outros_agravos_rel_trab_nao_e_exigido(self, sinan, tmp_path):
        """Os outros quatro já são, por definição, do trabalho."""
        tabelas = roda(sinan, [(quadro([registro()]), "ACGR", 19)], tmp_path)
        assert tabelas["sinan_por_ano.csv"][0]["notificacoes"] == "1"


# --------------------------------------------------------------------------
# Final × preliminar
# --------------------------------------------------------------------------


class TestFinalOuPreliminar:
    @pytest.mark.parametrize("ano", [19, 20, 21, 22])
    def test_ate_22_e_final(self, sinan, ano):
        assert sinan.situacao_do_ano("ACBI", ano) == sinan.FINAL

    @pytest.mark.parametrize("ano", [23, 24, 25])
    def test_de_23_em_diante_e_preliminar(self, sinan, ano):
        assert sinan.situacao_do_ano("ACBI", ano) == sinan.PRELIMINAR

    @pytest.mark.parametrize("ano,esperado", [
        (22, "final"), (23, "final"), (24, "final"), (25, "preliminar"),
    ])
    def test_o_viol_fecha_um_ano_depois(self, sinan, ano, esperado):
        assert sinan.situacao_do_ano("VIOL", ano) == esperado

    def test_a_situacao_vai_para_o_csv(self, sinan, tmp_path):
        tabelas = roda(sinan, [
            (quadro([registro()]), "ACBI", 22),
            (quadro([registro()]), "ACBI", 23),
        ], tmp_path)
        por_ano = {l["ano"]: l["situacao"] for l in tabelas["sinan_por_ano.csv"]}
        assert por_ano == {"2022": "final", "2023": "preliminar"}

    @pytest.mark.parametrize("nome,esperado", [
        ("ACBIBR19.dbc", ("ACBI", 19)), ("ACGRBR25.dbc", ("ACGR", 25)),
        ("LERDBR21.DBC", ("LERD", 21)), ("VIOLBR24.dbc", ("VIOL", 24)),
        ("MENTBR19.dbc", ("MENT", 19)),
    ])
    def test_identifica_o_arquivo(self, sinan, nome, esperado):
        assert sinan.identifica_arquivo(nome) == esperado

    @pytest.mark.parametrize("nome", ["PFCE2608.dbc", "qualquer.dbc",
                                      "ACBI.dbc", "leia-me.txt"])
    def test_nome_fora_do_padrao(self, sinan, nome):
        assert sinan.identifica_arquivo(nome) is None

    def test_o_ano_vira_quatro_digitos(self, sinan):
        assert sinan.ano_completo(19) == 2019
        assert sinan.ano_completo(25) == 2025


# --------------------------------------------------------------------------
# Coluna ausente
# --------------------------------------------------------------------------


class TestColunaAusente:
    def test_avisa_e_segue(self, sinan, tmp_path):
        """MENT de 2020 pode faltar coluna: avisa, não quebra."""
        sem_raca = [c for c in COLUNAS if c != "CS_RACA"]
        q = pd.DataFrame([[c for i, c in enumerate(registro())
                           if COLUNAS[i] != "CS_RACA"]], columns=sem_raca)
        tabelas = roda(sinan, [(q, "MENT", 20)], tmp_path)
        assert tabelas["sinan_por_ano.csv"][0]["notificacoes"] == "1"
        assert tabelas["sinan_por_raca.csv"] == []
        assert "MENT20: CS_RACA" in tabelas["sinan_resumo.txt"]

    def test_sem_o_cbo_so_conta_o_total(self, sinan, tmp_path):
        """Sem ocupação não há recorte; o total do agravo ainda serve."""
        q = pd.DataFrame([["F", "4", "4035", "23", "1"]],
                         columns=[c for c in COLUNAS if c != "ID_OCUPA_N"])
        tabelas = roda(sinan, [(q, "ACBI", 19)], tmp_path)
        assert tabelas["sinan_por_ano.csv"] == []
        assert "ACBI19: ID_OCUPA_N" in tabelas["sinan_resumo.txt"]

    def test_sem_coluna_nenhuma_faltando_o_resumo_diz_isso(self, sinan,
                                                           tmp_path):
        tabelas = roda(sinan, [(quadro([registro()]), "ACBI", 19)], tmp_path)
        assert "nenhuma: todos os arquivos tinham todas." in (
            tabelas["sinan_resumo.txt"])

    def test_varias_colunas_faltando_saem_juntas(self, sinan, tmp_path):
        q = pd.DataFrame([["223505", "4035"]], columns=["ID_OCUPA_N",
                                                        "NU_IDADE_N"])
        tabelas = roda(sinan, [(q, "LERD", 19)], tmp_path)
        resumo = tabelas["sinan_resumo.txt"]
        for coluna in ("CS_SEXO", "CS_RACA", "SG_UF_NOT", "EVOLUCAO"):
            assert coluna in resumo


# --------------------------------------------------------------------------
# UF: código IBGE -> sigla
# --------------------------------------------------------------------------


class TestUf:
    """`SG_UF_NOT` traz o código IBGE de 2 dígitos, apesar do nome."""

    @pytest.mark.parametrize("codigo,sigla", [
        ("35", "SP"), ("31", "MG"), ("43", "RS"), ("23", "CE"), ("11", "RO"),
        ("53", "DF"), (35, "SP"), ("35.0", "SP"), (" 23 ", "CE"),
    ])
    def test_converte(self, sinan, codigo, sigla):
        assert sinan.sigla_da_uf(codigo) == sigla

    @pytest.mark.parametrize("codigo", ["", None, "99", "00", "XX"])
    def test_codigo_desconhecido_vira_vazio(self, sinan, codigo):
        assert sinan.sigla_da_uf(codigo) == ""

    def test_reusa_o_mapa_do_projeto(self, sinan):
        """Nenhuma tabela nova: vem do cnes_agregados, que inverte o
        cnpj_layout."""
        from cnes_agregados import CODIGO_IBGE_PARA_UF

        assert sinan.CODIGO_IBGE_PARA_UF is CODIGO_IBGE_PARA_UF
        assert len(CODIGO_IBGE_PARA_UF) == 27
        fonte = SCRIPT.read_text(encoding="utf-8")
        assert "CODIGO_IBGE_PARA_UF = {" not in fonte, (
            "mapa de UF recriado em vez de importado")

    def test_o_csv_traz_codigo_e_sigla(self, sinan, tmp_path):
        tabelas = roda(sinan, [(quadro([
            registro(uf="35"), registro(uf="23"),
        ]), "ACBI", 19)], tmp_path)
        linhas = {l["uf"]: l["uf_codigo"] for l in tabelas["sinan_por_uf.csv"]}
        assert linhas == {"SP": "35", "CE": "23"}

    def test_uf_desconhecida_aparece_no_resumo(self, sinan, tmp_path):
        tabelas = roda(sinan, [(quadro([registro(uf="99")]), "ACBI", 19)],
                       tmp_path)
        assert "Códigos de UF fora da tabela do IBGE" in (
            tabelas["sinan_resumo.txt"])
        assert "99: 1" in tabelas["sinan_resumo.txt"]

    def test_uf_vazia_nao_vira_uf_desconhecida(self, sinan, tmp_path):
        """Vazio é ausência de dado, não código estranho."""
        tabelas = roda(sinan, [(quadro([registro(uf="")]), "ACBI", 19)],
                       tmp_path)
        assert "Códigos de UF fora da tabela" not in tabelas["sinan_resumo.txt"]
        assert tabelas["sinan_por_uf.csv"][0]["uf"] == "Sem informação"


# --------------------------------------------------------------------------
# VIOL não tem evolução
# --------------------------------------------------------------------------


class TestVoilSemEvolucao:
    """EVOLUCAO vazio em 99,9% das notificações do VIOL (inspeção de 22/12).

    Publicar distribuição a partir de 0,1% das linhas daria uma tabela que
    parece dado e não é.
    """

    COLUNAS_VIOL = COLUNAS + ["REL_TRAB"]

    def test_o_viol_nao_gera_evolucao(self, sinan, tmp_path):
        q = quadro([registro() + ["1"], registro(evolucao="") + ["1"]],
                   self.COLUNAS_VIOL)
        tabelas = roda(sinan, [(q, "VIOL", 24)], tmp_path)
        assert tabelas["sinan_evolucao.csv"] == []
        assert tabelas["sinan_por_ano.csv"][0]["notificacoes"] == "2"

    def test_o_resumo_diz_que_e_campo_nao_preenchido(self, sinan, tmp_path):
        q = quadro([registro() + ["1"]], self.COLUNAS_VIOL)
        tabelas = roda(sinan, [(q, "VIOL", 24)], tmp_path)
        resumo = tabelas["sinan_resumo.txt"]
        assert "EVOLUCAO em VIOL: campo não preenchido na base" in resumo
        assert "Campos não preenchidos na base" in resumo

    def test_nao_aparece_mais_como_conferir(self, sinan, tmp_path):
        """Antes de 22/12 saía em "A conferir"; não é isso.

        Só a seção "A conferir" é olhada: o VIOL segue citado adiante, na
        leitura dos números, porque fecha um ano depois dos outros.
        """
        q = quadro([registro() + ["1"]], self.COLUNAS_VIOL)
        tabelas = roda(sinan, [(q, "VIOL", 24)], tmp_path)
        resumo = tabelas["sinan_resumo.txt"]
        inicio = resumo.index("A conferir no dicionário")
        fim = resumo.index("Leitura dos números", inicio)
        secao = resumo[inicio:fim]
        assert "VIOL" not in secao, secao
        assert "nenhum código fora das tabelas" in secao

    def test_os_outros_agravos_continuam_com_evolucao(self, sinan, tmp_path):
        tabelas = roda(sinan, [
            (quadro([registro(evolucao="1")]), "ACBI", 19),
            (quadro([registro(evolucao="2")]), "ACGR", 19),
            (quadro([registro(evolucao="3")]), "LERD", 19),
            (quadro([registro(evolucao="4")]), "MENT", 19),
        ], tmp_path)
        rotulos = {l["agravo"]: l["evolucao"]
                   for l in tabelas["sinan_evolucao.csv"]}
        assert rotulos == {
            "ACBI": "Alta com conversão sorológica",
            "ACGR": "Incapacidade temporária",
            "LERD": "Incapacidade temporária",
            "MENT": "Incapacidade permanente parcial",
        }

    @pytest.mark.parametrize("agravo,codigos", [
        ("ACBI", ["1", "2", "3", "4", "5", "6", "9"]),
        ("ACGR", ["1", "2", "3", "4", "5", "6", "7", "9"]),
        ("LERD", ["1", "2", "3", "4", "5", "6", "7", "8", "9"]),
        ("MENT", ["1", "2", "3", "4", "5", "6", "7", "8", "9"]),
    ])
    def test_as_escalas_reais_estao_cobertas(self, sinan, agravo, codigos):
        """As escalas vistas nos arquivos reais: nenhum código sai cru."""
        tabela = sinan.EVOLUCAO_POR_AGRAVO[agravo]
        assert sorted(tabela) == sorted(codigos), agravo
        for codigo in codigos:
            rotulo, duvida = sinan.rotula(codigo, tabela, agravo)
            assert not duvida, f"{agravo} {codigo} saiu como dúvida"

    def test_o_viol_nao_esta_na_tabela_de_evolucao(self, sinan):
        assert "VIOL" not in sinan.EVOLUCAO_POR_AGRAVO
        assert not sinan.tem_evolucao("VIOL")
        assert sinan.tem_evolucao("ACBI")


# --------------------------------------------------------------------------
# Completude da ocupação
# --------------------------------------------------------------------------


class TestCompletude:
    COLUNAS_VIOL = COLUNAS + ["REL_TRAB"]

    def test_conta_sem_ocupacao_e_percentual(self, sinan, tmp_path):
        tabelas = roda(sinan, [(quadro([
            registro(), registro(cbo=""), registro(cbo="999991"),
            registro(cbo="XXX"),
        ]), "ACBI", 19)], tmp_path)
        linha = tabelas["sinan_completude.csv"][0]
        assert linha["total_notificacoes"] == "4"
        assert linha["sem_ocupacao"] == "3"
        assert linha["pct_sem_ocupacao"] == "75.0"

    def test_cbo_valido_fora_do_recorte_nao_e_sem_ocupacao(self, sinan,
                                                           tmp_path):
        """999999 é ocupação informada, só não é de enfermagem."""
        tabelas = roda(sinan, [(quadro([
            registro(), registro(cbo="515105"),
        ]), "ACBI", 19)], tmp_path)
        linha = tabelas["sinan_completude.csv"][0]
        assert linha["sem_ocupacao"] == "0"

    def test_no_viol_a_completude_e_sobre_rel_trab_1(self, sinan, tmp_path):
        """O denominador tem de ser o mesmo do resto do VIOL."""
        q = quadro([
            registro() + ["1"], registro(cbo="") + ["1"],
            registro(cbo="") + ["2"], registro(cbo="") + ["2"],
        ], self.COLUNAS_VIOL)
        tabelas = roda(sinan, [(q, "VIOL", 24)], tmp_path)
        linha = tabelas["sinan_completude.csv"][0]
        assert linha["total_notificacoes"] == "2"
        assert linha["sem_ocupacao"] == "1"
        assert linha["pct_sem_ocupacao"] == "50.0"

    def test_uma_linha_por_agravo_e_ano(self, sinan, tmp_path):
        tabelas = roda(sinan, [
            (quadro([registro()]), "ACBI", 19),
            (quadro([registro()]), "ACBI", 20),
            (quadro([registro()]), "ACGR", 19),
        ], tmp_path)
        chaves = {(l["agravo"], l["ano"])
                  for l in tabelas["sinan_completude.csv"]}
        assert chaves == {("ACBI", "2019"), ("ACBI", "2020"), ("ACGR", "2019")}

    def test_traz_a_situacao_da_base(self, sinan, tmp_path):
        tabelas = roda(sinan, [
            (quadro([registro()]), "ACBI", 22),
            (quadro([registro()]), "ACBI", 23),
        ], tmp_path)
        situacoes = {l["ano"]: l["situacao"]
                     for l in tabelas["sinan_completude.csv"]}
        assert situacoes == {"2022": "final", "2023": "preliminar"}

    def test_o_resumo_aponta_para_a_completude(self, sinan, tmp_path):
        tabelas = roda(sinan, [(quadro([registro()]), "ACBI", 19)], tmp_path)
        assert "sinan_completude.csv" in tabelas["sinan_resumo.txt"]

    def test_sao_sete_csvs(self, sinan, tmp_path):
        tabelas = roda(sinan, [(quadro([registro()]), "ACBI", 19)], tmp_path)
        csvs = [n for n in tabelas if n.endswith(".csv")]
        assert len(csvs) == 7, sorted(csvs)
