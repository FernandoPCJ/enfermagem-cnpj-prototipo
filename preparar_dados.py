"""
preparar_dados.py — extrai os estabelecimentos de ENFERMAGEM (CNAE 8650-0/01)
da base pública de CNPJ da Receita Federal e grava um parquet único.

Uso:
    python preparar_dados.py --competencia 2026-08 --origem dados/brutos/2026-08

Os arquivos são lidos direto dos .zip, em pedaços, sem extrair nada em disco.
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
import time
import zipfile
from pathlib import Path

import pandas as pd

import cofen
from cnpj_publicacao import PASTA_PUBLICADO, escreve_publicacao
from cnpj_layout import (
    CNAE_ENFERMAGEM,
    COLUNAS_EMPRESAS,
    COLUNAS_ESTABELECIMENTOS,
    COLUNAS_SIMPLES,
    COLUNAS_TABELA_CODIGOS,
    DATAS_NULAS,
    DOMINIO_MATRIZ_FILIAL,
    DOMINIO_PORTE_EMPRESA,
    DOMINIO_SIM_NAO,
    DOMINIO_SITUACAO_CADASTRAL,
    ROTULO_SEM_REGISTRO_SIMPLES,
    VINCULO_PRINCIPAL,
    VINCULO_SECUNDARIO,
    classifica_vinculo_cnae,
    decodifica,
    monta_cnpj_completo,
    normaliza_codigo,
    regiao_da_uf,
)

log = logging.getLogger("preparar_dados")

CHUNKSIZE_PADRAO = 500_000

# Colunas de data no formato AAAAMMDD
COLUNAS_DATA = [
    "data_situacao_cadastral",
    "data_inicio_atividade",
    "data_situacao_especial",
    "data_opcao_simples",
    "data_exclusao_simples",
    "data_opcao_mei",
    "data_exclusao_mei",
]

# Tabelas de domínio: nome do zip -> (prefixo das colunas de saída)
TABELAS_CODIGOS = {
    "Cnaes": "cnae_fiscal_principal",
    "Municipios": "municipio",
    "Naturezas": "natureza_juridica",
    "Motivos": "motivo_situacao_cadastral",
    "Paises": "pais",
    "Qualificacoes": "qualificacao_responsavel",
}

# Números do painel original, para conferência da competência 2026-08
REFERENCIA = {
    "2026-08": {
        "total": 74_877,
        "situacao": {
            "ATIVA": 50_705,
            "BAIXADA": 18_464,
            "INAPTA": 4_935,
            "SUSPENSA": 737,
            "NULA": 36,
        },
        "matriz_filial": {"MATRIZ": 68_181, "FILIAL": 6_696},
        "vinculo": {VINCULO_PRINCIPAL: 30_518, VINCULO_SECUNDARIO: 44_359},
        "porte": {
            "MICRO EMPRESA": 45_603,
            "DEMAIS": 22_631,
            "EMPRESA DE PEQUENO PORTE": 6_643,
        },
        "empresas_distintas": 69_232,
    }
}


# --------------------------------------------------------------------------
# Leitura dos zips
# --------------------------------------------------------------------------


def membro_csv(zf: zipfile.ZipFile) -> str:
    """Nome do único arquivo de dados dentro do zip.

    Os arquivos da Receita não têm extensão .csv (ex.: K3241.K03200Y0.D60808.
    ESTABELE), então não é possível filtrar por extensão: pega-se o primeiro
    membro que não seja diretório.
    """
    membros = [i.filename for i in zf.infolist() if not i.is_dir()]
    if not membros:
        raise ValueError("zip sem arquivos")
    if len(membros) > 1:
        log.warning("zip com %d arquivos, usando o primeiro: %s", len(membros), membros[0])
    return membros[0]


def le_csv_do_zip(caminho: Path, nomes: list[str], usecols=None,
                  chunksize: int | None = CHUNKSIZE_PADRAO):
    """Gera pedaços (DataFrame) do CSV dentro do zip, tudo como texto.

    Formato dos arquivos da Receita: sem cabeçalho, separador ";", aspas '"',
    encoding latin-1. Campos vazios viram string vazia (não NaN), para que a
    comparação de códigos e de CNAE seja sempre sobre texto.
    """
    with zipfile.ZipFile(caminho) as zf:
        nome = membro_csv(zf)
        with zf.open(nome) as fh:
            leitor = pd.read_csv(
                fh,
                sep=";",
                quotechar='"',
                encoding="latin-1",
                header=None,
                names=nomes,
                usecols=usecols,
                dtype=str,
                keep_default_na=False,
                na_values=[],
                chunksize=chunksize,
                on_bad_lines="warn",
                engine="c",
            )
            if chunksize is None:
                yield leitor
            else:
                yield from leitor


def arquivos_do_grupo(origem: Path, prefixo: str) -> list[Path]:
    """Lista os zips de um grupo, em ordem numérica (Estabelecimentos0..9)."""
    achados = sorted(
        origem.glob(f"{prefixo}*.zip"),
        key=lambda p: int(m.group(1)) if (m := re.search(r"(\d+)\.zip$", p.name)) else -1,
    )
    return achados


# --------------------------------------------------------------------------
# Etapa 1 — estabelecimentos de enfermagem
# --------------------------------------------------------------------------


def filtra_enfermagem(chunk: pd.DataFrame, cnae: str = CNAE_ENFERMAGEM) -> pd.DataFrame:
    """Mantém só as linhas ligadas ao CNAE, marcando tipo_vinculo_cnae."""
    vinculo = [
        classifica_vinculo_cnae(p, s, cnae)
        for p, s in zip(chunk["cnae_fiscal_principal"], chunk["cnae_fiscal_secundaria"])
    ]
    serie = pd.Series(vinculo, index=chunk.index, dtype="object")
    filtrado = chunk.loc[serie.notna()].copy()
    filtrado["tipo_vinculo_cnae"] = serie.loc[serie.notna()]
    return filtrado


def carrega_estabelecimentos(origem: Path, chunksize: int) -> pd.DataFrame:
    partes: list[pd.DataFrame] = []
    arquivos = arquivos_do_grupo(origem, "Estabelecimentos")
    if not arquivos:
        raise FileNotFoundError(f"nenhum Estabelecimentos*.zip em {origem}")

    for arquivo in arquivos:
        inicio = time.perf_counter()
        linhas_lidas = 0
        linhas_mantidas = 0
        for chunk in le_csv_do_zip(arquivo, COLUNAS_ESTABELECIMENTOS, chunksize=chunksize):
            linhas_lidas += len(chunk)
            filtrado = filtra_enfermagem(chunk)
            linhas_mantidas += len(filtrado)
            if not filtrado.empty:
                partes.append(filtrado)
        log.info(
            "%s: %s linhas lidas, %s de enfermagem (%.1fs)",
            arquivo.name, f"{linhas_lidas:,}", f"{linhas_mantidas:,}",
            time.perf_counter() - inicio,
        )

    if not partes:
        return pd.DataFrame(columns=COLUNAS_ESTABELECIMENTOS + ["tipo_vinculo_cnae"])
    return pd.concat(partes, ignore_index=True)


# --------------------------------------------------------------------------
# Etapa 2 — Empresas e Simples, só dos cnpj_basico encontrados
# --------------------------------------------------------------------------


def carrega_por_cnpj_basico(origem: Path, prefixo: str, nomes: list[str],
                            cnpjs: set[str], chunksize: int) -> pd.DataFrame:
    partes: list[pd.DataFrame] = []
    arquivos = arquivos_do_grupo(origem, prefixo)
    if not arquivos:
        log.warning("nenhum %s*.zip em %s — seguindo sem essas colunas", prefixo, origem)
        return pd.DataFrame(columns=nomes)

    for arquivo in arquivos:
        inicio = time.perf_counter()
        mantidas = 0
        for chunk in le_csv_do_zip(arquivo, nomes, chunksize=chunksize):
            filtrado = chunk[chunk["cnpj_basico"].isin(cnpjs)]
            mantidas += len(filtrado)
            if not filtrado.empty:
                partes.append(filtrado.copy())
        log.info("%s: %s linhas relevantes (%.1fs)", arquivo.name,
                 f"{mantidas:,}", time.perf_counter() - inicio)

    if not partes:
        return pd.DataFrame(columns=nomes)
    juntado = pd.concat(partes, ignore_index=True)
    # Uma empresa pode aparecer uma única vez; se houver duplicata, fica a 1ª.
    return juntado.drop_duplicates(subset="cnpj_basico", keep="first")


# --------------------------------------------------------------------------
# Etapa 3 — tabelas de código
# --------------------------------------------------------------------------


def carrega_tabela_codigos(origem: Path, nome_zip: str) -> pd.DataFrame:
    caminho = origem / f"{nome_zip}.zip"
    if not caminho.exists():
        log.warning("%s não encontrado — descrições desse domínio ficarão vazias", caminho.name)
        return pd.DataFrame(columns=["codigo_norm", "descricao"])

    partes = list(le_csv_do_zip(caminho, COLUNAS_TABELA_CODIGOS, chunksize=None))
    tabela = partes[0] if partes else pd.DataFrame(columns=COLUNAS_TABELA_CODIGOS)
    tabela = tabela.copy()
    tabela["codigo_norm"] = tabela["codigo"].map(normaliza_codigo)
    tabela["descricao"] = tabela["descricao"].str.strip()
    tabela = tabela.drop_duplicates(subset="codigo_norm", keep="first")
    log.info("%s: %s códigos", caminho.name, f"{len(tabela):,}")
    return tabela[["codigo_norm", "descricao"]]


def aplica_descricoes(df: pd.DataFrame, origem: Path) -> pd.DataFrame:
    for nome_zip, coluna in TABELAS_CODIGOS.items():
        if coluna not in df.columns:
            continue
        tabela = carrega_tabela_codigos(origem, nome_zip)
        chave = df[coluna].map(normaliza_codigo)
        mapa = dict(zip(tabela["codigo_norm"], tabela["descricao"]))
        df[f"{coluna}_descricao"] = chave.map(mapa).fillna("")
    return df


# --------------------------------------------------------------------------
# Etapa 4 — colunas derivadas
# --------------------------------------------------------------------------


def para_data(serie: pd.Series) -> pd.Series:
    """AAAAMMDD -> datetime64, tratando os nulos da Receita."""
    texto = serie.fillna("").astype(str).str.strip()
    texto = texto.where(~texto.isin(DATAS_NULAS), other=pd.NA)
    return pd.to_datetime(texto, format="%Y%m%d", errors="coerce")


def para_numero(serie: pd.Series) -> pd.Series:
    """Capital social com vírgula decimal ("1000,00") -> float."""
    texto = serie.fillna("").astype(str).str.strip().str.replace(",", ".", regex=False)
    texto = texto.where(texto != "", other=pd.NA)
    return pd.to_numeric(texto, errors="coerce")


def adiciona_derivadas(df: pd.DataFrame, competencia: str) -> pd.DataFrame:
    df["competencia"] = competencia

    df["cnpj_completo"] = [
        monta_cnpj_completo(b, o, d)
        for b, o, d in zip(df["cnpj_basico"], df["cnpj_ordem"], df["cnpj_dv"])
    ]

    df["uf"] = df["uf"].fillna("").str.strip().str.upper()
    df["regiao"] = df["uf"].map(regiao_da_uf)

    df["situacao_cadastral_descricao"] = df["situacao_cadastral"].map(
        lambda v: decodifica(v, DOMINIO_SITUACAO_CADASTRAL)
    )
    df["identificador_matriz_filial_descricao"] = df["identificador_matriz_filial"].map(
        lambda v: decodifica(v, DOMINIO_MATRIZ_FILIAL)
    )
    if "porte_empresa" in df.columns:
        df["porte_empresa_descricao"] = df["porte_empresa"].map(
            lambda v: decodifica(v, DOMINIO_PORTE_EMPRESA)
        )
    for coluna in ("opcao_simples", "opcao_mei"):
        if coluna in df.columns:
            # quem não tem linha no arquivo Simples (ou tem a opção em
            # branco) não é "OUTROS": é quem não tem registro lá.
            df[f"{coluna}_descricao"] = df[coluna].map(
                lambda v: decodifica(v, DOMINIO_SIM_NAO,
                                     padrao=ROTULO_SEM_REGISTRO_SIMPLES)
            )

    for coluna in COLUNAS_DATA:
        if coluna in df.columns:
            df[coluna] = para_data(df[coluna])

    if "data_inicio_atividade" in df.columns:
        df["ano_inicio_atividade"] = df["data_inicio_atividade"].dt.year.astype("Int64")

    if "capital_social" in df.columns:
        df["capital_social"] = para_numero(df["capital_social"])

    return df


# --------------------------------------------------------------------------
# Etapa 5 — resumo de validação
# --------------------------------------------------------------------------


def _linha(rotulo: str, valor: int, esperado: int | None) -> str:
    if esperado is None:
        return f"  {rotulo:<30} {valor:>10,}"
    dif = valor - esperado
    sinal = "ok" if dif == 0 else f"{dif:+,}"
    return f"  {rotulo:<30} {valor:>10,}   (painel: {esperado:>10,}  dif: {sinal})"


def resumo_validacao(df: pd.DataFrame, competencia: str) -> str:
    ref = REFERENCIA.get(competencia)
    linhas: list[str] = []
    linhas.append("")
    linhas.append("=" * 78)
    linhas.append(f"RESUMO DE VALIDAÇÃO — competência {competencia}")
    if ref:
        linhas.append("Comparando com o painel original (coluna 'painel').")
    linhas.append("=" * 78)

    linhas.append(_linha("total de estabelecimentos", len(df), ref and ref["total"]))

    def bloco(titulo: str, contagem: pd.Series, esperados: dict | None):
        linhas.append("")
        linhas.append(titulo)
        for chave, valor in contagem.items():
            esperado = esperados.get(chave) if esperados else None
            linhas.append(_linha(str(chave), int(valor), esperado))
        if esperados:
            faltando = set(esperados) - set(contagem.index.astype(str))
            for chave in sorted(faltando):
                linhas.append(_linha(str(chave), 0, esperados[chave]))

    bloco("Por situação cadastral:",
          df["situacao_cadastral_descricao"].value_counts(),
          ref and ref["situacao"])
    bloco("Matriz / filial:",
          df["identificador_matriz_filial_descricao"].value_counts(),
          ref and ref["matriz_filial"])
    bloco("Vínculo com o CNAE 8650-0/01:",
          df["tipo_vinculo_cnae"].value_counts(),
          ref and ref["vinculo"])
    if "porte_empresa_descricao" in df.columns:
        bloco("Por porte da empresa:",
              df["porte_empresa_descricao"].value_counts(),
              ref and ref["porte"])

    linhas.append("")
    linhas.append(_linha("empresas distintas (cnpj_basico)",
                         int(df["cnpj_basico"].nunique()),
                         ref and ref["empresas_distintas"]))

    linhas.append("")
    linhas.append("Ativos por UF:")
    ativos = df[df["situacao_cadastral_descricao"] == "ATIVA"]
    for uf, valor in ativos["uf"].value_counts().items():
        linhas.append(f"  {str(uf) or '(vazio)':<30} {int(valor):>10,}")

    linhas.append("=" * 78)
    return "\n".join(linhas)


# --------------------------------------------------------------------------
# Orquestração
# --------------------------------------------------------------------------


def prepara(competencia: str, origem: Path, saida: Path,
            chunksize: int = CHUNKSIZE_PADRAO,
            raiz_publicacao: Path = PASTA_PUBLICADO) -> pd.DataFrame:
    inicio = time.perf_counter()

    log.info("1/5 lendo Estabelecimentos e filtrando CNAE %s", CNAE_ENFERMAGEM)
    estabelecimentos = carrega_estabelecimentos(origem, chunksize)
    log.info("   %s estabelecimentos de enfermagem", f"{len(estabelecimentos):,}")

    cnpjs = set(estabelecimentos["cnpj_basico"])
    log.info("2/5 lendo Empresas e Simples para %s cnpj_basico", f"{len(cnpjs):,}")
    empresas = carrega_por_cnpj_basico(origem, "Empresas", COLUNAS_EMPRESAS, cnpjs, chunksize)
    simples = carrega_por_cnpj_basico(origem, "Simples", COLUNAS_SIMPLES, cnpjs, chunksize)

    df = estabelecimentos.merge(empresas, on="cnpj_basico", how="left")
    df = df.merge(simples, on="cnpj_basico", how="left")
    log.info("   %s linhas após os joins", f"{len(df):,}")

    log.info("3/5 juntando descrições das tabelas de código")
    df = aplica_descricoes(df, origem)

    log.info("4/5 calculando colunas derivadas")
    df = adiciona_derivadas(df, competencia)

    log.info("5/6 gravando o parquet completo (fica local, não vai para o git)")
    saida.mkdir(parents=True, exist_ok=True)
    destino = caminho_parquet_completo(competencia, saida)
    df.to_parquet(destino, index=False)
    log.info("   %s (%.1f MB)", destino, destino.stat().st_size / 1_048_576)

    log.info("6/6 gerando a versão de publicação")
    gera_publicacao(df, competencia, raiz_publicacao)

    print(resumo_validacao(df, competencia))
    log.info("tempo total: %.1f min", (time.perf_counter() - inicio) / 60)
    return df


def caminho_parquet_completo(competencia: str, saida: Path) -> Path:
    return Path(saida) / f"estabelecimentos_enfermagem_{competencia}.parquet"


def gera_publicacao(df: pd.DataFrame, competencia: str,
                    raiz_publicacao: Path = PASTA_PUBLICADO) -> dict[str, Path]:
    """Escreve o parquet sem dado pessoal e o dicionário JSON."""
    caminhos = escreve_publicacao(df, competencia, raiz_publicacao)
    for nome, caminho in caminhos.items():
        log.info("   %s: %s (%.2f MB)", nome, caminho,
                 caminho.stat().st_size / 1_048_576)
    return caminhos


def publica_do_parquet(competencia: str, saida: Path,
                       raiz_publicacao: Path = PASTA_PUBLICADO) -> dict[str, Path]:
    """Gera a publicação a partir do parquet completo que já existe no disco.

    Não relê os zips da Receita — é o caminho rápido para quando só a parte
    publicável mudou.
    """
    origem = caminho_parquet_completo(competencia, saida)
    if not origem.exists():
        raise FileNotFoundError(
            f"parquet completo não encontrado: {origem}. "
            "Rode antes a preparação completa (sem --somente-publicacao)."
        )
    log.info("lendo o parquet completo: %s", origem)
    df = pd.read_parquet(origem)
    log.info("   %s linhas, %s colunas", f"{len(df):,}", len(df.columns))
    caminhos = gera_publicacao(df, competencia, raiz_publicacao)
    print(resumo_validacao(df, competencia))
    return caminhos


def prepara_cofen(caminho_estados: Path, caminho_nacional: Path, data: str,
                  saida: Path = Path("dados/processados"),
                  raiz_publicacao: Path = PASTA_PUBLICADO,
                  competencia: str | None = None) -> dict[str, Path]:
    """Lê os JSON do COFEN, publica os agregados e confere o casamento."""
    log.info("lendo os dados do COFEN")
    df_uf, df_mun = cofen.le_estados(caminho_estados)
    nacional = cofen.le_nacional(caminho_nacional)
    log.info("   %s UFs, %s municípios, %s profissionais no nacional",
             len(df_uf), f"{len(df_mun):,}",
             f"{nacional['totalizadores']['total_profissionais']:,}")
    soma = cofen.soma_das_ufs(df_uf)
    log.info("   soma das UFs: %s (+%s sem UF = %s)", f"{soma:,}",
             f"{nacional['totalizadores']['total_profissionais'] - soma:,}",
             f"{nacional['totalizadores']['total_profissionais']:,}")

    caminhos = cofen.escreve_publicacao_cofen(df_uf, df_mun, nacional, data,
                                              raiz_publicacao)
    for nome, caminho in caminhos.items():
        log.info("   %s: %s", nome, caminho)

    competencia = competencia or ultima_competencia_preparada(saida)
    if competencia is None:
        log.warning("nenhum parquet completo em %s — o relatório de casamento "
                    "precisa dele; rode a preparação do CNPJ antes", saida)
        return caminhos

    log.info("conferindo o casamento de municípios contra a competência %s",
             competencia)
    completo = pd.read_parquet(caminho_parquet_completo(competencia, saida),
                               columns=["uf", "municipio_descricao"])
    receita = cofen.chaves_da_receita(completo)
    relatorio = cofen.relatorio_casamento(df_mun, receita)
    print(cofen.formata_relatorio(relatorio))
    return caminhos


def ultima_competencia_preparada(saida: Path) -> str | None:
    """Competência mais recente com parquet completo no disco."""
    pasta = Path(saida)
    if not pasta.is_dir():
        return None
    prefixo = "estabelecimentos_enfermagem_"
    competencias = sorted(
        (p.stem[len(prefixo):] for p in pasta.glob(f"{prefixo}*.parquet")),
        reverse=True,
    )
    return competencias[0] if competencias else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Prepara o parquet de estabelecimentos de enfermagem (CNAE 8650-0/01)."
    )
    parser.add_argument("--competencia",
                        help="competência no formato AAAA-MM; no modo COFEN é "
                             "opcional (usa a mais recente já preparada)")
    parser.add_argument("--origem", type=Path,
                        help="pasta com os .zip da Receita (ex.: dados/brutos/2026-08); "
                             "obrigatório, exceto com --somente-publicacao")
    parser.add_argument("--saida", type=Path, default=Path("dados/processados"),
                        help="pasta do parquet completo (padrão: dados/processados)")
    parser.add_argument("--publicado", type=Path, default=PASTA_PUBLICADO,
                        help=f"pasta da versão de publicação (padrão: {PASTA_PUBLICADO})")
    parser.add_argument("--chunksize", type=int, default=CHUNKSIZE_PADRAO,
                        help=f"linhas por pedaço de leitura (padrão: {CHUNKSIZE_PADRAO})")
    parser.add_argument("--cofen", type=Path,
                        help="JSON do COFEN por UF (chave \"estados\")")
    parser.add_argument("--cofen-nacional", type=Path,
                        help="JSON do COFEN sem filtro de UF (chave \"brasil\")")
    parser.add_argument("--data-cofen",
                        help="data da coleta do COFEN, AAAA-MM-DD")
    parser.add_argument("--somente-publicacao", action="store_true",
                        help="gera só a versão de publicação, a partir do parquet "
                             "completo que já está no disco (não relê os zips)")
    args = parser.parse_args(argv)

    modo_cofen = any((args.cofen, args.cofen_nacional, args.data_cofen))
    if modo_cofen:
        faltando = [nome for nome, valor in (
            ("--cofen", args.cofen),
            ("--cofen-nacional", args.cofen_nacional),
            ("--data-cofen", args.data_cofen),
        ) if not valor]
        if faltando:
            parser.error("no modo COFEN são necessários: " + ", ".join(faltando))
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.data_cofen):
            parser.error("--data-cofen deve estar no formato AAAA-MM-DD")
        for rotulo, caminho in (("--cofen", args.cofen),
                                ("--cofen-nacional", args.cofen_nacional)):
            if not caminho.is_file():
                parser.error(f"{rotulo} não é um arquivo: {caminho}")

    if args.competencia and not re.fullmatch(r"\d{4}-\d{2}", args.competencia):
        parser.error("--competencia deve estar no formato AAAA-MM")
    if not modo_cofen and not args.competencia:
        parser.error("--competencia é obrigatório")
    if not modo_cofen and not args.somente_publicacao:
        if args.origem is None:
            parser.error("--origem é obrigatório (ou use --somente-publicacao)")
        if not args.origem.is_dir():
            parser.error(f"--origem não é uma pasta: {args.origem}")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )

    if modo_cofen:
        prepara_cofen(args.cofen, args.cofen_nacional, args.data_cofen,
                      args.saida, args.publicado, args.competencia)
    elif args.somente_publicacao:
        try:
            publica_do_parquet(args.competencia, args.saida, args.publicado)
        except FileNotFoundError as erro:
            parser.error(str(erro))
    else:
        prepara(args.competencia, args.origem, args.saida, args.chunksize,
                args.publicado)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
