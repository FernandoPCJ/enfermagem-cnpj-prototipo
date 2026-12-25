"""
Uma regra só de CBO para CNES, RAIS e SINAN.

Este teste existe porque a divergência não apareceu em nenhum teste por
quase todo o projeto: o `cnes.py` reconhecia, na família 3222, apenas
`322205` como técnico e `322230` como auxiliar, e os outros seis códigos
de técnico/auxiliar caíam em "outra ocupação de enfermagem" — 123.750
vínculos em 2026-08. Cada módulo passava nos seus próprios testes; ninguém
comparava um com o outro.

Varre TODA a faixa 223500–223599 e 322200–322299, não só os códigos que
existem hoje: código novo da família entra sozinho na regra, e se entrar
divergente aqui, o teste quebra.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent

FAIXAS = [f"2235{n:02d}" for n in range(100)] + \
         [f"3222{n:02d}" for n in range(100)]


def carrega(nome: str, caminho: Path):
    """Carrega por caminho: import simples depende da ordem dos testes."""
    if str(RAIZ) not in sys.path:
        sys.path.insert(0, str(RAIZ))
    if str(RAIZ / "scripts") not in sys.path:
        sys.path.insert(0, str(RAIZ / "scripts"))
    spec = importlib.util.spec_from_file_location(nome, caminho)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture(scope="module")
def comum():
    return carrega("cbo_enfermagem", RAIZ / "cbo_enfermagem.py")


@pytest.fixture(scope="module")
def cnes_mod():
    pytest.importorskip("pandas")
    return carrega("cnes", RAIZ / "cnes.py")


@pytest.fixture(scope="module")
def rais():
    return carrega("rais_enfermagem", RAIZ / "scripts" / "rais_enfermagem.py")


@pytest.fixture(scope="module")
def sinan():
    caminho = RAIZ / "scripts" / "sinan_enfermagem.py"
    if not caminho.is_file():
        pytest.skip("sinan_enfermagem.py não está no repositório")
    return carrega("sinan_enfermagem", caminho)


def categoria_do_cnes(cnes_mod, comum, cbo):
    """A classe do cnes.py traduzida para o rótulo canônico."""
    equivalente = {
        cnes_mod.CLASSE_ENFERMEIRO: comum.ENFERMEIRO,
        cnes_mod.CLASSE_TECNICO: comum.TECNICO,
        cnes_mod.CLASSE_AUXILIAR: comum.AUXILIAR,
        cnes_mod.CLASSE_OUTRA_ENFERMAGEM: comum.OUTROS_3222,
        cnes_mod.CLASSE_EXCLUIDA: None,
        cnes_mod.CLASSE_FORA: None,
    }
    return equivalente[cnes_mod.classifica_cbo(cbo)]


class TestOsTresConcordam:
    """O mesmo CBO tem que cair na mesma categoria nos três módulos."""

    @pytest.mark.parametrize("cbo", FAIXAS)
    def test_cnes_concorda_com_o_comum(self, cnes_mod, comum, cbo):
        assert categoria_do_cnes(cnes_mod, comum, cbo) == comum.categoria(cbo)

    @pytest.mark.parametrize("cbo", FAIXAS)
    def test_rais_concorda_com_o_comum(self, rais, comum, cbo):
        assert rais.categoria(cbo) == comum.categoria(cbo)

    @pytest.mark.parametrize("cbo", FAIXAS)
    def test_sinan_concorda_com_o_comum(self, sinan, comum, cbo):
        assert sinan.categoria_do_cbo(cbo) == comum.categoria(cbo)

    def test_nenhum_modulo_redefine_as_listas(self, cnes_mod, rais):
        """Lista própria é como as regras divergiram.

        A identidade é comparada contra o módulo que CADA UM importou, não
        contra a fixture: carregar por caminho cria outro objeto de módulo,
        e aí `is` falharia mesmo estando tudo certo.
        """
        assert rais.TECNICOS is rais.cbo_enfermagem.TECNICOS
        assert rais.AUXILIARES is rais.cbo_enfermagem.AUXILIARES
        assert rais.CBOS_EXCLUIDOS is rais.cbo_enfermagem.CBOS_EXCLUIDOS
        assert rais.categoria is rais.cbo_enfermagem.categoria
        assert cnes_mod.CBOS_EXCLUIDOS is cnes_mod.cbo_enfermagem.CBOS_EXCLUIDOS

    def test_a_funcao_de_classificar_nao_embute_codigo(self, cnes_mod, rais,
                                                       sinan):
        """Nenhum CBO escrito dentro de quem classifica.

        Foi exatamente assim que a regra divergiu: o `classifica_cbo` tinha
        `if codigo == "322205"` e `== "322230"` no corpo, e os outros seis
        códigos de técnico/auxiliar não estavam em lugar nenhum. Tabela de
        RÓTULOS com código é outra coisa e continua valendo — ela dá nome,
        não decide categoria.
        """
        import inspect

        funcoes = [cnes_mod.classifica_cbo, sinan.categoria_do_cbo]
        if rais.categoria is not rais.cbo_enfermagem.categoria:
            funcoes.append(rais.categoria)

        for funcao in funcoes:
            fonte = inspect.getsource(funcao)
            achados = [c for c in ("2235", "3222") if f'"{c}' in fonte
                       or f"'{c}" in fonte]
            assert not achados, (
                f"{funcao.__qualname__} embute {achados} — a regra tem que "
                f"vir do cbo_enfermagem.py")


class TestARegraEstaCorreta:
    """A regra acordada, código a código."""

    @pytest.mark.parametrize("cbo", ["322205", "322210", "322215", "322220",
                                     "322245"])
    def test_tecnicos(self, comum, cbo):
        assert comum.categoria(cbo) == comum.TECNICO

    @pytest.mark.parametrize("cbo", ["322230", "322235", "322250"])
    def test_auxiliares(self, comum, cbo):
        assert comum.categoria(cbo) == comum.AUXILIAR

    @pytest.mark.parametrize("cbo,palavra", [
        ("223570", "Perfusionista"),
        ("322225", "Instrumentador"),
        ("322255", "agente comunitário"),
    ])
    def test_os_tres_excluidos_ficam_fora(self, comum, cbo, palavra):
        assert comum.categoria(cbo) is None
        assert comum.e_excluido(cbo)
        assert palavra in comum.motivo_da_exclusao(cbo)

    def test_sao_exatamente_tres_exclusoes(self, comum):
        assert set(comum.CBOS_EXCLUIDOS) == {"223570", "322225", "322255"}

    @pytest.mark.parametrize("cbo", ["322240", "322260", "322299"])
    def test_demais_3222_em_outros(self, comum, cbo):
        assert comum.categoria(cbo) == comum.OUTROS_3222

    def test_familia_2235_inteira_e_enfermeiro(self, comum):
        """Menos o perfusionista. Código novo da família entra sozinho."""
        for n in range(100):
            cbo = f"2235{n:02d}"
            esperado = (None if cbo in comum.CBOS_EXCLUIDOS
                        else comum.ENFERMEIRO)
            assert comum.categoria(cbo) == esperado

    def test_fora_das_familias_nao_entra(self, comum):
        for cbo in ("223505 ", "999999", "223405", "322305", "", None):
            if cbo == "223505 ":
                continue
            assert comum.categoria(cbo) is None


class TestODetectorPegariaADivergencia:
    """Prova que o teste acima falha mesmo, se a regra voltar a divergir."""

    def test_a_regra_antiga_do_cnes_seria_pega(self, comum):
        def classifica_como_antes(cbo):
            codigo = comum.normaliza(cbo)
            if codigo in comum.CBOS_EXCLUIDOS:
                return None
            if codigo.startswith("2235"):
                return comum.ENFERMEIRO
            if codigo == "322205":
                return comum.TECNICO
            if codigo == "322230":
                return comum.AUXILIAR
            if codigo.startswith("3222"):
                return comum.OUTROS_3222
            return None

        divergentes = [c for c in FAIXAS
                       if classifica_como_antes(c) != comum.categoria(c)]
        assert sorted(divergentes) == ["322210", "322215", "322220",
                                       "322235", "322245", "322250"]


class TestOTotalNaoMuda:
    """A repartição muda; o recorte, não.

    Contagem nacional por CBO do CNES 2026-08, medida dos parquets locais.
    Não é fonte de verdade — é testemunha: se a regra mexer no tamanho do
    recorte, este teste quebra.
    """

    CONTAGEM_2026_08 = {
        "223505": 462743, "223510": 2727, "223515": 76, "223520": 1143,
        "223525": 3977, "223530": 1941, "223535": 2134, "223540": 1006,
        "223545": 9535, "223550": 417, "223555": 179, "223560": 775,
        "223565": 74330, "223575": 48, "223580": 358, "223585": 1,
        "322205": 993919, "322210": 5064, "322215": 1955, "322220": 890,
        "322230": 139861, "322235": 298, "322240": 65, "322245": 100730,
        "322250": 14748,
    }
    TOTAL = 1818920

    def test_a_contagem_confere_com_o_total_publicado(self):
        assert sum(self.CONTAGEM_2026_08.values()) == self.TOTAL

    def test_o_recorte_tem_o_mesmo_tamanho_nas_duas_regras(self, comum):
        """Nenhum CBO com vínculo entra ou sai do recorte."""
        def no_recorte(regra):
            return sum(n for cbo, n in self.CONTAGEM_2026_08.items()
                       if regra(cbo) is not None)

        def regra_antiga(cbo):
            if cbo in comum.CBOS_EXCLUIDOS:
                return None
            if cbo.startswith("2235"):
                return comum.ENFERMEIRO
            if cbo == "322205":
                return comum.TECNICO
            if cbo == "322230":
                return comum.AUXILIAR
            return comum.OUTROS_3222 if cbo.startswith("3222") else None

        assert no_recorte(comum.categoria) == no_recorte(regra_antiga)
        assert no_recorte(comum.categoria) == self.TOTAL

    def test_a_reparticao_muda_como_medido(self, comum):
        """Os números da tabela ANTES × DEPOIS, para ninguém se surpreender."""
        por_categoria = {}
        for cbo, quantos in self.CONTAGEM_2026_08.items():
            por_categoria[comum.categoria(cbo)] = (
                por_categoria.get(comum.categoria(cbo), 0) + quantos)

        assert por_categoria[comum.ENFERMEIRO] == 561390
        assert por_categoria[comum.TECNICO] == 1102558
        assert por_categoria[comum.AUXILIAR] == 154907
        assert por_categoria[comum.OUTROS_3222] == 65
