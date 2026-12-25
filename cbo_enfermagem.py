"""
Regra ÚNICA de CBO do recorte de enfermagem (CBO 2002).

Fonte única para o `cnes.py`, o `scripts/rais_enfermagem.py` e, por tabela,
o `scripts/sinan_enfermagem.py`. Antes cada um tinha a sua lista, e o
`cnes.py` reconhecia na família 3222 apenas `322205` como técnico e `322230`
como auxiliar — o resto da família caía num balde de "outra ocupação de
enfermagem" que valia 123.750 vínculos em 2026-08, quase todos técnicos e
auxiliares de especialidade. Comparar o número do CNES com o da RAIS exigia
uma nota de rodapé. Com uma regra só, não exige.

Só biblioteca padrão: o `rais_enfermagem.py` roda sozinho no Windows, sem
pandas.

Famílias: 2235xx = enfermeiros e afins | 3222xx = técnicos e auxiliares.

A exclusão é lista de EXCLUSÃO, aplicada depois do filtro por família —
nunca lista fechada de inclusão. Código novo da família (223599, 3222F1)
continua entrando sozinho; só sai daqui quem for examinado e excluído de
propósito.
"""
from __future__ import annotations

FAMILIA_ENFERMEIROS = "2235"
FAMILIA_TECNICOS_AUXILIARES = "3222"

TECNICOS = frozenset({"322205", "322210", "322215", "322220", "322245"})
AUXILIARES = frozenset({"322230", "322235", "322250"})

# Três códigos, não um. A regra combinada em 23/12 falava só do 223570, mas
# medir mostrou que mover os outros dois para "Outros 3222" engordaria o
# recorte: só em CE+PE+RN o 322255 tem 11.367 vínculos (CE 5.004, PE 5.372,
# RN 991), e o recorte nacional tinha que ficar em 1.818.920. Então os três
# continuam fora, agora nos TRÊS módulos — antes a RAIS e o SINAN deixavam
# 322225 e 322255 em "Outros 3222", bucket que já ficava fora dos gráficos,
# então nenhum número publicado muda por causa disso.
CBOS_EXCLUIDOS = {
    "223570": "Perfusionista: opera circulação extracorpórea, formação "
              "distinta da enfermagem",
    "322225": "Instrumentador cirúrgico: ocupação de instrumentação, não "
              "de enfermagem",
    "322255": "Técnico em agente comunitário de saúde: ocupação de ACS, não "
              "de enfermagem",
}

# Rótulos canônicos. Os três scripts usavam grafias diferentes para a mesma
# coisa; aqui ficam as de referência, e cada um traduz para a sua.
ENFERMEIRO = "Enfermeiro"
TECNICO = "Tecnico de enfermagem"
AUXILIAR = "Auxiliar de enfermagem"
OUTROS_3222 = "Outros 3222 (instrumentador etc.)"

# --------------------------------------------------------------- rótulos --
#
# O que o usuário LÊ na tela, separado do que vai gravado nos CSV.
#
# Os valores acima são dados: estão escritos nos agregados já publicados
# (sem acento, porque o rais_enfermagem.py grava de um Windows em cp1252),
# e mexer neles exigiria regerar publicado/. Os rótulos abaixo são só
# apresentação e podem mudar sem tocar em arquivo nenhum.
#
# Existem aqui porque estavam copiados em quatro lugares — rais_agregados,
# sinan_agregados, anvisa_agregados e nsp_x_cnes — e a aba CNES, que não
# tinha cópia nenhuma, mostrava "ENFERMEIRO / TECNICO / AUXILIAR" enquanto
# as outras três mostravam "Enfermeiro / Técnico de enfermagem / Auxiliar
# de enfermagem". Quatro cópias concordando e uma divergindo é o mesmo
# acidente da regra de CBO, de novo.

ROTULO_ENFERMEIRO = "Enfermeiro"
ROTULO_TECNICO = "Técnico de enfermagem"
ROTULO_AUXILIAR = "Auxiliar de enfermagem"
ROTULO_OUTROS = "Outros 3222"

ROTULOS = {
    ENFERMEIRO: ROTULO_ENFERMEIRO,
    TECNICO: ROTULO_TECNICO,
    AUXILIAR: ROTULO_AUXILIAR,
    OUTROS_3222: ROTULO_OUTROS,
}

# A ordem de exibição em todo o painel: do mais qualificado ao menos, que é
# como as três aparecem em qualquer tabela oficial.
ORDEM_DOS_ROTULOS = (ROTULO_ENFERMEIRO, ROTULO_TECNICO, ROTULO_AUXILIAR)


def rotulo(categoria) -> str:
    """O rótulo de exibição de uma categoria.

    Devolve o próprio valor quando não conhece, para um dado inesperado
    aparecer como veio em vez de sumir do gráfico.
    """
    return ROTULOS.get(categoria, categoria)


def normaliza(valor) -> str:
    """Letras e dígitos em maiúsculas. NÃO completa com zero à esquerda.

    Completar inventaria um código que o arquivo não trouxe: "2235" viraria
    "002235" e sairia do recorte calado. Quem lê o arquivo bruto é que exige
    os seis dígitos (`cnes.normaliza_cbo`, o filtro do SINAN); aqui a regra
    recebe o código como ele veio e decide só a categoria.
    """
    if valor is None:
        return ""
    return "".join(c for c in str(valor).strip().upper() if c.isalnum())


def e_da_familia(valor) -> bool:
    """Está em 2235 ou 3222, antes de qualquer exclusão."""
    codigo = normaliza(valor)
    return codigo[:4] in (FAMILIA_ENFERMEIROS, FAMILIA_TECNICOS_AUXILIARES)


def e_excluido(valor) -> bool:
    return normaliza(valor) in CBOS_EXCLUIDOS


def motivo_da_exclusao(valor) -> str:
    return CBOS_EXCLUIDOS.get(normaliza(valor), "")


def categoria(valor):
    """Categoria do recorte, ou None se o código está fora dele.

    None cobre dois casos diferentes de propósito — fora da família e
    excluído da família — porque quem chama só precisa saber que não entra.
    Para distinguir, use `e_da_familia` e `e_excluido`.
    """
    codigo = normaliza(valor)
    if codigo in CBOS_EXCLUIDOS:
        return None
    if codigo.startswith(FAMILIA_ENFERMEIROS):
        return ENFERMEIRO
    if codigo in TECNICOS:
        return TECNICO
    if codigo in AUXILIARES:
        return AUXILIAR
    if codigo.startswith(FAMILIA_TECNICOS_AUXILIARES):
        return OUTROS_3222
    return None
