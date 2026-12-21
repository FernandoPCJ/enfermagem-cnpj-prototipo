"""
A malha das UFs publicada em publicado/geo/.

Baixada da API de malhas do IBGE (v3) em 21/12/2026. Mora em publicado/ e
não em dados/ porque dados/ está no .gitignore e o mapa precisa ir junto
para o Streamlit Cloud — foi o motivo de o mapa não desenhar por lá.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
MALHA = RAIZ / "publicado" / "geo" / "br_uf.geojson"
LAYOUT = RAIZ / "cnpj_layout.py"


def mapa_de_codigos() -> dict[str, str]:
    """UF -> código IBGE, lido do cnpj_layout sem importar o módulo.

    Importar puxaria plotly por tabela; aqui só o dicionário interessa.
    """
    texto = LAYOUT.read_text(encoding="utf-8")
    bloco = texto.split("UF_PARA_CODIGO_IBGE = {")[1].split("}")[0]
    return dict(re.findall(r'"([A-Z]{2})":\s*"(\d{2})"', bloco))


@pytest.fixture(scope="module")
def malha() -> dict:
    if not MALHA.is_file():
        pytest.skip("publicado/geo/br_uf.geojson não está no repositório")
    with MALHA.open(encoding="utf-8") as fh:
        return json.load(fh)


class TestMalhaDasUfs:
    def test_o_arquivo_existe(self):
        assert MALHA.is_file(), f"malha ausente em {MALHA}"

    def test_e_um_feature_collection(self, malha):
        assert malha.get("type") == "FeatureCollection", malha.get("type")

    def test_tem_as_27_ufs(self, malha):
        assert len(malha.get("features", [])) == 27, len(malha.get("features", []))

    def test_toda_feature_tem_codarea_de_dois_digitos(self, malha):
        """`codarea` é a propriedade que o app usa (detecta_chave_geojson)."""
        for i, feature in enumerate(malha["features"]):
            codigo = (feature.get("properties") or {}).get("codarea")
            assert codigo is not None, f"feature {i} sem properties.codarea"
            assert re.fullmatch(r"\d{2}", str(codigo)), (
                f"feature {i}: codarea {codigo!r} não tem 2 dígitos")

    def test_cada_codigo_casa_com_uf_para_codigo_ibge(self, malha):
        """O teste que importa: sem o casamento, o mapa sai vazio."""
        codigos = {str((f.get("properties") or {}).get("codarea"))
                   for f in malha["features"]}
        mapa = mapa_de_codigos()
        assert len(mapa) == 27, f"UF_PARA_CODIGO_IBGE tem {len(mapa)} UFs"
        sobrando = codigos - set(mapa.values())
        assert not sobrando, f"código no geojson sem UF: {sorted(sobrando)}"
        faltando = {uf for uf, c in mapa.items() if c not in codigos}
        assert not faltando, f"UF sem feature na malha: {sorted(faltando)}"

    def test_nao_ha_codigo_repetido(self, malha):
        codigos = [str((f.get("properties") or {}).get("codarea"))
                   for f in malha["features"]]
        assert len(set(codigos)) == len(codigos), "UF repetida na malha"

    def test_toda_feature_tem_geometria(self, malha):
        for i, feature in enumerate(malha["features"]):
            geometria = feature.get("geometry") or {}
            assert geometria.get("type") in ("Polygon", "MultiPolygon"), (
                f"feature {i}: geometria {geometria.get('type')!r}")
            assert geometria.get("coordinates"), f"feature {i} sem coordenadas"

    def test_a_malha_nao_tem_dado_pessoal(self, malha):
        """É geometria pública: só codarea deve existir em properties."""
        for feature in malha["features"]:
            assert set(feature.get("properties") or {}) <= {"codarea"}, (
                sorted(feature.get("properties") or {}))


class TestOAppApontaParaPublicado:
    """dados/ está no .gitignore; o mapa só chega ao Streamlit Cloud em
    publicado/."""

    def _valor_de(self, nome: str):
        arvore = ast.parse((RAIZ / "app.py").read_text(encoding="utf-8"))
        for no in arvore.body:
            if isinstance(no, ast.Assign):
                alvos = [a.id for a in no.targets if isinstance(a, ast.Name)]
                if nome in alvos:
                    return ast.unparse(no.value)
        return None

    def test_a_pasta_geo_e_dentro_de_publicado(self):
        valor = self._valor_de("PASTA_GEO")
        assert valor is not None, "PASTA_GEO não encontrada"
        assert "publicado" in valor, valor
        assert "dados" not in valor, (
            f"PASTA_GEO ainda aponta para dados/: {valor}")

    def test_o_caminho_montado_bate_com_o_arquivo_real(self):
        """Contra PASTA_GEO certa e nome de arquivo trocado."""
        assert "br_uf.geojson" in (self._valor_de("ARQUIVO_GEOJSON") or "")
        assert MALHA.is_file()


# --------------------------------------------------------------------------
# Orientação dos anéis
# --------------------------------------------------------------------------

SCRIPT = RAIZ / "scripts" / "preparar_geojson.py"


def carrega_script():
    """Carrega scripts/preparar_geojson.py como módulo."""
    import importlib.util

    if not SCRIPT.is_file():
        pytest.skip("scripts/preparar_geojson.py não está no repositório")
    spec = importlib.util.spec_from_file_location("preparar_geojson", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture(scope="module")
def preparar():
    return carrega_script()


def aneis(colecao):
    """(codarea, índice do polígono, índice do anel, anel) de tudo."""
    for feature in colecao.get("features", []):
        codigo = (feature.get("properties") or {}).get("codarea", "?")
        geometria = feature.get("geometry") or {}
        tipo = geometria.get("type")
        if tipo == "Polygon":
            poligonos = [geometria["coordinates"]]
        elif tipo == "MultiPolygon":
            poligonos = geometria["coordinates"]
        else:
            continue
        for p, poligono in enumerate(poligonos):
            for i, anel in enumerate(poligono):
                yield codigo, p, i, anel


def area_com_sinal(anel) -> float:
    """Shoelace com x=longitude, y=latitude. Positiva = anti-horário."""
    soma = 0.0
    for (x1, y1), (x2, y2) in zip(anel, anel[1:]):
        soma += x1 * y2 - x2 * y1
    return soma / 2


class TestOrientacaoDosAneis:
    """O d3 (e portanto o Plotly) quer o anel externo HORÁRIO.

    A malha do IBGE vem na convenção do RFC 7946 (externo anti-horário). Com
    ela crua, o d3 lê o polígono como o complemento dele mesmo: pinta o
    retângulo inteiro e deixa só o contorno do estado à mostra — o mapa "do
    avesso" de 21/12/2026. Daí o scripts/preparar_geojson.py.
    """

    def test_todo_anel_externo_esta_no_sentido_horario(self, malha):
        errados = [f"codarea {cod}, polígono {p}: área {area_com_sinal(anel):+.4f}"
                   for cod, p, i, anel in aneis(malha)
                   if i == 0 and area_com_sinal(anel) >= 0]
        assert not errados, (
            "anel externo anti-horário (mapa sai do avesso): "
            + "; ".join(errados[:5]))

    def test_todo_buraco_esta_no_sentido_anti_horario(self, malha):
        errados = [f"codarea {cod}, polígono {p}, anel {i}"
                   for cod, p, i, anel in aneis(malha)
                   if i > 0 and area_com_sinal(anel) <= 0]
        assert not errados, "buraco horário: " + "; ".join(errados[:5])

    def test_o_conferidor_do_script_nao_acha_problema(self, malha, preparar):
        """A checagem do próprio script, sobre o arquivo publicado."""
        assert preparar.confere(malha) == []

    def test_todo_anel_continua_fechado(self, malha):
        """Inverter a lista preserva o fechamento; este teste garante isso."""
        for cod, p, i, anel in aneis(malha):
            assert anel[0] == anel[-1], f"codarea {cod}, anel {i} não fecha"

    def test_todo_anel_tem_pontos_suficientes(self, malha):
        for cod, p, i, anel in aneis(malha):
            assert len(anel) >= 4, f"codarea {cod}, anel {i}: {len(anel)} pontos"


class TestScriptDeOrientacao:
    def test_inverte_o_anel_anti_horario(self, preparar):
        """Quadrado anti-horário vira horário."""
        anti = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]
        assert area_com_sinal(anti) > 0
        novo, mudou = preparar.orienta(anti, quer_horario=True)
        assert mudou
        assert area_com_sinal(novo) < 0
        assert novo[0] == novo[-1]

    def test_nao_mexe_no_que_ja_esta_certo(self, preparar):
        horario = [[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]
        assert area_com_sinal(horario) < 0
        novo, mudou = preparar.orienta(horario, quer_horario=True)
        assert not mudou
        assert novo == horario

    def test_o_buraco_vai_para_anti_horario(self, preparar):
        """Polígono com buraco: externo horário, buraco anti-horário."""
        externo = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]          # anti
        buraco = [[0.2, 0.2], [0.2, 0.8], [0.8, 0.8], [0.8, 0.2], [0.2, 0.2]]
        corrigido, mudados = preparar.corrige_poligono([externo, buraco])
        assert mudados == 2
        assert area_com_sinal(corrigido[0]) < 0, "externo deveria ser horário"
        assert area_com_sinal(corrigido[1]) > 0, "buraco deveria ser anti-horário"

    def test_multipolygon_e_tratado_por_poligono(self, preparar):
        anti = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]
        geometria = {"type": "MultiPolygon", "coordinates": [[anti], [anti]]}
        assert preparar.corrige_geometria(geometria) == 2
        for poligono in geometria["coordinates"]:
            assert area_com_sinal(poligono[0]) < 0

    def test_geometria_desconhecida_nao_quebra(self, preparar):
        geometria = {"type": "Point", "coordinates": [0, 0]}
        assert preparar.corrige_geometria(geometria) == 0

    def test_o_conferidor_acha_o_anel_errado(self, preparar):
        anti = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]
        colecao = {"features": [{
            "properties": {"codarea": "99"},
            "geometry": {"type": "Polygon", "coordinates": [anti]}}]}
        problemas = preparar.confere(colecao)
        assert len(problemas) == 1
        assert "99" in problemas[0] and "anti-horário" in problemas[0]

    def test_e_idempotente(self, preparar, tmp_path):
        """Rodar duas vezes dá exatamente o mesmo arquivo."""
        import shutil
        import subprocess

        if not MALHA.is_file():
            pytest.skip("malha ausente")
        copia = tmp_path / "br_uf.geojson"
        shutil.copy(MALHA, copia)

        def roda():
            return subprocess.run(
                [sys.executable, str(SCRIPT), "--arquivo", str(copia)],
                capture_output=True, text=True, cwd=str(RAIZ))

        primeira = roda()
        assert primeira.returncode == 0, primeira.stderr
        depois_da_primeira = copia.read_bytes()

        segunda = roda()
        assert segunda.returncode == 0, segunda.stderr
        assert copia.read_bytes() == depois_da_primeira, (
            "a segunda rodada mudou o arquivo: não é idempotente")

    def test_corrigir_so_muda_a_ordem_dos_pontos(self, preparar):
        """Nenhum ponto é criado, removido ou alterado."""
        if not MALHA.is_file():
            pytest.skip("malha ausente")
        with MALHA.open(encoding="utf-8") as fh:
            colecao = json.load(fh)
        antes = sorted(tuple(map(tuple, anel))
                       for _, _, _, anel in aneis(colecao))
        preparar.corrige(colecao)
        depois = sorted(tuple(map(tuple, anel))
                        for _, _, _, anel in aneis(colecao))
        assert [sorted(a) for a in antes] == [sorted(d) for d in depois]

    def test_preserva_as_properties(self, preparar):
        if not MALHA.is_file():
            pytest.skip("malha ausente")
        with MALHA.open(encoding="utf-8") as fh:
            colecao = json.load(fh)
        antes = [f["properties"] for f in colecao["features"]]
        preparar.corrige(colecao)
        assert [f["properties"] for f in colecao["features"]] == antes


class TestEnquadramentoDoMapa:
    """`fitbounds="locations"` enquadra só o Brasil.

    O `scope="south america"` convive com ele: pela documentação do Plotly, um
    escopo diferente de "world" não desliga o auto-fit — quem desliga é
    informar center.lon, center.lat ou projection.scale, que o app não informa.
    """

    def test_o_mapa_chama_update_geos_com_fitbounds(self):
        arvore = ast.parse((RAIZ / "app.py").read_text(encoding="utf-8"))
        achou = False
        for no in ast.walk(arvore):
            if (isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Attribute)
                    and no.func.attr == "update_geos"):
                argumentos = {kw.arg: getattr(kw.value, "value", None)
                              for kw in no.keywords}
                if argumentos.get("fitbounds") == "locations":
                    assert argumentos.get("visible") is False, argumentos
                    achou = True
        assert achou, 'falta fig.update_geos(fitbounds="locations", visible=False)'

    def test_o_app_nao_fixa_centro_nem_escala(self):
        """Qualquer um dos três desligaria o auto-fit."""
        texto = (RAIZ / "app.py").read_text(encoding="utf-8")
        for atributo in ("center_lon", "center_lat", "projection_scale"):
            assert atributo not in texto, (
                f"{atributo} desliga o fitbounds")

    def test_so_existe_um_mapa_no_app(self):
        """Se entrar outro, ele precisa do mesmo enquadramento."""
        texto = (RAIZ / "app.py").read_text(encoding="utf-8")
        assert texto.count("px.choropleth(") == 1
        for outro in ("px.scatter_geo", "px.choropleth_mapbox",
                      "px.scatter_mapbox", "px.density_mapbox", "px.choropleth_map"):
            assert outro not in texto, f"mapa novo sem enquadramento: {outro}"
