"""
Leitura dos dados do COFEN e casamento dos municípios com a base de CNPJ.

Estrutura real dos arquivos coletados do painel público do COFEN
----------------------------------------------------------------
coren_brasil_<data>.json
    {"fonte", "cobertura_nacional", "coletado_em_utc",
     "estados": {"<UF>": {
        "uf", "fonte", "consultado_em", "data_referencia",
        "quantidade_municipios",
        "totalizadores": {total_profissionais, enfermeiros, tecnicos, outros,
                          nao_localizados, auxiliares, demais_categorias,
                          detalhamento_categorias:[{categoria, quantidade}]},
        "municipios": [{municipio, total_profissionais, enfermeiros,
                        tecnicos, outros, uf}],
        "indicadores": {categorias, sexo, faixa_etaria, estado_civil,
                        estrangeiros, profissionais_por_10_mil}}}}

coren_brasil_nacional_<data>.json
    igual, mas com a chave "brasil" e uma única entrada.

Três coisas que os arquivos revelam e que mudam como eles devem ser usados:

1. O total nacional NÃO é a soma das UFs. Conferido nos arquivos de
   2026-12-08: as 27 UFs somam 2.597.952 e o nacional é 2.670.650 — a
   diferença de 72.698 é exatamente o `nao_localizados` nacional, que não
   aparece em nenhuma UF. Então todo número nacional sai do arquivo
   nacional, nunca de soma.

2. No arquivo nacional, cada município vem com `uf: "BR"`, sem a UF de
   verdade, e a lista tem 5.297 nomes contra 5.570 somando as UFs — nomes
   iguais em estados diferentes ("SÃO DOMINGOS" existe em 5 UFs) foram
   fundidos. Por isso o nível de município sai sempre do arquivo por UF.

3. A soma das categorias é MAIOR que o total: nacionalmente
   713.913 + 1.750.165 + 471.131 = 2.935.209 contra 2.670.650 de total.
   Um profissional pode ter mais de uma inscrição (quem era técnico e se
   formou enfermeiro, por exemplo). Categorias não se somam nem se tratam
   como partes de um todo.

O município traz apenas total_profissionais, enfermeiros, tecnicos e outros.
`auxiliares` só existe no nível de UF e do país.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import pandas as pd

# --------------------------------------------------------------------------
# Normalização de nome de município
# --------------------------------------------------------------------------

_SO_LETRAS_E_ESPACO = re.compile(r"[^A-Z0-9 ]")
_ESPACOS = re.compile(r"\s+")


def normaliza_nome_municipio(nome) -> str:
    """Nome comparável entre COFEN e Receita.

    Maiúsculas, sem acento, sem pontuação (ponto, apóstrofo, hífen, barra),
    espaços colapsados. "Olho-d'Água do Borges" e "OLHO D AGUA DO BORGES"
    chegam ao mesmo resultado.
    """
    if nome is None or nome != nome:
        return ""
    texto = str(nome).strip().upper()
    # decompõe e joga fora os acentos
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    # o hífen vira espaço, para "BIRITIBA-MIRIM" virar "BIRITIBA MIRIM";
    # o apóstrofo é REMOVIDO, porque a Receita escreve "SANT'ANA DO
    # LIVRAMENTO" como "SANTANA DO LIVRAMENTO" — virar espaço daria
    # "SANT ANA" e o município não casaria.
    texto = texto.replace("-", " ")
    texto = texto.replace("'", "").replace("\u2019", "").replace("`", "")
    texto = _SO_LETRAS_E_ESPACO.sub(" ", texto)
    return _ESPACOS.sub(" ", texto).strip()


# --------------------------------------------------------------------------
# Apelidos: divergências de grafia que a normalização não resolve
# --------------------------------------------------------------------------
# Chave: (UF, nome normalizado como o COFEN escreve)
# Valor: nome normalizado como a Receita escreve.
#
# Preenchido a partir do relatório de casamento sobre os dados reais, não de
# memória. Acrescente aqui o que o relatório apontar.

APELIDOS_MUNICIPIO: dict[tuple[str, str], str] = {
    # Grafia divergente (ç/ss, s/z, i/y)
    ("RN", "ACU"): "ASSU",
    ("PA", "SANTA IZABEL DO PARA"): "SANTA ISABEL DO PARA",
    ("RJ", "PARATY"): "PARATI",
    ("MG", "BRAZOPOLIS"): "BRASOPOLIS",
    ("SE", "GRACHO CARDOSO"): "GRACCHO CARDOSO",
    ("SC", "BALNEARIO PICARRAS"): "BALNEARIO DE PICARRAS",
    # Preposição diferente
    ("PA", "ELDORADO DO CARAJAS"): "ELDORADO DOS CARAJAS",
    ("BA", "MUQUEM DO SAO FRANCISCO"): "MUQUEM DE SAO FRANCISCO",
    # Nome oficial trocado em um dos cadastros
    ("RN", "JANUARIO CICCO"): "BOA SAUDE",
    ("TO", "SAO VALERIO"): "SAO VALERIO DA NATIVIDADE",

    # --- Grafia do CNES, que difere do COFEN e da Receita -------------
    # Conferidos um a um contra o br_municip_completo.cnv real: as 10
    # grafias de origem existem no CNES e nenhum destino colidia com
    # município já presente na mesma UF.
    # g/j, s/z, o/u, th/t
    ("CE", "ITAPAGE"): "ITAPAJE",
    ("MT", "POXOREO"): "POXOREU",
    ("SP", "SAO LUIS DO PARAITINGA"): "SAO LUIZ DO PARAITINGA",
    ("MG", "SAO THOME DAS LETRAS"): "SAO TOME DAS LETRAS",
    ("SP", "FLORINIA"): "FLORINEA",
    ("MG", "DONA EUSEBIA"): "DONA EUZEBIA",
    # Preposição diferente
    ("PE", "BELEM DE SAO FRANCISCO"): "BELEM DO SAO FRANCISCO",
    ("SE", "AMPARO DE SAO FRANCISCO"): "AMPARO DO SAO FRANCISCO",
    # Município renomeado: o CNES guarda o nome antigo
    ("RN", "AUGUSTO SEVERO"): "CAMPO GRANDE",
    ("TO", "FORTALEZA DO TABOCAO"): "TABOCAO",
}

# Municípios que existem na Receita e não no painel do COFEN por serem
# recentes — não é divergência de grafia, e não há par a procurar.
SEM_PAR_NO_COFEN = {
    ("MT", "BOA ESPERANCA DO NORTE"),
}


def aplica_apelido(uf: str, nome_normalizado: str) -> str:
    return APELIDOS_MUNICIPIO.get((uf, nome_normalizado), nome_normalizado)


def chave_municipio(uf, nome) -> tuple[str, str]:
    """(UF, nome normalizado e já com apelido aplicado)."""
    sigla = "" if uf is None or uf != uf else str(uf).strip().upper()
    return sigla, aplica_apelido(sigla, normaliza_nome_municipio(nome))


# --------------------------------------------------------------------------
# Leitura
# --------------------------------------------------------------------------

COLUNAS_TOTALIZADORES = [
    "total_profissionais", "enfermeiros", "tecnicos", "outros",
    "nao_localizados", "auxiliares", "demais_categorias",
]


def _carrega_json(caminho) -> dict:
    with Path(caminho).open(encoding="utf-8") as fh:
        return json.load(fh)


def le_estados(caminho) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Devolve (profissionais por UF, profissionais por município)."""
    bruto = _carrega_json(caminho)
    estados = bruto.get("estados") or {}

    linhas_uf = []
    linhas_mun = []
    for sigla, dados in estados.items():
        totais = dados.get("totalizadores") or {}
        indicadores = dados.get("indicadores") or {}
        por_10_mil = (indicadores.get("profissionais_por_10_mil") or {}).get("valor")
        linhas_uf.append({
            "uf": sigla,
            **{coluna: int(totais.get(coluna) or 0) for coluna in COLUNAS_TOTALIZADORES},
            "quantidade_municipios": int(dados.get("quantidade_municipios") or 0),
            "profissionais_por_10_mil": por_10_mil,
            "consultado_em": dados.get("consultado_em"),
        })
        for municipio in dados.get("municipios") or []:
            nome = municipio.get("municipio")
            _sigla, normalizado = chave_municipio(sigla, nome)
            linhas_mun.append({
                "uf": sigla,
                "municipio_cofen": nome,
                "municipio_normalizado": normalizado,
                "total_profissionais": int(municipio.get("total_profissionais") or 0),
                "enfermeiros": int(municipio.get("enfermeiros") or 0),
                "tecnicos": int(municipio.get("tecnicos") or 0),
                "outros": int(municipio.get("outros") or 0),
            })

    df_uf = pd.DataFrame(linhas_uf).sort_values("uf").reset_index(drop=True)
    df_mun = pd.DataFrame(linhas_mun).sort_values(
        ["uf", "municipio_cofen"]).reset_index(drop=True)
    return df_uf, df_mun


