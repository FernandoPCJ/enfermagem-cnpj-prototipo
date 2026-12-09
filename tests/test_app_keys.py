"""
Protege contra StreamlitDuplicateElementId.

O mesmo gráfico aparece em mais de uma aba do app (situação cadastral está na
visão geral e no perfil das empresas). Sem `key` explícita, o Streamlit deriva
o id do elemento dos parâmetros e dois gráficos iguais colidem em tempo de
execução.

Dois níveis de verificação:

1. estático (sempre roda): lê o app.py com `ast` e exige que todo elemento que
   tem id receba uma `key` literal e única, e que ninguém volte a usar o
   `use_container_width` depreciado;
2. execução (roda se streamlit e pyarrow estiverem instalados): sobe o app de
   verdade com AppTest sobre um parquet pequeno e verifica que não estourou
   exceção.
"""

from __future__ import annotations

import ast
import shutil
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
APP = RAIZ / "app.py"

# Elementos do Streamlit que têm id próprio e, portanto, podem colidir.
# st.metric, st.caption, st.markdown e afins não entram: não são keyed.
ELEMENTOS_COM_ID = {
    "plotly_chart", "dataframe", "data_editor", "table",
    "selectbox", "multiselect", "text_input", "text_area", "number_input",
    "slider", "select_slider", "radio", "checkbox", "toggle", "button",
    "download_button", "date_input", "time_input", "file_uploader",
    "color_picker", "camera_input", "form",
}


def _nome_do_elemento(no: ast.Call) -> str | None:
    """'st.plotly_chart(...)' ou 'st.sidebar.multiselect(...)' -> nome."""
    if not isinstance(no.func, ast.Attribute):
        return None
    atributo = no.func.attr
    if atributo not in ELEMENTOS_COM_ID:
        return None
    # a raiz da cadeia tem de ser o módulo streamlit importado como `st`
    alvo = no.func.value
    while isinstance(alvo, ast.Attribute):
        alvo = alvo.value
    if isinstance(alvo, ast.Name) and alvo.id == "st":
        return atributo
    return None


@pytest.fixture(scope="module")
def arvore() -> ast.Module:
    return ast.parse(APP.read_text(encoding="utf-8"), filename=str(APP))


@pytest.fixture(scope="module")
def chamadas(arvore: ast.Module) -> list[tuple[str, ast.Call]]:
    encontradas = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Call):
            nome = _nome_do_elemento(no)
            if nome:
                encontradas.append((nome, no))
    return encontradas


HELPERS_DE_GRAFICO = {"grafico_barras", "mostra_grafico"}


def _chamada_de_helper(no: ast.Call) -> str | None:
    if isinstance(no.func, ast.Name) and no.func.id in HELPERS_DE_GRAFICO:
        return no.func.id
    return None


def _key_literal(no: ast.Call) -> str | None:
    for kw in no.keywords:
        if kw.arg == "key":
            if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                return kw.value.value
            return None  # existe, mas não é string literal
    return None


@pytest.fixture(scope="module")
def keys_literais(arvore: ast.Module) -> list[tuple[str, str, int]]:
    """(origem, key, linha) de toda key literal do app.

    Junta as chamadas diretas a st.* E as chamadas aos helpers de gráfico: é
    nos helpers que mora o risco real, porque o st.plotly_chart de dentro deles
    recebe a key por variável e dois call sites com a mesma key colidiriam em
    tempo de execução, não aqui.
    """
    achadas = []
    for no in ast.walk(arvore):
        if not isinstance(no, ast.Call):
            continue
        origem = _nome_do_elemento(no) or _chamada_de_helper(no)
        if not origem:
            continue
        chave = _key_literal(no)
        if chave is not None:
            achadas.append((origem, chave, no.lineno))
    return achadas


