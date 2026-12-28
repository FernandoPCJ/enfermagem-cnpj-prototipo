"""
Dependências declaradas e separadas.

Existe porque o `tic_saude.py` quebrou com `ModuleNotFoundError: openpyxl`
numa venv recém-criada: a biblioteca era usada por um script e não estava
em arquivo de requisitos nenhum.

Duas regras, nos dois sentidos:

  1. O que os SCRIPTS importam tem que estar no requirements-dev.txt.
  2. O que o APP importa não pode depender do requirements-dev.txt — senão
     o deploy no Streamlit Cloud quebra, porque lá só o requirements.txt é
     instalado.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
REQUISITOS = RAIZ / "requirements.txt"
REQUISITOS_DEV = RAIZ / "requirements-dev.txt"

# Pacotes de terceiros cujo nome de import difere do nome no PyPI.
NOME_NO_PYPI = {"datasus_dbc": "datasus-dbc"}

# Tudo que não é da biblioteca padrão nem módulo do próprio projeto.
TERCEIROS = {"pandas", "plotly", "streamlit", "pyarrow", "openpyxl",
             "datasus_dbc", "dbfread", "pyreaddbc", "pytest", "numpy"}

# O pyreaddbc é alternativa opcional ao datasus-dbc; o cnes_dbc tenta os
# dois e diz qual usou. Não precisa estar fixado.
OPCIONAIS = {"pyreaddbc"}


def declarados(caminho: Path) -> set[str]:
    nomes = set()
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        limpa = linha.split("#")[0].strip()
        if not limpa or limpa.startswith("-"):
            continue
        nomes.add(re.split(r"[=<>!~\[]", limpa)[0].strip().lower())
    return nomes


def importados(arquivo: Path) -> set[str]:
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
    nomes = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            nomes |= {a.name.split(".")[0] for a in no.names}
        elif isinstance(no, ast.ImportFrom) and no.level == 0 and no.module:
            nomes.add(no.module.split(".")[0])
    return nomes & TERCEIROS


def como_no_pypi(nome: str) -> str:
    return NOME_NO_PYPI.get(nome, nome).lower()


def modulos_do_app() -> list[Path]:
    """O fecho de imports a partir do app.py.

    "Todo .py da raiz" seria o critério errado: o `cnes_dbc.py` mora lá e
    importa os leitores de .dbc, mas é de ingestão — o app nunca o carrega.
    O que vai para o Streamlit Cloud é o que o app.py alcança.
    """
    vistos, fila = set(), [RAIZ / "app.py"]
    while fila:
        arquivo = fila.pop()
        if arquivo in vistos or not arquivo.is_file():
            continue
        vistos.add(arquivo)
        arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
        for no in ast.walk(arvore):
            nomes = []
            if isinstance(no, ast.Import):
                nomes = [a.name.split(".")[0] for a in no.names]
            elif isinstance(no, ast.ImportFrom) and no.level == 0 and no.module:
                nomes = [no.module.split(".")[0]]
            for nome in nomes:
                vizinho = RAIZ / f"{nome}.py"
                if vizinho.is_file():
                    fila.append(vizinho)
    return sorted(vistos)


ARQUIVOS_DO_APP = modulos_do_app()
ARQUIVOS_DE_SCRIPT = sorted((RAIZ / "scripts").glob("*.py"))


class TestOsDoisArquivosExistem:
    def test_requirements(self):
        assert REQUISITOS.is_file()

    def test_requirements_dev(self):
        assert REQUISITOS_DEV.is_file()

    def test_o_dev_inclui_o_de_producao(self):
        """Quem instala o dev não precisa instalar os dois."""
        texto = REQUISITOS_DEV.read_text(encoding="utf-8")
        assert "-r requirements.txt" in texto


class TestScriptsTemAsSuasDependencias:
    @pytest.mark.parametrize("arquivo", ARQUIVOS_DE_SCRIPT,
                             ids=lambda p: p.name)
    def test_tudo_que_o_script_importa_esta_declarado(self, arquivo):
        disponiveis = declarados(REQUISITOS) | declarados(REQUISITOS_DEV)
        faltando = {como_no_pypi(n) for n in importados(arquivo)
                    if n not in OPCIONAIS
                    and como_no_pypi(n) not in disponiveis}
        assert not faltando, (
            f"{arquivo.name} importa {sorted(faltando)}, que não está em "
            f"requirements.txt nem em requirements-dev.txt")

    def test_o_openpyxl_esta_declarado(self):
        """O caso que motivou este arquivo."""
        assert "openpyxl" in declarados(REQUISITOS_DEV)

    def test_os_leitores_de_dbc_estao_declarados(self):
        declaradas = declarados(REQUISITOS_DEV)
        assert "datasus-dbc" in declaradas
        assert "dbfread" in declaradas

    def test_tudo_fixado_em_versao(self):
        """Versão solta reproduz o bug noutra máquina, noutro dia."""
        soltas = [linha.strip() for linha
                  in REQUISITOS_DEV.read_text(encoding="utf-8").splitlines()
                  if linha.strip() and not linha.strip().startswith(("#", "-"))
                  and "==" not in linha]
        assert not soltas, soltas


class TestOAppNaoDependeDoDev:
    """O Streamlit Cloud instala só o requirements.txt."""

    SO_DE_DESENVOLVIMENTO = {"openpyxl", "datasus_dbc", "dbfread",
                             "pyreaddbc", "pytest"}

    @pytest.mark.parametrize("arquivo", ARQUIVOS_DO_APP,
                             ids=lambda p: p.name)
    def test_o_modulo_do_app_nao_importa_lib_de_ingestao(self, arquivo):
        usados = importados(arquivo) & self.SO_DE_DESENVOLVIMENTO
        assert not usados, (
            f"{arquivo.name} importa {sorted(usados)}, que não vai para o "
            f"Streamlit Cloud: o deploy quebraria")

    def test_nenhuma_lib_de_ingestao_no_requirements_de_producao(self):
        indevidas = declarados(REQUISITOS) & {
            "openpyxl", "datasus-dbc", "dbfread", "pyreaddbc", "pytest"}
        assert not indevidas, indevidas

    ABREM_FORMATO_BRUTO = {"read_excel", "load_workbook", "para_dataframe",
                           "decompress"}

    def test_o_app_nao_abre_formato_bruto(self):
        """A razão da separação: o app lê agregado, não planilha nem DBF.

        Vai pela CHAMADA, não pela string: o `cnes.py` monta nomes de
        arquivo .dbc para os scripts usarem, e isso é legítimo — abrir é
        que não.
        """
        achados = []
        for arquivo in ARQUIVOS_DO_APP:
            arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
            for no in ast.walk(arvore):
                if not isinstance(no, ast.Call):
                    continue
                alvo = getattr(no.func, "attr", None) or getattr(
                    no.func, "id", None)
                if alvo in self.ABREM_FORMATO_BRUTO:
                    achados.append(f"{alvo}() em {arquivo.name}")
        assert not achados, achados

    def test_o_fecho_acha_os_modulos_de_verdade(self):
        """Se o fecho vier vazio ou raso, os testes acima não valem nada."""
        nomes = {p.name for p in ARQUIVOS_DO_APP}
        assert {"app.py", "cnes.py", "anvisa_agregados.py"} <= nomes
        assert "cnes_dbc.py" not in nomes, (
            "o app passou a carregar o leitor de .dbc")
