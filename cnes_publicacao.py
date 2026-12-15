"""
Escreve os agregados do CNES em publicado/cnes_<AAAA-MM>/.

Só agregados. O PF tem CNS, CPF, nome e registro de conselho de gente real, e
nada disso passa por aqui: `confere_publicavel` recusa a escrita se encontrar
coluna suspeita ou valor que pareça identificador. É a mesma ideia do
`cnpj_publicacao.confere_parquet_publicavel`, aplicada à outra base.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pandas as pd

import cnes_agregados as agg
from cnpj_publicacao import PASTA_PUBLICADO

ARQUIVO_UFS = "ufs.parquet"
ARQUIVO_UFS_RECORTES = "ufs_recortes.parquet"
ARQUIVO_MUNICIPIOS = "municipios.parquet"
ARQUIVO_MUNICIPIOS_RECORTES = "municipios_recortes.parquet"
ARQUIVO_NATUREZA = "natureza_familia.parquet"
ARQUIVO_FORMA_CLASSE = "forma_classe.parquet"
ARQUIVO_RECEITA = "receita.parquet"
ARQUIVO_NACIONAL = "nacional.json"
ARQUIVO_DICIONARIO = "dicionario.json"

# Colunas que nunca podem aparecer num arquivo publicado, por nome.
COLUNAS_PROIBIDAS = {
    "cns", "cns_prof", "cnsprof", "cpf", "cpf_cnpj", "cpfcnpj", "cnpj",
    "cnpj_man", "cnpjman", "nome", "nomeprof", "nome_prof", "registro",
    "conselho", "reg_conselho", "nu_registro", "_id", "id_profissional",
    "cnes", "codigo_cnes",
}

# Valores que denunciam identificador: 11 dígitos (CPF), 14 (CNPJ) ou
# 15 (CNS). O código IBGE tem 6 e o de vínculo 6, então não dão falso
# positivo.
PADRAO_IDENTIFICADOR = re.compile(r"\b\d{11}\b|\b\d{14}\b|\b\d{15}\b")


class VazamentoNaPublicacao(Exception):
    """Algo que identifica pessoa ou estabelecimento ia para publicado/."""


class EsquemaInesperado(VazamentoNaPublicacao):
    """Uma tabela não tem as colunas que devia ter.

    Subclasse de `VazamentoNaPublicacao` de propósito: quem chama já trata
    essa exceção recusando a publicação inteira, e uma tabela com esquema
    diferente do esperado é exatamente o caso em que não se pode confiar na
    conferência de conteúdo. Melhor recusar do que gravar.
    """


# Colunas que cada arquivo tem de ter. Coluna a mais é permitida (e a
# conferência de nome proibido cuida das suspeitas); coluna a menos
# significa que a tabela não é o que este módulo pensa que é.
COLUNAS_ESPERADAS: dict[str, set[str]] = {
    "ufs.parquet": {"uf", "vinculos", "profissionais", "estabelecimentos"},
    "ufs_recortes.parquet": {"uf", "recorte", "categoria", "unidade", "valor"},
    "municipios.parquet": {"uf", "codigo_ibge", "municipio", "vinculos",
                           "profissionais", "estabelecimentos"},
    "municipios_recortes.parquet": {"uf", "codigo_ibge", "municipio",
                                    "recorte", "categoria", "unidade",
                                    "valor"},
    "natureza_familia.parquet": {"uf", "natureza", "natureza_rotulo",
                                 "familia", "vinculos"},
    "forma_classe.parquet": set(agg.COLUNAS_FORMA_CLASSE),
    "receita.parquet": set(agg.COLUNAS_RECEITA),
}


def confere_esquema(nome: str, tabela: pd.DataFrame) -> None:
    """Levanta se faltam colunas que o arquivo deveria ter.

    Vem antes de qualquer derivado. Sem isto, uma tabela com esquema errado
    estourava `KeyError` genérico lá adiante — foi o que aconteceu: o total
    nacional era calculado antes da conferência e quebrava num `KeyError:
    'vinculos'` em vez de recusar a publicação.
    """
    esperadas = COLUNAS_ESPERADAS.get(nome)
    if esperadas is None:
        return
    faltando = esperadas - set(tabela.columns)
    if faltando:
        raise EsquemaInesperado(
            f"{nome}: faltam as colunas {sorted(faltando)}; "
            f"tem {sorted(tabela.columns)}")


def confere_texto(nome: str, texto: str) -> None:
    """A mesma conferência de identificador, para os arquivos JSON."""
    achado = PADRAO_IDENTIFICADOR.search(texto)
    if achado is not None:
        raise VazamentoNaPublicacao(
            f"{nome}: texto tem valor que parece identificador "
            f"({achado.group()})")


def pasta_publicacao(competencia: str, raiz=None) -> Path:
    base = Path(raiz) if raiz is not None else PASTA_PUBLICADO
    return base / f"cnes_{competencia}"


def confere_publicavel(nome: str, tabela: pd.DataFrame) -> None:
    """Levanta se a tabela tem coluna ou valor que identifique alguém."""
    suspeitas = {c for c in tabela.columns
                 if c.strip().lower() in COLUNAS_PROIBIDAS}
    if suspeitas:
        raise VazamentoNaPublicacao(
            f"{nome}: coluna proibida {sorted(suspeitas)}")
    for coluna in tabela.columns:
        serie = tabela[coluna]
        if pd.api.types.is_numeric_dtype(serie):
            continue
        achados = [v for v in serie.astype(str).unique()[:5000]
                   if PADRAO_IDENTIFICADOR.search(v)]
        if achados:
            raise VazamentoNaPublicacao(
                f"{nome}: coluna {coluna!r} tem valor que parece "
                f"identificador ({len(achados)} caso(s))")


def monta_dicionario(competencia: str, tabelas: dict[str, pd.DataFrame],
                     nacional: dict) -> dict:
    """O que cada arquivo e cada recorte significam, para o app e para quem lê."""
    return {
        "competencia": competencia,
        "fonte": "CNES/DATASUS, arquivo de Profissionais (PF)",
        "recorte": (
            "Vínculos de enfermagem: CBO das famílias 2235 (enfermeiros) e "
            "3222 (técnicos e auxiliares), menos os CBOs que o rótulo "
            "oficial mostra não serem de enfermagem."),
        "unidade_da_linha": (
            "O PF tem uma linha por VÍNCULO (profissional x estabelecimento "
            "x CBO), não por pessoa."),
        "arquivos": {
            nome: {"linhas": int(len(tabela)),
                   "colunas": list(tabela.columns)}
            for nome, tabela in tabelas.items()},
        "nacional": nacional,
        "recortes": {
            agg.RECORTE_CLASSE: "Enfermeiro, técnico ou auxiliar, pelo CBO.",
            agg.RECORTE_FAMILIA: "Família do código de vínculo (VINCULAC).",
            agg.RECORTE_CODIGO: "Código de vínculo completo, 6 dígitos.",
            agg.RECORTE_JORNADA: (
                "Jornada semanal somada por profissional, 4 faixas."),
            agg.RECORTE_VINCULOS: "Nº de vínculos por profissional, 4 faixas.",
            agg.RECORTE_VINCULO_GRUPO: (
                "Vínculo em 3 grupos: direto (famílias 01 e 10), "
                "intermediado (08) e outros."),
            agg.RECORTE_JORNADA_CURTA: (
                "Jornada somada por profissional, 2 faixas."),
            agg.RECORTE_VINCULOS_CURTO: (
                "Nº de vínculos por profissional, 2 categorias."),
            agg.RECORTE_FORMA: (
                "Como o profissional está inserido: vínculo empregatício "
                "direto, via empresa terceira, pessoa jurídica, cooperado, "
                "autônomo. Responde 'quantos atuam como PJ', que é pergunta "
                "diferente de 'quantos são intermediados' — a família 08 "
                "mistura CLT via terceira com autônomo PJ."),
        },
        "supressao": {
            "marca": agg.MARCA_SUPRIMIDO,
            "limite": agg.LIMITE_SUPRESSAO,
            "onde": "Só no nível de município. UF e Brasil sem supressão.",
            "regra": (
                f"Contagens de 1 a {agg.LIMITE_SUPRESSAO - 1} viram "
                f"'{agg.MARCA_SUPRIMIDO}'. Zero não é suprimido. Quando "
                "sobra uma única célula suprimida num recorte, a menor das "
                "publicadas é suprimida também, senão a célula voltaria por "
                "subtração contra o total. Totais de município de 1 a 4 "
                "também são suprimidos, pelo mesmo motivo."),
        },
        "ressalvas": [
            "VINCULAC é declaração do estabelecimento ao CNES, não o "
            "contrato de fato.",
            "Jornada somada acima de 80h semanais pode ser erro de cadastro.",
            "O CNES só tem quem está vinculado a estabelecimento de saúde: "
            "quem não tem vínculo nenhum não aparece.",
            "Profissionais somados entre municípios dão mais que o total da "
            "UF, porque quem trabalha em dois municípios conta nos dois. "
            "UF e Brasil são os números que fecham.",
            "O total nacional de profissionais é deduplicado pelo CNS entre "
            "UFs; o CNS não é publicado.",
            "Pessoa jurídica é a forma DECLARADA pelo estabelecimento. Quem "
            "presta serviço sem ser declarado não aparece no CNES, então "
            "este número é piso.",
        ],
    }


def escreve_publicacao(acumulador: agg.Acumulador, competencia: str,
                       raiz=None, fusoes: pd.DataFrame | None = None) -> Path:
    """Grava a publicação inteira. Recusa se algo identificar alguém.

    A ordem importa e já custou um erro: monta TUDO o que vai ser gravado,
    confere esquema e conteúdo de tudo, só então calcula os derivados e
    escreve. Calcular o total nacional antes da conferência fazia uma tabela
    de esquema errado estourar `KeyError` em vez de recusar a publicação.

    A escrita vai primeiro para uma pasta ao lado e só depois toma o lugar da
    publicação antiga. Sobrescrever uma publicação boa com uma pela metade é
    o tipo de acidente que já aconteceu neste projeto.
    """
    # 1. monta tudo o que vai para o disco
    tabelas = {
        ARQUIVO_UFS: acumulador.tabela_ufs(),
        ARQUIVO_UFS_RECORTES: pd.concat(
            [acumulador.tabela_recortes_uf(),
             acumulador.recortes_nacionais().assign(uf="BR")],
            ignore_index=True),
        ARQUIVO_MUNICIPIOS: acumulador.tabela_municipios(),
        ARQUIVO_MUNICIPIOS_RECORTES: acumulador.tabela_recortes_municipio(),
        ARQUIVO_NATUREZA: acumulador.tabela_natureza(),
        ARQUIVO_FORMA_CLASSE: acumulador.tabela_forma_classe(),
        ARQUIVO_RECEITA: acumulador.tabela_ligacao(),
    }

    # 2. confere esquema e conteúdo de TODAS, antes de qualquer derivado
    for nome, tabela in tabelas.items():
        confere_esquema(nome, tabela)
        confere_publicavel(nome, tabela)

    # 3. agora os derivados, que dependem das tabelas já conferidas
    nacional = acumulador.nacional()
    dicionario = monta_dicionario(competencia, tabelas, nacional)
    if fusoes is not None and not fusoes.empty:
        dicionario["municipios_fundidos"] = fusoes.to_dict("records")
    textos = {
        ARQUIVO_NACIONAL: json.dumps(nacional, ensure_ascii=False, indent=2),
        ARQUIVO_DICIONARIO: json.dumps(dicionario, ensure_ascii=False,
                                       indent=2),
    }
    for nome, texto in textos.items():
        confere_texto(nome, texto)

    # 4. escreve ao lado e só então toma o lugar da publicação antiga
    pasta = pasta_publicacao(competencia, raiz)
    pasta.parent.mkdir(parents=True, exist_ok=True)
    nova = pasta.with_name(pasta.name + ".novo")
    antiga = pasta.with_name(pasta.name + ".antigo")
    for provisoria in (nova, antiga):
        if provisoria.exists():
            shutil.rmtree(provisoria)
    nova.mkdir()
    try:
        for nome, tabela in tabelas.items():
            tabela.to_parquet(nova / nome, index=False)
        for nome, texto in textos.items():
            (nova / nome).write_text(texto, encoding="utf-8")
        if pasta.exists():
            pasta.rename(antiga)
        nova.rename(pasta)
    except Exception:
        # deixa a publicação antiga como estava
        if not pasta.exists() and antiga.exists():
            antiga.rename(pasta)
        if nova.exists():
            shutil.rmtree(nova)
        raise
    if antiga.exists():
        shutil.rmtree(antiga)
    return pasta


def competencias_publicadas(raiz=None) -> list[str]:
    base = Path(raiz) if raiz is not None else PASTA_PUBLICADO
    if not base.is_dir():
        return []
    return sorted((p.name[len("cnes_"):] for p in base.iterdir()
                   if p.is_dir() and p.name.startswith("cnes_")), reverse=True)


def le_publicacao(competencia: str, raiz=None) -> dict:
    """Tudo o que o app precisa, lido de publicado/cnes_<AAAA-MM>/."""
    pasta = pasta_publicacao(competencia, raiz)
    dados = {
        "ufs": pd.read_parquet(pasta / ARQUIVO_UFS),
        "ufs_recortes": pd.read_parquet(pasta / ARQUIVO_UFS_RECORTES),
        "forma_classe": pd.read_parquet(pasta / ARQUIVO_FORMA_CLASSE),
        "municipios": pd.read_parquet(pasta / ARQUIVO_MUNICIPIOS),
        "municipios_recortes": pd.read_parquet(
            pasta / ARQUIVO_MUNICIPIOS_RECORTES),
        "natureza": pd.read_parquet(pasta / ARQUIVO_NATUREZA),
        "receita": pd.read_parquet(pasta / ARQUIVO_RECEITA),
    }
    with (pasta / ARQUIVO_NACIONAL).open(encoding="utf-8") as fh:
        dados["nacional"] = json.load(fh)
    with (pasta / ARQUIVO_DICIONARIO).open(encoding="utf-8") as fh:
        dados["dicionario"] = json.load(fh)
    return dados