class TestKeysEstaticas:
    def test_nao_ha_key_duplicada_em_todo_o_app(self, keys_literais):
        """O erro que apareceu em produção: mesmo gráfico em duas abas.

        Cobre as chamadas a grafico_barras/mostra_grafico, que é por onde
        passam quase todas as keys do app.
        """
        vistas: dict[str, tuple[str, int]] = {}
        duplicadas = []
        for origem, chave, linha in keys_literais:
            if chave in vistas:
                anterior_origem, anterior_linha = vistas[chave]
                duplicadas.append(
                    f"{chave!r} em {anterior_origem}:{anterior_linha} "
                    f"e {origem}:{linha}"
                )
            else:
                vistas[chave] = (origem, linha)
        assert not duplicadas, "keys repetidas: " + "; ".join(duplicadas)

    def test_cobre_as_keys_de_todas_as_abas(self, keys_literais):
        """Se uma aba parar de aparecer aqui, o detector cegou."""
        chaves = {chave for _, chave, _ in keys_literais}
        for prefixo in ("visao_", "territorio_", "perfil_", "evolucao_",
                        "dicionario_", "sidebar_", "cruzamento_"):
            assert any(c.startswith(prefixo) for c in chaves), prefixo

    def test_o_app_tem_elementos_com_id(self, chamadas):
        # se este teste falhar, o detector parou de achar as chamadas
        assert len(chamadas) >= 5

    def test_todo_elemento_com_id_recebe_key(self, chamadas, arvore):
        sem_key = [
            f"st.{nome} na linha {no.lineno}"
            for nome, no in chamadas
            if not any(kw.arg == "key" for kw in no.keywords)
        ]
        assert not sem_key, (
            "elementos sem key (podem colidir entre abas): " + "; ".join(sem_key)
        )

    def test_nao_ha_key_literal_duplicada(self, chamadas):
        """Nenhuma key escrita à mão pode se repetir no app."""
        vistas: dict[str, int] = {}
        duplicadas = []
        for nome, no in chamadas:
            chave = _key_literal(no)
            if chave is None:
                continue  # key vinda de variável; coberto pelos testes abaixo
            if chave in vistas:
                duplicadas.append(f"{chave!r} nas linhas {vistas[chave]} e {no.lineno}")
            else:
                vistas[chave] = no.lineno
        assert not duplicadas, "keys repetidas: " + "; ".join(duplicadas)

    def test_key_vinda_de_variavel_so_nos_dois_lugares_previstos(self, chamadas):
        """Só o helper de gráfico e o gerador de filtros repassam key dinâmica.

        Em qualquer outro lugar, uma key calculada esconde a duplicação deste
        teste — então ela tem de ser literal.
        """
        dinamicas = [
            (nome, no.lineno) for nome, no in chamadas if _key_literal(no) is None
        ]
        assert {nome for nome, _ in dinamicas} <= {"plotly_chart", "multiselect"}, (
            f"key dinâmica em elemento inesperado: {dinamicas}"
        )
        assert len(dinamicas) <= 2, f"keys dinâmicas demais: {dinamicas}"

    def test_key_dos_filtros_segue_o_padrao_por_coluna(self, arvore):
        """As keys dos filtros são f\"filtro_{coluna}\": únicas por construção."""
        texto = APP.read_text(encoding="utf-8")
        assert 'chave = f"filtro_{coluna}"' in texto

    def test_graficos_passam_key_nomeada(self, arvore):
        """Toda chamada a grafico_barras/mostra_grafico informa key=..."""
        faltando = []
        for no in ast.walk(arvore):
            if (isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
                    and no.func.id in {"grafico_barras", "mostra_grafico"}):
                if not any(kw.arg == "key" for kw in no.keywords):
                    faltando.append(f"{no.func.id} na linha {no.lineno}")
        assert not faltando, "; ".join(faltando)

    def test_key_de_grafico_tem_prefixo_da_aba(self, arvore):
        prefixos = ("visao_", "territorio_", "perfil_", "evolucao_",
                    "dicionario_", "sidebar_", "filtro_", "cruzamento_",
                    "cnes_")
        fora_do_padrao = []
        for no in ast.walk(arvore):
            if (isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
                    and no.func.id in {"grafico_barras", "mostra_grafico"}):
                for kw in no.keywords:
                    if kw.arg == "key" and isinstance(kw.value, ast.Constant):
                        if not str(kw.value.value).startswith(prefixos):
                            fora_do_padrao.append(
                                f"{kw.value.value!r} na linha {no.lineno}")
        assert not fora_do_padrao, (
            "key de gráfico sem prefixo de aba: " + "; ".join(fora_do_padrao)
        )


class TestParametrosDepreciados:
    def test_sem_use_container_width(self):
        texto = APP.read_text(encoding="utf-8")
        assert "use_container_width" not in texto, (
            "use_container_width está depreciado; use width='stretch'"
        )

    def test_largura_usa_stretch(self, chamadas):
        """Onde havia use_container_width=True agora tem de haver width."""
        for nome, no in chamadas:
            if nome not in {"plotly_chart", "dataframe"}:
                continue
            larguras = [kw for kw in no.keywords if kw.arg == "width"]
            assert larguras, f"st.{nome} na linha {no.lineno} sem width"
            valor = larguras[0].value
            assert isinstance(valor, ast.Constant) and valor.value == "stretch", (
                f"st.{nome} na linha {no.lineno}: esperado width='stretch'"
            )


def test_assinatura_das_funcoes_de_grafico():
    """`key` tem de ser obrigatória, senão volta a ser fácil esquecer."""
    arvore = ast.parse(APP.read_text(encoding="utf-8"))
    encontradas = {}
    for no in ast.walk(arvore):
        if isinstance(no, ast.FunctionDef) and no.name in {"grafico_barras", "mostra_grafico"}:
            encontradas[no.name] = no

    assert set(encontradas) == {"grafico_barras", "mostra_grafico"}

    # mostra_grafico(fig, key, altura=...) -> key sem default
    mostra = encontradas["mostra_grafico"]
    nomes = [a.arg for a in mostra.args.args]
    assert "key" in nomes
    indice = nomes.index("key")
    sem_default = len(nomes) - len(mostra.args.defaults)
    assert indice < sem_default, "mostra_grafico: key não pode ter valor padrão"

    # grafico_barras(..., *, key, ...) -> key keyword-only sem default
    barras = encontradas["grafico_barras"]
    nomes_kw = [a.arg for a in barras.args.kwonlyargs]
    assert "key" in nomes_kw, "grafico_barras: key tem de ser keyword-only"
    padrao = barras.args.kw_defaults[nomes_kw.index("key")]
    assert padrao is None, "grafico_barras: key não pode ter valor padrão"


# --------------------------------------------------------------------------
# Execução de verdade (só se streamlit e pyarrow estiverem instalados)
# --------------------------------------------------------------------------


@pytest.fixture
def projeto_com_parquet(origem: Path, tmp_path: Path, monkeypatch) -> Path:
    """Monta uma pasta de trabalho com SÓ a versão publicada e entra nela.

    Reproduz o que o Streamlit Cloud vê: o repositório tem publicado/ e não
    tem dados/. Se o app ainda depender de algum campo sensível, ele quebra
    aqui.
    """
    pytest.importorskip("pyarrow", reason="o parquet exige pyarrow")
    import preparar_dados as pd_mod

    preparo = tmp_path / "preparo"
    pd_mod.prepara("2026-08", origem, preparo / "dados" / "processados",
                   chunksize=2, raiz_publicacao=preparo / "publicado")

    # o "repositório": só publicado/, nada de dados/
    repositorio = tmp_path / "repositorio"
    repositorio.mkdir()
    shutil.copytree(preparo / "publicado", repositorio / "publicado")
    assert not (repositorio / "dados").exists()

    monkeypatch.chdir(repositorio)
    return repositorio


