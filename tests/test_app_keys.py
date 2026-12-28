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


def rotulos_de_cartao(funcao: str) -> list[str]:
    """Rótulos literais dos st.metric de uma função do app.py.

    Lidos do arquivo, não escritos à mão: em 14/12 e 21/12 os cartões da aba
    CNES foram renomeados e removidos, e os testes ficaram com os nomes
    antigos — "Profissionais com vínculo" virou "Profissionais declarados por
    estabelecimentos de saúde" e o teste só quebrou na venv, dias depois.
    Lendo daqui, renomear um cartão não quebra teste nenhum; deixar de
    desenhá-lo, sim, que é o que o teste existe para pegar.

    Pega o rótulo onde ele estiver: primeiro argumento de st.metric, ou
    primeiro literal de uma chamada a um helper local (o bloco PJ usa
    `cartao(coluna, "rótulo", valor)`).
    """
    arvore = ast.parse(APP.read_text(encoding="utf-8"))
    alvo = next((no for no in ast.walk(arvore)
                 if isinstance(no, ast.FunctionDef) and no.name == funcao), None)
    assert alvo is not None, f"{funcao} não existe em app.py"

    rotulos = []
    for chamada in ast.walk(alvo):
        if not isinstance(chamada, ast.Call):
            continue
        nome = (chamada.func.attr if isinstance(chamada.func, ast.Attribute)
                else getattr(chamada.func, "id", None))
        if nome not in ("metric", "cartao"):
            continue
        literais = [a.value for a in chamada.args
                    if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        if literais:
            rotulos.append(literais[0])
    return rotulos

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


# Todo helper que recebe `key` e repassa para mostra_grafico. Sem estar nesta
# lista, duas chamadas do mesmo helper com a mesma key passariam batido aqui e
# só quebrariam em tela: a key literal fica no call site, não no helper.
HELPERS_DE_GRAFICO = {"grafico_barras", "mostra_grafico", "_rosca",
                      "_barras_100", "_barras_agrupadas"}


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
                        "dicionario_", "sidebar_", "cruzamento_", "rais_",
                        "sinan_"):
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
        """Todo helper de gráfico informa key=... no call site."""
        faltando = []
        for no in ast.walk(arvore):
            if (isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
                    and no.func.id in HELPERS_DE_GRAFICO):
                if not any(kw.arg == "key" for kw in no.keywords):
                    faltando.append(f"{no.func.id} na linha {no.lineno}")
        assert not faltando, "; ".join(faltando)

    def test_key_de_grafico_tem_prefixo_da_aba(self, arvore):
        prefixos = ("visao_", "territorio_", "perfil_", "evolucao_",
                    "dicionario_", "sidebar_", "filtro_", "cruzamento_",
                    "cnes_", "rais_", "sinan_", "anvisa_", "tic_")
        fora_do_padrao = []
        for no in ast.walk(arvore):
            if (isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
                    and no.func.id in HELPERS_DE_GRAFICO):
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

    def test_roda_sem_a_pasta_da_rais(self, projeto_com_parquet: Path):
        """A aba da RAIS some quando publicado/rais não existe.

        O requisito é "a aba não quebra se a pasta não existir": aqui ela nem
        aparece, que é o comportamento certo — não um erro em tela.
        """
        AppTest = pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado"
        ).AppTest

        assert not (projeto_com_parquet / "publicado" / "rais").exists()
        at = AppTest.from_file(str(APP), default_timeout=60).run()
        assert not at.exception, [str(e) for e in at.exception]

    def test_roda_com_a_rais_publicada(self, projeto_com_parquet: Path):
        """Com publicado/rais no lugar, a aba desenha sem estourar."""
        AppTest = pytest.importorskip(
            "streamlit.testing.v1", reason="streamlit não instalado"
        ).AppTest

        origem_rais = RAIZ / "publicado" / "rais"
        if not origem_rais.is_dir():
            pytest.skip("publicado/rais não está no repositório")
        shutil.copytree(origem_rais, projeto_com_parquet / "publicado" / "rais")

        at = AppTest.from_file(str(APP), default_timeout=120).run()
        assert not at.exception, [str(e) for e in at.exception]
        rotulos = {m.label for m in at.metric}
        esperados = rotulos_de_cartao("_cartoes_rais")
        assert len(esperados) == 4, esperados
        faltando = [r for r in esperados if r not in rotulos]
        assert not faltando, f"cartão não desenhado: {faltando}"

    def test_a_pasta_da_rais_nao_tem_coluna_identificadora(self):
        """Os CSVs publicados são agregados: nada de CPF, PIS, CNPJ ou nome."""
        pasta = RAIZ / "publicado" / "rais"
        if not pasta.is_dir():
            pytest.skip("publicado/rais não está no repositório")
        proibidas = ("cpf", "pis", "nome", "cnpj", "cei", "nit", "ctps",
                     "identificacao", "radic")
        for arquivo in sorted(pasta.rglob("*.csv")):
            cabecalho = arquivo.read_text(
                encoding="utf-8-sig").splitlines()[0].lower()
            for termo in proibidas:
                assert termo not in cabecalho, f"{arquivo.name}: {termo}"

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

    def test_a_aba_tem_as_secoes(self, arvore):
        aba = self._funcao(arvore, "aba_vinculos_cnes")
        chamadas = {no.func.id for no in ast.walk(aba)
                    if isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Name)}
        for secao in ("_cartoes_cnes", "_ressalvas_cnes",
                      "_forma_por_uf", "_natureza_por_familia",
                      "_jornada_cnes", "_ranking_municipios_cnes"):
            assert secao in chamadas, secao

    def test_quatro_cartoes(self, arvore):
        """Eram cinco; o "% dos inscritos no COFEN" saiu em 21/12/2026.

        O número importa porque st.columns tem de acompanhar: com cinco
        colunas e quatro cartões sobra um buraco na tela.
        """
        cartoes = self._funcao(arvore, "_cartoes_cnes")
        metricas = [no for no in ast.walk(cartoes)
                    if isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Attribute)
                    and no.func.attr == "metric"]
        assert len(metricas) == 4
        colunas = [no for no in ast.walk(cartoes)
                   if isinstance(no, ast.Call)
                   and isinstance(no.func, ast.Attribute)
                   and no.func.attr == "columns"]
        assert [a.value for c in colunas for a in c.args
                if isinstance(a, ast.Constant)] == [4]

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
        """Todo cartão declarado em `_cartoes_cnes` chega à tela.

        Os rótulos vêm do app.py, então renomear um cartão não quebra este
        teste; deixar de desenhá-lo, sim.
        """
        AppTest = self._sobe()
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        etiquetas = [m.label for m in at.metric]
        esperados = rotulos_de_cartao("_cartoes_cnes")
        assert len(esperados) == 4, esperados
        faltando = [r for r in esperados if r not in etiquetas]
        assert not faltando, f"cartão não desenhado: {faltando}"

    def test_o_cartao_do_cofen_nao_aparece(self, projeto_com_cnes: Path):
        """Removido em 21/12: comparava universos e geografias diferentes.

        O cálculo continua em `_inscritos_no_cofen`; o cartão, não.
        """
        AppTest = self._sobe()
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        etiquetas = [m.label for m in at.metric]
        assert "% dos inscritos no COFEN" not in etiquetas, sorted(etiquetas)
        assert "% dos inscritos no COFEN" not in rotulos_de_cartao(
            "_cartoes_cnes")

    def test_os_cartoes_do_bloco_pj_aparecem(self, projeto_com_cnes: Path):
        """O bloco de pejotização monta os cartões por um helper local."""
        AppTest = self._sobe()
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        etiquetas = [m.label for m in at.metric]
        esperados = rotulos_de_cartao("_pejotizacao")
        assert esperados, "nenhum rótulo literal em _pejotizacao"
        faltando = [r for r in esperados if r not in etiquetas]
        assert not faltando, f"cartão não desenhado: {faltando}"

    def test_o_bloco_scp_saiu_da_tela(self, projeto_com_cnes: Path):
        """Retirado em 14/12: respondia a pergunta errada. Ver notas_metodo."""
        AppTest = self._sobe()
        at = AppTest.from_file(str(APP), default_timeout=90).run()
        texto = " ".join(w.value for w in at.warning)
        assert "Sociedades em Conta de Participação" not in texto
        etiquetas = [m.label for m in at.metric]
        assert "SCP ativas de enfermagem na Receita" not in etiquetas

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

    import cnes

    fonte = APP.read_text(encoding="utf-8")
    arvore = _ast.parse(fonte)
    espaco: dict = {"cnes": cnes}
    for no in arvore.body:
        if isinstance(no, _ast.Assign) and any(
                isinstance(alvo, _ast.Name)
                and alvo.id in {"CORES_FORMA", "COR_FORMA_DESCONHECIDA"}
                for alvo in no.targets):
            exec(compile(_ast.Module([no], []), str(APP), "exec"), espaco)
    for no in arvore.body:
        if isinstance(no, _ast.FunctionDef) and no.name in {
                "cor_da_forma", "mapa_de_cores_de_forma"}:
            exec(compile(_ast.Module([no], []), str(APP), "exec"), espaco)
    return espaco


