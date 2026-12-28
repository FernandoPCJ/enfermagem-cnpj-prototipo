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

import cnes
import cnes_agregados
import cnes_publicacao
import anvisa_agregados
import rais_agregados
import sinan_agregados
import tic_agregados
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
# A malha fica em publicado/, não em dados/: dados/ está no .gitignore e o
# mapa precisa ir junto para o Streamlit Cloud. Trocado em 21/12/2026.
PASTA_GEO = Path("publicado") / "geo"
ARQUIVO_GEOJSON = PASTA_GEO / "br_uf.geojson"

# Paleta sóbria, legível em claro e escuro
CORES = ["#3E6E8E", "#8E9F3E", "#B4713D", "#6E5A8E", "#3E8E7E", "#8E3E52"]

# Cor fixa por forma de inserção. A paleta rotativa repetia cores entre
# categorias vizinhas; aqui cada forma tem a sua, estável entre competências.
CORES_FORMA = {
    cnes.FORMA_EMPREGATICIO: "#1B5E9C",            # azul forte
    cnes.FORMA_EMPREGATICIO_TERCEIRA: "#7B3294",   # roxo
    cnes.FORMA_PJ: "#C4421F",                      # laranja-tijolo
    cnes.FORMA_COOPERADO: "#B07A1E",
    cnes.FORMA_AUTONOMO_PF: "#1D7A6C",
    cnes.FORMA_AUTONOMO_SEM_FORMA: "#9E9E9E",
    cnes.FORMA_PROPRIETARIO: "#8C8C8C",
    cnes.FORMA_FORMACAO: "#BDBDBD",
    cnes.FORMA_INFORMAL: "#7F7F7F",
    cnes.FORMA_OUTRA: "#616161",
}
COR_FORMA_DESCONHECIDA = "#404040"


def cor_da_forma(forma: str) -> str:
    """Cor fixa por forma de inserção.

    As três que a análise compara — emprego direto, emprego via terceira e
    pessoa jurídica — têm cores fortes e separadas; as pequenas ficam em
    cinza. Cor fixa por nome, para a legenda não mudar entre competências.
    """
    return CORES_FORMA.get(str(forma), COR_FORMA_DESCONHECIDA)


def mapa_de_cores_de_forma(formas) -> dict[str, str]:
    return {str(f): cor_da_forma(f) for f in formas}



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
@st.cache_data(show_spinner="Lendo o total nacional do COFEN...")
def carrega_cofen_nacional(data: str) -> dict:
    """Totalizadores nacionais do COFEN, do nacional.json da publicação."""
    import json

    caminho = cofen.caminho_nacional(data)
    if not caminho.is_file():
        return {}
    with caminho.open(encoding="utf-8") as fh:
        return json.load(fh)


def _inscritos_no_cofen(data: str | None) -> int | None:
    """Total nacional de inscritos, INCLUINDO os sem UF identificada.

    A soma do parquet por UF deixa de fora os 72.698 inscritos que o COFEN
    não localiza em município nenhum, e dava 56,24% em vez de 54,71%. O
    denominador certo para "% dos inscritos" é o total nacional.
    """
    if not data:
        return None
    totais = carrega_cofen_nacional(data).get("totalizadores", {})
    total = totais.get("total_profissionais")
    return int(total) if total else None


def inscritos_sem_uf(data: str | None) -> int:
    if not data:
        return 0
    totais = carrega_cofen_nacional(data).get("totalizadores", {})
    return int(totais.get("nao_localizados", 0) or 0)


@st.cache_data(show_spinner="Lendo o total por UF do COFEN...")
def carrega_cofen_ufs(data: str) -> pd.DataFrame:
    """Só o total por UF. A aba do CNES não lê o arquivo de municípios.

    Sem uso na tela desde que o gráfico por UF saiu (geografias diferentes),
    mas o substituto — profissionais por 1.000 habitantes — vai precisar
    destes mesmos dados.
    """
    return cofen.le_ufs(data)


@st.cache_data(show_spinner="Lendo os agregados do CNES...")
def carrega_cnes(competencia: str) -> dict:
    return cnes_publicacao.le_publicacao(competencia)


def carrega_geojson() -> dict | None:
    if not ARQUIVO_GEOJSON.exists():
        return None
    with ARQUIVO_GEOJSON.open(encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------------
# Auxiliares de apresentação
# --------------------------------------------------------------------------


# decimal, milhar — na ordem que o plotly espera em `separators`
SEPARADORES_PT_BR = ",."


def mostra_grafico(fig, key: str, altura: int = ALTURA_GRAFICO) -> None:
    """Único ponto que chama st.plotly_chart. `key` é obrigatória.

    Aplica `separators` aqui, e não em cada figura: todo gráfico do app passa
    por esta função, então o eixo e o hover saem em pt-BR sem depender de
    alguém lembrar de pedir. Antes disso, 16 das 23 figuras mostravam ponto
    decimal.
    """
    fig.update_layout(height=altura, margin=dict(l=10, r=10, t=50, b=10),
                      separators=SEPARADORES_PT_BR)
    st.plotly_chart(fig, width="stretch", key=key)


def grafico_barras(contagem: pd.Series, titulo: str, rotulo: str, *, key: str,
                   horizontal: bool = False, altura: int = ALTURA_GRAFICO,
                   ordem_categorias: list[str] | None = None,
                   unidade: str = "estabelecimentos") -> None:
    """Barra simples a partir de uma série de contagens.

    `key` é obrigatória e precisa ser única no app inteiro (o mesmo gráfico
    aparece em abas diferentes).

    `unidade` nomeia o eixo dos valores e é o que o leitor usa para saber o
    que está contado. O padrão serve às abas do CNPJ, que contam
    estabelecimentos; quem conta outra coisa tem de dizer qual — a aba do
    CNES conta profissionais e saía rotulada como "estabelecimentos".
    """
    if contagem.empty:
        st.info("Sem dados para os filtros escolhidos.")
        return
    dados = contagem.rename_axis(rotulo).reset_index(name=unidade)
    if horizontal:
        dados = dados.iloc[::-1]
        fig = px.bar(dados, x=unidade, y=rotulo, orientation="h",
                     title=titulo, color_discrete_sequence=CORES)
    else:
        fig = px.bar(dados, x=rotulo, y=unidade, title=titulo,
                     color_discrete_sequence=CORES)
    if ordem_categorias:
        # não deixa a ordem das categorias por conta do padrão do plotly
        presentes = [c for c in ordem_categorias if c in set(dados[rotulo])]
        eixo = fig.update_yaxes if horizontal else fig.update_xaxes
        eixo(categoryorder="array",
             categoryarray=presentes[::-1] if horizontal else presentes)
    fig.update_layout(showlegend=False)
    mostra_grafico(fig, key=key, altura=altura)


def decimal_br(valor, casas: int = 1) -> str:
    """Número decimal no formato brasileiro: 52,6.

    Único lugar que troca o ponto pela vírgula. `pct_br` e os cartões com
    razão (Ativos / 1.000 profissionais) saem daqui — antes cada um fazia o
    seu `.replace`, que é como dois formatos acabam divergindo.
    """
    if valor is None or valor != valor:
        return "—"
    return f"{float(valor):.{casas}f}".replace(".", ",")


def pct_br(valor, casas: int = 1) -> str:
    """Percentual no formato brasileiro: 52,6%.

    O `separators` do plotly cuida de eixo e hover dos gráficos; tudo que é
    montado em Python passa por aqui.
    """
    formatado = decimal_br(valor, casas)
    return formatado if formatado == "—" else formatado + "%"


def percentual(parte: int, total: int) -> str:
    """Parte sobre total, já formatado. Delega a formatação ao `pct_br`."""
    return pct_br(parte / total * 100) if total else "—"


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
                     decimal_br(cards["ativos_por_mil_prof"], 2))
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
                f"4 vezes acima da do conjunto ({decimal_br(referencia, 2)} "
                f"ativos por "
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
# Aba Vínculos (CNES)
# --------------------------------------------------------------------------


def _valor_de(recortes: pd.DataFrame, recorte: str, uf: str = "BR") -> pd.Series:
    """Série categoria -> valor de um recorte, para uma UF ou o Brasil."""
    linhas = recortes[(recortes["recorte"] == recorte)
                      & (recortes["uf"] == uf)]
    if linhas.empty:
        return pd.Series(dtype="int64")
    return linhas.set_index("categoria")["valor"].astype("int64")


def _pct_por_forma_uf(recortes: pd.DataFrame, forma: str) -> pd.DataFrame:
    """UF -> vínculos, quantos daquela forma e o %, do maior para o menor."""
    todas = recortes[(recortes["recorte"] == cnes_agregados.RECORTE_FORMA)
                     & (recortes["uf"] != "BR")]
    if todas.empty:
        return pd.DataFrame(columns=["uf", "vinculos", "quantos", "pct"])
    total = todas.groupby("uf")["valor"].sum()
    daquela = (todas[todas["categoria"] == forma]
               .groupby("uf")["valor"].sum())
    quadro = pd.DataFrame({"vinculos": total, "quantos": daquela})
    quadro["quantos"] = quadro["quantos"].fillna(0).astype("int64")
    quadro["pct"] = (quadro["quantos"] / quadro["vinculos"] * 100).round(2)
    return quadro.reset_index().sort_values("pct", ascending=False)


def _responde(pergunta: str, assunto: str) -> None:
    """A linha que amarra o gráfico ao Canvas de Dados.

    Regra do projeto desde 14/12/2026: gráfico que não responde pergunta do
    Canvas não entra na tela.
    """
    st.caption(f"Responde: Eixo 1 · {pergunta} — {assunto}")


def _cartoes_cnes(dados: dict) -> None:
    """Os quatro cartões do topo.

    O cartão "% dos inscritos no COFEN" (54,7%) saiu da tela em 21/12/2026:
    comparava o CNES, que conta quem está declarado em estabelecimento, com
    o cadastro do COFEN, que conta quem tem registro — o número respondia
    mais sobre a cobertura do CNES que sobre enfermagem. O cálculo continua
    em `_inscritos_no_cofen`; só não é exibido.
    """
    nacional = dados["nacional"]
    recortes = dados["ufs_recortes"]
    profissionais = int(nacional.get("profissionais_deduplicados", 0))
    formas = _formas_do_brasil(dados)
    total = int(formas.sum()) if not formas.empty else 0

    colunas = st.columns(4)
    with colunas[0]:
        st.metric("Profissionais declarados por estabelecimentos de saúde",
                  numero(profissionais))
    with colunas[1]:
        st.metric("% via empresa terceira",
                  percentual(int(formas.get(
                      cnes.FORMA_EMPREGATICIO_TERCEIRA, 0)), total))
    with colunas[2]:
        st.metric("% como pessoa jurídica",
                  percentual(int(formas.get(cnes.FORMA_PJ, 0)), total))
    with colunas[3]:
        jornada = _valor_de(recortes, cnes_agregados.RECORTE_JORNADA)
        acima = int(jornada.reindex(
            ["61 a 80h", "acima de 80h"]).fillna(0).sum())
        st.metric("% com jornada somada > 60h",
                  percentual(acima, int(jornada.sum())))

    quantos = _valor_de(recortes, cnes_agregados.RECORTE_VINCULOS)
    if not quantos.empty:
        dois_ou_mais = int(quantos.drop(labels=["1"], errors="ignore").sum())
        st.caption(
            f"{percentual(dois_ou_mais, int(quantos.sum()))} dos "
            "profissionais têm 2 ou mais vínculos.")


def _forma_por_uf(dados: dict) -> None:
    st.markdown("#### Forma de inserção por UF")
    _responde("P3.1", "disparidades regionais no tipo de vínculo")
    recortes = dados["ufs_recortes"]
    forma = recortes[(recortes["recorte"] == cnes_agregados.RECORTE_FORMA)
                     & (recortes["uf"] != "BR")]
    if forma.empty:
        st.info("Sem o recorte de forma de inserção. Republique com "
                "scripts/publicar_cnes.py.")
        return
    ordem_uf = list(_pct_por_forma_uf(recortes, cnes.FORMA_PJ)["uf"])
    total = forma.groupby("uf")["valor"].transform("sum")
    tabela = forma.assign(pct=(forma["valor"] / total * 100).round(2))
    ordem_forma = [f for f in cnes.ORDEM_DAS_FORMAS
                   if f in set(tabela["categoria"])]
    fig = px.bar(tabela, x="pct", y="uf", color="categoria", orientation="h",
                 title="Composição do vínculo, % dos vínculos de enfermagem",
                 labels={"pct": "% dos vínculos", "uf": "",
                         "categoria": "Forma"},
                 category_orders={"categoria": ordem_forma},
                 color_discrete_map=mapa_de_cores_de_forma(ordem_forma),
                 custom_data=["valor"])
    fig.update_traces(
        hovertemplate="%{y} · %{fullData.name}<br>"
                      "%{x:.2f}% dos vínculos<br>"
                      "%{customdata[0]:,} vínculos<extra></extra>")
    fig.update_yaxes(categoryorder="array", categoryarray=ordem_uf[::-1])
    fig.update_layout(barmode="stack", legend=dict(orientation="h", y=-0.15))
    mostra_grafico(fig, key="cnes_forma_uf", altura=720)
    st.caption(
        "Ordenado por % de pessoa jurídica, do maior para o menor. A família "
        "08 do CNES não aparece aqui porque juntava emprego com carteira via "
        "empresa terceira com autônomo PJ — ver docs/notas_metodo.md.")