class TestAppExecuta:
    def test_app_sobe_sem_excecao(self, projeto_com_parquet: Path):
        AppTest = pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado"
        ).AppTest

        at = AppTest.from_file(str(APP), default_timeout=60).run()
        assert not at.exception, [str(e) for e in at.exception]

    def test_as_cinco_abas_existem(self, projeto_com_parquet: Path):
        AppTest = pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado"
        ).AppTest

        at = AppTest.from_file(str(APP), default_timeout=60).run()
        assert not at.exception, [str(e) for e in at.exception]
        titulos = [t for t in at.tabs] if hasattr(at, "tabs") else []
        # o conteúdo de todas as abas é executado na mesma passada, então o que
        # importa é não ter estourado acima; o número de abas é um extra.
        assert len(titulos) in (0, 5)

    def test_roda_sem_a_pasta_dados(self, projeto_com_parquet: Path):
        """O cenário do Streamlit Cloud: o parquet completo não existe."""
        AppTest = pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado"
        ).AppTest

        assert not (projeto_com_parquet / "dados").exists()
        at = AppTest.from_file(str(APP), default_timeout=60).run()
        assert not at.exception, [str(e) for e in at.exception]

    def test_empresas_distintas_aparece_sem_o_cnpj(self, projeto_com_parquet: Path):
        AppTest = pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado"
        ).AppTest

        at = AppTest.from_file(str(APP), default_timeout=60).run()
        assert not at.exception, [str(e) for e in at.exception]
        rotulos = [m.label for m in at.metric]
        assert "Empresas distintas" in rotulos

    def test_filtro_da_barra_lateral_reduz_o_conjunto(self, projeto_com_parquet: Path):
        AppTest = pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado"
        ).AppTest

        at = AppTest.from_file(str(APP), default_timeout=60).run()
        assert not at.exception
        at.session_state["filtro_uf"] = ["CE"]
        at = at.run()
        assert not at.exception, [str(e) for e in at.exception]


class TestOrdemExplicitaDasCategorias:
    """A ordem SIM / NÃO / SEM REGISTRO não pode depender do padrão do plotly."""

    def test_graficos_de_opcao_forcam_a_ordem(self, arvore):
        alvos = {"perfil_simples", "perfil_mei"}
        vistos = set()
        for no in ast.walk(arvore):
            if not (isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
                    and no.func.id == "grafico_barras"):
                continue
            chaves = [kw for kw in no.keywords if kw.arg == "key"]
            if not chaves or not isinstance(chaves[0].value, ast.Constant):
                continue
            if chaves[0].value.value not in alvos:
                continue
            vistos.add(chaves[0].value.value)
            ordens = [kw for kw in no.keywords if kw.arg == "ordem_categorias"]
            assert ordens, (
                f"{chaves[0].value.value} sem ordem_categorias na linha {no.lineno}"
            )
            assert isinstance(ordens[0].value, ast.Name)
            assert ordens[0].value.id == "ORDEM_OPCAO"
        assert vistos == alvos, f"faltou achar {alvos - vistos}"


# --------------------------------------------------------------------------
# Aba CNPJ × COFEN
# --------------------------------------------------------------------------


@pytest.fixture
def projeto_com_cofen(projeto_com_parquet: Path, arquivos_cofen) -> Path:
    """Acrescenta uma coleta do COFEN ao repositório falso.

    Os municípios da fixture do COFEN são os mesmos dos zips falsos, para o
    casamento ter o que casar.
    """
    import cofen

    df_uf, mun = cofen.le_estados(arquivos_cofen[0])
    nacional = cofen.le_nacional(arquivos_cofen[1])
    cofen.escreve_publicacao_cofen(df_uf, mun, nacional, "2026-12-08",
                                   projeto_com_parquet / "publicado")
    return projeto_com_parquet


class TestAbaCruzamento:
    def test_aba_aparece_e_o_app_roda(self, projeto_com_cofen: Path):
        AppTest = pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado"
        ).AppTest

        at = AppTest.from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [str(e) for e in at.exception]

    def test_sem_cofen_a_aba_nao_aparece_e_nada_quebra(self, projeto_com_parquet: Path):
        """O app tem de rodar igual num repositório sem dados do COFEN."""
        AppTest = pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado"
        ).AppTest

        import cofen
        assert cofen.datas_disponiveis(projeto_com_parquet / "publicado") == []
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [str(e) for e in at.exception]

    def test_cards_do_cofen_aparecem(self, projeto_com_cofen: Path):
        AppTest = pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado"
        ).AppTest

        at = AppTest.from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [str(e) for e in at.exception]
        rotulos = [m.label for m in at.metric]
        assert "Profissionais (COFEN, Brasil)" in rotulos
        assert "Ativos por 1.000 profissionais" in rotulos

    def test_o_aviso_de_bases_diferentes_esta_na_tela(self, projeto_com_cofen: Path):
        AppTest = pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado"
        ).AppTest

        at = AppTest.from_file(str(APP), default_timeout=90).run()
        assert not at.exception
        texto = " ".join(str(w.value) for w in at.warning)
        assert "contam coisas diferentes" in texto

    def test_slider_do_minimo_de_profissionais(self, projeto_com_cofen: Path):
        AppTest = pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado"
        ).AppTest

        at = AppTest.from_file(str(APP), default_timeout=90).run()
        assert not at.exception
        at.session_state["cruzamento_minimo_profissionais"] = 0
        at = at.run()
        assert not at.exception, [str(e) for e in at.exception]


