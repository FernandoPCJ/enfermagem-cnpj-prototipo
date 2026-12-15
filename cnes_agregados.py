"""
Agregados publicáveis do CNES: por UF, por município e nacional.

Este módulo é a fronteira entre o dado bruto do PF — que tem CNS, CPF, nome e
registro de conselho de gente real — e o que pode ir para publicado/. Nada que
sai daqui identifica ninguém:

- o identificador do profissional (CNS) é usado em memória para contar
  profissionais distintos e para deduplicar o total nacional, e é descartado
  antes de qualquer retorno;
- no nível de município, contagens de 1 a 4 em recortes por tipo de vínculo ou
  jornada viram "<5" (ver `suprime_celulas_pequenas`);
- UF e Brasil saem sem supressão, porque as contagens são grandes.

O processamento é por UF, uma de cada vez: as 27 UFs somam alguns milhões de
vínculos e não cabem confortavelmente na memória de uma vez.
"""

from __future__ import annotations

import pandas as pd

import cnes
from cnpj_layout import UF_PARA_CODIGO_IBGE

# --------------------------------------------------------------------------
# Supressão de células pequenas
# --------------------------------------------------------------------------

LIMITE_SUPRESSAO = 5
MARCA_SUPRIMIDO = "<5"


def suprime_celulas_pequenas(contagens, limite: int = LIMITE_SUPRESSAO,
                             complementar: bool = True) -> list[str]:
    """Troca contagens de 1 a `limite - 1` por "<5", dentro de um grupo.

    Zero não é suprimido: "nenhum" não identifica ninguém.

    `complementar` trata o furo da supressão simples. Se um grupo publica o
    total e suprime exatamente uma célula, essa célula volta por subtração:
    total 100, publicado 97, suprimido = 3. Para fechar isso, quando sobra uma
    única célula suprimida a menor das publicadas é suprimida também. Sem
    isso a regra não protege nada num recorte de duas categorias, que é o
    caso mais comum (intermediado × resto).
    """
    valores = [int(v) if v == v and v is not None else 0 for v in contagens]
    suprimir = {i for i, v in enumerate(valores) if 0 < v < limite}
    if complementar and len(suprimir) == 1:
        candidatos = [(v, i) for i, v in enumerate(valores)
                      if i not in suprimir and v > 0]
        if candidatos:
            suprimir.add(min(candidatos)[1])
    return [MARCA_SUPRIMIDO if i in suprimir else str(valores[i])
            for i in range(len(valores))]


def suprime_total(valor, limite: int = LIMITE_SUPRESSAO) -> str:
    """Total de município: 1 a `limite - 1` vira "<5".

    Isto vai além do que foi pedido (a supressão era só para os recortes) e
    é necessário para a regra não ser decorativa. Num município com 3
    vínculos de enfermagem, todos da mesma família, o recorte sai "<5" mas o
    total publicado diz 3 — e 3 menos as outras categorias (zero) devolve a
    célula. Suprimindo o total também, não devolve.

    UF e Brasil continuam sem supressão nenhuma: lá as contagens são grandes.
    """
    numero = int(valor) if valor == valor and valor is not None else 0
    return MARCA_SUPRIMIDO if 0 < numero < limite else str(numero)


def aplica_supressao(tabela: pd.DataFrame, chave: list[str], coluna: str,
                     limite: int = LIMITE_SUPRESSAO,
                     complementar: bool = True) -> pd.DataFrame:
    """Aplica a supressão por grupo numa tabela longa.

    O resultado troca `coluna` (inteira) por uma coluna de texto: depois da
    supressão o valor deixa de ser número, e manter o inteiro ao lado
    desfaria a supressão.
    """
    if tabela.empty:
        return tabela.assign(**{coluna: pd.Series(dtype="object")})
    saida = tabela.copy()
    partes = []
    for _, grupo in saida.groupby(chave, sort=False, dropna=False):
        grupo = grupo.copy()
        grupo[coluna] = suprime_celulas_pequenas(
            grupo[coluna], limite=limite, complementar=complementar)
        partes.append(grupo)
    return pd.concat(partes, ignore_index=True)


# --------------------------------------------------------------------------
# Municípios: código IBGE -> (UF, nome)
# --------------------------------------------------------------------------

CODIGO_IBGE_PARA_UF = {v: k for k, v in UF_PARA_CODIGO_IBGE.items()}

# A tabela do TAB_CNES traz códigos que não são municípios: um "ignorado" por
# UF e um geral. Entram na contagem de "sem município", nunca no casamento.
NOMES_SINTETICOS = ("MUNICIPIO IGNORADO", "IGNORADO OU EXTERIOR")
ROTULO_SEM_MUNICIPIO = "(sem município)"


def e_codigo_sintetico(codigo: str, nome: str) -> bool:
    """Código que não corresponde a um município real."""
    texto = str(nome).upper()
    if any(texto.startswith(marca) for marca in NOMES_SINTETICOS):
        return True
    # 110000 e 119999 são os "ignorado" de cada UF; 999999 é o geral
    return str(codigo).endswith("0000") or str(codigo).endswith("9999")


# Códigos históricos que o CNES mantém e cujo prefixo não é de UF nenhuma.
# Fernando de Noronha era Território Federal com código próprio (20) e hoje é
# distrito de Pernambuco (código 260545 no IBGE); o CNES ainda usa o antigo.
CODIGOS_IBGE_HISTORICOS = {"200010": "PE"}


def uf_do_codigo_ibge(codigo) -> str:
    """UF pelos dois primeiros dígitos do código IBGE.

    A tabela de municípios do TAB_CNES traz só o nome, sem UF. O prefixo do
    código é a única fonte de UF, e é confiável: é a própria definição do
    código do IBGE.
    """
    texto = cnes.so_digitos(codigo)
    if texto in CODIGOS_IBGE_HISTORICOS:
        return CODIGOS_IBGE_HISTORICOS[texto]
    return CODIGO_IBGE_PARA_UF.get(texto[:2], "")