def _natureza_por_familia(dados: dict) -> None:
    st.markdown("#### Natureza jurídica × forma de inserção")
    _responde("P3.1", "precarização por tipo de empregador")
    natureza = dados["natureza"]
    if natureza.empty:
        st.info("Sem dados de natureza jurídica.")
        return

    colunas = st.columns([2, 3])
    with colunas[0]:
        ufs = ["Brasil"] + sorted(natureza["uf"].unique())
        escolhida = st.selectbox("UF", ufs, key="cnes_natureza_uf")
    with colunas[1]:
        modo = st.radio(
            "Mostrar", ["% da natureza", "número absoluto"],
            horizontal=True, key="cnes_natureza_modo",
            help="Em número absoluto a escala fica dominada por 124-4 "
                 "Municipio, que tem quase meio milhão de vínculos e apaga "
                 "o resto do mapa.")

    recorte = (natureza if escolhida == "Brasil"
               else natureza[natureza["uf"] == escolhida])
    agrupado = (recorte.groupby(["natureza_rotulo", "familia"], as_index=False)
                ["vinculos"].sum())
    maiores = (agrupado.groupby("natureza_rotulo")["vinculos"].sum()
               .nlargest(12).index)
    agrupado = agrupado[agrupado["natureza_rotulo"].isin(maiores)]
    if agrupado.empty:
        st.info("Sem dados para esta UF.")
        return

    absoluto = (agrupado.pivot(index="natureza_rotulo", columns="familia",
                               values="vinculos").fillna(0))
    absoluto = absoluto.reindex(sorted(absoluto.columns), axis=1)
    por_linha = absoluto.div(absoluto.sum(axis=1), axis=0) * 100

    # ordenadas por quanto da natureza NÃO tem vínculo de emprego: a
    # pergunta é onde a precarização se concentra, não qual natureza é maior
    sem_emprego = [c for c in absoluto.columns
                   if c in cnes.FORMAS_SEM_VINCULO_DE_EMPREGO]
    chave = (por_linha[sem_emprego].sum(axis=1) if sem_emprego
             else absoluto.sum(axis=1))
    ordem = chave.sort_values().index

    if modo == "% da natureza":
        matriz, formato, titulo_cor = por_linha.loc[ordem], ".0f", "% da linha"
        sufixo = "% dos vínculos da natureza"
    else:
        matriz, formato, titulo_cor = absoluto.loc[ordem], ".0f", "Vínculos"
        sufixo = "vínculos"
    fig = px.imshow(matriz, text_auto=formato, aspect="auto",
                    color_continuous_scale="Blues",
                    labels=dict(x="Forma de inserção", y="",
                                color=titulo_cor),
                    title=f"Vínculos de enfermagem — {escolhida}")
    fig.update_traces(
        hovertemplate="%{y}<br>%{x}<br>%{z:,.1f} " + sufixo + "<extra></extra>")
    fig.update_xaxes(side="top")
    mostra_grafico(fig, key="cnes_natureza_heatmap", altura=520)
    st.caption(
        "As 12 naturezas jurídicas com mais vínculos, ordenadas por % sem "
        "vínculo de emprego (de baixo para cima). Cada linha do modo '% da "
        "natureza' soma 100%.")


def _jornada_cnes(dados: dict) -> None:
    st.markdown("#### Jornada semanal somada por profissional")
    _responde("P3.3", "jornada de trabalho — apoia a P4.9")
    jornada = _valor_de(dados["ufs_recortes"], cnes_agregados.RECORTE_JORNADA)
    if jornada.empty:
        st.info("Sem dados de jornada.")
        return
    ordem = list(cnes.ROTULOS_JORNADA_PESSOA) + ["sem informação"]
    presentes = [c for c in ordem if c in jornada.index]
    grafico_barras(jornada.reindex(presentes).astype("int64"),
                   "Profissionais por faixa de jornada somada", "faixa",
                   key="cnes_jornada", ordem_categorias=ordem,
                   unidade="profissionais")
    st.caption(
        "Soma das horas de todos os vínculos da pessoa, inclusive em UFs "
        "diferentes. Acima de 80h é mais provável erro de cadastro que "
        "jornada real.")


def _barras_de_municipio(recorte: pd.DataFrame, coluna: str, titulo: str,
                         rotulo_x: str, *, key: str) -> None:
    fig = px.bar(recorte.iloc[::-1], x=coluna, y="rotulo", orientation="h",
                 title=titulo, labels={coluna: rotulo_x, "rotulo": ""},
                 color_discrete_sequence=[CORES_FORMA[cnes.FORMA_EMPREGATICIO_TERCEIRA]],
                 custom_data=["profissionais", "via_terceira", "vinculos"])
    fig.update_traces(
        hovertemplate="%{y}<br>"
                      "%{customdata[0]:,} profissionais<br>"
                      "%{customdata[1]:,} vínculos via empresa terceira<br>"
                      "de %{customdata[2]:,} vínculos<extra></extra>")
    mostra_grafico(fig, key=key, altura=640)


def _ranking_municipios_cnes(dados: dict) -> None:
    st.markdown("#### Municípios")
    _responde("P3.1 e P1.1", "onde o emprego via terceira se concentra")
    tabela, fora = cnes_agregados.base_do_ranking(
        dados["municipios_recortes"], dados["municipios"])
    if tabela.empty:
        st.info("Sem município com o recorte de vínculo inteiro publicado.")
        if fora:
            st.caption(f"{fora} município(s) ficaram fora por supressão.")
        return

    teto = int(tabela["profissionais"].max())
    minimo = st.slider("Mínimo de profissionais no município", 0,
                       max(teto, 1), min(500, teto), step=10,
                       key="cnes_minimo_profissionais")
    recorte = tabela[tabela["profissionais"] >= minimo]
    if recorte.empty:
        st.info("Nenhum município com esse mínimo de profissionais.")
        return

    st.caption(
        f"{len(recorte):,} município(s) no recorte. {fora:,} ficaram fora "
        "porque alguma categoria do vínculo está suprimida — tratar "
        f"'{cnes_agregados.MARCA_SUPRIMIDO}' como zero empurrava município "
        "pequeno para 100%.".replace(",", "."))

    por_pct = cnes_agregados.ranking_por_percentual(recorte)
    _barras_de_municipio(
        por_pct, "pct", "20 municípios com maior % de emprego via terceira",
        "% via empresa terceira", key="cnes_ranking_municipios")
    st.caption(
        "Empate em % desempatado por nº de profissionais, do maior para o "
        "menor.")

    st.markdown("##### Onde está o volume")
    por_volume = cnes_agregados.ranking_por_volume(recorte)
    _barras_de_municipio(
        por_volume, "via_terceira",
        "20 municípios com mais vínculos via empresa terceira",
        "vínculos via empresa terceira", key="cnes_volume_municipios")
    st.caption(
        "O ranking por percentual encontra municípios pequenos com tudo "
        "terceirizado; este encontra onde está a maior parte das pessoas.")


def _formas_do_brasil(dados: dict) -> pd.Series:
    """Formas de inserção no Brasil, somando as UFs.

    A linha uf="BR" de ufs_recortes vem de `recortes_nacionais()`, que só
    produz jornada e nº de vínculos — nunca a forma. Somar as UFs é correto
    aqui porque forma de inserção conta VÍNCULOS, e vínculo não se duplica
    entre UFs (ao contrário de profissionais, que precisam do CNS para
    deduplicar).
    """
    recortes = dados["ufs_recortes"]
    linhas = recortes[(recortes["recorte"] == cnes_agregados.RECORTE_FORMA)
                      & (recortes["uf"] != "BR")]
    if linhas.empty:
        return pd.Series(dtype="int64")
    return (linhas.groupby("categoria")["valor"].sum().astype("int64"))


def _pejotizacao(dados: dict) -> None:
    st.markdown("#### Pessoa jurídica: quantos atuam como PJ")
    _responde("P3.1", "tipos de vínculo")
    formas = _formas_do_brasil(dados)
    if formas.empty:
        st.info("Sem o recorte de forma de inserção nesta publicação. "
                "Republique com scripts/publicar_cnes.py.")
        return

    total = int(formas.sum())
    pj = int(formas.get(cnes.FORMA_PJ, 0))
    coop = int(formas.get(cnes.FORMA_COOPERADO, 0))
    terceira = int(formas.get(cnes.FORMA_EMPREGATICIO_TERCEIRA, 0))
    com_emprego = int(formas.get(cnes.FORMA_EMPREGATICIO, 0)) + terceira

    # Sem delta no st.metric: a porcentagem não é variação no tempo, e a
    # seta verde fazia 1,4% parecer crescimento. Vai como legenda.
    def cartao(coluna, rotulo: str, quantos: int) -> None:
        with coluna:
            st.metric(rotulo, numero(quantos))
            st.caption(f"{percentual(quantos, total)} dos vínculos")

    colunas = st.columns(4)
    cartao(colunas[0], "Vínculos como pessoa jurídica", pj)
    cartao(colunas[1], "Cooperados", coop)
    cartao(colunas[2], "Com carteira via terceira", terceira)
    with colunas[3]:
        st.metric("Dos vínculos são de emprego",
                  percentual(com_emprego, total))

    if terceira and pj:
        st.info(
            f"A terceirização na enfermagem é **{decimal_br(terceira / pj)} "
            f"vezes "
            "maior** que a pejotização — e é contratação **com** vínculo de "
            "emprego. A família 08 do CNES mistura as duas: usá-la inteira "
            "como medida de pejotização superestima em mais de dez vezes.",
            icon="📌")

    ordem = [f for f in cnes.ORDEM_DAS_FORMAS if f in formas.index]
    tabela = pd.DataFrame({
        "forma": ordem,
        "vinculos": [int(formas[f]) for f in ordem]})
    tabela["pct"] = (tabela["vinculos"] / total * 100).round(2)
    fig = px.bar(tabela.iloc[::-1], x="pct", y="forma", orientation="h",
                 title="Como o profissional de enfermagem está inserido",
                 labels={"pct": "% dos vínculos", "forma": ""},
                 color_discrete_sequence=[CORES[0]],
                 custom_data=["vinculos"])
    fig.update_traces(
        hovertemplate="%{y}<br>%{x:.2f}% dos vínculos<br>"
                      "%{customdata[0]:,} vínculos<extra></extra>")
    mostra_grafico(fig, key="cnes_formas", altura=420)
    st.caption(
        "Escala em percentual: o vínculo direto é 77% e achataria o resto "
        "num gráfico de contagem.")


def _pj_por_uf(dados: dict) -> None:
    st.markdown("##### Pessoa jurídica por UF")
    _responde("P3.1", "tipos de vínculo")
    recortes = dados["ufs_recortes"]
    forma = recortes[(recortes["recorte"] == cnes_agregados.RECORTE_FORMA)
                     & (recortes["uf"] != "BR")]
    if forma.empty:
        st.info("Sem dados por UF.")
        return
    total = forma.groupby("uf")["valor"].sum()
    pj = (forma[forma["categoria"] == cnes.FORMA_PJ]
          .groupby("uf")["valor"].sum())
    quadro = pd.DataFrame({"vinculos": total, "pj": pj})
    quadro["pj"] = quadro["pj"].fillna(0).astype("int64")
    quadro["pct"] = (quadro["pj"] / quadro["vinculos"] * 100).round(2)
    quadro = quadro.sort_values("pct", ascending=False).reset_index()
    fig = px.bar(quadro.iloc[::-1], x="pct", y="uf", orientation="h",
                 title="% dos vínculos declarados como pessoa jurídica",
                 labels={"pct": "% dos vínculos", "uf": ""},
                 color_discrete_sequence=[CORES[2]],
                 custom_data=["pj", "vinculos"])
    fig.update_traces(
        hovertemplate="%{y}<br>%{x:.2f}%<br>"
                      "%{customdata[0]:,} de %{customdata[1]:,} "
                      "vínculos<extra></extra>")
    media = quadro["pj"].sum() / quadro["vinculos"].sum() * 100
    fig.add_vline(x=media, line_dash="dash", line_color="#8E3E52",
                  annotation_text=f"Brasil {pct_br(media, 2)}",
                  annotation_position="top")
    mostra_grafico(fig, key="cnes_pj_uf", altura=720)


def _pj_por_classe(dados: dict) -> None:
    st.markdown("##### Enfermeiro, técnico ou auxiliar")
    _responde("P3.1", "tipos de vínculo")
    tabela = dados.get("forma_classe")
    if tabela is None or tabela.empty:
        st.info("Sem o cruzamento de forma por categoria nesta publicação.")
        return
    agrupado = (tabela.groupby(["classe", "forma"], as_index=False)
                ["vinculos"].sum())
    agrupado = agrupado[agrupado["classe"].isin(
        [cnes.CLASSE_ENFERMEIRO, cnes.CLASSE_TECNICO, cnes.CLASSE_AUXILIAR])]
    if agrupado.empty:
        st.info("Sem dados por categoria.")
        return
    total = agrupado.groupby("classe")["vinculos"].transform("sum")
    agrupado["pct"] = (agrupado["vinculos"] / total * 100).round(2)
    # A classe é o valor gravado no parquet ("TECNICO"); na tela vai o
    # rótulo das outras abas. A conta acima usa a classe, não o rótulo.
    agrupado["categoria"] = agrupado["classe"].map(cnes.rotulo_da_classe)
    so_pj = agrupado[agrupado["forma"] == cnes.FORMA_PJ]
    if so_pj.empty:
        st.info("Nenhum vínculo como pessoa jurídica nestas categorias.")
        return
    fig = px.bar(so_pj.sort_values("pct"), x="pct", y="categoria",
                 orientation="h",
                 title="% dos vínculos como pessoa jurídica, por categoria",
                 labels={"pct": "% dos vínculos da categoria",
                         "categoria": ""},
                 color_discrete_sequence=[CORES[3]],
                 custom_data=["vinculos"])
    fig.update_traces(
        hovertemplate="%{y}<br>%{x:.2f}% da categoria<br>"
                      "%{customdata[0]:,} vínculos<extra></extra>")
    mostra_grafico(fig, key="cnes_pj_classe", altura=320)
    st.caption(
        "Quem atua mais como PJ tem mais poder de negociar a forma de "
        "contratação — ou menos proteção para recusá-la.")