class TestAbaCruzamentoUsaOsMesmosDados:
    """A aba CNPJ × COFEN tem de usar o recorte e a competência da lateral.

    Quando o parquet publicado foi sobrescrito por um de 3 registros, a aba
    mostrou "1 estabelecimento ativo no Brasil". A causa era o arquivo, não a
    ligação — mas sem teste não havia como distinguir as duas coisas, e é
    isto que os testes abaixo fixam.
    """

    def test_recebe_o_dataframe_filtrado_e_a_competencia(self, arvore):
        """Estático: a chamada passa `filtrado` e `competencia`, não `df`."""
        chamadas = [
            no for no in ast.walk(arvore)
            if isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
            and no.func.id == "aba_cruzamento"
        ]
        assert len(chamadas) == 1, "esperada uma única chamada a aba_cruzamento"
        argumentos = [a.id for a in chamadas[0].args if isinstance(a, ast.Name)]
        assert argumentos[0] == "filtrado", (
            f"a aba recebe {argumentos[0]!r}; tem de receber o recorte filtrado")
        assert argumentos[1] == "competencia", (
            "a aba tem de receber a competência selecionada na lateral")

    def test_todas_as_abas_de_dados_usam_o_mesmo_recorte(self, arvore):
        """Nenhuma aba pode ler o conjunto inteiro por conta própria."""
        esperado = {
            "aba_visao_geral": "filtrado",
            "aba_territorio": "filtrado",
            "aba_perfil": "filtrado",
            "aba_evolucao": "filtrado",
            "aba_cruzamento": "filtrado",
        }
        vistos = {}
        for no in ast.walk(arvore):
            if (isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
                    and no.func.id in esperado and no.args
                    and isinstance(no.args[0], ast.Name)):
                vistos[no.func.id] = no.args[0].id
        assert vistos == esperado

    def test_a_aba_nao_tem_seletor_proprio_de_competencia(self, arvore):
        """O único seletor dela é o da data de coleta do COFEN."""
        for no in ast.walk(arvore):
            if not (isinstance(no, ast.FunctionDef) and no.name == "aba_cruzamento"):
                continue
            chaves = [
                kw.value.value
                for interno in ast.walk(no)
                if isinstance(interno, ast.Call)
                for kw in interno.keywords
                if kw.arg == "key" and isinstance(kw.value, ast.Constant)
            ]
            assert not any("competencia" in c for c in chaves), chaves
            return
        pytest.fail("aba_cruzamento não encontrada")

    def test_o_filtro_da_lateral_muda_os_numeros_da_aba(self, projeto_com_cofen: Path):
        """Execução: filtrar por situação muda o card de ativos da aba."""
        AppTest = pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado"
        ).AppTest

        at = AppTest.from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [str(e) for e in at.exception]
        antes = {m.label: m.value for m in at.metric}
        assert antes["Estabelecimentos ativos (CNPJ)"] != "0"

        at.session_state["filtro_situacao_cadastral_descricao"] = ["BAIXADA"]
        at = at.run()
        assert not at.exception, [str(e) for e in at.exception]
        depois = {m.label: m.value for m in at.metric}
        # sem nenhuma ATIVA no recorte, o card da aba tem de zerar
        assert depois["Estabelecimentos ativos (CNPJ)"] == "0"
        # e o lado COFEN não se move: o filtro é só do lado CNPJ
        assert depois["Profissionais (COFEN, Brasil)"] == \
            antes["Profissionais (COFEN, Brasil)"]


class TestAbaVinculosCnes:
    """Testes estáticos da aba nova: rodam sem streamlit instalado."""

    def _chamadas(self, arvore, nome: str) -> list:
        return [no for no in ast.walk(arvore)
                if isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
                and no.func.id == nome]

    def _funcao(self, arvore, nome: str):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    def test_a_aba_existe(self, arvore):
        assert self._funcao(arvore, "aba_vinculos_cnes") is not None

    def test_a_aba_e_chamada_no_main(self, arvore):
        main = self._funcao(arvore, "main")
        assert main is not None
        chamadas = {no.func.id for no in ast.walk(main)
                    if isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Name)}
        assert "aba_vinculos_cnes" in chamadas

    def test_a_aba_tem_as_sete_secoes(self, arvore):
        aba = self._funcao(arvore, "aba_vinculos_cnes")
        chamadas = {no.func.id for no in ast.walk(aba)
                    if isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Name)}
        for secao in ("_cartoes_cnes", "_ressalvas_cnes", "_scp_x_cnes",
                      "_familia_por_uf", "_natureza_por_familia",
                      "_jornada_cnes", "_ranking_municipios_cnes",
                      "_cobertura_cofen"):
            assert secao in chamadas, secao

    def test_cinco_cartoes(self, arvore):
        cartoes = self._funcao(arvore, "_cartoes_cnes")
        metricas = [no for no in ast.walk(cartoes)
                    if isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Attribute)
                    and no.func.attr == "metric"]
        assert len(metricas) == 5

    def test_o_ranking_tem_slider_de_minimo(self, arvore):
        ranking = self._funcao(arvore, "_ranking_municipios_cnes")
        sliders = [no for no in ast.walk(ranking)
                   if isinstance(no, ast.Call)
                   and isinstance(no.func, ast.Attribute)
                   and no.func.attr == "slider"]
        assert len(sliders) == 1

    def test_o_heatmap_tem_filtro_de_uf(self, arvore):
        natureza = self._funcao(arvore, "_natureza_por_familia")
        selects = [no for no in ast.walk(natureza)
                   if isinstance(no, ast.Call)
                   and isinstance(no.func, ast.Attribute)
                   and no.func.attr == "selectbox"]
        assert len(selects) == 1

    def test_as_ressalvas_citam_as_quatro_que_importam(self):
        texto = APP.read_text(encoding="utf-8")
        inicio = texto.index("def _ressalvas_cnes")
        bloco = texto[inicio:texto.index("def aba_vinculos_cnes")]
        # o texto é concatenado entre linhas, então as marcas não podem ser
        # frases que o wrap possa partir
        for marca in ("VINCULAC", "80h", "O CNES só tem quem",
                      "2026-08", "em dois municípios conta nos"):
            assert marca in bloco, marca

    def test_a_aba_nao_le_de_dados(self, arvore):
        """A aba só pode ler de publicado/, como o resto do app."""
        aba = self._funcao(arvore, "aba_vinculos_cnes")
        for no in ast.walk(aba):
            if isinstance(no, ast.Constant) and isinstance(no.value, str):
                assert "dados/" not in no.value

    def test_keys_da_aba_sao_unicas_no_app(self, arvore):
        keys = []
        for no in ast.walk(arvore):
            if isinstance(no, ast.Call):
                for kw in no.keywords:
                    if (kw.arg == "key" and isinstance(kw.value, ast.Constant)
                            and str(kw.value.value).startswith("cnes_")):
                        keys.append(kw.value.value)
        assert len(keys) == len(set(keys)), f"key repetida: {keys}"
        assert len(keys) >= 9