def le_nacional(caminho) -> dict:
    """Totais do Brasil, direto do arquivo nacional (nunca por soma de UFs)."""
    bruto = _carrega_json(caminho)
    brasil = bruto.get("brasil") or {}
    totais = brasil.get("totalizadores") or {}
    indicadores = brasil.get("indicadores") or {}
    estrangeiros = indicadores.get("estrangeiros") or {}
    return {
        "fonte": bruto.get("fonte"),
        "coletado_em_utc": bruto.get("coletado_em_utc"),
        "consultado_em": brasil.get("consultado_em"),
        "totalizadores": {
            coluna: int(totais.get(coluna) or 0) for coluna in COLUNAS_TOTALIZADORES
        },
        "detalhamento_categorias": totais.get("detalhamento_categorias") or [],
        "profissionais_por_10_mil": (
            indicadores.get("profissionais_por_10_mil") or {}
        ).get("valor"),
        "estrangeiros_total": int(estrangeiros.get("total_profissionais") or 0),
        "quantidade_municipios": int(brasil.get("quantidade_municipios") or 0),
        "observacao_categorias": (
            "A soma das categorias é maior que o total de profissionais porque "
            "um profissional pode ter mais de uma inscrição. Não somar "
            "categorias nem tratá-las como partes de um todo."
        ),
    }