def _ressalva_pj() -> None:
    st.warning(
        "**Este número é piso, não medida completa da pejotização.** O CNES "
        "só registra quem um estabelecimento de saúde declarou. O enfermeiro "
        "que presta serviço como PJ sem ser declarado não aparece aqui — e "
        "os inscritos no COFEN que não têm vínculo nenhum no CNES são quase "
        "metade. Para fechar a conta faltaria RAIS, CAGED ou eSocial.",
        icon="⚠️")


# O bloco "SCP × CNES" foi retirado da tela em 14/12/2026. O teste procurava
# a SCP pelo CNPJ do ESTABELECIMENTO DE SAÚDE, então respondia "a SCP é um
# estabelecimento de saúde?" e não "a SCP emprega enfermagem?" — o zero de
# 8.190 era esperado pela construção do CNES, não um achado. O cálculo
# (cnes_agregados.ligacao_da_uf) e o receita.parquet continuam no projeto.
# Ver docs/notas_metodo.md.


# A seção "Profissionais com vínculo × inscritos no COFEN" (gráfico por UF)
# saiu da tela em 14/12/2026. A razão por UF mistura duas geografias: o CNES
# conta a pessoa na UF onde TRABALHA e o COFEN na UF onde ela se INSCREVEU.
# DF e RR passavam de 100% por isso — o DF chegava a 121%, puxado pelo
# Entorno de Goiás. O cartão "% dos inscritos no COFEN" sobreviveu na época,
# porque no total nacional as duas geografias se fecham — mas saiu da tela em
# 21/12/2026 também: respondia mais sobre a cobertura do CNES que sobre
# enfermagem. Os dois cálculos continuam no módulo.
# Substituto planejado: profissionais por 1.000 habitantes, com população do
# IBGE. Ver docs/notas_metodo.md.


def _ressalvas_cnes() -> None:
    with st.expander("Ressalvas — leia antes de usar estes números",
                     expanded=True):
        st.markdown(
            "- **VINCULAC é declaração do estabelecimento** ao CNES, não o "
            "contrato de fato. \"Intermediado\" e \"cooperado\" são como o "
            "estabelecimento classificou o vínculo.\n"
            "- **Jornada somada acima de 80h** semanais é mais provável erro "
            "de cadastro que jornada real.\n"
            "- **O CNES só tem quem está vinculado a estabelecimento de "
            "saúde.** Quem não tem vínculo nenhum, ou trabalha fora do "
            "setor, não aparece.\n"
            "- **No município, contagens de 1 a 4 saem como "
            f"`{cnes_agregados.MARCA_SUPRIMIDO}`**, para não identificar "
            "ninguém. UF e Brasil não têm supressão.\n"
            "- **Profissionais somados entre municípios dão mais que o total "
            "da UF**, porque quem trabalha em dois municípios conta nos "
            "dois. UF e Brasil são os números que fecham.\n"
            "- **Competência única (2026-08).** Não há série temporal aqui: "
            "nada nesta aba mostra tendência.\n"
            "- **Nem todo inscrito trabalha em estabelecimento de saúde:** "
            "quem atua em home care, docência ou consultório, ou não "
            "exerce, não aparece no CNES.")


def aba_vinculos_cnes(competencia_cnes: str) -> None:
    """A aba, sem nenhum acoplamento com as outras.

    Desde 21/12/2026 ela não lê o COFEN: o cartão "% dos inscritos no COFEN"
    saiu da tela. Antes a comparação dependia de uma variável preenchida
    dentro da aba CNPJ × COFEN — funcionava porque o Streamlit executa todas
    as abas, mas sumiria se aquela aba mudasse. Agora não há o que acoplar.
    """
    st.subheader("Vínculos (CNES)")
    dados = carrega_cnes(competencia_cnes)
    dicionario = dados["dicionario"]

    st.caption(
        "**CNES/DATASUS**, arquivo de Profissionais (PF), competência "
        f"{dicionario.get('competencia', competencia_cnes)}. "
        "Uma linha do PF é um **vínculo** (profissional × estabelecimento × "
        "CBO), não uma pessoa. Os filtros da barra lateral valem para o lado "
        "do CNPJ e **não** afetam esta aba.")

    _cartoes_cnes(dados)
    _ressalvas_cnes()
    st.divider()
    _pejotizacao(dados)
    _ressalva_pj()
    _pj_por_classe(dados)
    _pj_por_uf(dados)
    st.divider()
    _forma_por_uf(dados)
    st.divider()
    _natureza_por_familia(dados)
    st.divider()
    _jornada_cnes(dados)
    st.divider()
    _ranking_municipios_cnes(dados)


# --------------------------------------------------------------------------
# Principal
# --------------------------------------------------------------------------



# --------------------------------------------------------------------------
# Aba: vínculos formais (RAIS)
# --------------------------------------------------------------------------

# Cor fixa por categoria, pelo mesmo motivo das formas de inserção: a
# legenda não pode trocar de cor entre um gráfico e outro da mesma aba.
CORES_CATEGORIA = {
    "Enfermeiro": "#1B5E9C",
    "Técnico de enfermagem": "#7B3294",
    "Auxiliar de enfermagem": "#B07A1E",
}
COR_CATEGORIA_DESCONHECIDA = "#616161"

ORDEM_CATEGORIAS = ["Enfermeiro", "Técnico de enfermagem",
                    "Auxiliar de enfermagem"]


def cor_da_categoria(rotulo: str) -> str:
    return CORES_CATEGORIA.get(str(rotulo), COR_CATEGORIA_DESCONHECIDA)


def mapa_de_cores_de_categoria(rotulos) -> dict[str, str]:
    return {str(r): cor_da_categoria(r) for r in rotulos}


def reais(valor) -> str:
    """R$ no formato brasileiro."""
    if valor is None or valor != valor:
        return "—"
    inteiro = f"{float(valor):,.2f}"
    return "R$ " + inteiro.replace(",", "·").replace(".", ",").replace("·", ".")


# Formato de dinheiro dos gráficos: "R$ 5.946", sem centavos e com ponto no
# milhar. O plotly não tem locale pt-BR, então o ponto no milhar vem do
# `separators` do layout; o rótulo de cima da barra usa texttemplate, que é
# avaliado por ponto — uma lista de textos casaria errado quando o px.bar
# cria um trace por categoria.
EIXO_REAIS = dict(tickprefix="R$ ", tickformat=",.0f")


def formata_eixo_de_reais(fig, eixo: str = "y") -> None:
    """Prefixo R$ e ponto no milhar no eixo dos valores."""
    (fig.update_yaxes if eixo == "y" else fig.update_xaxes)(**EIXO_REAIS)


LEGENDA_RAIS = (
    "RAIS 2025 (Ministério do Trabalho). Conta vínculos de emprego formal "
    "ativos em 31/12/2025, não pessoas: quem tem dois empregos aparece duas "
    "vezes."
)

EXPLICA_MEDIANA = (
    "A mediana é o valor do meio; é melhor que a média para comparar, porque "
    "poucos salários altos puxam a média para cima."
)


@st.cache_data(show_spinner=False)
def carrega_rais(nome: str, ano: str) -> pd.DataFrame:
    """Uma tabela da publicação da RAIS, já em cache."""
    return rais_agregados.le(nome, ano)


@st.cache_data(show_spinner=False)
def carrega_rais_controle(ano: str) -> dict:
    return rais_agregados.controle(ano)


def _barras_agrupadas(tabela: pd.DataFrame, x: str, titulo: str,
                      rotulo_x: str, *, key: str,
                      ordem_x: tuple[str, ...] | list[str] | None = None,
                      coluna_valor: str = "pct_da_categoria",
                      rotulo_y: str = "% da categoria",
                      texto: str | None = None) -> None:
    """Barras agrupadas por categoria — o formato padrão desta aba.

    O eixo Y é percentual da categoria, não contagem: as três categorias têm
    tamanhos muito diferentes (o técnico é o dobro do enfermeiro), então
    contagem lado a lado só mostraria qual é a maior.
    """
    if tabela.empty:
        st.info("Sem dados para este recorte.")
        return
    dados = tabela.rename(columns={coluna_valor: rotulo_y, x: rotulo_x,
                                   "rotulo": "Categoria"})
    fig = px.bar(dados, x=rotulo_x, y=rotulo_y, color="Categoria",
                 barmode="group", title=titulo,
                 text=texto,
                 color_discrete_map=mapa_de_cores_de_categoria(
                     dados["Categoria"].unique()),
                 category_orders={"Categoria": ORDEM_CATEGORIAS})
    if ordem_x:
        presentes = [c for c in ordem_x if c in set(dados[rotulo_x])]
        fig.update_xaxes(categoryorder="array", categoryarray=presentes)
    fig.update_yaxes(ticksuffix="%")
    mostra_grafico(fig, key=key)


def _barras_100(tabela: pd.DataFrame, cor: str, titulo: str, *, key: str,
                coluna_valor: str = "pct_da_categoria",
                ordem_cor: list[str] | None = None,
                cores: dict[str, str] | None = None) -> None:
    """Barra horizontal 100% empilhada, uma barra por categoria.

    Serve para composição: o leitor compara a fatia, não o tamanho. Como já
    vem em percentual da categoria, as três barras têm o mesmo comprimento.
    """
    if tabela.empty:
        st.info("Sem dados para este recorte.")
        return
    dados = tabela.rename(columns={coluna_valor: "% da categoria",
                                   cor: "Grupo", "rotulo": "Categoria"})
    fig = px.bar(dados, x="% da categoria", y="Categoria", color="Grupo",
                 orientation="h", title=titulo,
                 color_discrete_map=cores,
                 color_discrete_sequence=None if cores else CORES,
                 category_orders={
                     "Categoria": ORDEM_CATEGORIAS[::-1],
                     **({"Grupo": ordem_cor} if ordem_cor else {})})
    fig.update_xaxes(ticksuffix="%", range=[0, 100])
    mostra_grafico(fig, key=key)


CORES_SEXO = {"Feminino": "#7B3294", "Masculino": "#1B5E9C"}

# Uma key por rosca de sexo. Fica aqui, e não no call site, porque as três
# roscas saem de um laço: o detector de keys do teste não lê key dinâmica,
# então quem garante a unicidade é este dicionário (há teste para ele).
CHAVES_ROSCA_SEXO = {
    "Enfermeiro": "rais_sexo_rosca_enfermeiro",
    "Técnico de enfermagem": "rais_sexo_rosca_tecnico",
    "Auxiliar de enfermagem": "rais_sexo_rosca_auxiliar",
}


def _rosca(tabela: pd.DataFrame, nomes: str, valores: str, titulo: str, *,
           key: str, cores: dict[str, str] | None = None,
           ordem: list[str] | None = None,
           altura: int = ALTURA_GRAFICO) -> None:
    """Pizza com furo, com o % em cada fatia.

    Serve quando a pergunta é "como se divide dentro desta categoria" e as
    fatias são poucas. Para comparar categorias entre si a barra empilhada
    continua melhor — por isso as duas convivem nesta aba.
    """
    if tabela.empty:
        st.info("Sem dados para este recorte.")
        return
    fig = px.pie(tabela, names=nomes, values=valores, hole=0.55,
                 title=titulo,
                 color=nomes if cores else None,
                 color_discrete_map=cores,
                 color_discrete_sequence=None if cores else CORES,
                 category_orders={nomes: ordem} if ordem else None)
    fig.update_traces(textinfo="percent", textposition="inside",
                      sort=False,
                      hovertemplate="%{label}<br>%{value:,} vínculos"
                                    "<br>%{percent}<extra></extra>")
    mostra_grafico(fig, key=key, altura=altura)


def _cartoes_rais(ano: str) -> None:
    """Os quatro números do topo. Todos saem dos CSVs."""
    total = rais_agregados.total_de_vinculos(ano)
    mulheres = rais_agregados.pct_mulheres(ano)
    mediana = rais_agregados.mediana_da_categoria(
        rais_agregados.CATEGORIA_ENFERMEIRO, ano)
    temporario = rais_agregados.pct_temporario_publico(
        rais_agregados.CATEGORIA_ENFERMEIRO, ano)

    colunas = st.columns(4)
    with colunas[0]:
        st.metric("Vínculos formais ativos", numero(total))
        st.caption("Enfermeiro, técnico e auxiliar somados")
    with colunas[1]:
        st.metric("São de mulheres", pct_br(mulheres))
        st.caption("Dos vínculos das três categorias")
    with colunas[2]:
        st.metric("Mediana do enfermeiro", reais(mediana))
        st.caption("Remuneração de dezembro de 2025")
    with colunas[3]:
        st.metric("Enfermeiros em contrato temporário público",
                  pct_br(temporario))
        st.caption("Contrato temporário do setor público")
    st.caption(LEGENDA_RAIS)


def _faixa_etaria_rais(ano: str) -> None:
    st.subheader("Idade")
    _responde("P 2.2", "faixa etária de quem está empregado")
    tabela = rais_agregados.faixa_etaria(ano)
    _barras_agrupadas(tabela, "faixa_etaria",
                      "Faixa etária, em % de cada categoria",
                      "Faixa etária", key="rais_faixa_etaria",
                      ordem_x=rais_agregados.FAIXAS_ETARIAS)
    resumo = rais_agregados.idade_resumo(ano)
    if not resumo.empty:
        partes = [f"{linha['rotulo']}: "
                  f"{decimal_br(linha['idade_media'])} anos"
                  for _, linha in resumo.iterrows()]
        st.caption("Idade média — " + " · ".join(partes)
                   + ". A faixa até 17 anos fica de fora do gráfico: são "
                     "poucos vínculos e a faixa não é comparável às outras.")