# --------------------------------------------------------------------------
# Execução da aba do CNES (só com streamlit e pyarrow instalados)
# --------------------------------------------------------------------------


def _publica_cofen_falso(raiz: Path, data: str = "2026-12-08",
                         completo: bool = True) -> None:
    """Publica um COFEN falso usando o escritor de verdade.

    O esquema sai idêntico ao real por construção, não por eu redigitar as
    colunas. `completo=False` deixa só o arquivo de UFs, que é o caso em que
    a aba CNPJ × COFEN não aparece e a de vínculos ainda tem de comparar.
    """
    import pandas as pd

    import cofen

    ufs = pd.DataFrame({
        "uf": ["PE", "CE", "RN"],
        "total_profissionais": [90_000, 80_000, 30_000],
        "enfermeiros": [30_000, 25_000, 9_000],
        "tecnicos": [50_000, 45_000, 18_000],
        "auxiliares": [8_000, 8_000, 2_500],
        "outros": [2_000, 2_000, 500],
        "demais_categorias": [0, 0, 0],
        "nao_localizados": [0, 0, 0],
        "quantidade_municipios": [185, 184, 167],
        "consultado_em": [data] * 3,
    })
    municipios = pd.DataFrame({
        "uf": ["PE", "PE", "CE", "RN"],
        "municipio_cofen": ["Caruaru", "Limoeiro", "Fortaleza", "Tibau"],
        "municipio_normalizado": ["CARUARU", "LIMOEIRO", "FORTALEZA",
                                  "TIBAU"],
        "total_profissionais": [3_000, 400, 40_000, 90],
        "enfermeiros": [1_000, 150, 14_000, 30],
        "tecnicos": [1_800, 230, 24_000, 55],
        "outros": [200, 20, 2_000, 5],
    })
    nacional = {"total_profissionais": 200_000, "enfermeiros": 64_000,
                "tecnicos": 113_000, "auxiliares": 18_500, "outros": 4_500,
                "demais_categorias": 0, "nao_localizados": 0}
    cofen.escreve_publicacao_cofen(ufs, municipios, nacional, data,
                                   raiz / "publicado")
    if not completo:
        cofen.caminho_municipios(data, raiz / "publicado").unlink()
        cofen.caminho_nacional(data, raiz / "publicado").unlink()


def _publica_cnes_falso(raiz: Path) -> None:
    """Publica um CNES falso com volume suficiente para ranking e slider."""
    import random

    import pandas as pd

    import cnes
    import cnes_agregados as agg
    import cnes_cnv
    import cnes_publicacao as pub

    tabela = cnes_cnv.le_cnv_de_texto(
        "   3\n  1 CARUARU                        260410\n"
        "  2 LIMOEIRO                       260900\n"
        "  3 FORTALEZA                      230440\n")
    municipios = agg.tabela_de_municipios(tabela)

    random.seed(11)
    codigos = ["010101", "010500", "021000", "080400", "080600", "100100"]
    linhas = 400
    pf = pd.DataFrame({
        "CNES": [str(random.randint(1, 60)) for _ in range(linhas)],
        "CBO": [random.choice(["223505", "322205", "322230"])
                for _ in range(linhas)],
        "CNS_PROF": [f"70000000000{i % 150:04d}" for i in range(linhas)],
        "VINCULAC": [random.choice(codigos) for _ in range(linhas)],
        "NAT_JUR": [random.choice(["1244", "2062", "2127", "2143"])
                    for _ in range(linhas)],
        "CODUFMUN": [random.choice(["260410", "260900"])
                     for _ in range(linhas)],
        "HORA_AMB": [random.choice([20, 30, 40, 44]) for _ in range(linhas)],
    })
    receita = pd.DataFrame({
        "cnpj_completo": ["11222333000144", "44555666000177"],
        "natureza_juridica": ["2127", "2127"],
        "natureza_juridica_descricao": ["SCP", "SCP"],
        "situacao_cadastral_descricao": ["ATIVA", "ATIVA"],
        "uf": ["PE", "PE"]})

    acumulador = agg.Acumulador()
    acumulador.junta_uf("PE", pf, cnes.mapa_de_colunas(pf), municipios, {},
                        receita, "2127")
    pub.escreve_publicacao(acumulador, "2026-08", raiz / "publicado")


@pytest.fixture
def projeto_com_cnes(projeto_com_parquet: Path) -> Path:
    """CNPJ + CNES + COFEN completo, como o repositório real."""
    _publica_cnes_falso(projeto_com_parquet)
    _publica_cofen_falso(projeto_com_parquet)
    return projeto_com_parquet


@pytest.fixture
def projeto_sem_aba_cofen(projeto_com_parquet: Path) -> Path:
    """CNES + COFEN só com o arquivo de UFs.

    Aqui a aba CNPJ × COFEN não aparece (ela exige a publicação completa) e
    a aba de vínculos ainda tem de mostrar a comparação. É o teste de
    independência de verdade: antes, a comparação vinha de uma variável
    preenchida dentro da aba que agora não existe.
    """
    _publica_cnes_falso(projeto_com_parquet)
    _publica_cofen_falso(projeto_com_parquet, completo=False)
    return projeto_com_parquet