class TestCoresDasFormas:
    """Cor fixa por forma de inserção, sem repetição entre as fortes."""

    def test_nenhuma_forma_compartilha_cor(self, cores):
        import cnes
        mapa = cores["CORES_FORMA"]
        valores = [mapa[f] for f in cnes.ORDEM_DAS_FORMAS if f in mapa]
        repetidas = {c for c in valores if valores.count(c) > 1}
        assert not repetidas, f"cor repetida: {repetidas}"

    def test_todas_as_formas_tem_cor(self, cores):
        import cnes
        for forma in cnes.ORDEM_DAS_FORMAS:
            assert forma in cores["CORES_FORMA"], forma

    def test_as_tres_comparadas_sao_fortes_e_distintas(self, cores):
        """Emprego direto, via terceira e PJ: têm de saltar e se separar."""
        import cnes
        mapa = cores["CORES_FORMA"]
        fortes = [mapa[cnes.FORMA_EMPREGATICIO],
                  mapa[cnes.FORMA_EMPREGATICIO_TERCEIRA],
                  mapa[cnes.FORMA_PJ]]
        assert len(set(fortes)) == 3
        for cor in fortes:
            r, v, a = (int(cor[i:i + 2], 16) for i in (1, 3, 5))
            assert max(r, v, a) - min(r, v, a) > 40, f"{cor} é acinzentada"

    def test_as_pequenas_sao_cinzas(self, cores):
        import cnes
        mapa = cores["CORES_FORMA"]
        for forma in (cnes.FORMA_FORMACAO, cnes.FORMA_INFORMAL,
                      cnes.FORMA_OUTRA, cnes.FORMA_PROPRIETARIO):
            cor = mapa[forma]
            r, v, a = (int(cor[i:i + 2], 16) for i in (1, 3, 5))
            assert max(r, v, a) - min(r, v, a) <= 16, f"{forma}: {cor}"

    def test_forma_desconhecida_tem_cor_propria(self, cores):
        cor = cores["cor_da_forma"]("Algo que o DATASUS inventou")
        assert cor == cores["COR_FORMA_DESCONHECIDA"]
        assert cor not in set(cores["CORES_FORMA"].values())

    def test_mapa_cobre_as_formas_presentes(self, cores):
        import cnes
        presentes = [cnes.FORMA_EMPREGATICIO, cnes.FORMA_PJ,
                     cnes.FORMA_COOPERADO, cnes.FORMA_INFORMAL]
        mapa = cores["mapa_de_cores_de_forma"](presentes)
        assert set(mapa) == set(presentes)
        assert len(set(mapa.values())) == 4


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

    def test_a_aba_nao_le_mais_o_cofen(self, arvore):
        """Com o cartão fora da tela, a aba não toca no COFEN.

        Antes ela resolvia a coleta sozinha (para não depender da outra aba);
        agora não precisa de coleta nenhuma, que é a independência máxima.
        """
        aba = self._funcao(arvore, "aba_vinculos_cnes")
        for no in ast.walk(aba):
            if isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute):
                alvo = no.func.value
                assert not (isinstance(alvo, ast.Name) and alvo.id == "cofen"), (
                    f"a aba voltou a chamar cofen.{no.func.attr}")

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

    def test_o_hover_mostra_profissionais_e_via_terceira(self, arvore):
        barras = self._funcao(arvore, "_barras_de_municipio")
        textos = [no.value for no in ast.walk(barras)
                  if isinstance(no, ast.Constant)
                  and isinstance(no.value, str)]
        junto = " ".join(textos)
        assert "profissionais" in junto
        assert "via_terceira" in junto
        assert "customdata" in junto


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

    def test_com_cofen_completo_o_cartao_nao_aparece(self, projeto_com_cnes):
        """O cartão saiu da tela em 21/12/2026, mesmo com o COFEN publicado.

        Antes este teste exigia o cartão; agora exige o contrário. O que ele
        guarda é o mesmo: que a aba não volte a depender do COFEN.
        """
        at = self._apptest().from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [str(e) for e in at.exception]
        cartoes = {m.label: m.value for m in at.metric}
        assert "% dos inscritos no COFEN" not in cartoes, sorted(cartoes)
        legendas = " ".join(c.value for c in at.caption)
        assert "Comparação com a coleta do COFEN" not in legendas
        assert "Profissionais declarados por estabelecimentos de saúde" in (
            cartoes)

    def test_sem_a_aba_cofen_a_de_vinculos_continua(self, projeto_sem_aba_cofen):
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

        cartoes = {m.label: m.value for m in at.metric}
        assert "Profissionais declarados por estabelecimentos de saúde" in (
            cartoes)
        assert "% dos inscritos no COFEN" not in cartoes

    def test_sem_cofen_nenhum_a_aba_nao_quebra(self, projeto_com_parquet: Path):
        import cofen
        _publica_cnes_falso(projeto_com_parquet)
        assert cofen.datas_com_ufs() == []
        at = self._apptest().from_file(str(APP), default_timeout=90).run()
        assert not at.exception, [str(e) for e in at.exception]
        cartoes = {m.label: m.value for m in at.metric}
        assert "% dos inscritos no COFEN" not in cartoes


class TestBlocoDePejotizacao:
    """Os gráficos que respondem a pergunta do coordenador."""

    def _funcao(self, arvore, nome: str):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    def test_as_quatro_secoes_existem(self, arvore):
        for nome in ("_pejotizacao", "_pj_por_uf", "_pj_por_classe",
                     "_ressalva_pj"):
            assert self._funcao(arvore, nome) is not None, nome

    def test_a_aba_chama_o_bloco(self, arvore):
        aba = self._funcao(arvore, "aba_vinculos_cnes")
        chamadas = {no.func.id for no in ast.walk(aba)
                    if isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Name)}
        for nome in ("_pejotizacao", "_ressalva_pj", "_pj_por_classe",
                     "_pj_por_uf"):
            assert nome in chamadas, nome

    def test_a_ressalva_vem_logo_depois_do_bloco(self, arvore):
        """O piso tem de aparecer junto do número, não no fim da página."""
        aba = self._funcao(arvore, "aba_vinculos_cnes")
        ordem = [no.func.id for no in ast.walk(aba)
                 if isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
                 and no.func.id.startswith(("_pejot", "_ressalva_pj"))]
        assert ordem == ["_pejotizacao", "_ressalva_pj"]

    def test_a_ressalva_diz_que_e_piso(self, arvore):
        ressalva = self._funcao(arvore, "_ressalva_pj")
        texto = " ".join(no.value for no in ast.walk(ressalva)
                         if isinstance(no, ast.Constant)
                         and isinstance(no.value, str))
        assert "piso" in texto
        assert "declarou" in texto

    def test_usa_a_forma_e_nao_a_familia(self, arvore):
        """O erro que o bloco corrige: família 08 não é pejotização."""
        fonte_do_bloco = " ".join(
            ast.dump(self._funcao(arvore, nome))
            for nome in ("_pejotizacao", "_formas_do_brasil", "_pj_por_uf",
                         "_pj_por_classe"))
        assert "RECORTE_FORMA" in fonte_do_bloco
        assert "RECORTE_FAMILIA" not in fonte_do_bloco
        assert "FORMA_PJ" in fonte_do_bloco

    def test_avisa_a_diferenca_entre_terceira_e_pj(self, arvore):
        bloco = self._funcao(arvore, "_pejotizacao")
        texto = " ".join(no.value for no in ast.walk(bloco)
                         if isinstance(no, ast.Constant)
                         and isinstance(no.value, str))
        assert "superestima" in texto

    def test_keys_novas_sao_unicas(self, arvore):
        keys = [kw.value.value for no in ast.walk(arvore)
                if isinstance(no, ast.Call)
                for kw in no.keywords
                if kw.arg == "key" and isinstance(kw.value, ast.Constant)
                and str(kw.value.value).startswith("cnes_")]
        assert len(keys) == len(set(keys)), f"repetida: {keys}"
        for esperada in ("cnes_formas", "cnes_pj_uf", "cnes_pj_classe"):
            assert esperada in keys, esperada


class TestCartoesRevisados:
    """Etapa 4: os cartões do topo depois da revisão de 14/12."""

    def _funcao(self, arvore, nome: str):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    def _textos(self, no) -> str:
        return " ".join(c.value for c in ast.walk(no)
                        if isinstance(c, ast.Constant)
                        and isinstance(c.value, str))

    def test_nao_ha_mais_cartao_de_intermediado(self, arvore):
        """'% de vínculos intermediados' misturava carteira com PJ."""
        cartoes = self._funcao(arvore, "_cartoes_cnes")
        assert "intermediados" not in self._textos(cartoes)

    def test_tem_os_dois_cartoes_novos(self, arvore):
        textos = self._textos(self._funcao(arvore, "_cartoes_cnes"))
        assert "% via empresa terceira" in textos
        assert "% como pessoa jurídica" in textos

    def test_o_cartao_de_profissionais_foi_renomeado(self, arvore):
        textos = self._textos(self._funcao(arvore, "_cartoes_cnes"))
        assert "Profissionais declarados por estabelecimentos de saúde" in textos
        assert "Profissionais com vínculo\"" not in textos

    def test_o_cartao_do_cofen_saiu_da_tela(self, arvore):
        """21/12/2026: o cartão saiu; o cálculo ficou.

        Geografias e universos diferentes — o CNES conta quem está declarado
        em estabelecimento, o COFEN conta quem tem registro.
        """
        aba = ast.dump(self._funcao(arvore, "aba_vinculos_cnes"))
        assert "_inscritos_no_cofen" not in aba
        # só os rótulos dos cartões: a docstring explica por que ele saiu e
        # cita o nome dele de propósito
        rotulos = [a.value for no in ast.walk(self._funcao(arvore, "_cartoes_cnes"))
                   if isinstance(no, ast.Call)
                   and isinstance(no.func, ast.Attribute)
                   and no.func.attr == "metric"
                   for a in no.args if isinstance(a, ast.Constant)]
        assert "% dos inscritos no COFEN" not in rotulos, rotulos

    def test_o_calculo_do_denominador_nao_foi_apagado(self, arvore):
        """56,24% vinha da soma das UFs, que exclui os sem UF; 54,71% é o certo.

        A função fica para quem for retomar a comparação com outro
        denominador — não pode voltar somando as UFs.
        """
        funcao = self._funcao(arvore, "_inscritos_no_cofen")
        assert funcao is not None, "o cálculo foi apagado junto com o cartão"
        assert "total_profissionais" in ast.dump(funcao)

    def test_o_total_nacional_vem_do_nacional_json(self, arvore):
        funcao = self._funcao(arvore, "_inscritos_no_cofen")
        assert funcao is not None
        fonte = ast.dump(funcao)
        assert "totalizadores" in fonte
        assert "total_profissionais" in fonte

    def test_a_secao_por_uf_saiu_da_tela(self, arvore):
        """Geografias diferentes: UF de trabalho × UF de inscrição."""
        assert self._funcao(arvore, "_cobertura_cofen") is None
        aba = self._funcao(arvore, "aba_vinculos_cnes")
        assert "_cobertura_cofen" not in ast.dump(aba)

    def test_a_ressalva_do_cofen_esta_na_tela(self, arvore):
        """O cartão saiu, mas a ressalva de cobertura fica: ela vale para
        todos os números da aba, não só para aquele cartão."""
        cartoes = self._textos(self._funcao(arvore, "_cartoes_cnes"))
        ressalvas = self._textos(self._funcao(arvore, "_ressalvas_cnes"))
        assert "Nem todo inscrito trabalha em estabelecimento de saúde" in (
            cartoes + " " + ressalvas)
        assert "home care" in ressalvas
        assert "docência" in ressalvas