def _sexo_rais(ano: str) -> None:
    st.subheader("Sexo")
    _responde("P 2.3", "composição por sexo de quem está empregado")
    tabela = rais_agregados.sexo(ano)
    if tabela.empty:
        st.info("Sem dados para este recorte.")
        return
    # uma rosca por categoria, lado a lado: a comparação aqui é entre as
    # três, e três roscas pequenas leem melhor que uma barra só
    presentes = [r for r in ORDEM_CATEGORIAS if r in set(tabela["rotulo"])]
    colunas = st.columns(len(presentes)) if presentes else []
    for coluna, rotulo in zip(colunas, presentes):
        with coluna:
            _rosca(tabela[tabela["rotulo"] == rotulo],
                   "sexo", "ativos_31_12", rotulo,
                   key=CHAVES_ROSCA_SEXO[rotulo], cores=CORES_SEXO,
                   ordem=["Feminino", "Masculino"], altura=300)
    st.caption("Percentual dos vínculos de cada categoria. As cores são as "
               "mesmas nas três roscas.")


def _remuneracao_rais(ano: str) -> None:
    st.subheader("Remuneração")
    _responde("P 2.6", "quanto recebe quem tem vínculo formal")
    total = rais_agregados.remuneracao(rais_agregados.RECORTE_TOTAL, ano)
    if not total.empty:
        dados = total.rename(columns={"mediana_reais": "Mediana (R$)",
                                      "rotulo": "Categoria"})
        fig = px.bar(dados, x="Categoria", y="Mediana (R$)",
                     title="Mediana da remuneração de dezembro, por categoria",
                     color="Categoria",
                     custom_data=["media_reais", "n_vinculos"],
                     color_discrete_map=mapa_de_cores_de_categoria(
                         dados["Categoria"].unique()),
                     category_orders={"Categoria": ORDEM_CATEGORIAS})
        fig.update_traces(
            texttemplate="R$ %{y:,.0f}", textposition="outside",
            cliponaxis=False,
            hovertemplate=(
                "%{x}<br>Mediana: R$ %{y:,.2f}"
                "<br>Média: R$ %{customdata[0]:,.2f}"
                "<br>Vínculos: %{customdata[1]:,}<extra></extra>"))
        # as categorias já estão no eixo X; a legenda lateral só repetia
        fig.update_layout(showlegend=False)
        formata_eixo_de_reais(fig, "y")
        mostra_grafico(fig, key="rais_remuneracao_categoria")
    st.caption(EXPLICA_MEDIANA)

    por_uf = rais_agregados.remuneracao(rais_agregados.RECORTE_UF, ano)
    if por_uf.empty:
        return
    rotulos = [r for r in ORDEM_CATEGORIAS if r in set(por_uf["rotulo"])]
    escolhida = st.selectbox("Categoria", rotulos, key="rais_uf_categoria")
    recorte = por_uf[por_uf["rotulo"] == escolhida].sort_values(
        "mediana_reais")
    dados = recorte.rename(columns={"mediana_reais": "Mediana (R$)",
                                    "grupo": "UF"})
    fig = px.bar(dados, x="Mediana (R$)", y="UF", orientation="h",
                 title=f"Mediana por UF — {escolhida}",
                 custom_data=["media_reais", "n_vinculos"],
                 color_discrete_sequence=[cor_da_categoria(escolhida)])
    fig.update_traces(
        texttemplate="R$ %{x:,.0f}", textposition="outside", cliponaxis=False,
        hovertemplate=(
            "%{y}<br>Mediana: R$ %{x:,.2f}"
            "<br>Média: R$ %{customdata[0]:,.2f}"
            "<br>Vínculos: %{customdata[1]:,}<extra></extra>"))
    formata_eixo_de_reais(fig, "x")
    mostra_grafico(fig, key="rais_remuneracao_uf", altura=640)


def _tipo_vinculo_rais(ano: str) -> None:
    st.subheader("Tipo de vínculo")
    _responde("P 3.1", "como o vínculo formal é contratado")
    tabela = rais_agregados.tipo_vinculo_agrupado(ano)
    rotulos = [r for r in ORDEM_CATEGORIAS if r in set(tabela["rotulo"])]
    if rotulos:
        escolhida = st.selectbox("Categoria", rotulos,
                                 key="rais_tipo_vinculo_categoria")
        _rosca(tabela[tabela["rotulo"] == escolhida],
               "grupo", "ativos_31_12",
               f"Tipo de vínculo — {escolhida}",
               key="rais_tipo_vinculo_rosca")
    # a barra fica embaixo: a rosca mostra uma categoria, a barra compara as três
    _barras_100(tabela, "grupo",
                "Tipo de vínculo, em % de cada categoria",
                key="rais_tipo_vinculo")
    temporario = rais_agregados.pct_temporario_publico(
        rais_agregados.CATEGORIA_ENFERMEIRO, ano)
    st.caption(
        f"{pct_br(temporario)} dos vínculos de enfermeiro são contrato "
        "temporário do setor público (lei federal, estadual ou municipal) — "
        "emprego formal, mas com prazo e sem a estabilidade do estatutário. "
        f"Grupos abaixo de {pct_br(rais_agregados.PISO_GRUPO_PCT, 0)} em "
        f"todas as "
        "categorias ficam juntos em “Outros”."
    )

    natureza = rais_agregados.natureza_juridica(ano)
    _barras_100(natureza, "natureza_juridica",
                "Natureza jurídica do empregador, em % de cada categoria",
                key="rais_natureza_juridica")


def _horas_rais(ano: str) -> None:
    st.subheader("Horas contratadas")
    _responde("P 3.3", "jornada contratada em cada vínculo")
    tabela = rais_agregados.horas_contratadas(ano)
    _barras_agrupadas(tabela, "faixa_horas_semanais",
                      "Horas semanais contratadas, em % de cada categoria",
                      "Faixa de horas", key="rais_horas",
                      ordem_x=rais_agregados.FAIXAS_HORAS)
    media = rais_agregados.horas_media(ano)
    partes = [f"{linha['rotulo']}: "
              f"{decimal_br(linha['horas_semanais_media'])} h"
              for _, linha in media.iterrows()] if not media.empty else []
    st.caption(
        ("Média semanal — " + " · ".join(partes) + ". " if partes else "")
        + "Horas de cada vínculo; a soma por pessoa vem do CNES."
    )


def _afastamentos_rais(ano: str) -> None:
    st.subheader("Afastamentos")
    _responde("P 3.4 e P 4.10", "adoecimento e afastamento no trabalho")
    tabela = rais_agregados.afastamentos(ano)
    _barras_agrupadas(tabela, "causa_principal",
                      "Causa do afastamento, em % de cada categoria",
                      "Causa principal", key="rais_afastamentos")
    com = rais_agregados.pct_com_afastamento(ano)
    if not com.empty:
        partes = [f"{linha['rotulo']}: {pct_br(linha['pct'])}"
                  for _, linha in com.iterrows()]
        st.caption(
            "Teve algum afastamento no ano — " + " · ".join(partes)
            + ". O gráfico deixa de fora a linha “sem afastamento”, que é a "
              "maioria dos vínculos e achataria as causas."
        )


def _raca_renda_rais(ano: str) -> None:
    st.subheader("Raça/cor e renda")
    _responde("P 4.13", "desigualdade de renda por raça/cor")
    composicao = rais_agregados.raca_cor(ano)
    _barras_100(composicao, "raca_cor",
                "Composição por raça/cor, em % de cada categoria",
                key="rais_raca_composicao")

    por_raca = rais_agregados.remuneracao(rais_agregados.RECORTE_RACA, ano)
    duas = por_raca[por_raca["categoria"].isin(
        [rais_agregados.CATEGORIA_ENFERMEIRO,
         rais_agregados.CATEGORIA_TECNICO])]
    if not duas.empty:
        dados = duas.rename(columns={"mediana_reais": "Mediana (R$)",
                                     "grupo": "Raça/cor",
                                     "rotulo": "Categoria"})
        fig = px.bar(dados, x="Raça/cor", y="Mediana (R$)", color="Categoria",
                     barmode="group",
                     title="Mediana da remuneração por raça/cor",
                     custom_data=["media_reais", "n_vinculos"],
                     color_discrete_map=mapa_de_cores_de_categoria(
                         dados["Categoria"].unique()),
                     category_orders={"Categoria": ORDEM_CATEGORIAS})
        fig.update_traces(
            texttemplate="R$ %{y:,.0f}", textposition="outside",
            cliponaxis=False,
            hovertemplate=(
                "%{x}<br>Mediana: R$ %{y:,.2f}"
                "<br>Média: R$ %{customdata[0]:,.2f}"
                "<br>Vínculos: %{customdata[1]:,}<extra></extra>"))
        formata_eixo_de_reais(fig, "y")
        mostra_grafico(fig, key="rais_raca_mediana")
    st.caption(
        "Mostra desigualdade; se há discriminação vivida, só questionário "
        "responde. “Não identificado” é o campo em branco na declaração do "
        "empregador, não uma raça/cor."
    )


def _rotatividade_rais(ano: str) -> None:
    st.subheader("Rotatividade")
    _responde("P 3.7", "permanência no emprego (apoio)")
    por_categoria = rais_agregados.rotatividade_por_categoria(ano)
    if not por_categoria.empty:
        dados = por_categoria.rename(columns={"pct_desligados": "% desligados",
                                              "rotulo": "Categoria"})
        fig = px.bar(dados, x="Categoria", y="% desligados", color="Categoria",
                     title="Desligados no ano, em % dos vínculos do ano",
                     color_discrete_map=mapa_de_cores_de_categoria(
                         dados["Categoria"].unique()),
                     category_orders={"Categoria": ORDEM_CATEGORIAS})
        fig.update_yaxes(ticksuffix="%")
        mostra_grafico(fig, key="rais_rotatividade_categoria")

    por_uf = rais_agregados.rotatividade(ano)
    if not por_uf.empty:
        rotulos = [r for r in ORDEM_CATEGORIAS if r in set(por_uf["rotulo"])]
        escolhida = st.selectbox("Categoria", rotulos,
                                 key="rais_rotatividade_uf_categoria")
        recorte = por_uf[por_uf["rotulo"] == escolhida].sort_values(
            "pct_desligados")
        dados = recorte.rename(columns={"pct_desligados": "% desligados"})
        fig = px.bar(dados, x="% desligados", y="uf", orientation="h",
                     title=f"Desligados no ano por UF — {escolhida}",
                     custom_data=["desligados_no_ano", "vinculos_no_ano"],
                     color_discrete_sequence=[cor_da_categoria(escolhida)])
        fig.update_traces(hovertemplate=(
            "%{y}<br>%{x:.1f}% desligados"
            "<br>Desligados: %{customdata[0]:,}"
            "<br>Vínculos no ano: %{customdata[1]:,}<extra></extra>"))
        fig.update_xaxes(ticksuffix="%")
        mostra_grafico(fig, key="rais_rotatividade_uf", altura=640)
    st.caption(
        "Desligados no ano sobre o total de vínculos que existiram no ano. "
        "Serve para comparar UFs e categorias entre si, não como taxa de "
        "rotatividade absoluta: o denominador é o total do ano, não a média "
        "do estoque."
    )


def _ressalvas_rais() -> None:
    with st.expander("Ressalvas da RAIS"):
        st.markdown(
            "- **Vínculo, não pessoa.** Quem tem dois empregos formais "
            "aparece duas vezes. A contagem de pessoas vem do CNES.\n"
            "- **Só emprego formal.** Quem trabalha como PJ, cooperado ou "
            "autônomo não está aqui — essa parte é a aba Vínculos (CNES).\n"
            "- **Ativos em 31/12.** Quem saiu durante o ano não entra no "
            "estoque; aparece só na rotatividade.\n"
            "- **Remuneração nominal de dezembro**, sem correção pela "
            "inflação e sem desconto.\n"
            "- **Declaração do empregador.** Raça/cor, horas e tipo de "
            "vínculo são o que o empregador declarou.\n"
            "- Recortes com menos de 30 vínculos não são publicados."
        )


def aba_vinculos_rais(ano: str) -> None:
    st.subheader("Vínculos formais (RAIS)")
    st.markdown(
        "A RAIS responde o que o CNES não responde: **como a pessoa é "
        "contratada e quanto recebe** no emprego formal. O CNES diz onde ela "
        "atende; aqui estão o tipo de contrato, a jornada, a remuneração, os "
        "afastamentos e os desligamentos."
    )
    _cartoes_rais(ano)
    _ressalvas_rais()
    st.divider()
    _faixa_etaria_rais(ano)
    st.divider()
    _sexo_rais(ano)
    st.divider()
    _remuneracao_rais(ano)
    st.divider()
    _tipo_vinculo_rais(ano)
    st.divider()
    _horas_rais(ano)
    st.divider()
    _afastamentos_rais(ano)
    st.divider()
    _raca_renda_rais(ano)
    st.divider()
    _rotatividade_rais(ano)


# --------------------------------------------------------------------------
# Aba: saúde do trabalhador (SINAN)
# --------------------------------------------------------------------------

CORES_AGRAVO = {
    "Material biológico": "#1B5E9C",
    "Acidente grave": "#B07A1E",
    "LER/DORT": "#7B3294",
    "Transtorno mental": "#2E7D5B",
    "Violência": "#A6341E",
}

# Opacidade da barra preliminar. O tracejado faz o mesmo papel nas linhas.
OPACIDADE_PRELIMINAR = 0.45

# Grupos que são ausência de dado, não categoria da pessoa. Vão em cinza e no
# fim da barra, para não disputar leitura com as categorias de verdade — e
# porque a paleta rotativa dava a mesma cor para "Branca" e "Sem informação".
GRUPOS_SEM_INFORMACAO = ("Ignorado", "Ignorada", "Sem informação",
                         "Não identificado")
CINZAS_SEM_INFORMACAO = ("#9E9E9E", "#C7C7C7", "#E0E0E0", "#B0B0B0")