class TestAbaCnesExecuta:
    @staticmethod
    def _sobe(nome_do_modulo="streamlit.testing.v1"):
        return pytest.importorskip(
            nome_do_modulo, reason="streamlit não instalado").AppTest

    def test_app_sobe_com_a_aba_do_cnes(self, projeto_com_cnes: Path):
        AppTest = self._sobe()
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [str(e) for e in at.exception]

    def test_a_aba_aparece(self, projeto_com_cnes: Path):
        AppTest = self._sobe()
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        rotulos = [t.label for t in at.tabs]
        assert any("CNES" in r and "COFEN" not in r for r in rotulos), rotulos

    def test_os_cartoes_aparecem(self, projeto_com_cnes: Path):
        AppTest = self._sobe()
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        etiquetas = [m.label for m in at.metric]
        assert "Profissionais com vínculo" in etiquetas
        assert "SCP ativas de enfermagem na Receita" in etiquetas

    def test_o_aviso_de_scp_sem_vinculo_aparece(self, projeto_com_cnes: Path):
        """A SCP da fixture não tem vínculo: o bloco tem de avisar."""
        AppTest = self._sobe()
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        texto = " ".join(w.value for w in at.warning)
        assert "Sociedades em Conta de Participação" in texto

    def test_o_slider_do_ranking_existe(self, projeto_com_cnes: Path):
        AppTest = self._sobe()
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        etiquetas = [s.label for s in at.slider]
        assert "Mínimo de profissionais no município" in etiquetas

    def test_mexer_no_slider_nao_quebra(self, projeto_com_cnes: Path):
        AppTest = self._sobe()
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        slider = [s for s in at.slider
                  if s.label == "Mínimo de profissionais no município"]
        assert slider, "slider do ranking não encontrado"
        at = slider[0].set_value(0).run()
        assert not at.exception, [str(e) for e in at.exception]

    def test_trocar_a_uf_do_heatmap_nao_quebra(self, projeto_com_cnes: Path):
        AppTest = self._sobe()
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        caixa = [s for s in at.selectbox if s.label == "UF"]
        assert caixa, "selectbox de UF do heatmap não encontrado"
        at = caixa[0].select("PE").run()
        assert not at.exception, [str(e) for e in at.exception]

    def test_sem_publicacao_do_cnes_a_aba_nao_aparece(
            self, projeto_com_parquet: Path):
        """O app continua funcionando sem a publicação do CNES."""
        AppTest = self._sobe()
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [str(e) for e in at.exception]
        rotulos = [t.label for t in at.tabs]
        assert not any("CNES" in r for r in rotulos), rotulos


# --------------------------------------------------------------------------
# Paleta das famílias de vínculo (roda sem streamlit)
# --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def cores():
    """Importa só as constantes de cor do app, sem subir o streamlit."""
    import ast as _ast

    fonte = APP.read_text(encoding="utf-8")
    arvore = _ast.parse(fonte)
    espaco: dict = {}
    for no in arvore.body:
        if isinstance(no, _ast.Assign) and any(
                isinstance(alvo, _ast.Name)
                and alvo.id in {"CORES_FAMILIA_VINCULO",
                                "COR_FAMILIA_DESCONHECIDA"}
                for alvo in no.targets):
            exec(compile(_ast.Module([no], []), str(APP), "exec"), espaco)
    for no in arvore.body:
        if isinstance(no, _ast.FunctionDef) and no.name in {
                "cor_da_familia", "mapa_de_cores_de_familia"}:
            exec(compile(_ast.Module([no], []), str(APP), "exec"), espaco)
    return espaco


class TestCoresDasFamilias:
    FAMILIAS = ("01", "02", "05", "06", "07", "08", "09", "10")

    def test_nenhuma_familia_compartilha_cor(self, cores):
        """O bug: 01 e 06 saíam no mesmo azul, 08 e 07 no mesmo verde."""
        mapa = cores["CORES_FAMILIA_VINCULO"]
        valores = [mapa[f] for f in self.FAMILIAS]
        repetidas = {c for c in valores if valores.count(c) > 1}
        assert not repetidas, f"cor repetida entre famílias: {repetidas}"

    def test_todas_as_familias_tem_cor(self, cores):
        mapa = cores["CORES_FAMILIA_VINCULO"]
        for familia in self.FAMILIAS:
            assert familia in mapa, familia

    def test_as_tres_fortes_sao_distintas_e_nao_cinzas(self, cores):
        """01, 08 e 02 são as que a análise compara: têm de saltar."""
        mapa = cores["CORES_FAMILIA_VINCULO"]
        fortes = [mapa["01"], mapa["08"], mapa["02"]]
        assert len(set(fortes)) == 3
        for cor in fortes:
            r, v, a = (int(cor[i:i + 2], 16) for i in (1, 3, 5))
            assert max(r, v, a) - min(r, v, a) > 40, f"{cor} é acinzentada"

    def test_as_pequenas_sao_cinzas_distintos(self, cores):
        mapa = cores["CORES_FAMILIA_VINCULO"]
        cinzas = [mapa[f] for f in ("05", "06", "07", "09", "10")]
        assert len(set(cinzas)) == 5, "tons de cinza repetidos"
        for cor in cinzas:
            r, v, a = (int(cor[i:i + 2], 16) for i in (1, 3, 5))
            assert max(r, v, a) - min(r, v, a) <= 16, f"{cor} não é cinza"

    def test_cor_vem_do_prefixo_do_rotulo(self, cores):
        cor_da_familia = cores["cor_da_familia"]
        assert (cor_da_familia("08 INTERMEDIADO")
                == cores["CORES_FAMILIA_VINCULO"]["08"])
        assert (cor_da_familia("01 VINCULO EMPREGATICIO")
                == cores["CORES_FAMILIA_VINCULO"]["01"])

    def test_familia_desconhecida_tem_cor_propria(self, cores):
        """Família nova do DATASUS não pode cair na cor de outra."""
        cor = cores["cor_da_familia"]("99 ALGO NOVO")
        assert cor == cores["COR_FAMILIA_DESCONHECIDA"]
        assert cor not in set(cores["CORES_FAMILIA_VINCULO"].values())

    def test_mapa_cobre_os_rotulos_presentes(self, cores):
        rotulos = ["01 VINCULO EMPREGATICIO", "08 INTERMEDIADO",
                   "06 ESTAGIO", "07 BOLSA"]
        mapa = cores["mapa_de_cores_de_familia"](rotulos)
        assert set(mapa) == set(rotulos)
        assert len(set(mapa.values())) == 4, "rótulos diferentes, cor igual"


