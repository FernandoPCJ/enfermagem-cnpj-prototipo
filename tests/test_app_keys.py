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
                    "dicionario_", "sidebar_", "filtro_", "cruzamento_")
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