def soma_das_ufs(df_uf: pd.DataFrame) -> int:
    return int(df_uf["total_profissionais"].sum())


# --------------------------------------------------------------------------
# Casamento com a base de CNPJ
# --------------------------------------------------------------------------


def chaves_da_receita(df: pd.DataFrame) -> pd.DataFrame:
    """(uf, nome normalizado) e nº de estabelecimentos do lado da Receita.

    Espera um DataFrame com `uf` e `municipio_descricao`.
    """
    base = df[["uf", "municipio_descricao"]].copy()
    base["municipio_normalizado"] = [
        chave_municipio(uf, nome)[1]
        for uf, nome in zip(base["uf"], base["municipio_descricao"])
    ]
    base["uf"] = base["uf"].astype("object").fillna("").astype(str).str.strip().str.upper()
    base = base[base["municipio_normalizado"] != ""]
    agrupado = (
        base.groupby(["uf", "municipio_normalizado"], as_index=False)
        .agg(municipio_receita=("municipio_descricao", "first"),
             estabelecimentos=("municipio_descricao", "size"))
    )
    return agrupado


def casa_municipios(df_mun_cofen: pd.DataFrame,
                    df_receita: pd.DataFrame) -> pd.DataFrame:
    """Junta os dois lados por (uf, municipio_normalizado), outer join."""
    return df_mun_cofen.merge(
        df_receita, on=["uf", "municipio_normalizado"], how="outer", indicator=True
    )