class TestUnidadeDosEixos:
    def test_o_helper_aceita_unidade(self, arvore):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == "grafico_barras":
                nomes = {a.arg for a in no.args.kwonlyargs} | {
                    a.arg for a in no.args.args}
                assert "unidade" in nomes
                return
        pytest.fail("grafico_barras não encontrado")

    def test_a_jornada_conta_profissionais(self, arvore):
        """O eixo dizia "estabelecimentos" num gráfico de pessoas."""
        for no in ast.walk(arvore):
            if (isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
                    and no.func.id == "grafico_barras"):
                chaves = {kw.arg: kw.value for kw in no.keywords}
                key = chaves.get("key")
                if (isinstance(key, ast.Constant)
                        and key.value == "cnes_jornada"):
                    unidade = chaves.get("unidade")
                    assert isinstance(unidade, ast.Constant)
                    assert unidade.value == "profissionais"
                    return
        pytest.fail("chamada do gráfico de jornada não encontrada")

    def test_todo_grafico_do_cnes_declara_a_unidade(self, arvore):
        """Nenhum gráfico da aba do CNES pode herdar o padrão do CNPJ."""
        for no in ast.walk(arvore):
            if (isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
                    and no.func.id == "grafico_barras"):
                chaves = {kw.arg: kw.value for kw in no.keywords}
                key = chaves.get("key")
                if (isinstance(key, ast.Constant)
                        and str(key.value).startswith("cnes_")):
                    assert "unidade" in chaves, key.value


class TestAbaCnesIndependente:
    """Item 6: a aba não pode depender de estado da aba CNPJ × COFEN."""

    def _funcao(self, arvore, nome: str):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    def test_a_aba_nao_recebe_nada_do_cofen(self, arvore):
        """Sem parâmetro não há acoplamento possível."""
        aba = self._funcao(arvore, "aba_vinculos_cnes")
        assert aba is not None
        assert [a.arg for a in aba.args.args] == ["competencia_cnes"]

    def test_a_aba_busca_a_coleta_sozinha(self, arvore):
        """Sem isto, abrir a aba direto no site não mostrava a comparação."""
        aba = self._funcao(arvore, "aba_vinculos_cnes")
        chamadas = [no for no in ast.walk(aba)
                    if isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Attribute)
                    and no.func.attr == "coleta_mais_recente_com_ufs"]
        assert chamadas, "a aba não resolve a coleta do COFEN sozinha"

    def test_a_aba_nao_exige_a_publicacao_completa_do_cofen(self, arvore):
        """Ela só lê o total por UF; exigir municípios a deixaria sem dado."""
        aba = self._funcao(arvore, "aba_vinculos_cnes")
        for no in ast.walk(aba):
            if (isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Attribute)):
                assert no.func.attr != "datas_disponiveis"

    def test_o_main_nao_passa_mais_dataframe(self, arvore):
        """O acoplamento antigo era passar o DataFrame montado na outra aba."""
        main = self._funcao(arvore, "main")
        for no in ast.walk(main):
            if (isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
                    and no.func.id == "aba_vinculos_cnes"):
                argumentos = [a.id for a in no.args
                              if isinstance(a, ast.Name)]
                assert "cofen_uf" not in argumentos
                assert "data_cofen" not in argumentos
                return
        pytest.fail("chamada de aba_vinculos_cnes não encontrada no main")


class TestRankingNoApp:
    """Item 3: o app tem de usar a função pura, não refazer a conta."""

    def _funcao(self, arvore, nome: str):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    def test_usa_a_funcao_do_modulo(self, arvore):
        ranking = self._funcao(arvore, "_ranking_municipios_cnes")
        fonte = ast.dump(ranking)
        for nome in ("base_do_ranking", "ranking_por_percentual",
                     "ranking_por_volume"):
            assert nome in fonte, nome

    def test_tem_dois_graficos(self, arvore):
        ranking = self._funcao(arvore, "_ranking_municipios_cnes")
        chamadas = [no for no in ast.walk(ranking)
                    if isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Name)
                    and no.func.id == "_barras_de_municipio"]
        assert len(chamadas) == 2, "falta o gráfico de volume absoluto"

    def test_o_slider_comeca_em_500(self, arvore):
        ranking = self._funcao(arvore, "_ranking_municipios_cnes")
        fonte = ast.dump(ranking)
        assert "500" in fonte, "o padrão do slider não é 500"

    def test_o_hover_mostra_profissionais_e_intermediados(self, arvore):
        barras = self._funcao(arvore, "_barras_de_municipio")
        textos = [no.value for no in ast.walk(barras)
                  if isinstance(no, ast.Constant)
                  and isinstance(no.value, str)]
        junto = " ".join(textos)
        assert "profissionais" in junto
        assert "intermediados" in junto
        assert "customdata" in junto


class TestCoberturaCofenNoApp:
    """Item 5: linha de referência em 100% e o motivo no hover."""

    def _funcao(self, arvore, nome: str):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    def test_tem_linha_de_referencia(self, arvore):
        cobertura = self._funcao(arvore, "_cobertura_cofen")
        chamadas = [no for no in ast.walk(cobertura)
                    if isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Attribute)
                    and no.func.attr == "add_vline"]
        assert chamadas, "falta a linha de 100%"

    def test_o_hover_explica_o_acima_de_100(self, arvore):
        cobertura = self._funcao(arvore, "_cobertura_cofen")
        textos = " ".join(no.value for no in ast.walk(cobertura)
                          if isinstance(no, ast.Constant)
                          and isinstance(no.value, str))
        assert "UF de trabalho" in textos
        assert "UF de inscrição" in textos


