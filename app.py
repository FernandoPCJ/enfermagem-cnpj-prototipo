"""
app.py — protótipo exploratório para o time de design: mostra QUAIS DADOS
existem sobre estabelecimentos de enfermagem (CNAE 8650-0/01) na base pública
de CNPJ da Receita Federal.

Lê apenas os parquets de dados/processados (gerados por preparar_dados.py).
Nenhuma tela lista estabelecimentos individualmente: só agregados.

Rodar:  streamlit run app.py

Sobre as `key`: o mesmo gráfico aparece em mais de uma aba (a situação
cadastral está na visão geral e no perfil das empresas). Sem uma key explícita,
o Streamlit gera o id do elemento a partir dos parâmetros e dois gráficos
iguais colidem (StreamlitDuplicateElementId). Por isso toda função de gráfico
exige `key`, e cada chamada usa o prefixo da aba. Mantenha as keys literais e
únicas — tests/test_app_keys.py verifica isso.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

import cnpj_agregados as agregados
import cofen
import cruzamento
from cnpj_publicacao import (
    COLUNA_EMPRESA_ID,
    PASTA_PUBLICADO,
    caminho_dicionario,
    caminho_parquet_publicado,
    le_dicionario,
)
from cnpj_layout import (
    ORDEM_OPCAO,
    ORDEM_REGIOES,
    ROTULO_SEM_REGISTRO_SIMPLES,
    TEXTO_OCULTO,
    codigo_ibge_da_uf,
    detecta_chave_geojson,
    rotulo_ano_parcial,
)

# O app lê SÓ de publicado/: o parquet completo, com razão social, CNPJ,
# endereço e contatos, nunca sai da máquina de quem prepara os dados.
PASTA_GEO = Path("dados/geo")
ARQUIVO_GEOJSON = PASTA_GEO / "br_uf.geojson"

# Paleta sóbria, legível em claro e escuro
CORES = ["#3E6E8E", "#8E9F3E", "#B4713D", "#6E5A8E", "#3E8E7E", "#8E3E52"]
ALTURA_GRAFICO = 380

st.set_page_config(
    page_title="Dados de enfermagem no CNPJ",
    page_icon="🩺",
    layout="wide",
)


# --------------------------------------------------------------------------
# Carregamento
# --------------------------------------------------------------------------


def competencias_disponiveis() -> list[str]:
    """Competências que têm parquet publicado E dicionário."""
    if not PASTA_PUBLICADO.is_dir():
        return []
    nomes = [
        pasta.name
        for pasta in PASTA_PUBLICADO.iterdir()
        if pasta.is_dir()
        and caminho_parquet_publicado(pasta.name).exists()
        and caminho_dicionario(pasta.name).exists()
    ]
    return sorted(nomes, reverse=True)


@st.cache_data(show_spinner="Carregando os dados publicados...")
def carrega(competencia: str) -> pd.DataFrame:
    return pd.read_parquet(caminho_parquet_publicado(competencia))


@st.cache_data(show_spinner=False)
def carrega_dicionario(competencia: str) -> dict:
    return le_dicionario(competencia)


@st.cache_data(show_spinner="Carregando os dados do COFEN...")
def carrega_cofen(data: str):
    """(por UF, por município, nacional) da coleta publicada do COFEN."""
    return cofen.le_publicacao_cofen(data)


@st.cache_data(show_spinner=False)
def carrega_geojson() -> dict | None:
    if not ARQUIVO_GEOJSON.exists():
        return None
    with ARQUIVO_GEOJSON.open(encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------------
# Auxiliares de apresentação
# --------------------------------------------------------------------------


def mostra_grafico(fig, key: str, altura: int = ALTURA_GRAFICO) -> None:
    """Único ponto que chama st.plotly_chart. `key` é obrigatória."""
    fig.update_layout(height=altura, margin=dict(l=10, r=10, t=50, b=10))
    st.plotly_chart(fig, width="stretch", key=key)


def grafico_barras(contagem: pd.Series, titulo: str, rotulo: str, *, key: str,
                   horizontal: bool = False, altura: int = ALTURA_GRAFICO,
                   ordem_categorias: list[str] | None = None) -> None:
    """Barra simples a partir de uma série de contagens.

    `key` é obrigatória e precisa ser única no app inteiro (o mesmo gráfico
    aparece em abas diferentes).
    """
    if contagem.empty:
        st.info("Sem dados para os filtros escolhidos.")
        return
    dados = contagem.rename_axis(rotulo).reset_index(name="estabelecimentos")
    if horizontal:
        dados = dados.iloc[::-1]
        fig = px.bar(dados, x="estabelecimentos", y=rotulo, orientation="h",
                     title=titulo, color_discrete_sequence=CORES)
    else:
        fig = px.bar(dados, x=rotulo, y="estabelecimentos", title=titulo,
                     color_discrete_sequence=CORES)
    if ordem_categorias:
        # não deixa a ordem das categorias por conta do padrão do plotly
        presentes = [c for c in ordem_categorias if c in set(dados[rotulo])]
        eixo = fig.update_yaxes if horizontal else fig.update_xaxes
        eixo(categoryorder="array",
             categoryarray=presentes[::-1] if horizontal else presentes)
    fig.update_layout(showlegend=False)
    mostra_grafico(fig, key=key, altura=altura)


def percentual(parte: int, total: int) -> str:
    return f"{(parte / total * 100):.1f}%" if total else "—"


def numero(valor) -> str:
    return f"{int(valor):,}".replace(",", ".")


# --------------------------------------------------------------------------
# Barra lateral
# --------------------------------------------------------------------------


def aplica_filtros(df: pd.DataFrame) -> pd.DataFrame:
    st.sidebar.header("Filtros")
    chaves: list[str] = []

    def multiselect(coluna: str, rotulo: str, ordem: list[str] | None = None):
        if coluna not in df.columns:
            return None
        opcoes = sorted(v for v in df[coluna].dropna().unique() if str(v).strip())
        if ordem:
            opcoes = [o for o in ordem if o in opcoes] + [o for o in opcoes if o not in ordem]
        chave = f"filtro_{coluna}"
        chaves.append(chave)
        return st.sidebar.multiselect(rotulo, opcoes, default=[],
                                     placeholder="Todas", key=chave)

    escolhas = {
        "regiao": multiselect("regiao", "Região", ORDEM_REGIOES),
        "uf": multiselect("uf", "UF"),
        "situacao_cadastral_descricao": multiselect(
            "situacao_cadastral_descricao", "Situação cadastral"),
        "tipo_vinculo_cnae": multiselect("tipo_vinculo_cnae", "Vínculo com o CNAE"),
        "porte_empresa_descricao": multiselect("porte_empresa_descricao", "Porte"),
        "identificador_matriz_filial_descricao": multiselect(
            "identificador_matriz_filial_descricao", "Matriz / filial"),
    }

    filtrado = df
    for coluna, valores in escolhas.items():
        if valores:
            filtrado = filtrado[filtrado[coluna].isin(valores)]

    st.sidebar.divider()
    st.sidebar.caption(f"{numero(len(filtrado))} de {numero(len(df))} estabelecimentos")
    if st.sidebar.button("Limpar filtros", key="sidebar_btn_limpar"):
        for chave in chaves:
            st.session_state.pop(chave, None)
        st.rerun()
    return filtrado


# --------------------------------------------------------------------------
# Abas
# --------------------------------------------------------------------------


def aba_dicionario(dicionario: dict) -> None:
    st.subheader("Dicionário de dados")
    st.caption(
        "Todo campo que existe no conjunto preparado — inclusive os que não "
        "vão para o arquivo publicado — com descrição, tipo, quanto vem "
        "preenchido e um exemplo. As estatísticas são da competência inteira, "
        f"não do recorte dos filtros ({numero(dicionario['total_linhas'])} "
        "estabelecimentos). Campos pessoais e de contato aparecem como "
        f"“{TEXTO_OCULTO}”: existem na base da Receita, mas não são exibidos "
        "nem publicados."
    )

    linhas = [{
        "Campo": campo["campo"],
        "Origem": campo["origem"],
        "Descrição": campo["descricao"],
        "Tipo": campo["tipo"],
        "% preenchido": campo["preenchido_pct"],
        "Valores distintos": campo["distintos"],
        "Exemplo": campo["exemplo"],
        "No arquivo publicado": campo["no_parquet_publicado"],
    } for campo in dicionario["campos"]]
    tabela = pd.DataFrame(linhas)

    col1, col2, col3 = st.columns([2, 3, 2])
    with col1:
        origens = ["(todas)"] + sorted(tabela["Origem"].unique())
        origem = st.selectbox("Filtrar por origem do campo", origens,
                              key="dicionario_origem")
    with col2:
        busca = st.text_input("Buscar campo ou descrição", "",
                              key="dicionario_busca")
    with col3:
        so_publicados = st.toggle(
            "Só os campos publicados", value=False, key="dicionario_so_publicados",
            help="Desligado, mostra também os campos que ficam fora do "
                 "arquivo publicado por conterem dado pessoal.")

    exibir = tabela
    if origem != "(todas)":
        exibir = exibir[exibir["Origem"] == origem]
    if so_publicados:
        exibir = exibir[exibir["No arquivo publicado"]]
    if busca.strip():
        alvo = busca.strip().lower()
        exibir = exibir[
            exibir["Campo"].str.lower().str.contains(alvo, regex=False)
            | exibir["Descrição"].str.lower().str.contains(alvo, regex=False)
        ]

    st.dataframe(
        exibir,
        width="stretch",
        hide_index=True,
        key="dicionario_tabela",
        column_config={
            "% preenchido": st.column_config.ProgressColumn(
                "% preenchido", format="%.1f%%", min_value=0, max_value=100
            ),
            "Descrição": st.column_config.TextColumn(width="large"),
            "No arquivo publicado": st.column_config.CheckboxColumn(
                "No arquivo publicado", disabled=True),
        },
    )
    fora = int((~tabela["No arquivo publicado"]).sum())
    st.caption(
        f"{len(tabela)} campos no total; {fora} ficam fora do arquivo "
        "publicado por serem dado pessoal ou de contato. "
        f"Dicionário gerado em {dicionario['gerado_em']}."
    )


def aba_visao_geral(df: pd.DataFrame) -> None:
    st.subheader("Visão geral")
    total = len(df)
    ativos = int((df["situacao_cadastral_descricao"] == "ATIVA").sum())

    linha1 = st.columns(4)
    linha1[0].metric("Estabelecimentos", numero(total))
    linha1[1].metric("Ativos", numero(ativos))
    linha1[2].metric("% ativos", percentual(ativos, total))
    linha1[3].metric("Empresas distintas", numero(df[COLUNA_EMPRESA_ID].nunique()))

    contagem_mf = df["identificador_matriz_filial_descricao"].value_counts()
    contagem_vinc = df["tipo_vinculo_cnae"].value_counts()
    linha2 = st.columns(4)
    linha2[0].metric("Matrizes", numero(contagem_mf.get("MATRIZ", 0)))
    linha2[1].metric("Filiais", numero(contagem_mf.get("FILIAL", 0)))
    linha2[2].metric("CNAE principal", numero(contagem_vinc.get("PRINCIPAL", 0)))
    linha2[3].metric("CNAE secundário", numero(contagem_vinc.get("SECUNDARIO", 0)))

    st.divider()
    col1, col2 = st.columns(2)
    with col1:
        grafico_barras(df["situacao_cadastral_descricao"].value_counts(),
                       "Situação cadastral", "situação",
                       key="visao_situacao")
    with col2:
        grafico_barras(contagem_vinc, "Vínculo com o CNAE 8650-0/01", "vínculo",
                       key="visao_vinculo")


def aba_territorio(df: pd.DataFrame) -> None:
    st.subheader("Território")

    apenas_ativos = st.toggle(
        "Somente ativos",
        value=False,
        key="territorio_somente_ativos",
        help="O painel original conta só os estabelecimentos ATIVOS. "
             "Desligado, os gráficos somam todas as situações cadastrais.",
    )
    recorte = agregados.aplica_recorte_de_situacao(df, apenas_ativos)
    sufixo = " (somente ativos)" if apenas_ativos else " (todas as situações)"

    if recorte.empty:
        st.info("Nenhum estabelecimento ativo nos filtros escolhidos.")
        return

    col1, col2 = st.columns(2)
    with col1:
        grafico_barras(recorte["uf"].value_counts(),
                       f"Estabelecimentos por UF{sufixo}", "UF",
                       key="territorio_uf")
    with col2:
        ordem = [r for r in ORDEM_REGIOES if r in set(recorte["regiao"])]
        contagem = recorte["regiao"].value_counts().reindex(ordem).dropna()
        grafico_barras(contagem, f"Estabelecimentos por região{sufixo}", "região",
                       key="territorio_regiao")

    st.divider()
    grafico_barras(agregados.ranking_municipios(recorte, top=20),
                   f"20 municípios com mais estabelecimentos{sufixo}", "município",
                   key="territorio_municipios", horizontal=True, altura=560)
    st.caption(
        "O município vem com a UF entre parênteses porque o mesmo nome se "
        "repete em estados diferentes."
    )

    st.divider()
    secao_pontos_atencao(df)

    st.divider()
    secao_mapa(df)


def secao_pontos_atencao(df: pd.DataFrame) -> None:
    """Indicadores por município, para investigar concentração incomum."""
    st.markdown("**Pontos de atenção**")
    st.caption(
        "Os 20 municípios com mais estabelecimentos, com indicadores que "
        "ajudam a achar concentração fora do padrão: muitos registros com "
        "poucos ativos, muita Sociedade em Conta de Participação (SCP) ou "
        "quase só matrizes. Só agregados — nenhuma linha identifica "
        "estabelecimento. Esta tabela ignora o botão “Somente ativos” acima, "
        "porque o “% ativos” é justamente o que ela mede."
    )

    tabela = agregados.tabela_pontos_atencao(df, top=20)
    if tabela.empty:
        st.info("Sem municípios para os filtros escolhidos.")
        return

    st.dataframe(
        tabela,
        width="stretch",
        hide_index=True,
        key="territorio_pontos_atencao",
        column_config={
            "Total": st.column_config.NumberColumn("Total", format="%d"),
            "% ativos": st.column_config.ProgressColumn(
                "% ativos", format="%.1f%%", min_value=0, max_value=100),
            "% SCP": st.column_config.ProgressColumn(
                "% SCP", format="%.1f%%", min_value=0, max_value=100),
            "% matriz": st.column_config.ProgressColumn(
                "% matriz", format="%.1f%%", min_value=0, max_value=100),
            "Natureza jurídica mais comum": st.column_config.TextColumn(width="large"),
        },
    )


def secao_mapa(df: pd.DataFrame) -> None:
    """Coroplético de ATIVOS por UF, se houver um geojson reconhecido."""
    st.markdown("**Mapa de ativos por UF**")
    geojson = carrega_geojson()
    if geojson is None:
        st.warning(
            f"O mapa aparece aqui quando existir o arquivo `{ARQUIVO_GEOJSON}`. "
            "Sem ele, use os gráficos de barra acima. O README explica onde "
            "baixar a malha das UFs."
        )
        return

    chave = detecta_chave_geojson(geojson)
    if chave is None:
        st.warning(
            f"O arquivo `{ARQUIVO_GEOJSON}` existe, mas não reconheci como ele "
            "identifica cada UF. Este protótipo entende `properties.codarea` "
            "(malha do IBGE, código de 2 dígitos) ou `properties.sigla`."
        )
        return

    ativos = agregados.somente_ativos(df)
    if ativos.empty:
        st.info("Nenhum estabelecimento ativo nos filtros escolhidos.")
        return

    por_uf = (
        ativos["uf"].value_counts()
        .rename_axis("uf").reset_index(name="ativos")
    )
    if chave == "codarea":
        # a malha do IBGE identifica a UF pelo código de 2 dígitos
        por_uf["local"] = por_uf["uf"].map(codigo_ibge_da_uf)
        sem_codigo = por_uf[por_uf["local"].isna()]
        por_uf = por_uf.dropna(subset=["local"])
        if not sem_codigo.empty:
            st.caption(
                "Fora do mapa (UF sem código do IBGE, ex.: estabelecimentos no "
                f"exterior): {', '.join(sem_codigo['uf'].astype(str))}."
            )
    else:
        por_uf["local"] = por_uf["uf"]

    if por_uf.empty:
        st.info("Nenhuma UF do mapa tem estabelecimentos ativos neste recorte.")
        return

    fig = px.choropleth(
        por_uf,
        geojson=geojson,
        locations="local",
        featureidkey=f"properties.{chave}",
        color="ativos",
        hover_name="uf",
        color_continuous_scale="Blues",
        scope="south america",
    )
    fig.update_geos(fitbounds="locations", visible=False)
    mostra_grafico(fig, key="territorio_mapa", altura=620)
    st.caption(f"Chave usada no geojson: `properties.{chave}`.")


def aba_perfil(df: pd.DataFrame) -> None:
    st.subheader("Perfil das empresas")

    col1, col2 = st.columns(2)
    with col1:
        # mesmo gráfico da visão geral: key diferente, de propósito
        grafico_barras(df["situacao_cadastral_descricao"].value_counts(),
                       "Situação cadastral", "situação",
                       key="perfil_situacao")
    with col2:
        if "porte_empresa_descricao" in df.columns:
            grafico_barras(df["porte_empresa_descricao"].value_counts(),
                           "Porte da empresa", "porte",
                           key="perfil_porte")

    st.divider()
    if "natureza_juridica_descricao" in df.columns:
        naturezas = df["natureza_juridica_descricao"].replace("", pd.NA).dropna()
        grafico_barras(naturezas.value_counts().head(15),
                       "15 naturezas jurídicas mais frequentes", "natureza jurídica",
                       key="perfil_natureza", horizontal=True, altura=520)

    st.divider()
    col3, col4 = st.columns(2)
    with col3:
        if "opcao_simples_descricao" in df.columns:
            grafico_barras(agregados.serie_opcao(df, "opcao_simples_descricao"),
                           "Opção pelo Simples Nacional", "opção",
                           key="perfil_simples", ordem_categorias=ORDEM_OPCAO)
            st.caption(
                f"“{ROTULO_SEM_REGISTRO_SIMPLES}” é quem não aparece no "
                "arquivo Simples da competência, ou aparece com a opção em "
                "branco."
            )
    with col4:
        if "opcao_mei_descricao" in df.columns:
            grafico_barras(agregados.serie_opcao(df, "opcao_mei_descricao"),
                           "Opção pelo MEI", "opção",
                           key="perfil_mei", ordem_categorias=ORDEM_OPCAO)
            mei_sim = agregados.conta_opcao(df, "opcao_mei_descricao", "SIM")
            st.metric("Estabelecimentos com MEI = SIM", numero(mei_sim))
            st.caption(
                "Quase nenhum estabelecimento é MEI atualmente; os registros "
                "de MEI são majoritariamente históricos "
                "(`data_exclusao_mei`). A barra do SIM é pequena demais para "
                "aparecer no gráfico, daí o número acima."
            )

    st.divider()
    if "capital_social" in df.columns:
        st.markdown("**Faixa de capital social**")
        limites = [-0.01, 0, 1_000, 10_000, 50_000, 100_000, 500_000, float("inf")]
        rotulos = ["zero", "até 1 mil", "1 a 10 mil", "10 a 50 mil",
                   "50 a 100 mil", "100 a 500 mil", "acima de 500 mil"]
        faixas = pd.cut(df["capital_social"], bins=limites, labels=rotulos)
        contagem = faixas.value_counts().reindex(rotulos).fillna(0).astype(int)
        grafico_barras(contagem, "Estabelecimentos por faixa de capital social",
                       "faixa", key="perfil_capital")
        sem_valor = int(df["capital_social"].isna().sum())
        if sem_valor:
            st.caption(
                f"{numero(sem_valor)} estabelecimentos sem capital social "
                "informado (ficam fora do gráfico)."
            )


def aba_evolucao(df: pd.DataFrame, competencia: str) -> None:
    st.subheader("Evolução")
    if "ano_inicio_atividade" not in df.columns:
        st.info("O campo ano_inicio_atividade não está disponível neste parquet.")
        return

    anos = df["ano_inicio_atividade"].dropna().astype(int)
    if anos.empty:
        st.info("Sem datas de início de atividade para os filtros escolhidos.")
        return

    minimo, maximo = int(anos.min()), int(anos.max())
    if minimo == maximo:
        st.caption(f"Todas as aberturas do recorte são de {minimo}.")
        inicio, fim = minimo, maximo
    else:
        inicio, fim = st.slider("Intervalo de anos de abertura", minimo, maximo,
                                (max(minimo, 1990), maximo),
                                key="evolucao_intervalo")
    recorte = df[df["ano_inicio_atividade"].between(inicio, fim)]

    por_ano, ano_parcial = agregados.aberturas_por_ano(recorte, competencia)
    if por_ano.empty:
        st.info("Sem aberturas no intervalo escolhido.")
        return

    legenda_parcial = rotulo_ano_parcial(competencia) if ano_parcial else None

    fig = px.line(por_ano, x="ano", y="aberturas", markers=True,
                  title="Aberturas por ano de início de atividade",
                  color_discrete_sequence=CORES)
    fig.update_traces(name="anos completos", showlegend=bool(ano_parcial))
    if ano_parcial is not None:
        destaque = por_ano[por_ano["parcial"]]
        fig.add_scatter(
            x=destaque["ano"], y=destaque["aberturas"],
            mode="markers", name=legenda_parcial,
            marker=dict(size=15, symbol="circle-open",
                        line=dict(width=3, color=CORES[2]), color=CORES[2]),
            hovertemplate="%{x}: %{y} aberturas (ano parcial)<extra></extra>",
        )
        fig.update_layout(legend=dict(orientation="h", y=-0.2))
    mostra_grafico(fig, key="evolucao_aberturas",
                   altura=ALTURA_GRAFICO + (60 if ano_parcial else 0))
    if legenda_parcial:
        st.caption(
            f"{legenda_parcial}. A queda no último ponto é efeito do recorte "
            "da competência, não necessariamente de menos aberturas."
        )

    st.divider()
    tabela = (
        recorte.assign(ano=recorte["ano_inicio_atividade"].astype("Int64"))
        .groupby(["ano", "situacao_cadastral_descricao"], observed=True)
        .size().reset_index(name="estabelecimentos")
    )
    fig2 = px.bar(tabela, x="ano", y="estabelecimentos",
                  color="situacao_cadastral_descricao",
                  title="Situação cadastral por ano de abertura",
                  color_discrete_sequence=CORES)
    fig2.update_layout(legend_title_text="situação", barmode="stack")
    if ano_parcial is not None:
        fig2.add_annotation(
            x=ano_parcial, yref="paper", y=1.02, showarrow=True, arrowhead=2,
            ay=-25, text=f"{ano_parcial} parcial", font=dict(size=11),
        )
    mostra_grafico(fig2, key="evolucao_situacao_por_ano", altura=440)
    if legenda_parcial:
        st.caption(legenda_parcial + ".")


def aba_cruzamento(df: pd.DataFrame, competencia: str, data_cofen: str) -> None:
    st.subheader("CNPJ × COFEN")

    df_uf_cofen, df_mun_cofen, nacional = carrega_cofen(data_cofen)

    st.caption(
        f"**CNPJ**: Dados Abertos da Receita Federal, competência "
        f"{competencia} · **COFEN**: painel público, coletado em {data_cofen}."
    )
    st.warning(
        "**As duas bases contam coisas diferentes.** O COFEN conta "
        "**profissionais** inscritos nos Conselhos Regionais; o CNPJ conta "
        "**estabelecimentos** com CNAE 8650-0/01. Um profissional não é um "
        "estabelecimento, e um estabelecimento pode ter muitos profissionais "
        "ou nenhum. Por isso nada aqui soma ou subtrai as duas bases: todo "
        "número cruzado é uma razão explícita (*por 1.000 profissionais*). "
        "As datas também são diferentes.",
        icon="⚠️",
    )
    st.info(
        "Os filtros da barra lateral (situação cadastral, porte, matriz/filial…) "
        "valem **apenas para o lado CNPJ**. O lado COFEN é sempre o total "
        "publicado da coleta — ele não tem esses atributos.",
        icon="ℹ️",
    )

    cards = cruzamento.cards_nacionais(df, nacional)
    linha1 = st.columns(4)
    linha1[0].metric("Profissionais (COFEN, Brasil)", numero(cards["profissionais"]))
    linha1[1].metric("Enfermeiros", numero(cards["enfermeiros"]))
    linha1[2].metric("Técnicos", numero(cards["tecnicos"]))
    linha1[3].metric("Auxiliares", numero(cards["auxiliares"]))

    linha2 = st.columns(4)
    linha2[0].metric("Estabelecimentos ativos (CNPJ)",
                     numero(cards["estabelecimentos_ativos"]))
    linha2[1].metric("Ativos por 1.000 profissionais",
                     f"{cards['ativos_por_mil_prof']:.2f}".replace(".", ",")
                     if cards["ativos_por_mil_prof"] is not None else "—")
    linha2[2].metric("Profissionais sem UF no COFEN",
                     numero(cards["nao_localizados"]))
    linha2[3].metric("Municípios no COFEN", numero(len(df_mun_cofen)))

    st.caption(
        "O total nacional do COFEN **não** é a soma das 27 UFs: "
        f"{numero(cards['nao_localizados'])} profissionais não têm UF "
        "identificada e só aparecem no número do país. A soma das categorias "
        "também é maior que o total, porque um profissional pode ter mais de "
        "uma inscrição — não trate enfermeiros, técnicos e auxiliares como "
        "partes de um todo."
    )

    st.divider()
    st.markdown("**Por UF**")
    tabela_uf = cruzamento.tabela_por_uf(df, df_uf_cofen)
    st.dataframe(
        tabela_uf.rename(columns={
            "uf": "UF",
            "profissionais": "Profissionais (COFEN)",
            "estabelecimentos": "Estabelecimentos",
            "ativos": "Ativos",
            "ativos_por_mil_prof": "Ativos / 1.000 prof.",
            "pct_scp": "% SCP",
            "scp_por_mil_prof": "SCP / 1.000 prof.",
        })[["UF", "Profissionais (COFEN)", "Estabelecimentos", "Ativos",
            "Ativos / 1.000 prof.", "% SCP", "SCP / 1.000 prof."]],
        width="stretch", hide_index=True, key="cruzamento_tabela_uf",
        column_config={
            "% SCP": st.column_config.ProgressColumn(
                "% SCP", format="%.1f%%", min_value=0, max_value=100),
        },
    )

    st.divider()
    st.markdown("**Profissionais × estabelecimentos ativos, por município**")
    tabela_mun = cruzamento.marca_destaques(
        cruzamento.tabela_por_municipio(df, df_mun_cofen))
    com_ativos = tabela_mun[(tabela_mun["ativos"] > 0)
                            & (tabela_mun["profissionais"] > 0)]
    if com_ativos.empty:
        st.info("Sem municípios com estabelecimento ativo nos filtros escolhidos.")
    else:
        fig = px.scatter(
            com_ativos, x="profissionais", y="ativos",
            color="pct_scp", log_x=True, log_y=True,
            hover_name="municipio",
            hover_data={"profissionais": ":,", "ativos": ":,",
                        "pct_scp": ":.1f", "ativos_por_mil_prof": ":.2f"},
            labels={"profissionais": "profissionais inscritos (COFEN)",
                    "ativos": "estabelecimentos ativos (CNPJ)",
                    "pct_scp": "% SCP"},
            color_continuous_scale="Oranges",
        )
        destaques = com_ativos[com_ativos["destaque"]]
        if not destaques.empty:
            fig.add_scatter(
                x=destaques["profissionais"], y=destaques["ativos"],
                mode="markers", name="fora do padrão",
                marker=dict(size=14, symbol="circle-open",
                            line=dict(width=2.5, color=CORES[5]), color=CORES[5]),
                text=destaques["municipio"],
                hovertemplate="%{text}<extra>fora do padrão</extra>",
            )
            fig.update_layout(legend=dict(orientation="h", y=-0.25))
        mostra_grafico(fig, key="cruzamento_dispersao", altura=620)
        referencia = tabela_mun.attrs.get("referencia_por_mil")
        if referencia is not None:
            st.caption(
                "Escala logarítmica nos dois eixos. Marcados como fora do "
                f"padrão os municípios com 200 profissionais ou mais e razão "
                f"4 vezes acima da do conjunto ({referencia:.2f} ativos por "
                "1.000 profissionais)."
                + (f" {len(destaques)} município(s) marcado(s)."
                   if not destaques.empty else " Nenhum marcado neste recorte.")
            )

    st.divider()
    st.markdown("**Mais estabelecimentos ativos por 1.000 profissionais**")
    minimo = st.slider(
        "Mínimo de profissionais no município", 0, 5000, 500, step=100,
        key="cruzamento_minimo_profissionais",
        help="Município pequeno produz razão enorme com dois ou três "
             "estabelecimentos; o mínimo evita que o ranking vire isso.")
    ranking = cruzamento.ranking_por_mil(tabela_mun, minimo, top=20)
    if ranking.empty:
        st.info("Nenhum município atende ao mínimo de profissionais escolhido.")
    else:
        st.dataframe(
            ranking.rename(columns={
                "municipio": "Município",
                "profissionais": "Profissionais (COFEN)",
                "ativos": "Ativos",
                "ativos_por_mil_prof": "Ativos / 1.000 prof.",
                "pct_scp": "% SCP",
                "scp_por_mil_prof": "SCP / 1.000 prof.",
            })[["Município", "Profissionais (COFEN)", "Ativos",
                "Ativos / 1.000 prof.", "% SCP", "SCP / 1.000 prof."]],
            width="stretch", hide_index=True, key="cruzamento_ranking",
            column_config={
                "% SCP": st.column_config.ProgressColumn(
                    "% SCP", format="%.1f%%", min_value=0, max_value=100),
            },
        )

    st.divider()
    st.markdown("**Ligação com o Objetivo 3 da pesquisa**")
    st.caption(
        "O Objetivo 3 investiga **tipos de vínculo** na enfermagem, entre eles "
        "a contratação via pessoa jurídica (“pejotização”). A concentração de "
        "Sociedades em Conta de Participação em alguns municípios **pode** ser "
        "um indício dessas formas de contratação — a SCP é uma figura jurídica "
        "usada para reunir pessoas físicas sob um CNPJ sem sociedade "
        "aparente.\n\n"
        "Isso é **hipótese a investigar, não conclusão**. Esta tela mostra "
        "apenas que há registros concentrados; ela não diz nada sobre quem "
        "trabalha onde, sob qual contrato, nem se há irregularidade. Confirmar "
        "exigiria dado de vínculo (RAIS, CAGED, eSocial) ou trabalho de campo, "
        "que não está em nenhuma das duas bases aqui."
    )


# --------------------------------------------------------------------------
# Principal
# --------------------------------------------------------------------------


def main() -> None:
    competencias = competencias_disponiveis()
    if not competencias:
        st.title("Dados de enfermagem no CNPJ")
        st.error(
            f"Nenhuma competência publicada em `{PASTA_PUBLICADO}`.\n\n"
            "Rode a preparação completa:\n\n"
            "```\npython preparar_dados.py --competencia 2026-08 "
            "--origem dados/brutos/2026-08\n```\n"
            "Ou, se o parquet completo já existir, só a parte publicável:\n\n"
            "```\npython preparar_dados.py --somente-publicacao "
            "--competencia 2026-08\n```"
        )
        return

    competencia = st.sidebar.selectbox("Competência", competencias,
                                       key="sidebar_competencia")
    df = carrega(competencia)
    dicionario = carrega_dicionario(competencia)

    st.title("Dados de enfermagem no CNPJ")
    st.caption(
        "Fonte: Dados Abertos do CNPJ – Receita Federal | "
        f"Competência {competencia} | "
        "Filtro: CNAE 8650-0/01 (principal ou secundário)"
    )
    st.info(
        "Protótipo exploratório: serve para ver **quais dados existem**, não "
        "é o dashboard final. Todas as telas mostram apenas números agregados.",
        icon="ℹ️",
    )

    filtrado = aplica_filtros(df)
    if filtrado.empty:
        st.warning("Nenhum estabelecimento atende aos filtros escolhidos.")
        return

    rotulos = [
        "📖 Dicionário de dados",
        "📊 Visão geral",
        "🗺️ Território",
        "🏢 Perfil das empresas",
        "📈 Evolução",
    ]
    datas_cofen = cofen.datas_disponiveis()
    if datas_cofen:
        rotulos.append("🩺 CNPJ × COFEN")
    abas = st.tabs(rotulos)
    with abas[0]:
        aba_dicionario(dicionario)
    with abas[1]:
        aba_visao_geral(filtrado)
    with abas[2]:
        aba_territorio(filtrado)
    with abas[3]:
        aba_perfil(filtrado)
    with abas[4]:
        aba_evolucao(filtrado, competencia)
    if datas_cofen:
        with abas[5]:
            data_cofen = (
                st.selectbox("Coleta do COFEN", datas_cofen,
                             key="cruzamento_data_cofen")
                if len(datas_cofen) > 1 else datas_cofen[0]
            )
            aba_cruzamento(filtrado, competencia, data_cofen)


main()