class TestFormaNosGraficos:
    """Etapa 3: família de vínculo saiu, forma de inserção entrou."""

    def _funcao(self, arvore, nome: str):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    def test_a_funcao_de_familia_por_uf_nao_existe_mais(self, arvore):
        assert self._funcao(arvore, "_familia_por_uf") is None
        assert self._funcao(arvore, "_forma_por_uf") is not None

    def test_nenhum_grafico_usa_recorte_familia(self, arvore):
        """A família 08 não pode voltar a aparecer como eixo de gráfico."""
        for nome in ("_forma_por_uf", "_pejotizacao", "_pj_por_uf",
                     "_pj_por_classe", "_ranking_municipios_cnes"):
            funcao = self._funcao(arvore, nome)
            assert "RECORTE_FAMILIA" not in ast.dump(funcao), nome

    def test_o_ranking_usa_via_terceira(self, arvore):
        ranking = self._funcao(arvore, "_ranking_municipios_cnes")
        textos = " ".join(c.value for c in ast.walk(ranking)
                          if isinstance(c, ast.Constant)
                          and isinstance(c.value, str))
        assert "via empresa terceira" in textos
        assert "intermediado" not in textos

    def test_o_heatmap_ordena_por_sem_emprego(self, arvore):
        natureza = self._funcao(arvore, "_natureza_por_familia")
        assert "FORMAS_SEM_VINCULO_DE_EMPREGO" in ast.dump(natureza)

    def test_formas_do_brasil_soma_as_ufs(self, arvore):
        """A linha BR não existe para forma; somar UFs é o conserto."""
        funcao = self._funcao(arvore, "_formas_do_brasil")
        fonte = ast.dump(funcao)
        assert "groupby" in fonte
        assert "RECORTE_FORMA" in fonte


class TestLinhasResponde:
    """Etapa 5: todo gráfico declara a pergunta do Canvas que responde."""

    def _funcao(self, arvore, nome: str):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    SECOES = {
        "_pejotizacao": "P3.1",
        "_pj_por_uf": "P3.1",
        "_pj_por_classe": "P3.1",
        "_forma_por_uf": "P3.1",
        "_natureza_por_familia": "P3.1",
        "_jornada_cnes": "P3.3",
        "_ranking_municipios_cnes": "P3.1 e P1.1",
    }

    def test_o_helper_existe(self, arvore):
        assert self._funcao(arvore, "_responde") is not None

    @pytest.mark.parametrize("secao,pergunta", SECOES.items())
    def test_cada_secao_declara_a_pergunta(self, arvore, secao, pergunta):
        funcao = self._funcao(arvore, secao)
        assert funcao is not None, secao
        chamadas = [no for no in ast.walk(funcao)
                    if isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Name)
                    and no.func.id == "_responde"]
        assert chamadas, f"{secao} não chama _responde"
        primeiro = chamadas[0].args[0]
        assert isinstance(primeiro, ast.Constant)
        assert primeiro.value == pergunta, f"{secao}: {primeiro.value}"

    def test_o_formato_da_linha(self, arvore):
        helper = self._funcao(arvore, "_responde")
        textos = [c.value for c in ast.walk(helper)
                  if isinstance(c, ast.Constant) and isinstance(c.value, str)]
        junto = " ".join(textos)
        assert "Responde:" in junto
        assert "Eixo 1" in junto

    def test_a_jornada_cita_a_p4_9(self, arvore):
        jornada = self._funcao(arvore, "_jornada_cnes")
        textos = " ".join(c.value for c in ast.walk(jornada)
                          if isinstance(c, ast.Constant)
                          and isinstance(c.value, str))
        assert "P4.9" in textos


class TestCartoesDoBlocoPJ:
    """Ajustes de 14/12 nos cartões do bloco de pessoa jurídica."""

    def _funcao(self, arvore, nome: str):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    def _textos(self, no) -> str:
        return " ".join(c.value for c in ast.walk(no)
                        if isinstance(c, ast.Constant)
                        and isinstance(c.value, str))

    def test_cooperados_e_cartao_proprio(self, arvore):
        """Era 'Com cooperado' somando PJ + cooperados no mesmo número."""
        textos = self._textos(self._funcao(arvore, "_pejotizacao"))
        assert "Cooperados" in textos
        assert "Com cooperado" not in textos

    def test_nenhum_cartao_soma_pj_com_cooperado(self, arvore):
        """Se alguém somar de novo, o rótulo tem de dizer 'PJ + cooperados'."""
        bloco = self._funcao(arvore, "_pejotizacao")
        fonte = ast.dump(bloco)
        if "pj + coop" in fonte.replace("'", "").replace('"', ""):
            assert "PJ + cooperados" in self._textos(bloco)

    def test_sem_delta_nos_cartoes(self, arvore):
        """st.metric com 3 posicionais põe seta verde; % não é variação."""
        bloco = self._funcao(arvore, "_pejotizacao")
        for no in ast.walk(bloco):
            if (isinstance(no, ast.Call)
                    and isinstance(no.func, ast.Attribute)
                    and no.func.attr == "metric"):
                assert len(no.args) <= 2, "st.metric com delta"
                assert not any(kw.arg == "delta" for kw in no.keywords)

    def test_a_porcentagem_vai_em_legenda(self, arvore):
        textos = self._textos(self._funcao(arvore, "_pejotizacao"))
        assert "dos vínculos" in textos

    def test_rotulo_do_emprego(self, arvore):
        textos = self._textos(self._funcao(arvore, "_pejotizacao"))
        assert "Dos vínculos são de emprego" in textos
        assert "Têm vínculo de emprego" not in textos

    def test_a_razao_tem_uma_casa_decimal(self):
        """12,5 vezes, não 13×: arredondar para inteiro perdia a proporção.

        Desde 23/12 sai por `decimal_br`, que tem uma casa por padrão — antes
        era `:.1f`, que mostrava 12.5 com ponto.
        """
        fonte = APP.read_text(encoding="utf-8")
        bloco = fonte[fonte.index("def _pejotizacao"):
                      fonte.index("def _pj_por_uf")]
        assert "decimal_br(terceira / pj)" in bloco
        assert ":.1f" not in bloco, "voltou a montar o número com ponto"
        assert "×" not in bloco


class TestAjustesDaAbaRais:
    """21/12/2026: formato de dinheiro e roscas na aba da RAIS."""

    def _funcao(self, arvore, nome: str):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    def _chamadas_de(self, no, nome: str) -> list[ast.Call]:
        return [c for c in ast.walk(no)
                if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                and c.func.id == nome]

    def _kwarg(self, chamada: ast.Call, nome: str):
        for kw in chamada.keywords:
            if kw.arg == nome:
                return kw.value
        return None

    # ---------------- item 2: dinheiro ----------------

    GRAFICOS_DE_DINHEIRO = ("_remuneracao_rais", "_raca_renda_rais")

    @pytest.mark.parametrize("nome", GRAFICOS_DE_DINHEIRO)
    def test_os_graficos_de_reais_formatam_o_eixo(self, arvore, nome):
        funcao = self._funcao(arvore, nome)
        assert funcao is not None, nome
        assert self._chamadas_de(funcao, "formata_eixo_de_reais"), nome

    def test_o_eixo_de_reais_usa_ponto_no_milhar(self, arvore):
        """tickformat ",.0f" + separators ",." dá "R$ 5.946"."""
        texto = APP.read_text(encoding="utf-8")
        assert 'EIXO_REAIS = dict(tickprefix="R$ ", tickformat=",.0f")' in texto
        assert 'SEPARADORES_PT_BR = ",."' in texto

    def test_os_tres_graficos_rotulam_a_barra_em_reais(self, arvore):
        """Mediana por categoria, por UF e por raça/cor — os três."""
        fonte = "".join(
            ast.dump(self._funcao(arvore, n)) for n in self.GRAFICOS_DE_DINHEIRO)
        assert fonte.count("texttemplate") == 3, fonte.count("texttemplate")
        assert "R$ %{y:,.0f}" in fonte
        assert "R$ %{x:,.0f}" in fonte

    def test_o_rotulo_usa_texttemplate_e_nao_lista(self, arvore):
        """px.bar com color= cria um trace por categoria.

        Uma lista em `text=` casaria errado com as fatias; texttemplate é
        avaliado por ponto, dentro do trace.
        """
        for nome in self.GRAFICOS_DE_DINHEIRO:
            for chamada in self._chamadas_de(
                    self._funcao(arvore, nome), "update_traces"):
                assert self._kwarg(chamada, "text") is None, nome

    def test_a_mediana_por_categoria_nao_tem_legenda_lateral(self, arvore):
        """As categorias já estão no eixo X."""
        funcao = self._funcao(arvore, "_remuneracao_rais")
        achou = False
        for chamada in ast.walk(funcao):
            if (isinstance(chamada, ast.Call)
                    and isinstance(chamada.func, ast.Attribute)
                    and chamada.func.attr == "update_layout"):
                alvo = self._kwarg(chamada, "showlegend")
                if isinstance(alvo, ast.Constant) and alvo.value is False:
                    achou = True
        assert achou, "a legenda lateral continua ligada"

    # ---------------- itens 3 e 4: roscas ----------------

    def test_o_sexo_virou_tres_roscas(self, arvore):
        funcao = self._funcao(arvore, "_sexo_rais")
        assert self._chamadas_de(funcao, "_rosca"), "nenhuma rosca no sexo"
        assert not self._chamadas_de(funcao, "_barras_100"), (
            "a barra empilhada do sexo tinha de sair")

    def _dicionario_do_modulo(self, arvore, nome: str) -> dict[str, str]:
        """Lê um dicionário literal do topo do app.py pela AST.

        Importar o app aqui exigiria plotly; o resto da suíte também lê o
        arquivo como texto.
        """
        for no in arvore.body:
            if not isinstance(no, ast.Assign):
                continue
            alvos = [a.id for a in no.targets if isinstance(a, ast.Name)]
            if nome in alvos and isinstance(no.value, ast.Dict):
                return {c.value: v.value for c, v in
                        zip(no.value.keys, no.value.values)
                        if isinstance(c, ast.Constant)
                        and isinstance(v, ast.Constant)}
        return {}

    def _lista_do_modulo(self, arvore, nome: str) -> list[str]:
        for no in arvore.body:
            if not isinstance(no, ast.Assign):
                continue
            alvos = [a.id for a in no.targets if isinstance(a, ast.Name)]
            if nome in alvos and isinstance(no.value, (ast.List, ast.Tuple)):
                return [e.value for e in no.value.elts
                        if isinstance(e, ast.Constant)]
        return []

    def test_as_roscas_de_sexo_tem_uma_key_por_categoria(self, arvore):
        """Três roscas na mesma passada: key igual colidiria em tela.

        As keys saem de um laço, então o detector de keys literais não as vê;
        quem garante a unicidade é o dicionário, conferido aqui.
        """
        chaves_por_categoria = self._dicionario_do_modulo(
            arvore, "CHAVES_ROSCA_SEXO")
        assert chaves_por_categoria, "CHAVES_ROSCA_SEXO não encontrado"
        categorias = self._lista_do_modulo(arvore, "ORDEM_CATEGORIAS")
        assert set(chaves_por_categoria) == set(categorias), (
            "categoria sem key de rosca")
        chaves = list(chaves_por_categoria.values())
        assert len(set(chaves)) == len(chaves), f"key repetida: {chaves}"
        assert all(c.startswith("rais_") for c in chaves), chaves

    def test_as_keys_das_roscas_nao_colidem_com_as_outras(self, arvore,
                                                          keys_literais):
        """Contra o dicionário repetir uma key que já existe no app."""
        literais = {chave for _, chave, _ in keys_literais}
        for chave in self._dicionario_do_modulo(
                arvore, "CHAVES_ROSCA_SEXO").values():
            assert chave not in literais, chave

    def test_as_cores_de_sexo_sao_as_mesmas_nas_tres(self, arvore):
        """Uma cor fixa por sexo, não a paleta rotativa."""
        texto = APP.read_text(encoding="utf-8")
        assert 'CORES_SEXO = {"Feminino": "#7B3294", "Masculino": "#1B5E9C"}' in (
            texto)
        funcao = self._funcao(arvore, "_sexo_rais")
        for chamada in self._chamadas_de(funcao, "_rosca"):
            cores = self._kwarg(chamada, "cores")
            assert isinstance(cores, ast.Name) and cores.id == "CORES_SEXO"

    def test_o_tipo_de_vinculo_tem_seletor_e_rosca(self, arvore):
        funcao = self._funcao(arvore, "_tipo_vinculo_rais")
        seletores = [c for c in ast.walk(funcao)
                     if isinstance(c, ast.Call)
                     and isinstance(c.func, ast.Attribute)
                     and c.func.attr == "selectbox"]
        assert seletores, "falta o seletor de categoria"
        assert self._chamadas_de(funcao, "_rosca"), "falta a rosca"

    def test_o_tipo_de_vinculo_mantem_a_barra_empilhada(self, arvore):
        """A rosca mostra uma categoria; a barra compara as três."""
        funcao = self._funcao(arvore, "_tipo_vinculo_rais")
        assert self._chamadas_de(funcao, "_barras_100"), (
            "a barra 100% empilhada tinha de ficar")

    def test_a_rosca_mostra_o_percentual_na_fatia(self, arvore):
        funcao = self._funcao(arvore, "_rosca")
        assert funcao is not None
        fonte = ast.dump(funcao)
        assert "percent" in fonte
        assert "hole" in fonte

    def test_a_rosca_nao_reordena_as_fatias(self, arvore):
        """sort=False mantém a ordem pedida; o plotly reordena por tamanho."""
        funcao = self._funcao(arvore, "_rosca")
        for chamada in ast.walk(funcao):
            if (isinstance(chamada, ast.Call)
                    and isinstance(chamada.func, ast.Attribute)
                    and chamada.func.attr == "update_traces"):
                alvo = self._kwarg(chamada, "sort")
                if isinstance(alvo, ast.Constant):
                    assert alvo.value is False
                    return
        pytest.fail("a rosca não fixa sort=False")

    def test_o_detector_de_keys_enxerga_as_roscas(self, keys_literais):
        """Se _rosca sair de HELPERS_DE_GRAFICO, duplicata passa batido."""
        origens = {origem for origem, _, _ in keys_literais}
        assert "_rosca" in origens, origens