def cores_do_recorte(grupos, ordem=()) -> dict[str, str]:
    """Cor por grupo: paleta para as categorias, cinza para as ausências."""
    presentes = [g for g in ordem if g in set(grupos)]
    presentes += [g for g in grupos if g not in presentes]
    categorias = [g for g in presentes if g not in GRUPOS_SEM_INFORMACAO]
    ausencias = [g for g in presentes if g in GRUPOS_SEM_INFORMACAO]
    cores = {g: CORES[i % len(CORES)] for i, g in enumerate(categorias)}
    for i, grupo in enumerate(ausencias):
        cores[grupo] = CINZAS_SEM_INFORMACAO[i % len(CINZAS_SEM_INFORMACAO)]
    return cores


def ordem_do_recorte(grupos, ordem=()) -> list[str]:
    """A ordem pedida, com as ausências sempre no fim."""
    presentes = [g for g in ordem if g in set(grupos)]
    presentes += [g for g in grupos if g not in presentes]
    categorias = [g for g in presentes if g not in GRUPOS_SEM_INFORMACAO]
    ausencias = [g for g in presentes if g in GRUPOS_SEM_INFORMACAO]
    return categorias + ausencias


LEGENDA_SINAN = (
    "SINAN (Ministério da Saúde). Conta NOTIFICAÇÕES, não casos e não "
    "pessoas: caso não notificado não aparece, e a mesma pessoa notificada "
    "duas vezes conta duas vezes."
)

NOTA_ACGR = (
    "A partir de 2020 as notificações de acidente grave entre técnicos de "
    "enfermagem mudaram de patamar (de cerca de 1,8 mil em 2019 para 12 a "
    "18,5 mil por ano) e se mantiveram. Provável mudança na prática de "
    "notificação dos serviços de saúde desde a pandemia; não interpretar "
    "como aumento real de acidentes."
)

NOTA_DESFECHO = (
    "O acompanhamento após o acidente dura meses; nos anos preliminares "
    "muitos desfechos ainda estão sem informação."
)

NOTA_COMPLETUDE_VIOL = (
    "A ocupação passou a ser mais preenchida ao longo dos anos; parte do "
    "aumento das notificações de enfermagem vem disso. A série não deve ser "
    "lida como crescimento da violência."
)


@st.cache_data(show_spinner=False)
def carrega_sinan(nome: str) -> pd.DataFrame:
    return sinan_agregados.le(nome)


def cor_do_agravo(curto: str) -> str:
    return CORES_AGRAVO.get(str(curto), COR_CATEGORIA_DESCONHECIDA)


def _marca_preliminares(fig, preliminares: set[str]) -> None:
    """Deixa a barra do ano preliminar mais clara.

    O plotly não aceita opacidade por ponto numa barra, então o jeito é uma
    lista de cores — uma por barra, com alfa menor nos anos preliminares.
    """
    if not preliminares:
        return
    for trace in fig.data:
        if getattr(trace, "x", None) is None:
            continue
        cor = trace.marker.color if trace.marker else None
        if not isinstance(cor, str):
            continue
        trace.marker.color = [
            cor if str(x) not in preliminares else _clareia(cor)
            for x in trace.x]


