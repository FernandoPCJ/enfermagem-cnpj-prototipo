"""
CNES/DATASUS — arquivos de Profissionais (PF).

Investigação: o CNES responde às perguntas de **vínculo**, **jornada** e
**local de trabalho** que a base de CNPJ não responde? Diferente das outras
duas bases do projeto, o PF é por **vínculo**: uma linha é um profissional
num estabelecimento com um CBO e uma carga horária. O mesmo profissional
aparece em várias linhas se tiver vários vínculos — e é justamente isso que
interessa ao Objetivo 3.

Nada aqui vai para `publicado/`. O PF traz **nome e CPF de pessoas reais**, e
por isso o arquivo convertido mora em `dados/cnes/`, que o `.gitignore`
cobre inteiro e a proteção dos testes vigia.

Sobre o que eu NÃO sei
----------------------
Escrevi isto sem internet, então não consegui abrir um PF de verdade. Duas
coisas estão deliberadamente montadas para descobrir em vez de supor:

* **nomes das colunas** — o layout do PF variou ao longo dos anos. Em vez de
  fixar nomes, cada papel (CBO, identificador, vínculo, carga horária) tem
  uma lista de candidatos, e `acha_coluna` diz qual existe no arquivo. O que
  não for encontrado é relatado como ausente, não silenciado.
* **códigos de CBO** — o filtro é por **família** (prefixo), não por uma lista
  decorada de códigos: `2235` são os enfermeiros de nível superior e `3222`
  os técnicos e auxiliares. Assim nenhuma ocupação de enfermagem fica de fora
  porque eu não lembrei do código dela. Os rótulos em ROTULOS_CBO são uma
  conveniência de leitura e precisam de conferência na tabela CBO oficial; o
  código cru e a contagem são impressos sempre.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

import cbo_enfermagem
from cnpj_agregados import preenchimento_do_campo, tipo_amigavel

# --------------------------------------------------------------------------
# Saída de texto
# --------------------------------------------------------------------------


def prepara_saida_utf8() -> str:
    """Faz a saída aceitar acento mesmo redirecionada para arquivo no Windows.

    Sem isto, `python ... > arquivo.txt` no PowerShell abre o stdout em
    cp1252 e qualquer caractere fora dessa página derruba o script com
    UnicodeEncodeError no meio do relatório. Aconteceu com a seta "→" de um
    título, mas o risco maior é o dado: os .cnv e .dbf são lidos como
    latin-1, e os bytes 0x80-0x9F viram caracteres de controle que o cp1252
    não sabe escrever.

    `errors="replace"` é a rede final: melhor um "?" no meio de um rótulo do
    que perder o relatório inteiro depois de minutos de processamento.
    """
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    return getattr(sys.stdout, "encoding", "desconhecido")


# --------------------------------------------------------------------------
# Caminhos
# --------------------------------------------------------------------------

PASTA_BRUTOS = Path("dados/cnes/brutos")
PASTA_PROCESSADOS = Path("dados/cnes/processados")


def caminho_parquet_completo(uf: str, competencia, pasta=None) -> Path:
    """pf_<UF>_<AAMM>.parquet — todas as ocupações."""
    base = Path(pasta) if pasta is not None else PASTA_PROCESSADOS
    return base / f"pf_{str(uf).upper()}_{normaliza_competencia(competencia)}.parquet"


def caminho_parquet_enfermagem(uf: str, competencia, pasta=None) -> Path:
    """pf_enfermagem_<UF>_<AAMM>.parquet — só o recorte de enfermagem.

    É o parquet intermediário do processamento em lote: pequeno o bastante
    para guardar as 27 UFs sem encher o disco.
    """
    base = Path(pasta) if pasta is not None else PASTA_PROCESSADOS
    return (base /
            f"pf_enfermagem_{str(uf).upper()}_{normaliza_competencia(competencia)}.parquet")


UFS = (
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS",
    "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC",
    "SP", "SE", "TO",
)

CAMINHO_FTP = "/dissemin/publicos/CNES/200508_/Dados/PF/"
SERVIDOR_FTP = "ftp.datasus.gov.br"


# --------------------------------------------------------------------------
# Nome do arquivo e competência
# --------------------------------------------------------------------------

_PADRAO_PF = re.compile(r"^PF([A-Z]{2})(\d{4})\.DBC$", re.IGNORECASE)


def normaliza_competencia(valor) -> str:
    """Aceita "2608", "2026-08" ou "202608" e devolve sempre AAMM.

    O nome do arquivo no FTP usa dois dígitos de ano.
    """
    texto = re.sub(r"[^0-9]", "", str(valor or ""))
    if len(texto) == 4:
        ano, mes = texto[:2], texto[2:]
    elif len(texto) == 6:
        ano, mes = texto[2:4], texto[4:]
    else:
        raise ValueError(
            f"competência fora do formato AAMM / AAAA-MM: {valor!r}")
    if not 1 <= int(mes) <= 12:
        raise ValueError(f"mês inválido na competência: {valor!r}")
    return f"{ano}{mes}"


def nome_arquivo_pf(uf: str, competencia) -> str:
    """"CE", "2026-08" -> "PFCE2608.dbc"."""
    sigla = str(uf or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{2}", sigla):
        raise ValueError(f"UF inválida: {uf!r}")
    return f"PF{sigla}{normaliza_competencia(competencia)}.dbc"


def partes_do_nome(nome: str) -> tuple[str, str] | None:
    """"PFCE2608.dbc" -> ("CE", "2608"); qualquer outro nome -> None."""
    achado = _PADRAO_PF.match(str(nome).strip())
    return (achado.group(1).upper(), achado.group(2)) if achado else None


def competencias_da_uf(nomes, uf: str) -> list[str]:
    """Competências de uma UF presentes numa listagem, da mais nova para a mais velha.

    A ordenação é textual de propósito: AAMM com zero à esquerda ordena
    igual à ordem cronológica dentro do mesmo século.
    """
    sigla = str(uf or "").strip().upper()
    achadas = set()
    for nome in nomes:
        partes = partes_do_nome(Path(str(nome)).name)
        if partes and partes[0] == sigla:
            achadas.add(partes[1])
    return sorted(achadas, reverse=True)


def rotulo_competencia(competencia: str) -> str:
    """"2608" -> "2026-08", para imprimir sem confundir quem lê."""
    aamm = normaliza_competencia(competencia)
    return f"20{aamm[:2]}-{aamm[2:]}"


# --------------------------------------------------------------------------
# CBO de enfermagem
# --------------------------------------------------------------------------
# O filtro é por família, não por lista fechada de códigos.

FAMILIA_ENFERMEIROS = cbo_enfermagem.FAMILIA_ENFERMEIROS
FAMILIA_TECNICOS_AUXILIARES = cbo_enfermagem.FAMILIA_TECNICOS_AUXILIARES
PREFIXOS_ENFERMAGEM = (FAMILIA_ENFERMEIROS, FAMILIA_TECNICOS_AUXILIARES)

# Confirmado no CBO_FAM2.dbf do pacote: 2235 = "Enfermeiros",
# 3222 = "Técnicos e auxiliares de enfermagem". O filtro por família, que eu
# tinha escolhido por precaução, é exatamente o recorte oficial.
NOME_DA_FAMILIA = {
    FAMILIA_ENFERMEIROS: "Enfermeiros",
    FAMILIA_TECNICOS_AUXILIARES: "Técnicos e auxiliares de enfermagem",
}

# Rótulos COPIADOS da tabela oficial do pacote (CBO_02.dbf, completada com
# CBO.dbf). Servem de reserva para quando a pasta de tabelas não estiver
# baixada; com ela presente, quem manda é o arquivo. A origem é declarada em
# avalia_filtro_cbo, nunca implícita.
#
# Os .cnv de ocupação do pacote (CBO_94.cnv, TECNICOS.cnv, MEDICOS.cnv) são
# da CBO 1994, com código de 5 dígitos, e NÃO servem para o PF.
ROTULOS_CBO = {
    "223505": "Enfermeiro",
    "223510": "Enfermeiro auditor",
    "223515": "Enfermeiro de bordo",
    "223520": "Enfermeiro de centro cirúrgico",
    "223525": "Enfermeiro de terapia intensiva",
    "223530": "Enfermeiro do trabalho",
    "223535": "Enfermeiro nefrologista",
    "223540": "Enfermeiro neonatologista",
    "223545": "Enfermeiro obstétrico",
    "223550": "Enfermeiro psiquiátrico",
    "223555": "Enfermeiro puericultor e pediátrico",
    "223560": "Enfermeiro sanitarista",
    "223565": "Enfermeiro da estratégia de saúde da família",
    "223570": "Perfusionista",
    "223580": "Enfermeiro estomaterapeuta",
    "322205": "Técnico de enfermagem",
    "322210": "Técnico de enfermagem de terapia intensiva",
    "322215": "Técnico de enfermagem do trabalho",
    "322220": "Técnico de enfermagem psiquiátrica",
    "322225": "Instrumentador cirúrgico",
    "322230": "Auxiliar de enfermagem",
    "322235": "Auxiliar de enfermagem do trabalho",
    "322240": "Auxiliar de saúde (navegação marítima)",
    "322245": "Técnico de enfermagem da estratégia de saúde da família",
    "322250": "Auxiliar de enfermagem da estratégia de saúde da família",
    "322255": "Tecnico em agente comunitario de saude",
}

ORIGEM_COPIA = "cópia de CBO_02.dbf"

# --------------------------------------------------------------------------
# Exclusões do recorte
# --------------------------------------------------------------------------
# Códigos que estão nas famílias 2235/3222 mas cujo rótulo OFICIAL mostra que
# não são ocupação de enfermagem. É uma lista de EXCLUSÃO, aplicada depois do
# filtro por família — nunca uma lista fechada de inclusão. Assim um código
# novo da família (223599, 3222F1) continua entrando automaticamente, e só
# sai daqui quem for examinado e excluído de propósito.
# A lista mora no cbo_enfermagem.py: uma regra só para CNES, RAIS e SINAN.
# Nada de CBO é redefinido aqui.
CBOS_EXCLUIDOS = cbo_enfermagem.CBOS_EXCLUIDOS

# Classificação grossa, suficiente para a investigação
CLASSE_ENFERMEIRO = "ENFERMEIRO"
CLASSE_TECNICO = "TECNICO"
CLASSE_AUXILIAR = "AUXILIAR"
CLASSE_OUTRA_ENFERMAGEM = "OUTRA OCUPAÇÃO DE ENFERMAGEM"
CLASSE_EXCLUIDA = "EXCLUÍDO DO RECORTE"
CLASSE_FORA = "FORA DA ENFERMAGEM"


def normaliza_cbo(valor) -> str:
    """Letras e dígitos em maiúsculas, completado à esquerda até 6.

    Alfanumérico de propósito: a CBO 2002 do TAB_CNES tem 30 códigos como
    2235C1 e 3222E1. Jogar as letras fora transformaria 2235C1 em 022351 e
    casaria com outra ocupação.
    """
    if valor is None or valor != valor:
        return ""
    texto = re.sub(r"[^0-9A-Za-z]", "", str(valor).strip()).upper()
    if not texto:
        return ""
    if len(texto) < 6 and texto.isdigit():
        return texto.zfill(6)
    return texto


def familia_cbo(valor) -> str:
    return normaliza_cbo(valor)[:4]


def e_cbo_excluido(valor) -> bool:
    """Está na família de enfermagem mas foi excluído do recorte."""
    return normaliza_cbo(valor) in CBOS_EXCLUIDOS


def motivo_da_exclusao(valor) -> str:
    return CBOS_EXCLUIDOS.get(normaliza_cbo(valor), "")


def e_cbo_enfermagem(valor) -> bool:
    """Família de enfermagem E não excluído.

    A ordem importa: primeiro a família (inclusiva, pega código novo), depois
    a exclusão (explícita, código por código).
    """
    return (familia_cbo(valor) in PREFIXOS_ENFERMAGEM
            and not e_cbo_excluido(valor))


# Tradução dos rótulos canônicos do cbo_enfermagem para as classes usadas
# nos agregados e no app.
_CLASSE_DA_CATEGORIA = {
    cbo_enfermagem.ENFERMEIRO: CLASSE_ENFERMEIRO,
    cbo_enfermagem.TECNICO: CLASSE_TECNICO,
    cbo_enfermagem.AUXILIAR: CLASSE_AUXILIAR,
    cbo_enfermagem.OUTROS_3222: CLASSE_OUTRA_ENFERMAGEM,
}


# Classe do CNES -> rótulo de exibição, pela fonte única. A aba CNES
# mostrava as constantes cruas ("ENFERMEIRO"), diferentes das outras abas.
ROTULO_DA_CLASSE = {
    CLASSE_ENFERMEIRO: cbo_enfermagem.ROTULO_ENFERMEIRO,
    CLASSE_TECNICO: cbo_enfermagem.ROTULO_TECNICO,
    CLASSE_AUXILIAR: cbo_enfermagem.ROTULO_AUXILIAR,
    CLASSE_OUTRA_ENFERMAGEM: cbo_enfermagem.ROTULO_OUTROS,
}


def rotulo_da_classe(classe) -> str:
    """O rótulo de exibição de uma classe do CNES.

    Devolve a própria classe quando não conhece: dado inesperado aparece
    como veio em vez de sumir do gráfico.
    """
    return ROTULO_DA_CLASSE.get(classe, classe)


def classifica_cbo(valor) -> str:
    """Classe do CBO, pela regra única do cbo_enfermagem.py.

    Antes esta função reconhecia, na família 3222, só `322205` como técnico
    e `322230` como auxiliar; técnico e auxiliar de especialidade (do
    trabalho, de terapia intensiva, psiquiátrica, da ESF) caíam em "outra
    ocupação de enfermagem" — 123.750 vínculos em 2026-08. O recorte total
    não muda: o que muda é a repartição dentro dele.
    """
    codigo = normaliza_cbo(valor)
    if codigo in CBOS_EXCLUIDOS:
        return CLASSE_EXCLUIDA
    categoria = cbo_enfermagem.categoria(codigo)
    if categoria is None:
        return CLASSE_FORA
    return _CLASSE_DA_CATEGORIA[categoria]


def rotulo_cbo(valor) -> str:
    codigo = normaliza_cbo(valor)
    return ROTULOS_CBO.get(codigo, "(rótulo não confirmado)")


def filtra_enfermagem(df: pd.DataFrame, coluna_cbo: str) -> pd.DataFrame:
    """Mantém só os vínculos cujo CBO é de família de enfermagem."""
    if coluna_cbo not in df.columns:
        raise KeyError(f"coluna de CBO ausente: {coluna_cbo}")
    manter = df[coluna_cbo].map(e_cbo_enfermagem)
    return df.loc[manter].copy()


def contagem_por_cbo(df: pd.DataFrame, coluna_cbo: str) -> pd.DataFrame:
    """Um por CBO presente: código, rótulo, família, classe e contagem."""
    if coluna_cbo not in df.columns:
        raise KeyError(f"coluna de CBO ausente: {coluna_cbo}")
    codigos = df[coluna_cbo].map(normaliza_cbo)
    contagem = codigos.value_counts()
    total = int(contagem.sum())
    linhas = [{
        "cbo": codigo,
        "familia": codigo[:4],
        "nome_da_familia": NOME_DA_FAMILIA.get(codigo[:4], "—"),
        "rotulo": rotulo_cbo(codigo),
        "classe": classifica_cbo(codigo),
        "vinculos": int(quantidade),
        "pct": round(quantidade / total * 100, 2) if total else 0.0,
    } for codigo, quantidade in contagem.items()]
    return pd.DataFrame(linhas, columns=[
        "cbo", "familia", "nome_da_familia", "rotulo", "classe",
        "vinculos", "pct"])


# --------------------------------------------------------------------------
# Descoberta de colunas
# --------------------------------------------------------------------------
# O layout do PF mudou ao longo dos anos e eu não pude abrir um arquivo real.
# Cada papel lista os nomes plausíveis, em ordem de preferência.

CANDIDATOS_DE_COLUNA = {
    "cbo": ["CBO", "CBOUNICO", "CBO_2002", "CBO2002"],
    "identificador_profissional": ["CNS_PROF", "CNSPROF", "CPF_PROF",
                                   "CPFUNICO", "CPF", "PROFISSIO"],
    "nome_profissional": ["NOMEPROF", "NOME_PROF", "NOME"],
    "estabelecimento": ["CNES", "CO_CNES", "CNES_EXE"],
    "municipio": ["CODUFMUN", "COD_MUN", "MUNIC", "UFMUNRES"],
    "competencia": ["COMPETEN", "COMPETENC", "CMPT"],
    "vinculo": ["VINCULAC", "TPVINCUL", "TP_VINCUL", "VINCULO"],
    "vinculo_contratado": ["VINCUL_C"],
    "vinculo_autonomo": ["VINCUL_A"],
    "vinculo_outro": ["VINCUL_N", "VINCUL_O"],
    "horas_ambulatorial": ["HORA_AMB", "HORAAMB", "HORAMBUL"],
    "horas_hospitalar": ["HORAHOSP", "HORA_HOSP"],
    "horas_outras": ["HORAOUTR", "HORA_OUTR", "HORAOUTROS"],
    "atende_sus": ["PROF_SUS", "PROFSUS", "SUS"],
    "nao_atende_sus": ["PROFNSUS", "PROF_NSUS"],
    "tipo_unidade": ["TP_UNID", "TPUNID"],
    "natureza_juridica": ["NAT_JUR", "NATJUR"],
    "terceiro": ["TERCEIRO"],
    # descobertos no PF do CE 2026-08
    "pf_ou_pj": ["PF_PJ"],
    "cpf_cnpj_estabelecimento": ["CPF_CNPJ"],
    "cnpj_mantenedora": ["CNPJ_MAN"],
    "esfera": ["ESFERA_A", "ESFERA"],
    "gestao": ["TPGESTAO", "GESTAO"],
    "clientela": ["CLIENTEL"],
    "conselho": ["CONSELHO"],
}

# Colunas que identificam pessoa física: nunca imprimir valor de exemplo.
CAMPOS_SENSIVEIS_CNES = {
    # pessoa física
    "NOMEPROF", "NOME_PROF", "NOME",
    "CPF_PROF", "CPFUNICO", "CPF",
    "CNS_PROF", "CNSPROF",
    "REGISTRO", "NUM_REGIS",
    # identificam um estabelecimento ou uma mantenedora específicos: são
    # usados no cruzamento, mas nunca impressos
    "CPF_CNPJ", "CNPJ_MAN",
}

TEXTO_OCULTO = "(identificador – oculto)"


def acha_coluna(df: pd.DataFrame, papel: str) -> str | None:
    """Primeiro candidato daquele papel que existe no arquivo, ou None."""
    if papel not in CANDIDATOS_DE_COLUNA:
        raise KeyError(f"papel desconhecido: {papel}")
    existentes = {str(c).upper(): c for c in df.columns}
    for candidato in CANDIDATOS_DE_COLUNA[papel]:
        if candidato in existentes:
            return existentes[candidato]
    return None


def mapa_de_colunas(df: pd.DataFrame) -> dict[str, str | None]:
    """Papel -> coluna encontrada (ou None) para todos os papéis."""
    return {papel: acha_coluna(df, papel) for papel in CANDIDATOS_DE_COLUNA}


def e_sensivel(coluna: str) -> bool:
    return str(coluna).upper() in CAMPOS_SENSIVEIS_CNES


def exemplo_do_campo(serie: pd.Series, coluna: str) -> str:
    """Um exemplo de valor; nunca de campo que identifica pessoa."""
    if e_sensivel(coluna):
        return TEXTO_OCULTO
    validos = serie.dropna()
    if pd.api.types.is_datetime64_any_dtype(serie):
        if validos.empty:
            return "—"
        return pd.Timestamp(validos.iloc[0]).strftime("%Y-%m-%d")
    validos = validos[validos.astype(str).str.strip() != ""]
    if validos.empty:
        return "—"
    valor = str(validos.iloc[0]).strip()
    return valor[:40] + ("…" if len(valor) > 40 else "")


def perfil_das_colunas(df: pd.DataFrame) -> pd.DataFrame:
    """Coluna, tipo, % preenchido, nº de distintos e exemplo mascarado."""
    linhas = [{
        "coluna": coluna,
        "tipo": tipo_amigavel(df[coluna]),
        "pct_preenchido": round(preenchimento_do_campo(df[coluna]), 1),
        "distintos": int(df[coluna].nunique(dropna=True)),
        "sensivel": e_sensivel(coluna),
        "exemplo": exemplo_do_campo(df[coluna], coluna),
    } for coluna in df.columns]
    return pd.DataFrame(linhas, columns=[
        "coluna", "tipo", "pct_preenchido", "distintos", "sensivel", "exemplo"])


# --------------------------------------------------------------------------
# Vínculo
# --------------------------------------------------------------------------
# A tabela de domínio de VINCULAC não vem no PF; o script imprime os códigos
# crus com a contagem, e usa o rótulo abaixo só quando conhece o código.
# TUDO AQUI PRECISA DE CONFERÊNCIA contra a documentação do CNES.

# O PF do CE 2026-08 mostrou que VINCULAC tem SEIS dígitos e é hierárquico
# ("010101", "080400"): os dois primeiros são a família. Qualquer rótulo aqui
# é palpite — a decodificação boa vem do .cnv oficial (ver cnes_cnv.py).
ROTULOS_VINCULO: dict[str, str] = {}

# Famílias observadas e sua relação exata com as flags do próprio arquivo,
# conferida sobre os 76.227 vínculos de enfermagem do CE em 2026-08:
#   01xxxx = 50.590 vínculos = exatamente os de VINCUL_C = 1
#   02xxxx =    782 vínculos = exatamente os de VINCUL_A = 1
#   05..10 = 24.855 vínculos = os que NÃO têm nenhuma flag ligada,
#            e dentro deles a família 08xxxx sozinha tem 24.392 (32,0%)
FAMILIA_CONTRATADO = "01"
FAMILIA_AUTONOMO = "02"

# Códigos que aparecem no PF e que o TAB_CNES NÃO documenta. Lista explícita,
# com o motivo, para não virar silêncio: qualquer código novo sem rótulo que
# não esteja aqui faz o teste de dados reais falhar.
VINCULOS_SEM_ROTULO_OFICIAL = {
    "080701": "não consta no VINCULO.dbf (58 códigos) nem no Vinculo.cnv (3); "
              "a família 08 documenta os subtipos 01 a 06, e não o 07. "
              "22 vínculos de enfermagem no CE em 2026-08",
}

MARCA_NAO_DOCUMENTADO = "(código não documentado no TAB_CNES)"


def partes_do_vinculo(valor) -> tuple[str, str, str]:
    """"080701" -> ("08", "07", "01"): família, tipo e subtipo."""
    texto = "" if valor is None or valor != valor else str(valor).strip()
    texto = texto.zfill(6) if texto.isdigit() and len(texto) < 6 else texto
    return texto[:2], texto[2:4], texto[4:6]


def e_vinculo_sem_rotulo_oficial(valor) -> bool:
    texto = "" if valor is None or valor != valor else str(valor).strip()
    return texto in VINCULOS_SEM_ROTULO_OFICIAL


def motivo_sem_rotulo(valor) -> str:
    texto = "" if valor is None or valor != valor else str(valor).strip()
    return VINCULOS_SEM_ROTULO_OFICIAL.get(texto, "")


def _primeiro_segmento(rotulo: str) -> str:
    return str(rotulo).split("/")[0].strip()


def _segmento(rotulo: str, indice: int) -> str:
    partes = [p.strip() for p in str(rotulo).split("/")]
    return partes[indice] if len(partes) > indice else ""


def rotulo_vinculo_por_hierarquia(valor, tabela) -> str | None:
    """Monta o rótulo com as partes do código que a tabela documenta.

    O VINCULAC é hierárquico, então um código sem linha própria ainda pode
    ter família e tipo documentados em outro código irmão. É o caso de
    080701: a família 08 (INTERMEDIADO) está em sete códigos, o subtipo 07
    em nenhum. Melhor dizer "08 INTERMEDIADO / 07 (subtipo não documentado)"
    do que "sem rótulo" — e muito melhor do que inventar um nome.
    """
    if tabela is None:
        return None
    familia, tipo, _sub = partes_do_vinculo(valor)
    if not familia:
        return None

    rotulo_familia = ""
    for codigo, rotulo in tabela.rotulos.items():
        if codigo.startswith(familia) and len(codigo) == 6:
            rotulo_familia = _primeiro_segmento(rotulo)
            break
    if not rotulo_familia:
        return None

    irmao = tabela.busca(f"{familia}{tipo}00")
    rotulo_tipo = _segmento(irmao, 1) if irmao else ""
    if not rotulo_tipo:
        for codigo, rotulo in tabela.rotulos.items():
            if codigo.startswith(familia + tipo) and len(codigo) == 6:
                rotulo_tipo = _segmento(rotulo, 1)
                break

    if not rotulo_tipo:
        rotulo_tipo = f"{tipo} (subtipo não documentado)"
    return f"{rotulo_familia} / {rotulo_tipo} {MARCA_NAO_DOCUMENTADO}"


def familia_vinculo(valor) -> str:
    texto = "" if valor is None or valor != valor else str(valor).strip()
    return texto[:2] if len(texto) >= 2 else ""


def rotulo_vinculo(valor, tabela=None) -> str:
    """Rótulo do código de vínculo, com a origem implícita na forma.

    Três saídas possíveis: o rótulo oficial, um rótulo montado pela
    hierarquia e marcado como não documentado, ou o aviso de que não há
    tabela. Em nenhum caso um nome inventado.
    """
    texto = "" if valor is None or valor != valor else str(valor).strip()
    if not texto:
        return "(em branco)"
    if tabela is not None:
        oficial = tabela.busca(texto)
        if oficial:
            return oficial
        pela_hierarquia = rotulo_vinculo_por_hierarquia(texto, tabela)
        if pela_hierarquia:
            return pela_hierarquia
        return f"(sem rótulo) {MARCA_NAO_DOCUMENTADO}"
    return "(sem tabela oficial carregada)"


def origem_do_rotulo_de_vinculo(valor, tabela=None) -> str:
    """De onde veio o rótulo: qual arquivo, hierarquia, ou nada."""
    texto = "" if valor is None or valor != valor else str(valor).strip()
    if not texto or tabela is None:
        return "—"
    _rotulo, origem = tabela.busca_com_origem(texto)
    if origem:
        return origem
    if rotulo_vinculo_por_hierarquia(texto, tabela):
        return "hierarquia do código"
    return "—"


def distribuicao_de_vinculo(df: pd.DataFrame, coluna: str,
                            tabela=None) -> pd.DataFrame:
    """Contagem por código de vínculo, com família e rótulo oficial."""
    colunas = ["codigo", "familia", "rotulo", "origem", "vinculos", "pct"]
    if coluna not in df.columns:
        return pd.DataFrame(columns=colunas)
    bruto = df[coluna].astype("object").fillna("").astype(str).str.strip()
    contagem = bruto.value_counts(dropna=False)
    total = int(contagem.sum())
    linhas = [{
        "codigo": codigo if codigo else "(em branco)",
        "familia": familia_vinculo(codigo) or "—",
        "rotulo": rotulo_vinculo(codigo, tabela),
        "origem": origem_do_rotulo_de_vinculo(codigo, tabela),
        "vinculos": int(quantidade),
        "pct": round(quantidade / total * 100, 2) if total else 0.0,
    } for codigo, quantidade in contagem.items()]
    return pd.DataFrame(linhas, columns=colunas)


def tabela_sem_rotulo_oficial(distribuicao: pd.DataFrame) -> pd.DataFrame:
    """Os códigos cujo rótulo não saiu da tabela, com motivo quando conhecido."""
    colunas = ["codigo", "familia", "rotulo", "origem", "vinculos", "pct",
               "motivo"]
    if distribuicao.empty or "origem" not in distribuicao.columns:
        return pd.DataFrame(columns=colunas)
    fora = distribuicao[
        distribuicao["origem"].isin(["hierarquia do código", "—"])
        & (distribuicao["codigo"] != "(em branco)")
    ].copy()
    if fora.empty:
        return pd.DataFrame(columns=colunas)
    fora["motivo"] = fora["codigo"].map(
        lambda c: motivo_sem_rotulo(c) or "NÃO ESPERADO — acrescente a "
                                          "VINCULOS_SEM_ROTULO_OFICIAL")
    return (fora[colunas].sort_values("vinculos", ascending=False)
            .reset_index(drop=True))


def rotulo_da_familia_de_vinculo(familia: str, tabela) -> str | None:
    """Só o nível da família: "08 INTERMEDIADO", nunca com o subtipo.

    O rótulo do VINCULO.dbf é hierárquico e separado por "/", então o
    primeiro segmento é a família. Pegar o rótulo inteiro de um código
    qualquer da família mostrava o subtipo dele — a família 08 aparecia como
    "08 INTERMEDIADO / 06 COOPERADO", que é só um dos sete subtipos dela.
    """
    if tabela is None or not familia:
        return None
    # a linha xx0000 é a da própria família, quando existe
    propria = tabela.busca(f"{familia}0000")
    if propria:
        return _primeiro_segmento(propria)
    for codigo, rotulo in tabela.rotulos.items():
        if codigo.startswith(familia) and len(codigo) == 6:
            return _primeiro_segmento(rotulo)
    return None


def distribuicao_por_familia_de_vinculo(df: pd.DataFrame, coluna: str,
                                        tabela=None) -> pd.DataFrame:
    """Agrupa pelos dois primeiros dígitos de VINCULAC."""
    colunas = ["familia", "rotulo_da_familia", "vinculos", "pct"]
    if coluna not in df.columns:
        return pd.DataFrame(columns=colunas)
    familias = df[coluna].map(familia_vinculo).replace("", "(em branco)")
    contagem = familias.value_counts()
    total = int(contagem.sum())
    linhas = []
    for familia, quantidade in contagem.items():
        rotulo = "—"
        if tabela is not None and familia != "(em branco)":
            rotulo = rotulo_da_familia_de_vinculo(familia, tabela) or "—"
        linhas.append({
            "familia": familia,
            "rotulo_da_familia": rotulo,
            "vinculos": int(quantidade),
            "pct": round(quantidade / total * 100, 2) if total else 0.0,
        })
    return pd.DataFrame(linhas, columns=colunas)


def confere_familias_contra_flags(df: pd.DataFrame,
                                  mapa: dict[str, str | None]) -> pd.DataFrame:
    """Verificação de consistência do arquivo contra ele mesmo.

    No CE 2026-08 a família 01 coincide exatamente com VINCUL_C = 1 e a 02
    com VINCUL_A = 1. Se isso valer em outra competência, a leitura das
    famílias está certa; se não valer, há algo a entender antes de
    interpretar qualquer número.
    """
    coluna_vinculo = mapa.get("vinculo")
    linhas = []
    if not coluna_vinculo or coluna_vinculo not in df.columns:
        return pd.DataFrame(columns=["familia", "flag", "vinculos_na_familia",
                                     "vinculos_com_flag", "confere"])
    familias = df[coluna_vinculo].map(familia_vinculo)
    for familia, papel in ((FAMILIA_CONTRATADO, "vinculo_contratado"),
                           (FAMILIA_AUTONOMO, "vinculo_autonomo")):
        coluna_flag = mapa.get(papel)
        na_familia = int((familias == familia).sum())
        if not coluna_flag or coluna_flag not in df.columns:
            linhas.append({"familia": familia, "flag": "— AUSENTE —",
                           "vinculos_na_familia": na_familia,
                           "vinculos_com_flag": None, "confere": None})
            continue
        ligada = df[coluna_flag].astype("object").fillna("").astype(str).str.strip()
        com_flag = int((ligada == "1").sum())
        linhas.append({"familia": familia, "flag": coluna_flag,
                       "vinculos_na_familia": na_familia,
                       "vinculos_com_flag": com_flag,
                       "confere": na_familia == com_flag})
    return pd.DataFrame(linhas)


# --------------------------------------------------------------------------
# Carga horária
# --------------------------------------------------------------------------

COLUNAS_DE_HORAS = ["horas_ambulatorial", "horas_hospitalar", "horas_outras"]

LIMITES_CARGA = [-0.01, 0, 11, 19, 29, 39, 44, 59, float("inf")]
ROTULOS_CARGA = ["zero", "1 a 11h", "12 a 19h", "20 a 29h", "30 a 39h",
                 "40 a 44h", "45 a 59h", "60h ou mais"]


def para_numero(serie: pd.Series) -> pd.Series:
    """Horas vindas de DBF chegam como texto, às Vezes com vírgula."""
    texto = (serie.astype("object").fillna("").astype(str).str.strip()
             .str.replace(",", ".", regex=False))
    texto = texto.where(texto != "", other=pd.NA)
    return pd.to_numeric(texto, errors="coerce")


def carga_horaria_total(df: pd.DataFrame,
                        mapa: dict[str, str | None]) -> pd.Series:
    """Soma das colunas de hora que existirem no arquivo.

    Nulo em todas devolve nulo; nulo em algumas conta como zero naquela
    parcela, senão um profissional só ambulatorial ficaria sem jornada.
    """
    presentes = [mapa.get(papel) for papel in COLUNAS_DE_HORAS]
    presentes = [coluna for coluna in presentes if coluna and coluna in df.columns]
    if not presentes:
        return pd.Series([pd.NA] * len(df), index=df.index, dtype="Float64")
    numeros = pd.DataFrame({c: para_numero(df[c]) for c in presentes})
    total = numeros.sum(axis=1, min_count=1)
    return total.astype("Float64")


def faixas_de_carga(total: pd.Series) -> pd.DataFrame:
    """Distribuição da jornada semanal em faixas."""
    faixas = pd.cut(total.astype("float"), bins=LIMITES_CARGA,
                    labels=ROTULOS_CARGA)
    contagem = faixas.value_counts().reindex(ROTULOS_CARGA).fillna(0).astype(int)
    sem_informacao = int(total.isna().sum())
    linhas = [{"faixa": faixa, "vinculos": int(quantidade)}
              for faixa, quantidade in contagem.items()]
    linhas.append({"faixa": "sem informação", "vinculos": sem_informacao})
    return pd.DataFrame(linhas, columns=["faixa", "vinculos"])


# --------------------------------------------------------------------------
# Profissionais distintos e vínculos por profissional
# --------------------------------------------------------------------------


def resumo_de_vinculos(df: pd.DataFrame, coluna_id: str | None) -> dict:
    """Quantos profissionais distintos e quantos vínculos cada um tem.

    Sem identificador no arquivo, devolve o que dá para saber e diz
    explicitamente que o resto não é calculável — nunca chuta.
    """
    total_vinculos = int(len(df))
    if not coluna_id or coluna_id not in df.columns:
        return {
            "vinculos": total_vinculos,
            "profissionais_distintos": None,
            "vinculos_por_profissional": None,
            "distribuicao": pd.DataFrame(columns=["vinculos_do_profissional",
                                                  "profissionais"]),
            "observacao": (
                "Sem coluna identificadora de profissional no arquivo: não é "
                "possível contar profissionais distintos nem vínculos por "
                "profissional. Cada linha é um vínculo."
            ),
        }

    chave = df[coluna_id].astype("object").fillna("").astype(str).str.strip()
    validos = chave[chave != ""]
    distintos = int(validos.nunique())
    por_profissional = validos.value_counts()
    distribuicao = (
        por_profissional.value_counts().sort_index()
        .rename_axis("vinculos_do_profissional")
        .reset_index(name="profissionais")
    )
    return {
        "vinculos": total_vinculos,
        "vinculos_com_identificador": int(len(validos)),
        "profissionais_distintos": distintos,
        "vinculos_por_profissional": (
            round(len(validos) / distintos, 3) if distintos else None),
        "max_vinculos_de_um_profissional": (
            int(por_profissional.max()) if distintos else 0),
        "distribuicao": distribuicao,
        "observacao": (
            f"Identificador usado: {coluna_id}. Linhas sem identificador "
            f"ficam fora da contagem de distintos "
            f"({total_vinculos - len(validos)} linha(s))."
        ),
    }


# --------------------------------------------------------------------------
# Jornada por PROFISSIONAL (soma de todos os vínculos da mesma pessoa)
# --------------------------------------------------------------------------
# A faixa por vínculo e a faixa por profissional respondem perguntas
# diferentes. Um técnico com três vínculos de 40h aparece três vezes na faixa
# "40 a 44h" por vínculo, e uma vez em "acima de 80h" por profissional.

LIMITES_JORNADA_PESSOA = [-0.01, 40, 60, 80, float("inf")]
ROTULOS_JORNADA_PESSOA = ["até 40h", "41 a 60h", "61 a 80h", "acima de 80h"]


def jornada_por_profissional(df: pd.DataFrame, coluna_id: str,
                             mapa: dict[str, str | None]) -> pd.DataFrame:
    """Uma linha por profissional: horas somadas e número de vínculos."""
    colunas = ["vinculos", "horas_semana"]
    if not coluna_id or coluna_id not in df.columns:
        return pd.DataFrame(columns=colunas)
    trabalho = df.copy()
    trabalho["_id"] = (trabalho[coluna_id].astype("object").fillna("")
                       .astype(str).str.strip())
    trabalho = trabalho[trabalho["_id"] != ""]
    if trabalho.empty:
        return pd.DataFrame(columns=colunas)
    trabalho["_horas"] = carga_horaria_total(trabalho, mapa)
    agrupado = trabalho.groupby("_id").agg(
        vinculos=("_id", "size"),
        horas_semana=("_horas", lambda s: s.sum(min_count=1)),
    )
    # o índice é o identificador: sai fora para não circular por engano
    return agrupado.reset_index(drop=True)[colunas]


def faixas_de_jornada_por_profissional(por_pessoa: pd.DataFrame) -> pd.DataFrame:
    colunas = ["faixa", "profissionais", "pct"]
    if por_pessoa.empty:
        return pd.DataFrame(columns=colunas)
    horas = pd.to_numeric(por_pessoa["horas_semana"], errors="coerce")
    faixas = pd.cut(horas.astype("float"), bins=LIMITES_JORNADA_PESSOA,
                    labels=ROTULOS_JORNADA_PESSOA)
    contagem = (faixas.value_counts().reindex(ROTULOS_JORNADA_PESSOA)
                .fillna(0).astype(int))
    sem_informacao = int(horas.isna().sum())
    total = int(contagem.sum()) + sem_informacao
    linhas = [{"faixa": faixa, "profissionais": int(quantidade),
               "pct": round(quantidade / total * 100, 2) if total else 0.0}
              for faixa, quantidade in contagem.items()]
    linhas.append({
        "faixa": "sem informação", "profissionais": sem_informacao,
        "pct": round(sem_informacao / total * 100, 2) if total else 0.0})
    return pd.DataFrame(linhas, columns=colunas)


def jornada_por_numero_de_vinculos(por_pessoa: pd.DataFrame,
                                   maximo: int = 5) -> pd.DataFrame:
    """Cruza o número de vínculos com a jornada somada.

    Acima de `maximo` vínculos tudo cai numa faixa só: a cauda é pequena e
    fica ilegível linha por linha.
    """
    colunas = ["vinculos", "profissionais", "horas_medianas",
               "horas_medias", "horas_maximas"]
    if por_pessoa.empty:
        return pd.DataFrame(columns=colunas)
    trabalho = por_pessoa.copy()
    trabalho["_faixa"] = trabalho["vinculos"].clip(upper=maximo + 1)
    linhas = []
    for faixa, grupo in trabalho.groupby("_faixa", sort=True):
        horas = pd.to_numeric(grupo["horas_semana"], errors="coerce").dropna()
        linhas.append({
            "vinculos": (f"{maximo + 1} ou mais" if faixa == maximo + 1
                         else str(int(faixa))),
            "profissionais": int(len(grupo)),
            "horas_medianas": round(float(horas.median()), 1) if len(horas) else None,
            "horas_medias": round(float(horas.mean()), 1) if len(horas) else None,
            "horas_maximas": round(float(horas.max()), 1) if len(horas) else None,
        })
    return pd.DataFrame(linhas, columns=colunas)


# --------------------------------------------------------------------------
# Ligação CNES -> Receita (base de CNPJ do projeto)
# --------------------------------------------------------------------------

VALOR_PESSOA_JURIDICA = "3"   # PF_PJ: 1 = pessoa física, 3 = pessoa jurídica
TAMANHO_CNPJ = 14


def so_digitos(valor) -> str:
    if valor is None or valor != valor:
        return ""
    return re.sub(r"[^0-9]", "", str(valor))


def e_cnpj(valor) -> bool:
    """14 dígitos. CPF tem 11, então o tamanho já separa os dois casos."""
    return len(so_digitos(valor)) == TAMANHO_CNPJ


def estabelecimentos_pj(df: pd.DataFrame,
                        mapa: dict[str, str | None]) -> pd.DataFrame:
    """Um por estabelecimento PJ do PF, com o CNPJ de 14 dígitos e contagens.

    O CNPJ fica numa coluna do resultado porque é a chave do cruzamento —
    quem imprime é que não pode mostrá-lo.

    ATENÇÃO ao que esta chave significa: `CPF_CNPJ` é o CNPJ do
    ESTABELECIMENTO DE SAÚDE onde a pessoa atende, não de quem a emprega. O
    CNES é um cadastro de estabelecimentos e o arquivo de profissionais é um
    anexo dele: ninguém entra no CNES por conta própria, só porque um
    estabelecimento o declarou.

    Logo, cruzar por aqui responde "esta empresa é um estabelecimento de
    saúde cadastrado?" e NÃO "esta empresa emprega enfermeiros?". Para a
    segunda pergunta veja `por_mantenedora`.
    """
    return por_chave_de_cnpj(df, mapa, "cpf_cnpj_estabelecimento")


def por_mantenedora(df: pd.DataFrame,
                    mapa: dict[str, str | None]) -> pd.DataFrame:
    """Um por CNPJ de MANTENEDORA do estabelecimento.

    A mantenedora é quem mantém o estabelecimento — mais perto do
    empregador que o `CPF_CNPJ`, ainda que não seja o vínculo trabalhista.
    É por aqui que uma empresa interposta teria chance de aparecer, se
    aparecer em algum lugar do CNES.
    """
    return por_chave_de_cnpj(df, mapa, "cnpj_mantenedora", filtrar_pj=False)


def por_chave_de_cnpj(df: pd.DataFrame, mapa: dict[str, str | None],
                      papel: str, filtrar_pj: bool = True) -> pd.DataFrame:
    """Agrupa o PF por um CNPJ de 14 dígitos, qualquer que seja o papel dele."""
    colunas = ["cnpj", "vinculos", "profissionais"]
    coluna_cnpj = mapa.get(papel)
    coluna_pfpj = mapa.get("pf_ou_pj") if filtrar_pj else None
    coluna_id = mapa.get("identificador_profissional")
    if not coluna_cnpj or coluna_cnpj not in df.columns:
        return pd.DataFrame(columns=colunas)

    trabalho = df.copy()
    if coluna_pfpj and coluna_pfpj in trabalho.columns:
        marca = (trabalho[coluna_pfpj].astype("object").fillna("")
                 .astype(str).str.strip())
        trabalho = trabalho[marca == VALOR_PESSOA_JURIDICA]
    trabalho["_cnpj"] = trabalho[coluna_cnpj].map(so_digitos)
    trabalho = trabalho[trabalho["_cnpj"].str.len() == TAMANHO_CNPJ]
    if trabalho.empty:
        return pd.DataFrame(columns=colunas)

    if coluna_id and coluna_id in trabalho.columns:
        agrupado = trabalho.groupby("_cnpj").agg(
            vinculos=("_cnpj", "size"),
            profissionais=(coluna_id, "nunique"))
    else:
        agrupado = trabalho.groupby("_cnpj").agg(vinculos=("_cnpj", "size"))
        agrupado["profissionais"] = pd.NA
    return agrupado.reset_index().rename(columns={"_cnpj": "cnpj"})[colunas]


def liga_com_receita(pj_do_cnes: pd.DataFrame,
                     receita: pd.DataFrame) -> pd.DataFrame:
    """Junta os estabelecimentos PJ do CNES com a base de CNPJ do projeto.

    `receita` precisa de `cnpj_completo`; usa natureza jurídica, situação
    cadastral e UF quando existirem.
    """
    if pj_do_cnes.empty:
        return pd.DataFrame(columns=list(pj_do_cnes.columns) + ["_merge"])
    lado_receita = receita.copy()
    lado_receita["cnpj"] = lado_receita["cnpj_completo"].map(so_digitos)
    colunas = ["cnpj"]
    for extra in ("natureza_juridica", "natureza_juridica_descricao",
                  "situacao_cadastral_descricao", "uf", "municipio_descricao",
                  "porte_empresa_descricao", "tipo_vinculo_cnae"):
        if extra in lado_receita.columns:
            colunas.append(extra)
    lado_receita = lado_receita[colunas].drop_duplicates(subset="cnpj")
    return pj_do_cnes.merge(lado_receita, on="cnpj", how="outer", indicator=True)


def resumo_da_ligacao(ligado: pd.DataFrame) -> dict:
    """Contagens dos dois lados do cruzamento. Nenhum CNPJ individual."""
    if ligado.empty:
        return {"cnes_pj": 0, "casados": 0, "so_no_cnes": 0, "so_na_receita": 0}
    so_cnes = ligado[ligado["_merge"] == "left_only"]
    so_receita = ligado[ligado["_merge"] == "right_only"]
    casados = ligado[ligado["_merge"] == "both"]
    return {
        "cnes_pj": len(so_cnes) + len(casados),
        "receita": len(so_receita) + len(casados),
        "casados": len(casados),
        "so_no_cnes": len(so_cnes),
        "so_na_receita": len(so_receita),
        "pct_cnes_casado": (round(len(casados) / (len(so_cnes) + len(casados)) * 100, 2)
                            if (len(so_cnes) + len(casados)) else 0.0),
        "pct_receita_casado": (round(len(casados) / (len(so_receita) + len(casados)) * 100, 2)
                               if (len(so_receita) + len(casados)) else 0.0),
        "vinculos_casados": int(casados["vinculos"].fillna(0).sum()),
    }


def natureza_dos_casados(ligado: pd.DataFrame, top: int = 15) -> pd.DataFrame:
    """Natureza jurídica (na Receita) dos estabelecimentos que casaram."""
    colunas = ["natureza_juridica", "descricao", "estabelecimentos",
               "vinculos", "e_scp"]
    if ligado.empty or "natureza_juridica" not in ligado.columns:
        return pd.DataFrame(columns=colunas)
    from cnpj_layout import NATUREZA_SCP, e_scp as _e_scp

    casados = ligado[ligado["_merge"] == "both"].copy()
    if casados.empty:
        return pd.DataFrame(columns=colunas)
    casados["_descricao"] = casados.get(
        "natureza_juridica_descricao",
        pd.Series(index=casados.index, dtype="object"))
    agrupado = (casados.groupby("natureza_juridica", as_index=False)
                .agg(descricao=("_descricao", "first"),
                     estabelecimentos=("cnpj", "size"),
                     vinculos=("vinculos", "sum")))
    agrupado["e_scp"] = [
        _e_scp(c, d) for c, d in zip(agrupado["natureza_juridica"],
                                     agrupado["descricao"])]
    agrupado["vinculos"] = agrupado["vinculos"].fillna(0).astype("int64")
    assert NATUREZA_SCP  # o código da SCP vem de cnpj_layout, conferido antes
    return (agrupado.sort_values("vinculos", ascending=False)
            .head(top).reset_index(drop=True)[colunas])


def vinculo_por_natureza(df_enf: pd.DataFrame, mapa: dict[str, str | None],
                         tabela_natureza=None, top: int = 12) -> pd.DataFrame:
    """Vínculos de enfermagem por natureza jurídica, direto do CNES."""
    colunas = ["nat_jur", "rotulo", "vinculos", "pct"]
    coluna = mapa.get("natureza_juridica")
    if not coluna or coluna not in df_enf.columns:
        return pd.DataFrame(columns=colunas)
    bruto = (df_enf[coluna].astype("object").fillna("")
             .astype(str).str.strip().replace("", "(em branco)"))
    contagem = bruto.value_counts()
    total = int(contagem.sum())
    linhas = []
    for codigo, quantidade in contagem.items():
        rotulo = "—"
        if tabela_natureza is not None and codigo != "(em branco)":
            rotulo = tabela_natureza.busca(codigo) or "(sem rótulo na tabela)"
        linhas.append({"nat_jur": codigo, "rotulo": rotulo,
                       "vinculos": int(quantidade),
                       "pct": round(quantidade / total * 100, 2) if total else 0.0})
    return pd.DataFrame(linhas, columns=colunas).head(top)


def cruza_vinculo_e_natureza(df_enf: pd.DataFrame, mapa: dict[str, str | None],
                             top_naturezas: int = 8) -> pd.DataFrame:
    """Tabela família de vínculo × natureza jurídica, em contagem de vínculos."""
    coluna_vinculo = mapa.get("vinculo")
    coluna_natureza = mapa.get("natureza_juridica")
    if not coluna_vinculo or not coluna_natureza:
        return pd.DataFrame()
    if coluna_vinculo not in df_enf.columns or coluna_natureza not in df_enf.columns:
        return pd.DataFrame()
    trabalho = pd.DataFrame({
        "familia": df_enf[coluna_vinculo].map(familia_vinculo).replace("", "—"),
        "nat_jur": (df_enf[coluna_natureza].astype("object").fillna("")
                    .astype(str).str.strip().replace("", "—")),
    })
    maiores = trabalho["nat_jur"].value_counts().head(top_naturezas).index
    recorte = trabalho[trabalho["nat_jur"].isin(maiores)]
    return pd.crosstab(recorte["familia"], recorte["nat_jur"])


# --------------------------------------------------------------------------
# Conferência do filtro de CBO contra a tabela oficial
# --------------------------------------------------------------------------

import unicodedata as _unicodedata  # noqa: E402


def _sem_acento(texto: str) -> str:
    bruto = _unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in bruto if not _unicodedata.combining(c)).lower()


def menciona_enfermagem(rotulo) -> bool:
    """O rótulo oficial fala de enfermagem?

    É o critério objetivo para decidir se um código da família 2235/3222
    deve continuar no filtro: quem decide é a descrição oficial, não eu.
    """
    if rotulo is None or rotulo != rotulo:
        return False
    return "enferm" in _sem_acento(rotulo)


def avalia_filtro_cbo(contagem: pd.DataFrame, tabela_cbo=None) -> pd.DataFrame:
    """Para cada CBO da família 2235/3222: rótulo oficial e veredito.

    "REVISAR" não quer dizer "tirar": quer dizer que o rótulo oficial não
    fala de enfermagem e a decisão é sua, com o número de vínculos à vista.
    """
    colunas = ["cbo", "vinculos", "rotulo_oficial", "origem",
               "menciona_enfermagem", "veredito"]
    if contagem.empty:
        return pd.DataFrame(columns=colunas)
    da_familia = contagem[contagem["classe"] != CLASSE_FORA]
    linhas = []
    for _i, linha in da_familia.iterrows():
        codigo = linha["cbo"]
        oficial = tabela_cbo.busca(codigo) if tabela_cbo is not None else None
        if oficial:
            rotulo, origem = oficial, "oficial (TAB_CNES)"
        elif codigo in ROTULOS_CBO:
            rotulo, origem = ROTULOS_CBO[codigo], ORIGEM_COPIA
        else:
            rotulo, origem = "(sem rótulo na tabela)", "—"
        # a cópia veio da tabela oficial, então dá para julgar com ela também
        fala = menciona_enfermagem(rotulo) if origem != "—" else None
        if codigo in CBOS_EXCLUIDOS:
            veredito = "EXCLUÍDO do recorte"
        elif fala is None:
            veredito = "sem rótulo — não dá para decidir"
        elif fala:
            veredito = "no recorte"
        else:
            veredito = "REVISAR — rótulo oficial não menciona enfermagem"
        linhas.append({
            "cbo": codigo,
            "vinculos": int(linha["vinculos"]),
            "rotulo_oficial": rotulo,
            "origem": origem,
            "menciona_enfermagem": fala,
            "veredito": veredito,
        })
    return (pd.DataFrame(linhas, columns=colunas)
            .sort_values("vinculos", ascending=False).reset_index(drop=True))


# --------------------------------------------------------------------------
# Municípios
# --------------------------------------------------------------------------


def tabela_de_excluidos(contagem: pd.DataFrame, tabela_cbo=None) -> pd.DataFrame:
    """Os CBOs excluídos que aparecem no arquivo, com rótulo e motivo.

    Serve para o relatório mostrar o que ficou de fora e quanto isso pesa —
    exclusão silenciosa é pior que inclusão errada.
    """
    colunas = ["cbo", "rotulo_oficial", "origem", "motivo", "vinculos", "pct"]
    if contagem.empty:
        return pd.DataFrame(columns=colunas)
    excluidos = contagem[contagem["classe"] == CLASSE_EXCLUIDA]
    if excluidos.empty:
        return pd.DataFrame(columns=colunas)
    linhas = []
    for _i, linha in excluidos.iterrows():
        codigo = linha["cbo"]
        oficial = tabela_cbo.busca(codigo) if tabela_cbo is not None else None
        if oficial:
            rotulo, origem = oficial, "oficial (TAB_CNES)"
        elif codigo in ROTULOS_CBO:
            rotulo, origem = ROTULOS_CBO[codigo], ORIGEM_COPIA
        else:
            rotulo, origem = "(sem rótulo na tabela)", "—"
        linhas.append({
            "cbo": codigo, "rotulo_oficial": rotulo, "origem": origem,
            "motivo": motivo_da_exclusao(codigo),
            "vinculos": int(linha["vinculos"]), "pct": float(linha["pct"]),
        })
    return (pd.DataFrame(linhas, columns=colunas)
            .sort_values("vinculos", ascending=False).reset_index(drop=True))


def top_municipios(df: pd.DataFrame, coluna: str, tabela_municipio=None,
                   top: int = 10) -> pd.DataFrame:
    """Municípios com mais vínculos, com nome quando a tabela existir."""
    colunas = ["codigo_ibge", "municipio", "vinculos", "pct"]
    if coluna not in df.columns:
        return pd.DataFrame(columns=colunas)
    contagem = df[coluna].astype("object").fillna("").astype(str).str.strip()
    contagem = contagem[contagem != ""].value_counts()
    total = int(contagem.sum())
    linhas = []
    for codigo, quantidade in contagem.head(top).items():
        nome = "—"
        if tabela_municipio is not None:
            # a tabela do TabWin costuma usar o código de 6 dígitos; tenta
            # também sem o dígito verificador, que algumas trazem com 7
            nome = (tabela_municipio.busca(codigo)
                    or tabela_municipio.busca(str(codigo)[:6])
                    or "(sem rótulo na tabela)")
        linhas.append({"codigo_ibge": codigo, "municipio": nome,
                       "vinculos": int(quantidade),
                       "pct": round(quantidade / total * 100, 2) if total else 0.0})
    return pd.DataFrame(linhas, columns=colunas)


def contagem_com_rotulo(df: pd.DataFrame, coluna: str, tabela=None,
                        top: int | None = None) -> pd.DataFrame:
    """Contagem de uma coluna de código, com o rótulo oficial ao lado.

    Genérica de propósito: serve para TP_UNID, esfera, gestão e qualquer
    outro domínio que o TAB_CNES cubra.
    """
    colunas = ["codigo", "rotulo", "vinculos", "pct"]
    if coluna not in df.columns:
        return pd.DataFrame(columns=colunas)
    bruto = (df[coluna].astype("object").fillna("")
             .astype(str).str.strip().replace("", "(em branco)"))
    contagem = bruto.value_counts()
    total = int(contagem.sum())
    linhas = []
    for codigo, quantidade in contagem.items():
        rotulo = "—"
        if tabela is not None and codigo != "(em branco)":
            rotulo = tabela.busca(codigo) or "(sem rótulo na tabela)"
        linhas.append({"codigo": codigo, "rotulo": rotulo,
                       "vinculos": int(quantidade),
                       "pct": round(quantidade / total * 100, 2) if total else 0.0})
    tabela_final = pd.DataFrame(linhas, columns=colunas)
    return tabela_final if top is None else tabela_final.head(top)


def cobertura_da_tabela(df: pd.DataFrame, coluna: str, tabela) -> tuple[float, list[str]]:
    """Que fração dos valores da coluna a tabela consegue decodificar.

    Devolve (percentual, valores não cobertos). Serve para descobrir que uma
    tabela foi apontada para a coluna errada em vez de encher o relatório de
    "(sem rótulo na tabela)".
    """
    if coluna not in df.columns or tabela is None:
        return 0.0, []
    valores = (df[coluna].astype("object").fillna("")
               .astype(str).str.strip())
    valores = valores[valores != ""]
    if valores.empty:
        return 0.0, []
    distintos = list(pd.unique(valores))
    cobertos = {v for v in distintos if tabela.busca(v) is not None}
    atendidos = int(valores.isin(cobertos).sum())
    nao_cobertos = sorted(v for v in distintos if v not in cobertos)
    return round(atendidos / len(valores) * 100, 2), nao_cobertos


def melhor_tabela_para_coluna(df: pd.DataFrame, coluna: str,
                              tabelas: dict) -> list[tuple[str, float]]:
    """Papéis cujas tabelas decodificam a coluna, do melhor para o pior.

    Só os que cobrem algo. Com isto o relatório consegue dizer "a tabela
    apontada não serve, mas esta outra cobre 100%" em vez de só reclamar.
    """
    resultado = []
    for papel, tabela in (tabelas or {}).items():
        if tabela is None:
            continue
        cobertura, _fora = cobertura_da_tabela(df, coluna, tabela)
        if cobertura > 0:
            resultado.append((papel, cobertura))
    return sorted(resultado, key=lambda par: par[1], reverse=True)


def coluna_tem_dado(df: pd.DataFrame, coluna: str | None) -> bool:
    """False para coluna ausente ou 100% vazia (o PF tem várias assim)."""
    if not coluna or coluna not in df.columns:
        return False
    return preenchimento_do_campo(df[coluna]) > 0


# --------------------------------------------------------------------------
# Comparação entre UFs: intermediação, natureza jurídica e SCP
# --------------------------------------------------------------------------


def resumo_de_intermediacao(df_enf: pd.DataFrame, mapa: dict[str, str | None],
                            codigos_destacados=("080400", "080600")) -> dict:
    """Quanto do recorte é vínculo intermediado (família 08), e de que tipo.

    `codigos_destacados` sai separado porque no CE dois códigos respondem por
    quase toda a família: 080400 (celetista via terceira) e 080600
    (cooperado).
    """
    coluna = mapa.get("vinculo")
    total = int(len(df_enf))
    resultado = {"vinculos": total, "intermediados": 0, "pct_intermediado": 0.0}
    for codigo in codigos_destacados:
        resultado[f"cod_{codigo}"] = 0
        resultado[f"pct_{codigo}"] = 0.0
    if not coluna or coluna not in df_enf.columns or total == 0:
        return resultado

    codigos = (df_enf[coluna].astype("object").fillna("")
               .astype(str).str.strip())
    familias = codigos.map(familia_vinculo)
    intermediados = int((familias == "08").sum())
    resultado["intermediados"] = intermediados
    resultado["pct_intermediado"] = round(intermediados / total * 100, 2)
    for codigo in codigos_destacados:
        quantos = int((codigos == codigo).sum())
        resultado[f"cod_{codigo}"] = quantos
        resultado[f"pct_{codigo}"] = round(quantos / total * 100, 2)
    return resultado


def onde_o_intermediado_se_concentra(df_enf: pd.DataFrame,
                                     mapa: dict[str, str | None],
                                     tabela_natureza=None,
                                     top: int = 8) -> pd.DataFrame:
    """Natureza jurídica das linhas da família 08, com o peso dela em cada uma.

    Responde "onde está o terço intermediado": a coluna `pct_na_natureza`
    diz, dentro de cada natureza jurídica, quanto dos vínculos é da família
    08 — o que é diferente de dizer quanto do total intermediado está ali.
    """
    colunas = ["nat_jur", "rotulo", "vinculos_total", "intermediados",
               "pct_na_natureza", "pct_do_intermediado"]
    coluna_vinculo = mapa.get("vinculo")
    coluna_natureza = mapa.get("natureza_juridica")
    if (not coluna_vinculo or not coluna_natureza
            or coluna_vinculo not in df_enf.columns
            or coluna_natureza not in df_enf.columns or df_enf.empty):
        return pd.DataFrame(columns=colunas)

    trabalho = pd.DataFrame({
        "nat_jur": (df_enf[coluna_natureza].astype("object").fillna("")
                    .astype(str).str.strip().replace("", "(em branco)")),
        "_inter": df_enf[coluna_vinculo].map(familia_vinculo) == "08",
    })
    total_intermediado = int(trabalho["_inter"].sum())
    agrupado = trabalho.groupby("nat_jur", as_index=False).agg(
        vinculos_total=("_inter", "size"), intermediados=("_inter", "sum"))
    agrupado["intermediados"] = agrupado["intermediados"].astype("int64")
    agrupado["pct_na_natureza"] = [
        round(i / v * 100, 1) if v else 0.0
        for i, v in zip(agrupado["intermediados"], agrupado["vinculos_total"])]
    agrupado["pct_do_intermediado"] = [
        round(i / total_intermediado * 100, 1) if total_intermediado else 0.0
        for i in agrupado["intermediados"]]
    agrupado["rotulo"] = [
        (tabela_natureza.busca(c) or "(sem rótulo na tabela)")
        if tabela_natureza is not None and c != "(em branco)" else "—"
        for c in agrupado["nat_jur"]]
    return (agrupado.sort_values("intermediados", ascending=False)
            .head(top).reset_index(drop=True)[colunas])


def cnpjs_por_natureza(ligado: pd.DataFrame, natureza: str) -> set[str]:
    """CNPJs que casaram e cuja natureza jurídica na Receita é a indicada."""
    if ligado.empty or "natureza_juridica" not in ligado.columns:
        return set()
    casados = ligado[ligado["_merge"] == "both"]
    da_natureza = casados[
        casados["natureza_juridica"].astype("object").fillna("")
        .astype(str).str.strip() == str(natureza)]
    return set(da_natureza["cnpj"].dropna().astype(str))


def recorte_por_cnpj(df_enf: pd.DataFrame, mapa: dict[str, str | None],
                     cnpjs: set[str]) -> pd.DataFrame:
    """Linhas do PF cujo CNPJ de estabelecimento está no conjunto."""
    coluna = mapa.get("cpf_cnpj_estabelecimento")
    if not coluna or coluna not in df_enf.columns or not cnpjs:
        return df_enf.iloc[0:0]
    chave = df_enf[coluna].map(so_digitos)
    return df_enf.loc[chave.isin(cnpjs)].copy()


def scp_sem_vinculo_no_cnes(ligado: pd.DataFrame, natureza: str,
                            so_ativos: bool = True) -> int:
    """Estabelecimentos daquela natureza que estão na Receita e não no CNES."""
    if ligado.empty or "natureza_juridica" not in ligado.columns:
        return 0
    so_receita = ligado[ligado["_merge"] == "right_only"]
    if so_receita.empty:
        return 0
    da_natureza = so_receita[
        so_receita["natureza_juridica"].astype("object").fillna("")
        .astype(str).str.strip() == str(natureza)]
    if so_ativos and "situacao_cadastral_descricao" in da_natureza.columns:
        da_natureza = da_natureza[
            da_natureza["situacao_cadastral_descricao"] == "ATIVA"]
    return int(len(da_natureza))


def resumo_de_municipios(df_enf: pd.DataFrame, mapa: dict[str, str | None],
                         nomes, tabela_municipio=None) -> pd.DataFrame:
    """Contagens dos municípios pedidos, achados pelo nome normalizado.

    Só agregados: vínculos, profissionais distintos, estabelecimentos e a
    distribuição por família de vínculo.
    """
    from cofen import normaliza_nome_municipio

    colunas = ["municipio", "codigo_ibge", "vinculos", "profissionais",
               "estabelecimentos", "intermediados", "pct_intermediado"]
    coluna_municipio = mapa.get("municipio")
    if not coluna_municipio or coluna_municipio not in df_enf.columns:
        return pd.DataFrame(columns=colunas)

    procurados = {normaliza_nome_municipio(n): str(n) for n in nomes}
    if tabela_municipio is None:
        return pd.DataFrame(columns=colunas)

    # nome -> códigos IBGE, pela tabela oficial
    codigos_por_nome: dict[str, list[str]] = {}
    for codigo, rotulo in tabela_municipio.rotulos.items():
        chave = normaliza_nome_municipio(rotulo)
        if chave in procurados:
            codigos_por_nome.setdefault(chave, []).append(codigo)

    coluna_id = mapa.get("identificador_profissional")
    coluna_cnes = mapa.get("estabelecimento")
    coluna_vinculo = mapa.get("vinculo")
    codigos_no_arquivo = (df_enf[coluna_municipio].astype("object")
                          .fillna("").astype(str).str.strip())

    linhas = []
    for chave, nome_pedido in procurados.items():
        codigos = codigos_por_nome.get(chave, [])
        recorte = df_enf.loc[codigos_no_arquivo.isin(codigos)]
        intermediados = 0
        if coluna_vinculo and coluna_vinculo in recorte.columns and len(recorte):
            intermediados = int(
                (recorte[coluna_vinculo].map(familia_vinculo) == "08").sum())
        linhas.append({
            "municipio": nome_pedido,
            "codigo_ibge": ",".join(sorted(codigos)) or "(não achado)",
            "vinculos": int(len(recorte)),
            "profissionais": (int(recorte[coluna_id].nunique())
                              if coluna_id and coluna_id in recorte.columns
                              else 0),
            "estabelecimentos": (int(recorte[coluna_cnes].nunique())
                                 if coluna_cnes and coluna_cnes in recorte.columns
                                 else 0),
            "intermediados": intermediados,
            "pct_intermediado": (round(intermediados / len(recorte) * 100, 1)
                                 if len(recorte) else 0.0),
        })
    return pd.DataFrame(linhas, columns=colunas)


def cruza_terceiro_e_vinculo(df: pd.DataFrame, mapa: dict[str, str | None],
                             tabela_vinculo=None) -> pd.DataFrame:
    """Marca de terceirizado (TERCEIRO) × família de vínculo.

    Serve para conferir se a família 08 (intermediado) e a marca de
    terceirizado contam a mesma coisa. Se contarem, uma confirma a outra; se
    divergirem, há trabalho intermediado que a família 08 não pega — e aí o
    número de intermediação está subestimado.
    """
    colunas = ["terceiro", "familia", "vinculos"]
    coluna_terceiro = mapa.get("terceiro")
    coluna_vinculo = mapa.get("vinculo")
    if (not coluna_terceiro or not coluna_vinculo or df.empty
            or coluna_terceiro not in df.columns
            or coluna_vinculo not in df.columns):
        return pd.DataFrame(columns=colunas)

    def rotulo_familia(codigo):
        familia = familia_vinculo(codigo)
        if not familia:
            return "(sem código)"
        return rotulo_da_familia_de_vinculo(familia, tabela_vinculo) or familia

    trabalho = pd.DataFrame({
        "terceiro": (df[coluna_terceiro].astype("object").fillna("")
                     .astype(str).str.strip().replace("", "(em branco)")),
        "familia": df[coluna_vinculo].map(rotulo_familia),
    })
    return (trabalho.groupby(["terceiro", "familia"], as_index=False)
            .size().rename(columns={"size": "vinculos"})
            .sort_values("vinculos", ascending=False)
            .reset_index(drop=True)[colunas])


def natureza_de_quem_recebe_intermediado(df: pd.DataFrame,
                                         mapa: dict[str, str | None],
                                         tabela_natureza=None,
                                         top: int = 12) -> pd.DataFrame:
    """Em que tipo de estabelecimento o vínculo intermediado acontece.

    Se a intermediação for contratação via empresa interposta, o vínculo
    aparece no estabelecimento ONDE a pessoa atende — hospital, UBS,
    clínica. Esta tabela mostra a natureza jurídica desses locais, que é
    coisa diferente da natureza de quem contratou (o CNES não registra).
    """
    colunas = ["natureza", "rotulo", "intermediados", "pct_do_intermediado"]
    coluna_natureza = mapa.get("natureza_juridica")
    coluna_vinculo = mapa.get("vinculo")
    if (not coluna_natureza or not coluna_vinculo or df.empty
            or coluna_natureza not in df.columns
            or coluna_vinculo not in df.columns):
        return pd.DataFrame(columns=colunas)

    so_inter = df[df[coluna_vinculo].map(familia_vinculo) == "08"]
    if so_inter.empty:
        return pd.DataFrame(columns=colunas)
    contagem = (so_inter[coluna_natureza].astype("object").fillna("")
                .astype(str).str.strip().replace("", "(em branco)")
                .value_counts())
    total = int(contagem.sum())
    tabela = pd.DataFrame({
        "natureza": contagem.index.astype(str),
        "intermediados": contagem.to_numpy().astype("int64")})
    tabela["pct_do_intermediado"] = (tabela["intermediados"] / total
                                     * 100).round(1)
    tabela["rotulo"] = [
        (tabela_natureza.busca(c) or "(sem rótulo na tabela)")
        if tabela_natureza is not None and c != "(em branco)" else "—"
        for c in tabela["natureza"]]
    return tabela.head(top)[colunas]


# --------------------------------------------------------------------------
# Pejotização: como o profissional está inserido no estabelecimento
# --------------------------------------------------------------------------
#
# A pergunta do coordenador — "quantos profissionais de enfermagem nos
# estabelecimentos são pessoa jurídica atuando como pessoa física" — tem
# código próprio no VINCULAC. Não precisa de proxy.
#
# Atenção: a família 08 (INTERMEDIADO) NÃO é medida de pejotização. Ela
# mistura 080100 empregado público celetista e 080400 celetista, que são
# contratação com carteira via terceira, com 080501 autônomo pessoa
# jurídica, que é pejotização. Usar a família inteira superestima.

FORMA_PJ = "Pessoa jurídica"
FORMA_COOPERADO = "Cooperado"
FORMA_AUTONOMO_PF = "Autônomo pessoa física"
FORMA_AUTONOMO_SEM_FORMA = "Autônomo, forma não declarada"
FORMA_EMPREGATICIO = "Vínculo empregatício direto"
FORMA_EMPREGATICIO_TERCEIRA = "Vínculo empregatício via terceira"
FORMA_PROPRIETARIO = "Proprietário"
FORMA_FORMACAO = "Residência, estágio ou bolsa"
FORMA_INFORMAL = "Informal"
FORMA_OUTRA = "Outra ou não especificada"

# O profissional presta serviço através de uma PJ. É a pejotização estrita.
CODIGOS_PESSOA_JURIDICA = {
    "020900",   # autônomo / pessoa jurídica
    "080501",   # intermediado / autônomo / pessoa jurídica
}

# Cooperativa é PJ coletiva: forma clássica de intermediação em saúde, e
# tratada como pejotização em boa parte da literatura. Fica separada para
# quem quiser somar ou não.
CODIGOS_COOPERADO = {
    "020800",   # autônomo / intermediado por cooperativa
    "021100",   # autônomo / cooperado
    "030000",   # cooperativa
    "080600",   # intermediado / cooperado
}

# Autônomo sem PJ: RPA, recibo. Não é pejotização — é o contraste dela.
CODIGOS_AUTONOMO_PF = {
    "020700",   # autônomo / sem intermediação (RPA)
    "021000",   # autônomo / pessoa física
    "080502",   # intermediado / autônomo / pessoa física
}

# Contratação com carteira, mas por empresa interposta. NÃO é pejotização
# — a pessoa é empregada de alguém. Fica separada do empregatício direto
# porque a distinção importa para a discussão de terceirização.
CODIGOS_EMPREGATICIO_TERCEIRA = {
    "080100",   # intermediado / empregado público celetista
    "080200",   # intermediado / contratado temporário
    "080300",   # intermediado / cargo comissionado
    "080400",   # intermediado / celetista
}

# Autônomo em que o CNES não declara se é PJ ou PF. É a zona cinzenta da
# pergunta de pejotização: parte disto pode ser PJ e não aparecer como tal,
# então o número de PJ é piso, não teto.
CODIGOS_AUTONOMO_SEM_FORMA = {
    "020000",   # autônomo / sem tipo
    "020100",   # autônomo / intermediado por OS
    "020200",   # autônomo / intermediado por OSCIP
    "020300",   # autônomo / intermediado por ONG
    "020400",   # autônomo / intermediado por entidade filantrópica
    "020500",   # autônomo / intermediado por empresa privada
    "020600",   # autônomo / consultoria
}

CODIGOS_PROPRIETARIO = {"040300"}
CODIGOS_FORMACAO = {"040100"}          # outros / bolsa
CODIGOS_INFORMAL = {"040200"}          # outros / contrato verbal

ORDEM_DAS_FORMAS = (
    FORMA_EMPREGATICIO, FORMA_EMPREGATICIO_TERCEIRA, FORMA_PJ,
    FORMA_COOPERADO, FORMA_AUTONOMO_PF, FORMA_AUTONOMO_SEM_FORMA,
    FORMA_PROPRIETARIO, FORMA_FORMACAO, FORMA_INFORMAL, FORMA_OUTRA,
)

# As formas em que o profissional NÃO é empregado de ninguém. É este o
# conjunto que responde a pergunta de pejotização.
FORMAS_SEM_VINCULO_DE_EMPREGO = (FORMA_PJ, FORMA_COOPERADO,
                                 FORMA_AUTONOMO_PF, FORMA_AUTONOMO_SEM_FORMA,
                                 FORMA_PROPRIETARIO)


def classifica_forma_de_insercao(codigo) -> str:
    """Como o profissional está inserido, pelo código de vínculo.

    Responde "pessoa jurídica ou não", que é coisa diferente de "direto ou
    intermediado". Um celetista contratado por empresa terceira é
    intermediado e não é pejotizado; um autônomo PJ contratado direto pelo
    hospital é pejotizado e não é intermediado.
    """
    limpo = so_digitos(codigo)
    if limpo in CODIGOS_PESSOA_JURIDICA:
        return FORMA_PJ
    if limpo in CODIGOS_COOPERADO:
        return FORMA_COOPERADO
    if limpo in CODIGOS_AUTONOMO_PF:
        return FORMA_AUTONOMO_PF
    if limpo in CODIGOS_AUTONOMO_SEM_FORMA:
        return FORMA_AUTONOMO_SEM_FORMA
    if limpo in CODIGOS_EMPREGATICIO_TERCEIRA:
        return FORMA_EMPREGATICIO_TERCEIRA
    if limpo in CODIGOS_FORMACAO:
        return FORMA_FORMACAO
    if limpo in CODIGOS_INFORMAL:
        return FORMA_INFORMAL
    if limpo in CODIGOS_PROPRIETARIO:
        return FORMA_PROPRIETARIO
    familia = familia_vinculo(limpo)
    if familia in ("01", "10"):
        return FORMA_EMPREGATICIO
    if familia in ("05", "06", "07"):
        return FORMA_FORMACAO
    if familia == "09":
        return FORMA_INFORMAL
    return FORMA_OUTRA


def mapa_de_formas(serie) -> dict:
    """Forma de inserção de cada código DISTINTO da série.

    O VINCULAC tem 58 códigos; o arquivo tem milhões de linhas. Classificar
    os distintos e aplicar o dicionário é a diferença entre 58 chamadas e
    alguns milhões — o script de pejotização levava minutos por causa disso.
    """
    return {valor: classifica_forma_de_insercao(valor)
            for valor in pd.unique(serie)}


def tabela_de_pejotizacao(df: pd.DataFrame, mapa: dict[str, str | None],
                          coluna_grupo: str | None = None) -> pd.DataFrame:
    """Vínculos por forma de inserção, com o % de cada uma."""
    colunas = ["forma", "vinculos", "pct"]
    coluna_vinculo = mapa.get("vinculo")
    if not coluna_vinculo or coluna_vinculo not in df.columns or df.empty:
        return pd.DataFrame(columns=colunas)

    formas = df[coluna_vinculo].map(mapa_de_formas(df[coluna_vinculo]))
    if coluna_grupo and coluna_grupo in df.columns:
        trabalho = pd.DataFrame({"grupo": df[coluna_grupo], "forma": formas})
        tabela = (trabalho.groupby(["grupo", "forma"], as_index=False)
                  .size().rename(columns={"size": "vinculos"}))
        total = tabela.groupby("grupo")["vinculos"].transform("sum")
        tabela["pct"] = (tabela["vinculos"] / total * 100).round(2)
        return tabela[["grupo"] + colunas]

    contagem = formas.value_counts()
    presentes = [f for f in ORDEM_DAS_FORMAS if f in contagem.index]
    tabela = pd.DataFrame({
        "forma": presentes,
        "vinculos": [int(contagem[f]) for f in presentes]})
    total = int(tabela["vinculos"].sum())
    tabela["pct"] = (tabela["vinculos"] / total * 100).round(2) if total else 0.0
    return tabela[colunas]


def profissionais_por_forma(df: pd.DataFrame,
                            mapa: dict[str, str | None]) -> pd.DataFrame:
    """Profissionais distintos por forma de inserção.

    Soma mais que o total de pessoas: quem tem um vínculo CLT e outro como
    PJ aparece nas duas linhas. É isso mesmo que se quer ver — a pergunta
    "quantos enfermeiros têm algum vínculo como PJ" é diferente de "quantos
    vínculos são PJ".
    """
    colunas = ["forma", "profissionais"]
    coluna_vinculo = mapa.get("vinculo")
    coluna_id = mapa.get("identificador_profissional")
    if (not coluna_vinculo or not coluna_id or df.empty
            or coluna_vinculo not in df.columns
            or coluna_id not in df.columns):
        return pd.DataFrame(columns=colunas)
    trabalho = pd.DataFrame({
        "forma": df[coluna_vinculo].map(mapa_de_formas(df[coluna_vinculo])),
        "_id": (df[coluna_id].astype("object").fillna("")
                .astype(str).str.strip())})
    trabalho = trabalho[trabalho["_id"] != ""]
    if trabalho.empty:
        return pd.DataFrame(columns=colunas)
    agrupado = (trabalho.groupby("forma", as_index=False)["_id"]
                .nunique().rename(columns={"_id": "profissionais"}))
    ordem = {f: i for i, f in enumerate(ORDEM_DAS_FORMAS)}
    return (agrupado.sort_values("forma", key=lambda s: s.map(ordem))
            .reset_index(drop=True)[colunas])