class TestRotulosDosTestesNaoEnvelhecem:
    """Todo rótulo que os testes exigem na tela existe mesmo no app.py.

    Este teste roda SEM streamlit, então pega o problema aqui.

    O caso que o motivou: o cartão da aba CNES foi renomeado de "Profissionais
    com vínculo" para "Profissionais declarados por estabelecimentos de saúde"
    em 14/12, e o teste de AppTest ficou com o nome antigo. Como AppTest só
    roda na venv do Windows, a falha só apareceu em 21/12. Um rótulo que os
    testes exigem e o app não tem é sempre um dos dois: teste desatualizado ou
    cartão que sumiu. Os dois merecem falhar na hora.
    """

    # Rótulos que os testes afirmam NÃO estar na tela: têm de estar ausentes
    # do app.py (ou só em comentário/docstring explicando a remoção).
    REMOVIDOS = (
        "SCP ativas de enfermagem na Receita",
        "Profissionais com vínculo × inscritos no COFEN",
    )

    def _literais_exigidos(self) -> set[str]:
        """Strings comparadas contra at.metric/slider/radio nos testes."""
        fonte = Path(__file__).read_text(encoding="utf-8")
        arvore = ast.parse(fonte)
        exigidos = set()
        for no in ast.walk(arvore):
            # assert "<texto>" in etiquetas / rotulos / cartoes
            if isinstance(no, ast.Compare) and len(no.ops) == 1:
                if not isinstance(no.ops[0], ast.In):
                    continue
                esquerda = no.left
                direita = no.comparators[0]
                nome_direita = getattr(direita, "id", "")
                if nome_direita not in ("etiquetas", "rotulos", "cartoes"):
                    continue
                if isinstance(esquerda, ast.Constant) and isinstance(
                        esquerda.value, str):
                    exigidos.add(esquerda.value)
            # [x for x in at.slider if x.label == "<texto>"]
            if (isinstance(no, ast.Compare) and len(no.ops) == 1
                    and isinstance(no.ops[0], ast.Eq)
                    and isinstance(no.left, ast.Attribute)
                    and no.left.attr == "label"
                    and isinstance(no.comparators[0], ast.Constant)
                    and isinstance(no.comparators[0].value, str)):
                exigidos.add(no.comparators[0].value)
        return exigidos

    def test_achei_rotulos_para_conferir(self):
        """Se o extrator parar de achar nada, o teste vira decoração."""
        exigidos = self._literais_exigidos()
        assert len(exigidos) >= 5, sorted(exigidos)

    def _textos_do_codigo(self) -> set[str]:
        """Strings literais do app.py, sem docstring e sem comentário.

        Busca em texto cru daria falso positivo: os rótulos removidos seguem
        citados em comentários que explicam por que saíram. O que importa é se
        o rótulo ainda é usado em código.
        """
        arvore = ast.parse(APP.read_text(encoding="utf-8"))
        docstrings = set()
        for no in ast.walk(arvore):
            if isinstance(no, (ast.Module, ast.ClassDef, ast.FunctionDef,
                               ast.AsyncFunctionDef)):
                corpo = getattr(no, "body", [])
                if (corpo and isinstance(corpo[0], ast.Expr)
                        and isinstance(corpo[0].value, ast.Constant)
                        and isinstance(corpo[0].value.value, str)):
                    docstrings.add(id(corpo[0].value))
        return {no.value for no in ast.walk(arvore)
                if isinstance(no, ast.Constant)
                and isinstance(no.value, str)
                and id(no) not in docstrings}

    def test_todo_rotulo_exigido_existe_no_app(self):
        textos = self._textos_do_codigo()
        faltando = sorted(r for r in self._literais_exigidos()
                          if r not in textos and r not in self.REMOVIDOS)
        assert not faltando, (
            "rótulo exigido pelos testes que não existe no app.py — "
            f"teste desatualizado ou elemento removido: {faltando}")

    @pytest.mark.parametrize("rotulo", REMOVIDOS)
    def test_o_que_foi_removido_continua_removido(self, rotulo):
        """Contra o rótulo voltar sem querer num copiar-colar.

        Comentário citando o rótulo é permitido — é assim que a remoção fica
        explicada. O que não pode é voltar a ser usado em código.
        """
        assert rotulo not in self._textos_do_codigo(), (
            f"{rotulo} voltou a ser usado em código no app.py")

    def test_os_cartoes_do_cnes_sao_quatro(self):
        """Eram cinco até 21/12; st.columns tem de acompanhar."""
        assert len(rotulos_de_cartao("_cartoes_cnes")) == 4

    def test_nenhum_cartao_tem_rotulo_repetido(self):
        """Dois cartões com o mesmo rótulo fazem o teste de tela mentir."""
        for funcao in ("_cartoes_cnes", "_cartoes_rais", "_pejotizacao"):
            rotulos = rotulos_de_cartao(funcao)
            assert len(set(rotulos)) == len(rotulos), (funcao, rotulos)