def tabela_de_municipios(tabela_cnv) -> pd.DataFrame:
    """código IBGE -> UF + nome, a partir da tabela do TAB_CNES."""
    colunas = ["codigo_ibge", "uf", "municipio", "sintetico"]
    if tabela_cnv is None:
        return pd.DataFrame(columns=colunas)
    linhas = [{"codigo_ibge": codigo,
               "uf": uf_do_codigo_ibge(codigo),
               "municipio": nome,
               "sintetico": e_codigo_sintetico(codigo, nome)}
              for codigo, nome in sorted(tabela_cnv.rotulos.items())]
    return pd.DataFrame(linhas, columns=colunas)


def canoniza_municipios(municipios: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    """Junta os códigos que são o mesmo município.

    A tabela do TAB_CNES tem 18 códigos que são pares do mesmo lugar: Manaus
    é 130260 e 132603, Fernando de Noronha é 200010 (de quando era Território
    Federal) e 260545. Agrupando pelo código bruto, Manaus sai partida em
    duas linhas — e num ranking isso subestima justamente as cidades grandes.

    O canônico é o menor código que não seja de prefixo histórico. Isso
    acerta o código atual do IBGE nos casos que dá para conferir (Manaus
    1302603 -> 130260, Parintins 1303403 -> 130340, Goiânia 5208707 ->
    520870, Alvarães 1300029 -> 130002, Barreirinhas 2101707 -> 210170) e é
    consistente nos demais.

    Devolve (mapa código -> canônico, tabela das fusões para o relatório).
    """
    from cofen import chave_municipio

    colunas = ["uf", "municipio", "canonico", "codigos_fundidos"]
    if municipios.empty:
        return {}, pd.DataFrame(columns=colunas)

    reais = municipios[~municipios["sintetico"]]
    por_chave: dict[tuple[str, str], list[str]] = {}
    nomes: dict[tuple[str, str], str] = {}
    for codigo, uf, nome in zip(reais["codigo_ibge"], reais["uf"],
                                reais["municipio"]):
        chave = chave_municipio(uf, nome)
        por_chave.setdefault(chave, []).append(codigo)
        nomes.setdefault(chave, nome)

    mapa: dict[str, str] = {}
    fusoes = []
    for chave, codigos in por_chave.items():
        preferidos = [c for c in codigos if c not in CODIGOS_IBGE_HISTORICOS]
        canonico = min(preferidos or codigos)
        for codigo in codigos:
            mapa[codigo] = canonico
        if len(codigos) > 1:
            fusoes.append({"uf": chave[0], "municipio": nomes[chave],
                           "canonico": canonico,
                           "codigos_fundidos": ", ".join(sorted(codigos))})
    tabela = pd.DataFrame(fusoes, columns=colunas)
    if not tabela.empty:
        tabela = tabela.sort_values(["uf", "municipio"]).reset_index(drop=True)
    return mapa, tabela


def chaves_de_municipio(origem) -> set[tuple[str, str]]:
    """Conjunto de chaves (UF, nome normalizado), venha de onde vier.

    Aceita um conjunto/lista de tuplas já prontas, ou um DataFrame com `uf`
    mais `municipio_normalizado` (lado do COFEN) ou `municipio_descricao`
    (lado da Receita, ainda sem normalizar).

    Existe porque `cofen.chaves_da_receita` devolve um DataFrame e eu tratei
    o retorno como conjunto: `("CE", "FORTALEZA") in df` procura entre os
    NOMES DE COLUNA do DataFrame, não entre as linhas, então dava False
    sempre e o casamento saía 0 de 5.649. Por isso um formato desconhecido
    aqui levanta erro em vez de devolver vazio: casamento zero tem de
    estourar, não passar por resultado.
    """
    from cofen import chave_municipio

    if origem is None:
        return set()
    if isinstance(origem, pd.DataFrame):
        if "uf" not in origem.columns:
            raise ValueError("DataFrame de municípios sem a coluna 'uf'; "
                             f"tem {list(origem.columns)}")
        if "municipio_normalizado" in origem.columns:
            return {(str(uf).strip().upper(), str(nome))
                    for uf, nome in zip(origem["uf"],
                                        origem["municipio_normalizado"])
                    if str(nome)}
        if "municipio_descricao" in origem.columns:
            return {chave_municipio(uf, nome) for uf, nome
                    in zip(origem["uf"], origem["municipio_descricao"])}
        raise ValueError(
            "DataFrame de municípios sem 'municipio_normalizado' nem "
            f"'municipio_descricao'; tem {list(origem.columns)}")
    if isinstance(origem, (set, frozenset, list, tuple)):
        chaves = set()
        for item in origem:
            if not (isinstance(item, tuple) and len(item) == 2):
                raise ValueError(f"chave de município inesperada: {item!r}")
            chaves.add((str(item[0]).strip().upper(), str(item[1])))
        return chaves
    raise TypeError(f"não sei tirar chaves de {type(origem).__name__}")


def _numero_para_ordenar(valor) -> int:
    """Total que pode ter vindo suprimido; "<5" vale 4 só para ordenar."""
    texto = str(valor)
    if texto.isdigit():
        return int(texto)
    return LIMITE_SUPRESSAO - 1 if texto == MARCA_SUPRIMIDO else 0


def casamento_do_cnes(municipios: pd.DataFrame, origem_das_chaves,
                      contagens: pd.DataFrame | None = None,
                      fonte: str = "outra base") -> dict:
    """Casa os municípios do CNES com outra base, nos dois sentidos.

    Os dois sentidos importam e medem coisas diferentes. O COFEN tem os 5.570
    municípios do país, então o CNES deve casar quase 100%. A Receita só tem
    município onde existe estabelecimento com CNAE de enfermagem (~4.048), e
    aí o número que interessa é o contrário: quantos dos municípios da
    Receita o CNES encontra.

    `contagens` é opcional: a tabela de totais por município, usada para
    ordenar os não casados por nº de profissionais — o que importa não é
    quantos municípios ficaram de fora, é quanta gente ficou de fora.
    """
    from cofen import chave_municipio

    chaves_fonte = chaves_de_municipio(origem_das_chaves)
    reais = municipios[~municipios["sintetico"]].copy()
    if reais.empty or not chaves_fonte:
        return {"fonte": fonte, "municipios_cnes": int(len(reais)),
                "municipios_fonte": len(chaves_fonte), "cnes_casados": 0,
                "pct_cnes": 0.0, "fonte_casada": 0, "pct_fonte": 0.0,
                "sem_par_no_cnes": pd.DataFrame(
                    columns=["uf", "municipio", "profissionais"]),
                "sem_par_na_fonte": pd.DataFrame(columns=["uf", "municipio"])}

    reais["_chave"] = [chave_municipio(uf, nome)
                       for uf, nome in zip(reais["uf"], reais["municipio"])]
    reais["_casou"] = [c in chaves_fonte for c in reais["_chave"]]
    chaves_cnes = set(reais["_chave"])

    sem_par = reais.loc[~reais["_casou"], ["uf", "municipio"]].copy()
    sem_par["profissionais"] = 0
    if contagens is not None and not contagens.empty:
        por_chave: dict[tuple[str, str], int] = {}
        for uf, nome, quantos in zip(contagens["uf"], contagens["municipio"],
                                     contagens["profissionais"]):
            chave = chave_municipio(uf, nome)
            por_chave[chave] = (por_chave.get(chave, 0)
                                + _numero_para_ordenar(quantos))
        sem_par["profissionais"] = [
            por_chave.get(chave_municipio(uf, nome), 0)
            for uf, nome in zip(sem_par["uf"], sem_par["municipio"])]

    casadas = chaves_fonte & chaves_cnes
    return {
        "fonte": fonte,
        "municipios_cnes": int(len(reais)),
        "municipios_fonte": len(chaves_fonte),
        "cnes_casados": int(reais["_casou"].sum()),
        "pct_cnes": round(int(reais["_casou"].sum()) / len(reais) * 100, 2),
        "fonte_casada": len(casadas),
        "pct_fonte": round(len(casadas) / len(chaves_fonte) * 100, 2),
        "sem_par_no_cnes": (sem_par.sort_values(
            ["profissionais", "uf", "municipio"], ascending=[False, True, True])
            .reset_index(drop=True)),
        "sem_par_na_fonte": pd.DataFrame(
            sorted(chaves_fonte - chaves_cnes), columns=["uf", "municipio"]),
    }


# --------------------------------------------------------------------------
# Recortes de uma UF
# --------------------------------------------------------------------------

# Nomes dos recortes, usados como valor da coluna "recorte" nas tabelas
# longas. Ficam em constantes porque o app filtra por eles.
RECORTE_CLASSE = "classe"
RECORTE_FAMILIA = "familia_vinculo"
RECORTE_CODIGO = "codigo_vinculo"
RECORTE_JORNADA = "faixa_jornada"
RECORTE_VINCULOS = "vinculos_por_profissional"
# Como o profissional está inserido: PJ, cooperado, autônomo, empregado.
# Responde "quantos atuam como pessoa jurídica", que é pergunta diferente
# de "quantos são intermediados".
RECORTE_FORMA = "forma_de_insercao"

# No município o detalhe completo custa caro em supressão: com famílias,
# códigos e 4 faixas de jornada, 40,9% das células caíam. Lá vão categorias
# grossas; o detalhe fica em UF e Brasil, onde não há supressão nenhuma.
RECORTE_VINCULO_GRUPO = "vinculo_grupo"
RECORTE_JORNADA_CURTA = "jornada_2_faixas"
RECORTE_VINCULOS_CURTO = "vinculos_2_categorias"

# No município os grupos são FORMAS DE INSERÇÃO agrupadas, não famílias de
# vínculo. A família 08 juntava celetista via terceira (com carteira) com
# autônomo PJ (sem), e por isso não podia ser lida como precarização.
GRUPO_DIRETO = "emprego direto"
GRUPO_TERCEIRA = "emprego via terceira"
GRUPO_SEM_EMPREGO = "sem vínculo de emprego"
GRUPO_OUTROS = "outras"

ORDEM_DOS_GRUPOS = (GRUPO_DIRETO, GRUPO_TERCEIRA, GRUPO_SEM_EMPREGO,
                    GRUPO_OUTROS)


def grupo_do_vinculo(codigo) -> str:
    """Forma de inserção em quatro grupos, para o nível de município.

    Quatro categorias mantêm a supressão sob controle (o detalhe completo é
    publicado só em UF e Brasil) e preservam a distinção que importa: ter ou
    não ter vínculo de emprego.
    """
    forma = cnes.classifica_forma_de_insercao(codigo)
    if forma == cnes.FORMA_EMPREGATICIO:
        return GRUPO_DIRETO
    if forma == cnes.FORMA_EMPREGATICIO_TERCEIRA:
        return GRUPO_TERCEIRA
    if forma in cnes.FORMAS_SEM_VINCULO_DE_EMPREGO:
        return GRUPO_SEM_EMPREGO
    return GRUPO_OUTROS


CORTE_JORNADA_CURTA = 60
ROTULOS_JORNADA_CURTA = ("até 60h", "acima de 60h", "sem informação")


def faixa_de_jornada_curta(horas) -> str:
    """Jornada somada em duas faixas, com o corte em 60h inclusive."""
    valor = pd.to_numeric(pd.Series([horas]), errors="coerce").iloc[0]
    if valor != valor:
        return ROTULOS_JORNADA_CURTA[2]
    return (ROTULOS_JORNADA_CURTA[0] if valor <= CORTE_JORNADA_CURTA
            else ROTULOS_JORNADA_CURTA[1])

# Cada recorte conta uma coisa só: vínculos (são linhas do PF) ou
# profissionais (são pessoas). Antes havia uma coluna para cada e a
# inaplicável saía zero, o que se lia como "zero profissionais" em vez de
# "não se aplica". Agora a unidade é explícita e há uma coluna de valor.
UNIDADE_VINCULOS = "vínculos"
UNIDADE_PROFISSIONAIS = "profissionais"
COLUNAS_LONGAS = ["recorte", "categoria", "unidade", "valor"]


def _texto(serie) -> pd.Series:
    return serie.astype("object").fillna("").astype(str).str.strip()


def rotulo_familia(codigo, tabela_vinculo=None) -> str:
    """Rótulo da família de vínculo a partir do código de 6 dígitos.

    `cnes.rotulo_da_familia_de_vinculo` espera a família (2 dígitos), não o
    código inteiro. Sem tabela de domínio devolve a própria família, que
    continua agrupando e ordenando certo.
    """
    familia = cnes.familia_vinculo(codigo)
    if not familia:
        return "(sem código)"
    return cnes.rotulo_da_familia_de_vinculo(familia, tabela_vinculo) or familia


def _conta(rotulos: pd.Series, recorte: str, *,
           profissionais: bool = False) -> pd.DataFrame:
    """Contagem por categoria no formato longo."""
    if rotulos.empty:
        return pd.DataFrame(columns=COLUNAS_LONGAS)
    contagem = rotulos.value_counts()
    return pd.DataFrame({
        "recorte": recorte,
        "categoria": contagem.index.astype(str),
        "unidade": (UNIDADE_PROFISSIONAIS if profissionais
                    else UNIDADE_VINCULOS),
        "valor": contagem.to_numpy().astype("int64"),
    })[COLUNAS_LONGAS].reset_index(drop=True)


def por_pessoa_com_id(df: pd.DataFrame, coluna_id: str,
                      mapa: dict[str, str | None]) -> pd.DataFrame:
    """Uma linha por profissional, COM o identificador. Só para uso interno.

    `cnes.jornada_por_profissional` descarta o identificador de propósito,
    porque alimenta relatório. Aqui ele é necessário para deduplicar o total
    nacional entre UFs, e é descartado antes de qualquer coisa publicável.
    """
    colunas = ["_id", "vinculos", "horas_semana"]
    if not coluna_id or coluna_id not in df.columns or df.empty:
        return pd.DataFrame(columns=colunas)
    trabalho = df.copy()
    trabalho["_id"] = _texto(trabalho[coluna_id])
    trabalho = trabalho[trabalho["_id"] != ""]
    if trabalho.empty:
        return pd.DataFrame(columns=colunas)
    trabalho["_horas"] = cnes.carga_horaria_total(trabalho, mapa)
    agrupado = trabalho.groupby("_id", as_index=False).agg(
        vinculos=("_id", "size"),
        horas_semana=("_horas", lambda s: s.sum(min_count=1)))
    return agrupado[colunas]


def faixa_de_jornada(horas) -> str:
    """Rótulo da faixa de jornada somada, igual ao do relatório."""
    valor = pd.to_numeric(pd.Series([horas]), errors="coerce").iloc[0]
    if valor != valor:
        return "sem informação"
    for limite, rotulo in zip(cnes.LIMITES_JORNADA_PESSOA[1:],
                              cnes.ROTULOS_JORNADA_PESSOA):
        if valor <= limite:
            return rotulo
    return cnes.ROTULOS_JORNADA_PESSOA[-1]


def rotulo_de_numero_de_vinculos(quantidade: int) -> str:
    """1, 2, 3 ou "4 ou mais"; acima disso a cauda é longa e rala."""
    numero = int(quantidade)
    return str(numero) if numero <= 3 else "4 ou mais"


ROTULOS_VINCULOS_CURTO = ("1 vínculo", "2 ou mais")


def rotulo_de_numero_de_vinculos_curto(quantidade: int) -> str:
    """Duas categorias, para o nível de município."""
    return (ROTULOS_VINCULOS_CURTO[0] if int(quantidade) <= 1
            else ROTULOS_VINCULOS_CURTO[1])


def recortes_da_uf(df: pd.DataFrame, mapa: dict[str, str | None],
                   tabela_vinculo=None) -> pd.DataFrame:
    """Os cinco recortes de uma UF, em formato longo."""
    if df.empty:
        return pd.DataFrame(columns=COLUNAS_LONGAS)

    partes = []

    coluna_cbo = mapa.get("cbo")
    if coluna_cbo and coluna_cbo in df.columns:
        partes.append(_conta(df[coluna_cbo].map(cnes.classifica_cbo),
                             RECORTE_CLASSE))

    coluna_vinculo = mapa.get("vinculo")
    if coluna_vinculo and coluna_vinculo in df.columns:
        codigos = _texto(df[coluna_vinculo])
        partes.append(_conta(
            codigos.map(lambda c: rotulo_familia(c, tabela_vinculo)),
            RECORTE_FAMILIA))
        partes.append(_conta(codigos, RECORTE_CODIGO))

    if coluna_vinculo and coluna_vinculo in df.columns:
        partes.append(_conta(
            df[coluna_vinculo].map(cnes.mapa_de_formas(df[coluna_vinculo])),
            RECORTE_FORMA))

    coluna_id = mapa.get("identificador_profissional")
    pessoas = por_pessoa_com_id(df, coluna_id, mapa)
    if not pessoas.empty:
        partes.append(_conta(pessoas["horas_semana"].map(faixa_de_jornada),
                             RECORTE_JORNADA, profissionais=True))
        partes.append(_conta(
            pessoas["vinculos"].map(rotulo_de_numero_de_vinculos),
            RECORTE_VINCULOS, profissionais=True))

    if not partes:
        return pd.DataFrame(columns=COLUNAS_LONGAS)
    return pd.concat(partes, ignore_index=True)


def totais_da_uf(df: pd.DataFrame, mapa: dict[str, str | None]) -> dict:
    """Totais de uma UF: vínculos, profissionais distintos, estabelecimentos."""
    coluna_id = mapa.get("identificador_profissional")
    coluna_cnes = mapa.get("estabelecimento")
    return {
        "vinculos": int(len(df)),
        "profissionais": (int(_texto(df[coluna_id]).replace("", pd.NA).nunique())
                          if coluna_id and coluna_id in df.columns else 0),
        "estabelecimentos": (int(_texto(df[coluna_cnes])
                                 .replace("", pd.NA).nunique())
                             if coluna_cnes and coluna_cnes in df.columns
                             else 0),
    }


COLUNAS_FORMA_CLASSE = ["uf", "classe", "forma", "vinculos", "profissionais"]


def forma_por_classe(df: pd.DataFrame, mapa: dict[str, str | None]) -> pd.DataFrame:
    """Forma de inserção × classe (enfermeiro, técnico, auxiliar).

    Se o enfermeiro atua como PJ mais que o técnico, isso diz quem tem
    poder de negociar a forma de contratação — e é pergunta que nenhuma das
    duas variáveis responde sozinha.
    """
    coluna_cbo = mapa.get("cbo")
    coluna_vinculo = mapa.get("vinculo")
    coluna_id = mapa.get("identificador_profissional")
    if (not coluna_cbo or not coluna_vinculo or df.empty
            or coluna_cbo not in df.columns
            or coluna_vinculo not in df.columns):
        return pd.DataFrame(columns=COLUNAS_FORMA_CLASSE)

    trabalho = pd.DataFrame({
        "classe": df[coluna_cbo].map(cnes.classifica_cbo),
        "forma": df[coluna_vinculo].map(cnes.mapa_de_formas(df[coluna_vinculo])),
    })
    if coluna_id and coluna_id in df.columns:
        trabalho["_id"] = _texto(df[coluna_id])
        agrupado = trabalho.groupby(["classe", "forma"], as_index=False).agg(
            vinculos=("classe", "size"),
            profissionais=("_id", lambda s: s[s != ""].nunique()))
    else:
        agrupado = (trabalho.groupby(["classe", "forma"], as_index=False)
                    .size().rename(columns={"size": "vinculos"}))
        agrupado["profissionais"] = 0
    return agrupado.sort_values("vinculos", ascending=False).reset_index(
        drop=True)


def natureza_por_familia(df: pd.DataFrame, mapa: dict[str, str | None],
                         tabela_natureza=None, tabela_vinculo=None) -> pd.DataFrame:
    """Natureza jurídica × FORMA DE INSERÇÃO, em formato longo.

    A coluna continua chamando-se `familia` por compatibilidade com a
    publicação, mas o conteúdo passou a ser a forma de inserção: a família
    08 juntava emprego via terceira com autônomo PJ e não podia ser lida
    como precarização.

    Fica no nível da UF: no município as células ficariam pequenas demais
    para publicar mesmo com supressão.
    """
    colunas = ["natureza", "natureza_rotulo", "familia", "vinculos"]
    coluna_natureza = mapa.get("natureza_juridica")
    coluna_vinculo = mapa.get("vinculo")
    if (not coluna_natureza or not coluna_vinculo or df.empty
            or coluna_natureza not in df.columns
            or coluna_vinculo not in df.columns):
        return pd.DataFrame(columns=colunas)

    trabalho = pd.DataFrame({
        "natureza": _texto(df[coluna_natureza]).replace("", "(em branco)"),
        "familia": df[coluna_vinculo].map(
            cnes.mapa_de_formas(df[coluna_vinculo])),
    })
    agrupado = (trabalho.groupby(["natureza", "familia"], as_index=False)
                .size().rename(columns={"size": "vinculos"}))
    agrupado["natureza_rotulo"] = [
        (tabela_natureza.busca(c) or "(sem rótulo na tabela)")
        if tabela_natureza is not None and c != "(em branco)" else "—"
        for c in agrupado["natureza"]]
    return (agrupado.sort_values("vinculos", ascending=False)
            .reset_index(drop=True)[colunas])


# --------------------------------------------------------------------------
# Recortes de município
# --------------------------------------------------------------------------

COLUNAS_MUNICIPIO = ["uf", "codigo_ibge", "municipio", "vinculos",
                     "profissionais", "estabelecimentos"]
COLUNAS_MUNICIPIO_LONGAS = ["uf", "codigo_ibge", "municipio", "recorte",
                            "categoria", "unidade", "valor"]


def _nomeia_municipios(df: pd.DataFrame, mapa: dict[str, str | None],
                       municipios: pd.DataFrame) -> pd.DataFrame:
    """Acrescenta codigo_ibge (já canônico), uf e municipio a cada linha."""
    coluna = mapa.get("municipio")
    if not coluna or coluna not in df.columns:
        return pd.DataFrame()
    codigos = _texto(df[coluna])
    nomes = dict(zip(municipios["codigo_ibge"], municipios["municipio"]))
    sinteticos = set(municipios.loc[municipios["sintetico"], "codigo_ibge"])
    canonicos, _ = canoniza_municipios(municipios)
    return pd.DataFrame({
        "codigo_ibge": [canonicos.get(c, c) for c in codigos],
        "municipio": [ROTULO_SEM_MUNICIPIO if (c in sinteticos or c not in nomes)
                      else nomes[c] for c in codigos],
        "uf": [uf_do_codigo_ibge(c) for c in codigos],
    }, index=df.index)


def totais_do_municipio(df: pd.DataFrame, mapa: dict[str, str | None],
                        municipios: pd.DataFrame,
                        suprimir_totais: bool = True,
                        limite: int = LIMITE_SUPRESSAO) -> pd.DataFrame:
    """Totais por município.

    Atenção: um profissional com vínculo em dois municípios conta nos dois,
    então a coluna `profissionais` somada entre municípios dá mais que o
    total da UF. Isso é um fato do mundo (gente trabalha em mais de um
    município), não um defeito: os números de UF e do Brasil são os que
    fecham.
    """
    chaves = _nomeia_municipios(df, mapa, municipios)
    if chaves.empty:
        return pd.DataFrame(columns=COLUNAS_MUNICIPIO)
    coluna_id = mapa.get("identificador_profissional")
    coluna_cnes = mapa.get("estabelecimento")
    trabalho = chaves.copy()
    trabalho["_id"] = (_texto(df[coluna_id]) if coluna_id
                       and coluna_id in df.columns else "")
    trabalho["_cnes"] = (_texto(df[coluna_cnes]) if coluna_cnes
                         and coluna_cnes in df.columns else "")
    agrupado = trabalho.groupby(["uf", "codigo_ibge", "municipio"],
                                as_index=False, dropna=False).agg(
        vinculos=("codigo_ibge", "size"),
        profissionais=("_id", lambda s: s[s != ""].nunique()),
        estabelecimentos=("_cnes", lambda s: s[s != ""].nunique()))
    agrupado = (agrupado.sort_values("vinculos", ascending=False)
                .reset_index(drop=True))
    if suprimir_totais:
        for coluna in ("vinculos", "profissionais", "estabelecimentos"):
            agrupado[coluna] = [suprime_total(v, limite)
                                for v in agrupado[coluna]]
    return agrupado[COLUNAS_MUNICIPIO]


def recortes_do_municipio(df: pd.DataFrame, mapa: dict[str, str | None],
                          municipios: pd.DataFrame, tabela_vinculo=None,
                          limite: int = LIMITE_SUPRESSAO,
                          complementar: bool = True) -> pd.DataFrame:
    """Recortes por município, com as células pequenas suprimidas.

    A jornada somada de um profissional é a da UF inteira, atribuída a cada
    município em que ele tem vínculo: não existe "jornada dentro do
    município" para quem trabalha em dois.
    """
    chaves = _nomeia_municipios(df, mapa, municipios)
    if chaves.empty:
        return pd.DataFrame(columns=COLUNAS_MUNICIPIO_LONGAS)

    grupo = ["uf", "codigo_ibge", "municipio"]
    partes = []

    def junta(rotulos: pd.Series, recorte: str,
              unidade: str = UNIDADE_VINCULOS) -> None:
        tabela = chaves.copy()
        tabela["categoria"] = rotulos.to_numpy()
        contagem = (tabela.groupby(grupo + ["categoria"], as_index=False,
                                   dropna=False).size()
                    .rename(columns={"size": "valor"}))
        contagem["recorte"] = recorte
        contagem["unidade"] = unidade
        partes.append(contagem)

    coluna_cbo = mapa.get("cbo")
    if coluna_cbo and coluna_cbo in df.columns:
        junta(df[coluna_cbo].map(cnes.classifica_cbo), RECORTE_CLASSE)

    coluna_vinculo = mapa.get("vinculo")
    if coluna_vinculo and coluna_vinculo in df.columns:
        junta(_texto(df[coluna_vinculo]).map(grupo_do_vinculo),
              RECORTE_VINCULO_GRUPO)

    coluna_id = mapa.get("identificador_profissional")
    pessoas = por_pessoa_com_id(df, coluna_id, mapa)
    if not pessoas.empty and coluna_id and coluna_id in df.columns:
        # uma linha por (profissional, município): o profissional entra em
        # cada município onde trabalha, com a jornada somada da UF
        ligacao = chaves.copy()
        ligacao["_id"] = _texto(df[coluna_id])
        ligacao = (ligacao[ligacao["_id"] != ""]
                   .drop_duplicates(subset=grupo + ["_id"])
                   .merge(pessoas, on="_id", how="left"))
        for coluna, recorte, rotulo in (
                ("horas_semana", RECORTE_JORNADA_CURTA, faixa_de_jornada_curta),
                ("vinculos", RECORTE_VINCULOS_CURTO,
                 rotulo_de_numero_de_vinculos_curto)):
            tabela = ligacao.copy()
            tabela["categoria"] = tabela[coluna].map(rotulo)
            contagem = (tabela.groupby(grupo + ["categoria"], as_index=False,
                                       dropna=False).size()
                        .rename(columns={"size": "valor"}))
            contagem["recorte"] = recorte
            contagem["unidade"] = UNIDADE_PROFISSIONAIS
            partes.append(contagem)

    if not partes:
        return pd.DataFrame(columns=COLUNAS_MUNICIPIO_LONGAS)
    junto = pd.concat(partes, ignore_index=True)[COLUNAS_MUNICIPIO_LONGAS]
    # a supressão é por (município, recorte): é dentro de um recorte que a
    # subtração contra o total reconstruiria a célula
    return aplica_supressao(junto, grupo + ["recorte"], "valor",
                            limite=limite, complementar=complementar)


# --------------------------------------------------------------------------
# Ligação com a Receita, por UF
# --------------------------------------------------------------------------

COLUNAS_RECEITA = ["uf", "estab_cnes_pj", "estab_receita_enfermagem",
                   "casados", "so_no_cnes", "so_na_receita",
                   "scp_ativas_receita", "scp_com_vinculo_cnes",
                   "scp_ativas_sem_vinculo", "vinculos_em_cooperativa"]

# 2143 = Cooperativa, na tabela de Naturezas da Receita
NATUREZA_COOPERATIVA = "2143"


def ligacao_da_uf(df: pd.DataFrame, mapa: dict[str, str | None],
                  receita_da_uf: pd.DataFrame, uf: str,
                  natureza_scp: str) -> dict:
    """Uma linha do quadro de ligação CNES x Receita para a UF."""
    pj = cnes.estabelecimentos_pj(df, mapa)
    ligado = cnes.liga_com_receita(pj, receita_da_uf)
    resumo = cnes.resumo_da_ligacao(ligado)

    ativas = ((receita_da_uf["natureza_juridica"] == natureza_scp)
              & (receita_da_uf["situacao_cadastral_descricao"] == "ATIVA"))
    cnpjs_scp = cnes.cnpjs_por_natureza(ligado, natureza_scp)

    coluna_natureza = mapa.get("natureza_juridica")
    em_cooperativa = 0
    if coluna_natureza and coluna_natureza in df.columns:
        em_cooperativa = int(
            (_texto(df[coluna_natureza]) == NATUREZA_COOPERATIVA).sum())

    return {
        "uf": uf,
        "estab_cnes_pj": resumo["cnes_pj"],
        "estab_receita_enfermagem": int(len(receita_da_uf)),
        "casados": resumo["casados"],
        "so_no_cnes": resumo["so_no_cnes"],
        "so_na_receita": resumo["so_na_receita"],
        "scp_ativas_receita": int(ativas.sum()),
        "scp_com_vinculo_cnes": len(cnpjs_scp),
        "scp_ativas_sem_vinculo": cnes.scp_sem_vinculo_no_cnes(
            ligado, natureza_scp),
        "vinculos_em_cooperativa": em_cooperativa,
    }


# --------------------------------------------------------------------------
# Acumulador nacional
# --------------------------------------------------------------------------


class Acumulador:
    """Junta as 27 UFs sem manter todas na memória de uma vez.

    O identificador do profissional (CNS) fica aqui só enquanto é preciso
    para deduplicar o total nacional — uma enfermeira com vínculo em duas UFs
    é uma pessoa, não duas. `nacional()` descarta o identificador e devolve
    apenas contagens. O CNS nunca é escrito em disco.
    """

    def __init__(self, limite: int = LIMITE_SUPRESSAO,
                 complementar: bool = True,
                 suprimir_totais: bool = True) -> None:
        self.limite = limite
        self.complementar = complementar
        self.suprimir_totais = suprimir_totais
        self.ufs: list[dict] = []
        self.recortes_uf: list[pd.DataFrame] = []
        self.municipios: list[pd.DataFrame] = []
        self.recortes_municipio: list[pd.DataFrame] = []
        self.natureza: list[pd.DataFrame] = []
        self.forma_classe: list[pd.DataFrame] = []
        self.ligacao: list[dict] = []
        self._pessoas: list[pd.DataFrame] = []

    def junta_uf(self, uf: str, df: pd.DataFrame, mapa: dict[str, str | None],
                 municipios: pd.DataFrame, tabelas: dict,
                 receita_da_uf: pd.DataFrame | None = None,
                 natureza_scp: str = "2127") -> dict:
        totais = totais_da_uf(df, mapa)
        totais["uf"] = uf
        self.ufs.append(totais)

        recortes = recortes_da_uf(df, mapa, tabelas.get("vinculo"))
        self.recortes_uf.append(recortes.assign(uf=uf))

        self.municipios.append(totais_do_municipio(
            df, mapa, municipios, suprimir_totais=self.suprimir_totais,
            limite=self.limite))
        self.recortes_municipio.append(recortes_do_municipio(
            df, mapa, municipios, tabelas.get("vinculo"),
            limite=self.limite, complementar=self.complementar))
        self.forma_classe.append(forma_por_classe(df, mapa).assign(uf=uf))
        self.natureza.append(natureza_por_familia(
            df, mapa, tabelas.get("natureza_juridica"),
            tabelas.get("vinculo")).assign(uf=uf))

        if receita_da_uf is not None:
            self.ligacao.append(ligacao_da_uf(
                df, mapa, receita_da_uf, uf, natureza_scp))

        pessoas = por_pessoa_com_id(
            df, mapa.get("identificador_profissional"), mapa)
        if not pessoas.empty:
            self._pessoas.append(pessoas)
        return totais

    # --- saídas ---------------------------------------------------------

    def tabela_ufs(self) -> pd.DataFrame:
        return pd.DataFrame(self.ufs, columns=[
            "uf", "vinculos", "profissionais", "estabelecimentos"])

    def tabela_recortes_uf(self) -> pd.DataFrame:
        if not self.recortes_uf:
            return pd.DataFrame(columns=["uf"] + COLUNAS_LONGAS)
        return pd.concat(self.recortes_uf, ignore_index=True)[
            ["uf"] + COLUNAS_LONGAS]

    def tabela_municipios(self) -> pd.DataFrame:
        if not self.municipios:
            return pd.DataFrame(columns=COLUNAS_MUNICIPIO)
        return pd.concat(self.municipios, ignore_index=True)

    def tabela_recortes_municipio(self) -> pd.DataFrame:
        if not self.recortes_municipio:
            return pd.DataFrame(columns=COLUNAS_MUNICIPIO_LONGAS)
        return pd.concat(self.recortes_municipio, ignore_index=True)

    def tabela_natureza(self) -> pd.DataFrame:
        if not self.natureza:
            return pd.DataFrame(columns=["uf", "natureza", "natureza_rotulo",
                                         "familia", "vinculos"])
        return pd.concat(self.natureza, ignore_index=True)

    def tabela_forma_classe(self) -> pd.DataFrame:
        if not self.forma_classe:
            return pd.DataFrame(columns=COLUNAS_FORMA_CLASSE)
        return pd.concat(self.forma_classe, ignore_index=True)[
            COLUNAS_FORMA_CLASSE]

    def tabela_ligacao(self) -> pd.DataFrame:
        return pd.DataFrame(self.ligacao, columns=COLUNAS_RECEITA)

    def nacional(self) -> dict:
        """Totais do Brasil, com profissionais deduplicados pelo CNS."""
        ufs = self.tabela_ufs()
        resultado = {
            "ufs": int(len(ufs)),
            "vinculos": int(ufs["vinculos"].sum()) if not ufs.empty else 0,
            "profissionais_somando_ufs": (int(ufs["profissionais"].sum())
                                          if not ufs.empty else 0),
            "profissionais_deduplicados": 0,
            "em_mais_de_uma_uf": 0,
            "estabelecimentos": (int(ufs["estabelecimentos"].sum())
                                 if not ufs.empty else 0),
        }
        if not self._pessoas:
            return resultado
        juntas = pd.concat(self._pessoas, ignore_index=True)
        por_pessoa = juntas.groupby("_id", as_index=False).agg(
            vinculos=("vinculos", "sum"),
            horas_semana=("horas_semana", lambda s: s.sum(min_count=1)),
            ufs=("_id", "size"))
        resultado["profissionais_deduplicados"] = int(len(por_pessoa))
        resultado["em_mais_de_uma_uf"] = int((por_pessoa["ufs"] > 1).sum())
        return resultado

    def recortes_nacionais(self) -> pd.DataFrame:
        """Jornada e nº de vínculos no Brasil, por pessoa deduplicada.

        Diferente de somar as UFs: quem tem 1 vínculo em duas UFs tem 2
        vínculos no Brasil, e a jornada somada é a das duas.
        """
        if not self._pessoas:
            return pd.DataFrame(columns=COLUNAS_LONGAS)
        juntas = pd.concat(self._pessoas, ignore_index=True)
        por_pessoa = juntas.groupby("_id", as_index=False).agg(
            vinculos=("vinculos", "sum"),
            horas_semana=("horas_semana", lambda s: s.sum(min_count=1)))
        jornada = _conta(por_pessoa["horas_semana"].map(faixa_de_jornada),
                         RECORTE_JORNADA, profissionais=True)
        quantos = _conta(
            por_pessoa["vinculos"].map(rotulo_de_numero_de_vinculos),
            RECORTE_VINCULOS, profissionais=True)
        return pd.concat([jornada, quantos], ignore_index=True)

    def esquece_identificadores(self) -> None:
        """Descarta os CNS da memória depois dos totais nacionais."""
        self._pessoas = []


# --------------------------------------------------------------------------
# Carga das UFs
# --------------------------------------------------------------------------


def carrega_e_acumula(ufs, competencia: str, pasta_processados, tabelas: dict,
                      receita_toda=None, natureza_scp: str = "2127",
                      acumulador: "Acumulador | None" = None,
                      aviso=print) -> "Acumulador":
    """Lê os parquets de UF um a um e acumula.

    Uma UF de cada vez e `del df` no fim de cada volta: as 27 somadas passam
    de um milhão e meio de profissionais e não precisam caber juntas na
    memória. Usado pela validação e pela publicação, para que os dois leiam
    exatamente do mesmo jeito.
    """
    import cnes as _cnes

    junto = acumulador if acumulador is not None else Acumulador()
    municipios = tabela_de_municipios(tabelas.get("municipio"))
    for posicao, uf in enumerate(ufs, start=1):
        caminho = _cnes.caminho_parquet_enfermagem(
            uf, competencia, pasta_processados)
        if not caminho.is_file():
            aviso(f"  [{posicao}/{len(ufs)}] {uf}: sem parquet, pulando")
            continue
        df = pd.read_parquet(caminho)
        mapa = _cnes.mapa_de_colunas(df)
        da_uf = (receita_toda[receita_toda["uf"] == uf]
                 if receita_toda is not None else None)
        totais = junto.junta_uf(uf, df, mapa, municipios, tabelas, da_uf,
                                natureza_scp)
        aviso(f"  [{posicao}/{len(ufs)}] {uf}: {totais['vinculos']:,} vínculos, "
              f"{totais['profissionais']:,} profissionais")
        del df
    return junto


# --------------------------------------------------------------------------
# Ranking de municípios (usado pelo app)
# --------------------------------------------------------------------------

COLUNAS_RANKING = ["uf", "codigo_ibge", "municipio", "rotulo",
                   "profissionais", "via_terceira", "vinculos", "pct"]


def base_do_ranking(municipios_recortes: pd.DataFrame,
                    municipios: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Municípios com o recorte de vínculo INTEIRO publicado.

    Município com qualquer célula suprimida fica fora. Tratar "<5" como zero
    empurrava município para 100%: com 3 vínculos diretos suprimidos e 7 via
    terceira, a conta dava 7 de 7. O percentual só é
    confiável onde todas as categorias do recorte estão publicadas.

    Fica aqui, e não no app, para poder ser testado sem subir o Streamlit.

    Devolve (tabela, quantos municípios ficaram fora).
    """
    chave = ["uf", "codigo_ibge", "municipio"]
    vazia = pd.DataFrame(columns=COLUNAS_RANKING)
    if municipios_recortes.empty or municipios.empty:
        return vazia, 0
    grupos = municipios_recortes[
        municipios_recortes["recorte"] == RECORTE_VINCULO_GRUPO]
    if grupos.empty:
        return vazia, 0

    numeros = grupos.assign(
        _valor=pd.to_numeric(grupos["valor"], errors="coerce"))
    completos = (numeros.groupby(chave, dropna=False)["_valor"]
                 .apply(lambda s: not s.isna().any()))
    fora = int((~completos).sum())
    bons = set(completos[completos].index)
    if not bons:
        return vazia, fora

    numeros = numeros[numeros.set_index(chave).index.isin(bons)]
    largura = (numeros.pivot_table(index=chave, columns="categoria",
                                   values="_valor", aggfunc="sum")
               .fillna(0).reset_index())
    for grupo in ORDEM_DOS_GRUPOS:
        if grupo not in largura.columns:
            largura[grupo] = 0.0
    largura["vinculos"] = largura[list(ORDEM_DOS_GRUPOS)].sum(axis=1)
    largura = largura[largura["vinculos"] > 0]
    if largura.empty:
        return vazia, fora
    largura["via_terceira"] = largura[GRUPO_TERCEIRA].astype("int64")
    largura["pct"] = (largura["via_terceira"] / largura["vinculos"]
                      * 100).round(1)

    prof = municipios.assign(
        _prof=pd.to_numeric(municipios["profissionais"], errors="coerce"))
    tabela = largura.merge(prof[chave + ["_prof"]], on=chave, how="left")
    # município com o TOTAL suprimido também sai: sem nº de profissionais
    # não há como aplicar o mínimo nem desempatar
    tabela = tabela.dropna(subset=["_prof"]).rename(
        columns={"_prof": "profissionais"})
    if tabela.empty:
        return vazia, fora
    tabela["profissionais"] = tabela["profissionais"].astype("int64")
    tabela["vinculos"] = tabela["vinculos"].astype("int64")
    tabela["rotulo"] = tabela["municipio"] + " (" + tabela["uf"] + ")"
    return tabela[COLUNAS_RANKING].reset_index(drop=True), fora


def ranking_por_percentual(tabela: pd.DataFrame, top: int = 20) -> pd.DataFrame:
    """Maior % via empresa terceira, empate desfeito por profissionais."""
    if tabela.empty:
        return tabela
    return tabela.sort_values(["pct", "profissionais"],
                              ascending=[False, False]).head(top)


def ranking_por_volume(tabela: pd.DataFrame, top: int = 20) -> pd.DataFrame:
    """Mais vínculos via terceira em número absoluto: onde está o volume."""
    if tabela.empty:
        return tabela
    return tabela.sort_values(["via_terceira", "profissionais"],
                              ascending=[False, False]).head(top)