def _clareia(cor: str) -> str:
    """#1B5E9C -> rgba(...) com alfa menor."""
    if not cor.startswith("#") or len(cor) != 7:
        return cor
    r, g, b = (int(cor[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r},{g},{b},{OPACIDADE_PRELIMINAR})"


def _legenda_preliminar(preliminares) -> None:
    anos = ", ".join(sorted(preliminares))
    if anos:
        st.caption(f"Barras e linhas mais claras ou tracejadas: base "
                   f"**preliminar** ({anos}) — ainda em digitação, tende a "
                   f"crescer.")


def _cartoes_sinan(anual: pd.DataFrame, ultimo: str) -> None:
    total = int(anual["notificacoes"].sum())
    pct_acbi = sinan_agregados.participacao(sinan_agregados.ACBI, ultimo)
    colunas = st.columns(3)
    with colunas[0]:
        st.metric("Notificações de enfermagem (2019–2025)", numero(total))
        st.caption("Enfermeiro, técnico e auxiliar, nos cinco agravos")
    with colunas[1]:
        st.metric("Da enfermagem no acidente com material biológico",
                  pct_br(pct_acbi))
        st.caption(f"Em {ultimo} — metade das notificações do país")
    with colunas[2]:
        st.metric("Agravos analisados", str(len(sinan_agregados.AGRAVOS)))
        st.caption("Material biológico, acidente grave, LER/DORT, "
                   "transtorno mental e violência")
    st.caption(LEGENDA_SINAN)


HOVER_PARTICIPACAO = (
    "%{x} · %{fullData.name}<br>%{y:.1f}% da enfermagem"
    "<br>%{customdata[0]:,} notificações de enfermagem"
    "<br>de %{customdata[1]:,} do agravo<extra></extra>"
)


def _tracejado_preliminar(fig, dados: pd.DataFrame, serie: str, x: str,
                          y: str, cores: dict[str, str]) -> None:
    """Acrescenta, por série, o trecho preliminar tracejado.

    A fronteira sai da coluna `situacao`, série por série — não de uma lista
    de anos: o VIOL fecha um ano depois dos outros, e o corte muda a cada
    atualização do DATASUS.

    O trecho tracejado começa no ÚLTIMO ano final, repetido, para a linha não
    ficar com um buraco entre as duas partes.
    """
    for nome in dados[serie].unique():
        da_serie = dados[dados[serie] == nome].sort_values(x)
        finais = da_serie[~da_serie["preliminar"]]
        preliminares = da_serie[da_serie["preliminar"]]
        if preliminares.empty:
            continue
        ponte = finais.tail(1)
        trecho = pd.concat([ponte, preliminares]) if not ponte.empty \
            else preliminares
        fig.add_scatter(
            x=trecho[x], y=trecho[y], mode="lines+markers", name=nome,
            legendgroup=nome,
            # só entra na legenda se a série não tiver parte sólida nenhuma
            showlegend=finais.empty,
            line=dict(dash="dash", color=cores.get(nome)),
            marker=dict(color=cores.get(nome)),
            customdata=trecho[["notificacoes", "total_do_agravo"]].to_numpy(),
            hovertemplate=HOVER_PARTICIPACAO)


def _participacao_por_ano(anual: pd.DataFrame, preliminares: set[str]) -> None:
    st.subheader("Quanto do agravo é da enfermagem")
    _responde("P 4.6 e P 4.1",
              "frequência e tipo de acidentes de trabalho, e como se "
              "caracteriza a saúde dos trabalhadores")
    quais = [sinan_agregados.ACBI, sinan_agregados.ACGR,
             sinan_agregados.LERD, sinan_agregados.MENT]
    dados = anual[anual["agravo"].isin(quais)].rename(
        columns={"agravo_curto": "Agravo", "pct": "% da enfermagem",
                 "ano": "Ano"})
    if dados.empty:
        st.info("Sem dados para este recorte.")
        return
    cores = {k: cor_do_agravo(k) for k in dados["Agravo"].unique()}
    # a parte sólida é só o que está fechado; o preliminar entra tracejado
    solido = dados[~dados["preliminar"]]
    fig = px.line(solido if not solido.empty else dados.head(0),
                  x="Ano", y="% da enfermagem", color="Agravo", markers=True,
                  title="Participação da enfermagem no total de cada agravo",
                  custom_data=["notificacoes", "total_do_agravo"],
                  color_discrete_map=cores)
    fig.update_traces(hovertemplate=HOVER_PARTICIPACAO)
    _tracejado_preliminar(fig, dados, "Agravo", "Ano", "% da enfermagem",
                          cores)
    fig.update_yaxes(ticksuffix="%")
    for ano in sorted(preliminares):
        fig.add_vrect(x0=ano, x1=ano, line_width=0, fillcolor="gray",
                      opacity=0.06)
    mostra_grafico(fig, key="sinan_participacao")
    st.caption(
        "O denominador é o total do próprio agravo no SINAN, nunca vínculo "
        "ou profissional de outra base. Escalas muito diferentes: o material "
        "biológico é metade das notificações, o LER/DORT fica perto de 2%."
    )
    _legenda_preliminar(preliminares)


def _acbi_por_categoria(preliminares: set[str]) -> None:
    st.subheader("Material biológico, por categoria")
    _responde("P 4.6", "frequência e tipo de acidentes de trabalho")
    tabela = sinan_agregados.por_ano()
    dados = tabela[tabela["agravo"] == sinan_agregados.ACBI].rename(
        columns={"rotulo": "Categoria", "ano": "Ano",
                 "notificacoes": "Notificações"})
    if dados.empty:
        st.info("Sem dados para este recorte.")
        return
    fig = px.bar(dados, x="Ano", y="Notificações", color="Categoria",
                 title="Notificações de acidente com material biológico",
                 color_discrete_map=mapa_de_cores_de_categoria(
                     dados["Categoria"].unique()),
                 category_orders={"Categoria": ORDEM_CATEGORIAS})
    fig.update_layout(barmode="stack")
    _marca_preliminares(fig, preliminares)
    mostra_grafico(fig, key="sinan_acbi_categoria")
    _legenda_preliminar(preliminares)


def _acbi_por_uf() -> None:
    st.subheader("Material biológico, por UF")
    _responde("P 4.6", "frequência e tipo de acidentes de trabalho")
    final = sinan_agregados.ultimo_ano_final(sinan_agregados.ACBI)
    ultimo = sinan_agregados.ultimo_ano()
    opcoes = [a for a in (final, ultimo) if a]
    rotulo = {a: (f"{a} (último ano final)" if a == final
                  else f"{a} (preliminar)") for a in opcoes}
    escolhido = st.selectbox("Ano", opcoes, key="sinan_uf_ano",
                             format_func=lambda a: rotulo.get(a, a))
    dados = sinan_agregados.uf_do_agravo(sinan_agregados.ACBI, escolhido)
    if dados.empty:
        st.info("Sem dados para este ano.")
        return
    fig = px.bar(dados.sort_values("notificacoes"), x="notificacoes", y="uf",
                 orientation="h",
                 title=f"Notificações de enfermagem por UF — {escolhido}",
                 labels={"notificacoes": "Notificações", "uf": "UF"},
                 color_discrete_sequence=[cor_do_agravo("Material biológico")])
    mostra_grafico(fig, key="sinan_acbi_uf", altura=640)
    st.caption(
        "Contagem de notificações, sem taxa: dividir por população ou por "
        "vínculo misturaria bases com universos diferentes. UF é a da "
        "notificação (`SG_UF_NOT`), não a de residência."
    )


def _acbi_evolucao(ultimo: str) -> None:
    st.subheader("Desfecho do acidente com material biológico")
    _responde("P 4.6", "frequência e tipo de acidentes de trabalho")
    # abre no último ano FINAL: no preliminar o desfecho ainda não chegou
    final = sinan_agregados.ultimo_ano_final(sinan_agregados.ACBI)
    opcoes = sinan_agregados.anos()
    inicial = opcoes.index(final) if final in opcoes else len(opcoes) - 1
    preliminares = set(sinan_agregados.anos_preliminares())
    escolhido = st.selectbox(
        "Ano do desfecho", opcoes, index=inicial, key="sinan_evolucao_ano",
        format_func=lambda a: f"{a} (preliminar)" if a in preliminares
        else (f"{a} (último ano final)" if a == final else a))
    st.caption(NOTA_DESFECHO)
    dados = sinan_agregados.evolucao_do_agravo(sinan_agregados.ACBI, escolhido)
    if dados.empty:
        st.info("Sem dados para este ano.")
        return
    fig = px.bar(dados, x="notificacoes", y="evolucao", orientation="h",
                 title=f"Evolução das notificações de enfermagem — "
                       f"{escolhido}",
                 labels={"notificacoes": "Notificações",
                         "evolucao": "Evolução"},
                 custom_data=["pct"],
                 color_discrete_sequence=[cor_do_agravo("Material biológico")])
    fig.update_traces(hovertemplate=(
        "%{y}<br>%{x:,} notificações<br>%{customdata[0]:.1f}% do "
        "agravo<extra></extra>"))
    mostra_grafico(fig, key="sinan_acbi_evolucao")
    st.caption(
        "A escala de evolução muda de agravo para agravo: estas categorias "
        "são as do material biológico. Conversão sorológica é o desfecho que "
        "importa clinicamente, e é raro — a maior parte tem alta sem "
        "conversão."
    )


def _nota_do_acgr() -> None:
    st.warning(NOTA_ACGR, icon="⚠️")


def _doencas_por_ano(anual: pd.DataFrame, preliminares: set[str]) -> None:
    st.subheader("LER/DORT e transtorno mental")
    _responde("P 4.1", "como se caracteriza a saúde dos trabalhadores")
    quais = [sinan_agregados.LERD, sinan_agregados.MENT]
    dados = anual[anual["agravo"].isin(quais)]
    if dados.empty:
        st.info("Sem dados para este recorte.")
        return
    esquerda, direita = st.columns(2)
    with esquerda:
        contagem = dados.rename(columns={"agravo_curto": "Agravo", "ano": "Ano",
                                         "notificacoes": "Notificações"})
        fig = px.line(contagem, x="Ano", y="Notificações", color="Agravo",
                      markers=True,
                      title="Notificações de enfermagem",
                      color_discrete_map={k: cor_do_agravo(k)
                                          for k in contagem["Agravo"].unique()})
        # contagem com eixo cortado exagera a variação; aqui ela já é pequena
        fig.update_yaxes(rangemode="tozero")
        mostra_grafico(fig, key="sinan_doencas_contagem", altura=360)
    with direita:
        pct = dados.rename(columns={"agravo_curto": "Agravo", "ano": "Ano",
                                    "pct": "% da enfermagem"})
        fig = px.line(pct, x="Ano", y="% da enfermagem", color="Agravo",
                      markers=True,
                      title="Participação no total do agravo",
                      color_discrete_map={k: cor_do_agravo(k)
                                          for k in pct["Agravo"].unique()})
        fig.update_yaxes(ticksuffix="%")
        mostra_grafico(fig, key="sinan_doencas_pct", altura=360)
    st.caption(
        "São os dois agravos menores em volume: dezenas a centenas de "
        "notificações por ano, contra dezenas de milhares no material "
        "biológico. Variação de um ano para o outro pode ser um punhado de "
        "notificações."
    )
    _legenda_preliminar(preliminares)


def _perfil_sinan() -> None:
    st.subheader("Quem é notificado")
    _responde("P 4.1", "como se caracteriza a saúde dos trabalhadores")
    opcoes = {sinan_agregados.MENT: sinan_agregados.NOMES_DE_AGRAVO[
                  sinan_agregados.MENT],
              sinan_agregados.ACBI: sinan_agregados.NOMES_DE_AGRAVO[
                  sinan_agregados.ACBI]}
    escolhido = st.selectbox("Agravo", list(opcoes), key="sinan_perfil_agravo",
                             format_func=lambda a: opcoes[a])
    recortes = (
        ("Sexo", sinan_agregados.por_sexo(), sinan_agregados.ORDEM_SEXO,
         "sinan_perfil_sexo"),
        ("Faixa etária", sinan_agregados.por_faixa_etaria(),
         sinan_agregados.ORDEM_FAIXAS, "sinan_perfil_faixa"),
        ("Raça/cor", sinan_agregados.por_raca(), sinan_agregados.ORDEM_RACA,
         "sinan_perfil_raca"),
    )
    for titulo, tabela, ordem, chave in recortes:
        dados = sinan_agregados.perfil(tabela, escolhido, ordem)
        if dados.empty:
            continue
        dados = dados.rename(columns={"pct": "% da categoria",
                                      "grupo": titulo, "rotulo": "Categoria"})
        grupos = list(dados[titulo].unique())
        fig = px.bar(dados, x="% da categoria", y="Categoria", color=titulo,
                     orientation="h", title=f"{titulo} — 2019 a 2025 somados",
                     custom_data=["notificacoes"],
                     color_discrete_map=cores_do_recorte(grupos, ordem),
                     category_orders={
                         "Categoria": ORDEM_CATEGORIAS[::-1],
                         titulo: ordem_do_recorte(grupos, ordem)})
        fig.update_traces(hovertemplate=(
            "%{y} · %{fullData.name}<br>%{x:.1f}%"
            "<br>%{customdata[0]:,} notificações<extra></extra>"))
        fig.update_xaxes(ticksuffix="%", range=[0, 100])
        mostra_grafico(fig, key=chave, altura=320)
    st.caption(
        "Anos somados porque, por ano, o transtorno mental teria dezenas de "
        "notificações por célula. "
        "“Ignorado” e “Sem informação” são o campo em branco na notificação, "
        "não uma categoria da pessoa — por isso saem em cinza e no fim da "
        "barra."
    )


def _violencia_sinan() -> None:
    st.subheader("Violência relacionada ao trabalho")
    _responde("P 4.8", "assédio moral, sexual ou violência institucional")
    dados = sinan_agregados.participacao_na_violencia()
    colunas = st.columns(2)
    with colunas[0]:
        st.metric("Da enfermagem, sobre todas as notificações",
                  pct_br(dados["pct_sobre_todas"]))
        st.caption(f"{numero(dados['enfermagem'])} de "
                   f"{numero(dados['total'])} notificações relacionadas ao "
                   f"trabalho")
    with colunas[1]:
        st.metric("Da enfermagem, sobre as com ocupação informada",
                  pct_br(dados["pct_sobre_com_ocupacao"]))
        st.caption(f"{numero(dados['enfermagem'])} de "
                   f"{numero(dados['com_ocupacao'])} com ocupação registrada")
    st.info(
        f"A enfermagem é **entre {pct_br(dados['pct_sobre_todas'])} (sobre "
        f"todas as notificações) e {pct_br(dados['pct_sobre_com_ocupacao'])} "
        f"(sobre as que têm ocupação informada)** da violência relacionada ao "
        f"trabalho. "
        f"Os dois números vêm da mesma contagem com denominadores diferentes: "
        f"{numero(dados['sem_ocupacao'])} notificações não dizem qual era a "
        f"ocupação. O valor verdadeiro está entre os dois, e onde exatamente "
        f"depende de essa ausência ser aleatória ou não — o que não dá para "
        f"saber daqui. Apresente sempre os dois.",
        icon="ℹ️")


def _completude_viol() -> None:
    st.subheader("Ocupação não informada na violência")
    _responde("P 4.8", "assédio moral, sexual ou violência institucional")
    serie = sinan_agregados.completude_do_agravo(sinan_agregados.VIOL)
    if serie.empty:
        st.info("Sem dados para este recorte.")
        return
    dados = serie.rename(columns={"pct_sem_ocupacao": "% sem ocupação",
                                  "ano": "Ano"})
    fig = px.line(dados, x="Ano", y="% sem ocupação", markers=True,
                  title="Notificações sem ocupação informada — violência",
                  custom_data=["sem_ocupacao", "total_notificacoes"],
                  color_discrete_sequence=[cor_do_agravo("Violência")])
    fig.update_traces(hovertemplate=(
        "%{x}<br>%{y:.1f}% sem ocupação"
        "<br>%{customdata[0]:,} de %{customdata[1]:,}<extra></extra>"))
    fig.update_yaxes(ticksuffix="%", range=[0, 100])
    mostra_grafico(fig, key="sinan_completude_viol")
    st.warning(NOTA_COMPLETUDE_VIOL, icon="⚠️")


def _rodape_sinan() -> None:
    with st.expander("Fonte, período e método (SINAN)"):
        comp = sinan_agregados.completude()
        st.markdown(
            "**Fonte.** Sistema de Informação de Agravos de Notificação "
            "(SINAN), Ministério da Saúde, pelo FTP público do DATASUS "
            "(`ftp.datasus.gov.br`), arquivos `.dbc` por agravo e ano.\n\n"
            "**Período.** 2019 a 2025. Arquivos **FINAIS** até 2022; de 2023 "
            "em diante **PRELIMINARES** — exceto a violência, que fecha um "
            "ano depois (final até 2024). Base preliminar ainda está sendo "
            "digitada e tende a crescer.\n\n"
            "**Recorte de enfermagem.** Pelo campo `ID_OCUPA_N` (CBO), com a "
            "mesma regra da aba da RAIS: enfermeiro `223505`–`223565`, "
            "técnico e auxiliar pelas listas de código, demais `3222` em "
            "“Outros 3222” (fora destes gráficos) e `223570` perfusionista "
            "excluído. O script importa as listas do `rais_enfermagem.py` "
            "em vez de copiá-las.\n\n"
            "**Unidade.** Notificação, não caso e não pessoa.\n\n"
            "**Completude da ocupação**, por agravo e ano — onde o percentual "
            "é alto, o número de enfermagem é piso, não total:"
        )
        pivo = comp.pivot_table(index="agravo_nome", columns="ano",
                                values="pct_sem_ocupacao", aggfunc="first")
        # decimal="," porque o Styler do pandas não segue o separators do
        # plotly: sem isto a tabela sai com 49.9% no meio da aba em pt-BR
        st.dataframe(pivo.style.format("{:.1f}%", decimal=","),
                     width="stretch", key="sinan_tabela_completude")
        st.caption(
            "Nenhum número desta aba é dividido por vínculo da RAIS ou "
            "profissional do CNES: o denominador é sempre o total do próprio "
            "agravo dentro do SINAN."
        )


def aba_saude_do_trabalhador() -> None:
    st.subheader("Saúde do trabalhador (SINAN)")
    st.markdown(
        "O que **acontece** com quem trabalha: acidente com material "
        "biológico, acidente grave, LER/DORT, transtorno mental e violência "
        "no trabalho. O CNES diz onde a pessoa atende e a RAIS como ela é "
        "contratada; aqui está o adoecimento e o acidente — em "
        "**notificações**: o que foi registrado, não o que aconteceu."
    )
    anual = sinan_agregados.notificacoes_por_agravo_e_ano()
    preliminares = set(sinan_agregados.anos_preliminares())
    ultimo = sinan_agregados.ultimo_ano()

    _cartoes_sinan(anual, ultimo)
    st.divider()
    _participacao_por_ano(anual, preliminares)
    _nota_do_acgr()
    st.divider()
    _acbi_por_categoria(preliminares)
    st.divider()
    _acbi_por_uf()
    st.divider()
    _acbi_evolucao(ultimo)
    st.divider()
    _doencas_por_ano(anual, preliminares)
    st.divider()
    _perfil_sinan()
    st.divider()
    _violencia_sinan()
    st.divider()
    _completude_viol()
    st.divider()
    _rodape_sinan()

# ======================================================================
# Aba "Tecnologia na enfermagem (TIC Saúde)"
#
# Pesquisa AMOSTRAL. Três regras que valem para todo bloco daqui:
#
#   1. Nenhum número vai à tela sem a margem de erro. Barra de erro no
#      gráfico, "±" no rótulo e no hover. Uma diferença de poucos pontos
#      entre recortes pode não existir.
#   2. Margem acima de 10 pontos: barra mais clara e aviso explícito. Não
#      some do gráfico — some seria esconder que a pergunta foi feita.
#   3. Nada daqui se compara com CNES, RAIS ou COFEN, que contam
#      registros. Não há card de contagem nesta aba.
# ======================================================================

TIC_FONTE = (
    "Cetic.br | NIC.br, Pesquisa TIC Saúde. Licença CC BY 4.0."
)

# Cinza-claro para a barra que a margem não sustenta.
COR_IMPRECISA = "#C9D4DC"
COR_TIC = CORES[0]

AVISO_IMPRECISO = (
    "Barras em cinza-claro: margem de erro acima de 10 pontos — "
    "**estimativa imprecisa**, não serve para ordenar nem comparar."
)


def _responde_tic(eixo: str, pergunta: str) -> None:
    st.caption(f"Responde: {eixo} — {pergunta}")


def _rotulo_com_margem(resposta: str, margem) -> str:
    """"Sempre (± 3,4)" — a margem entra no rótulo, não só no hover."""
    if margem is None or pd.isna(margem):
        return str(resposta)
    return f"{resposta} (± {decimal_br(float(margem))})"


def _cores_da_tabela(tabela) -> list[str]:
    """Cinza para "não sabe"; cinza-claro para o que a margem não sustenta."""
    cores = []
    for _, linha in tabela.iterrows():
        if tic_agregados.imprecisa(linha["margem_erro"]):
            cores.append(COR_IMPRECISA)
        elif tic_agregados.e_sem_informacao(linha["resposta"]):
            cores.append(CINZAS_SEM_INFORMACAO[0])
        else:
            cores.append(COR_TIC)
    return cores


# O rótulo do Cetic para a prescrição eletrônica tem 46 caracteres e
# estoura o eixo. Encurta na tela; o original continua no hover, porque é
# ele que diz exatamente o que foi perguntado.
ROTULOS_CURTOS_E15B = {
    "No computador, em formato eletrônico e impressa":
        "No computador (eletrônica, pode ser impressa)",
}


def _barras_tic(tabela, key: str, titulo: str = "", horizontal: bool = True,
                altura: int = ALTURA_GRAFICO, curtos=None) -> None:
    """O gráfico padrão da aba: barra com barra de erro.

    `error_x`/`error_y` recebem a margem, então ela aparece desenhada, não
    só escrita. É o que diferencia esta aba das outras: aqui o número sem
    a margem não quer dizer nada.
    """
    pronta = tic_agregados.ordena_respostas(tabela)
    pronta = pronta[pronta["proporcao"].notna()]
    if pronta.empty:
        st.info("Sem resposta nesta tabela — o Cetic traz só não resposta.")
        return

    pronta = pronta.copy()
    curtos = curtos or {}
    pronta["rotulo"] = [
        _rotulo_com_margem(curtos.get(r["resposta"], r["resposta"]),
                           r["margem_erro"])
        for _, r in pronta.iterrows()]
    cores = _cores_da_tabela(pronta)
    margens = pronta["margem_erro"].fillna(0)

    if horizontal:
        fig = px.bar(pronta, x="proporcao", y="rotulo", orientation="h",
                     title=titulo, error_x=margens,
                     labels={"proporcao": "% (com margem de erro)",
                             "rotulo": ""})
        fig.update_yaxes(autorange="reversed")
    else:
        fig = px.bar(pronta, x="rotulo", y="proporcao", title=titulo,
                     error_y=margens,
                     labels={"proporcao": "% (com margem de erro)",
                             "rotulo": ""})
    fig.update_traces(
        marker_color=cores,
        hovertemplate="%{customdata[0]}<br>%{customdata[1]}%"
                      " ± %{customdata[2]}<extra></extra>",
        customdata=[[r["resposta"], decimal_br(r["proporcao"]),
                     decimal_br(r["margem_erro"])
                     if pd.notna(r["margem_erro"]) else "?"]
                    for _, r in pronta.iterrows()])
    mostra_grafico(fig, key=key, altura=altura)
    if tic_agregados.tem_alguma_imprecisa(pronta):
        st.caption(AVISO_IMPRECISO)


def _cartao_tic(coluna, rotulo: str, codigo: str, publico: str,
                resposta: str, ajuda: str) -> None:
    """Cartão com a margem junto. Nenhum número fixo: tudo vem do CSV."""
    proporcao, margem = tic_agregados.valor(codigo, publico, resposta)
    with coluna:
        if proporcao is None:
            st.metric(rotulo, "—")
            st.caption("Sem resposta nesta tabela.")
            return
        st.metric(rotulo, pct_br(proporcao))
        if margem is not None:
            st.caption(f"± {decimal_br(margem)} pontos · {ajuda}")
        else:
            st.caption(ajuda)


# --------------------------------------------------- blocos da aba TIC --

ENF = tic_agregados.PUBLICO_ENFERMEIROS
EST = tic_agregados.PUBLICO_ESTABELECIMENTOS

RESPOSTA_TEM_COMPUTADOR = "Têm computador disponível (de mesa, portátil ou tablet)"
GRUPO_TREINAMENTO = "Treinamento ou capacitação"
GRUPO_IA = "Inteligência Artificial"
# Trechos, não a frase inteira: as afirmações do F2A têm 90 caracteres e
# a redação muda entre edições. O tic_agregados exige que o trecho case com
# exatamente um grupo, então ambiguidade falha alto em vez de sumir.
AFIRMACOES_F2A = (
    ("bem adaptados", "Sistemas adaptados<br>às necessidades"),
    ("estão treinados", "Profissionais treinados<br>para usá-los"),
)
ESCALA_F2A = ("Discorda", "Não concorda nem discorda", "Concorda")
ROTULO_DA_ESCALA = {"Discorda": "Discorda",
                    "Não concorda nem discorda": "Neutro",
                    "Concorda": "Concorda"}
CORES_DA_ESCALA = {"Discorda": "#B4713D", "Neutro": "#C7C7C7",
                   "Concorda": CORES[0]}

# A redação anterior dizia "motivo mais citado". Todas as barras do D8
# estão entre ~45% e ~55% com margens acima de 10 pontos: os intervalos se
# sobrepõem e a amostra não sustenta ordenar. Dizer qual é o maior seria
# ler ruído como achado.
MOTIVO_CAPACITACAO = "Falta de pessoas capacitadas"

# "Outros motivos" é categoria-resto, não motivo: fica em 2,9% e puxaria a
# média para baixo, fazendo os motivos de verdade parecerem menos citados
# do que são.
MOTIVO_RESTO = "Outros motivos"


def _nota_das_barreiras(motivos) -> str:
    """A nota, com os dois números tirados do CSV."""
    de_verdade = motivos[motivos["resposta"] != MOTIVO_RESTO]
    # A faixa, não a média: entre o menor e o maior vão 26 pontos, e uma
    # média sozinha faria os motivos parecerem equivalentes.
    menor = float(de_verdade["proporcao"].min())
    maior = float(de_verdade["proporcao"].max())
    treinados, _ = tic_agregados.valor(
        "F1D", ENF, f"{GRUPO_TREINAMENTO} — Sim")
    em_cada = round(100 / treinados) if treinados else None
    quantos = f"1 em {em_cada}" if em_cada else "poucos"
    return (
        f"Os motivos citados vão de cerca de {pct_br(menor, 0)} a "
        f"{pct_br(maior, 0)} dos serviços que não usam IA, e os primeiros "
        f"têm margens que se sobrepõem: a amostra não permite ordenar os "
        f"motivos. Falta de pessoas capacitadas está entre eles; "
        f"entre os enfermeiros, cerca de {quantos} fez capacitação em "
        f"informática em saúde (bloco de formação)."
    )


def _acesso_tic() -> None:
    """(a) Computador, internet e frequência de uso."""
    st.markdown("#### Acesso a computador e internet")
    _responde_tic("Eixo 3 · P 2.3 e Eixo 4 · P 2.1",
                  "que infraestrutura de TIC a enfermagem tem à disposição")

    colunas = st.columns(2)
    _cartao_tic(colunas[0], "Com computador no estabelecimento", "E5", ENF,
                RESPOSTA_TEM_COMPUTADOR, "enfermeiros, 2024")
    _cartao_tic(colunas[1], "Usam sempre, entre quem tem", "E9", ENF,
                "Sempre", "denominador diferente: só quem tem computador")

    _barras_tic(tic_agregados.tabela("E6B", ENF), "tic_internet",
                "Internet nos equipamentos do estabelecimento")
    _barras_tic(tic_agregados.tabela("E9", ENF), "tic_frequencia",
                "Com que frequência usam o computador no trabalho")
    st.caption(
        "Os dois cartões têm denominadores diferentes: o primeiro é sobre "
        "todos os enfermeiros, o segundo só sobre quem tem computador. Não "
        "se multiplicam.")


def _pratica_tic() -> None:
    """(b) Prescrição de enfermagem e telessaúde."""
    st.markdown("#### Tecnologias na prática de enfermagem")
    _responde_tic("Eixo 3 · P 3.1",
                  "quais tecnologias a enfermagem usa no cuidado")

    _barras_tic(tic_agregados.tabela("E15B", ENF), "tic_prescricao",
                "Como a prescrição de enfermagem é registrada",
                curtos=ROTULOS_CURTOS_E15B)

    st.markdown("##### Telessaúde: o que existe e o que é usado")
    servicos = tic_agregados.tabela("E14A", ENF)
    indisponivel = servicos[servicos["resposta"].str.contains(
        "Não está disponível", regex=False)].copy()
    indisponivel["resposta"] = [
        tic_agregados.grupo_e_resposta(r)[0]
        for r in indisponivel["resposta"]]
    _barras_tic(indisponivel, "tic_telessaude_indisponivel",
                "Serviço NÃO disponível no estabelecimento", altura=420)
    st.caption(
        "A barra mede ausência: quanto maior, menos o serviço existe. Entre "
        "quem tem computador, a telessaúde esbarra antes na falta do "
        "serviço do que na falta de uso.")


def _habilidades_tic() -> None:
    """(c) Capacitação e IA generativa."""
    st.markdown("#### Formação e uso de IA")
    _responde_tic("Eixo 4 · P 2.2",
                  "que habilidades digitais a enfermagem tem")

    _barras_tic(tic_agregados.com_grupo("F1D", ENF, GRUPO_TREINAMENTO),
                "tic_capacitacao",
                "Fez curso de informática em saúde nos últimos 12 meses")
    _barras_tic(tic_agregados.tabela("F3", ENF), "tic_ia_generativa",
                "Usa recursos de inteligência artificial generativa")


def _avaliacao_tic() -> None:
    """(d) O que os próprios enfermeiros acham, em barras empilhadas."""
    st.markdown("#### O que os enfermeiros acham dos sistemas")
    _responde_tic("Eixo 4 · P 2.3",
                  "como a enfermagem avalia as tecnologias que usa")

    linhas, rotulos_do_eixo = [], []
    for trecho, rotulo in AFIRMACOES_F2A:
        try:
            afirmacao = tic_agregados.grupo_por_trecho("F2A", ENF, trecho)
            dados = tic_agregados.com_grupo("F2A", ENF, afirmacao)
        except tic_agregados.TabelaAusente:
            continue
        rotulos_do_eixo.append((afirmacao, rotulo))
        for _, linha in dados.iterrows():
            if linha["resposta"] not in ESCALA_F2A:
                continue
            linhas.append({
                "afirmacao": afirmacao,
                "posicao": ROTULO_DA_ESCALA[linha["resposta"]],
                "proporcao": linha["proporcao"],
                "margem_erro": linha["margem_erro"],
            })
    if not linhas:
        st.info("Sem a tabela F2A nesta publicação.")
        return

    quadro = pd.DataFrame(linhas)
    fig = px.bar(quadro, x="proporcao", y="afirmacao", color="posicao",
                 orientation="h",
                 category_orders={"posicao": list(CORES_DA_ESCALA)},
                 color_discrete_map=CORES_DA_ESCALA,
                 labels={"proporcao": "% dos enfermeiros", "afirmacao": "",
                         "posicao": ""},
                 custom_data=["posicao", "margem_erro"])
    fig.update_traces(
        hovertemplate="%{customdata[0]}: %{x:.1f}%"
                      " ± %{customdata[1]:.1f}<extra></extra>")
    fig.update_yaxes(tickmode="array",
                     tickvals=[a for a, _ in rotulos_do_eixo],
                     ticktext=[r for _, r in rotulos_do_eixo])
    mostra_grafico(fig, key="tic_avaliacao", altura=320)
    st.caption(
        "Empilhado soma 100% menos quem não soube responder. As margens "
        "estão no hover: as diferenças entre as duas afirmações são "
        "menores que elas.")


def _inovacoes_tic() -> None:
    """(e) Estabelecimentos 2025, público × privado."""
    st.markdown("#### Inovação nos serviços de saúde")
    _responde_tic("Eixo 3 · P 3.4",
                  "que inovações os serviços de saúde adotaram")
    st.caption(
        "Outra edição e outra população: **gestores de estabelecimentos, "
        "2025**. Não é a mesma gente das barras acima e não forma série "
        "com elas.")

    perguntas = [
        ("B0", "Sim", "Prontuário eletrônico", "tic_inova_b0"),
        ("B10", "Sim", "Integrado à RNDS", "tic_inova_b10"),
        ("D5B", f"{GRUPO_IA} — Sim", "Usa inteligência artificial",
         "tic_inova_d5b"),
    ]
    for codigo, resposta, titulo, key in perguntas:
        try:
            dados = tic_agregados.por_esfera(codigo, EST, resposta)
        except tic_agregados.TicIndisponivel:
            continue
        dados = dados.copy()
        dados["resposta"] = dados["categoria"]
        _barras_tic(dados, key, titulo, altura=260)
        if codigo == "B10":
            nao_sabe, _ = tic_agregados.valor("B10", EST, "Não sabe")
            if nao_sabe is not None:
                st.caption(
                    f"{pct_br(nao_sabe)} dos gestores responderam “não "
                    f"sabe”; o valor real pode ser maior.")

    try:
        _barras_tic(tic_agregados.tabela("C2", EST), "tic_inova_c2",
                    "Serviços de telessaúde disponíveis", altura=360)
    except tic_agregados.TicIndisponivel:
        pass


def _barreiras_tic() -> None:
    """(f) Por que não usam IA."""
    st.markdown("#### O que trava a adoção")
    _responde_tic("Eixo 3 · P 3.4",
                  "que barreiras os serviços encontram para inovar")
    try:
        motivos = tic_agregados.resposta_unica("D8", EST, "Sim")
    except tic_agregados.TicIndisponivel:
        st.info("Sem a tabela D8 nesta publicação.")
        return
    _barras_tic(motivos, "tic_barreiras",
                "Motivos para não usar IA, entre quem não usa", altura=420)
    st.caption(_nota_das_barreiras(motivos))


def _rodape_tic() -> None:
    with st.expander("Fonte, amostra e método (TIC Saúde)"):
        st.markdown(
            "**Fonte.** Cetic.br | NIC.br, Pesquisa TIC Saúde — tabelas de "
            "proporção e de margem de erro, licença **CC BY 4.0**. Edição "
            "2024 (enfermeiros) e 2025 (estabelecimentos), baixadas em "
            "28/12/2026.\n\n"
            "**É pesquisa por amostra.** Todo número desta aba é uma "
            "proporção estimada, nunca uma contagem. Por isso **nada daqui "
            "se soma nem se compara** com CNES, COFEN ou RAIS, que contam "
            "registros — e por isso as tabelas de “total” do pacote do "
            "Cetic, que projetam população a partir da amostra, não são "
            "sequer lidas pelo conversor.\n\n"
            "**A margem de erro é parte do número.** Ela aparece desenhada "
            "na barra, escrita no rótulo e repetida no hover. Acima de 10 "
            "pontos a barra sai em cinza-claro: a estimativa não sustenta "
            "ordenar nem comparar. Duas barras cujas margens se sobrepõem "
            "podem estar na ordem inversa na população.\n\n"
            "**Recortes.** Só TOTAL, esfera administrativa e tipo de "
            "estabelecimento. Região, faixa etária, localização e UBS "
            "existem nos CSV e ficam de fora: a amostra por célula é "
            "pequena e as margens passam de 15 pontos.\n\n"
            "**O hífen do Cetic é não resposta ao item** — está no "
            "relatório metodológico. Não é “não se aplica”: essa é opção "
            "de resposta, com coluna própria. No CSV vira célula vazia, e "
            "a barra não é desenhada.\n\n"
            "**Só enfermeiros.** A TIC Saúde entrevista médicos e "
            "enfermeiros; o painel usa os enfermeiros. **Não há técnico "
            "nem auxiliar de enfermagem** nesta base — justamente as duas "
            "categorias que somam a maioria da força de trabalho em todas "
            "as outras abas.\n\n"
            "**2024 e 2025 não formam série.** A edição 2024 é a última "
            "com profissionais; a 2025 pesquisou **apenas "
            "estabelecimentos**. São populações diferentes respondendo "
            "questionários diferentes: o bloco de inovações fala de "
            "gestores, não dos enfermeiros das barras acima.\n\n"
            "**O que esta base NÃO responde.** Os canais de comunicação "
            "entre profissionais e serviços (Eixo 4 · O.6) não estão "
            "cobertos pelas tabelas publicadas; e nada aqui descreve "
            "técnicos e auxiliares. As tabelas F1G e F4 existem e foram "
            "deixadas de fora: margens de 15 a 22 pontos."
        )


def aba_tecnologia_na_enfermagem() -> None:
    st.subheader("Tecnologia na enfermagem (TIC Saúde)")
    st.markdown(
        "A **TIC Saúde (Cetic.br)** é uma pesquisa **por amostra**. Os "
        "resultados são percentuais com **margem de erro**. Ela entrevista "
        "só **enfermeiros** (sem técnicos e auxiliares); a edição **2024** "
        "é a última com profissionais, a **2025** traz só os "
        "estabelecimentos."
    )
    st.caption(TIC_FONTE)
    _acesso_tic()
    st.divider()
    _pratica_tic()
    st.divider()
    _habilidades_tic()
    st.divider()
    _avaliacao_tic()
    st.divider()
    _inovacoes_tic()
    st.divider()
    _barreiras_tic()
    st.divider()
    _rodape_tic()


# ======================================================================
# Aba "Segurança do paciente (Anvisa)"
#
# Uma pergunta só, do Canvas de Dados: quais ferramentas de monitoramento,
# vigilância e controle da qualidade do cuidado existem. O NSP é uma delas,
# e esta aba mede quantos serviços têm NSP CADASTRADO — nunca se ele
# funciona.
#
# Nenhum número fica fixo aqui: tudo sai do anvisa_agregados, que lê os CSV.
# ======================================================================

RESPONDE_ANVISA = (
    "Eixo 3 · P 4.2 — quais ferramentas de monitoramento, vigilância e "
    "controle da qualidade do cuidado existem"
)

LEGENDA_ANVISA = (
    "Cadastro na Anvisa, não funcionamento do núcleo: o registro diz que o "
    "serviço declarou ter NSP, não que ele opere."
)

NOTA_UF_ANVISA = (
    "Contagem, sem taxa: SP e MG lideram também por terem mais serviços."
)

# A redação anterior dizia que "o técnico fica abaixo", lado a lado com a
# barra MAIS ALTA do gráfico — o técnico é a categoria com maior cobertura.
# Era verdade no sentido pretendido (abaixo do que seria só no hospital) e
# ilegível no gráfico.
NOTA_TECNICO_ANVISA = (
    "Mesmo sendo a categoria com maior cobertura, o técnico é puxado para "
    "baixo pelo técnico da Saúde da Família, que atende sobretudo em UBS, "
    "e UBS raramente tem NSP."
)


def _responde_anvisa() -> None:
    st.caption(f"Responde: {RESPONDE_ANVISA}")


def _cartoes_anvisa() -> None:
    """Os três cartões do topo, todos lidos dos CSV."""
    numeros = anvisa_agregados.totais()
    colunas = st.columns(3)
    with colunas[0]:
        st.metric("Estabelecimentos com NSP",
                  numero(numeros["estabelecimentos"]))
        st.caption("Códigos CNES distintos na base da Anvisa")
    with colunas[1]:
        st.metric("Cadastros", numero(numeros["cadastros"]))
        st.caption("Linhas do arquivo: um CNES pode ter mais de um cadastro")
    with colunas[2]:
        st.metric("Da enfermagem em serviço com NSP",
                  pct_br(anvisa_agregados.cobertura_geral()))
        st.caption("Vínculos do CNES, as três categorias juntas")
    st.caption(LEGENDA_ANVISA)


def _nsp_por_grupo() -> None:
    """(a) Estabelecimentos com NSP por grupo, cadastros no hover."""
    st.markdown("#### Onde estão os núcleos cadastrados")
    _responde_anvisa()
    tabela = anvisa_agregados.por_grupo()
    # Cor padrão, não a paleta por categoria: aquela pintava os grupos de
    # cinza-escuro, e cinza no painel quer dizer sem informação.
    fig = px.bar(tabela, x="grupo", y="estabelecimentos",
                 labels={"grupo": "", "estabelecimentos": "estabelecimentos"},
                 color_discrete_sequence=[CORES[0]],
                 custom_data=["cadastros"])
    fig.update_traces(
        hovertemplate="%{x}<br>%{y:,} estabelecimentos"
                      "<br>%{customdata[0]:,} cadastros<extra></extra>",
        showlegend=False)
    mostra_grafico(fig, key="anvisa_grupo")
    st.caption(
        "Gestão e vigilância (secretaria, prefeitura, Visa) não é "
        "estabelecimento de atendimento: tem cadastro, não tem leito.")


def _nsp_por_uf() -> None:
    """(b) Barras horizontais por UF, só contagem."""
    st.markdown("#### Estabelecimentos com NSP por UF")
    _responde_anvisa()
    tabela = anvisa_agregados.por_uf().sort_values("estabelecimentos")
    # "Não informada" não é UF: vai para o fim e em cinza, como a raça/cor
    # do SINAN. Ordenada junto com os estados, ela apareceria no meio do
    # ranking como se fosse um.
    sem_uf = tabela["uf"].map(anvisa_agregados.e_uf_sem_informacao)
    tabela = pd.concat([tabela[sem_uf], tabela[~sem_uf]])
    cores = [CINZAS_SEM_INFORMACAO[0] if marca else CORES[0]
             for marca in tabela["uf"].map(
                 anvisa_agregados.e_uf_sem_informacao)]
    fig = px.bar(tabela, x="estabelecimentos", y="uf", orientation="h",
                 labels={"estabelecimentos": "estabelecimentos", "uf": ""},
                 custom_data=["cadastros"])
    fig.update_traces(
        marker_color=cores,
        hovertemplate="%{y}<br>%{x:,} estabelecimentos"
                      "<br>%{customdata[0]:,} cadastros<extra></extra>")
    mostra_grafico(fig, key="anvisa_uf", altura=max(ALTURA_GRAFICO, 620))
    st.caption(NOTA_UF_ANVISA)


def _cobertura_por_categoria() -> None:
    """(c) % dos vínculos em estabelecimento com NSP, por categoria."""
    st.markdown("#### Quanto da enfermagem trabalha em serviço com NSP")
    _responde_anvisa()
    tabela = anvisa_agregados.cobertura_do_brasil()
    fig = px.bar(tabela, x="categoria", y="pct",
                 labels={"categoria": "", "pct": "% dos vínculos"},
                 color="categoria",
                 color_discrete_map=mapa_de_cores_de_categoria(
                     tabela["categoria"]),
                 custom_data=["vinculos_em_estab_com_nsp", "vinculos_total"])
    fig.update_traces(
        hovertemplate="%{x}<br>%{y:.1f}% dos vínculos"
                      "<br>%{customdata[0]:,} de %{customdata[1]:,}"
                      "<extra></extra>",
        showlegend=False)
    fig.update_yaxes(rangemode="tozero")
    mostra_grafico(fig, key="anvisa_cobertura_categoria")
    st.caption(NOTA_TECNICO_ANVISA)


def _cobertura_por_uf() -> None:
    """(d) O mesmo indicador por UF, quando o cruzamento traz UF."""
    if not anvisa_agregados.tem_uf():
        return
    st.markdown("#### A mesma cobertura, por UF")
    _responde_anvisa()
    tabela = anvisa_agregados.cobertura_total_por_uf().sort_values("pct")
    fig = px.bar(tabela, x="pct", y="uf", orientation="h",
                 labels={"pct": "% dos vínculos", "uf": ""},
                 custom_data=["vinculos_em_estab_com_nsp", "vinculos_total"])
    fig.update_traces(
        hovertemplate="%{y}<br>%{x:.1f}% dos vínculos"
                      "<br>%{customdata[0]:,} de %{customdata[1]:,}"
                      "<extra></extra>")
    brasil = anvisa_agregados.cobertura_geral()
    fig.add_vline(x=brasil, line_dash="dash", line_color="#8E3E52",
                  annotation_text=f"Brasil {pct_br(brasil)}",
                  annotation_position="top")
    mostra_grafico(fig, key="anvisa_cobertura_uf",
                   altura=max(ALTURA_GRAFICO, 620))
    st.caption(
        "As três categorias juntas. O denominador é o vínculo de enfermagem "
        "do próprio CNES naquela UF. A linha tracejada é o Brasil, "
        "calculado do CSV.")


def _rodape_anvisa() -> None:
    with st.expander("Fonte, período e método (Anvisa)"):
        st.markdown(
            "**Fonte.** Cadastro de Núcleos de Segurança do Paciente, "
            "Agência Nacional de Vigilância Sanitária (Anvisa), arquivo "
            "`TA_NUCLEO_SEGURANCA.csv` dos dados abertos. Download em "
            "**23/12/2026**, com 11.417 linhas.\n\n"
            "**Cadastros × estabelecimentos.** São duas contagens "
            "diferentes e aparecem sempre juntas: *cadastro* é linha do "
            "arquivo, *estabelecimento* é código CNES distinto. Um mesmo "
            "CNES aparece em mais de uma linha quando o cadastro foi feito "
            "por CNPJs diferentes. Somar cadastros como se fossem "
            "estabelecimentos superestima.\n\n"
            "**Duas classificações da Anvisa.** `CATEGORIA` e "
            "`TP_CLASSIFICACAO` são campos distintos do próprio arquivo, "
            "com recortes diferentes, e **não batem**: "
            "`TP_CLASSIFICACAO` = \u201cHospital\u201d dá 7.766 cadastros, "
            "enquanto a `CATEGORIA` agrupada em hospitais dá 5.655. Os "
            "gráficos usam a `CATEGORIA` agrupada, que é a que separa "
            "serviço de saúde de órgão de gestão; o `TP_CLASSIFICACAO` fica "
            "como tabela de apoio. Os dois números nunca devem ser "
            "apresentados como se medissem a mesma coisa.\n\n"
            "**Quem ficou de fora do cruzamento.** 2.255 estabelecimentos "
            "com NSP não aparecem no recorte de enfermagem do CNES, dos "
            "quais **530 hospitais**. Investigados em 24/12: ou existem no "
            "CNES sem nenhum vínculo de enfermagem declarado, ou não "
            "existem na competência. É **falha de preenchimento do CNES, "
            "não do cruzamento** — e o percentual desta aba está correto em "
            "relação ao que o CNES declara.\n\n"
            "**Denominador.** Sempre vínculo de enfermagem do próprio CNES. "
            "Nada da Anvisa é somado ao numerador: ela só marca o "
            "estabelecimento como tendo núcleo cadastrado.\n\n"
            "**Por que não há série por ano.** O campo `DT_CADASTRO_PJ` é a "
            "data do cadastro da empresa na Anvisa, não a da criação do "
            "núcleo: há cadastro de 2001, doze anos antes de a RDC 36/2013 "
            "tornar o NSP obrigatório. Uma série por ano seria lida como "
            "criação de núcleos."
        )


def aba_seguranca_do_paciente() -> None:
    st.subheader("Segurança do paciente (Anvisa)")
    st.markdown(
        "O **Núcleo de Segurança do Paciente (NSP)** é obrigatório nos "
        "serviços de saúde desde a **RDC 36/2013**. Aqui está quantos "
        "serviços têm NSP **cadastrado** na Anvisa e quanto da enfermagem "
        "trabalha neles. Cadastro não garante que o núcleo funcione."
    )
    _cartoes_anvisa()
    st.divider()
    _nsp_por_grupo()
    st.divider()
    _nsp_por_uf()
    st.divider()
    _cobertura_por_categoria()
    st.divider()
    _cobertura_por_uf()
    st.divider()
    _rodape_anvisa()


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
    # As abas opcionais só existem se os dados delas estiverem publicados, e
    # cada uma guarda o seu índice: usar abas[-1] quebra quando uma nova aba
    # entra depois da última.
    datas_cofen = cofen.datas_disponiveis()
    indice_cofen = None
    if datas_cofen:
        indice_cofen = len(rotulos)
        rotulos.append("🩺 CNPJ × COFEN")
    competencias_cnes = cnes_publicacao.competencias_publicadas()
    indice_cnes = None
    if competencias_cnes:
        indice_cnes = len(rotulos)
        rotulos.append("🔗 Vínculos (CNES)")
    anos_rais = rais_agregados.anos_publicados()
    indice_rais = None
    if anos_rais:
        indice_rais = len(rotulos)
        rotulos.append("📋 Vínculos formais (RAIS)")
    tem_sinan = sinan_agregados.existe()
    indice_sinan = None
    if tem_sinan:
        indice_sinan = len(rotulos)
        rotulos.append("🩹 Saúde do trabalhador (SINAN)")
    tem_tic = tic_agregados.existe()
    indice_tic = None
    if tem_tic:
        indice_tic = len(rotulos)
        rotulos.append("💻 Tecnologia na enfermagem (TIC Saúde)")
    tem_anvisa = anvisa_agregados.existe()
    indice_anvisa = None
    if tem_anvisa:
        indice_anvisa = len(rotulos)
        rotulos.append("🛡️ Segurança do paciente (Anvisa)")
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
    if indice_cofen is not None:
        with abas[indice_cofen]:
            data_cofen = (
                st.selectbox("Coleta do COFEN", datas_cofen,
                             key="cruzamento_data_cofen")
                if len(datas_cofen) > 1 else datas_cofen[0]
            )
            aba_cruzamento(filtrado, competencia, data_cofen)
    if indice_cnes is not None:
        with abas[indice_cnes]:
            competencia_cnes = (
                st.selectbox("Competência do CNES", competencias_cnes,
                             key="cnes_competencia")
                if len(competencias_cnes) > 1 else competencias_cnes[0]
            )
            aba_vinculos_cnes(competencia_cnes)
    if indice_rais is not None:
        with abas[indice_rais]:
            ano_rais = (
                st.selectbox("Ano da RAIS", anos_rais, key="rais_ano")
                if len(anos_rais) > 1 else anos_rais[0]
            )
            aba_vinculos_rais(ano_rais)
    if indice_sinan is not None:
        with abas[indice_sinan]:
            try:
                aba_saude_do_trabalhador()
            except sinan_agregados.SinanIndisponivel as erro:
                # Cobre arquivo que sumiu entre o `existe()` e a leitura, e
                # esquema inesperado. A aba avisa; o resto do app segue.
                st.warning(
                    "Não consegui ler os agregados do SINAN em "
                    f"`publicado/sinan/`: {erro}. As outras abas continuam "
                    "funcionando.", icon="⚠️")
    if indice_tic is not None:
        with abas[indice_tic]:
            try:
                aba_tecnologia_na_enfermagem()
            except tic_agregados.TicIndisponivel as erro:
                # Arquivo que sumiu entre o existe() e a leitura, esquema
                # inesperado, ou tabela que a edição não tem.
                st.warning(
                    "Não consegui ler os agregados da TIC Saúde em "
                    f"`publicado/tic_saude/`: {erro}. As outras abas "
                    "continuam funcionando.", icon="⚠️")
    if indice_anvisa is not None:
        with abas[indice_anvisa]:
            try:
                aba_seguranca_do_paciente()
            except anvisa_agregados.AnvisaIndisponivel as erro:
                # Mesmo motivo do SINAN: arquivo que sumiu entre o
                # `existe()` e a leitura, esquema inesperado ou coluna que
                # não podia ter sido publicada.
                st.warning(
                    "Não consegui ler os agregados da Anvisa em "
                    f"`publicado/anvisa_nsp/`: {erro}. As outras abas "
                    "continuam funcionando.", icon="⚠️")


main()