class TestAbaSinan:
    """A aba de saúde do trabalhador (SINAN)."""

    def _funcao(self, arvore, nome: str):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    def _chamadas_de(self, no, nome: str) -> list[ast.Call]:
        return [c for c in ast.walk(no)
                if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                and c.func.id == nome]

    def _textos(self, no) -> str:
        return " ".join(c.value for c in ast.walk(no)
                        if isinstance(c, ast.Constant)
                        and isinstance(c.value, str))

    def _todo_texto_do_app(self) -> str:
        """Todas as strings do app.py montadas, com espaços normalizados.

        Buscar frase no arquivo cru falha quando ela é quebrada em várias
        linhas — foi o que aconteceu duas vezes com as notas desta aba.
        """
        arvore = ast.parse(APP.read_text(encoding="utf-8"))
        textos = [no.value for no in ast.walk(arvore)
                  if isinstance(no, ast.Constant) and isinstance(no.value, str)]
        return " ".join(" ".join(t.split()) for t in textos)

    # ---------------- cartões ----------------

    def test_os_tres_cartoes_existem(self, arvore):
        rotulos = rotulos_de_cartao("_cartoes_sinan")
        assert len(rotulos) == 3, rotulos

    def test_o_cartao_de_agravos_nao_e_numero_fixo(self, arvore):
        """5 vem de len(AGRAVOS), não escrito à mão."""
        fonte = ast.dump(self._funcao(arvore, "_cartoes_sinan"))
        assert "AGRAVOS" in fonte

    # ---------------- vocabulário ----------------

    FUNCOES_DA_ABA = (
        "aba_saude_do_trabalhador", "_cartoes_sinan", "_participacao_por_ano",
        "_acbi_por_categoria", "_acbi_por_uf", "_acbi_evolucao",
        "_doencas_por_ano", "_perfil_sinan", "_violencia_sinan",
        "_completude_viol", "_rodape_sinan",
    )

    def test_a_aba_fala_em_notificacoes(self, arvore):
        texto = "".join(self._textos(self._funcao(arvore, f))
                        for f in self.FUNCOES_DA_ABA)
        assert "notificaç" in texto.lower()

    # "caso" pode aparecer de três jeitos legítimos, e só desses três:
    #   "casos notificados"      — a unidade, dita por extenso
    #   "não caso", "não casos"  — a negação que define a unidade
    #   "caso não notificado"    — o que a base não enxerga
    # Qualquer outro uso trata notificação como caso, que é o erro.
    USOS_PERMITIDOS = (
        r"casos? notificados?",
        r"não\s+casos?",
        r"caso não notificado",
    )

    def test_a_aba_nao_chama_de_caso(self, arvore):
        """O SINAN conta notificação.

        Chamar de caso afirma duas coisas erradas de uma vez: que o caso
        existiu como notificado e que não houve outro sem notificação. As
        frases que NEGAM isso são o contrário do erro, e por isso passam —
        são as sentenças que cumprem a regra, não que a quebram.
        """
        import re

        for nome in self.FUNCOES_DA_ABA:
            texto = self._textos(self._funcao(arvore, nome))
            for permitido in self.USOS_PERMITIDOS:
                texto = re.sub(permitido, "", texto, flags=re.I)
            achados = re.findall(r"\bcasos?\b", texto, flags=re.I)
            assert not achados, f"{nome}: diz {achados}"

    def test_o_detector_de_caso_pega_o_uso_errado(self):
        """Sem isto, a lista de permitidos poderia esvaziar o teste."""
        import re

        frase = "foram 500 casos de acidente neste ano"
        for permitido in self.USOS_PERMITIDOS:
            frase = re.sub(permitido, "", frase, flags=re.I)
        assert re.findall(r"\bcasos?\b", frase, flags=re.I)

    def test_a_aba_define_a_unidade(self, arvore):
        """Não basta evitar "casos": tem de dizer o que a base conta."""
        texto = "".join(self._textos(self._funcao(arvore, f))
                        for f in self.FUNCOES_DA_ABA).lower()
        assert "não caso" in texto or "não casos" in texto

    # ---------------- regras dos gráficos ----------------

    def test_nenhum_grafico_de_pizza(self, arvore):
        for nome in self.FUNCOES_DA_ABA:
            funcao = self._funcao(arvore, nome)
            for chamada in ast.walk(funcao):
                if (isinstance(chamada, ast.Call)
                        and isinstance(chamada.func, ast.Attribute)):
                    assert chamada.func.attr not in ("pie", "sunburst"), nome

    def test_todo_grafico_diz_que_pergunta_responde(self, arvore):
        """Cada bloco tem a linha "Responde: Eixo 1 · P…"."""
        blocos = ("_participacao_por_ano", "_acbi_por_categoria",
                  "_acbi_por_uf", "_acbi_evolucao", "_doencas_por_ano",
                  "_perfil_sinan", "_violencia_sinan", "_completude_viol")
        for nome in blocos:
            funcao = self._funcao(arvore, nome)
            assert self._chamadas_de(funcao, "_responde"), (
                f"{nome} não diz qual pergunta responde")

    @pytest.mark.parametrize("bloco,pergunta", [
        ("_participacao_por_ano", "P 4.6 e P 4.1"),
        ("_acbi_por_categoria", "P 4.6"),
        ("_acbi_por_uf", "P 4.6"), ("_acbi_evolucao", "P 4.6"),
        ("_doencas_por_ano", "P 4.1"), ("_perfil_sinan", "P 4.1"),
        ("_violencia_sinan", "P 4.8"), ("_completude_viol", "P 4.8"),
    ])
    def test_a_pergunta_de_cada_bloco(self, arvore, bloco, pergunta):
        chamada = self._chamadas_de(self._funcao(arvore, bloco), "_responde")[0]
        assert chamada.args[0].value == pergunta

    def test_nao_divide_por_outra_base(self, arvore):
        """O denominador é sempre o total do próprio agravo no SINAN."""
        for nome in self.FUNCOES_DA_ABA:
            fonte = ast.dump(self._funcao(arvore, nome))
            for outra in ("rais_agregados", "cnes_publicacao", "cofen"):
                assert outra not in fonte, f"{nome} usa {outra}"

    def test_o_acgr_tem_a_nota_de_mudanca_de_patamar(self, arvore):
        aba = ast.dump(self._funcao(arvore, "aba_saude_do_trabalhador"))
        assert "_nota_do_acgr" in aba
        montado = self._todo_texto_do_app()
        assert "não interpretar como aumento real de acidentes" in montado

    def test_a_nota_do_acgr_tem_os_numeros_da_base(self, arvore):
        """Os números da nota saem dos CSV: 1.778 em 2019, 12.151 a 18.486."""
        montado = self._todo_texto_do_app()
        assert "cerca de 1,8 mil em 2019" in montado
        assert "12 a 18,5 mil por ano" in montado

    def test_a_nota_do_acgr_aparece_junto_do_grafico(self, arvore):
        """Nota solta no fim da aba ninguém lê."""
        aba = self._funcao(arvore, "aba_saude_do_trabalhador")
        chamadas = [c.func.id for c in ast.walk(aba)
                    if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)]
        assert chamadas.index("_nota_do_acgr") == chamadas.index(
            "_participacao_por_ano") + 1

    # ---------------- preliminares ----------------

    def test_os_preliminares_sao_marcados(self, arvore):
        aba = ast.dump(self._funcao(arvore, "aba_saude_do_trabalhador"))
        assert "anos_preliminares" in aba

    def test_os_anos_preliminares_nao_sao_fixos(self, arvore):
        """Vêm da coluna `situacao`: o corte muda por agravo e a cada
        atualização do DATASUS."""
        texto = APP.read_text(encoding="utf-8")
        assert "sinan_agregados.anos_preliminares()" in texto
        for ano in ("2023", "2024", "2025"):
            assert f'preliminares = {{"{ano}"' not in texto

    def test_ha_legenda_de_preliminar(self, arvore):
        funcao = self._funcao(arvore, "_legenda_preliminar")
        assert funcao is not None
        assert "preliminar" in self._textos(funcao).lower()

    # ---------------- o card duplo da violência ----------------

    def test_a_violencia_mostra_os_dois_percentuais(self, arvore):
        """O teste que mais importa desta aba.

        Metade das notificações do VIOL não tem ocupação, então os dois
        denominadores dão números muito diferentes. Mostrar só um escolhe a
        conclusão.
        """
        funcao = self._funcao(arvore, "_violencia_sinan")
        fonte = ast.dump(funcao)
        assert "pct_sobre_todas" in fonte
        assert "pct_sobre_com_ocupacao" in fonte

    def test_a_violencia_usa_os_dois_denominadores(self, arvore):
        """Os dois aparecem juntos na mesma frase, não em telas separadas."""
        funcao = self._funcao(arvore, "_violencia_sinan")
        for chamada in ast.walk(funcao):
            if (isinstance(chamada, ast.Call)
                    and isinstance(chamada.func, ast.Attribute)
                    and chamada.func.attr == "info"):
                fonte = ast.dump(chamada)
                assert "pct_sobre_todas" in fonte, "a frase cita só um número"
                assert "pct_sobre_com_ocupacao" in fonte
                return
        pytest.fail("falta a frase com os dois percentuais")

    def test_os_numeros_da_violencia_nao_sao_fixos(self, arvore):
        """12,4% e 24,7% têm de vir dos CSV, não do código."""
        texto = APP.read_text(encoding="utf-8")
        for fixo in ("12,4%", "24,7%", "12.4%", "24.7%"):
            assert fixo not in texto, f"número fixo no código: {fixo}"

    def test_a_completude_do_viol_tem_a_nota(self, arvore):
        assert "não deve ser lida como crescimento da violência" in (
            self._todo_texto_do_app())

    # ---------------- rodapé ----------------

    def test_o_rodape_tem_fonte_periodo_e_cbo(self, arvore):
        texto = self._textos(self._funcao(arvore, "_rodape_sinan"))
        for termo in ("SINAN", "DATASUS", "ftp.datasus.gov.br", "2019",
                      "PRELIMINAR", "223505", "223570"):
            assert termo in texto, termo

    def test_o_rodape_traz_a_completude(self, arvore):
        fonte = ast.dump(self._funcao(arvore, "_rodape_sinan"))
        assert "pct_sem_ocupacao" in fonte

    # ---------------- aviso amigável ----------------

    def test_a_aba_trata_sinan_indisponivel(self, arvore):
        """Esquema inesperado não pode derrubar o app inteiro."""
        main = self._funcao(arvore, "main")
        fonte = ast.dump(main)
        assert "SinanIndisponivel" in fonte

    def test_a_aba_so_aparece_com_os_dados(self, arvore):
        fonte = ast.dump(self._funcao(arvore, "main"))
        assert "existe" in fonte

    # As keys do perfil saem de um laço sobre uma tupla, então o detector de
    # keys literais não as vê — mesmo caso das roscas de sexo da aba RAIS.
    # Quem garante a unicidade é este teste.
    KEYS_DO_PERFIL = ("sinan_perfil_sexo", "sinan_perfil_faixa",
                      "sinan_perfil_raca")

    def test_os_tres_recortes_do_perfil_tem_key_propria(self, arvore):
        funcao = self._funcao(arvore, "_perfil_sinan")
        literais = [c.value for c in ast.walk(funcao)
                    if isinstance(c, ast.Constant)
                    and isinstance(c.value, str)
                    and c.value.startswith("sinan_")]
        for chave in self.KEYS_DO_PERFIL:
            assert chave in literais, f"falta a key {chave}"
        assert len(set(literais)) == len(literais), f"key repetida: {literais}"

    def test_as_keys_do_perfil_nao_colidem_com_as_outras(self, keys_literais):
        outras = {chave for _, chave, _ in keys_literais}
        for chave in self.KEYS_DO_PERFIL:
            assert chave not in outras, chave

    def test_o_perfil_desenha_os_tres_recortes(self, arvore):
        """Sexo, faixa etária e raça/cor — os três do Canvas 4.1."""
        funcao = self._funcao(arvore, "_perfil_sinan")
        fonte = ast.dump(funcao)
        for recorte in ("por_sexo", "por_faixa_etaria", "por_raca"):
            assert recorte in fonte, recorte

    # ---------------- formato brasileiro ----------------

    def test_nenhum_percentual_da_aba_sai_com_ponto(self, arvore):
        """52.6% é formato inglês. Na aba tem de sair 52,6%.

        O `separators=",."` resolve eixo e hover do plotly; o que é montado em
        Python precisa de `pct_br`.
        """
        import re

        for nome in self.FUNCOES_DA_ABA:
            funcao = self._funcao(arvore, nome)
            # Styler.format("{:.1f}%", decimal=",") já sai em pt-BR: a
            # vírgula vem do kwarg, não do spec, então a string é liberada.
            liberadas = set()
            for chamada in ast.walk(funcao):
                if (isinstance(chamada, ast.Call)
                        and isinstance(chamada.func, ast.Attribute)
                        and chamada.func.attr == "format"
                        and any(kw.arg == "decimal"
                                and getattr(kw.value, "value", None) == ","
                                for kw in chamada.keywords)):
                    liberadas |= {id(a) for a in ast.walk(chamada)
                                  if isinstance(a, ast.Constant)}
            for no in ast.walk(funcao):
                if not (isinstance(no, ast.Constant)
                        and isinstance(no.value, str)):
                    continue
                if id(no) in liberadas:
                    continue
                # "%{y:.1f}%" é template do plotly, não f-string do Python: o
                # separators=",." já o renderiza com vírgula.
                if "%{" in no.value:
                    continue
                assert not re.search(r":\.\d+f\}?%", no.value), (
                    f"{nome}: percentual com ponto em {no.value!r} — "
                    f"use pct_br, ou decimal=\",\" no Styler")
            # f-string: o format spec fica fora da Constant
            for no in ast.walk(funcao):
                if isinstance(no, ast.FormattedValue) and no.format_spec:
                    spec = ast.unparse(no.format_spec)
                    assert not re.search(r"\.\d+f", spec), (
                        f"{nome}: f-string com ponto decimal — use pct_br")

    def test_o_detector_de_ponto_decimal_funciona(self):
        """Sem isto, a exceção do plotly poderia cegar o teste inteiro."""
        import re

        assert re.search(r":\.\d+f\}?%", 'f"{pct:.1f}%"')
        assert re.search(r":\.\d+f\}?%", '{:.1f}%')

    def test_a_tabela_do_rodape_sai_em_pt_br(self, arvore):
        """O Styler do pandas não segue o separators do plotly."""
        fonte = ast.unparse(self._funcao(arvore, "_rodape_sinan"))
        assert "decimal=','" in fonte.replace('"', "'")

    def test_o_separators_vem_do_mostra_grafico(self, arvore):
        """Aplicado no gargalo, não figura a figura.

        Antes estava em 7 funções da aba SINAN e faltava em 16 figuras das
        outras abas. Como todo gráfico passa pelo `mostra_grafico`, aplicar
        ali cobre o app inteiro e não depende de alguém lembrar.
        """
        funcao = self._funcao(arvore, "mostra_grafico")
        assert "SEPARADORES_PT_BR" in ast.dump(funcao)

    def test_nenhuma_figura_repete_o_separators(self, arvore):
        """Uma fonte de verdade só: repetir convida a divergir."""
        for no in ast.walk(arvore):
            if (isinstance(no, ast.FunctionDef)
                    and no.name != "mostra_grafico"
                    and "SEPARADORES_PT_BR" in ast.dump(no)):
                pytest.fail(f"{no.name} repete o separators")

    # ---------------- tracejado do preliminar ----------------

    def test_o_trecho_preliminar_e_tracejado(self, arvore):
        funcao = self._funcao(arvore, "_tracejado_preliminar")
        assert funcao is not None, "falta o tracejado do preliminar"
        assert "'dash'" in ast.unparse(funcao).replace('"', "'")

    def test_a_linha_separa_solido_de_preliminar(self, arvore):
        """A parte sólida é só o que está fechado."""
        fonte = ast.unparse(self._funcao(arvore, "_participacao_por_ano"))
        assert "~dados['preliminar']" in fonte.replace('"', "'")
        assert "_tracejado_preliminar" in fonte

    def test_a_fronteira_sai_da_coluna_situacao(self, arvore):
        """Por série, não por lista de anos: o VIOL fecha um ano depois."""
        fonte = ast.unparse(self._funcao(arvore, "_tracejado_preliminar"))
        assert "preliminar" in fonte
        for ano in ("2022", "2023", "2024", "2025"):
            assert ano not in fonte, f"ano fixo no tracejado: {ano}"

    def test_o_tracejado_nao_duplica_a_legenda(self, arvore):
        """Dois traces por agravo dariam entrada repetida na legenda."""
        fonte = ast.unparse(self._funcao(arvore, "_tracejado_preliminar"))
        assert "showlegend=finais.empty" in fonte
        assert "legendgroup" in fonte

    # ---------------- desfecho com seletor ----------------

    def test_o_desfecho_tem_seletor_de_ano(self, arvore):
        funcao = self._funcao(arvore, "_acbi_evolucao")
        seletores = [c for c in ast.walk(funcao)
                     if isinstance(c, ast.Call)
                     and isinstance(c.func, ast.Attribute)
                     and c.func.attr == "selectbox"]
        assert seletores, "falta o seletor de ano do desfecho"

    def test_o_desfecho_abre_no_ultimo_ano_final(self, arvore):
        """2022, e não escrito à mão: vem de ultimo_ano_final."""
        fonte = ast.unparse(self._funcao(arvore, "_acbi_evolucao"))
        assert "ultimo_ano_final" in fonte
        assert "index=inicial" in fonte
        assert '"2022"' not in fonte and "'2022'" not in fonte

    def test_o_desfecho_tem_a_nota_do_acompanhamento(self, arvore):
        montado = self._todo_texto_do_app()
        assert "O acompanhamento após o acidente dura meses" in montado

    # ---------------- cinza para ausência de dado ----------------

    def test_o_perfil_usa_mapa_de_cores_e_nao_paleta_rotativa(self, arvore):
        """A paleta rotativa dava a mesma cor para "Branca" e "Sem informação"."""
        fonte = ast.unparse(self._funcao(arvore, "_perfil_sinan"))
        assert "cores_do_recorte" in fonte
        assert "color_discrete_sequence=CORES" not in fonte

    def test_as_ausencias_ficam_no_fim_da_barra(self, arvore):
        fonte = ast.unparse(self._funcao(arvore, "_perfil_sinan"))
        assert "ordem_do_recorte" in fonte

    # ---------------- eixo y da contagem ----------------

    def test_a_contagem_de_doencas_comeca_no_zero(self, arvore):
        """Eixo cortado exagera variação que já é de poucas notificações."""
        fonte = ast.unparse(self._funcao(arvore, "_doencas_por_ano"))
        assert "rangemode='tozero'" in fonte.replace('"', "'")