def relatorio_casamento(df_mun_cofen: pd.DataFrame,
                        df_receita: pd.DataFrame) -> dict:
    """Mede o casamento e lista o que ficou de fora, dos dois lados.

    Os dois lados não ficam de fora pelo mesmo motivo, e misturá-los engana:

    - **só no COFEN**: na imensa maioria, município que tem profissional
      inscrito e nenhum CNPJ com CNAE 8650-0/01. É um fato do país, não um
      erro de casamento, e é o que limita o % de profissionais casados.
    - **só na Receita**: aí sim é divergência de grafia (ou município novo
      que o painel do COFEN ainda não tem). É esta lista que mede a
      qualidade do casamento, e é ela que precisa ficar vazia.
    """
    juntado = casa_municipios(df_mun_cofen, df_receita)

    so_cofen = juntado[juntado["_merge"] == "left_only"]
    so_receita = juntado[juntado["_merge"] == "right_only"]
    casados = juntado[juntado["_merge"] == "both"]

    total_mun_cofen = len(df_mun_cofen)
    total_prof = int(df_mun_cofen["total_profissionais"].sum())
    prof_casados = int(casados["total_profissionais"].fillna(0).sum())

    total_mun_receita = len(df_receita)
    total_estab = int(df_receita["estabelecimentos"].sum())
    estab_casados = int(casados["estabelecimentos"].fillna(0).sum())

    tabela_so_receita = (
        so_receita[["uf", "municipio_receita", "municipio_normalizado",
                    "estabelecimentos"]]
        .sort_values("estabelecimentos", ascending=False)
        .reset_index(drop=True)
    )
    # tira os que já se sabe não ter par (município novo demais para o painel)
    conhecidos = [
        (uf, nome) in SEM_PAR_NO_COFEN
        for uf, nome in zip(tabela_so_receita["uf"],
                            tabela_so_receita["municipio_normalizado"])
    ]
    tabela_falhas = tabela_so_receita[[not c for c in conhecidos]].reset_index(drop=True)

    return {
        "municipios_cofen": total_mun_cofen,
        "municipios_receita": total_mun_receita,
        "municipios_casados": len(casados),
        "pct_municipios_cofen_casados": _pct(len(casados), total_mun_cofen),
        "pct_municipios_receita_casados": _pct(len(casados), total_mun_receita),
        "profissionais_total": total_prof,
        "profissionais_casados": prof_casados,
        "pct_profissionais_casados": _pct(prof_casados, total_prof),
        "estabelecimentos_total": total_estab,
        "estabelecimentos_casados": estab_casados,
        "pct_estabelecimentos_casados": _pct(estab_casados, total_estab),
        # o que explica o % de profissionais não chegar a 100
        "municipios_sem_estabelecimento": len(so_cofen),
        "profissionais_sem_estabelecimento": int(
            so_cofen["total_profissionais"].fillna(0).sum()),
        # o que realmente mede a qualidade do casamento
        "falhas_de_grafia": len(tabela_falhas),
        "sem_par_conhecido": len(tabela_so_receita) - len(tabela_falhas),
        "so_no_cofen": (
            so_cofen[["uf", "municipio_cofen", "municipio_normalizado",
                      "total_profissionais"]]
            .sort_values("total_profissionais", ascending=False)
            .reset_index(drop=True)
        ),
        "so_na_receita": tabela_so_receita,
        "falhas": tabela_falhas,
    }


def _pct(parte: int, total: int) -> float:
    return round(parte / total * 100, 2) if total else 0.0