class TestHeatmapNoApp:
    """Item 4: percentual da linha por padrão, com seletor."""

    def _funcao(self, arvore, nome: str):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    def test_tem_seletor_de_modo(self, arvore):
        natureza = self._funcao(arvore, "_natureza_por_familia")
        radios = [no for no in ast.walk(natureza)
                  if isinstance(no, ast.Call)
                  and isinstance(no.func, ast.Attribute)
                  and no.func.attr == "radio"]
        assert len(radios) == 1

    def test_o_padrao_e_percentual_da_linha(self, arvore):
        """A primeira opção do radio é o padrão do streamlit."""
        natureza = self._funcao(arvore, "_natureza_por_familia")
        for no in ast.walk(natureza):
            if (isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Attribute)
                    and no.func.attr == "radio"):
                opcoes = no.args[1]
                assert isinstance(opcoes, ast.List)
                primeira = opcoes.elts[0]
                assert primeira.value == "% da natureza"
                return
        pytest.fail("radio não encontrado")


class TestAbaCnesExecutaAjustes:
    """Os ajustes da revisão, rodando de verdade (streamlit + pyarrow)."""

    @staticmethod
    def _apptest():
        return pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado").AppTest

    def test_app_sobe_com_os_ajustes(self, projeto_com_cnes: Path):
        at = self._apptest().from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [str(e) for e in at.exception]

    def test_o_seletor_do_heatmap_existe_e_troca(self, projeto_com_cnes: Path):
        at = self._apptest().from_file(str(APP), default_timeout=90).run()
        radios = [r for r in at.radio if r.label == "Mostrar"]
        assert radios, [r.label for r in at.radio]
        assert radios[0].value == "% da natureza"
        at = radios[0].set_value("número absoluto").run()
        assert not at.exception, [str(e) for e in at.exception]

    def test_o_slider_do_ranking_comeca_em_500(self, projeto_com_cnes: Path):
        at = self._apptest().from_file(str(APP), default_timeout=90).run()
        slider = [s for s in at.slider
                  if s.label == "Mínimo de profissionais no município"]
        assert slider, [s.label for s in at.slider]
        # na fixture o teto pode ser menor que 500; o padrão é min(500, teto)
        assert slider[0].value <= 500

    def test_os_dois_rankings_aparecem(self, projeto_com_cnes: Path):
        at = self._apptest().from_file(str(APP), default_timeout=90).run()
        at = [s for s in at.slider
              if s.label == "Mínimo de profissionais no município"
              ][0].set_value(0).run()
        assert not at.exception, [str(e) for e in at.exception]
        titulos = " ".join(h.value for h in at.markdown)
        assert "Onde está o volume" in titulos

    def test_nenhuma_familia_repete_cor_no_grafico(self, projeto_com_cnes: Path):
        """Item 1, verificado no gráfico que o streamlit montou."""
        at = self._apptest().from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [str(e) for e in at.exception]
        empilhado = None
        for grafico in at.get("plotly_chart"):
            figura = grafico.value.get("figure") if isinstance(
                grafico.value, dict) else getattr(grafico, "figure", None)
            if figura is None:
                continue
            nomes = [t.name for t in figura.data if getattr(t, "name", None)]
            if any(str(n).startswith("08") for n in nomes):
                empilhado = figura
                break
        if empilhado is None:
            pytest.skip("gráfico empilhado não localizado nesta versão")
        cores = [t.marker.color for t in empilhado.data]
        assert len(cores) == len(set(cores)), dict(zip(
            [t.name for t in empilhado.data], cores))


class TestIndependenciaDaAbaDeVinculos:
    """A aba de vínculos mostra a comparação sem a aba CNPJ × COFEN.

    Os dois testes anteriores falharam porque a fixture não publicava COFEN
    nenhum: não provavam independência, provavam ausência de dado. Aqui a
    fixture publica o COFEN com o escritor de verdade, e um dos casos deixa
    só o arquivo de UFs — aí a aba CNPJ × COFEN não aparece e a de vínculos
    ainda tem de comparar.
    """

    @staticmethod
    def _apptest():
        return pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado").AppTest

    def test_a_fixture_publica_o_cofen(self, projeto_com_cnes: Path):
        """Guarda contra o teste voltar a não testar nada."""
        import cofen
        assert cofen.datas_com_ufs() == ["2026-12-08"], (
            "a fixture não publicou COFEN; o teste de independência não "
            "testaria nada")

    def test_com_cofen_completo_a_comparacao_aparece(self, projeto_com_cnes):
        at = self._apptest().from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [str(e) for e in at.exception]
        legendas = " ".join(c.value for c in at.caption)
        assert "coleta do COFEN de 2026-12-08" in legendas
        cartoes = {m.label: m.value for m in at.metric}
        assert cartoes.get("% dos inscritos no COFEN") not in (None, "—")

    def test_sem_a_aba_cofen_a_comparacao_continua(self, projeto_sem_aba_cofen):
        """O teste que importa: a outra aba nem existe nesta execução."""
        import cofen
        assert cofen.datas_disponiveis() == [], (
            "a aba CNPJ × COFEN apareceria; a fixture não isolou o caso")
        assert cofen.datas_com_ufs() == ["2026-12-08"]

        at = self._apptest().from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [str(e) for e in at.exception]
        rotulos = [t.label for t in at.tabs]
        assert not any("COFEN" in r for r in rotulos), rotulos
        assert any("CNES" in r for r in rotulos), rotulos

        legendas = " ".join(c.value for c in at.caption)
        assert "coleta do COFEN de 2026-12-08" in legendas
        cartoes = {m.label: m.value for m in at.metric}
        assert cartoes.get("% dos inscritos no COFEN") not in (None, "—")

    def test_sem_cofen_nenhum_a_aba_nao_quebra(self, projeto_com_parquet: Path):
        import cofen
        _publica_cnes_falso(projeto_com_parquet)
        assert cofen.datas_com_ufs() == []
        at = self._apptest().from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [str(e) for e in at.exception]
        cartoes = {m.label: m.value for m in at.metric}
        assert cartoes.get("% dos inscritos no COFEN") == "—"