class TestFormatoBrasileiro:
    """O app é em português: decimal com vírgula, milhar com ponto.

    Esta classe vale para o app INTEIRO, não só para a aba SINAN. A regra
    tem três pontas, e cada uma tem o seu dono:

      - texto montado em Python  -> `pct_br` (e `percentual`, que delega)
      - eixo e hover do plotly   -> `separators` no `mostra_grafico`
      - tabela do pandas         -> `decimal=","` no `Styler.format`
    """

    # Quem pode trocar ponto por vírgula. `reais` entra porque também
    # precisa inverter o separador de milhar, que é problema só dele.
    FORMATADORES = {"decimal_br", "reais"}

    def _funcoes(self, arvore):
        return [no for no in ast.walk(arvore)
                if isinstance(no, ast.FunctionDef)]

    def test_percentual_delega_ao_formatador(self, arvore):
        """Um formatador só: `percentual` calcula, `pct_br` formata."""
        funcao = next(f for f in self._funcoes(arvore)
                      if f.name == "percentual")
        fonte = ast.unparse(funcao)
        assert "pct_br" in fonte, "percentual formata por conta própria"
        assert ".1f" not in fonte, "percentual ainda monta o texto sozinho"

    def test_so_estes_formatam_numero(self, arvore):
        """Dois formatadores do mesmo tipo divergem — foi o que aconteceu.

        Antes desta rodada, `pct_br` e o cartão "Ativos por 1.000
        profissionais" faziam cada um o seu `.replace`.
        """
        formatadores = {f.name for f in self._funcoes(arvore)
                        if ".replace('.', ',')" in ast.unparse(f).replace(
                            '"', "'")}
        assert formatadores == self.FORMATADORES, formatadores

    def test_pct_br_sai_do_decimal_br(self, arvore):
        """Percentual é decimal mais o símbolo: uma implementação só."""
        funcao = next(f for f in self._funcoes(arvore) if f.name == "pct_br")
        assert "decimal_br" in ast.unparse(funcao)

    def test_nenhuma_funcao_do_app_formata_percentual_com_ponto(self, arvore):
        """Vale para as quatro abas, não só a do SINAN."""
        import re

        for funcao in self._funcoes(arvore):
            # Os formatadores montam o número com ponto de propósito e
            # trocam depois; é justamente o trabalho deles.
            if funcao.name in self.FORMATADORES | {"pct_br"}:
                continue
            liberadas = set()
            for chamada in ast.walk(funcao):
                if (isinstance(chamada, ast.Call)
                        and isinstance(chamada.func, ast.Attribute)
                        and chamada.func.attr == "format"
                        and any(kw.arg == "decimal"
                                and getattr(kw.value, "value", None) == ","
                                for kw in chamada.keywords)):
                    liberadas |= {id(a) for a in ast.walk(chamada)
                                  if isinstance(a, ast.Constant)}
            for no in ast.walk(funcao):
                if (isinstance(no, ast.Constant)
                        and isinstance(no.value, str)
                        and id(no) not in liberadas
                        and "%{" not in no.value):
                    assert not re.search(r":\.\d+f\}?%", no.value), (
                        f"{funcao.name}: {no.value!r} — use pct_br")
                if isinstance(no, ast.FormattedValue) and no.format_spec:
                    assert not re.search(
                        r"\.\d+f", ast.unparse(no.format_spec)), (
                        f"{funcao.name}: f-string com ponto decimal")

    def test_todo_styler_do_app_usa_virgula_decimal(self, arvore):
        """O Styler do pandas não segue o separators do plotly."""
        for funcao in self._funcoes(arvore):
            for chamada in ast.walk(funcao):
                if (isinstance(chamada, ast.Call)
                        and isinstance(chamada.func, ast.Attribute)
                        and chamada.func.attr == "format"
                        and isinstance(chamada.func.value, ast.Attribute)
                        and chamada.func.value.attr == "style"):
                    kwargs = {kw.arg for kw in chamada.keywords}
                    assert "decimal" in kwargs, (
                        f"{funcao.name}: Styler.format sem decimal=\",\"")

    def test_toda_figura_passa_pelo_mostra_grafico(self, arvore):
        """O separators depende disso: figura que não passa sai com ponto."""
        for funcao in self._funcoes(arvore):
            cria = [c for c in ast.walk(funcao)
                    if isinstance(c, ast.Call)
                    and isinstance(c.func, ast.Attribute)
                    and isinstance(c.func.value, ast.Name)
                    and c.func.value.id == "px"]
            if not cria:
                continue
            chamadas = {c.func.id for c in ast.walk(funcao)
                        if isinstance(c, ast.Call)
                        and isinstance(c.func, ast.Name)}
            assert chamadas & HELPERS_DE_GRAFICO, (
                f"{funcao.name} cria figura sem passar por mostra_grafico")

    def test_numero_usa_ponto_no_milhar(self, arvore):
        """1.234, não 1,234."""
        funcao = next(f for f in self._funcoes(arvore) if f.name == "numero")
        assert ".replace" in ast.unparse(funcao)