def formata_relatorio(relatorio: dict, meta_pct: float = 99.0,
                      limite_listas: int = 40) -> str:
    """Relatório legível, para o log do pipeline."""
    r = relatorio
    linhas = ["", "=" * 78, "CASAMENTO DE MUNICÍPIOS — COFEN × CNPJ", "=" * 78]
    linhas.append(f"  municípios no COFEN       {r['municipios_cofen']:>9,}"
                  "   (todos os do país)")
    linhas.append(f"  municípios na Receita     {r['municipios_receita']:>9,}"
                  "   (só os que têm estabelecimento de enfermagem)")
    linhas.append(f"  casados                   {r['municipios_casados']:>9,}")
    linhas.append("")
    linhas.append("QUALIDADE DO CASAMENTO (é isto que tem de fechar)")
    linhas.append(f"  municípios da Receita casados          "
                  f"{r['pct_municipios_receita_casados']:>7}%")
    linhas.append(f"  estabelecimentos casados              "
                  f"{r['pct_estabelecimentos_casados']:>7}%"
                  f"   ({r['estabelecimentos_casados']:,} de "
                  f"{r['estabelecimentos_total']:,})")
    linhas.append(f"  divergências de grafia sem resolver   "
                  f"{r['falhas_de_grafia']:>8}")
    if r["sem_par_conhecido"]:
        linhas.append(f"  sem par no COFEN, já conhecidos       "
                      f"{r['sem_par_conhecido']:>8}"
                      "   (município novo; ver SEM_PAR_NO_COFEN)")
    linhas.append("")
    linhas.append("COBERTURA DOS PROFISSIONAIS (limitada pela realidade, não pela grafia)")
    linhas.append(f"  profissionais casados                 "
                  f"{r['pct_profissionais_casados']:>7}%"
                  f"   ({r['profissionais_casados']:,} de "
                  f"{r['profissionais_total']:,})")
    linhas.append(f"  em municípios SEM estabelecimento de enfermagem: "
                  f"{r['profissionais_sem_estabelecimento']:,} profissionais "
                  f"em {r['municipios_sem_estabelecimento']:,} municípios")
    linhas.append("    Esses municípios têm profissional inscrito e nenhum CNPJ")
    linhas.append("    com CNAE 8650-0/01. Não há o que casar: é um achado, não")
    linhas.append("    um defeito do cruzamento.")
    linhas.append("")
    if r["falhas_de_grafia"] == 0:
        linhas.append("  >>> nenhuma divergência de grafia pendente")
    else:
        linhas.append(f"  >>> {r['falhas_de_grafia']} divergência(s) a resolver "
                      "(acrescente em APELIDOS_MUNICIPIO):")
        for _i, linha in r["falhas"].head(limite_listas).iterrows():
            linhas.append(f"      {linha['uf']}  "
                          f"{str(linha['municipio_receita']):<34}"
                          f" {int(linha['estabelecimentos']):>7,} estab.")
    if r["pct_profissionais_casados"] < meta_pct:
        linhas.append("")
        linhas.append(f"  (a meta de {meta_pct}% dos profissionais não é "
                      "alcançável enquanto houver município sem")
        linhas.append("   estabelecimento de enfermagem; use as duas primeiras "
                      "linhas do bloco de qualidade)")

    linhas.append("")
    linhas.append("Maiores municípios só no COFEN (sem estabelecimento na Receita): "
                  f"{len(r['so_no_cofen'])}")
    for _i, linha in r["so_no_cofen"].head(limite_listas).iterrows():
        linhas.append(f"  {linha['uf']}  {str(linha['municipio_cofen']):<34}"
                      f" {int(linha['total_profissionais']):>7,} prof.")
    if len(r["so_no_cofen"]) > limite_listas:
        linhas.append(f"  ... e {len(r['so_no_cofen']) - limite_listas} outros")

    linhas.append("=" * 78)
    return "\n".join(linhas)


# --------------------------------------------------------------------------
# Publicação (vai para publicado/, pode ir ao GitHub: tudo agregado)
# --------------------------------------------------------------------------
# Os dados do COFEN são contagens por município/UF/país. Não há pessoa
# física em nenhum dos arquivos, então não existe aqui a separação entre
# "completo" e "publicável" que a base de CNPJ exige.

PREFIXO_PASTA_COFEN = "cofen_"


def pasta_publicacao_cofen(data: str, raiz=None) -> Path:
    from cnpj_publicacao import PASTA_PUBLICADO

    return Path(raiz if raiz is not None else PASTA_PUBLICADO) / f"{PREFIXO_PASTA_COFEN}{data}"


def caminho_municipios(data: str, raiz=None) -> Path:
    return pasta_publicacao_cofen(data, raiz) / "profissionais_municipio.parquet"


def caminho_ufs(data: str, raiz=None) -> Path:
    return pasta_publicacao_cofen(data, raiz) / "profissionais_uf.parquet"


def caminho_nacional(data: str, raiz=None) -> Path:
    return pasta_publicacao_cofen(data, raiz) / "nacional.json"


def datas_disponiveis(raiz=None) -> list[str]:
    """Datas de coleta do COFEN que estão publicadas, mais recente primeiro."""
    from cnpj_publicacao import PASTA_PUBLICADO

    base = Path(raiz if raiz is not None else PASTA_PUBLICADO)
    if not base.is_dir():
        return []
    datas = [
        pasta.name[len(PREFIXO_PASTA_COFEN):]
        for pasta in base.iterdir()
        if pasta.is_dir() and pasta.name.startswith(PREFIXO_PASTA_COFEN)
    ]
    completas = [
        data for data in datas
        if caminho_municipios(data, raiz).exists()
        and caminho_ufs(data, raiz).exists()
        and caminho_nacional(data, raiz).exists()
    ]
    return sorted(completas, reverse=True)


