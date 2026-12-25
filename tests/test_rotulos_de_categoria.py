"""
Um rótulo só de categoria em todas as abas.

Existe porque a aba CNES mostrava "ENFERMEIRO / TECNICO / AUXILIAR" —
as constantes cruas do cnes.py — enquanto RAIS, SINAN e Anvisa mostravam
"Enfermeiro / Técnico de enfermagem / Auxiliar de enfermagem". Os rótulos
acentuados estavam copiados em quatro módulos; a aba que não tinha cópia
foi a que divergiu. Mesmo acidente da regra de CBO, de novo.

Separação que este arquivo protege:

    valor de dado  — o que está gravado nos CSV e parquet já publicados
                     ("TECNICO" no CNES, "Tecnico de enfermagem" na RAIS).
                     Mudar exigiria regerar publicado/.
    rótulo         — o que o usuário lê. Só apresentação.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

APP = RAIZ / "app.py"

import cbo_enfermagem  # noqa: E402

ESPERADOS = ("Enfermeiro", "Técnico de enfermagem", "Auxiliar de enfermagem")


@pytest.fixture(scope="module")
def arvore() -> ast.Module:
    return ast.parse(APP.read_text(encoding="utf-8"))


class TestAFonteUnica:
    def test_os_tres_rotulos(self):
        assert cbo_enfermagem.ORDEM_DOS_ROTULOS == ESPERADOS

    def test_traduz_a_categoria(self):
        assert cbo_enfermagem.rotulo(
            cbo_enfermagem.TECNICO) == "Técnico de enfermagem"

    def test_valor_desconhecido_passa_inteiro(self):
        """Dado inesperado aparece como veio, em vez de sumir do gráfico."""
        assert cbo_enfermagem.rotulo("Zebra") == "Zebra"

    def test_o_valor_de_dado_nao_mudou(self):
        """Está gravado em publicado/: mudar exigiria regerar tudo."""
        assert cbo_enfermagem.TECNICO == "Tecnico de enfermagem"
        assert cbo_enfermagem.AUXILIAR == "Auxiliar de enfermagem"
        assert cbo_enfermagem.ENFERMEIRO == "Enfermeiro"


class TestTodosOsModulosUsamAFonte:
    """Nenhum módulo pode ter a sua própria cópia dos rótulos."""

    def test_cnes(self):
        import cnes

        assert [cnes.rotulo_da_classe(c) for c in
                (cnes.CLASSE_ENFERMEIRO, cnes.CLASSE_TECNICO,
                 cnes.CLASSE_AUXILIAR)] == list(ESPERADOS)

    def test_a_classe_do_cnes_continua_crua(self):
        """O parquet publicado tem "TECNICO": o rótulo é só da tela."""
        import cnes

        assert cnes.CLASSE_TECNICO == "TECNICO"

    def test_rais(self):
        import rais_agregados

        assert [rais_agregados.ROTULOS[c] for c in
                rais_agregados.CATEGORIAS_PRINCIPAIS] == list(ESPERADOS)

    def test_sinan(self):
        import sinan_agregados

        assert [sinan_agregados.ROTULOS[c] for c in
                sinan_agregados.CATEGORIAS_ENFERMAGEM] == list(ESPERADOS)

    def test_anvisa(self):
        import anvisa_agregados

        assert list(anvisa_agregados.CATEGORIAS_ENFERMAGEM) == list(ESPERADOS)

    def test_nsp_x_cnes(self):
        import importlib.util

        caminho = RAIZ / "scripts" / "nsp_x_cnes.py"
        spec = importlib.util.spec_from_file_location("nsp_x_cnes", caminho)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)

        assert [modulo.ROTULOS[c] for c in modulo.CLASSES] == list(ESPERADOS)

    MODULOS = ("rais_agregados.py", "sinan_agregados.py",
               "anvisa_agregados.py", "scripts/nsp_x_cnes.py", "cnes.py")

    @pytest.mark.parametrize("arquivo", MODULOS)
    def test_nenhum_modulo_escreve_o_rotulo(self, arquivo):
        """O literal acentuado só pode existir no cbo_enfermagem.py.

        Exceção: o cnes.py tem a tabela de RÓTULOS DE CBO, onde
        "Técnico de enfermagem" é o nome da ocupação 322205 na CBO 2002 —
        outra coisa, e legítima.
        """
        caminho = RAIZ / arquivo
        arvore = ast.parse(caminho.read_text(encoding="utf-8"))
        achados = []
        for no in ast.walk(arvore):
            if (isinstance(no, ast.Constant) and isinstance(no.value, str)
                    and no.value in ("Técnico de enfermagem",
                                     "Auxiliar de enfermagem")):
                achados.append(no.value)

        if arquivo == "cnes.py":
            # Só na tabela de CBO, uma vez cada.
            assert achados.count("Técnico de enfermagem") <= 1
            assert achados.count("Auxiliar de enfermagem") <= 1
        else:
            assert not achados, (
                f"{arquivo} escreve o rótulo; use o cbo_enfermagem.py")


class TestNenhumaAbaMostraOutroRotulo:
    """Nenhum gráfico do app pode exibir a categoria crua."""

    CRUS = ("ENFERMEIRO", "TECNICO", "AUXILIAR",
            "OUTRA OCUPAÇÃO DE ENFERMAGEM")

    def test_nenhum_literal_cru_no_app(self, arvore):
        achados = [no.value for no in ast.walk(arvore)
                   if isinstance(no, ast.Constant)
                   and isinstance(no.value, str) and no.value in self.CRUS]
        assert not achados, achados

    def test_nenhum_grafico_desenha_a_coluna_classe(self, arvore):
        """`classe` é o valor cru do parquet: no eixo vai o rótulo.

        Pega x=, y= e color= de qualquer px.*, que é como o rótulo cru
        chegou à tela na aba CNES.
        """
        achados = []
        for no in ast.walk(arvore):
            if not isinstance(no, ast.Call):
                continue
            if getattr(getattr(no.func, "value", None), "id", None) != "px":
                continue
            for kw in no.keywords:
                if (kw.arg in ("x", "y", "color")
                        and isinstance(kw.value, ast.Constant)
                        and kw.value.value == "classe"):
                    achados.append(f"{kw.arg}='classe' em px.{no.func.attr}")
        assert not achados, achados

    def test_a_aba_cnes_traduz_antes_de_desenhar(self, arvore):
        funcao = next((no for no in ast.walk(arvore)
                       if isinstance(no, ast.FunctionDef)
                       and no.name == "_pj_por_classe"), None)
        assert funcao is not None
        assert "rotulo_da_classe" in ast.dump(funcao)

    def test_a_ordem_de_exibicao_e_a_mesma(self, arvore):
        """ORDEM_CATEGORIAS do app tem que bater com a fonte única."""
        for no in arvore.body:
            if (isinstance(no, ast.Assign)
                    and any(getattr(a, "id", "") == "ORDEM_CATEGORIAS"
                            for a in no.targets)):
                valores = [e.value for e in no.value.elts]
                assert valores[:3] == list(ESPERADOS)
                return
        pytest.fail("ORDEM_CATEGORIAS não existe em app.py")