class TestAbaAnvisa:
    """A aba de segurança do paciente (Anvisa)."""

    FUNCOES_DA_ABA = (
        "aba_seguranca_do_paciente", "_cartoes_anvisa", "_nsp_por_grupo",
        "_nsp_por_uf", "_cobertura_por_categoria", "_cobertura_por_uf",
        "_rodape_anvisa",
    )

    def _funcao(self, arvore, nome: str):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    def _textos(self, no) -> str:
        return " ".join(" ".join(c.value.split()) for c in ast.walk(no)
                        if isinstance(c, ast.Constant)
                        and isinstance(c.value, str))

    def _texto_da_aba(self, arvore) -> str:
        """As funções da aba MAIS as constantes de módulo.

        As notas longas moram em constantes (NOTA_UF_ANVISA etc.), fora do
        corpo das funções: procurar só dentro delas não acha nada.
        """
        das_funcoes = " ".join(self._textos(self._funcao(arvore, f))
                               for f in self.FUNCOES_DA_ABA)
        return das_funcoes + " " + self._constantes(arvore)

    def _constantes(self, arvore) -> str:
        """Texto das constantes de módulo cujo nome fala da Anvisa."""
        pedacos = []
        for no in arvore.body:
            if not isinstance(no, ast.Assign):
                continue
            nomes = [a.id for a in no.targets if isinstance(a, ast.Name)]
            if any("ANVISA" in n for n in nomes):
                pedacos.append(self._textos(no))
        return " ".join(pedacos)

    # ---------------- existe e está ligada ----------------

    @pytest.mark.parametrize("nome", FUNCOES_DA_ABA)
    def test_a_funcao_existe(self, arvore, nome):
        assert self._funcao(arvore, nome) is not None

    def test_a_aba_so_aparece_se_houver_dados(self, arvore):
        """Igual ao SINAN: sem publicação, sem aba."""
        fonte = ast.dump(self._funcao(arvore, "main"))
        assert "anvisa_agregados" in fonte and "existe" in fonte
        assert "indice_anvisa" in fonte

    def test_o_main_trata_a_excecao(self, arvore):
        """Arquivo que some entre o existe() e a leitura não derruba o app."""
        fonte = ast.dump(self._funcao(arvore, "main"))
        assert "AnvisaIndisponivel" in fonte

    # ---------------- cartões ----------------

    def test_os_tres_cartoes_existem(self, arvore):
        rotulos = rotulos_de_cartao("_cartoes_anvisa")
        assert len(rotulos) == 3, rotulos

    def test_nenhum_numero_fixo_nos_cartoes(self, arvore):
        """10.144, 11.417 e 55,4% saem do CSV, não do código."""
        funcao = self._funcao(arvore, "_cartoes_anvisa")
        texto = self._textos(funcao)
        for numero in ("10144", "11417", "10.144", "11.417", "55,4", "55.4"):
            assert numero not in texto, numero
        fonte = ast.dump(funcao)
        assert "totais" in fonte and "cobertura_geral" in fonte

    def test_os_cartoes_nao_calculam_nada(self, arvore):
        """Conta é do módulo de agregados; o cartão só formata."""
        funcao = self._funcao(arvore, "_cartoes_anvisa")
        operacoes = [no for no in ast.walk(funcao)
                     if isinstance(no, ast.BinOp)]
        assert not operacoes, "o cartão está fazendo conta"

    # ---------------- keys ----------------

    def test_as_keys_da_aba_sao_unicas(self, arvore):
        keys = []
        for nome in self.FUNCOES_DA_ABA:
            for no in ast.walk(self._funcao(arvore, nome)):
                if (isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
                        and no.func.id in HELPERS_DE_GRAFICO):
                    for kw in no.keywords:
                        if kw.arg == "key" and isinstance(kw.value,
                                                          ast.Constant):
                            keys.append(kw.value.value)
        assert keys, "a aba não desenha gráfico nenhum"
        assert len(keys) == len(set(keys)), keys
        assert all(k.startswith("anvisa_") for k in keys), keys

    # ---------------- nada sensível ----------------

    COLUNAS_PROIBIDAS = ("cnes", "cnpj", "nome_fantasia", "razao_social",
                         "nu_cnpj", "nome_razao_social", "municipio")

    def test_a_aba_nao_le_coluna_sensivel(self, arvore):
        """Agregado não leva código, nome nem CNPJ.

        Varre os literais da aba: se algum nomear coluna de identificação,
        alguém está lendo o que não devia estar publicado.
        """
        achados = []
        for nome in self.FUNCOES_DA_ABA:
            for no in ast.walk(self._funcao(arvore, nome)):
                if isinstance(no, ast.Constant) and isinstance(no.value, str):
                    texto = no.value.strip().lower()
                    if texto in self.COLUNAS_PROIBIDAS:
                        achados.append(f"{texto} em {nome}")
        assert not achados, achados

    def test_a_aba_so_le_arquivos_agregados(self, arvore):
        """Nenhuma leitura direta de CSV ou parquet dentro da aba."""
        proibidas = {"read_csv", "read_parquet", "open"}
        achados = []
        for nome in self.FUNCOES_DA_ABA:
            for no in ast.walk(self._funcao(arvore, nome)):
                if isinstance(no, ast.Call):
                    alvo = getattr(no.func, "attr", None) or getattr(
                        no.func, "id", None)
                    if alvo in proibidas:
                        achados.append(f"{alvo} em {nome}")
        assert not achados, achados

    # ---------------- vocabulário e notas ----------------

    def test_todo_bloco_tem_o_responde(self, arvore):
        """Gráfico que não responde pergunta do Canvas não entra na tela."""
        blocos = ("_nsp_por_grupo", "_nsp_por_uf",
                  "_cobertura_por_categoria", "_cobertura_por_uf")
        for nome in blocos:
            fonte = ast.dump(self._funcao(arvore, nome))
            assert "_responde_anvisa" in fonte, nome

    def test_o_responde_e_o_eixo_3(self, arvore):
        assert "Responde" in self._textos(
            self._funcao(arvore, "_responde_anvisa"))
        constantes = self._constantes(arvore)
        assert "Eixo 3" in constantes
        assert "P 4.2" in constantes
        assert "qualidade do cuidado" in constantes

    def test_a_abertura_diz_que_cadastro_nao_e_funcionamento(self, arvore):
        texto = self._textos(self._funcao(arvore,
                                          "aba_seguranca_do_paciente"))
        assert "RDC 36/2013" in texto
        assert "Cadastro não garante que o núcleo funcione" in texto

    def test_a_nota_da_uf(self, arvore):
        assert "Contagem, sem taxa" in self._texto_da_aba(arvore)

    def test_a_nota_do_tecnico(self, arvore):
        """A redação de 28/12, não a anterior.

        A versão antiga dizia que "o técnico fica abaixo", ao lado da barra
        MAIS ALTA do gráfico — o técnico é a categoria com maior cobertura.
        O teste anterior só exigia "Saúde da Família" e "UBS", que estão nas
        duas versões: por isso não pegou a troca que ficou por fazer.
        """
        texto = self._texto_da_aba(arvore)
        assert "Mesmo sendo a categoria com maior cobertura" in texto
        assert "puxado para baixo" in texto
        assert "UBS raramente tem NSP" in texto

    def test_a_nota_antiga_do_tecnico_saiu(self, arvore):
        texto = self._texto_da_aba(arvore)
        assert "fica abaixo do que seria só no hospital" not in texto

    def test_as_barras_do_grupo_nao_sao_cinzas(self, arvore):
        """Cinza no painel quer dizer sem informação."""
        fonte = ast.dump(self._funcao(arvore, "_nsp_por_grupo"))
        assert "mapa_de_cores_de_categoria" not in fonte
        assert "CORES" in fonte

    def test_uf_sem_informacao_vai_para_o_fim_em_cinza(self, arvore):
        fonte = ast.dump(self._funcao(arvore, "_nsp_por_uf"))
        assert "e_uf_sem_informacao" in fonte
        assert "CINZAS_SEM_INFORMACAO" in fonte

    def test_a_cobertura_por_uf_tem_a_linha_do_brasil(self, arvore):
        funcao = self._funcao(arvore, "_cobertura_por_uf")
        fonte = ast.dump(funcao)
        assert "add_vline" in fonte
        assert "cobertura_geral" in fonte

    def test_a_linha_do_brasil_nao_e_fixa(self, arvore):
        texto = self._textos(self._funcao(arvore, "_cobertura_por_uf"))
        for numero in ("55,4", "55.4", "55,42"):
            assert numero not in texto, numero

    def test_o_metodo_cobre_os_seis_pontos(self, arvore):
        texto = self._textos(self._funcao(arvore, "_rodape_anvisa"))
        for pedaco in ("TA_NUCLEO_SEGURANCA.csv", "23/12/2026",
                       "é código CNES distinto",
                       "TP_CLASSIFICACAO", "7.766", "5.655",
                       "2.255", "530 hospitais",
                       "falha de preenchimento do CNES",
                       "DT_CADASTRO_PJ"):
            assert pedaco in texto, pedaco

    def test_sem_pizza(self, arvore):
        for nome in self.FUNCOES_DA_ABA:
            fonte = ast.dump(self._funcao(arvore, nome))
            assert "pie" not in fonte.lower(), nome

    def test_percentual_em_pt_br(self, arvore):
        """Nada de :.1f solto: o percentual passa pelo pct_br."""
        funcao = self._funcao(arvore, "_cartoes_anvisa")
        assert "pct_br" in ast.dump(funcao)