def datas_com_ufs(raiz=None) -> list[str]:
    """Coletas cujo total por UF está publicado, mais recente primeiro.

    Diferente de `datas_disponiveis`, que exige a publicação completa
    (municípios + UFs + nacional). Quem só precisa do total por UF — a aba
    de vínculos do CNES, que compara inscritos com profissionais com vínculo
    — não deve ficar sem a comparação porque falta o arquivo de municípios,
    que ela nem lê.
    """
    from cnpj_publicacao import PASTA_PUBLICADO

    base = Path(raiz if raiz is not None else PASTA_PUBLICADO)
    if not base.is_dir():
        return []
    datas = [pasta.name[len(PREFIXO_PASTA_COFEN):] for pasta in base.iterdir()
             if pasta.is_dir() and pasta.name.startswith(PREFIXO_PASTA_COFEN)]
    return sorted((d for d in datas if caminho_ufs(d, raiz).exists()),
                  reverse=True)


def coleta_mais_recente_com_ufs(preferida: str | None = None,
                                raiz=None) -> str | None:
    """Qual coleta do COFEN usar, sem depender de nenhuma outra tela.

    `preferida` é respeitada quando existe; senão vale a mais recente. Fica
    aqui, e não no app, para poder ser testada sem subir o Streamlit.
    """
    datas = datas_com_ufs(raiz)
    if not datas:
        return None
    return preferida if preferida in datas else datas[0]


def le_ufs(data: str, raiz=None) -> pd.DataFrame:
    """Só o total por UF de uma coleta publicada."""
    return pd.read_parquet(caminho_ufs(data, raiz))


def escreve_publicacao_cofen(df_uf: pd.DataFrame, df_mun: pd.DataFrame,
                             nacional: dict, data: str,
                             raiz=None) -> dict[str, Path]:
    pasta = pasta_publicacao_cofen(data, raiz)
    pasta.mkdir(parents=True, exist_ok=True)

    destino_mun = caminho_municipios(data, raiz)
    destino_uf = caminho_ufs(data, raiz)
    destino_nac = caminho_nacional(data, raiz)

    df_mun.to_parquet(destino_mun, index=False)
    df_uf.to_parquet(destino_uf, index=False)

    conteudo = dict(nacional)
    conteudo["data_coleta"] = data
    conteudo["soma_das_ufs"] = soma_das_ufs(df_uf)
    conteudo["observacao_nacional"] = (
        "O total nacional não é a soma das UFs: a diferença são os "
        "profissionais sem UF identificada (nao_localizados). Use sempre "
        "este arquivo para número nacional."
    )
    with destino_nac.open("w", encoding="utf-8") as fh:
        json.dump(conteudo, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    return {"municipios": destino_mun, "ufs": destino_uf, "nacional": destino_nac}


def le_publicacao_cofen(data: str, raiz=None) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """(por UF, por município, nacional) a partir de publicado/."""
    df_uf = pd.read_parquet(caminho_ufs(data, raiz))
    df_mun = pd.read_parquet(caminho_municipios(data, raiz))
    with caminho_nacional(data, raiz).open(encoding="utf-8") as fh:
        nacional = json.load(fh)
    return df_uf, df_mun, nacional


# --------------------------------------------------------------------------
# Indicadores que cruzam as duas bases
# --------------------------------------------------------------------------


def por_mil(parte, profissionais) -> float | None:
    """Indicador "por 1.000 profissionais", tolerante a zero e nulo.

    Devolve None quando não há profissional no denominador: dividir por zero
    aqui produziria infinito e poluiria qualquer ranking.
    """
    if profissionais is None or profissionais != profissionais:
        return None
    if parte is None or parte != parte:
        return None
    denominador = float(profissionais)
    if denominador <= 0:
        return None
    return round(float(parte) / denominador * 1000, 2)