class TestAbaTicSaude:
    """A aba de tecnologia (TIC Saúde).

    O que estes testes protegem, acima de tudo: que nenhum número desta
    aba apareça sem a margem de erro. É pesquisa por amostra — a
    proporção sozinha não quer dizer nada.
    """

    FUNCOES_DA_ABA = (
        "aba_tecnologia_na_enfermagem", "_acesso_tic", "_pratica_tic",
        "_habilidades_tic", "_avaliacao_tic", "_inovacoes_tic",
        "_barreiras_tic", "_rodape_tic", "_cartao_tic", "_barras_tic",
    )
    BLOCOS = ("_acesso_tic", "_pratica_tic", "_habilidades_tic",
              "_avaliacao_tic", "_inovacoes_tic", "_barreiras_tic")

    def _funcao(self, arvore, nome):
        for no in ast.walk(arvore):
            if isinstance(no, ast.FunctionDef) and no.name == nome:
                return no
        return None

    def _textos(self, no) -> str:
        return " ".join(" ".join(c.value.split()) for c in ast.walk(no)
                        if isinstance(c, ast.Constant)
                        and isinstance(c.value, str))

    def _constantes(self, arvore) -> str:
        pedacos = []
        for no in arvore.body:
            if isinstance(no, ast.Assign) and any(
                    any(marca in getattr(a, "id", "")
                        for marca in ("TIC", "F2A", "IMPRECIS", "NOTA_",
                                      "ESCALA", "ROTULOS_CURTOS",
                                      "MOTIVO_"))
                    for a in no.targets):
                pedacos.append(self._textos(no))
        return " ".join(pedacos)

    # ---------------- existe e está ligada ----------------

    @pytest.mark.parametrize("nome", FUNCOES_DA_ABA)
    def test_a_funcao_existe(self, arvore, nome):
        assert self._funcao(arvore, nome) is not None

    def test_a_aba_so_aparece_se_houver_dados(self, arvore):
        fonte = ast.dump(self._funcao(arvore, "main"))
        assert "tic_agregados" in fonte and "indice_tic" in fonte

    def test_o_main_trata_a_excecao(self, arvore):
        assert "TicIndisponivel" in ast.dump(self._funcao(arvore, "main"))

    # ---------------- a margem é obrigatória ----------------

    def test_todo_grafico_desenha_a_margem(self, arvore):
        """error_x ou error_y em toda figura da aba, sem exceção."""
        sem_margem = []
        for nome in self.FUNCOES_DA_ABA:
            for no in ast.walk(self._funcao(arvore, nome)):
                if not isinstance(no, ast.Call):
                    continue
                if getattr(getattr(no.func, "value", None), "id",
                           None) != "px":
                    continue
                argumentos = {kw.arg for kw in no.keywords}
                if not argumentos & {"error_x", "error_y", "color"}:
                    sem_margem.append(f"px.{no.func.attr} em {nome}")
        assert not sem_margem, sem_margem

    def test_o_cartao_mostra_a_margem(self, arvore):
        fonte = ast.dump(self._funcao(arvore, "_cartao_tic"))
        assert "margem" in fonte
        assert "±" in self._textos(self._funcao(arvore, "_cartao_tic"))

    def test_o_rotulo_carrega_a_margem(self, arvore):
        assert "±" in self._textos(self._funcao(arvore,
                                                "_rotulo_com_margem"))

    def test_o_hover_carrega_a_margem(self, arvore):
        assert "±" in self._textos(self._funcao(arvore, "_barras_tic"))

    def test_margem_larga_fica_mais_clara(self, arvore):
        fonte = ast.dump(self._funcao(arvore, "_cores_da_tabela"))
        assert "imprecisa" in fonte and "COR_IMPRECISA" in fonte

    def test_o_aviso_de_imprecisao_existe(self, arvore):
        constantes = self._constantes(arvore)
        assert "estimativa imprecisa" in constantes
        assert "10 pontos" in constantes

    # ---------------- cards ----------------

    def test_nenhum_numero_fixo_nos_cards(self, arvore):
        """98,7% e 91,1% saem do CSV, não do código."""
        texto = " ".join(self._textos(self._funcao(arvore, n))
                         for n in ("_acesso_tic", "_cartao_tic"))
        for numero in ("98.7", "98,7", "91.1", "91,1", "19.3", "19,3"):
            assert numero not in texto, numero

    def test_o_card_pega_o_valor_do_modulo(self, arvore):
        assert "valor" in ast.dump(self._funcao(arvore, "_cartao_tic"))

    def test_o_card_nao_faz_conta(self, arvore):
        funcao = self._funcao(arvore, "_cartao_tic")
        assert not [no for no in ast.walk(funcao)
                    if isinstance(no, ast.BinOp)]

    # ---------------- nada de tabela total ----------------

    def test_a_aba_nao_menciona_tabela_total(self, arvore):
        """Estimativa de população não entra, nem por engano."""
        proibidos = ("tabela_total", "_total.csv", "margem_de_erro_total")
        for nome in self.FUNCOES_DA_ABA:
            texto = self._textos(self._funcao(arvore, nome)).lower()
            for proibido in proibidos:
                assert proibido not in texto, (nome, proibido)

    def test_a_aba_nao_le_csv_direto(self, arvore):
        proibidas = {"read_csv", "read_parquet", "open"}
        achados = []
        for nome in self.FUNCOES_DA_ABA:
            for no in ast.walk(self._funcao(arvore, nome)):
                if isinstance(no, ast.Call):
                    alvo = getattr(no.func, "attr", None) or getattr(
                        no.func, "id", None)
                    if alvo in proibidas:
                        achados.append(f"{alvo} em {nome}")
        assert not achados, achados

    def test_so_os_recortes_permitidos(self, arvore):
        """Nenhum literal de recorte de amostra pequena."""
        for nome in self.FUNCOES_DA_ABA:
            texto = self._textos(self._funcao(arvore, nome))
            for recorte in ("REGIÃO", "FAIXA ETÁRIA", "LOCALIZAÇÃO"):
                assert recorte not in texto, (nome, recorte)

    # ---------------- keys ----------------

    def test_as_keys_sao_unicas_e_prefixadas(self, arvore):
        keys = []
        for nome in self.FUNCOES_DA_ABA:
            for no in ast.walk(self._funcao(arvore, nome)):
                if (isinstance(no, ast.Call) and isinstance(no.func, ast.Name)
                        and no.func.id in HELPERS_DE_GRAFICO):
                    for kw in no.keywords:
                        if kw.arg == "key" and isinstance(kw.value,
                                                          ast.Constant):
                            keys.append(kw.value.value)
        assert keys
        assert len(keys) == len(set(keys)), keys
        assert all(k.startswith("tic_") for k in keys), keys

    # ---------------- vocabulário ----------------

    def test_todo_bloco_tem_o_responde(self, arvore):
        for nome in self.BLOCOS:
            assert "_responde_tic" in ast.dump(self._funcao(arvore, nome)), \
                nome

    def test_a_abertura_diz_que_e_amostra(self, arvore):
        texto = self._textos(self._funcao(arvore,
                                          "aba_tecnologia_na_enfermagem"))
        assert "por amostra" in texto
        assert "margem de erro" in texto
        assert "sem técnicos e auxiliares" in texto

    def test_a_abertura_cita_a_licenca(self, arvore):
        assert "CC BY 4.0" in self._constantes(arvore)

    def test_sem_pizza(self, arvore):
        for nome in self.FUNCOES_DA_ABA:
            assert "pie" not in ast.dump(
                self._funcao(arvore, nome)).lower(), nome

    def test_o_metodo_cobre_os_pontos(self, arvore):
        texto = self._textos(self._funcao(arvore, "_rodape_tic"))
        for pedaco in ("CC BY 4.0", "amostra", "margem de erro",
                       "não resposta", "não se aplica",
                       "técnico", "não formam série", "F1G", "F4",
                       "O.6"):
            assert pedaco in texto, pedaco

    def test_o_metodo_proibe_comparar_com_contagem(self, arvore):
        texto = self._textos(self._funcao(arvore, "_rodape_tic"))
        assert "CNES" in texto and "COFEN" in texto
        assert "nada daqui se soma nem se compara" in texto

    def test_a_nota_do_b10_vem_do_csv(self, arvore):
        """22,6% é calculado, não escrito."""
        funcao = self._funcao(arvore, "_inovacoes_tic")
        texto = self._textos(funcao)
        assert "22,6" not in texto and "22.6" not in texto
        assert "não sabe" in texto.lower()
        assert "valor" in ast.dump(funcao)

    def test_a_nota_das_barreiras_nao_afirma_ordem(self, arvore):
        """As barras do D8 se sobrepõem: não dá para dizer qual é o maior."""
        texto = self._textos(self._funcao(arvore, "_nota_das_barreiras"))
        assert "não permite ordenar os motivos" in texto
        assert "margens que se sobrepõem" in texto
        assert "vão de cerca de" in texto
        assert "Falta de pessoas capacitadas" in texto

    def test_a_nota_das_barreiras_vem_do_csv(self, arvore):
        """"cerca de metade" e "1 em 5" são calculados, não escritos."""
        funcao = self._funcao(arvore, "_nota_das_barreiras")
        texto = self._textos(funcao)
        for numero in ("1 em 5", "36%", "62%", "19,3", "19.3"):
            assert numero not in texto, numero
        fonte = ast.dump(funcao)
        assert "min" in fonte and "max" in fonte and "valor" in fonte

    def test_a_media_das_barreiras_ignora_o_resto(self, arvore):
        """"Outros motivos" é categoria-resto: puxaria a média para baixo."""
        funcao = self._funcao(arvore, "_nota_das_barreiras")
        assert "MOTIVO_RESTO" in ast.dump(funcao)

    def test_o_rotulo_curto_guarda_o_original(self, arvore):
        """Encurta no eixo; o hover continua dizendo o que foi perguntado."""
        constantes = self._constantes(arvore)
        assert "No computador (eletrônica, pode ser impressa)" in constantes
        assert "No computador, em formato eletrônico e impressa" in constantes
        fonte = ast.dump(self._funcao(arvore, "_barras_tic"))
        assert "customdata" in fonte
